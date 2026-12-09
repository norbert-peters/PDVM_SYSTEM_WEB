"""Zielprüfung und Sichtbarkeit für Hilfe und Tooltips (Regel 1.27, Spezifikation Abschnitt 8).

Ein Text wird nur geliefert, wenn der Benutzer das Ziel sehen darf. Wer die Hilfe pflegt (Recht `hilfe.system` oder `hilfe.mandant`
mit Stufe `w`, `superadmin`) sieht alle Ziele. Ohne Treffer antwortet die API wie bei einem nicht vorhandenen Satz (404).

| Ziel                      | Prüfung                                                                                          |
|---------------------------|--------------------------------------------------------------------------------------------------|
| `app`                     | Anwendung für die Sitzung verfügbar (`AccessSnapshot.app_available`)                              |
| `menu`                    | gehört das Menü zu Anwendungen des Katalogs, muss eine davon verfügbar sein                       |
| `menu_item`               | `roles`, `open_app_menu` und (im Modus `enforce`) `right` des Eintrags; Menü über `CONTEXT_UID`  |
| `dialog`/`view`/`frame`   | Leserecht auf die Tabelle des Ziels (nur im Modus `enforce`; sonst sichtbar)                     |
| `frame_tab`               | wie `frame` (Ziel-UID `<Frame-UID>:<Reiternummer>`)                                             |
| `control`/`action`        | Leserecht auf `CONTROL.TABLE` (wie oben)                                                         |
| `chapter`                 | sichtbar, außer das Kapitel trägt `ROOT.APP` (dann wie `app`)                                    |
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, Optional, Tuple

from app.core import access_service
from app.core.help_records import split_frame_tab
from app.core.pdvm_datenbank import PdvmDatabase

SOURCE_TABLES = {
    "control": "sys_control_dict",
    "action": "sys_control_dict",
    "frame": "sys_framedaten",
    "view": "sys_viewdaten",
    "dialog": "sys_dialogdaten",
    "app": "sys_anwendungen",
    "menu": "sys_menudaten",
}


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _db(table: str, gcs: Any) -> PdvmDatabase:
    return PdvmDatabase(table, system_pool=getattr(gcs, "_system_pool", None), mandant_pool=getattr(gcs, "_mandant_pool", None))


async def _source(gcs: Any, target_type: str, uid: str, memo: Optional[Dict[Tuple[str, str], Any]] = None) -> Optional[Dict[str, Any]]:
    """Datensatz des Ziels (`daten`) oder None; `memo` vermeidet doppelte Abfragen innerhalb eines Aufrufs."""
    key = (target_type, str(uid).lower())
    if memo is not None and key in memo:
        return memo[key]
    table = SOURCE_TABLES.get(target_type)
    data: Optional[Dict[str, Any]] = None
    if table:
        try:
            row = await _db(table, gcs).get_by_uid(uuid.UUID(uid))
        except ValueError:
            row = None
        data = _as_dict(row.get("daten")) if row else None
    if memo is not None:
        memo[key] = data
    return data


async def target_exists(gcs: Any, target_type: str, uid: str) -> bool:
    """Gibt es das Ziel? Kapitel und Menüeinträge sind frei bzw. nur über ihr Menü prüfbar und gelten hier als vorhanden."""
    if target_type in ("chapter", "menu_item"):
        return True
    if target_type == "frame_tab":
        target_type, uid = "frame", split_frame_tab(uid)[0]
    data = await _source(gcs, target_type, uid)
    if data is None:
        return False
    if target_type == "action":
        return str(_as_dict(data.get("CONTROL")).get("TYPE") or "").lower() == "action"
    return True


def table_of(target_type: str, data: Dict[str, Any]) -> str:
    """Datentabelle, an der das Leserecht hängt (leer = keine Tabellenprüfung)."""
    if target_type in ("control", "action"):
        return str(_as_dict(data.get("CONTROL")).get("TABLE") or "").strip().lower()
    root = _as_dict(data.get("ROOT"))
    if target_type == "frame":
        return str(root.get("ROOT_TABLE") or root.get("TABLE") or "").strip().lower()
    if target_type in ("view", "dialog"):
        return str(root.get("TABLE") or root.get("ROOT_TABLE") or "").strip().lower()
    return ""


def can_manage(snap: access_service.AccessSnapshot) -> bool:
    """Pflegt die Sitzung Hilfe (System oder Mandant)? Solche Benutzer sehen alle Ziele und Entwürfe ihres Bereichs."""
    return snap.unrestricted or snap.allows("hilfe.system", "w") or snap.allows("hilfe.mandant", "w")


def _table_visible(snap: access_service.AccessSnapshot, table: str) -> bool:
    if not table or snap.mode != "enforce":
        return True
    return access_service.table_decision(snap, table, "r")[0]


def _app_key_of(data: Dict[str, Any]) -> str:
    return str(_as_dict(data.get("ROOT")).get("KEY") or "").strip().lower()


def _menu_item_visible(snap: access_service.AccessSnapshot, roles: set, item: Dict[str, Any]) -> bool:
    needed = item.get("roles")
    if isinstance(needed, str):
        needed = needed.split(",")
    needed_set = {str(r).strip().lower() for r in (needed or []) if str(r or "").strip()}
    if needed_set and not (needed_set & roles) and "superadmin" not in roles:
        return False
    command = item.get("command")
    if isinstance(command, dict) and command.get("handler") == "open_app_menu":
        params = command.get("params")
        app = str((params or {}).get("app_name") or "").strip().lower() if isinstance(params, dict) else ""
        if app and not snap.app_available(app):
            return False
    right = str(item.get("right") or "").strip().lower()
    level = str(item.get("level") or "r").strip().lower()
    if right and snap.mode == "enforce" and not snap.allows(right, level if level in ("r", "w") else "r"):
        return False
    return True


def menu_item_of(menu: Any, item_uid: str) -> Dict[str, Any]:
    """Eintrag eines Menüsatzes in einer seiner Gruppen (`GRUND`, `VERTIKAL`, `TEMPLATE`, …); leer, wenn es ihn nicht gibt."""
    for group, items in _as_dict(menu).items():
        if group == "ROOT":
            continue
        item = _as_dict(_as_dict(items).get(item_uid))
        if item:
            return item
    return {}


async def can_see(
    gcs: Any, target_type: str, uid: str, *, context: Optional[str] = None, record_root: Optional[Dict[str, Any]] = None,
    memo: Optional[Dict[Tuple[str, str], Any]] = None,
) -> bool:
    """Darf die Sitzung das Ziel sehen? `record_root` ist `ROOT` des Hilfesatzes (für Kapitel), `context` die Menü-UID eines Menüeintrags."""
    snap = await access_service.get_access(gcs)
    if can_manage(snap):
        return True
    if target_type == "chapter":
        app = str(_as_dict(record_root).get("APP") or "").strip().lower()
        return not app or snap.app_available(app)
    if target_type == "menu_item":
        if not context:
            return False
        menu = await _source(gcs, "menu", context, memo)
        item = menu_item_of(menu, uid) if menu else {}
        roles = set(access_service.roles_of(gcs))
        return bool(item) and _menu_item_visible(snap, roles, item)
    if target_type == "frame_tab":
        target_type, uid = "frame", split_frame_tab(uid)[0]

    data = await _source(gcs, target_type, uid, memo)
    if data is None:
        return False
    if target_type == "app":
        return snap.app_available(_app_key_of(data))
    if target_type == "menu":
        apps = await access_service.load_applications(getattr(gcs, "_system_pool", None))
        owners = [key for key, meta in apps.items() if meta.get("menu") == str(uid).lower()]
        return not owners or any(snap.app_available(key) for key in owners)
    return _table_visible(snap, table_of(target_type, data))
