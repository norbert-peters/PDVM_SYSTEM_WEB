"""Schreib-Guard fuer Rechte, Rollen und Profile (Berechtigungskonzept Phase 1, Abschnitt 6).

Aufgerufen vom zentralen Schreibweg (`central_write_service`) mit der Session; ohne Session (Seed, Migration, interne Dienste)
gilt keine Einschraenkung.

| Tabelle                                                            | Wer darf schreiben                                              |
|--------------------------------------------------------------------|-----------------------------------------------------------------|
| `sys_rechte`, `sys_rollen`, `sys_dimensionen`, `sys_zugriffsprofile`| nur `superadmin`                                                |
| `asy_rechte` (Benutzer x Mandant)                                   | `superadmin`; `admin` nur im angemeldeten Mandanten (siehe unten)|
| `msy_security` (Profile des Mandanten)                              | `superadmin`; `admin` mit Recht `admin.profile`                 |

Der Admin vergibt in `asy_rechte` nur Mandantenrollen, deren `DELEGABLE_BY` eine seiner Rollen enthaelt (auch `admin`), nur
Profile des eigenen Mandanten, deren Berechtigungen nicht ueber seine eigenen hinausgehen, und entfernt nie den letzten `admin`
des Mandanten. Benutzer und Mandant eines Satzes sind nach dem Anlegen unveraenderlich.
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Dict, Iterable, Optional, Set

from app.core import access_records as ar
from app.core import access_service
from app.core.access_errors import AccessDeniedError
from app.core.pdvm_datenbank import PdvmDatabase

SUPERADMIN_TABLES = {ar.RIGHTS_TABLE, ar.ROLES_TABLE, ar.DIMENSIONS_TABLE, ar.PROFILE_TEMPLATE_TABLE, ar.APPLICATIONS_TABLE}
MANDANT_TABLE = "asy_mandanten"
MANDANT_ACCESS_FIELDS = ("APPS", "START_MENU", "ACCESS_MODE")  # in asy_mandanten.CONFIG: nur superadmin
# in asy_mandanten.MANDANT: nur superadmin (USER/CREDENTIAL darf der Admin im eigenen Mandanten, siehe _guard_mandant_connection)
CONNECTION_FIELDS = (
    "HOST", "PORT", "DATABASE", "SYSTEM_DB", "SYSTEM_DATABASE", "SYSTEM_HOST", "SYSTEM_PORT", "SYSTEM_USER", "SYSTEM_CREDENTIAL",
    "PASSWORD",
)
WATCHED_TABLES = SUPERADMIN_TABLES | {ar.USER_RIGHTS_TABLE, ar.PROFILE_TABLE, "asy_benutzer", "sys_benutzer", MANDANT_TABLE}
RESERVED_UIDS = {
    "00000000-0000-0000-0000-000000000000", "55555555-5555-5555-5555-555555555555", "66666666-6666-6666-6666-666666666666",
}


def is_watched(table_name: Any) -> bool:
    return str(table_name or "").strip().lower() in WATCHED_TABLES


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return str(value).strip() if value not in (None, "") else ""


def _roles(daten: Any) -> Set[str]:
    return set(access_service.parse_roles(_as_dict(_as_dict(daten).get("ACCESS")).get("ROLES")))


def _profiles(daten: Any) -> Set[str]:
    return {str(p).strip().lower() for p in (_as_dict(_as_dict(daten).get("ACCESS")).get("PROFILES") or []) if str(p).strip()}


async def _other_admins(mandant: str, uid: uuid.UUID) -> int:
    """Anzahl weiterer Saetze des Mandanten mit der Rolle `admin`."""
    condition = "daten @> '" + json.dumps({"ROOT": {"MANDANT": str(uuid.UUID(mandant))}, "ACCESS": {"ROLES": ["admin"]}}) + "'::jsonb"
    rows = await PdvmDatabase(ar.USER_RIGHTS_TABLE).get_all(where=f"{condition} AND COALESCE(historisch, 0) = 0")
    return sum(1 for row in rows if str(row.get("uid")).lower() != str(uid).lower())


async def _existing_profiles(gcs: Any, uids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    wanted = []
    for raw in uids:
        try:
            wanted.append(uuid.UUID(raw))
        except ValueError:
            raise AccessDeniedError(f"Profil-UID ungültig: {raw}")
    if not wanted:
        return {}
    db = PdvmDatabase(ar.PROFILE_TABLE, system_pool=getattr(gcs, "_system_pool", None), mandant_pool=getattr(gcs, "_mandant_pool", None))
    rows = await db.get_all(where=f"uid = ANY($1::uuid[]) AND {access_service.ACTIVE_ROWS}", params=(wanted,))
    return {str(r["uid"]).lower(): _as_dict(r.get("daten")) for r in rows}


def _check_within_own_rights(snapshot: access_service.AccessSnapshot, grants: Any, what: str) -> None:
    for grant in _as_dict(grants).values():
        grant = _as_dict(grant)
        right, level = str(grant.get("RIGHT") or ""), str(grant.get("LEVEL") or "")
        if not snapshot.allows(right, level):
            raise AccessDeniedError(f"{what}: Das Recht '{right}' ({level}) geht über die eigenen Rechte hinaus")


def _complete_profile_shell(daten: Dict[str, Any]) -> Dict[str, Any]:
    """Neues Profil ueber „Neuer Satz“ (Dialog): der eingegebene Name wird Schluessel, Vorgaben fuer Art, Herkunft und leere Berechtigungen."""
    out = dict(daten)
    root = dict(_as_dict(out.get("ROOT")))
    if not str(root.get("KEY") or "").strip() and str(root.get("SELF_NAME") or "").strip():
        root["KEY"] = str(root["SELF_NAME"]).strip()
        root.setdefault("KIND", "PROFILE")
        root.setdefault("ACTIVE", True)
        root.setdefault("SOURCE", "mandant")
    out["ROOT"] = root
    if not isinstance(out.get("GRANTS"), dict):
        out["GRANTS"] = {}
    return out


async def guard_write(*, table: str, uid: Any, new_daten: Dict[str, Any], old_daten: Optional[Dict[str, Any]], gcs: Any) -> Dict[str, Any]:
    """Prueft einen Schreibzugriff; liefert die zu speichernden Daten. Ohne Session keine Pruefung."""
    table = str(table or "").strip().lower()
    uid_obj = uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))
    guarded = SUPERADMIN_TABLES | {ar.USER_RIGHTS_TABLE, ar.PROFILE_TABLE, MANDANT_TABLE}
    if gcs is None or str(uid_obj) in RESERVED_UIDS or table not in guarded:
        return new_daten
    if table == ar.PROFILE_TABLE and old_daten is None:
        new_daten = _complete_profile_shell(new_daten)
    snapshot = await access_service.get_access(gcs)
    if snapshot.unrestricted:
        errors = _validate(table, new_daten)
        if errors:
            raise ValueError("; ".join(errors))
        return new_daten
    if table == MANDANT_TABLE:
        old_cfg = _as_dict(_as_dict(old_daten).get("CONFIG"))
        new_cfg = _as_dict(_as_dict(new_daten).get("CONFIG"))
        if any(old_cfg.get(f) != new_cfg.get(f) for f in MANDANT_ACCESS_FIELDS):
            raise AccessDeniedError("Anwendungsfreigabe, Startmenü und Zugriffsmodus eines Mandanten darf nur ein superadmin ändern")
        await _guard_mandant_connection(uid_obj, new_daten, old_daten, gcs)
        return new_daten
    if table in SUPERADMIN_TABLES:
        raise AccessDeniedError("Rechte, Rollen, Anwendungen und Vorlagen darf nur ein superadmin ändern")

    if table == ar.PROFILE_TABLE:
        if not snapshot.allows("admin.profile", "w"):
            raise AccessDeniedError("Keine Berechtigung für Zugriffsprofile")
        errors = ar.validate_profile(new_daten)
        if errors:
            raise ValueError("; ".join(errors))
        catalog = await access_service.load_catalog(getattr(gcs, "_system_pool", None))
        for grant in _as_dict(new_daten.get("GRANTS")).values():
            if catalog.rights and str(_as_dict(grant).get("RIGHT")) not in catalog.rights:
                raise ValueError(f"Unbekanntes Recht: {_as_dict(grant).get('RIGHT')}")
        _check_within_own_rights(snapshot, new_daten.get("GRANTS"), "Profil")
        return new_daten

    return await _guard_user_rights(uid_obj, new_daten, old_daten, gcs, snapshot)


async def _guard_mandant_connection(uid: uuid.UUID, new: Dict[str, Any], old: Optional[Dict[str, Any]], gcs: Any) -> None:
    """Verbindungsfelder des Mandantensatzes fuer Nicht-Superadmins.

    Server, Port, Datenbank und System-Datenbank aendert nur der superadmin (sonst koennte ein Admin seinen Mandanten auf eine
    fremde Datenbank umbiegen). Der Admin darf im angemeldeten Mandanten `USER` und `CREDENTIAL` aendern, wenn der Zugang zu
    seinem Mandanten gehoert und die Anmeldung an der Mandanten-Datenbank gelingt (Schutz vor dem Aussperren).
    """
    old_m, new_m = _as_dict(_as_dict(old).get("MANDANT")), _as_dict(_as_dict(new).get("MANDANT"))

    def changed(field: str) -> bool:
        return _text(old_m.get(field)) != _text(new_m.get(field))

    if any(changed(f) for f in CONNECTION_FIELDS):
        raise AccessDeniedError("Server, Port, Datenbank und System-Datenbank eines Mandanten darf nur ein superadmin ändern")
    if not (changed("USER") or changed("CREDENTIAL")):
        return
    mandant = str(getattr(gcs, "mandant_guid", "") or "").strip().lower()
    if str(uid).lower() != mandant:
        raise AccessDeniedError("Die Datenbankverbindung darf nur im angemeldeten Mandanten geändert werden")
    from app.core import credential_policy, credential_service, db_connection_check
    from app.core.connection_manager import ConnectionManager

    name = _text(new_m.get("CREDENTIAL"))
    if changed("CREDENTIAL") and name:
        decision = await credential_policy.decide_for(name, roles=set(access_service.roles_of(gcs)), mandant=mandant)
        if not decision.can_change:
            raise AccessDeniedError(decision.reason or "Dieser Zugang darf im Mandanten nicht verwendet werden")
    if not _as_dict(_as_dict(new).get("ROOT")).get("DB_CREATED_AT"):
        return
    await credential_service.ensure_fresh()
    try:
        _, config = ConnectionManager.resolve_mandant_connections(new_m)
    except ValueError as exc:
        raise ValueError(f"Verbindungstest nicht möglich, es wurde nichts gespeichert: {exc}")
    error = await db_connection_check.check_login(config)
    if error:
        raise ValueError(f"Verbindungstest fehlgeschlagen, es wurde nichts gespeichert: {error}")


async def _guard_user_rights(uid: uuid.UUID, new: Dict[str, Any], old: Optional[Dict[str, Any]], gcs: Any, snapshot: Any) -> Dict[str, Any]:
    if not snapshot.allows("admin.benutzer", "w"):
        raise AccessDeniedError("Keine Berechtigung für Benutzerrechte")
    mandant = str(getattr(gcs, "mandant_guid", "") or "").strip().lower()
    new_root, old_root = _as_dict(new.get("ROOT")), _as_dict(_as_dict(old).get("ROOT"))
    if str(new_root.get("MANDANT") or "").lower() != mandant:
        raise AccessDeniedError("Benutzerrechte dürfen nur für den angemeldeten Mandanten geändert werden")
    if old and (str(old_root.get("USER") or "").lower() != str(new_root.get("USER") or "").lower()
                or str(old_root.get("MANDANT") or "").lower() != mandant):
        raise AccessDeniedError("Benutzer und Mandant eines Rechtesatzes sind nach dem Anlegen unveränderlich")
    errors = ar.validate_user_rights(new)
    if errors:
        raise ValueError("; ".join(errors))
    if uid != uuid.UUID(ar.user_rights_uid(new_root.get("USER"), mandant)):
        raise AccessDeniedError("Die UID des Rechtesatzes passt nicht zu Benutzer und Mandant")

    catalog = await access_service.load_catalog(getattr(gcs, "_system_pool", None))
    old_roles, new_roles = _roles(old), _roles(new)
    for role in old_roles ^ new_roles:
        meta = catalog.roles.get(role)
        if meta is None or meta.get("scope") != "mandant":
            raise AccessDeniedError(f"Die Rolle '{role}' darf im Mandanten nicht vergeben werden")
        if not (set(meta.get("delegable_by") or []) & set(snapshot.roles)):
            raise AccessDeniedError(f"Die Rolle '{role}' darf nur ein superadmin vergeben")
    if "admin" in old_roles and "admin" not in new_roles and await _other_admins(mandant, uid) == 0:
        raise AccessDeniedError("Der letzte admin des Mandanten kann nicht entfernt werden")

    added = _profiles(new) - _profiles(old)
    if added:
        found = await _existing_profiles(gcs, added)
        for profile_uid in added:
            if profile_uid not in found:
                raise AccessDeniedError("Profil gehört nicht zum angemeldeten Mandanten")
            _check_within_own_rights(snapshot, found[profile_uid].get("GRANTS"), "Profil")
    return new


def _validate(table: str, daten: Dict[str, Any]) -> list:
    if table == ar.RIGHTS_TABLE:
        return ar.validate_right(daten)
    if table == ar.ROLES_TABLE:
        return ar.validate_role(daten)
    if table in (ar.PROFILE_TABLE, ar.PROFILE_TEMPLATE_TABLE):
        return ar.validate_profile(daten)
    if table == ar.USER_RIGHTS_TABLE:
        return ar.validate_user_rights(daten)
    if table == ar.APPLICATIONS_TABLE:
        return ar.validate_application(daten)
    return []


def guard_delete(gcs: Any, table: str) -> None:
    """Entfernen von Rechte-/Rollen-/Profil-Saetzen: nur `superadmin` (Entfernen eines Benutzers aus dem Mandanten folgt)."""
    if gcs is None or str(table or "").strip().lower() not in SUPERADMIN_TABLES | {ar.USER_RIGHTS_TABLE, ar.PROFILE_TABLE}:
        return
    snapshot = access_service.peek(gcs)
    if snapshot is not None and snapshot.unrestricted:
        return
    if "superadmin" not in access_service.roles_of(gcs):
        raise AccessDeniedError("Rechte, Rollen und Profile darf nur ein superadmin entfernen")


def after_write(table: str) -> None:
    """Rollen, Rechte, Profile oder Benutzer geaendert: alle Sitzungen bilden ihren Zugriff neu."""
    if is_watched(table):
        access_service.invalidate_access()
