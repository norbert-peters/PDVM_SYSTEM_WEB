"""Zentrale Fehlerabbildung fuer Datenbankfehler (4xx statt 500)."""
from __future__ import annotations

import logging

import asyncpg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.access_errors import AccessDeniedError

logger = logging.getLogger(__name__)


async def access_denied_handler(request: Request, exc: AccessDeniedError) -> JSONResponse:
    """Verweigerte Zugriffe (Berechtigungspruefungen) als 403 mit lesbarer Meldung."""
    logger.info("Zugriff verweigert (%s %s): %s", request.method, request.url.path, exc)
    return JSONResponse(status_code=403, content={"detail": str(exc) or "Keine Berechtigung"})


async def undefined_table_handler(request: Request, exc: asyncpg.exceptions.UndefinedTableError) -> JSONResponse:
    """Verweist ein Pfad/Menue/Dialog auf eine nicht vorhandene Tabelle, ist das ein Konfigurationsfehler
    der Daten (404), kein Serverfehler."""
    logger.warning("Tabelle nicht vorhanden (%s %s): %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=404,
        content={"detail": f"Tabelle nicht vorhanden: {exc}"},
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(asyncpg.exceptions.UndefinedTableError, undefined_table_handler)
    app.add_exception_handler(AccessDeniedError, access_denied_handler)
