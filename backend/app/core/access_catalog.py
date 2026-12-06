"""Auswahllisten der Berechtigungs-Controls (Berechtigungskonzept Phase 5, Regel 2.15/2.16).

Die Controls `access_picker`, `access_map` und `grant_list` zeigen Auswahlen aus den Katalogen (Rollen, Profile, Rechte, Anwendungen, Dimensionen).
Die Optionen kommen wie alle Dropdown-Quellen aus Daten, hier aus den Katalogtabellen, nicht aus dem Komponentencode:

| Quelle          | Werte (Schluessel)                         | Inhalt                                                                  |
|-----------------|--------------------------------------------|-------------------------------------------------------------------------|
| `roles_mandant` | Rollenschluessel                           | Mandantenrollen; fuer `admin` nur die, die er vergeben darf (`DELEGABLE_BY`) |
| `roles_system`  | Rollenschluessel                           | Systemrollen (`PERMISSIONS.ROLES` des Benutzersatzes)                   |
| `roles_all`     | Rollenschluessel                           | alle Rollen (Kataloge)                                                  |
| `profiles`      | UID des Profils in `msy_security`          | Profile des angemeldeten Mandanten                                      |
| `rights`        | Rechteschluessel                           | Rechtekatalog                                                           |
| `apps`          | Anwendungsschluessel                       | Anwendungen des Katalogs (ohne Startmenue)                              |
| `dimensions`    | Dimensionsschluessel                       | Dimensionen (Datenbereiche)                                             |
| `mandants`      | Mandanten-UID                              | Mandanten (Name); `superadmin` alle, sonst nur der angemeldete Mandant   |

Lesen duerfen die Auswahlen `superadmin` und wer Benutzer, Profile oder Mandanten verwaltet.
"""
from __future__ import annotations

from typing import Any, Dict, List

from app.core import access_records as ar
from app.core import access_service
from app.core.access_errors import AccessDeniedError
from app.core.pdvm_datenbank import PdvmDatabase

SOURCES = ("roles_mandant", "roles_system", "roles_all", "profiles", "rights", "apps", "dimensions", "mandants")
READ_RIGHTS = ("admin.benutzer", "admin.profile", "mandant.verwalten")
RESERVED = "uid::text NOT IN ('00000000-0000-0000-0000-000000000000', '55555555-5555-5555-5555-555555555555', '66666666-6666-6666-6666-666666666666')"


def _label(key: str, labels: Dict[str, str], language: str) -> str:
    text = str((labels or {}).get(language) or (labels or {}).get("DE-DE") or "").strip()
    return f"{text} ({key})" if text and text != key else key


def can_read(snap: access_service.AccessSnapshot) -> bool:
    return snap.unrestricted or any(snap.allows(right, "r") for right in READ_RIGHTS)


async def options(gcs: Any, source: str, language: str = "DE-DE") -> List[Dict[str, Any]]:
    """Optionen `{value, label, disabled?}` der Quelle fuer die Sitzung."""
    if source not in SOURCES:
        raise ValueError(f"Unbekannte Quelle: {source}")
    snap = await access_service.get_access(gcs)
    if not can_read(snap):
        raise AccessDeniedError("Keine Berechtigung für die Auswahllisten der Berechtigungen")
    system_pool = getattr(gcs, "_system_pool", None)
    catalog = await access_service.load_catalog(system_pool)

    if source in ("roles_mandant", "roles_system", "roles_all"):
        out = []
        for key, meta in sorted(catalog.roles.items()):
            if source == "roles_mandant" and meta.get("scope") != "mandant":
                continue
            if source == "roles_system" and meta.get("scope") != "system":
                continue
            allowed = snap.unrestricted or source == "roles_all" or bool(set(meta.get("delegable_by") or []) & set(snap.roles))
            out.append({"value": key, "label": _label(key, meta.get("labels") or {}, language), "disabled": not allowed})
        return out
    if source == "mandants":
        session_mandant = str(getattr(gcs, "mandant_guid", "") or "").strip().lower()
        rows = await PdvmDatabase("asy_mandanten").get_all(where=RESERVED, order_by="name ASC")
        return [
            {"value": str(r["uid"]).lower(), "label": str(r.get("name") or r["uid"])}
            for r in rows if snap.unrestricted or str(r["uid"]).lower() == session_mandant
        ]
    if source == "rights":
        return [{"value": key, "label": _label(key, meta.get("labels") or {}, language)} for key, meta in sorted(catalog.rights.items())]
    if source == "dimensions":
        return [{"value": key, "label": key} for key in sorted(catalog.dimensions)]
    if source == "apps":
        apps = await access_service.load_applications(system_pool)
        return [{"value": key, "label": key} for key, meta in sorted(apps.items(), key=lambda kv: (kv[1].get("sort") or 100, kv[0])) if meta.get("kind") == "app"]

    # profiles: Profile des angemeldeten Mandanten
    db = PdvmDatabase(ar.PROFILE_TABLE, system_pool=system_pool, mandant_pool=getattr(gcs, "_mandant_pool", None))
    rows = await db.get_all(where=f"{access_service.ACTIVE_ROWS} AND {RESERVED}", order_by="name ASC")
    return [{"value": str(r["uid"]), "label": str(r.get("name") or (r.get("daten") or {}).get("ROOT", {}).get("KEY") or r["uid"])} for r in rows]
