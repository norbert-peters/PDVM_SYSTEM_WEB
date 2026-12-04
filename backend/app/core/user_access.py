"""Zugriff auf Benutzersaetze (`asy_benutzer`) - Berechtigungskonzept, Phase 0.

Spezifikation: docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md (Abschnitte 6 und 8).

Regeln (Rollenquelle ist ausschliesslich `PERMISSIONS.ROLES`, `security.normalized_roles`):

- `superadmin` ist nicht eingeschraenkt.
- `admin` sieht und pflegt nur Benutzer, die den **angemeldeten Mandanten** in `MANDANTEN.LIST` haben.
- Jeder Benutzer darf seinen eigenen Satz sehen und die Gruppen ausserhalb von `PERMISSIONS`, `MANDANTEN` und `SECURITY` aendern.
- `PERMISSIONS` (Rollen) und `MANDANTEN` (Mandantenzuordnung) aendert nur `superadmin`. Die mandantenbezogene Rollenvergabe
  durch den Admin folgt mit `asy_rechte` (Phase 1).
- Neue Benutzer legen `admin` und `superadmin` an; ein vom Admin angelegter Benutzer gehoert nur dem eigenen Mandanten und
  hat keine Rollen.

Die Funktionen sind reine Pruefungen ohne Datenbankzugriff; die Aufrufer (zentraler Schreibweg, Dialog, View) laden die Saetze.
"""
from __future__ import annotations

import copy
import json
import uuid
from typing import Any, Dict, Optional, Set

from app.core.access_errors import AccessDeniedError
from app.core.security import session_roles as security_session_roles

USER_TABLES = {"asy_benutzer", "sys_benutzer"}
SELF_LOCKED_GROUPS = ("SECURITY",)
NO_PASSWORD = ""  # leerer Hash: `verify_password` lehnt ihn ab, das Konto ist bis zur Aktivierung nicht nutzbar


def is_activated(user_row: Any) -> bool:
    """Hat der Benutzer ein Passwort (Spalte `passwort`)? Neue Benutzer sind bis zur Aktivierung durch den admin nicht aktiviert."""
    return bool(str((user_row or {}).get("passwort") or "").strip())


def is_user_table(table_name: Any) -> bool:
    return str(table_name or "").strip().lower() in USER_TABLES


def session_roles(gcs: Any) -> Set[str]:
    return security_session_roles(gcs)


def is_superadmin(gcs: Any) -> bool:
    return "superadmin" in session_roles(gcs)


def is_admin(gcs: Any) -> bool:
    """`admin` oder `superadmin`."""
    return bool(session_roles(gcs) & {"admin", "superadmin"})


def session_mandant(gcs: Any) -> str:
    return str(getattr(gcs, "mandant_guid", "") or "").strip().lower()


def session_user(gcs: Any) -> str:
    return str(getattr(gcs, "user_guid", "") or "").strip().lower()


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _id_list(value: Any) -> Set[str]:
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, (list, tuple, set)):
        return set()
    return {str(item or "").strip().lower() for item in value if str(item or "").strip()}


def mandant_ids(user_daten: Any) -> Set[str]:
    """Mandanten-UIDs des Benutzers (`MANDANTEN.LIST`), klein geschrieben."""
    return _id_list(_as_dict(_as_dict(user_daten).get("MANDANTEN")).get("LIST"))


def _same_roles(old_group: Any, new_group: Any) -> bool:
    old_g, new_g = _as_dict(old_group), _as_dict(new_group)
    if _id_list(old_g.get("ROLES")) != _id_list(new_g.get("ROLES")):
        return False
    return {k: v for k, v in old_g.items() if k != "ROLES"} == {k: v for k, v in new_g.items() if k != "ROLES"}


def _same_mandanten(old_group: Any, new_group: Any) -> bool:
    old_g, new_g = _as_dict(old_group), _as_dict(new_group)
    if _id_list(old_g.get("LIST")) != _id_list(new_g.get("LIST")):
        return False
    if str(old_g.get("DEFAULT") or "").strip().lower() != str(new_g.get("DEFAULT") or "").strip().lower():
        return False
    keep = ("LIST", "DEFAULT")
    return {k: v for k, v in old_g.items() if k not in keep} == {k: v for k, v in new_g.items() if k not in keep}


def can_see_user(gcs: Any, uid: Any, user_daten: Any) -> bool:
    """Darf die Sitzung diesen Benutzersatz sehen? (superadmin: alle, admin: Benutzer des Mandanten, sonst nur sich selbst)"""
    if is_superadmin(gcs):
        return True
    if str(uid or "").strip().lower() == session_user(gcs):
        return True
    return is_admin(gcs) and bool(session_mandant(gcs)) and session_mandant(gcs) in mandant_ids(user_daten)


def user_list_condition(gcs: Any) -> str:
    """SQL-Bedingung fuer die Benutzerliste (leer fuer `superadmin`).

    Nutzt den GIN-Index auf `daten`; die Mandanten-UID wird als UUID validiert und kanonisch eingesetzt.
    """
    if is_superadmin(gcs):
        return ""
    try:
        mandant = str(uuid.UUID(session_mandant(gcs)))
    except (ValueError, AttributeError):
        raise AccessDeniedError("Kein Mandant in der Sitzung")
    return "daten @> '" + json.dumps({"MANDANTEN": {"LIST": [mandant]}}) + "'::jsonb"


def guard_user_update(gcs: Any, uid: Any, old_daten: Any, new_daten: Any) -> None:
    """Pruefung fuer das Aendern eines Benutzersatzes; ohne Sitzung (interne Aufrufer) und fuer `superadmin` keine Einschraenkung."""
    if gcs is None or is_superadmin(gcs):
        return
    old, new = _as_dict(old_daten), _as_dict(new_daten)
    is_self = str(uid or "").strip().lower() == session_user(gcs)
    if not is_self and not can_see_user(gcs, uid, old):
        raise AccessDeniedError("Keine Berechtigung für diesen Benutzer (nur Benutzer des angemeldeten Mandanten)")
    if not _same_roles(old.get("PERMISSIONS"), new.get("PERMISSIONS")):
        raise AccessDeniedError("Rollen darf nur ein superadmin ändern")
    if not _same_mandanten(old.get("MANDANTEN"), new.get("MANDANTEN")):
        raise AccessDeniedError("Die Mandantenzuordnung darf nur ein superadmin ändern")
    if is_self and not is_admin(gcs):
        for group in SELF_LOCKED_GROUPS:
            if _as_dict(old.get(group)) != _as_dict(new.get(group)):
                raise AccessDeniedError("Sicherheitsangaben des Kontos darf nur ein admin ändern")


def guard_user_delete(gcs: Any, uid: Any, old_daten: Any) -> None:
    """Entfernen eines Benutzers: `superadmin` immer; `admin` nur Benutzer, die ausschliesslich dem eigenen Mandanten gehoeren."""
    if gcs is None or is_superadmin(gcs):
        return
    mandants = mandant_ids(old_daten)
    if not (is_admin(gcs) and str(uid or "").strip().lower() != session_user(gcs) and mandants == {session_mandant(gcs)}):
        raise AccessDeniedError("Dieser Benutzer darf nicht gelöscht werden (nur Benutzer ausschließlich des eigenen Mandanten)")


def prepare_new_user(gcs: Any, daten: Any) -> Dict[str, Any]:
    """Prueft das Anlegen und liefert die zu speichernden Daten (Mandantenzuordnung, keine Rollen fuer den Admin)."""
    out = copy.deepcopy(_as_dict(daten))
    if gcs is None:
        return out
    if not is_admin(gcs):
        raise AccessDeniedError("Benutzer anlegen darf nur ein admin")
    mandant = session_mandant(gcs)
    if not is_superadmin(gcs):
        out["PERMISSIONS"] = {**_as_dict(out.get("PERMISSIONS")), "ROLES": []}
        out["MANDANTEN"] = {**_as_dict(out.get("MANDANTEN")), "LIST": [mandant], "DEFAULT": mandant}
    elif mandant and not _id_list(_as_dict(out.get("MANDANTEN")).get("LIST")):
        out["MANDANTEN"] = {**_as_dict(out.get("MANDANTEN")), "LIST": [mandant], "DEFAULT": mandant}
    return out
