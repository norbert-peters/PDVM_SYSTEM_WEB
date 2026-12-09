"""
Menu API - Lädt und verwaltet PDVM Menüs über GCS
Verwendet PdvmCentralDatabase für sys_menudaten (in pdvm_system DB)
"""
from fastapi import APIRouter, Depends, HTTPException
from typing import Dict, Any, Optional, Tuple
import logging
import uuid
import json
from pydantic import BaseModel, Field
from ..core.security import get_current_user, session_roles
from ..core import access_service, help_service
from ..core.pdvm_central_datenbank import PdvmCentralDatabase
from ..api.gcs import get_gcs_instance

router = APIRouter()
logger = logging.getLogger(__name__)

_SYS_FIELD_LAST_NAVIGATION = "LAST_NAVIGATION"


def _has_children(items: Dict[str, Any], uid: str) -> bool:
    uid_str = str(uid).strip()
    for _k, item in (items or {}).items():
        if not isinstance(item, dict):
            continue
        if str(item.get("parent_guid") or "").strip() == uid_str:
            return True
    return False


def _item_roles(item: Dict[str, Any]) -> set:
    raw = item.get("roles")
    if isinstance(raw, str):
        raw = raw.split(",")
    if not isinstance(raw, (list, tuple)):
        return set()
    return {str(r).strip().lower() for r in raw if str(r or "").strip()}


def _prune(items: Dict[str, Any], hidden: set) -> Dict[str, Any]:
    """Entfernt die `hidden`-Eintraege samt Unterpunkten sowie Zweige, die dadurch leer wurden."""
    parent_of = {str(uid): str((item or {}).get("parent_guid") or "").strip() for uid, item in items.items() if isinstance(item, dict)}
    changed = True
    while changed:
        changed = False
        for uid, parent in parent_of.items():
            if uid not in hidden and parent in hidden:
                hidden.add(uid)
                changed = True

    visible = {uid: item for uid, item in items.items() if str(uid) not in hidden}

    # Zweige, die nur wegen des Filters leer wurden, ebenfalls ausblenden
    had_children = {p for p in parent_of.values() if p}
    changed = True
    while changed:
        changed = False
        remaining_parents = {str((item or {}).get("parent_guid") or "").strip() for item in visible.values() if isinstance(item, dict)}
        for uid in list(visible):
            if str(uid) in had_children and str(uid) not in remaining_parents:
                visible.pop(uid)
                changed = True
    return visible


def filter_menu_group_by_roles(items: Dict[str, Any], user_roles: set) -> Dict[str, Any]:
    """Blendet Einträge aus, deren `roles` (optional) keine Rolle des Benutzers enthalten.

    Ohne `roles` ist ein Eintrag für alle sichtbar; `superadmin` sieht alles. Untergeordnete Einträge eines
    ausgeblendeten Zweigs entfallen mit, ebenso Zweige, die durch das Filtern keine Einträge mehr haben.
    """
    if not isinstance(items, dict) or "superadmin" in user_roles:
        return items

    hidden = {
        str(uid) for uid, item in items.items()
        if isinstance(item, dict) and (needed := _item_roles(item)) and not (needed & user_roles)
    }
    if not hidden:
        return items
    return _prune(items, hidden)


def filter_menu_group_by_rights(items: Dict[str, Any], snapshot: access_service.AccessSnapshot) -> Dict[str, Any]:
    """Ebene E2: blendet Einträge aus, deren `right` (Stufe `level`, Standard `r`) die Sitzung nicht hat.

    Nur im Modus `enforce`; `audit` protokolliert die betroffenen Einträge, ohne etwas auszublenden. `superadmin` sieht alles.
    Zweige, die dadurch leer werden, entfallen mit.
    """
    if not isinstance(items, dict) or snapshot.unrestricted or snapshot.mode == "off":
        return items

    hidden = set()
    for uid, item in items.items():
        if not isinstance(item, dict):
            continue
        right = str(item.get("right") or "").strip().lower()
        level = str(item.get("level") or "r").strip().lower()
        if right and not snapshot.allows(right, level if level in ("r", "w") else "r"):
            hidden.add(str(uid))
            if snapshot.mode == "audit":
                access_service.record_violation(snapshot, f"menu:{item.get('label') or uid}", level, right, "level", "menu.item")
    if not hidden or snapshot.mode != "enforce":
        return items
    return _prune(items, hidden)


def _opened_app(item: Dict[str, Any]) -> Optional[str]:
    """Anwendungsschluessel (klein), wenn der Eintrag eine Anwendung oeffnet (`open_app_menu`), sonst None."""
    command = item.get("command")
    if not isinstance(command, dict) or command.get("handler") != "open_app_menu":
        return None
    params = command.get("params")
    name = str((params or {}).get("app_name") or "").strip().lower() if isinstance(params, dict) else ""
    return name or None


def filter_menu_group_by_apps(items: Dict[str, Any], available_apps) -> Dict[str, Any]:
    """Blendet Einträge aus, die eine nicht verfügbare Anwendung öffnen (Katalog, Mandantenfreigabe, Benutzerrecht).

    Zweige, die dadurch leer werden, entfallen mit. Die verfügbaren Anwendungen liefert `access_service` (`snapshot.apps`).
    """
    if not isinstance(items, dict):
        return items
    available = {str(a).strip().lower() for a in available_apps}
    hidden = {
        str(uid) for uid, item in items.items()
        if isinstance(item, dict) and (app := _opened_app(item)) is not None and app not in available
    }
    return _prune(items, hidden) if hidden else items


def _normalize_flag(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "ja", "y"}
    return False


def _is_template_menu(root_data: Any) -> bool:
    if not isinstance(root_data, dict):
        return False
    if "is_template" in root_data:
        return _normalize_flag(root_data.get("is_template"))
    if "IS_TEMPLATE" in root_data:
        return _normalize_flag(root_data.get("IS_TEMPLATE"))
    return False


def _normalize_guid(value: Any) -> str:
    return str(value or "").strip()


def _clone_template_items(
    template_items: Dict[str, Any],
    spacer_item: Dict[str, Any],
) -> Dict[str, Any]:
    """Klonen + einfügen von Template-Items an der Spacer-Position.

    - Alle Template-UIDs werden neu generiert (Mehrfach-Verwendung möglich).
    - Top-Level-Items (ohne parent_guid) werden auf die Parent-Ebene des Spacers gehoben.
    - Sortierung: spacer_sort + (template_sort / 10.0)
    """
    if not isinstance(template_items, dict):
        return {}

    spacer_parent = _normalize_guid(spacer_item.get("parent_guid")) or None
    spacer_sort_raw = spacer_item.get("sort_order")
    try:
        spacer_sort = float(spacer_sort_raw) if spacer_sort_raw is not None else 0.0
    except Exception:
        spacer_sort = 0.0

    uid_map: Dict[str, str] = {}
    for old_uid in template_items.keys():
        uid_map[str(old_uid)] = str(uuid.uuid4())

    cloned: Dict[str, Any] = {}

    for old_uid, item in template_items.items():
        if not isinstance(item, dict):
            continue

        old_uid_str = str(old_uid)
        new_uid = uid_map.get(old_uid_str) or str(uuid.uuid4())

        old_parent = _normalize_guid(item.get("parent_guid"))
        is_top_level = not old_parent

        if is_top_level:
            new_parent = spacer_parent
        else:
            new_parent = uid_map.get(old_parent)

        next_item = {**item}
        next_item["parent_guid"] = new_parent
        next_item["tooltip_ref"] = {"uid": old_uid_str}  # Der Tooltip gehört zum Eintrag des Template-Menüs, nicht zum Klon

        if is_top_level:
            try:
                tmpl_sort = float(item.get("sort_order") or 0)
            except Exception:
                tmpl_sort = 0.0
            next_item["sort_order"] = spacer_sort + (tmpl_sort / 10.0)

        cloned[new_uid] = next_item

    return cloned


def _normalize_menu_group(items: Dict[str, Any]) -> Dict[str, Any]:
    """Enforce menu invariants on a fully expanded group (incl. templates).

    Rules:
    - If an item has children, it must be SUBMENU and must not have a command.
    - If a SUBMENU has no children, it becomes BUTTON.
    - Missing type defaults to BUTTON.
    - SEPARATOR/SPACER stay unchanged.
    """
    if not isinstance(items, dict):
        return items

    def _is_separator_label(value: Any) -> bool:
        s = str(value or "").strip().upper()
        return s in {"SEPERATOR", "SEPARATOR"}

    parent_uids = set()
    for uid_key in items.keys():
        uid_str = str(uid_key).strip()
        if uid_str and _has_children(items, uid_str):
            parent_uids.add(uid_str)

    out: Dict[str, Any] = {}
    for uid_key, item in items.items():
        if not isinstance(item, dict):
            out[uid_key] = item
            continue

        uid_str = str(uid_key).strip()
        t = str(item.get("type") or "").strip().upper()

        if t in {"SEPARATOR", "SPACER"}:
            out[uid_key] = item
            continue

        next_item = {**item}
        if uid_str in parent_uids:
            next_item["type"] = "SUBMENU"
            if next_item.get("command") is not None:
                next_item["command"] = None
        else:
            if t == "SUBMENU":
                next_item["type"] = "BUTTON"
            elif not t:
                next_item["type"] = "BUTTON"

            if _is_separator_label(next_item.get("label")):
                next_item["type"] = "SEPARATOR"
                if next_item.get("command") is not None:
                    next_item["command"] = None

        out[uid_key] = next_item

    return out


class MenuCommandModel(BaseModel):
    handler: str = Field(..., min_length=1)
    params: Dict[str, Any] = Field(default_factory=dict)


class MenuLastNavigationState(BaseModel):
    menu_type: str = Field(..., description="start|app")
    app_name: Optional[str] = None
    command: Optional[MenuCommandModel] = None
    updated_at: Optional[str] = None


def _parse_jsonish(raw: Any) -> Dict[str, Any]:
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _validate_last_nav_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    menu_type = str((data or {}).get("menu_type") or "").strip().lower()
    if menu_type not in {"start", "app"}:
        raise HTTPException(status_code=400, detail="menu_type muss 'start' oder 'app' sein")

    app_name = data.get("app_name")
    app_name = str(app_name).strip() if app_name is not None else None
    if menu_type == "app" and not app_name:
        raise HTTPException(status_code=400, detail="app_name ist erforderlich wenn menu_type='app'")

    cmd = data.get("command")
    if cmd is not None and not isinstance(cmd, dict):
        raise HTTPException(status_code=400, detail="command muss ein Objekt sein")

    if isinstance(cmd, dict):
        handler = str(cmd.get("handler") or "").strip()
        if not handler:
            raise HTTPException(status_code=400, detail="command.handler fehlt")
        params = cmd.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise HTTPException(status_code=400, detail="command.params muss ein Objekt sein")
        cmd = {"handler": handler, "params": params}

    out: Dict[str, Any] = {
        "menu_type": menu_type,
        "app_name": app_name,
        "command": cmd,
        "updated_at": str(data.get("updated_at") or "").strip() or None,
    }
    return out


async def expand_templates(gruppe_items: Dict[str, Any], gruppe_name: str, system_pool) -> Dict[str, Any]:
    """
    Expandiert Template-Menüs (SPACER mit template_guid) in einer Gruppe.
    
    Args:
        gruppe_items: Dictionary mit Menu-Items einer Gruppe
        gruppe_name: Name der Gruppe (GRUND, ZUSATZ, VERTIKAL) für Template-Zugriff
        system_pool: Connection pool für sys_menudaten
        
    Returns:
        Expandierte Items mit eingefügten Templates
    """
    result = gruppe_items.copy()
    
    # Finde SPACER mit template_guid
    for _item_guid, item in list(gruppe_items.items()):
        if item.get("type") == "SPACER" and item.get("template_guid"):
            template_guid = item["template_guid"]

            try:
                # Lade Template-Menü mit PdvmCentralDatabase.load()
                template_menu = await PdvmCentralDatabase.load("sys_menudaten", template_guid, system_pool=system_pool)

                template_root = template_menu.get_value_by_group("ROOT")
                if not _is_template_menu(template_root):
                    logger.warning(f"⚠️ Menü {template_guid} ist kein Template (ROOT.is_template fehlt/false)")
                    continue

                # Template-Items werden aus TEMPLATE-Gruppe eingefügt
                template_items = template_menu.get_value_by_group("TEMPLATE") or {}
                if not isinstance(template_items, dict) or not template_items:
                    logger.warning(f"⚠️ Template {template_guid} hat keine TEMPLATE-Einträge")
                    continue

                # Einfügen an der Spacer-Position (neue UIDs, Parent+Sort Anpassung)
                cloned = _clone_template_items(template_items, item)
                for clone in cloned.values():
                    clone["tooltip_ref"]["menu"] = str(template_guid)
                result.update(cloned)

                logger.info(
                    f"✅ Template {template_guid} in {gruppe_name} expandiert: {len(template_items)} Items → {len(cloned)} Klone"
                )

            except Exception as e:
                logger.warning(f"⚠️ Template {template_guid} konnte nicht geladen werden: {e}")
    
    return result


async def attach_tooltips(gcs, menu_guid: str, language: Optional[str], *groups: Dict[str, Any]) -> None:
    """Setzt `tooltip` jedes Eintrags aus `sys_/msy_tooltipdaten` (Regel 1.27); der Mandantentext ersetzt den Systemtext.

    Die Gruppen sind bereits nach Rollen, Rechten und Anwendungen gefiltert; Klone von Template-Einträgen tragen den Tooltip ihrer
    Vorlage (`tooltip_ref`). Ein Fehler beim Laden der Tooltips lässt das Menü selbst unberührt.
    """
    entries = []
    targets: Dict[Tuple[str, str, Optional[str]], None] = {}
    for items in groups:
        for key, item in (items or {}).items():
            if not isinstance(item, dict):
                continue
            ref = item.pop("tooltip_ref", None) or {}
            item["tooltip"] = None  # nur der Tooltip aus den Hilfetabellen gilt
            try:
                uid = str(uuid.UUID(str(ref.get("uid") or key))).lower()
            except ValueError:
                continue
            target = ("menu_item", uid, str(ref.get("menu") or menu_guid))
            targets[target] = None
            entries.append((item, uid))
    if not targets:
        return
    try:
        texts = await help_service.resolve_tooltips(gcs, list(targets), language, visibility_checked=True)
    except Exception as exc:  # Tooltips sind optional
        logger.warning(f"Tooltips des Menüs {menu_guid} nicht geladen: {exc}")
        return
    for item, uid in entries:
        item["tooltip"] = texts.get(f"menu_item:{uid}")


@router.get("/start")
async def get_start_menu(
    current_user: dict = Depends(get_current_user),
    gcs = Depends(get_gcs_instance),
    language: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Lädt das Startmenü des Mandanten (Katalog `sys_anwendungen`, `asy_mandanten.CONFIG.START_MENU` überschreibt den Standard)

    Pipeline:
    1. Menü-GUID aus dem wirksamen Zugriff der Sitzung (`access_service`)
    2. Menü in PdvmCentralDatabase laden
    3. Pro Gruppe: get_value_by_group() → Template expandieren → nach Rollen und verfügbaren Anwendungen filtern

    Returns:
        {
            "GRUND": {...},
            "ZUSATZ": {...},
            "VERTIKAL": {...}
        }
    """
    try:
        # 1. Startmenü-GUID aus dem wirksamen Zugriff (Mandant, sonst Standard aus dem Anwendungskatalog)
        access = await access_service.get_access(gcs)
        menu_guid = access.start_menu
        if not menu_guid:
            raise HTTPException(
                status_code=404,
                detail="Kein Startmenü definiert. Bitte Administrator kontaktieren."
            )
        
        logger.info(f"📋 Lade Startmenü: {menu_guid} für User {gcs.user_guid}")
        
        # 2. Menü laden - Daten werden automatisch in Instanz geladen
        menu = await PdvmCentralDatabase.load("sys_menudaten", menu_guid, system_pool=gcs._system_pool)
        
        # 3. Gruppen einzeln holen
        grund = menu.get_value_by_group("GRUND")
        vertikal = menu.get_value_by_group("VERTIKAL")
        root = menu.get_value_by_group("ROOT")
        
        # Template-Expansion (mit Gruppen-Namen für korrekte Template-Zuordnung)
        grund = await expand_templates(grund, "GRUND", gcs._system_pool) if grund else {}
        vertikal = await expand_templates(vertikal, "VERTIKAL", gcs._system_pool) if vertikal else {}

        # Rollen am Menüeintrag (`roles`), nicht verfügbare Anwendungen, Rechte (`right`/`level`): Ausblenden serverseitig, vor der Normalisierung
        user_roles = session_roles(gcs)
        grund = filter_menu_group_by_rights(filter_menu_group_by_apps(filter_menu_group_by_roles(grund, user_roles), access.apps), access)
        vertikal = filter_menu_group_by_rights(filter_menu_group_by_apps(filter_menu_group_by_roles(vertikal, user_roles), access.apps), access)

        # Enforce invariants after expansion (parents become SUBMENU, commands stripped)
        grund = _normalize_menu_group(grund)
        vertikal = _normalize_menu_group(vertikal)
        await attach_tooltips(gcs, menu_guid, language, grund, vertikal)
        
        return {
            "uid": menu_guid,
            "name": "Startmenü",
            "menu_data": {
                "ROOT": root,
                "GRUND": grund,
                "VERTIKAL": vertikal
            }
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Fehler beim Laden des Startmenüs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/app/{app_name}")
async def get_app_menu(
    app_name: str,
    current_user: dict = Depends(get_current_user),
    gcs = Depends(get_gcs_instance),
    language: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Lädt ein App-Menü aus dem Anwendungskatalog (`sys_anwendungen`), wenn die Anwendung für die Sitzung verfügbar ist
    (aktiv, vom Mandanten freigegeben, Benutzerrecht `app.<name>`; `superadmin`: alle aktiven)
    
    Args:
        app_name: Name der Applikation (z.B. "PERSONALWESEN", "ADMINISTRATION")
        
    Returns:
        Menü-Struktur oder Fehler bei fehlender Berechtigung
    """
    try:
        access = await access_service.get_access(gcs)
        app_key = str(app_name or "").strip().lower()

        if not access.app_available(app_key):
            logger.warning(f"❌ Keine Berechtigung für {app_name}: User {gcs.user_guid}")
            return {
                "uid": None,
                "name": app_name,
                "menu_data": None,
                "error": "NO_PERMISSION",
                "message": f"Keine Berechtigung für {app_name}"
            }
        
        menu_guid = access.app_menus.get(app_key)
        
        if not menu_guid:
            logger.warning(f"❌ Kein Menü für {app_name}: User {gcs.user_guid}")
            return {
                "uid": None,
                "name": app_name,
                "menu_data": None,
                "error": "NO_MENU",
                "message": f"Kein Menü für {app_name} definiert"
            }
        
        logger.info(f"📋 Lade App-Menü: {app_name} → {menu_guid}")
        
        # Menü laden mit PdvmCentralDatabase.load()
        menu = await PdvmCentralDatabase.load("sys_menudaten", menu_guid, system_pool=gcs._system_pool)
        
        # Gruppen einzeln holen
        grund = menu.get_value_by_group("GRUND")
        vertikal = menu.get_value_by_group("VERTIKAL")
        root = menu.get_value_by_group("ROOT")
        
        # Template-Expansion
        grund = await expand_templates(grund, "GRUND", gcs._system_pool) if grund else {}
        vertikal = await expand_templates(vertikal, "VERTIKAL", gcs._system_pool) if vertikal else {}

        # Rollen am Menüeintrag (`roles`), nicht verfügbare Anwendungen, Rechte (`right`/`level`): Ausblenden serverseitig, vor der Normalisierung
        user_roles = session_roles(gcs)
        grund = filter_menu_group_by_rights(filter_menu_group_by_apps(filter_menu_group_by_roles(grund, user_roles), access.apps), access)
        vertikal = filter_menu_group_by_rights(filter_menu_group_by_apps(filter_menu_group_by_roles(vertikal, user_roles), access.apps), access)

        # Enforce invariants after expansion (parents become SUBMENU, commands stripped)
        grund = _normalize_menu_group(grund)
        vertikal = _normalize_menu_group(vertikal)
        await attach_tooltips(gcs, menu_guid, language, grund, vertikal)
        
        # DEBUG: Zeige was zurückgegeben wird
        logger.info(f"📤 API Response für {app_name}:")
        logger.info(f"   ROOT: {root}")
        logger.info(f"   GRUND: {len(grund)} Items")
        logger.info(f"   VERTIKAL: {len(vertikal)} Items")
        if vertikal:
            logger.info(f"   VERTIKAL Keys: {list(vertikal.keys())[:5]}...")  # Erste 5 Keys
        
        return {
            "uid": menu_guid,
            "name": app_name,
            "menu_data": {
                "ROOT": root,
                "GRUND": grund,
                "VERTIKAL": vertikal
            }
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Fehler beim Laden des App-Menüs {app_name}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/last-navigation", response_model=MenuLastNavigationState)
async def get_last_navigation(
    current_user: dict = Depends(get_current_user),
    gcs = Depends(get_gcs_instance),
) -> MenuLastNavigationState:
    """Liest die letzte Menü-Navigation des Users aus msy_systemsteuerung.

    Persistenz-Key:
    - Gruppe: user_guid
    - Feld: LAST_NAVIGATION
    - Wert: JSON-Objekt
      {menu_type:'start'|'app', app_name?:'...', command?:{handler,params}, updated_at?:'...'}
    """

    try:
        key = str(uuid.UUID(str(gcs.user_guid)))
    except Exception:
        raise HTTPException(status_code=500, detail="Ungültige user_guid in GCS")

    try:
        raw, _ = gcs.systemsteuerung.get_value(key, _SYS_FIELD_LAST_NAVIGATION, ab_zeit=gcs.stichtag)
    except Exception:
        raw = None

    if raw is None:
        return MenuLastNavigationState(menu_type="start", app_name=None, command=None, updated_at=None)

    data = _parse_jsonish(raw)
    try:
        validated = _validate_last_nav_payload(data)
    except HTTPException:
        # Falls alte/kaputte Daten drin sind, lieber leer zurückgeben
        return MenuLastNavigationState(menu_type="start", app_name=None, command=None, updated_at=None)

    return MenuLastNavigationState(**validated)


@router.put("/last-navigation", response_model=MenuLastNavigationState)
async def put_last_navigation(
    payload: MenuLastNavigationState,
    current_user: dict = Depends(get_current_user),
    gcs = Depends(get_gcs_instance),
) -> MenuLastNavigationState:
    """Speichert die letzte Menü-Navigation des Users in msy_systemsteuerung."""

    try:
        key = str(uuid.UUID(str(gcs.user_guid)))
    except Exception:
        raise HTTPException(status_code=500, detail="Ungültige user_guid in GCS")

    raw = payload.model_dump()
    validated = _validate_last_nav_payload(raw)

    # updated_at automatisch setzen, wenn nicht mitgegeben
    if not validated.get("updated_at"):
        from datetime import datetime, timezone

        validated["updated_at"] = datetime.now(timezone.utc).isoformat()

    gcs.systemsteuerung.set_value(key, _SYS_FIELD_LAST_NAVIGATION, validated, gcs.stichtag)
    await gcs.systemsteuerung.save_all_values()
    return MenuLastNavigationState(**validated)
