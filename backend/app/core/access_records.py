"""Datensatzformen des Berechtigungskonzepts (docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md, Abschnitt 3).

Reine Funktionen ohne Datenbankzugriff, genutzt von Seed/Migration, Dienst (`access_service`), Guards und Tests.

| Tabelle              | DB          | Satz                                                                    |
|----------------------|-------------|-------------------------------------------------------------------------|
| `sys_rechte`         | pdvm_system | ein Recht (Schluessel, Art, Tabellen)                                   |
| `sys_rollen`         | pdvm_system | eine Rolle (Geltungsbereich, Delegation, implizite Rechte)              |
| `sys_dimensionen`    | pdvm_system | ein Ordnungsbegriff (Quellfelder je Tabelle)                            |
| `sys_zugriffsprofile`| pdvm_system | Profilvorlage (wird je Mandant nach `msy_security` kopiert)             |
| `msy_security`       | Mandant     | Zugriffsprofil des Mandanten                                            |
| `asy_rechte`         | auth        | Benutzer x Mandant: Mandantenrollen und zugeordnete Profile             |
"""
from __future__ import annotations

import re
import uuid
from typing import Any, Dict, Iterable, List, Mapping

RIGHTS_TABLE = "sys_rechte"
ROLES_TABLE = "sys_rollen"
DIMENSIONS_TABLE = "sys_dimensionen"
PROFILE_TEMPLATE_TABLE = "sys_zugriffsprofile"
APPLICATIONS_TABLE = "sys_anwendungen"  # nicht `sys_anwendungsdaten`: Altname, der in Mandanten-DBs auf msy_anwendungsdaten abgebildet wird
PROFILE_TABLE = "msy_security"
USER_RIGHTS_TABLE = "asy_rechte"

NAMESPACE = uuid.UUID("2d6b7c1e-4f3a-4a58-9d0b-7c5e1a9f3b42")
LANGUAGES = ("DE-DE", "EN-US")
LEVELS = ("r", "w")  # r = nur lesen, w = Zugriff (aendern, anlegen, loeschen)
_LEVEL_RANK = {"r": 1, "w": 2}
ROLE_SCOPES = ("system", "mandant")
RIGHT_KINDS = ("app", "funktion", "daten")
APPLICATION_KINDS = ("app", "start")
# Gruppen, die ein Dialog als Ganzes ersetzt (Zeilen koennen entfallen; `set_value` loescht nie): Tabelle -> Gruppen (Phase 5)
REPLACE_GROUPS = {PROFILE_TABLE: ("GRANTS",), PROFILE_TEMPLATE_TABLE: ("GRANTS",), ROLES_TABLE: ("RIGHTS",)}
ACCESS_MODES = ("off", "audit", "enforce")
DEFAULT_ACCESS_MODE = "audit"

RIGHT_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")
ROLE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
DIMENSION_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,39}$")
TABLE_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def _uid(kind: str, key: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{kind}:{key}"))


def right_uid(key: str) -> str:
    return _uid("right", key)


def role_uid(key: str) -> str:
    return _uid("role", key)


def dimension_uid(key: str) -> str:
    return _uid("dimension", key)


def profile_template_uid(key: str) -> str:
    return _uid("profile-template", key)


def application_uid(key: str) -> str:
    return _uid("application", key)


def profile_uid(mandant_uid: Any, key: str) -> str:
    """UID des Mandantenprofils (stabil je Mandant und Schluessel, damit das Kopieren idempotent ist)."""
    return _uid("profile", f"{str(mandant_uid).lower()}:{key}")


def user_rights_uid(user_uid: Any, mandant_uid: Any) -> str:
    """UID des Satzes `asy_rechte` (Direktzugriff ohne Suche)."""
    return _uid("user-rights", f"{str(user_uid).lower()}:{str(mandant_uid).lower()}")


def level_rank(level: Any) -> int:
    return _LEVEL_RANK.get(str(level or "").strip().lower(), 0)


def level_allows(have: Any, need: Any) -> bool:
    """`w` erlaubt `r`; ein unbekannter benoetigter Wert wird nie erlaubt."""
    need_rank = level_rank(need)
    return need_rank > 0 and level_rank(have) >= need_rank


def max_level(a: Any, b: Any) -> str:
    return a if level_rank(a) >= level_rank(b) else b


def _release(approved_at: str) -> Dict[str, str]:
    return {"STATUS": "approved", "VERSION": "v1.0.0", "APPROVED_BY": "system", "APPROVED_AT": approved_at}


def _language_groups(labels: Mapping[str, str], approved_at: str) -> Dict[str, Any]:
    return {lang: {"LABEL": labels[lang], **_release(approved_at)} for lang in LANGUAGES}


def _root(table: str, uid: str, key: str, stamp: str, extra: Mapping[str, Any]) -> Dict[str, Any]:
    root = {
        "TABLE": table, "SELF_GUID": uid, "SELF_NAME": key, "SELF_LINK_UID": uid,
        "SELF_CREATED_AT": stamp, "SELF_MODIFIED_AT": stamp, "SELF_GILT_BIS": "9999365.99999",
        "STRUCT_VERSION_APPLIED": 1, "KEY": key, "ACTIVE": True, "SOURCE": "seed",
    }
    root.update(dict(extra))
    return root


def build_right(key: str, kind: str, tables: Iterable[str], labels: Mapping[str, str], stamp: str, approved_at: str) -> Dict[str, Any]:
    daten = {"ROOT": _root(RIGHTS_TABLE, right_uid(key), key, stamp, {"KIND": kind, "TABLES": list(tables), "LEVELS": list(LEVELS)})}
    daten.update(_language_groups(labels, approved_at))
    return daten


def build_role(
    key: str, scope: str, labels: Mapping[str, str], stamp: str, approved_at: str, *,
    delegable_by: Iterable[str] = ("superadmin",), implies: Iterable[str] = (), rights: Mapping[str, str] | None = None,
) -> Dict[str, Any]:
    root = _root(ROLES_TABLE, role_uid(key), key, stamp,
                 {"SCOPE": scope, "DELEGABLE_BY": list(delegable_by), "IMPLIES": list(implies)})
    daten = {"ROOT": root, "RIGHTS": dict(rights or {})}
    daten.update(_language_groups(labels, approved_at))
    return daten


def build_dimension(
    key: str, tables: Mapping[str, Mapping[str, Any]], labels: Mapping[str, str], stamp: str, approved_at: str,
    *, values_source: str = "",
) -> Dict[str, Any]:
    root = _root(DIMENSIONS_TABLE, dimension_uid(key), key, stamp, {"VALUES_SOURCE": values_source})
    daten = {"ROOT": root, "TABLES": {t: dict(v) for t, v in tables.items()}}
    daten.update(_language_groups(labels, approved_at))
    return daten


def _grants(grants: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for index, grant in enumerate(grants, start=1):
        out[f"g{index:02d}"] = {"RIGHT": grant["RIGHT"], "LEVEL": grant.get("LEVEL", "r"), "SCOPE": dict(grant.get("SCOPE") or {})}
    return out


def build_application(
    key: str, kind: str, menu: str, labels: Mapping[str, str], stamp: str, approved_at: str, *, sort: int = 100,
    default_enabled: bool = True,
) -> Dict[str, Any]:
    """Anwendung (`kind=app`, Recht `app.<key>`) oder Standard-Startmenue (`kind=start`, Schluessel `start`)."""
    extra = {"KIND": kind, "MENU": str(menu or ""), "SORT": sort, "DEFAULT_ENABLED": default_enabled,
             "RIGHT": f"app.{key}" if kind == "app" else ""}
    daten = {"ROOT": _root(APPLICATIONS_TABLE, application_uid(key), key, stamp, extra)}
    daten.update(_language_groups(labels, approved_at))
    return daten


def build_profile_template(key: str, grants: Iterable[Mapping[str, Any]], labels: Mapping[str, str], stamp: str, approved_at: str) -> Dict[str, Any]:
    root = _root(PROFILE_TEMPLATE_TABLE, profile_template_uid(key), key, stamp, {"KIND": "PROFILE"})
    daten = {"ROOT": root, "GRANTS": _grants(grants)}
    daten.update(_language_groups(labels, approved_at))
    return daten


def build_mandant_profile(mandant_uid: Any, template: Mapping[str, Any], stamp: str) -> Dict[str, Any]:
    """Kopie einer Profilvorlage fuer einen Mandanten (`msy_security`); die Kopie gehoert dem Mandanten."""
    root = dict(template.get("ROOT") or {})
    key = str(root.get("KEY") or "")
    uid = profile_uid(mandant_uid, key)
    root.update({
        "TABLE": PROFILE_TABLE, "SELF_GUID": uid, "SELF_LINK_UID": uid, "SELF_CREATED_AT": stamp, "SELF_MODIFIED_AT": stamp,
        "SOURCE": "template", "SOURCE_TEMPLATE": str(root.get("SELF_GUID") or profile_template_uid(key)),
    })
    daten = {"ROOT": root, "GRANTS": {k: dict(v) for k, v in (template.get("GRANTS") or {}).items()}}
    for lang in LANGUAGES:
        if isinstance(template.get(lang), dict):
            daten[lang] = dict(template[lang])
    return daten


def build_user_rights(user_uid: Any, mandant_uid: Any, name: str, roles: Iterable[str], profiles: Iterable[str], stamp: str) -> Dict[str, Any]:
    uid = user_rights_uid(user_uid, mandant_uid)
    root = _root(USER_RIGHTS_TABLE, uid, name, stamp, {"USER": str(user_uid).lower(), "MANDANT": str(mandant_uid).lower()})
    return {"ROOT": root, "ACCESS": {"ROLES": sorted({str(r).strip().lower() for r in roles if str(r).strip()}),
                                     "PROFILES": [str(p).lower() for p in profiles]}}


# --- Pruefung -------------------------------------------------------------------------------------------------------

def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _str_list(value: Any) -> List[str]:
    return [str(v).strip() for v in value] if isinstance(value, (list, tuple)) else []


def validate_right(daten: Mapping[str, Any]) -> List[str]:
    root, errors = _as_dict(daten.get("ROOT")), []
    if not RIGHT_KEY_RE.match(str(root.get("KEY") or "")):
        errors.append(f"KEY ungueltig: {root.get('KEY')!r}")
    if root.get("KIND") not in RIGHT_KINDS:
        errors.append(f"KIND ungueltig: {root.get('KIND')!r}")
    for table in _str_list(root.get("TABLES")):
        if not TABLE_RE.match(table):
            errors.append(f"Tabelle ungueltig: {table!r}")
    return errors


def validate_role(daten: Mapping[str, Any]) -> List[str]:
    root, errors = _as_dict(daten.get("ROOT")), []
    if not ROLE_KEY_RE.match(str(root.get("KEY") or "")):
        errors.append(f"KEY ungueltig: {root.get('KEY')!r}")
    if root.get("SCOPE") not in ROLE_SCOPES:
        errors.append(f"SCOPE ungueltig: {root.get('SCOPE')!r}")
    for key, level in _as_dict(daten.get("RIGHTS")).items():
        if not RIGHT_KEY_RE.match(str(key)) or level not in LEVELS:
            errors.append(f"Recht der Rolle ungueltig: {key!r}={level!r}")
    return errors


def validate_grants(grants: Any) -> List[str]:
    errors: List[str] = []
    for gid, grant in _as_dict(grants).items():
        grant = _as_dict(grant)
        if not RIGHT_KEY_RE.match(str(grant.get("RIGHT") or "")):
            errors.append(f"{gid}: RIGHT ungueltig: {grant.get('RIGHT')!r}")
        if grant.get("LEVEL") not in LEVELS:
            errors.append(f"{gid}: LEVEL ungueltig: {grant.get('LEVEL')!r}")
        for dim, values in _as_dict(grant.get("SCOPE")).items():
            if not DIMENSION_KEY_RE.match(str(dim)) or not isinstance(values, list) or not values:
                errors.append(f"{gid}: SCOPE {dim!r} ungueltig")
                continue
            for value in values:
                ok = isinstance(value, str) and value.strip() or (isinstance(value, dict) and set(value) == {"FROM", "TO"})
                if not ok:
                    errors.append(f"{gid}: SCOPE {dim!r}: Wert ungueltig {value!r}")
    return errors


def validate_profile(daten: Mapping[str, Any]) -> List[str]:
    root = _as_dict(daten.get("ROOT"))
    errors = [] if str(root.get("KEY") or "").strip() else ["KEY fehlt"]
    return errors + validate_grants(daten.get("GRANTS"))


def validate_application(daten: Mapping[str, Any]) -> List[str]:
    root, errors = _as_dict(daten.get("ROOT")), []
    key, kind = str(root.get("KEY") or ""), root.get("KIND")
    if not ROLE_KEY_RE.match(key):
        errors.append(f"KEY ungueltig: {key!r}")
    if kind not in APPLICATION_KINDS:
        errors.append(f"KIND ungueltig: {kind!r}")
    if kind == "app" and root.get("RIGHT") != f"app.{key}":
        errors.append("RIGHT muss app.<KEY> sein")
    menu = str(root.get("MENU") or "")
    if menu:
        try:
            uuid.UUID(menu)
        except ValueError:
            errors.append(f"MENU ungueltig: {menu!r}")
    return errors


def validate_user_rights(daten: Mapping[str, Any]) -> List[str]:
    root, access, errors = _as_dict(daten.get("ROOT")), _as_dict(daten.get("ACCESS")), []
    for field in ("USER", "MANDANT"):
        try:
            uuid.UUID(str(root.get(field) or ""))
        except ValueError:
            errors.append(f"{field} ungueltig")
    for role in _str_list(access.get("ROLES")):
        if not ROLE_KEY_RE.match(role):
            errors.append(f"Rolle ungueltig: {role!r}")
    for profile in _str_list(access.get("PROFILES")):
        try:
            uuid.UUID(profile)
        except ValueError:
            errors.append(f"Profil-UID ungueltig: {profile!r}")
    return errors
