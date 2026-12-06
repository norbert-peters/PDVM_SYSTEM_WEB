"""
Credentials API: Zugangsdaten setzen (write-only) und Status abfragen.

Das Passwort wird nie zurueckgegeben. `superadmin` pflegt alle gespeicherten Zugaenge, ein Mandanten-`admin` nur die seines
angemeldeten Mandanten (siehe `credential_policy`); vor dem Speichern prueft der Server die Verbindung. Funktioniert auch vor
der Mandantenwahl (AUTH-DB) fuer den Superadmin. Regel 2.15 / Spec PDVM_FRAME_INPUT_RENDERING_SPEC_V1.md, Abschnitt 9.
"""
from typing import Any, Dict, Optional, Set, Tuple

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..core import credential_policy as policy
from ..core import credential_service as service
from ..core import secret_box
from ..core.pdvm_central_systemsteuerung import peek_gcs_session
from ..core.security import get_current_user, has_admin_rights, has_superadmin_rights, normalized_roles

router = APIRouter()


class CredentialSetRequest(BaseModel):
    password: str = Field(min_length=1, max_length=512, repr=False)
    user: Optional[str] = Field(default=None, max_length=128)
    ssl: Optional[bool] = None


def _require_admin(current_user: dict) -> None:
    if not has_admin_rights(current_user):
        raise HTTPException(status_code=403, detail="Admin-Recht erforderlich")


def _scope(current_user: dict) -> Tuple[Set[str], Optional[str]]:
    """Wirksame Rollen und Mandant der Sitzung (Mandanten-Admin braucht die Mandanten-Session)."""
    roles = normalized_roles(current_user.get("user_data"))
    gcs = peek_gcs_session(current_user.get("token") or "")
    mandant = str(getattr(gcs, "mandant_guid", "") or "").strip().lower() or None
    return roles, mandant


@router.get("/{name}")
async def get_credential_info(name: str, current_user: dict = Depends(get_current_user)) -> Dict[str, Any]:
    _require_admin(current_user)
    roles, mandant = _scope(current_user)
    try:
        return await policy.info_for(name, roles=roles, mandant=mandant)
    except service.CredentialDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except service.CredentialError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/{name}")
async def put_credential(
    name: str, payload: CredentialSetRequest, current_user: dict = Depends(get_current_user)
) -> Dict[str, Any]:
    _require_admin(current_user)
    roles, mandant = _scope(current_user)
    try:
        await policy.set_checked(
            name,
            payload.password,
            user=payload.user,
            ssl=payload.ssl,
            roles=roles,
            mandant=mandant,
            actor_user_uid=current_user.get("sub"),
            actor_ip=current_user.get("client_ip"),
        )
        return await policy.info_for(name, roles=roles, mandant=mandant)
    except service.CredentialDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except service.CredentialError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except secret_box.SecretKeyError as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/{name}/rollback")
async def rollback_credential(name: str, current_user: dict = Depends(get_current_user)) -> Dict[str, Any]:
    """Stellt den vorherigen Wert wieder her (nur `superadmin`)."""
    if not has_superadmin_rights(current_user):
        raise HTTPException(status_code=403, detail="Rolle 'superadmin' erforderlich")
    roles, mandant = _scope(current_user)
    try:
        await service.rollback_credential(
            name, actor_user_uid=current_user.get("sub"), actor_ip=current_user.get("client_ip")
        )
        return await policy.info_for(name, roles=roles, mandant=mandant)
    except service.CredentialError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except secret_box.SecretKeyError as exc:
        raise HTTPException(status_code=500, detail=str(exc))

