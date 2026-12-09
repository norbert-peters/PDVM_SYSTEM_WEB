"""Hilfe und Tooltips: Lesen, Auflösen, Pflegen (Regel 1.27, Spezifikation docs/specs/PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Phase 1).

- Lesen: `resolve_help` (Hilfe zu einem Ziel), `resolve_tooltips` (gebündelt), `load_edit` (Pflegedaten für Rolleninhaber).
- Pflegen: `save_draft`, `approve`, `reset_mandant`, `save_tooltips`; geschrieben wird nur über den zentralen Gateway
  (`central_write_service`), der `guard_write`/`guard_delete` dieses Moduls aufruft (Rolle, Struktur, Entwurf/Freigabe).
- Cache: Sätze je Tabelle, Mandant und UID (60 s); jeder Schreibzugriff auf die vier Tabellen leert ihn (`PdvmDatabase`).
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

import asyncpg

from app.core import access_service, help_catalog, help_images, help_policy, help_records, help_visibility
from app.core.access_errors import AccessDeniedError
from app.core.central_write_service import create_record_central, update_record_central
from app.core.help_blocks import HelpValidationError
from app.core.pdvm_datenbank import PdvmDatabase
from app.core.pdvm_datetime import datetime_to_pdvm, now_pdvm_str

CACHE_TTL_SECONDS = 60.0
MAX_TOOLTIP_TARGETS = 200
_cache: Dict[Tuple[str, str, str], Tuple[float, Optional[Dict[str, Any]]]] = {}
_index_cache: Dict[Tuple[Any, ...], Tuple[float, Any]] = {}  # Sätze und Suchindex der Anwendungshilfe (help_toc)
_RIGHTS = {"system": "hilfe.system", "mandant": "hilfe.mandant"}


class HelpNotFound(LookupError):
    """Ziel nicht vorhanden oder für den Benutzer nicht sichtbar (API: 404)."""


def invalidate_help_cache() -> None:
    _cache.clear()
    _index_cache.clear()


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _scope_key(gcs: Any, scope: str) -> str:
    return "" if scope == "system" else str(getattr(gcs, "mandant_guid", "") or "").lower()


def _db(table: str, gcs: Any = None, system_pool: Any = None, mandant_pool: Any = None) -> PdvmDatabase:
    return PdvmDatabase(
        table,
        system_pool=system_pool if system_pool is not None else getattr(gcs, "_system_pool", None),
        mandant_pool=mandant_pool if mandant_pool is not None else getattr(gcs, "_mandant_pool", None),
    )


def _is_ended(row: Optional[Dict[str, Any]]) -> bool:
    ended = (row or {}).get("gilt_bis")
    return isinstance(ended, datetime) and ended <= datetime.now()


async def _load(gcs: Any, kind: str, scope: str, uids: Iterable[uuid.UUID]) -> Dict[str, Optional[Dict[str, Any]]]:
    """Sätze (`daten`) zu den UIDs, aus dem Cache oder gebündelt aus der Tabelle; fehlende/beendete Sätze sind None."""
    table, key = help_policy.table_for(kind, scope), _scope_key(gcs, scope)
    now = time.monotonic()
    out: Dict[str, Optional[Dict[str, Any]]] = {}
    misses: List[uuid.UUID] = []
    for uid in dict.fromkeys(uids):
        hit = _cache.get((table, key, str(uid)))
        if hit and hit[0] > now:
            out[str(uid)] = copy.deepcopy(hit[1])
        else:
            misses.append(uid)
    if misses:
        try:
            rows = await _db(table, gcs).get_all(where=f"uid = ANY($1::uuid[]) AND {access_service.ACTIVE_ROWS}", params=(misses,))
        except asyncpg.exceptions.UndefinedTableError:  # Mandanten-DB ohne die Tabelle (Wartung steht noch aus)
            rows = []
        found = {str(r["uid"]): _as_dict(r.get("daten")) for r in rows}
        for uid in misses:
            _cache[(table, key, str(uid))] = (now + CACHE_TTL_SECONDS, copy.deepcopy(found.get(str(uid))))
            out[str(uid)] = found.get(str(uid))
    return out


async def _flags(gcs: Any) -> Tuple[access_service.AccessSnapshot, bool, bool]:
    snap = await access_service.get_access(gcs)
    return snap, snap.allows(_RIGHTS["system"], "w"), snap.allows(_RIGHTS["mandant"], "w")


async def _require_role(gcs: Any, scope: str) -> None:
    snap = await access_service.get_access(gcs)
    if not snap.allows(_RIGHTS[scope], "w"):
        role = help_policy.policy()["roles"][scope]
        raise AccessDeniedError(f"Hilfe und Tooltips ({'System' if scope == 'system' else 'Mandant'}) darf nur ein Inhaber der Rolle '{role}' ändern")


# --- Gateway-Guards ------------------------------------------------------------------------------------------------------------

async def guard_write(
    *, table: str, uid: Any, new_daten: Dict[str, Any], gcs: Any, actor_user_uid: Any = None, system_pool: Any = None, mandant_pool: Any = None
) -> Dict[str, Any]:
    """Prüft einen Schreibzugriff auf eine der vier Hilfetabellen (aufgerufen von `central_write_service`).

    Mit Session: Rolle des Geltungsbereichs, Struktur, Entwurf/Freigabe (siehe `help_records.apply_write_rules`). Ohne Session
    (Seeds, Migration) wird nur die Struktur geprüft.
    """
    kind, scope = help_records.kind_of_table(table)
    uid_obj = uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))
    trusted = gcs is None
    if not trusted:
        await _require_role(gcs, scope)
    if help_images.is_image_record(new_daten):
        if kind != "help":
            raise HelpValidationError("Bilder gehören in die Beschreibungstabellen")
        return help_images.apply_image_rules(uid=uid_obj, new=new_daten)
    old = None
    if str(uid_obj) not in help_records.RESERVED_UIDS:
        row = await _db(table, gcs, system_pool, mandant_pool).get_by_uid(uid_obj)
        old = _as_dict(row.get("daten")) if row and not _is_ended(row) else None
    actor = str(actor_user_uid or getattr(gcs, "user_guid", "") or "") or None
    return help_records.apply_write_rules(kind=kind, scope=scope, uid=uid_obj, old=old, new=new_daten, actor=actor, trusted=trusted)


async def guard_delete(*, gcs: Any, table: str) -> None:
    """Entfernen eines Hilfesatzes: wie Schreiben nur mit der Rolle des Geltungsbereichs (ohne Session nicht eingeschränkt)."""
    if gcs is None:
        return
    await _require_role(gcs, help_records.kind_of_table(table)[1])


# --- Lesen ----------------------------------------------------------------------------------------------------------------------

def _etag(*records: Optional[Dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(records, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


async def _pair(gcs: Any, kind: str, uid: uuid.UUID) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    system, mandant = await asyncio.gather(_load(gcs, kind, "system", [uid]), _load(gcs, kind, "mandant", [uid]))
    return system[str(uid)], mandant[str(uid)]


def _root_of(*records: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    for record in records:
        root = _as_dict(_as_dict(record).get("ROOT"))
        if root:
            return root
    return {}


def _has_draft(record: Optional[Dict[str, Any]]) -> bool:
    return any(isinstance(g, dict) and g.get("DRAFT") for lang, g in _as_dict(record).items() if lang in help_policy.languages())


async def resolve_help(gcs: Any, target_type: str, target_uid: str, language: Optional[str], *, context: Optional[str] = None) -> Dict[str, Any]:
    """Aufgelöste Hilfe zu einem Ziel für die Sitzung (Abschnitt 5.1); HelpNotFound, wenn das Ziel nicht sichtbar ist."""
    if help_records.kind_of_type(target_type) != "help":
        raise HelpValidationError(f"{target_type} hat keine Hilfe, sondern einen Tooltip")
    uid = help_records.target_uuid(target_type, target_uid)
    system, mandant = await _pair(gcs, "help", uid)
    if not await help_visibility.can_see(gcs, target_type, str(target_uid).lower(), context=context, record_root=_root_of(system, mandant)):
        raise HelpNotFound("Hilfe nicht gefunden")
    _, can_sys, can_man = await _flags(gcs)
    result = help_records.compose_help(system, mandant, help_policy.help_language(language), see_system_draft=can_sys, see_mandant_draft=can_man)
    result.update(
        {
            "type": target_type, "uid": str(target_uid).lower(), "can_edit": {"system": can_sys, "mandant": can_man},
            "has_draft": (can_sys and _has_draft(system)) or (can_man and _has_draft(mandant)),
            "etag": _etag(system if can_sys else None, mandant if can_man else None, result["sections"], result["title"]),
        }
    )
    return result


def _edit_view(record: Optional[Dict[str, Any]], kind: str, *, with_draft: bool) -> Dict[str, Any]:
    languages: Dict[str, Any] = {}
    for lang in help_policy.languages():
        group = _as_dict(_as_dict(record).get(lang))
        draft = _as_dict(group.get("DRAFT"))
        if not group:
            continue
        languages[lang] = {
            "main": help_records.content_of(kind, group) or None,
            **{k: group.get(k) for k in help_records.META_FIELDS},
            "draft": ({**help_records.content_of(kind, draft), **{k: draft.get(k) for k in help_records.DRAFT_META_FIELDS}} if draft and with_draft else None),
        }
    return {"exists": bool(record), "root": {k: v for k, v in _root_of(record).items() if k in ("RECORD_TYPE", "PARENT", "SORT", "APP", "CONTEXT_UID")}, "languages": languages}


async def load_edit(gcs: Any, target_type: str, target_uid: str) -> Dict[str, Any]:
    """Pflegedaten (alle Sprachen, Entwürfe, Freigabefelder) für Inhaber einer Hilfe-Rolle."""
    kind = help_records.kind_of_type(target_type)
    snap, can_sys, can_man = await _flags(gcs)
    if not (can_sys or can_man):
        raise AccessDeniedError("Hilfe darf nur ein Inhaber der Rolle 'sys_hilfe' oder 'man_hilfe' bearbeiten")
    uid = help_records.target_uuid(target_type, target_uid)
    system, mandant = await _pair(gcs, kind, uid)
    return {
        "type": target_type, "uid": str(target_uid).lower(), "kind": kind, "languages": help_policy.languages(),
        "default_language": help_policy.default_language(), "can_edit": {"system": can_sys, "mandant": can_man},
        "system": _edit_view(system, kind, with_draft=can_sys), "mandant": _edit_view(mandant, kind, with_draft=can_man),
    }


async def resolve_tooltips(
    gcs: Any, targets: List[Tuple[str, str, Optional[str]]], language: Optional[str], *, visibility_checked: bool = False
) -> Dict[str, str]:
    """Tooltips gebündelt: `targets` = (Typ, UID, Menü-UID für Menüeinträge); Schlüssel der Antwort `<Typ>:<UID>`; nicht sichtbare entfallen.

    `visibility_checked`: Der Aufrufer liefert nur Ziele, die er der Sitzung ohnehin zeigt (Menüantworten sind nach Rollen, Rechten und
    Anwendungen gefiltert); dann entfallen Sichtbarkeitsprüfung und Mengengrenze.
    """
    if len(targets) > MAX_TOOLTIP_TARGETS and not visibility_checked:
        raise HelpValidationError(f"höchstens {MAX_TOOLTIP_TARGETS} Ziele je Abfrage")
    lang = help_policy.help_language(language)
    _, can_sys, can_man = await _flags(gcs)
    uids: Dict[Tuple[str, str], uuid.UUID] = {}
    for target_type, target_uid, _ctx in targets:
        if help_records.kind_of_type(target_type) != "tooltip":
            raise HelpValidationError(f"{target_type} hat keinen Tooltip")
        uids[(target_type, str(target_uid).lower())] = help_records.target_uuid(target_type, target_uid)
    system, mandant = await asyncio.gather(_load(gcs, "tooltip", "system", uids.values()), _load(gcs, "tooltip", "mandant", uids.values()))
    memo: Dict[Tuple[str, str], Any] = {}
    out: Dict[str, str] = {}
    for target_type, target_uid, ctx in targets:
        key = (target_type, str(target_uid).lower())
        uid = str(uids[key])
        text = help_records.compose_tooltip(system.get(uid), mandant.get(uid), lang, see_system_draft=can_sys, see_mandant_draft=can_man)
        if text and (visibility_checked or await help_visibility.can_see(gcs, target_type, key[1], context=ctx, memo=memo)):
            out[f"{key[0]}:{key[1]}"] = text
    return out


# --- Bericht für die Erstbefüllung und Pflege (Abschnitt 9: coverage) ----------------------------------------------------------

def _language_state(record: Optional[Dict[str, Any]], lang: str) -> str:
    group = _as_dict(_as_dict(record).get(lang))
    if group.get("DRAFT"):
        return "draft" if not (help_records.content_of("help", group) and group.get("STATUS") == "approved") else "approved+draft"
    return "approved" if help_records.content_of("help", group) and group.get("STATUS") == "approved" else "none"


async def coverage(gcs: Any, *, target_type: Optional[str] = None, state: Optional[str] = None) -> Dict[str, Any]:
    """Alle Ziele mit dem Stand ihrer Hilfe (Systemtext): `missing` (kein deutscher Text), `draft` (Entwurf wartet auf Prüfung),
    `approved`; dazu fehlende englische Texte. Nur für Inhaber einer Hilfe-Rolle."""
    _, can_sys, can_man = await _flags(gcs)
    if not (can_sys or can_man):
        raise AccessDeniedError("Der Bericht steht nur Inhabern der Rolle 'sys_hilfe' oder 'man_hilfe' zur Verfügung")
    catalog = await help_catalog.load_catalog(getattr(gcs, "_system_pool", None))
    targets = catalog.targets()
    uids = {(t.type, t.uid): help_records.target_uuid(t.type, t.uid) for t in targets}
    system, mandant = await asyncio.gather(_load(gcs, "help", "system", uids.values()), _load(gcs, "help", "mandant", uids.values()))
    default, other = help_policy.default_language(), [lang for lang in help_policy.languages() if lang != help_policy.default_language()]
    summary: Dict[str, Dict[str, int]] = {}
    rows: List[Dict[str, Any]] = []
    for t in targets:
        record = system.get(str(uids[(t.type, t.uid)]))
        de = _language_state(record, default)
        pending = _has_draft(record)
        overall = "missing" if de == "none" else "draft" if pending else "approved"
        english = {lang: _language_state(record, lang) for lang in other}
        counts = summary.setdefault(t.type, {"total": 0, "approved": 0, "draft": 0, "missing": 0, "en_missing": 0})
        counts["total"] += 1
        counts[overall] += 1
        counts["en_missing"] += int(any(v == "none" for v in english.values()))
        if (target_type and t.type != target_type) or (state and overall != state):
            continue
        rows.append({
            "type": t.type, "uid": t.uid, "name": t.name, "state": overall, "de": de, "en": english,
            "has_mandant": bool(mandant.get(str(uids[(t.type, t.uid)]))),
        })
    return {"summary": summary, "targets": rows}


# --- Pflegen --------------------------------------------------------------------------------------------------------------------

async def _write(
    gcs: Any, kind: str, scope: str, target_type: str, target_uid: str, mutate, *, root_extra: Optional[Dict[str, Any]] = None
) -> None:
    """Liest den Satz des Ziels (beendete gelten als nicht vorhanden), wendet `mutate(daten)` an und schreibt über den Gateway."""
    await _require_role(gcs, scope)
    table, uid = help_policy.table_for(kind, scope), help_records.target_uuid(target_type, target_uid)
    row = await _db(table, gcs).get_by_uid(uid)
    active = bool(row) and not _is_ended(row)
    daten = copy.deepcopy(_as_dict(row.get("daten"))) if active else None
    if daten is None:
        stamp = now_pdvm_str()
        root = help_records.root_block(
            table, uid, help_records.record_name(target_type, target_uid), stamp,
            RECORD_TYPE="chapter" if target_type == "chapter" else kind, TARGET_TYPE=target_type, TARGET_UID=str(target_uid).lower(),
        )
        daten = {"ROOT": root}
    if root_extra:
        daten.setdefault("ROOT", {}).update({k: v for k, v in root_extra.items() if k in ("PARENT", "SORT", "APP", "CONTEXT_UID")})
    mutate(daten)
    name = help_records.record_name(target_type, target_uid)
    if row:
        await update_record_central(table_name=table, uid=uid, daten=daten, name=name, gcs=gcs)
    else:
        await create_record_central(table_name=table, uid=uid, daten=daten, name=name, gcs=gcs)
    invalidate_help_cache()  # auch nach dem Schreiben: ein paralleler Lesezugriff darf den alten Stand nicht wieder einlagern


async def _require_target(gcs: Any, target_type: str, target_uid: str) -> None:
    help_records.target_uuid(target_type, target_uid)
    if not await help_visibility.target_exists(gcs, target_type, str(target_uid).lower()):
        raise HelpNotFound("Ziel nicht gefunden")


async def save_draft(
    gcs: Any, scope: str, target_type: str, target_uid: str, languages: Dict[str, Optional[Dict[str, Any]]],
    *, root_extra: Optional[Dict[str, Any]] = None,
) -> None:
    """Speichert Entwürfe je Sprache (`None` entfernt den Entwurf der Sprache). Die freigegebene Fassung bleibt unverändert."""
    if scope not in _RIGHTS:
        raise HelpValidationError("scope muss system oder mandant sein")
    if help_records.kind_of_type(target_type) != "help":
        raise HelpValidationError(f"{target_type} hat keine Hilfe, sondern einen Tooltip")
    await _require_role(gcs, scope)
    await _require_target(gcs, target_type, target_uid)

    def mutate(daten: Dict[str, Any]) -> None:
        for lang, content in languages.items():
            if lang not in help_policy.languages():
                raise HelpValidationError(f"Sprache {lang} wird nicht angeboten")
            group = daten.setdefault(lang, {})
            if content is None:
                group.pop("DRAFT", None)
                if not help_records.content_of("help", group):
                    daten.pop(lang, None)
            else:
                group["DRAFT"] = {"TITLE": content.get("TITLE", ""), "BLOCKS": content.get("BLOCKS", []), **({"MODE": content["MODE"]} if "MODE" in content else {})}

    await _write(gcs, "help", scope, target_type, target_uid, mutate, root_extra=root_extra)


async def approve(gcs: Any, scope: str, kind: str, target_type: str, target_uid: str, languages: List[str]) -> None:
    """Gibt die Entwürfe der Sprachen frei: Der Entwurf wird zur freigegebenen Fassung (Version, Freigeber und Zeit setzt der Server)."""
    if scope not in _RIGHTS:
        raise HelpValidationError("scope muss system oder mandant sein")
    if not languages:
        raise HelpValidationError("Keine Sprache angegeben")
    await _require_role(gcs, scope)

    def mutate(daten: Dict[str, Any]) -> None:
        for lang in languages:
            group = _as_dict(daten.get(lang))
            draft = _as_dict(group.get("DRAFT"))
            if not help_records.content_of(kind, draft):
                raise HelpValidationError(f"{lang}: kein Entwurf zum Freigeben")
            for key in help_records.CONTENT_KEYS[kind]:
                group.pop(key, None)
            group.update(help_records.content_of(kind, draft))
            group.pop("DRAFT", None)
            daten[lang] = group

    row = await _db(help_policy.table_for(kind, scope), gcs).get_by_uid(help_records.target_uuid(target_type, target_uid))
    if not row or _is_ended(row):
        raise HelpNotFound("Kein Entwurf vorhanden")
    await _write(gcs, kind, scope, target_type, target_uid, mutate)


async def reset_mandant(gcs: Any, target_type: str, target_uid: str) -> bool:
    """„Zurück auf Standard“: beendet den Mandantensatz (`gilt_bis`, Regel 1.23); der Systemtext gilt wieder allein."""
    kind = help_records.kind_of_type(target_type)
    await _require_role(gcs, "mandant")
    table, uid = help_policy.table_for(kind, "mandant"), help_records.target_uuid(target_type, target_uid)
    row = await _db(table, gcs).get_by_uid(uid)
    if not row or _is_ended(row):
        return False
    daten = copy.deepcopy(_as_dict(row.get("daten")))
    ended = row.get("created_at") if isinstance(row.get("created_at"), datetime) else datetime.now() - timedelta(minutes=1)
    daten.setdefault("ROOT", {})["SELF_GILT_BIS"] = f"{datetime_to_pdvm(ended):.5f}"  # sicher in der Vergangenheit (wie der Mandanten-Tombstone)
    await update_record_central(table_name=table, uid=uid, daten=daten, name=row.get("name"), gcs=gcs)
    invalidate_help_cache()
    return True


async def save_tooltips(
    gcs: Any, scope: str, target_type: str, target_uid: str, texts: Dict[str, Optional[str]], *, approve_now: bool = False,
    context: Optional[str] = None,
) -> None:
    """Speichert Tooltip-Texte je Sprache als Entwurf (`None` entfernt den Entwurf); mit `approve_now` folgt die Freigabe."""
    if scope not in _RIGHTS:
        raise HelpValidationError("scope muss system oder mandant sein")
    if help_records.kind_of_type(target_type) != "tooltip":
        raise HelpValidationError(f"{target_type} hat keinen Tooltip, sondern eine Hilfe")
    await _require_role(gcs, scope)
    await _require_target(gcs, target_type, target_uid)

    def mutate(daten: Dict[str, Any]) -> None:
        for lang, text in texts.items():
            if lang not in help_policy.languages():
                raise HelpValidationError(f"Sprache {lang} wird nicht angeboten")
            group = daten.setdefault(lang, {})
            if text is None:
                group.pop("DRAFT", None)
                if not help_records.content_of("tooltip", group):
                    daten.pop(lang, None)
            else:
                group["DRAFT"] = {"TEXT": text}

    await _write(gcs, "tooltip", scope, target_type, target_uid, mutate, root_extra={"CONTEXT_UID": context} if context else None)
    if approve_now:
        await approve(gcs, scope, "tooltip", target_type, target_uid, [lang for lang, text in texts.items() if text is not None])


# --- Bilder (Abschnitt 7) -------------------------------------------------------------------------------------------------------

async def _image_bytes_total(gcs: Any, table: str) -> int:
    pool = _db(table, gcs).get_pool()
    async with pool.acquire() as conn:
        try:
            value = await conn.fetchval(
                f"SELECT COALESCE(SUM((daten->'ROOT'->>'BYTES')::bigint), 0) FROM {table} "
                f"WHERE daten->'ROOT'->>'RECORD_TYPE' = 'image' AND {access_service.ACTIVE_ROWS}"
            )
        except asyncpg.exceptions.DataError:
            return 0
    return int(value or 0)


async def save_image(gcs: Any, scope: str, data: bytes) -> Dict[str, Any]:
    """Legt ein Bild an (Rolle des Geltungsbereichs). Dasselbe Bild ergibt dieselbe UID und wird nicht doppelt gespeichert."""
    if scope not in _RIGHTS:
        raise HelpValidationError("scope muss system oder mandant sein")
    await _require_role(gcs, scope)
    file, file_hash = help_images.prepare_upload(data)
    uid, table = help_images.image_uid(file_hash), help_policy.table_for("help", scope)
    result = {"uid": str(uid), "hash": file_hash, "format": file["FORMAT"], "width": file["WIDTH"], "height": file["HEIGHT"], "bytes": file["BYTES"]}
    row = await _db(table, gcs).get_by_uid(uid)
    if row and not _is_ended(row):
        return {**result, "created": False}
    limit = help_policy.policy()["images"]["max_total_bytes_per_table"]
    if await _image_bytes_total(gcs, table) + file["BYTES"] > limit:
        raise HelpValidationError(f"Der Bildspeicher ({limit // (1024 * 1024)} MB) ist erschöpft")
    daten = help_images.build_record(table, uid, file, file_hash, now_pdvm_str())
    name = f"image: {file_hash}"
    if row:
        await update_record_central(table_name=table, uid=uid, daten=daten, name=name, gcs=gcs)
    else:
        await create_record_central(table_name=table, uid=uid, daten=daten, name=name, gcs=gcs)
    invalidate_help_cache()
    return {**result, "created": True}


async def load_image(gcs: Any, uid: str) -> Tuple[str, bytes]:
    """(Format, Bytes) des Bildes: erst im Mandanten, dann im System; HelpNotFound, wenn es keins gibt."""
    try:
        uid_obj = uuid.UUID(str(uid))
    except ValueError:
        raise HelpValidationError("Bild-UID ungültig")
    for scope in ("mandant", "system"):
        daten = (await _load(gcs, "help", scope, [uid_obj]))[str(uid_obj)]
        if daten and help_images.is_image_record(daten):
            return help_images.to_bytes(daten)
    raise HelpNotFound("Bild nicht gefunden")
