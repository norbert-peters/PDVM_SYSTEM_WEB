"""Wirksamer Zugriff einer Sitzung (docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md, Abschnitt 4.1).

Beim Mandantenwechsel (und danach hoechstens alle `ACCESS_TTL_SECONDS` oder nach einer Aenderung) wird einmal gebildet:

- **Systemrollen** (global): `asy_benutzer.PERMISSIONS.ROLES` mit Geltungsbereich `system` im Rollenkatalog (`sys_rollen`).
- **Mandantenrollen** und **Profile**: Satz `asy_rechte` (Benutzer x Mandant). Fehlt er (noch nicht migriert), gelten die
  Mandantenrollen aus `PERMISSIONS.ROLES` weiter (Legacy-Rueckfall); ist der Katalog leer, bleibt alles wie bisher global.
- **Rechte**: implizite Rechte der Rollen und Berechtigungen der Profile (`msy_security`), je Recht die hoechste Stufe.

Das Ergebnis liegt als `gcs.access` in der Sitzung. Die Pruefungen danach sind reine Speicherzugriffe. `superadmin` ist `unrestricted`. Aenderungen an Rollen, Rechten, Profilen oder `asy_rechte` rufen `invalidate_access()`.

Seit Phase 3 gehoert dazu die Tabellenpruefung (Ebene E3): `require_table(gcs, tabelle, stufe)` ist die eine Pruefstelle der Benutzereinstiege
(Modus `off`/`audit`/`enforce` aus `CONFIG.ACCESS_MODE`; Tabelle ohne Recht gesperrt; Verstoesse im Audit-Protokoll).
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, List, Mapping, Optional, Tuple

from app.core import access_records as ar
from app.core.access_errors import AccessDeniedError
from app.core.pdvm_datenbank import PdvmDatabase

logger = logging.getLogger(__name__)

ACCESS_TTL_SECONDS = 60.0
CATALOG_TTL_SECONDS = 60.0
ACTIVE_ROWS = "COALESCE(historisch, 0) = 0 AND (gilt_bis IS NULL OR gilt_bis > now())"
ROLE_ALIASES = {"developer": "develop", "man_admin": "admin"}  # Altschreibweisen (Migration, Konzept 11.4)
LEGACY_SYSTEM_ROLES = frozenset({"superadmin", "develop", "overlay", "vorlagen", "delmand"})

_epoch = 0
_catalog_cache: Dict[int, Tuple[float, int, "Catalog"]] = {}
_apps_cache: Dict[int, Tuple[float, int, Dict[str, Dict[str, Any]]]] = {}


def invalidate_access() -> None:
    """Rollen, Rechte, Profile oder Benutzerrechte wurden geaendert: Sitzungen bilden ihren Zugriff neu."""
    global _epoch
    _epoch += 1
    _catalog_cache.clear()
    _apps_cache.clear()


@dataclass(frozen=True)
class Catalog:
    roles: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)  # key -> {scope, implies, rights, delegable_by}
    rights: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)  # key -> {kind, tables}
    dimensions: Mapping[str, Mapping[str, Mapping[str, Any]]] = field(default_factory=dict)  # Dimension -> Tabelle -> {PATH | INHERIT_FROM, VIA_PATH}

    @property
    def empty(self) -> bool:
        return not self.roles

    def table_dimensions(self) -> Dict[str, FrozenSet[str]]:
        """Tabelle -> Dimensionen, die fuer sie gelten (eigenes Quellfeld oder vererbt)."""
        out: Dict[str, set] = {}
        for dim, tables in self.dimensions.items():
            for table in tables:
                out.setdefault(str(table), set()).add(dim)
        return {t: frozenset(d) for t, d in out.items()}

    def scope_of(self, role: str) -> str:
        """Unbekannte Rollen bleiben global (wie bisher)."""
        return str((self.roles.get(role) or {}).get("scope") or "system")

    def table_rights(self) -> Dict[str, str]:
        """Tabelle -> Rechteschluessel (eine Tabelle haengt an hoechstens einem Recht)."""
        out: Dict[str, str] = {}
        for key, meta in self.rights.items():
            for table in meta.get("tables") or ():
                out.setdefault(str(table), key)
        return out


@dataclass(frozen=True)
class Grant:
    right: str
    level: str
    scope: Mapping[str, Tuple[Any, ...]]


@dataclass(frozen=True)
class AccessSnapshot:
    version: int
    built_at: float
    user: str
    mandant: str
    system_roles: FrozenSet[str]
    mandant_roles: FrozenSet[str]
    roles: FrozenSet[str]  # System- und Mandantenrollen inklusive eingeschlossener Rollen
    rights: Mapping[str, str]  # Recht -> hoechste Stufe
    grants: Tuple[Grant, ...]  # Berechtigungen aus Profilen (Datenbereiche: Phase 4)
    profiles: Tuple[str, ...]
    unrestricted: bool  # superadmin
    legacy: bool  # kein Satz asy_rechte: Mandantenrollen stammen aus PERMISSIONS.ROLES
    mode: str  # ACCESS_MODE: off | audit | enforce
    apps: FrozenSet[str] = frozenset()  # fuer die Sitzung verfuegbare Anwendungen (Schluessel, klein)
    app_menus: Mapping[str, str] = field(default_factory=dict)  # Anwendung -> Menue-GUID (nur verfuegbare)
    start_menu: str = ""  # Menue-GUID des Startmenues (Mandant ueberschreibt den Standard)
    table_rights: Mapping[str, str] = field(default_factory=dict)  # Tabelle -> Rechteschluessel (Katalog `sys_rechte.TABLES`)
    catalog_active: bool = False  # Rollen-/Rechtekatalog vorhanden; ohne ihn gibt es keine Tabellenpruefung (alte Rollenlogik)
    role_rights: Mapping[str, str] = field(default_factory=dict)  # Rechte allein aus Rollen (ohne Datenbereich)
    table_dimensions: Mapping[str, FrozenSet[str]] = field(default_factory=dict)  # Tabelle -> Dimensionen (Datenbereiche, Phase 4)

    def has_role(self, role: str) -> bool:
        return role in self.roles

    def level_of(self, right: str) -> str:
        return "w" if self.unrestricted else str(self.rights.get(right) or "")

    def allows(self, right: str, level: str = "r") -> bool:
        return self.unrestricted or ar.level_allows(self.rights.get(right), level)

    def app_available(self, app_name: Any) -> bool:
        return str(app_name or "").strip().lower() in self.apps


# --- Hilfen -----------------------------------------------------------------------------------------------------------

def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def parse_roles(value: Any) -> List[str]:
    """Rollenliste (Liste oder CSV), klein geschrieben, Altschreibweisen abgebildet, ohne Doppelte."""
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, (list, tuple, set)):
        return []
    out: List[str] = []
    for item in value:
        role = str(item or "").strip().lower()
        role = ROLE_ALIASES.get(role, role)
        if role and role not in out:
            out.append(role)
    return out


def _implied(roles: Iterable[str], catalog: Catalog) -> set:
    result, queue = set(roles), list(roles)
    while queue:
        for implied in parse_roles((catalog.roles.get(queue.pop()) or {}).get("implies")):
            if implied not in result:
                result.add(implied)
                queue.append(implied)
    return result


def _scope_tuple(scope: Any) -> Dict[str, Tuple[Any, ...]]:
    out: Dict[str, Tuple[Any, ...]] = {}
    for dim, values in _as_dict(scope).items():
        out[str(dim)] = tuple(tuple(sorted(v.items())) if isinstance(v, dict) else v for v in (values or []))
    return out


# --- Katalog ----------------------------------------------------------------------------------------------------------

async def load_catalog(system_pool: Any) -> Catalog:
    """Rollen und Rechte aus dem System (gecacht). Fehlen die Tabellen, ist der Katalog leer (alte Rollenlogik)."""
    hit = _catalog_cache.get(id(system_pool))
    if hit and hit[1] == _epoch and time.monotonic() - hit[0] < CATALOG_TTL_SECONDS:
        return hit[2]
    roles: Dict[str, Dict[str, Any]] = {}
    rights: Dict[str, Dict[str, Any]] = {}
    dimensions: Dict[str, Dict[str, Dict[str, Any]]] = {}
    try:
        for row in await PdvmDatabase(ar.ROLES_TABLE, system_pool=system_pool).get_all(where=ACTIVE_ROWS):
            daten = _as_dict(row.get("daten"))
            root = _as_dict(daten.get("ROOT"))
            key = str(root.get("KEY") or "").strip().lower()
            if key and root.get("ACTIVE") is not False:
                roles[key] = {
                    "scope": root.get("SCOPE") or "system", "implies": parse_roles(root.get("IMPLIES")),
                    "delegable_by": parse_roles(root.get("DELEGABLE_BY")), "rights": dict(_as_dict(daten.get("RIGHTS"))),
                    "labels": {lang: str(_as_dict(daten.get(lang)).get("LABEL") or "") for lang in ar.LANGUAGES},
                }
        for row in await PdvmDatabase(ar.RIGHTS_TABLE, system_pool=system_pool).get_all(where=ACTIVE_ROWS):
            daten = _as_dict(row.get("daten"))
            root = _as_dict(daten.get("ROOT"))
            key = str(root.get("KEY") or "").strip().lower()
            if key and root.get("ACTIVE") is not False:
                rights[key] = {
                    "kind": root.get("KIND"), "tables": [str(t) for t in (root.get("TABLES") or [])],
                    "labels": {lang: str(_as_dict(daten.get(lang)).get("LABEL") or "") for lang in ar.LANGUAGES},
                }
    except Exception as exc:  # Tabellen noch nicht angelegt (vor dem Seed) oder kein Systempool
        logger.info("Rollen-/Rechtekatalog nicht lesbar, es gilt die bisherige Rollenlogik: %s", exc)
        roles, rights = {}, {}
    try:
        for row in await PdvmDatabase(ar.DIMENSIONS_TABLE, system_pool=system_pool).get_all(where=ACTIVE_ROWS):
            daten = _as_dict(row.get("daten"))
            root = _as_dict(daten.get("ROOT"))
            key = str(root.get("KEY") or "").strip().upper()
            if key and root.get("ACTIVE") is not False:
                dimensions[key] = {str(t).strip().lower(): dict(_as_dict(cfg)) for t, cfg in _as_dict(daten.get("TABLES")).items()}
    except Exception as exc:  # ohne Dimensionen gibt es keine Datenbereiche, Rollen und Rechte gelten trotzdem
        logger.info("Dimensionskatalog nicht lesbar: %s", exc)
        dimensions = {}
    catalog = Catalog(roles, rights, dimensions)
    _catalog_cache[id(system_pool)] = (time.monotonic(), _epoch, catalog)
    return catalog


async def load_applications(system_pool: Any) -> Dict[str, Dict[str, Any]]:
    """Anwendungskatalog `sys_anwendungen` (gecacht): Schluessel -> {kind, menu, right, default_enabled, sort}; nur aktive Saetze."""
    hit = _apps_cache.get(id(system_pool))
    if hit and hit[1] == _epoch and time.monotonic() - hit[0] < CATALOG_TTL_SECONDS:
        return hit[2]
    out: Dict[str, Dict[str, Any]] = {}
    try:
        for row in await PdvmDatabase(ar.APPLICATIONS_TABLE, system_pool=system_pool).get_all(where=ACTIVE_ROWS):
            root = _as_dict(_as_dict(row.get("daten")).get("ROOT"))
            key = str(root.get("KEY") or "").strip().lower()
            if key and root.get("ACTIVE") is not False and root.get("KIND") in ar.APPLICATION_KINDS:
                out[key] = {
                    "kind": root.get("KIND"), "menu": str(root.get("MENU") or "").strip().lower(), "right": str(root.get("RIGHT") or ""),
                    "default_enabled": root.get("DEFAULT_ENABLED") is not False, "sort": root.get("SORT") or 100,
                }
    except Exception as exc:  # Tabelle noch nicht angelegt
        logger.info("Anwendungskatalog nicht lesbar: %s", exc)
        out = {}
    _apps_cache[id(system_pool)] = (time.monotonic(), _epoch, out)
    return out


def resolve_applications(
    applications: Mapping[str, Mapping[str, Any]], mandant_config: Mapping[str, Any], *, unrestricted: bool, can_use,
) -> Tuple[FrozenSet[str], Dict[str, str], str]:
    """Verfuegbare Anwendungen, ihre Menues und das Startmenue.

    Eine Anwendung ist verfuegbar, wenn sie im Katalog aktiv, vom Mandanten freigegeben (`CONFIG.APPS`, sonst
    `DEFAULT_ENABLED`) und dem Benutzer zugelassen ist (Recht `app.<key>`, Stufe `r`). `superadmin` sieht alle aktiven.
    """
    enabled = _as_dict(mandant_config.get("APPS"))
    apps: set = set()
    menus: Dict[str, str] = {}
    for key, meta in applications.items():
        if meta.get("kind") != "app":
            continue
        mandant_ok = enabled.get(key, enabled.get(key.upper(), meta.get("default_enabled", True))) is not False
        if unrestricted or (mandant_ok and can_use(meta.get("right") or f"app.{key}")):
            apps.add(key)
            menus[key] = str(meta.get("menu") or "")
    start = str(mandant_config.get("START_MENU") or "").strip().lower() or str((applications.get("start") or {}).get("menu") or "")
    return frozenset(apps), menus, start


# --- Aufbau -----------------------------------------------------------------------------------------------------------

def compose(
    *, user: str, mandant: str, legacy_roles: Iterable[str], rights_row: Optional[Mapping[str, Any]], profiles: Iterable[Mapping[str, Any]],
    catalog: Catalog, mode: str = ar.DEFAULT_ACCESS_MODE, applications: Optional[Mapping[str, Mapping[str, Any]]] = None,
    mandant_config: Optional[Mapping[str, Any]] = None,
) -> AccessSnapshot:
    """Reine Zusammenfuehrung (testbar ohne Datenbank)."""
    legacy = parse_roles(list(legacy_roles))
    if catalog.empty:
        system_roles, mandant_roles, is_legacy = set(legacy), set(), True
    else:
        system_roles = {r for r in legacy if catalog.scope_of(r) == "system"}
        legacy_mandant = {r for r in legacy if catalog.scope_of(r) == "mandant"}
        if rights_row is None:
            mandant_roles, is_legacy = legacy_mandant, True
        else:
            access = _as_dict(rights_row.get("ACCESS"))
            mandant_roles = {r for r in parse_roles(access.get("ROLES")) if catalog.scope_of(r) == "mandant"}
            is_legacy = False

    roles = _implied(system_roles | mandant_roles, catalog)
    rights: Dict[str, str] = {}
    for role in roles:
        for key, level in _as_dict((catalog.roles.get(role) or {}).get("rights")).items():
            rights[key] = ar.max_level(rights.get(key), level)
    role_rights = dict(rights)  # ohne Datenbereich: Rechte aus Rollen gelten fuer alle Saetze
    grants: List[Grant] = []
    profile_uids: List[str] = []
    for profile in profiles:
        root = _as_dict(profile.get("ROOT"))
        profile_uids.append(str(root.get("SELF_GUID") or ""))
        for grant in _as_dict(profile.get("GRANTS")).values():
            grant = _as_dict(grant)
            key, level = str(grant.get("RIGHT") or ""), str(grant.get("LEVEL") or "")
            if key and level in ar.LEVELS:
                rights[key] = ar.max_level(rights.get(key), level)
                grants.append(Grant(key, level, _scope_tuple(grant.get("SCOPE"))))

    config = _as_dict(mandant_config)
    mode = str(config.get("ACCESS_MODE") or mode).strip().lower()
    unrestricted = "superadmin" in roles
    apps, app_menus, start_menu = resolve_applications(
        applications or {}, config, unrestricted=unrestricted,
        can_use=lambda right: ar.level_allows(rights.get(right), "r"),
    )

    return AccessSnapshot(
        version=_epoch, built_at=time.monotonic(), user=str(user).lower(), mandant=str(mandant).lower(),
        system_roles=frozenset(system_roles), mandant_roles=frozenset(mandant_roles), roles=frozenset(roles),
        rights=dict(rights), grants=tuple(grants), profiles=tuple(profile_uids),
        unrestricted=unrestricted, legacy=is_legacy, mode=mode if mode in ar.ACCESS_MODES else ar.DEFAULT_ACCESS_MODE,
        apps=apps, app_menus=app_menus, start_menu=start_menu,
        table_rights=catalog.table_rights(), catalog_active=not catalog.empty,
        role_rights=role_rights, table_dimensions=catalog.table_dimensions(),
    )


def _profile_uids(rights_row: Optional[Mapping[str, Any]]) -> List[uuid.UUID]:
    out: List[uuid.UUID] = []
    for raw in _as_dict((rights_row or {}).get("ACCESS")).get("PROFILES") or []:
        try:
            out.append(uuid.UUID(str(raw)))
        except ValueError:
            continue
    return out


def _config_of(gcs: Any, fresh: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """`CONFIG` des Mandanten: frisch aus der DB, ersatzweise aus den Sitzungsdaten."""
    try:
        data = _as_dict(fresh) or _as_dict(getattr(getattr(gcs, "mandant", None), "data", None))
        return _as_dict(data.get("CONFIG"))
    except Exception:
        return {}


async def build_access(gcs: Any) -> AccessSnapshot:
    user_uid, mandant_uid = uuid.UUID(str(gcs.user_guid)), uuid.UUID(str(gcs.mandant_guid))
    catalog = await load_catalog(getattr(gcs, "_system_pool", None))

    user_row = await PdvmDatabase("asy_benutzer").get_by_uid(user_uid)
    user_daten = _as_dict((user_row or {}).get("daten")) or _as_dict(getattr(getattr(gcs, "benutzer", None), "data", None))
    legacy_roles = _as_dict(user_daten.get("PERMISSIONS")).get("ROLES")

    rights_row = None
    profiles: List[Mapping[str, Any]] = []
    if not catalog.empty:
        try:
            row = await PdvmDatabase(ar.USER_RIGHTS_TABLE).get_by_uid(uuid.UUID(ar.user_rights_uid(user_uid, mandant_uid)))
            rights_row = _as_dict((row or {}).get("daten")) or None
            wanted = _profile_uids(rights_row)
            if wanted:
                db = PdvmDatabase(ar.PROFILE_TABLE, system_pool=gcs._system_pool, mandant_pool=getattr(gcs, "_mandant_pool", None))
                rows = await db.get_all(where=f"uid = ANY($1::uuid[]) AND {ACTIVE_ROWS}", params=(wanted,))
                profiles = [_as_dict(r.get("daten")) for r in rows]
        except Exception as exc:  # asy_rechte/msy_security fehlen noch: Legacy-Rueckfall
            logger.info("Benutzerrechte nicht lesbar, Legacy-Rueckfall: %s", exc)
            rights_row, profiles = None, []

    mandant_row = None
    try:
        mandant_row = await PdvmDatabase("asy_mandanten").get_by_uid(mandant_uid)
    except Exception as exc:
        logger.info("Mandantendaten nicht frisch lesbar, Sitzungsdaten gelten: %s", exc)
    applications = await load_applications(getattr(gcs, "_system_pool", None))

    return compose(user=str(user_uid), mandant=str(mandant_uid), legacy_roles=parse_roles(legacy_roles) or [],
                   rights_row=rights_row, profiles=profiles, catalog=catalog, applications=applications,
                   mandant_config=_config_of(gcs, _as_dict((mandant_row or {}).get("daten"))))


# --- Zugriff fuer Aufrufer ----------------------------------------------------------------------------------------------

def peek(gcs: Any) -> Optional[AccessSnapshot]:
    snap = getattr(gcs, "access", None)
    return snap if isinstance(snap, AccessSnapshot) else None


def _fresh(snap: Optional[AccessSnapshot]) -> bool:
    return snap is not None and snap.version == _epoch and time.monotonic() - snap.built_at < ACCESS_TTL_SECONDS


async def get_access(gcs: Any, *, force: bool = False) -> AccessSnapshot:
    snap = peek(gcs)
    if not force and _fresh(snap):
        return snap  # type: ignore[return-value]
    snap = await build_access(gcs)
    try:
        gcs.access = snap
    except Exception:
        pass
    return snap


def roles_of(gcs: Any) -> set:
    """Wirksame Rollen der Sitzung (synchron): Snapshot, sonst die Rollen aus den Benutzerdaten."""
    snap = peek(gcs)
    if snap is not None:
        return set(snap.roles)
    data = _as_dict(getattr(getattr(gcs, "benutzer", None), "data", None))
    return set(parse_roles(_as_dict(data.get("PERMISSIONS")).get("ROLES")))


# --- Tabellenzugriff (Ebene E3, Konzept 4.2) -----------------------------------------------------------------------------

# Benutzersaetze pruefen `user_access` (Phase 0: eigener Satz, Admin nur Benutzer des Mandanten); eine Tabellenstufe ersetzt das nicht.
TABLE_CHECK_EXEMPT = frozenset({"asy_benutzer", "sys_benutzer"})
AUDIT_LIMIT = 300
_audit: Dict[Tuple[str, str, str, str, str], Dict[str, Any]] = {}


def table_decision(snap: AccessSnapshot, table: Any, level: str = "r") -> Tuple[bool, str, str]:
    """(erlaubt, Recht, Grund) fuer den Zugriff der Sitzung auf eine Tabelle, unabhaengig vom Modus.

    Eine Tabelle ohne Zuordnung im Rechtekatalog ist gesperrt (E3). Ohne Katalog (alte Rollenlogik) und fuer `superadmin`
    gibt es keine Einschraenkung.
    """
    name = str(table or "").strip().lower()
    if snap.unrestricted or not snap.catalog_active or name in TABLE_CHECK_EXEMPT:
        return True, "", ""
    right = snap.table_rights.get(name, "")
    if not right:
        return False, "", "unmapped"
    if snap.allows(right, level):
        return True, right, ""
    return False, right, "level"


def table_level(snap: AccessSnapshot, table: Any) -> str:
    """Hoechste Stufe der Sitzung auf der Tabelle: `w`, `r` oder `` (gesperrt)."""
    for level in ("w", "r"):
        if table_decision(snap, table, level)[0]:
            return level
    return ""


def record_violation(snap: AccessSnapshot, table: str, level: str, right: str, reason: str, action: str) -> None:
    """Verstoss im Protokoll vermerken (je Benutzer, Mandant, Tabelle, Stufe und Aktion einmal, mit Zaehler)."""
    key = (snap.user, snap.mandant, table, level, action)
    entry = _audit.get(key)
    if entry is None:
        if len(_audit) >= AUDIT_LIMIT:
            _audit.pop(next(iter(_audit)))
        entry = _audit[key] = {
            "user": snap.user, "mandant": snap.mandant, "table": table, "level": level, "right": right, "reason": reason,
            "action": action, "count": 0, "mode": snap.mode,
        }
        logger.warning("ACCESS_AUDIT mode=%s user=%s mandant=%s table=%s level=%s right=%s reason=%s action=%s",
                       snap.mode, snap.user, snap.mandant, table, level, right or "-", reason, action or "-")
    entry["count"] += 1
    entry["mode"] = snap.mode
    entry["last_at"] = time.time()


def audit_entries() -> List[Dict[str, Any]]:
    """Protokollierte Verstoesse (audit und enforce), neueste zuerst."""
    return sorted((dict(e) for e in _audit.values()), key=lambda e: e.get("last_at", 0), reverse=True)


def clear_audit() -> None:
    _audit.clear()


async def require_table(gcs: Any, table: Any, level: str = "r", *, action: str = "") -> None:
    """Prueft den Zugriff der Sitzung auf eine Tabelle (die eine Stelle fuer E3, alle Benutzereinstiege rufen sie).

    `ACCESS_MODE` des Mandanten: `off` prueft nichts, `audit` protokolliert Verstoesse ohne zu blockieren, `enforce` verweigert
    (`AccessDeniedError`, 403). Ohne Sitzung (Seeds, Migration, interne Dienste) gibt es keine Pruefung.
    """
    if gcs is None:
        return
    snap = await get_access(gcs)
    if snap.mode == "off":
        return
    allowed, right, reason = table_decision(snap, table, level)
    if allowed:
        return
    name = str(table or "").strip().lower()
    record_violation(snap, name, level, right, reason, action)
    if snap.mode != "enforce":
        return
    if reason == "unmapped":
        raise AccessDeniedError(f"Keine Berechtigung: Tabelle {name} ist keinem Recht zugeordnet (gesperrt)")
    raise AccessDeniedError(f"Keine Berechtigung: Recht {right} ({'Zugriff' if level == 'w' else 'lesen'}) für Tabelle {name} fehlt")


def effective_table_level(gcs: Any, table: Any) -> str:
    """Stufe fuer die Oberflaeche (`meta.access_level`): ausserhalb von `enforce` immer `w` (Verhalten wie bisher)."""
    snap = peek(gcs)
    if snap is None or snap.mode != "enforce":
        return "w"
    return table_level(snap, table)


async def list_rights(gcs: Any) -> List[Dict[str, Any]]:
    """Rechtekatalog fuer Auswahlfelder (Menue-Editor, Profile): Schluessel, Art, Bezeichnungen."""
    catalog = await load_catalog(getattr(gcs, "_system_pool", None))
    return [
        {"key": key, "kind": meta.get("kind"), "labels": dict(meta.get("labels") or {})}
        for key, meta in sorted(catalog.rights.items())
    ]


async def ensure_mandant_profiles(*, system_pool: Any, mandant_pool: Any, mandant_uid: Any) -> int:
    """Profilvorlagen (`sys_zugriffsprofile`) einmalig als Zugriffsprofile in den Mandanten (`msy_security`) kopieren.

    Vorhandene Profile (gleiche UID je Mandant und Schluessel) bleiben unveraendert, auch wenn der Mandant sie angepasst hat.
    """
    from app.core.central_write_service import create_record_central
    from app.core.pdvm_datetime import now_pdvm_str

    templates = await PdvmDatabase(ar.PROFILE_TEMPLATE_TABLE, system_pool=system_pool).get_all(where=ACTIVE_ROWS)
    db = PdvmDatabase(ar.PROFILE_TABLE, system_pool=system_pool, mandant_pool=mandant_pool)
    copied, stamp = 0, now_pdvm_str()
    for row in templates:
        template = _as_dict(row.get("daten"))
        key = str(_as_dict(template.get("ROOT")).get("KEY") or "")
        if not key:
            continue
        uid = uuid.UUID(ar.profile_uid(mandant_uid, key))
        if await db.get_by_uid(uid) is not None:
            continue
        daten = ar.build_mandant_profile(mandant_uid, template, stamp)
        await create_record_central(table_name=ar.PROFILE_TABLE, uid=uid, daten=daten, name=key, system_pool=system_pool, mandant_pool=mandant_pool)
        copied += 1
    return copied
