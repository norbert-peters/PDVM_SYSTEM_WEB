"""Hilfe-Policy (Hilfe und Tooltips, Regel 1.27): liest `backend/config/help_policy_v1.json`, die einzige Quelle fuer Sprachen,
Blocktypen und Grenzen des Hilfesystems (Spezifikation docs/specs/PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitt 4).

Sprachen werden ueber die zentrale I18N-Policy normalisiert (Regel 1.16); das Hilfesystem bietet nur die Sprachen aus der
Hilfe-Policy an (derzeit `DE-DE` und `EN-US`).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

from app.core.i18n_policy import SUPPORTED_LANGUAGES, normalize_language

HELP_POLICY_PATH = Path(__file__).resolve().parents[2] / "config" / "help_policy_v1.json"


@lru_cache(maxsize=1)
def policy() -> Dict[str, Any]:
    raw = json.loads(HELP_POLICY_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("help_policy_v1.json muss ein JSON-Objekt sein")
    return raw


def languages() -> List[str]:
    return [str(x).upper() for x in policy().get("languages") or []]


def default_language() -> str:
    return str(policy().get("default_language") or "DE-DE").upper()


def help_language(value: Any) -> str:
    """Normalisierte Sprache, die das Hilfesystem anbietet; sonst die Standardsprache."""
    lang = normalize_language(value)
    return lang if lang in languages() else default_language()


def limit(name: str) -> Any:
    return policy()["limits"][name]


def table_for(kind: str, scope: str) -> str:
    """Tabelle fuer `kind` (`help`/`tooltip`) und `scope` (`system`/`mandant`)."""
    return str(policy()["tables"][kind][scope])


def all_tables() -> List[str]:
    return [t for pair in policy()["tables"].values() for t in pair.values()]


def check_consistency() -> List[str]:
    """Fehlermeldungen, wenn die Hilfe-Policy der I18N-Policy widerspricht (leer = in Ordnung)."""
    problems: List[str] = []
    for lang in languages():
        if lang not in SUPPORTED_LANGUAGES:
            problems.append(f"Sprache {lang} ist in der I18N-Policy nicht unterstuetzt")
    if default_language() not in languages():
        problems.append("Standardsprache ist nicht in den Hilfe-Sprachen")
    return problems
