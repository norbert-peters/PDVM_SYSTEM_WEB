"""Fehler fuer verweigerte Zugriffe (HTTP 403).

`AccessDeniedError` wird von den Berechtigungspruefungen geworfen (Berechtigungskonzept, `PDVM_BERECHTIGUNGEN_KONZEPT_V1.md`)
und in `error_handlers` zentral auf 403 mit der Meldung als `detail` abgebildet; Router muessen sie nicht einzeln abfangen.
"""
from __future__ import annotations


class AccessDeniedError(PermissionError):
    """Der angemeldete Benutzer darf die Aktion oder den Datensatz nicht nutzen."""
