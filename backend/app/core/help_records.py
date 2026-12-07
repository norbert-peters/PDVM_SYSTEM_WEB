"""Satzregeln für Hilfe und Tooltips: UIDs, Schreibregeln (Entwurf/Freigabe) und Zusammensetzen (Regel 1.27).

Reine Funktionen ohne Datenbankzugriff (Spezifikation PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitte 4 und 5).

Ein Satz je Ziel; die UID ist `uuid5(NS_HILFE, "<Typ>:<Ziel-UID>")`, der Mandantensatz trägt dieselbe UID wie der Systemsatz.
Je Sprache gibt es die **freigegebene Fassung** (Inhalt direkt in der Sprachgruppe, dazu `STATUS`, `VERSION`, `APPROVED_BY/AT`) und
höchstens einen **Entwurf** (`DRAFT`). Die freigegebene Fassung ändert sich nur durch eine Freigabe des Entwurfs; die Freigabefelder
setzt immer der Server.
"""
from __future__ import annotations

import copy
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from app.core import help_blocks, help_policy
from app.core.help_blocks import HelpValidationError
from app.core.pdvm_datetime import now_pdvm_str

NS_HILFE = uuid.UUID("6c0d4e52-3f1a-4b8e-9d27-5a1e8b7c4f90")
STATUSES = ("new", "review", "approved")
META_FIELDS = ("STATUS", "VERSION", "APPROVED_BY", "APPROVED_AT")
DRAFT_META_FIELDS = ("STATUS", "UPDATED_BY", "UPDATED_AT")
CONTENT_KEYS = {"help": ("TITLE", "BLOCKS", "MODE"), "tooltip": ("TEXT",)}
RESERVED_UIDS = {
    "00000000-0000-0000-0000-000000000000", "55555555-5555-5555-5555-555555555555", "66666666-6666-6666-6666-666666666666",
}
VERSION_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
ROOT_FIELDS = {"TABLE", "SELF_GUID", "SELF_NAME", "SELF_LINK_UID", "SELF_CREATED_AT", "SELF_MODIFIED_AT", "SELF_GILT_BIS",
               "STRUCT_VERSION_APPLIED", "RECORD_TYPE", "TARGET_TYPE", "TARGET_UID", "CONTEXT_UID", "PARENT", "SORT", "APP"}


def kind_of_type(target_type: str) -> str:
    """`help` oder `tooltip` je nach Zieltyp."""
    for kind, types in help_policy.policy()["target_types"].items():
        if target_type in types:
            return kind
    raise HelpValidationError(f"Unbekannter Zieltyp: {target_type!r}")


def kind_of_table(table: str) -> Tuple[str, str]:
    """(`help`/`tooltip`, `system`/`mandant`) zur Tabelle; ValueError, wenn es keine Hilfetabelle ist."""
    name = str(table or "").strip().lower()
    for kind, scopes in help_policy.policy()["tables"].items():
        for scope, table_name in scopes.items():
            if table_name == name:
                return kind, scope
    raise ValueError(f"Keine Hilfetabelle: {table}")


def is_help_table(table: Any) -> bool:
    return str(table or "").strip().lower() in help_policy.all_tables()


def split_frame_tab(target_uid: Any) -> Tuple[str, int]:
    """Ziel eines Frame-Reiters: `<Frame-UID>:<Reiternummer>` (1 bis 99) → (Frame-UID, Nummer)."""
    frame_uid, sep, number = str(target_uid).strip().lower().partition(":")
    try:
        frame_uid = str(uuid.UUID(frame_uid))
        index = int(number)
    except (ValueError, AttributeError, TypeError):
        raise HelpValidationError("Ziel-UID ungültig (erwartet <Frame-UID>:<Reiternummer>)")
    if not sep or not 1 <= index <= 99 or number != str(index):
        raise HelpValidationError("Ziel-UID ungültig (erwartet <Frame-UID>:<Reiternummer>)")
    return frame_uid, index


def target_uuid(target_type: str, target_uid: Any) -> uuid.UUID:
    """UID des Satzes zu einem Ziel; Ziel-UID muss eine UUID sein (Frame-Reiter: `<Frame-UID>:<Reiternummer>`)."""
    kind_of_type(target_type)
    if target_type == "frame_tab":
        frame_uid, index = split_frame_tab(target_uid)
        return uuid.uuid5(NS_HILFE, f"{target_type}:{frame_uid}:{index}")
    try:
        target = str(uuid.UUID(str(target_uid))).lower()
    except (ValueError, AttributeError, TypeError):
        raise HelpValidationError("Ziel-UID ungültig")
    return uuid.uuid5(NS_HILFE, f"{target_type}:{target}")


def root_block(table: str, uid: uuid.UUID, name: str, stamp: str, **extra: Any) -> Dict[str, Any]:
    return {
        "TABLE": table, "SELF_GUID": str(uid), "SELF_NAME": name, "SELF_LINK_UID": str(uid),
        "SELF_CREATED_AT": stamp, "SELF_MODIFIED_AT": stamp, "SELF_GILT_BIS": "9999365.99999", "STRUCT_VERSION_APPLIED": 1, **extra,
    }


def record_name(target_type: str, target_uid: Any) -> str:
    kind = kind_of_type(target_type)
    return f"{'help' if kind == 'help' else 'tooltip'}: {target_type}: {str(target_uid)[:8]}"


def new_version(old: Optional[str]) -> str:
    """Erste Freigabe `v1.0.0`, danach wird die Patch-Zahl erhöht."""
    match = VERSION_RE.match(str(old or ""))
    if not match:
        return "v1.0.0"
    major, minor, patch = (int(x) for x in match.groups())
    return f"v{major}.{minor}.{patch + 1}"


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def content_of(kind: str, group: Any) -> Dict[str, Any]:
    """Inhaltsfelder einer Sprachgruppe bzw. eines Entwurfs (ohne Freigabe-/Entwurfsfelder)."""
    g = _as_dict(group)
    return {k: copy.deepcopy(g[k]) for k in CONTENT_KEYS[kind] if k in g}


def _validate_content(kind: str, scope: str, content: Dict[str, Any], where: str) -> Dict[str, Any]:
    if not content:
        return {}
    if kind == "help":
        return help_blocks.validate_help_content(content, scope=scope, where=where)
    return help_blocks.validate_tooltip_content(content, where=where)


def _validate_root(kind: str, uid: Any, daten: Dict[str, Any]) -> None:
    root = _as_dict(daten.get("ROOT"))
    target_type = root.get("TARGET_TYPE")
    if target_type not in help_policy.policy()["target_types"][kind]:
        raise HelpValidationError("ROOT.TARGET_TYPE ungültig")
    record_type = root.get("RECORD_TYPE")
    allowed = {"help": ("help", "chapter"), "tooltip": ("tooltip",)}[kind]
    if record_type not in allowed:
        raise HelpValidationError(f"ROOT.RECORD_TYPE muss {list(allowed)} sein")
    if (record_type == "chapter") != (target_type == "chapter"):
        raise HelpValidationError("RECORD_TYPE chapter gehört genau zum Zieltyp chapter")
    if str(target_uuid(target_type, root.get("TARGET_UID"))) != str(uid).lower():
        raise HelpValidationError("Die UID des Satzes passt nicht zu Zieltyp und Ziel")
    for field in ("PARENT", "APP"):
        if root.get(field) not in (None, "") and not isinstance(root.get(field), str):
            raise HelpValidationError(f"ROOT.{field} ungültig")
    if root.get("SORT") is not None and (isinstance(root.get("SORT"), bool) or not isinstance(root.get("SORT"), (int, float))):
        raise HelpValidationError("ROOT.SORT muss eine Zahl sein")


def apply_write_rules(
    *,
    kind: str,
    scope: str,
    uid: Any,
    old: Optional[Dict[str, Any]],
    new: Dict[str, Any],
    actor: Optional[str],
    trusted: bool,
    now: Optional[str] = None,
) -> Dict[str, Any]:
    """Prüft einen Schreibzugriff und liefert die zu speichernden Daten.

    - Struktur: ROOT, Sprachen aus der Hilfe-Policy, Inhalte (Blöcke bzw. Tooltip-Text) werden geprüft und normalisiert.
    - Entwurf und Freigabe (nur mit Session, `trusted=False`): Die freigegebene Fassung ändert sich ausschließlich dadurch, dass ein
      vorhandener Entwurf unverändert übernommen und entfernt wird (Freigabe); `STATUS`, `VERSION`, `APPROVED_BY/AT` setzt dann der Server.
      Jede andere Änderung der freigegebenen Fassung wird abgelehnt; die Freigabefelder werden nie vom Aufrufer übernommen. Ein neuer oder
      geänderter Entwurf bekommt `STATUS = review`, `UPDATED_BY` und `UPDATED_AT`.
    - `trusted` (Seeds, Migrationen ohne Session): nur die Strukturprüfung; Freigabefelder bleiben, wie übergeben.
    """
    if str(uid).lower() in RESERVED_UIDS:
        return new
    stamp = now or now_pdvm_str()
    old = _as_dict(old)
    out = copy.deepcopy(new)
    _validate_root(kind, uid, out)
    languages = set(help_policy.languages())
    for lang in [g for g in out if g not in ("ROOT", "TEMPLATES")]:
        if lang not in languages:
            raise HelpValidationError(f"Sprache {lang} wird nicht angeboten")
    for lang in [g for g in old if g not in ("ROOT", "TEMPLATES")]:
        if lang in languages and lang not in out and content_of(kind, old.get(lang)) and not trusted:
            raise HelpValidationError(f"{lang}: die freigegebene Fassung kann nicht entfernt werden")

    for lang in languages:
        if lang not in out:
            continue
        group = _as_dict(out[lang])
        old_group = _as_dict(old.get(lang))
        main = _validate_content(kind, scope, content_of(kind, group), f"{lang}")
        draft_raw = group.get("DRAFT")
        draft = _validate_content(kind, scope, content_of(kind, draft_raw), f"{lang}.DRAFT") if draft_raw else {}
        old_main = _validate_content(kind, scope, content_of(kind, old_group), f"{lang} (alt)") if content_of(kind, old_group) else {}
        old_draft_raw = old_group.get("DRAFT")
        old_draft = _validate_content(kind, scope, content_of(kind, old_draft_raw), f"{lang}.DRAFT (alt)") if old_draft_raw else {}

        clean: Dict[str, Any] = dict(main)
        if trusted:
            for field in META_FIELDS:
                if field in group:
                    clean[field] = group[field]
            if group.get("STATUS") is not None and group["STATUS"] not in STATUSES:
                raise HelpValidationError(f"{lang}: STATUS ungültig")
        elif main != old_main:
            is_approval = bool(old_draft) and not draft and main == old_draft
            if not is_approval:
                raise HelpValidationError(
                    f"{lang}: Die freigegebene Fassung ändert sich nur durch Freigabe eines Entwurfs"
                )
            clean.update({"STATUS": "approved", "VERSION": new_version(old_group.get("VERSION")), "APPROVED_BY": actor, "APPROVED_AT": stamp})
        else:
            for field in META_FIELDS:
                if field in old_group:
                    clean[field] = old_group[field]

        if draft:
            draft_out = dict(draft)
            if trusted:
                draft_out["STATUS"] = _as_dict(draft_raw).get("STATUS") or "new"
                for field in ("UPDATED_BY", "UPDATED_AT"):
                    if field in _as_dict(draft_raw):
                        draft_out[field] = draft_raw[field]
            elif draft == old_draft and old_draft_raw:
                for field in DRAFT_META_FIELDS:
                    if field in _as_dict(old_draft_raw):
                        draft_out[field] = old_draft_raw[field]
            else:
                draft_out.update({"STATUS": "review", "UPDATED_BY": actor, "UPDATED_AT": stamp})
            clean["DRAFT"] = draft_out
        if clean:
            out[lang] = clean
        else:
            out.pop(lang, None)
    return out


# --- Zusammensetzen -----------------------------------------------------------------------------------------------------------

def _usable(kind: str, group: Any, *, see_draft: bool) -> Optional[Tuple[Dict[str, Any], bool]]:
    """(Inhalt, ist_Entwurf) der Fassung, die der Betrachter sieht; None, wenn es nichts zu sehen gibt."""
    g = _as_dict(group)
    if see_draft and _as_dict(g.get("DRAFT")) and content_of(kind, g["DRAFT"]):
        return content_of(kind, g["DRAFT"]), True
    if content_of(kind, g) and g.get("STATUS") == "approved":
        return content_of(kind, g), False
    return None


def compose_help(
    system: Optional[Dict[str, Any]], mandant: Optional[Dict[str, Any]], language: str, *, see_system_draft: bool, see_mandant_draft: bool
) -> Dict[str, Any]:
    """Setzt die Hilfe aus Systemsatz und Mandantensatz zusammen (Abschnitt 5.1).

    Ersetzen: Der Mandantentext ersetzt den Systemtext. Ergänzen: Er folgt dem Systemtext als eigener Abschnitt (`sections`).
    Fehlt die Sprache in beiden, gilt die Standardsprache (`fallback`).
    """
    default = help_policy.default_language()
    for lang in dict.fromkeys([language, default]):
        sys_part = _usable("help", _as_dict(system).get(lang), see_draft=see_system_draft)
        man_part = _usable("help", _as_dict(mandant).get(lang), see_draft=see_mandant_draft)
        if not sys_part and not man_part:
            continue
        sys_c, sys_draft = sys_part if sys_part else ({}, False)
        man_c, man_draft = man_part if man_part else ({}, False)
        sections: List[Dict[str, Any]] = []
        title = sys_c.get("TITLE", "")
        if man_c and man_c.get("MODE") == "replace":
            sections.append({"source": "mandant", "mode": "replace", "draft": man_draft, "blocks": man_c.get("BLOCKS", [])})
            title = man_c.get("TITLE") or title
            source = "mandant"
        else:
            if sys_c:
                sections.append({"source": "system", "mode": "base", "draft": sys_draft, "blocks": sys_c.get("BLOCKS", [])})
            if man_c:
                sections.append({"source": "mandant", "mode": "append", "draft": man_draft, "blocks": man_c.get("BLOCKS", [])})
            source = "both" if sys_c and man_c else ("system" if sys_c else "mandant")
            if not title:
                title = man_c.get("TITLE", "")
        return {
            "exists": True, "language": lang, "fallback": lang != language, "title": title, "sections": sections, "source": source,
            "draft": any(s["draft"] for s in sections),
        }
    return {"exists": False, "language": language, "fallback": False, "title": "", "sections": [], "source": "none", "draft": False}


def compose_tooltip(
    system: Optional[Dict[str, Any]], mandant: Optional[Dict[str, Any]], language: str, *, see_system_draft: bool, see_mandant_draft: bool
) -> Optional[str]:
    """Tooltip-Text: Der Mandantentext ersetzt den Systemtext; fehlt die Sprache, gilt die Standardsprache."""
    default = help_policy.default_language()
    for lang in dict.fromkeys([language, default]):
        for record, see in ((mandant, see_mandant_draft), (system, see_system_draft)):
            part = _usable("tooltip", _as_dict(record).get(lang), see_draft=see)
            if part and part[0].get("TEXT"):
                return part[0]["TEXT"]
    return None
