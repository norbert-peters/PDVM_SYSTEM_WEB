"""Mitglieder eines Mandanten (Berechtigungskonzept Phase 1, E1/E9).

Ein Mitglied ist ein Benutzer, der den Mandanten in `MANDANTEN.LIST` hat; seine Rechte stehen in `asy_rechte` (ein Satz je
Benutzer und Mandant). Der `admin` des angemeldeten Mandanten (Recht `admin.benutzer`) fuegt bestehende Benutzer per E-Mail
hinzu und vergibt Mandantenrollen und Profile; geschrieben wird ueber den zentralen Gateway (Guard `access_guard`).
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Optional

from app.core import access_records as ar
from app.core import access_service, user_access
from app.core.access_errors import AccessDeniedError
from app.core.central_write_service import create_record_central, update_record_central
from app.core.mandant_setup_service import grant_mandant_access
from app.core.pdvm_central_benutzer import PdvmCentralBenutzer
from app.core.pdvm_datenbank import PdvmDatabase
from app.core.pdvm_datetime import now_pdvm_str
from app.core.user_manager import UserManager


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


async def _require_member_admin(gcs: Any) -> access_service.AccessSnapshot:
    snapshot = await access_service.get_access(gcs, force=True)
    if not snapshot.allows("admin.benutzer", "w"):
        raise AccessDeniedError("Keine Berechtigung für Benutzer und Rechte des Mandanten")
    return snapshot


def _mandant(gcs: Any) -> str:
    return str(uuid.UUID(str(getattr(gcs, "mandant_guid", ""))))


async def list_members(gcs: Any) -> List[Dict[str, Any]]:
    """Benutzer des angemeldeten Mandanten mit ihren Mandantenrollen und Profilen (superadmin: ebenfalls nur dieser Mandant)."""
    await _require_member_admin(gcs)
    mandant = _mandant(gcs)
    where = "daten @> '" + json.dumps({"MANDANTEN": {"LIST": [mandant]}}) + "'::jsonb AND COALESCE(historisch, 0) = 0"
    users = await PdvmDatabase("asy_benutzer").get_all(where=where, order_by="name ASC")
    out: List[Dict[str, Any]] = []
    for user in users:
        uid = str(user["uid"])
        if not user_access.can_see_user(gcs, uid, user.get("daten")):
            continue
        row = await PdvmDatabase(ar.USER_RIGHTS_TABLE).get_by_uid(uuid.UUID(ar.user_rights_uid(uid, mandant)))
        access = _as_dict(_as_dict((row or {}).get("daten")).get("ACCESS"))
        out.append({
            "uid": uid,
            "name": user.get("name") or "",
            "email": _as_dict(_as_dict(user.get("daten")).get("USER")).get("EMAIL") or "",
            "roles": access_service.parse_roles(access.get("ROLES")),
            "profiles": [str(p) for p in (access.get("PROFILES") or [])],
            "has_rights_record": row is not None,
        })
    return out


async def save_member_rights(gcs: Any, user_uid: str, roles: List[str], profiles: List[str]) -> Dict[str, Any]:
    """Rollen und Profile eines Mitglieds speichern (Guard am Gateway: delegierbare Rollen, eigene Rechte, letzter admin)."""
    await _require_member_admin(gcs)
    mandant = _mandant(gcs)
    uid = str(uuid.UUID(str(user_uid)))
    user = await PdvmCentralBenutzer(uuid.UUID(uid)).get_user()
    if not user or not user_access.can_see_user(gcs, uid, user.get("daten")):
        raise KeyError("Benutzer nicht gefunden")
    if mandant not in user_access.mandant_ids(user.get("daten")):
        raise KeyError("Benutzer gehört nicht zum Mandanten")

    rights_uid = uuid.UUID(ar.user_rights_uid(uid, mandant))
    existing = await PdvmDatabase(ar.USER_RIGHTS_TABLE).get_by_uid(rights_uid)
    daten = ar.build_user_rights(uid, mandant, user.get("name") or uid, roles, profiles, now_pdvm_str())
    if existing:
        old_root = _as_dict(_as_dict(existing.get("daten")).get("ROOT"))
        daten["ROOT"].update({k: v for k, v in old_root.items() if k.startswith("SELF_") and k != "SELF_MODIFIED_AT"})
        await update_record_central(table_name=ar.USER_RIGHTS_TABLE, uid=rights_uid, daten=daten, name=user.get("name"), gcs=gcs)
    else:
        await create_record_central(table_name=ar.USER_RIGHTS_TABLE, uid=rights_uid, daten=daten, name=user.get("name") or uid, gcs=gcs)
    return {"uid": uid, "roles": daten["ACCESS"]["ROLES"], "profiles": daten["ACCESS"]["PROFILES"]}


async def ensure_rights_for_new_user(user_uid: Any, user_daten: Any) -> int:
    """Neuer Benutzer: je Mandant aus `MANDANTEN.LIST` einen Rechtesatz ohne Rollen anlegen, damit er in der Rechteverwaltung erscheint.

    Interner Aufruf ohne Sitzung (Basissatz ohne Rechte, keine Rechteerweiterung); vorhandene Saetze bleiben.
    """
    uid = str(uuid.UUID(str(user_uid)))
    created = 0
    for mandant in user_access.mandant_ids(user_daten):
        try:
            rights_uid = uuid.UUID(ar.user_rights_uid(uid, mandant))
        except ValueError:
            continue
        if await PdvmDatabase(ar.USER_RIGHTS_TABLE).get_by_uid(rights_uid) is not None:
            continue
        name = str(_as_dict(_as_dict(user_daten).get("ROOT")).get("SELF_NAME") or uid)
        await create_record_central(
            table_name=ar.USER_RIGHTS_TABLE, uid=rights_uid, name=name, gcs=None,
            daten=ar.build_user_rights(uid, mandant, name, [], [], now_pdvm_str()),
        )
        created += 1
    if created:
        access_service.invalidate_access()
    return created


async def add_user_by_email(gcs: Any, email: str) -> Dict[str, Any]:
    """Bestehenden Benutzer zum angemeldeten Mandanten hinzufuegen. Die Antwort verraet nur: hinzugefuegt, schon Mitglied
    oder nicht gefunden (keine Benutzer-Aufzaehlung)."""
    await _require_member_admin(gcs)
    mandant = _mandant(gcs)
    manager = UserManager()
    normalized = manager.normalize_email(str(email or ""))
    if not manager.validate_email(normalized):
        raise ValueError("Ungültige E-Mail-Adresse")
    user = await manager.get_user_by_email(normalized)
    if not user or user_access.is_superadmin_user(user.get("daten")):
        return {"status": "not_found"}  # Superadmins lassen sich nicht ueber den Mandanten hinzufuegen (keine Aufzaehlung)
    uid = str(user["uid"])
    added = await grant_mandant_access(user_uid=uid, mandant_id=mandant, actor_ip=getattr(gcs, "actor_ip", None))
    rights_uid = uuid.UUID(ar.user_rights_uid(uid, mandant))
    if await PdvmDatabase(ar.USER_RIGHTS_TABLE).get_by_uid(rights_uid) is None:
        # Basisrechtesatz ohne Rollen; der Guard gilt fuer die weitere Vergabe, die Aufnahme selbst ist durch die Pruefung oben gedeckt
        await create_record_central(
            table_name=ar.USER_RIGHTS_TABLE, uid=rights_uid, name=user.get("name") or uid, gcs=None,
            daten=ar.build_user_rights(uid, mandant, user.get("name") or uid, [], [], now_pdvm_str()),
        )
        added = True
    access_service.invalidate_access()
    return {"status": "added" if added else "already", "uid": uid}
