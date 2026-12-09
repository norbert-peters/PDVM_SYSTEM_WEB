"""Anwendungshilfe: Inhaltsverzeichnis, Felder einer Maske und Suche (Regel 1.27, Spezifikation Abschnitt 11).

- `toc`: Kapitel (Allgemein) und je verfügbare Anwendung ihre Menüs mit den Dialogen und Views, zu denen es eine Hilfe gibt.
- `fields_of`: die Hilfe der Felder eines Dialogs bzw. Frames in der Reihenfolge des Frames („Felder dieser Maske“).
- `search`: Volltext über die freigegebenen, sichtbaren Texte einer Sprache; der Index liegt je Mandant, Sprache und Entwurfsmodus im
  Speicher und wird bei jedem Schreibzugriff auf die Hilfetabellen verworfen (`help_service.invalidate_help_cache`).
Router ohne SQL (Regel 1.1): alle Lesezugriffe laufen hier und in `help_service`.
"""
from __future__ import annotations

import re
import time
import uuid
from typing import Any, Dict, Iterable, List, Optional, Tuple

import asyncpg

from app.core import access_service, help_policy, help_records, help_service, help_visibility
from app.core.help_service import _as_dict, _db, _flags, _scope_key

INDEX_TTL_SECONDS = 60.0
MAX_QUERY_TOKENS = 8
MAX_HITS = 30
CANDIDATE_LIMIT = 150
SNIPPET_CHARS = 140
HELP_RECORD_TYPES = ["help", "chapter"]
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_MARKUP = re.compile(r"[*`]+")
_DIALOG_HANDLERS = {"go_dialog", "go_pdvm_dialog", "go_pdvm_edit"}
_MENU_GROUPS_SKIPPED = {"ROOT"}


def inline_text(text: Any) -> str:
    """Text ohne Auszeichnung (Links werden zu ihrem Text)."""
    return _MARKUP.sub("", _LINK.sub(r"\1", str(text or ""))).strip()


def blocks_text(blocks: Iterable[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for block in blocks:
        for key in ("TITLE", "TEXT", "CAPTION", "ALT"):
            if block.get(key):
                parts.append(inline_text(block[key]))
        parts.extend(inline_text(item) for item in block.get("ITEMS") or [])
    return "\n".join(p for p in parts if p)


# --- Sätze ----------------------------------------------------------------------------------------------------------------------

Records = Dict[Tuple[str, str], Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]]  # (Typ, UID) -> (System, Mandant)


async def _records(gcs: Any) -> Records:
    """Alle Hilfesätze (Hilfe und Kapitel, ohne Bilder) von System und Mandant; je Mandant 60 s im Speicher."""
    key = ("records", _scope_key(gcs, "mandant"))
    hit = help_service._index_cache.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    found: Dict[str, List[Dict[str, Any]]] = {}
    for scope in ("system", "mandant"):
        table = help_policy.table_for("help", scope)
        try:
            rows = await _db(table, gcs).get_all(
                where=f"{access_service.ACTIVE_ROWS} AND daten->'ROOT'->>'RECORD_TYPE' = ANY($1::text[])", params=(HELP_RECORD_TYPES,))
        except asyncpg.exceptions.UndefinedTableError:  # Mandanten-DB ohne die Tabelle
            rows = []
        found[scope] = [_as_dict(r.get("daten")) for r in rows]
    out: Records = {}
    for scope, index in (("system", 0), ("mandant", 1)):
        for daten in found[scope]:
            root = _as_dict(daten.get("ROOT"))
            target = (str(root.get("TARGET_TYPE") or ""), str(root.get("TARGET_UID") or "").lower())
            if not target[0] or not target[1]:
                continue
            pair = list(out.get(target, (None, None)))
            pair[index] = daten
            out[target] = (pair[0], pair[1])
    help_service._index_cache[key] = (time.monotonic() + INDEX_TTL_SECONDS, out)
    return out


async def _drafts_allowed(gcs: Any, requested: bool) -> Tuple[bool, bool]:
    """(Entwürfe des Systems sichtbar, Entwürfe des Mandanten sichtbar): nur auf Wunsch und nur mit der Rolle."""
    _, can_sys, can_man = await _flags(gcs)
    return requested and can_sys, requested and can_man


def _compose(pair: Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]], language: str, drafts: Tuple[bool, bool]) -> Dict[str, Any]:
    return help_records.compose_help(pair[0], pair[1], language, see_system_draft=drafts[0], see_mandant_draft=drafts[1])


def _root(pair: Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]) -> Dict[str, Any]:
    return help_service._root_of(*pair)


def _plain_sections(composed: Dict[str, Any]) -> str:
    return "\n".join(blocks_text(section["blocks"]) for section in composed["sections"])


# --- Inhaltsverzeichnis ------------------------------------------------------------------------------------------------------------

def _chapter_nodes(records: Records, language: str, drafts: Tuple[bool, bool], snap: access_service.AccessSnapshot) -> List[Dict[str, Any]]:
    nodes: Dict[str, Dict[str, Any]] = {}
    for (target_type, uid), pair in records.items():
        if target_type != "chapter":
            continue
        root = _root(pair)
        app = str(root.get("APP") or "").strip().lower()
        if app and not snap.app_available(app):
            continue
        composed = _compose(pair, language, drafts)
        if not composed["exists"]:
            continue
        nodes[uid] = {
            "title": composed["title"] or uid, "type": "chapter", "uid": uid, "draft": composed["draft"], "children": [],
            "parent": str(root.get("PARENT") or "").strip().lower(), "sort": root.get("SORT") if isinstance(root.get("SORT"), (int, float)) else 1000,
        }
    top: List[Dict[str, Any]] = []
    for node in nodes.values():
        parent = nodes.get(node["parent"])
        (parent["children"] if parent and parent is not node else top).append(node)

    def finish(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        items.sort(key=lambda n: (n["sort"], n["title"].lower()))
        for n in items:
            n.pop("parent", None)
            n.pop("sort", None)
            finish(n["children"])
        return items

    return finish(top)


def _command_target(item: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    command = _as_dict(item.get("command"))
    params = _as_dict(command.get("params"))
    handler = str(command.get("handler") or "")
    if handler in _DIALOG_HANDLERS:
        uid = params.get("dialog_guid") or params.get("guid")
        kind = "dialog"
    elif handler == "go_view":
        uid = params.get("view_guid") or params.get("guid")
        kind = "view"
    else:
        return None
    try:
        return kind, str(uuid.UUID(str(uid))).lower()
    except (ValueError, TypeError, AttributeError):
        return None


async def _menu_items(gcs: Any, menu_uid: str) -> Dict[str, Dict[str, Any]]:
    """Alle Einträge eines Menüs (alle Gruppen); Template-Platzhalter (`SPACER` mit `template_guid`) werden durch die Einträge der Vorlage ersetzt."""
    row = await _db("sys_menudaten", gcs).get_by_uid(uuid.UUID(menu_uid))
    daten = _as_dict(row.get("daten")) if row else {}
    items: Dict[str, Dict[str, Any]] = {}
    for group, entries in daten.items():
        if group in _MENU_GROUPS_SKIPPED or not isinstance(entries, dict):
            continue
        for key, item in entries.items():
            if isinstance(item, dict):
                items[str(key)] = item
    for key, item in list(items.items()):
        template = str(item.get("template_guid") or "").strip()
        if str(item.get("type") or "").upper() != "SPACER" or not template:
            continue
        try:
            trow = await _db("sys_menudaten", gcs).get_by_uid(uuid.UUID(template))
        except ValueError:
            continue
        template_items = {k: v for k, v in _as_dict(_as_dict(trow.get("daten") if trow else None).get("TEMPLATE")).items() if isinstance(v, dict)}
        for tkey, titem in template_items.items():
            inner = str(titem.get("parent_guid") or "")
            parent = f"{key}:{inner}" if inner in template_items else item.get("parent_guid")
            items[f"{key}:{tkey}"] = {**titem, "parent_guid": parent, "sort_order": titem.get("sort_order") if inner in template_items else item.get("sort_order", 0)}
    return items


async def _app_nodes(gcs: Any, records: Records, language: str, drafts: Tuple[bool, bool], snap: access_service.AccessSnapshot) -> List[Dict[str, Any]]:
    roles = set(access_service.roles_of(gcs))
    try:
        catalog_rows = await _db("sys_anwendungen", gcs).get_all(where=access_service.ACTIVE_ROWS)
    except asyncpg.exceptions.UndefinedTableError:
        catalog_rows = []
    memo: Dict[Tuple[str, str], Any] = {}
    out: List[Dict[str, Any]] = []
    for row in catalog_rows:
        daten = _as_dict(row.get("daten"))
        root = _as_dict(daten.get("ROOT"))
        key = str(root.get("KEY") or "").strip().lower()
        if not key or not snap.app_available(key):
            continue
        uid = str(row["uid"]).lower()
        label = _as_dict(daten.get(language)).get("LABEL") or _as_dict(daten.get(help_policy.default_language())).get("LABEL") or key
        pair = records.get(("app", uid), (None, None))
        composed = _compose(pair, language, drafts)
        children = await _menu_tree(gcs, str(root.get("MENU") or "").strip().lower(), records, language, drafts, snap, roles, memo)
        out.append({
            "title": composed["title"] or label, "type": "app", "uid": uid, "draft": composed["draft"] if composed["exists"] else False,
            "has_help": composed["exists"], "children": children, "sort": root.get("SORT") or 100,
        })
    out.sort(key=lambda n: (n["sort"], n["title"].lower()))
    for node in out:
        node.pop("sort", None)
    return out


async def _menu_tree(
    gcs: Any, menu_uid: str, records: Records, language: str, drafts: Tuple[bool, bool], snap: access_service.AccessSnapshot,
    roles: set, memo: Dict[Tuple[str, str], Any],
) -> List[Dict[str, Any]]:
    if not menu_uid:
        return []
    try:
        items = await _menu_items(gcs, menu_uid)
    except ValueError:
        return []
    by_parent: Dict[str, List[Tuple[str, Dict[str, Any]]]] = {}
    for key, item in items.items():
        if item.get("visible") is False or str(item.get("type") or "").upper() in ("SEPARATOR", "SPACER"):
            continue
        by_parent.setdefault(str(item.get("parent_guid") or ""), []).append((key, item))

    async def build(parent: str, depth: int) -> List[Dict[str, Any]]:
        nodes: List[Dict[str, Any]] = []
        for key, item in sorted(by_parent.get(parent, []), key=lambda kv: (float(kv[1].get("sort_order") or 0), str(kv[1].get("label") or "").lower())):
            if not help_visibility._menu_item_visible(snap, roles, item):
                continue
            label = str(item.get("label") or "").strip()
            target = _command_target(item)
            if target:
                pair = records.get(target)
                composed = _compose(pair, language, drafts) if pair else None
                if composed and composed["exists"] and await help_visibility.can_see(gcs, target[0], target[1], memo=memo):
                    nodes.append({"title": label or composed["title"], "type": target[0], "uid": target[1], "draft": composed["draft"], "children": []})
            elif depth < 6:
                children = await build(key, depth + 1)
                if children:
                    nodes.append({"title": label, "type": None, "uid": None, "draft": False, "children": children})
        return nodes

    return await build("", 0)


async def toc(gcs: Any, language: Optional[str], include_drafts: bool = False) -> Dict[str, Any]:
    """Inhaltsverzeichnis der Anwendungshilfe für die Sitzung (nur sichtbare Ziele mit Text)."""
    lang = help_policy.help_language(language)
    snap, can_sys, can_man = await _flags(gcs)
    drafts = await _drafts_allowed(gcs, include_drafts)
    records = await _records(gcs)
    return {
        "language": lang,
        "can_edit": {"system": can_sys, "mandant": can_man},
        "sections": [
            {"key": "general", "nodes": _chapter_nodes(records, lang, drafts, snap)},
            {"key": "apps", "nodes": await _app_nodes(gcs, records, lang, drafts, snap)},
        ],
    }


# --- Felder einer Maske --------------------------------------------------------------------------------------------------------------

async def _frame_uids(gcs: Any, target_type: str, uid: str) -> List[str]:
    if target_type == "frame":
        return [uid]
    row = await _db("sys_dialogdaten", gcs).get_by_uid(uuid.UUID(uid))
    tabs = _as_dict(_as_dict(_as_dict(row.get("daten") if row else None).get("ROOT")).get("TAB_ELEMENTS"))
    out: List[str] = []
    for key, tab in sorted(tabs.items()):
        tab = _as_dict(tab)
        guid = str(tab.get("GUID") or "").strip().lower()
        if str(tab.get("MODULE") or "").lower() != "view" and guid and guid not in out:
            out.append(guid)
    return out


async def fields_of(gcs: Any, target_type: str, uid: str, language: Optional[str], include_drafts: bool = False) -> Dict[str, Any]:
    """Hilfe der Felder eines Dialogs bzw. Frames in der Reihenfolge des Frames; Felder ohne (sichtbare) Hilfe entfallen."""
    if target_type not in ("dialog", "frame"):
        raise help_service.HelpValidationError("Felder gibt es nur zu Dialogen und Frames")
    try:
        uid = str(uuid.UUID(uid)).lower()
    except ValueError:
        raise help_service.HelpValidationError("Ziel-UID ungültig")
    if not await help_visibility.can_see(gcs, target_type, uid):
        raise help_service.HelpNotFound("Ziel nicht gefunden")
    lang = help_policy.help_language(language)
    drafts = await _drafts_allowed(gcs, include_drafts)
    records = await _records(gcs)
    ordered: List[Tuple[Tuple[int, int, str], str]] = []
    for frame_uid in await _frame_uids(gcs, target_type, uid):
        try:
            frame = await _db("sys_framedaten", gcs).get_by_uid(uuid.UUID(frame_uid))
        except ValueError:
            continue
        for key, raw in _as_dict(_as_dict(frame.get("daten") if frame else None).get("FIELDS")).items():
            item = _as_dict(raw)
            ref = str(item.get("dict_ref") or key).strip().lower()
            try:
                ref = str(uuid.UUID(ref))
            except ValueError:
                continue
            ordered.append(((_int(item.get("tab"), 1), _int(item.get("display_order"), 0), ref), ref))
    ordered.sort(key=lambda entry: entry[0])
    uids = list(dict.fromkeys(ref for _, ref in ordered))
    controls: Dict[str, Dict[str, Any]] = {}
    if uids:
        rows = await _db("sys_control_dict", gcs).get_all(where="uid = ANY($1::uuid[])", params=([uuid.UUID(u) for u in uids],))
        controls = {str(r["uid"]).lower(): _as_dict(r.get("daten")) for r in rows}
    memo: Dict[Tuple[str, str], Any] = {("control", u): d for u, d in controls.items()}
    fields: List[Dict[str, Any]] = []
    for ref in uids:
        control = _as_dict(controls.get(ref, {}).get("CONTROL"))
        if not control or str(control.get("TYPE") or "").lower() in ("action", "info"):
            continue
        pair = records.get(("control", ref))
        composed = _compose(pair, lang, drafts) if pair else None
        if not composed or not composed["exists"] or not await help_visibility.can_see(gcs, "control", ref, memo=memo):
            continue
        fields.append({
            "uid": ref, "title": composed["title"] or str(control.get("LABEL") or ref), "sections": composed["sections"],
            "draft": composed["draft"], "fallback": composed["fallback"],
        })
    return {"type": target_type, "uid": uid, "language": lang, "fields": fields}


def _int(value: Any, default: int) -> int:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


# --- Suche ----------------------------------------------------------------------------------------------------------------------------

async def _index(gcs: Any, language: str, drafts: Tuple[bool, bool]) -> List[Dict[str, Any]]:
    key = ("index", _scope_key(gcs, "mandant"), language, drafts)
    hit = help_service._index_cache.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    entries: List[Dict[str, Any]] = []
    for (target_type, uid), pair in (await _records(gcs)).items():
        composed = _compose(pair, language, drafts)
        if not composed["exists"]:
            continue
        text = _plain_sections(composed)
        title = composed["title"] or ""
        entries.append({
            "type": target_type, "uid": uid, "title": title, "text": text, "title_l": title.lower(), "text_l": text.lower(),
            "draft": composed["draft"], "fallback": composed["fallback"], "root": _root(pair),
        })
    help_service._index_cache[key] = (time.monotonic() + INDEX_TTL_SECONDS, entries)
    return entries


def _snippet(text: str, text_l: str, tokens: List[str]) -> str:
    positions = [p for p in (text_l.find(t) for t in tokens) if p >= 0]
    if not positions:
        return text[:SNIPPET_CHARS].replace("\n", " ")
    start = max(0, min(positions) - SNIPPET_CHARS // 3)
    piece = text[start : start + SNIPPET_CHARS].replace("\n", " ")
    return ("…" if start else "") + piece + ("…" if start + SNIPPET_CHARS < len(text) else "")


async def search(gcs: Any, query: str, language: Optional[str], include_drafts: bool = False) -> Dict[str, Any]:
    """Volltextsuche (alle Wörter müssen vorkommen; Treffer im Titel zählen mehr); nur sichtbare Ziele."""
    lang = help_policy.help_language(language)
    tokens = [t for t in re.split(r"\s+", query.strip().lower()) if t][:MAX_QUERY_TOKENS]
    if not tokens or sum(len(t) for t in tokens) < 2:
        return {"language": lang, "query": query, "hits": []}
    drafts = await _drafts_allowed(gcs, include_drafts)
    scored: List[Tuple[int, Dict[str, Any]]] = []
    for entry in await _index(gcs, lang, drafts):
        haystack = f"{entry['title_l']}\n{entry['text_l']}"
        if not all(t in haystack for t in tokens):
            continue
        score = sum(5 * entry["title_l"].count(t) + min(entry["text_l"].count(t), 5) for t in tokens)
        scored.append((score, entry))
    scored.sort(key=lambda s: (-s[0], s[1]["title_l"]))
    hits: List[Dict[str, Any]] = []
    memo: Dict[Tuple[str, str], Any] = {}
    for _, entry in scored[:CANDIDATE_LIMIT]:
        if len(hits) >= MAX_HITS:
            break
        if not await help_visibility.can_see(gcs, entry["type"], entry["uid"], record_root=entry["root"], memo=memo):
            continue
        hits.append({
            "type": entry["type"], "uid": entry["uid"], "title": entry["title"] or entry["uid"], "draft": entry["draft"],
            "fallback": entry["fallback"], "snippet": _snippet(entry["text"], entry["text_l"], tokens),
        })
    return {"language": lang, "query": query, "hits": hits}
