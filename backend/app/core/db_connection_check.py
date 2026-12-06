"""Verbindungstest mit Zugangsdaten, bevor sie gespeichert werden (Schutz vor dem Aussperren).

Die Fehlermeldung nennt nie das Passwort.
"""
from __future__ import annotations

import asyncio
from typing import Optional

import asyncpg

from app.core.connection_manager import ConnectionConfig, ConnectionManager

TIMEOUT_SECONDS = 8.0


def mandant_candidate_config(
    mandant_info: dict, *, password: str, cred_user: Optional[str] = None, ssl: bool = False
) -> ConnectionConfig:
    """Verbindung zur Mandanten-DB aus `MANDANT.*` mit einem noch nicht gespeicherten Passwort (Adresse wie im Betrieb:
    leere Felder bedeuten die AUTH-Instanz, Benutzer: `MANDANT.USER`, sonst Benutzer des Zugangs, sonst AUTH-Benutzer)."""
    auth = ConnectionManager._auth_config_sync()

    def text(key: str) -> str:
        value = mandant_info.get(key)
        return str(value).strip() if value not in (None, "") else ""

    return ConnectionConfig(
        text("HOST") or auth.host, int(text("PORT") or auth.port), text("USER") or cred_user or auth.user,
        password, text("DATABASE"), ssl=ssl,
    )


async def check_login(config: ConnectionConfig, *, timeout: float = TIMEOUT_SECONDS) -> Optional[str]:
    """None, wenn die Anmeldung an der Datenbank gelingt, sonst eine kurze Fehlermeldung."""
    try:
        conn = await asyncio.wait_for(asyncpg.connect(**config.to_dict()), timeout)
    except asyncio.TimeoutError:
        return f"Zeitüberschreitung beim Verbinden mit {config.host}:{config.port}"
    except Exception as exc:
        text = str(exc).replace(config.password or "\0", "***") or type(exc).__name__
        return f"{text} ({config.user}@{config.host}:{config.port}/{config.database})"
    await conn.close()
    return None
