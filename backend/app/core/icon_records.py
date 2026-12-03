"""Datensatzformen von sys_icons (Spezifikation docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 4).

Reine Funktionen ohne Datenbankzugriff. Genutzt vom Seed-Werkzeug (`tools/seed_icons_v1.py`), von den Tests und spaeter
vom Dienst `icon_service` (Guard beim Schreiben, Phase 2).
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping

from app.core.icon_compose import COLOR_ROLES, HEX_COLOR_RE, LETTER_RE

ICON_TABLE = "sys_icons"
CATEGORY_DROPDOWN_NAME = "Icons::kategorie"
NAMESPACE = uuid.UUID("6f1a5b0e-2a0c-4d6b-9b3e-5d1f0c7a9e11")

KINDS = ("glyph", "app", "custom", "scheme", "master", "letters")
LANGUAGES = ("DE-DE", "EN-US")
KEY_RE_PATTERN = r"^[A-Za-z][A-Za-z0-9_-]{0,63}$"
GLYPH_TAGS = {"path", "circle", "rect", "line", "polyline", "polygon", "ellipse"}

# Inhaltsgruppe je Art (Grundlage des HASH)
CONTENT_GROUP = {
    "glyph": "GLYPH", "app": "APP", "custom": "FILE", "scheme": "SCHEME", "master": "MASTER", "letters": "LETTERS",
}

CATEGORIES: Dict[str, Dict[str, str]] = {
    "aktion": {"DE-DE": "Aktionen", "EN-US": "Actions"},
    "navigation": {"DE-DE": "Navigation", "EN-US": "Navigation"},
    "datei": {"DE-DE": "Dateien und Dokumente", "EN-US": "Files and documents"},
    "benutzer": {"DE-DE": "Benutzer und Sicherheit", "EN-US": "Users and security"},
    "daten": {"DE-DE": "Daten und Auswertung", "EN-US": "Data and analysis"},
    "kommunikation": {"DE-DE": "Kommunikation", "EN-US": "Communication"},
    "geschaeft": {"DE-DE": "Geschäft und Logistik", "EN-US": "Business and logistics"},
    "zeit": {"DE-DE": "Zeit und Kalender", "EN-US": "Time and calendar"},
    "status": {"DE-DE": "Status und Hinweise", "EN-US": "Status and notices"},
    "system": {"DE-DE": "System und Werkzeuge", "EN-US": "System and tools"},
    "ansicht": {"DE-DE": "Ansicht und Layout", "EN-US": "View and layout"},
    "ort": {"DE-DE": "Orte und Verkehr", "EN-US": "Places and transport"},
    "medien": {"DE-DE": "Medien", "EN-US": "Media"},
    "allgemein": {"DE-DE": "Allgemein", "EN-US": "General"},
}


def icon_uid(kind: str, key: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"icon:{kind}:{key}"))


def content_hash(content: Any) -> str:
    """Erste 16 Hex-Zeichen von SHA-256 ueber die kanonische JSON-Form der Inhaltsgruppe."""
    canonical = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _release(approved_at: str) -> Dict[str, str]:
    return {"STATUS": "approved", "VERSION": "v1.0.0", "APPROVED_BY": "system", "APPROVED_AT": approved_at}


def _language_groups(labels: Mapping[str, str], tags: Mapping[str, List[str]] | None, approved_at: str) -> Dict[str, Any]:
    groups: Dict[str, Any] = {}
    for lang in LANGUAGES:
        group: Dict[str, Any] = {"LABEL": labels[lang]}
        if tags is not None:
            group["TAGS"] = list(tags.get(lang) or [])
        group.update(_release(approved_at))
        groups[lang] = group
    return groups


def _record(kind: str, key: str, content: Any, *, stamp: str, extra_root: Mapping[str, Any] | None = None) -> Dict[str, Any]:
    uid = icon_uid(kind, key)
    root = {
        "TABLE": ICON_TABLE, "SELF_GUID": uid, "SELF_NAME": key, "SELF_LINK_UID": uid,
        "SELF_CREATED_AT": stamp, "SELF_MODIFIED_AT": stamp, "SELF_GILT_BIS": "9999365.99999",
        "STRUCT_VERSION_APPLIED": 1,
        "KEY": key, "KIND": kind, "CATEGORY": "", "ACTIVE": True,
        "HASH": content_hash(content), "SOURCE": "seed", "LICENSE": "",
    }
    root.update(dict(extra_root or {}))
    return {"ROOT": root, CONTENT_GROUP[kind]: content}


def build_glyph(entry: Mapping[str, Any], stamp: str, approved_at: str) -> Dict[str, Any]:
    content = {"VIEWBOX": "0 0 24 24", "NODES": entry["nodes"]}
    daten = _record("glyph", entry["key"], content, stamp=stamp, extra_root={
        "CATEGORY": entry["category"], "ALIASES": list(entry.get("aliases") or []),
        "SOURCE": "lucide", "LICENSE": "ISC",
    })
    daten.update(_language_groups(
        {"DE-DE": entry["de"]["label"], "EN-US": entry["en"]["label"]},
        {"DE-DE": entry["de"]["tags"], "EN-US": entry["en"]["tags"]},
        approved_at,
    ))
    return daten


def build_scheme(scheme: Mapping[str, Any], stamp: str, approved_at: str) -> Dict[str, Any]:
    content = {role_set: dict(scheme[role_set]) for role_set in ("LIGHT", "DARK", "GLYPH")}
    daten = _record("scheme", scheme["key"], content, stamp=stamp)
    daten.update(_language_groups(scheme["label"], None, approved_at))
    return daten


def build_app(key: str, letter: str, scheme_key: str, labels: Mapping[str, str], stamp: str, approved_at: str) -> Dict[str, Any]:
    daten = _record("app", key, {"LETTER": letter, "SCHEME": scheme_key}, stamp=stamp)
    daten.update(_language_groups(labels, None, approved_at))
    return daten


def build_custom(
    key: str,
    file_group: Mapping[str, Any],
    labels: Mapping[str, str],
    tags: Mapping[str, List[str]],
    category: str,
    stamp: str,
    approved_at: str,
) -> Dict[str, Any]:
    """Satz fuer ein hochgeladenes Icon; HASH und Dateimaße setzt der Schreib-Guard nach der Bereinigung neu."""
    daten = _record("custom", key, dict(file_group), stamp=stamp, extra_root={"CATEGORY": category, "SOURCE": "upload"})
    daten.update(_language_groups(labels, tags, approved_at))
    return daten


def build_master(master: Mapping[str, Any], stamp: str) -> Dict[str, Any]:
    return _record("master", "APP_MASTER", dict(master), stamp=stamp, extra_root={"SOURCE": "PDVM_master.svg", "LICENSE": "PDVM"})


def build_letters(letters: Mapping[str, Any], stamp: str) -> Dict[str, Any]:
    return _record("letters", "APP_LETTERS", dict(letters), stamp=stamp, extra_root={
        "SOURCE": str(letters.get("FONT") or ""), "LICENSE": str(letters.get("LICENSE") or ""),
    })


def build_category_dropdown(stamp: str) -> Dict[str, Any]:
    uid = str(uuid.uuid5(NAMESPACE, "dropdown:icons_kategorie"))
    return {
        "ROOT": {
            "TABLE": "sys_dropdowndaten", "SELF_GUID": uid, "SELF_NAME": CATEGORY_DROPDOWN_NAME, "SELF_LINK_UID": uid,
            "SELF_CREATED_AT": stamp, "SELF_MODIFIED_AT": stamp, "SELF_GILT_BIS": "9999365.99999",
            "STRUCT_VERSION_APPLIED": 1, "FIELD_KEY": "icons_kategorie", "RECORD_TYPE": "dropdown_definition",
            "DEFAULT_LANGUAGE": "DE-DE", "SUPPORTED_LANGUAGES": list(LANGUAGES),
        },
        "OPTIONS": {key: dict(labels) for key, labels in CATEGORIES.items()},
    }


def category_dropdown_uid() -> str:
    return str(uuid.uuid5(NAMESPACE, "dropdown:icons_kategorie"))


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def validate_icon_daten(daten: Mapping[str, Any]) -> List[str]:
    """Strukturpruefung eines Icon-Satzes (ohne Berechtigungen). Liefert Fehlertexte, leer = in Ordnung."""
    import re

    errors: List[str] = []
    root = daten.get("ROOT") if isinstance(daten.get("ROOT"), dict) else None
    if root is None:
        return ["ROOT fehlt"]
    kind, key = root.get("KIND"), root.get("KEY")
    if kind not in KINDS:
        return [f"KIND ungueltig: {kind!r}"]
    if not isinstance(key, str) or not re.match(KEY_RE_PATTERN, key):
        errors.append(f"KEY ungueltig: {key!r}")
    group_name = CONTENT_GROUP[kind]
    content = daten.get(group_name)
    if not isinstance(content, dict):
        return errors + [f"Gruppe {group_name} fehlt"]
    if root.get("HASH") != content_hash(content):
        errors.append("HASH passt nicht zum Inhalt")

    if kind == "glyph":
        nodes = content.get("NODES")
        if not isinstance(nodes, list) or not nodes:
            errors.append("GLYPH.NODES fehlt oder ist leer")
        else:
            for node in nodes:
                ok = (isinstance(node, list) and len(node) == 2 and node[0] in GLYPH_TAGS and isinstance(node[1], dict)
                      and all(isinstance(k, str) and isinstance(v, str) for k, v in node[1].items()))
                if not ok:
                    errors.append(f"GLYPH.NODES enthaelt einen ungueltigen Knoten: {str(node)[:60]}")
                    break
        if root.get("CATEGORY") not in CATEGORIES:
            errors.append(f"CATEGORY ungueltig: {root.get('CATEGORY')!r}")
    elif kind == "scheme":
        for mode in ("LIGHT", "DARK"):
            for role in COLOR_ROLES:
                if not HEX_COLOR_RE.match(str((content.get(mode) or {}).get(role) or "")):
                    errors.append(f"SCHEME.{mode}.{role} ist kein #RRGGBB-Wert")
        for mode in ("LIGHT", "DARK"):
            if not HEX_COLOR_RE.match(str((content.get("GLYPH") or {}).get(mode) or "")):
                errors.append(f"SCHEME.GLYPH.{mode} ist kein #RRGGBB-Wert")
    elif kind == "app":
        if not LETTER_RE.match(str(content.get("LETTER") or "")):
            errors.append("APP.LETTER muss ein Zeichen aus A-Z0-9 sein")
        if not str(content.get("SCHEME") or ""):
            errors.append("APP.SCHEME fehlt")
    elif kind == "master":
        for part in ("VIEWBOX", "FULL", "MINI", "LETTER_BOX", "MINI_BELOW_PX"):
            if part not in content:
                errors.append(f"MASTER.{part} fehlt")
    elif kind == "letters":
        glyphs = content.get("GLYPHS")
        if not isinstance(glyphs, dict) or not glyphs:
            errors.append("LETTERS.GLYPHS fehlt")
        for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
            if not (isinstance(glyphs, dict) and isinstance(glyphs.get(ch), dict) and glyphs[ch].get("D")):
                errors.append(f"LETTERS.GLYPHS.{ch} fehlt")
    elif kind == "custom":
        if content.get("FORMAT") not in {"svg", "png"} or not content.get("DATA"):
            errors.append("FILE.FORMAT/DATA fehlen")
        if root.get("CATEGORY") not in {"", None, *CATEGORIES}:
            errors.append(f"CATEGORY ungueltig: {root.get('CATEGORY')!r}")

    if kind in {"glyph", "scheme", "app", "custom"}:
        for lang in LANGUAGES:
            group = daten.get(lang)
            if not isinstance(group, dict) or not str(group.get("LABEL") or "").strip():
                errors.append(f"{lang}.LABEL fehlt")
            elif group.get("STATUS") == "approved" and not (group.get("APPROVED_BY") and group.get("APPROVED_AT")):
                errors.append(f"{lang}: freigegeben ohne APPROVED_BY/APPROVED_AT")
    return errors
