"""
Zugriff und Mitglieder API (Berechtigungskonzept Phase 1)

- GET  /api/access/me                 wirksame Rollen, Rechte und Modus der Sitzung (Frontend)
- GET  /api/access/rights             Rechtekatalog (Auswahl im Menue-Editor)
- GET  /api/access/catalog/{quelle}   Auswahllisten der Berechtigungs-Controls (Rollen, Profile, Rechte, Anwendungen, Dimensionen)
- GET  /api/access/audit              Verstoesse im Modus audit/enforce (nur superadmin)
- GET  /api/access/members            Mitglieder des angemeldeten Mandanten (Recht admin.benutzer)
- POST /api/access/members/add        bestehenden Benutzer per E-Mail zum Mandanten hinzufuegen
- PUT  /api/access/members/{uid}      Mandantenrollen und Profile eines Mitglieds setzen

Pruefungen und Schreibzugriffe liegen in `access_service`, `mandant_member_service` und am zentralen Gateway.
"""
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.gcs import get_gcs_instance
from app.core import access_catalog, access_records, access_service, mandant_member_service
from app.core.access_errors import AccessDeniedError

router = APIRouter()


class AddMemberRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)


class MemberRightsRequest(BaseModel):
    roles: List[str] = Field(default_factory=list)
    profiles: List[str] = Field(default_factory=list)


@router.get("/me")
async def get_my_access(gcs=Depends(get_gcs_instance)):
    snapshot = await access_service.get_access(gcs)
    return {
        "mandant": snapshot.mandant,
        "roles": sorted(snapshot.roles),
        "system_roles": sorted(snapshot.system_roles),
        "mandant_roles": sorted(snapshot.mandant_roles),
        "rights": dict(sorted(snapshot.rights.items())),
        "unrestricted": snapshot.unrestricted,
        "mode": snapshot.mode,
        "legacy": snapshot.legacy,
        "apps": sorted(snapshot.apps),
        "app_uids": {key: access_records.application_uid(key) for key in sorted(snapshot.apps)},
        "start_menu": snapshot.start_menu,
    }


@router.get("/rights")
async def get_rights_catalog(gcs=Depends(get_gcs_instance)):
    """Rechtekatalog (Schlüssel, Art, Bezeichnungen) für Auswahlfelder, z. B. `right` am Menüeintrag."""
    return {"rights": await access_service.list_rights(gcs)}


@router.get("/catalog/{source}")
async def get_catalog_options(source: str, language: str = "DE-DE", gcs=Depends(get_gcs_instance)):
    """Auswahllisten für die Berechtigungs-Controls (Rollen, Profile, Rechte, Anwendungen, Dimensionen)."""
    try:
        return {"source": source, "options": await access_catalog.options(gcs, source, language)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/audit")
async def get_audit(gcs=Depends(get_gcs_instance)):
    """Protokollierte Verstöße gegen die Tabellen- und Menürechte (Modus `audit`/`enforce`), nur `superadmin`."""
    snapshot = await access_service.get_access(gcs)
    if not snapshot.unrestricted:
        raise AccessDeniedError("Das Audit-Protokoll darf nur ein superadmin lesen")
    return {"mode": snapshot.mode, "entries": access_service.audit_entries()}


@router.get("/members")
async def get_members(gcs=Depends(get_gcs_instance)):
    return await mandant_member_service.list_members(gcs)


@router.post("/members/add")
async def add_member(payload: AddMemberRequest, gcs=Depends(get_gcs_instance)):
    try:
        return await mandant_member_service.add_user_by_email(gcs, payload.email)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/members/{user_uid}")
async def put_member_rights(user_uid: str, payload: MemberRightsRequest, gcs=Depends(get_gcs_instance)):
    try:
        return await mandant_member_service.save_member_rights(gcs, user_uid, payload.roles, payload.profiles)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
