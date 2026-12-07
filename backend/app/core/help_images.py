"""Bilder der Hilfe (Regel 1.27, Spezifikation PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitt 7).

Bilder sind Sätze mit `ROOT.RECORD_TYPE = image` in `sys_beschreibungen` bzw. `msy_beschreibungen`, Gruppe `FILE`
(`FORMAT`, `DATA`, `WIDTH`, `HEIGHT`, `BYTES`) und `ROOT.HASH`. Die Prüfung nutzt die Bausteine des Icon-Systems
(`icon_files`: SVG wird neu aufgebaut, PNG strukturell geprüft) mit den Grenzen aus `help_policy_v1.json`.

Die UID eines Bildes ist inhaltsadressiert: `uuid5(NS_HILFE, "image:<HASH>")`. Dasselbe Bild ergibt dieselbe UID (kein Duplikat),
ein Bild ist unveränderlich; ein anderer Inhalt ist ein anderes Bild.
"""
from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import uuid
from typing import Any, Dict, Tuple

from app.core import help_policy, icon_files
from app.core.help_blocks import HelpValidationError
from app.core.help_records import NS_HILFE, root_block

IMAGE_TYPE = "image"
IMAGE_GROUPS = {"ROOT", "FILE"}
HASH_LENGTH = 16


def is_image_record(daten: Any) -> bool:
    root = daten.get("ROOT") if isinstance(daten, dict) else None
    return isinstance(root, dict) and root.get("RECORD_TYPE") == IMAGE_TYPE


def content_hash(file_format: str, stored: str) -> str:
    return hashlib.sha256(f"{file_format}:{stored}".encode("utf-8")).hexdigest()[:HASH_LENGTH]


def image_uid(file_hash: str) -> uuid.UUID:
    return uuid.uuid5(NS_HILFE, f"{IMAGE_TYPE}:{file_hash}")


def max_upload_bytes() -> int:
    limits = help_policy.policy()["images"]
    return max(limits["png_max_bytes"], limits["svg_max_bytes"])


def _classify(data: bytes) -> Tuple[str, str]:
    """SVG oder PNG am Inhalt (nicht am Dateinamen) erkennen: (Format, Daten als Text bzw. Base64)."""
    if data.startswith(icon_files.PNG_SIGNATURE):
        return "png", base64.b64encode(data).decode("ascii")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HelpValidationError("Nur SVG (UTF-8) und PNG sind erlaubt")
    if "<svg" not in text.lower():
        raise HelpValidationError("Nur SVG und PNG sind erlaubt")
    return "svg", text


def prepare_file(file_format: str, data: str) -> Dict[str, Any]:
    """Prüft und bereinigt die Dateigruppe (idempotent); liefert `FILE` samt Maßen und Größe."""
    limits = help_policy.policy()["images"]
    if file_format not in limits["formats"]:
        raise HelpValidationError("Nur SVG und PNG sind erlaubt")
    try:
        if file_format == "svg":
            if len(data.encode("utf-8")) > limits["svg_max_bytes"]:
                raise icon_files.IconFileError(f"SVG ist größer als {limits['svg_max_bytes'] // 1024} KB")
            stored, size = icon_files.sanitize_svg(data)
            raw_len = len(stored.encode("utf-8"))
        else:
            try:
                raw = base64.b64decode(data, validate=True)
            except (binascii.Error, ValueError):
                raise HelpValidationError("PNG-Daten sind kein gültiges Base64")
            size = icon_files.inspect_png(
                raw, max_bytes=limits["png_max_bytes"], max_width=limits["png_max_width"], max_height=limits["png_max_height"]
            )
            stored, raw_len = data, len(raw)
    except icon_files.IconFileError as exc:
        raise HelpValidationError(str(exc))
    return {"FORMAT": file_format, "DATA": stored, "WIDTH": size["width"], "HEIGHT": size["height"], "BYTES": raw_len}


def prepare_upload(data: bytes) -> Tuple[Dict[str, Any], str]:
    """Hochgeladene Datei prüfen: (FILE-Gruppe, Hash)."""
    if len(data) > max_upload_bytes():
        raise HelpValidationError("Datei ist zu groß")
    file_format, text = _classify(data)
    file = prepare_file(file_format, text)
    return file, content_hash(file["FORMAT"], file["DATA"])


def build_record(table: str, uid: uuid.UUID, file: Dict[str, Any], file_hash: str, stamp: str) -> Dict[str, Any]:
    root = root_block(table, uid, f"image: {file_hash}", stamp, RECORD_TYPE=IMAGE_TYPE, HASH=file_hash)
    return {"ROOT": root, "FILE": file}


def apply_image_rules(*, uid: Any, new: Dict[str, Any]) -> Dict[str, Any]:
    """Guard für Bildsätze: nur `ROOT` und `FILE`, Datei wird geprüft, `HASH` gesetzt, die UID muss zum Inhalt passen."""
    unknown = set(new) - IMAGE_GROUPS
    if unknown:
        raise HelpValidationError(f"Bildsatz: unbekannte Gruppen {sorted(unknown)}")
    file_in = new.get("FILE")
    if not isinstance(file_in, dict) or not isinstance(file_in.get("DATA"), str):
        raise HelpValidationError("Bildsatz: FILE.DATA fehlt")
    file = prepare_file(str(file_in.get("FORMAT") or "").lower(), file_in["DATA"])
    file_hash = content_hash(file["FORMAT"], file["DATA"])
    if str(image_uid(file_hash)) != str(uid).lower():
        raise HelpValidationError("Bildsatz: Die UID passt nicht zum Inhalt (Bilder sind unveränderlich)")
    out = copy.deepcopy(new)
    out["FILE"] = file
    out["ROOT"]["HASH"] = file_hash
    return out


def to_bytes(daten: Dict[str, Any]) -> Tuple[str, bytes]:
    """(Format, Bytes) eines Bildsatzes für die Auslieferung."""
    file = daten.get("FILE") if isinstance(daten.get("FILE"), dict) else {}
    fmt, data = str(file.get("FORMAT") or ""), str(file.get("DATA") or "")
    return fmt, base64.b64decode(data) if fmt == "png" else data.encode("utf-8")
