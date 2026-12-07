"""Pruefung und Bereinigung hochgeladener Icon-Dateien (SVG, PNG). Spezifikation: docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 11.

SVG werden nicht durchgereicht, sondern neu aufgebaut: nur erlaubte Elemente und Attribute, keine Skripte, Stile als
Elemente, Bilder, Verweise nach aussen oder Datenadressen. Gespeichert wird der bereinigte Text. PNG werden strukturell
(Signatur, Chunks, CRC) und nach Maßen geprueft.
"""
from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET
import zlib
from typing import Dict, Optional, Tuple

MAX_SVG_BYTES = 64 * 1024
MAX_PNG_BYTES = 64 * 1024
MAX_PNG_DIMENSION = 256
MAX_ELEMENTS = 1000
MAX_DEPTH = 16

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

ALLOWED_ELEMENTS = frozenset({
    "svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "defs",
    "linearGradient", "radialGradient", "stop", "clipPath", "mask",
})
# Beschreibende Elemente (und alles in fremden Namensraeumen wie inkscape/sodipodi) werden entfernt, nicht abgelehnt
DROPPED_ELEMENTS = frozenset({"metadata", "title", "desc", "namedview"})
PRESENTATION_ATTRIBUTES = frozenset({
    "fill", "fill-opacity", "fill-rule", "clip-rule", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
    "stroke-miterlimit", "stroke-dasharray", "stroke-dashoffset", "stroke-opacity", "opacity", "color",
    "stop-color", "stop-opacity", "clip-path", "mask",
})
ALLOWED_ATTRIBUTES = PRESENTATION_ATTRIBUTES | frozenset({
    "d", "x", "y", "cx", "cy", "r", "rx", "ry", "x1", "x2", "y1", "y2", "fx", "fy", "width", "height", "points",
    "transform", "viewBox", "preserveAspectRatio", "id", "offset", "gradientUnits", "gradientTransform",
    "clipPathUnits", "maskUnits", "maskContentUnits", "spreadMethod",
})
URL_REFERENCE = re.compile(r"url\(\s*#[A-Za-z0-9_.:-]+\s*\)", re.IGNORECASE)
NUMBER_WITH_UNIT = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(?:px)?\s*$")


class IconFileError(ValueError):
    """Die Datei ist kein zulaessiges Icon (Meldung ist fuer den Benutzer bestimmt)."""


def _check_value(name: str, value: str) -> str:
    lowered = value.lower()
    if "javascript:" in lowered or "data:" in lowered or "expression(" in lowered or "@import" in lowered:
        raise IconFileError(f"Attribut {name}: unzulässiger Wert")
    remainder = URL_REFERENCE.sub("", value)
    if "url(" in remainder.lower():
        raise IconFileError(f"Attribut {name}: Verweise nach außen sind nicht erlaubt")
    return value


def _style_attributes(style: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for declaration in style.split(";"):
        prop, sep, value = declaration.partition(":")
        prop = prop.strip().lower()
        if sep and prop in PRESENTATION_ATTRIBUTES:
            out[prop] = _check_value(prop, value.strip())
        elif sep:
            _check_value(prop, value)  # auch nicht uebernommene Eigenschaften duerfen nichts Gefaehrliches enthalten
    return out


def _local_name(tag: object) -> Optional[str]:
    if not isinstance(tag, str) or not tag.startswith("{" + SVG_NS + "}"):
        return None
    return tag.split("}", 1)[1]


def _clean(element: ET.Element, depth: int, counter: list) -> Optional[ET.Element]:
    local = _local_name(element.tag)
    if local is None or local in DROPPED_ELEMENTS:
        return None
    if local not in ALLOWED_ELEMENTS:
        raise IconFileError(f"Element <{local}> ist nicht erlaubt")
    if depth > MAX_DEPTH:
        raise IconFileError("SVG ist zu tief verschachtelt")
    counter[0] += 1
    if counter[0] > MAX_ELEMENTS:
        raise IconFileError("SVG hat zu viele Elemente")

    attributes: Dict[str, str] = {}
    for name, value in element.attrib.items():
        if name.startswith("{"):
            ns, _, local_attr = name[1:].partition("}")
            if ns == XLINK_NS and local_attr == "href" and local in {"linearGradient", "radialGradient"}:
                name = "href"
            else:
                continue  # inkscape:, sodipodi: u. a. werden entfernt
        if name.lower().startswith("on"):
            raise IconFileError(f"Ereignisattribut {name} ist nicht erlaubt")
        if name == "style":
            attributes.update(_style_attributes(value))
        elif name == "href":
            if not value.startswith("#"):
                raise IconFileError("Verweise nach außen sind nicht erlaubt")
            attributes[name] = value
        elif name in ALLOWED_ATTRIBUTES:
            attributes[name] = _check_value(name, value)

    clean = ET.Element(local, attributes)
    for child in element:
        cleaned = _clean(child, depth + 1, counter)
        if cleaned is not None:
            clean.append(cleaned)
    return clean


def _viewbox(root: ET.Element) -> Tuple[str, int, int]:
    box = root.attrib.get("viewBox")
    if box:
        parts = box.replace(",", " ").split()
        values: list = []
        if len(parts) == 4:
            try:
                values = [float(p) for p in parts]
            except ValueError:
                values = []
        if values and values[2] > 0 and values[3] > 0:
            return " ".join(parts), int(round(values[2])), int(round(values[3]))
        raise IconFileError("viewBox ist ungültig")
    width, height = NUMBER_WITH_UNIT.match(root.attrib.get("width", "")), NUMBER_WITH_UNIT.match(root.attrib.get("height", ""))
    if width and height and float(width[1]) > 0 and float(height[1]) > 0:
        return f"0 0 {width[1]} {height[1]}", int(round(float(width[1]))), int(round(float(height[1])))
    raise IconFileError("SVG braucht eine viewBox (oder Breite und Höhe in Pixeln)")


def sanitize_svg(text: str) -> Tuple[str, Dict[str, int]]:
    """Bereinigtes SVG und seine Maße (`width`, `height` aus der viewBox). Wirft IconFileError."""
    if len(text.encode("utf-8")) > MAX_SVG_BYTES:
        raise IconFileError(f"SVG ist größer als {MAX_SVG_BYTES // 1024} KB")
    lowered = text.lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        raise IconFileError("DOCTYPE und ENTITY sind nicht erlaubt")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise IconFileError(f"SVG ist nicht lesbar: {exc}")
    if root.tag != "{" + SVG_NS + "}svg":
        raise IconFileError("Wurzelelement muss <svg> im SVG-Namensraum sein")
    clean = _clean(root, 0, [0])
    if clean is None or not len(clean):
        raise IconFileError("SVG enthält keine Zeichenelemente")
    viewbox, width, height = _viewbox(clean)
    attributes = {k: v for k, v in clean.attrib.items() if k not in {"width", "height", "viewBox"}}
    clean.attrib = {"xmlns": SVG_NS, "viewBox": viewbox, **attributes}
    return ET.tostring(clean, encoding="unicode"), {"width": width, "height": height}


def inspect_png(
    data: bytes, *, max_bytes: int = MAX_PNG_BYTES, max_width: int = MAX_PNG_DIMENSION, max_height: int = MAX_PNG_DIMENSION
) -> Dict[str, int]:
    """Prueft Struktur (Signatur, Chunks, CRC) und Maße eines PNG; liefert `width`, `height`.

    Ohne Angaben gelten die Icon-Grenzen; die Hilfe (Bilder) uebergibt eigene Grenzen."""
    if len(data) > max_bytes:
        raise IconFileError(f"PNG ist größer als {max_bytes // 1024} KB")
    if not data.startswith(PNG_SIGNATURE):
        raise IconFileError("Keine PNG-Datei")
    position, width, height, seen_end, first, chunks = len(PNG_SIGNATURE), 0, 0, False, True, 0
    while position < len(data):
        if seen_end or position + 12 > len(data):
            raise IconFileError("PNG ist beschädigt")
        length, ctype = struct.unpack(">I4s", data[position:position + 8])
        end = position + 8 + length
        if end + 4 > len(data):
            raise IconFileError("PNG ist abgeschnitten")
        body = data[position + 8:end]
        crc = struct.unpack(">I", data[end:end + 4])[0]
        if zlib.crc32(ctype + body) & 0xFFFFFFFF != crc:
            raise IconFileError("PNG ist beschädigt (Prüfsumme)")
        if first:
            if ctype != b"IHDR" or length != 13:
                raise IconFileError("PNG ist beschädigt (Kopfdaten)")
            width, height = struct.unpack(">II", body[:8])
            first = False
        seen_end = ctype == b"IEND"
        position = end + 4
        chunks += 1
        if chunks > 500:
            raise IconFileError("PNG hat zu viele Abschnitte")
    if not seen_end:
        raise IconFileError("PNG ist abgeschnitten")
    if not (1 <= width <= max_width and 1 <= height <= max_height):
        raise IconFileError(f"PNG darf höchstens {max_width} × {max_height} Pixel groß sein")
    return {"width": width, "height": height}
