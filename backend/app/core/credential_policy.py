"""Wer darf welchen gespeicherten Zugang (asy_credentials) sehen und aendern?

- `superadmin`: alle gespeicherten Zugaenge (Zugaenge aus der .env sind nie aenderbar).
- `admin` (Mandanten-Admin): nur Zugaenge, die ausschliesslich der angemeldete Mandant als Mandanten-Datenbank-Zugang
  (`MANDANT.CREDENTIAL`) oder SMTP-Zugang (`SEND_EMAIL.CREDENTIAL`) nutzt, sowie noch unbenutzte Zugaenge, die er selbst
  angelegt hat (`ROOT.OWNER`) bzw. neue Namen. System-Datenbank-Zugaenge (`MANDANT.SYSTEM_CREDENTIAL`, die System-DB ist fuer
  alle Mandanten gemeinsam) und Zugaenge anderer Mandanten bleiben dem Superadmin vorbehalten.
- alle anderen: keine.

Berechtigungskonzept / Regel 2.15 (Zugangsdaten), Spec PDVM_DB_VERBINDUNGEN_UND_ZUGANGSDATEN_SPEC_V1.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set

from app.core import credential_service, credential_store
from app.core.pdvm_datenbank import PdvmDatabase

MANDANT_TABLE = "asy_mandanten"
DB_FIELD = "MANDANT.CREDENTIAL"
SYSTEM_FIELD = "MANDANT.SYSTEM_CREDENTIAL"
MAIL_FIELD = "SEND_EMAIL.CREDENTIAL"
_FIELDS = (DB_FIELD, SYSTEM_FIELD, MAIL_FIELD)


@dataclass(frozen=True)
class Reference:
    mandant: str  # UID, klein geschrieben
    field: str


@dataclass(frozen=True)
class Decision:
    can_read: bool
    can_change: bool
    reason: str = ""


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def references_in(mandant_rows: List[Dict[str, Any]], name: str) -> List[Reference]:
    """Alle Stellen, an denen ein Mandantensatz den Zugang `name` nennt (Mandantensaetze ohne Tombstone)."""
    found: List[Reference] = []
    for row in mandant_rows:
        daten = _as_dict(row.get("daten"))
        for path in _FIELDS:
            group, field = path.split(".")
            if str(_as_dict(daten.get(group)).get(field) or "").strip() == name:
                found.append(Reference(str(row.get("uid")).strip().lower(), path))
    return found


async def references(name: str) -> List[Reference]:
    return references_in(await PdvmDatabase(MANDANT_TABLE).get_all(), name)


def decide(
    *, name: str, roles: Set[str], mandant: Optional[str], refs: List[Reference], exists: bool, owner: Optional[str], is_env: bool
) -> Decision:
    """Reine Entscheidungslogik (ohne Datenbankzugriff, testbar)."""
    if "superadmin" in roles:
        return Decision(True, not is_env, "Zugang kommt aus der Konfiguration (.env)" if is_env else "")
    if "admin" not in roles or not mandant:
        return Decision(False, False, "Admin-Recht im angemeldeten Mandanten erforderlich")
    mandant = mandant.strip().lower()
    mine = [r for r in refs if r.mandant == mandant]
    if refs:
        foreign = [r for r in refs if r.mandant != mandant or r.field == SYSTEM_FIELD]
        can_read = bool(mine)
        if is_env:
            return Decision(can_read, False, "Zugang kommt aus der Konfiguration (.env)")
        if foreign:
            return Decision(can_read, False, "Diesen Zugang darf nur ein superadmin ändern")
        return Decision(True, True)
    if is_env:
        return Decision(False, False, "Zugang kommt aus der Konfiguration (.env)")
    if not exists or owner == mandant:
        return Decision(True, True)
    return Decision(False, False, "Dieser Zugang gehört nicht zum angemeldeten Mandanten")


async def decide_for(name: str, *, roles: Set[str], mandant: Optional[str]) -> Decision:
    name = credential_service.validate_name(name)
    if "superadmin" in roles:
        return decide(name=name, roles=roles, mandant=mandant, refs=[], exists=True, owner=None,
                      is_env=credential_store.is_env_credential(name))
    info = await credential_service.credential_info(name)
    return decide(
        name=name, roles=roles, mandant=mandant, refs=await references(name), exists=bool(info["exists"]),
        owner=str(info["owner"]).strip().lower() if info.get("owner") else None, is_env=info.get("source") == "env",
    )


async def info_for(name: str, *, roles: Set[str], mandant: Optional[str]) -> Dict[str, Any]:
    """Metadaten fuer die Maske: nur lesbare Zugaenge; `can_change`/`can_rollback`/`reason` steuern die Bedienung."""
    decision = await decide_for(name, roles=roles, mandant=mandant)
    if not decision.can_read:
        raise credential_service.CredentialDenied(decision.reason or "Keine Berechtigung für diesen Zugang")
    info = await credential_service.credential_info(name)
    info["can_change"] = decision.can_change
    info["can_rollback"] = "superadmin" in roles and bool(info.get("has_previous"))
    info["reason"] = decision.reason
    return info


async def _test_mandant_login(mandant: str, password: str, cred_user: Optional[str]) -> None:
    from app.core import db_connection_check

    record = await PdvmDatabase(MANDANT_TABLE).get_by_uid(mandant)
    daten = _as_dict(record.get("daten") if record else None)
    if not _as_dict(daten.get("ROOT")).get("DB_CREATED_AT"):
        return
    config = db_connection_check.mandant_candidate_config(_as_dict(daten.get("MANDANT")), password=password, cred_user=cred_user)
    error = await db_connection_check.check_login(config)
    if error:
        raise credential_service.CredentialError(f"Verbindungstest fehlgeschlagen, es wurde nichts gespeichert: {error}")


async def set_checked(
    name: str,
    password: str,
    *,
    user: Optional[str],
    ssl: Optional[bool],
    roles: Set[str],
    mandant: Optional[str],
    actor_user_uid: Optional[Any],
    actor_ip: Optional[str],
) -> Dict[str, Any]:
    """Zugang setzen nach Berechtigungspruefung. Ein Admin aendert Mandanten-Zugaenge nur nach erfolgreichem Verbindungstest
    der Mandanten-Datenbank mit dem neuen Passwort (Schutz vor dem Aussperren); der alte Wert bleibt als `PREVIOUS`."""
    name = credential_service.validate_name(name)
    decision = await decide_for(name, roles=roles, mandant=mandant)
    if not decision.can_change:
        raise credential_service.CredentialDenied(decision.reason or "Keine Berechtigung für diesen Zugang")
    owner = None
    if "superadmin" not in roles:
        owner = mandant
        if any(r.mandant == str(mandant).strip().lower() and r.field == DB_FIELD for r in await references(name)):
            stored_user = (await credential_service.credential_info(name)).get("user")
            await _test_mandant_login(str(mandant), password, user or stored_user)
    return await credential_service.set_credential(
        name, password, user=user, ssl=ssl, owner=owner, actor_user_uid=actor_user_uid, actor_ip=actor_ip
    )
