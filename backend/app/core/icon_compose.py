"""App-Icons aus dem Master zusammensetzen (Spezifikation docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 5).

Reine Funktionen ohne Datenbankzugriff: Master, Buchstaben und Farben werden uebergeben. Die Ausgabe ist ein in sich
geschlossenes SVG, byteweise deterministisch (gleiche Eingabe, gleiches Ergebnis).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Mapping

COLOR_ROLES = ("HELL", "DUNKEL", "PDVM", "BUCH")
MODES = ("light", "dark")
LAYOUTS = ("full", "mini")
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
LETTER_RE = re.compile(r"^[A-Z0-9]$")


def _num(value: float, digits: int = 3) -> str:
    text = f"{value:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def resolve_colors(scheme: Mapping[str, Any], mode: str, override: Mapping[str, Any] | None = None) -> Dict[str, str]:
    """Farben der vier Rollen fuer einen Modus; `override` (APP.OVERRIDE) ueberschreibt einzelne Rollen."""
    if mode not in MODES:
        raise ValueError(f"Modus ungueltig: {mode!r}")
    colors = dict((scheme.get(mode.upper()) or {}))
    colors.update(dict(((override or {}).get(mode.upper())) or {}))
    for role in COLOR_ROLES:
        value = colors.get(role)
        if not isinstance(value, str) or not HEX_COLOR_RE.match(value):
            raise ValueError(f"Farbe {role} ({mode}) ist kein #RRGGBB-Wert: {value!r}")
    return {role: colors[role].upper() for role in COLOR_ROLES}


def _letter_element(master: Mapping[str, Any], letters: Mapping[str, Any], letter: str, layout: str) -> str:
    if not LETTER_RE.match(letter or ""):
        raise ValueError(f"Buchstabe ungueltig: {letter!r}")
    glyph = (letters.get("GLYPHS") or {}).get(letter)
    if not glyph:
        raise ValueError(f"Buchstabe {letter!r} ist nicht im Buchstabensatz")
    box = (master.get("LETTER_BOX") or {}).get(layout.upper())
    if not box:
        raise ValueError(f"Master hat keine LETTER_BOX fuer {layout}")
    xmin, ymin, xmax, ymax = glyph["BBOX"]
    cap = float(letters["CAP_HEIGHT"])
    width = max(float(xmax) - float(xmin), 1.0)
    scale = min(float(box["H"]) / cap, float(box["W"]) / width)
    tx = float(box["X"]) + float(box["W"]) / 2 - scale * (float(xmin) + float(xmax)) / 2
    ty = float(box["Y"]) + float(box["H"])
    transform = f"translate({_num(tx)} {_num(ty)}) scale({_num(scale, 5)})"
    return f'<path transform="{transform}" d="{glyph["D"]}" fill="{{{{BUCH}}}}"/>'


def compose_app_svg(
    master: Mapping[str, Any],
    letters: Mapping[str, Any],
    *,
    letter: str,
    colors: Mapping[str, str],
    layout: str = "full",
) -> str:
    if layout not in LAYOUTS:
        raise ValueError(f"Layout ungueltig: {layout!r}")
    inner = str(master.get(layout.upper()) or "")
    if not inner:
        raise ValueError(f"Master hat kein Layout {layout}")
    inner = inner.replace("{{LETTER}}", _letter_element(master, letters, letter, layout))
    for role in COLOR_ROLES:
        value = colors.get(role)
        if not isinstance(value, str) or not HEX_COLOR_RE.match(value):
            raise ValueError(f"Farbe {role} ist kein #RRGGBB-Wert: {value!r}")
        inner = inner.replace("{{" + role + "}}", value.upper())
    if "{{" in inner:
        raise ValueError("Master enthaelt unbekannte Platzhalter")
    viewbox = str(master.get("VIEWBOX") or "0 0 1024 1024")
    _, _, w, h = viewbox.split()
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{viewbox}" width="{w}" height="{h}">{inner}</svg>'
