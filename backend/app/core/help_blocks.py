"""Hilfetexte als Blöcke: Prüfung und Normalisierung (Regel 1.27, Spezifikation PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitt 4.3).

Reine Funktionen ohne Datenbankzugriff. Die Grenzen und Blocktypen kommen aus `help_policy` (`help_policy_v1.json`).
Hilfetexte enthalten **kein HTML**: Blöcke werden vom Frontend als Elemente gebaut; im Text sind nur `**fett**`, `*kursiv*`,
`` `code` `` sowie Links `[Text](help:<Typ>/<UID>)` und `[Text](https://…)` vorgesehen. Hier wird nur geprüft, dass Links diese
beiden Formen haben (das Frontend nutzt dieselbe Link-Regel).
"""
from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List

from app.core import help_policy


class HelpValidationError(ValueError):
    """Ungültiger Hilfetext (API: 400)."""


LINK_RE = re.compile(r"\[([^\]\n]*)\]\(([^)\n]*)\)")
HELP_LINK_RE = re.compile(r"^help:([a-z_]+)/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})$")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
MAX_URL_CHARS = 500


def _text(value: Any, where: str, *, limit_name: str = "max_text_chars", required: bool = True) -> str:
    if not isinstance(value, str):
        raise HelpValidationError(f"{where}: Text erwartet")
    text = value.strip()
    if CONTROL_CHARS_RE.search(text):
        raise HelpValidationError(f"{where}: Steuerzeichen sind nicht erlaubt")
    if required and not text:
        raise HelpValidationError(f"{where}: darf nicht leer sein")
    if len(text) > int(help_policy.limit(limit_name)):
        raise HelpValidationError(f"{where}: höchstens {help_policy.limit(limit_name)} Zeichen")
    return text


def validate_link(url: str, where: str) -> None:
    """Erlaubt sind `https://…` (ohne Leerzeichen) und `help:<Hilfetyp>/<UID>`; alles andere ist ungültig."""
    if len(url) > MAX_URL_CHARS or re.search(r"\s", url):
        raise HelpValidationError(f"{where}: ungültiger Link")
    if url.startswith("https://") and len(url) > len("https://"):
        return
    match = HELP_LINK_RE.match(url)
    if match and match.group(1) in help_policy.policy()["target_types"]["help"]:
        return
    raise HelpValidationError(f"{where}: Links sind nur als https://… oder help:<Typ>/<UID> erlaubt")


def inline_text(value: Any, where: str, *, limit_name: str = "max_text_chars", required: bool = True) -> str:
    """Text mit Auszeichnung: Länge, Steuerzeichen und Links prüfen."""
    text = _text(value, where, limit_name=limit_name, required=required)
    for label, url in LINK_RE.findall(text):
        if not label.strip():
            raise HelpValidationError(f"{where}: Link ohne Text")
        validate_link(url, where)
    return text


def _check_keys(block: Dict[str, Any], allowed: List[str], where: str) -> None:
    unknown = set(block) - {"ID", "TYPE", *allowed}
    if unknown:
        raise HelpValidationError(f"{where}: unbekannte Felder {sorted(unknown)}")


def _image_ref(value: Any, where: str) -> str:
    try:
        return str(uuid.UUID(str(value))).lower()
    except (ValueError, AttributeError, TypeError):
        raise HelpValidationError(f"{where}: REF muss eine UID sein")


def validate_block(block: Any, where: str) -> Dict[str, Any]:
    if not isinstance(block, dict):
        raise HelpValidationError(f"{where}: Block erwartet")
    kind = block.get("TYPE")
    types = help_policy.policy()["block_types"]
    if kind not in types:
        raise HelpValidationError(f"{where}: unbekannter Blocktyp {kind!r}")
    spec = types[kind]
    _check_keys(block, spec["fields"], where)
    block_id = block.get("ID")
    if not isinstance(block_id, str) or not re.match(help_policy.limit("block_id_pattern"), block_id):
        raise HelpValidationError(f"{where}: ID ungültig")
    out: Dict[str, Any] = {"ID": block_id, "TYPE": kind}

    if kind in ("h1", "h2", "h3"):
        out["TEXT"] = inline_text(block.get("TEXT"), f"{where}.TEXT")
    elif kind == "p":
        out["TEXT"] = inline_text(block.get("TEXT"), f"{where}.TEXT")
        variant = block.get("VARIANT")
        if variant is not None:
            if variant not in spec["variants"]:
                raise HelpValidationError(f"{where}: VARIANT muss {spec['variants']} sein")
            if variant != "normal":
                out["VARIANT"] = variant
    elif kind in ("note", "important", "warning", "tip"):
        out["TEXT"] = inline_text(block.get("TEXT"), f"{where}.TEXT")
        if block.get("TITLE") not in (None, ""):
            out["TITLE"] = inline_text(block.get("TITLE"), f"{where}.TITLE", limit_name="max_title_chars")
    elif kind in ("ul", "ol"):
        items = block.get("ITEMS")
        if not isinstance(items, list) or not items:
            raise HelpValidationError(f"{where}: ITEMS braucht mindestens einen Eintrag")
        if len(items) > int(help_policy.limit("max_list_items")):
            raise HelpValidationError(f"{where}: höchstens {help_policy.limit('max_list_items')} Einträge")
        out["ITEMS"] = [inline_text(item, f"{where}.ITEMS[{i}]") for i, item in enumerate(items)]
    elif kind == "image":
        out["REF"] = _image_ref(block.get("REF"), f"{where}.REF")
        out["ALT"] = _text(block.get("ALT"), f"{where}.ALT", limit_name="max_title_chars")
        if block.get("CAPTION") not in (None, ""):
            out["CAPTION"] = inline_text(block.get("CAPTION"), f"{where}.CAPTION", limit_name="max_title_chars")
        width = block.get("WIDTH")
        if width is not None:
            if isinstance(width, bool) or width not in spec["widths"]:
                raise HelpValidationError(f"{where}: WIDTH muss {spec['widths']} sein")
            out["WIDTH"] = width
    elif kind == "code":
        out["TEXT"] = _text(block.get("TEXT"), f"{where}.TEXT")
    return out


def validate_blocks(blocks: Any, where: str = "BLOCKS") -> List[Dict[str, Any]]:
    """Prüft die Blockliste und liefert die normalisierte Fassung (nur bekannte Felder, bereinigte Texte)."""
    if not isinstance(blocks, list):
        raise HelpValidationError(f"{where}: Liste erwartet")
    if len(blocks) > int(help_policy.limit("max_blocks")):
        raise HelpValidationError(f"{where}: höchstens {help_policy.limit('max_blocks')} Blöcke")
    out: List[Dict[str, Any]] = []
    seen = set()
    for index, block in enumerate(blocks):
        clean = validate_block(block, f"{where}[{index}]")
        if clean["ID"] in seen:
            raise HelpValidationError(f"{where}[{index}]: ID {clean['ID']!r} kommt doppelt vor")
        seen.add(clean["ID"])
        out.append(clean)
    return out


def validate_help_content(content: Any, *, scope: str, where: str = "Hilfetext") -> Dict[str, Any]:
    """Inhalt eines Hilfetextes je Sprache: `TITLE`, `BLOCKS`, bei Mandantentexten `MODE` (`replace`/`append`)."""
    if not isinstance(content, dict):
        raise HelpValidationError(f"{where}: Objekt erwartet")
    unknown = set(content) - {"TITLE", "BLOCKS", "MODE"}
    if unknown:
        raise HelpValidationError(f"{where}: unbekannte Felder {sorted(unknown)}")
    out: Dict[str, Any] = {
        "TITLE": inline_text(content.get("TITLE", ""), f"{where}.TITLE", limit_name="max_title_chars", required=False),
        "BLOCKS": validate_blocks(content.get("BLOCKS", []), f"{where}.BLOCKS"),
    }
    mode = content.get("MODE")
    if scope == "mandant":
        if mode not in ("replace", "append"):
            raise HelpValidationError(f"{where}: MODE muss replace oder append sein")
        out["MODE"] = mode
    elif mode is not None:
        raise HelpValidationError(f"{where}: MODE gibt es nur bei Mandantentexten")
    return out


def validate_tooltip_content(content: Any, where: str = "Tooltip") -> Dict[str, Any]:
    """Tooltip je Sprache: ein Text ohne Auszeichnung."""
    if not isinstance(content, dict) or set(content) - {"TEXT"}:
        raise HelpValidationError(f"{where}: nur das Feld TEXT ist erlaubt")
    return {"TEXT": _text(content.get("TEXT"), f"{where}.TEXT", limit_name="max_tooltip_chars")}
