"""Icons (sys_icons): Katalog, Auslieferung, Schreib-Guard und Upload.

Spezifikation: docs/specs/PDVM_ICONS_SPEC_V1.md, Regel 1.25 (ARCHITECTURE_RULES.md).

- `build_snapshot` verdichtet alle aktiven Saetze zu einem unveraenderlichen Stand: Manifest, Bundle (Glyphen, Aliase,
  fertig erzeugte App-SVGs), Dateien hochgeladener Icons und Picker-Katalog. Der Stand liegt kurz im Modul-Cache
  (nicht in der GCS: er ist global und sitzungsunabhaengig) und wird bei Schreibzugriffen verworfen.
- `guard_write`/`after_write` werden vom zentralen Schreib-Gateway aufgerufen: nur `superadmin` darf schreiben, SVG
  werden bereinigt, PNG geprueft, `HASH` wird gesetzt, `KEY`/`KIND` sind unveraenderlich.
- Ohne Sitzung (`gcs=None`: Seed-Werkzeuge) gilt ein Schreibzugriff als vertrauenswuerdig, wird aber gleich geprueft.
"""
from __future__ import annotations

import base64
import binascii
import copy
import gzip
import hashlib
import json
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from app.core import icon_files
from app.core import icon_records as ir
from app.core.central_write_service import create_record_central, update_record_central
from app.core.i18n_policy import DEFAULT_LANGUAGE_FALLBACK, normalize_language
from app.core.icon_compose import LAYOUTS, MODES, compose_app_svg, resolve_colors
from app.core.pdvm_datenbank import PdvmDatabase
from app.core.security import session_roles
from app.core.text_template_service import bump_version

logger = logging.getLogger(__name__)

TABLE = ir.ICON_TABLE
CACHE_TTL_SECONDS = 30.0
WRITE_ROLE = "superadmin"
RESERVED_UIDS = {
    "00000000-0000-0000-0000-000000000000",
    "55555555-5555-5555-5555-555555555555",
    "66666666-6666-6666-6666-666666666666",
}
DEFAULT_MINI_BELOW_PX = 28
MAX_UPLOAD_BYTES = max(icon_files.MAX_SVG_BYTES, icon_files.MAX_PNG_BYTES) + 1
ACTIVE_ROWS = "COALESCE(historisch, 0) = 0 AND (gilt_bis IS NULL OR gilt_bis > now())"


class IconError(ValueError):
    """Ungueltige Eingabe oder Daten (Meldung ist fuer den Benutzer bestimmt)."""


class IconPermissionError(IconError):
    """Der Benutzer darf Icons nicht aendern."""


@dataclass(frozen=True)
class IconSnapshot:
    version: str
    bundle: bytes
    bundle_gz: bytes
    bundle_hash: str
    manifest: Dict[str, Any]
    files: Dict[str, Tuple[str, bytes]]  # Hash -> (Format, Bytes)
    app_svgs: Dict[Tuple[str, str, str], str]  # (Schluessel, Modus, Layout) -> SVG
    app_hashes: Dict[str, str]
    catalog: List[Dict[str, Any]]
    categories: Dict[str, Dict[str, str]]


_cache: Dict[int, Tuple[float, IconSnapshot]] = {}


def invalidate_icon_cache() -> None:
    _cache.clear()


# --- Stand aufbauen ----------------------------------------------------------------------------------------------


def _group(daten: Mapping[str, Any], name: str) -> Dict[str, Any]:
    value = daten.get(name)
    return value if isinstance(value, dict) else {}


def _labels(daten: Mapping[str, Any]) -> Dict[str, str]:
    return {lang: str(_group(daten, lang).get("LABEL") or "") for lang in ir.LANGUAGES}


def _tags(daten: Mapping[str, Any]) -> Dict[str, List[str]]:
    return {lang: [str(t) for t in (_group(daten, lang).get("TAGS") or [])] for lang in ir.LANGUAGES}


def _bytes_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def build_snapshot(records: Iterable[Mapping[str, Any]], categories: Optional[Mapping[str, Mapping[str, str]]] = None) -> IconSnapshot:
    """Verdichtet Icon-Saetze (`daten`) zu Manifest, Bundle, Dateien und Katalog. Fehlerhafte Saetze werden uebersprungen."""
    by_kind: Dict[str, Dict[str, Mapping[str, Any]]] = {kind: {} for kind in ir.KINDS}
    fingerprint: List[Any] = []
    for daten in records:
        root = _group(daten, "ROOT")
        kind, key = root.get("KIND"), root.get("KEY")
        if kind not in by_kind or not isinstance(key, str) or root.get("ACTIVE") is False:
            continue
        errors = ir.validate_icon_daten(daten)
        if errors:
            logger.warning("Icon %s:%s uebersprungen: %s", kind, key, errors)
            continue
        by_kind[kind][key] = daten
        fingerprint.append([kind, key, root.get("HASH"), root.get("CATEGORY"), _labels(daten), _tags(daten)])

    master = _group(by_kind["master"].get("APP_MASTER", {}), "MASTER")
    letters = _group(by_kind["letters"].get("APP_LETTERS", {}), "LETTERS")
    master_hash = _group(by_kind["master"].get("APP_MASTER", {}), "ROOT").get("HASH")
    letters_hash = _group(by_kind["letters"].get("APP_LETTERS", {}), "ROOT").get("HASH")

    schemes = {key: _group(d, "SCHEME") for key, d in by_kind["scheme"].items()}

    bundle_glyphs: Dict[str, Any] = {}
    bundle_aliases: Dict[str, str] = {}
    catalog: List[Dict[str, Any]] = []
    for key in sorted(by_kind["glyph"]):
        daten = by_kind["glyph"][key]
        content, root = _group(daten, "GLYPH"), _group(daten, "ROOT")
        entry: Dict[str, Any] = {"n": content["NODES"]}
        if content.get("VIEWBOX") not in (None, "0 0 24 24"):
            entry["v"] = content["VIEWBOX"]
        bundle_glyphs[key] = entry
        aliases = [str(a) for a in (root.get("ALIASES") or [])]
        for alias in aliases:
            bundle_aliases.setdefault(alias, key)
        catalog.append({"kind": "glyph", "key": key, "ref": f"glyph:{key}", "aliases": aliases,
                        "category": root.get("CATEGORY") or "", "label": _labels(daten), "tags": _tags(daten)})

    app_svgs: Dict[Tuple[str, str, str], str] = {}
    app_hashes: Dict[str, str] = {}
    bundle_apps: Dict[str, Any] = {}
    manifest_apps: Dict[str, Any] = {}
    for key in sorted(by_kind["app"]):
        daten = by_kind["app"][key]
        content, root = _group(daten, "APP"), _group(daten, "ROOT")
        scheme_key = content.get("SCHEME")
        scheme_daten = by_kind["scheme"].get(scheme_key)
        if not master or not letters or scheme_daten is None:
            logger.warning("App-Icon %s uebersprungen: Master, Buchstaben oder Schema %s fehlen", key, scheme_key)
            continue
        try:
            variants: Dict[str, Any] = {}
            for mode in MODES:
                colors = resolve_colors(schemes[scheme_key], mode, content.get("OVERRIDE"))
                variants[mode] = {}
                for layout in LAYOUTS:
                    svg = compose_app_svg(master, letters, letter=content.get("LETTER", ""), colors=colors, layout=layout)
                    variants[mode][layout] = svg
                    app_svgs[(key, mode, layout)] = svg
        except (ValueError, KeyError) as exc:
            logger.warning("App-Icon %s uebersprungen: %s", key, exc)
            continue
        app_hashes[key] = ir.content_hash([root.get("HASH"), _group(scheme_daten, "ROOT").get("HASH"), master_hash, letters_hash])
        bundle_apps[key] = variants
        manifest_apps[key] = {"letter": content.get("LETTER"), "scheme": scheme_key, "hash": app_hashes[key]}
        catalog.append({"kind": "app", "key": key, "ref": f"app:{key}", "aliases": [], "category": "",
                        "label": _labels(daten), "tags": {lang: [] for lang in ir.LANGUAGES}})

    manifest_schemes: Dict[str, Any] = {}
    for key in sorted(by_kind["scheme"]):
        daten = by_kind["scheme"][key]
        glyph_colors = schemes[key].get("GLYPH") or {}
        manifest_schemes[key] = {
            "glyph": {"light": glyph_colors.get("LIGHT"), "dark": glyph_colors.get("DARK")},
            "swatch": {m.lower(): {"hell": schemes[key].get(m, {}).get("HELL"), "dunkel": schemes[key].get(m, {}).get("DUNKEL")}
                       for m in ("LIGHT", "DARK")},
        }
        catalog.append({"kind": "scheme", "key": key, "ref": "", "color": key, "aliases": [], "category": "",
                        "label": _labels(daten), "tags": {lang: [] for lang in ir.LANGUAGES}})

    files: Dict[str, Tuple[str, bytes]] = {}
    manifest_custom: Dict[str, Any] = {}
    for key in sorted(by_kind["custom"]):
        daten = by_kind["custom"][key]
        content, root = _group(daten, "FILE"), _group(daten, "ROOT")
        try:
            raw = content["DATA"].encode("utf-8") if content["FORMAT"] == "svg" else base64.b64decode(content["DATA"], validate=True)
        except (KeyError, AttributeError, binascii.Error) as exc:
            logger.warning("Icon custom:%s uebersprungen: %s", key, exc)
            continue
        file_hash = str(root.get("HASH"))
        files[file_hash] = (content["FORMAT"], raw)
        manifest_custom[key] = {"hash": file_hash, "format": content["FORMAT"], "mono": bool(content.get("MONO")),
                                "width": content.get("WIDTH"), "height": content.get("HEIGHT")}
        catalog.append({"kind": "custom", "key": key, "ref": f"sys:{key}", "aliases": [], "category": root.get("CATEGORY") or "",
                        "hash": file_hash, "label": _labels(daten), "tags": _tags(daten)})

    bundle_obj = {"glyphs": bundle_glyphs, "aliases": dict(sorted(bundle_aliases.items())), "apps": bundle_apps}
    bundle = json.dumps(bundle_obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    bundle_hash = _bytes_hash(bundle)
    version = ir.content_hash(sorted(fingerprint, key=lambda f: (f[0], f[1])))
    manifest = {
        "version": version, "bundle": bundle_hash,
        "mini_below_px": int(master.get("MINI_BELOW_PX") or DEFAULT_MINI_BELOW_PX),
        "schemes": manifest_schemes, "apps": manifest_apps, "custom": manifest_custom,
    }
    return IconSnapshot(
        version=version, bundle=bundle, bundle_gz=gzip.compress(bundle, 9, mtime=0), bundle_hash=bundle_hash,
        manifest=manifest, files=files, app_svgs=app_svgs, app_hashes=app_hashes, catalog=catalog,
        categories={k: dict(v) for k, v in (categories or ir.CATEGORIES).items()},
    )


def catalog_for_language(snapshot: IconSnapshot, language: Optional[str]) -> Dict[str, Any]:
    """Picker-Daten in einer Sprache; die Tags der anderen Sprache werden fuer die Suche angehaengt."""
    lang = normalize_language(language)
    if lang not in ir.LANGUAGES:
        lang = DEFAULT_LANGUAGE_FALLBACK if DEFAULT_LANGUAGE_FALLBACK in ir.LANGUAGES else ir.LANGUAGES[0]
    other = next(code for code in ir.LANGUAGES if code != lang)
    icons = []
    for entry in snapshot.catalog:
        item = {k: v for k, v in entry.items() if k not in {"label", "tags"}}
        item["label"] = entry["label"].get(lang) or entry["label"].get(other) or entry["key"]
        item["tags"] = list(dict.fromkeys(entry["tags"].get(lang, []) + entry["tags"].get(other, [])))
        icons.append(item)
    categories = [{"key": key, "label": labels.get(lang) or labels.get(other) or key} for key, labels in snapshot.categories.items()]
    return {"version": snapshot.version, "language": lang, "categories": categories, "icons": icons}


# --- Laden (mit Cache) -------------------------------------------------------------------------------------------


async def _resolve_system_pool(system_pool: Any = None) -> Any:
    if system_pool is not None:
        return system_pool
    from app.core.frame_runtime_service import resolve_pool_scope

    return (await resolve_pool_scope(None))._system_pool


async def _load_categories(pool: Any) -> Dict[str, Dict[str, str]]:
    """Kategorien aus dem Dropdown `Icons::kategorie` (Regel 2.16); fehlt es, gelten die eingebauten Werte."""
    try:
        row = await PdvmDatabase("sys_dropdowndaten", system_pool=pool).get_by_uid(uuid.UUID(ir.category_dropdown_uid()))
    except Exception as exc:
        logger.warning("Icon-Kategorien nicht lesbar: %s", exc)
        return {}
    options = _group(_group(row or {}, "daten"), "OPTIONS")
    return {k: {lang: str(v.get(lang) or "") for lang in ir.LANGUAGES} for k, v in options.items() if isinstance(v, dict)}


async def get_snapshot(system_pool: Any = None) -> IconSnapshot:
    pool = await _resolve_system_pool(system_pool)
    hit = _cache.get(id(pool))
    if hit and time.monotonic() < hit[0]:
        return hit[1]
    rows = await PdvmDatabase(TABLE, system_pool=pool).get_all(where=ACTIVE_ROWS, order_by="name")
    snapshot = build_snapshot([r["daten"] for r in rows if isinstance(r.get("daten"), dict) and str(r.get("uid")) not in RESERVED_UIDS],
                              await _load_categories(pool) or None)
    _cache[id(pool)] = (time.monotonic() + CACHE_TTL_SECONDS, snapshot)
    return snapshot


# --- Schreib-Guard (aufgerufen von central_write_service) ---------------------------------------------------------


def _detect_format(data: str) -> Optional[str]:
    """SVG oder PNG am Inhalt erkennen (Text mit `<` am Anfang bzw. Base64 mit PNG-Signatur)."""
    if data.lstrip("\ufeff \t\r\n").startswith("<"):
        return "svg"
    try:
        return "png" if base64.b64decode(data, validate=True).startswith(icon_files.PNG_SIGNATURE) else None
    except (binascii.Error, ValueError):
        return None


def prepare_file_group(content: Mapping[str, Any]) -> Dict[str, Any]:
    """Bereinigt/prueft die Dateigruppe `FILE` und setzt Maße und Größe. Das Format wird am Inhalt erkannt."""
    data = content.get("DATA")
    if not isinstance(data, str) or not data:
        raise IconError("FILE.DATA fehlt")
    fmt = _detect_format(data) or str(content.get("FORMAT") or "").lower()
    try:
        if fmt == "svg":
            text, size = icon_files.sanitize_svg(data)
            raw_len = len(text.encode("utf-8"))
            stored = text
        elif fmt == "png":
            try:
                raw = base64.b64decode(data, validate=True)
            except binascii.Error:
                raise IconError("PNG-Daten sind kein gültiges Base64")
            size = icon_files.inspect_png(raw)
            raw_len, stored = len(raw), data
        else:
            raise IconError("Nur SVG und PNG sind erlaubt")
    except icon_files.IconFileError as exc:
        raise IconError(str(exc))
    return {"FORMAT": fmt, "DATA": stored, "WIDTH": size["width"], "HEIGHT": size["height"],
            "MONO": content.get("MONO") is True or str(content.get("MONO")).lower() == "true", "BYTES": raw_len}


def classify_upload(data: bytes) -> Dict[str, str]:
    """Erkennt SVG oder PNG am Inhalt (nicht am Dateinamen); liefert `FORMAT` und `DATA`."""
    if data.startswith(icon_files.PNG_SIGNATURE):
        return {"FORMAT": "png", "DATA": base64.b64encode(data).decode("ascii")}
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise IconError("Nur SVG (UTF-8) und PNG sind erlaubt")
    if "<svg" not in text.lower():
        raise IconError("Nur SVG und PNG sind erlaubt")
    return {"FORMAT": "svg", "DATA": text}


def _roles_of(gcs: Any) -> set:
    return session_roles(gcs)


def _actor_label(gcs: Any, actor_user_uid: Any) -> str:
    return str(actor_user_uid or getattr(gcs, "user_guid", "") or "unbekannt")


def _apply_release(new: Dict[str, Any], old: Dict[str, Any], actor: Optional[str]) -> None:
    """Freigabefelder je Sprache (Regel 1.19). Mit `actor` (Sitzung) gilt der Schreibende als Freigeber (nur `superadmin`
    darf schreiben): geaenderte Bezeichnungen/Tags werden freigegeben und die Patch-Version erhoeht. Ohne Sitzung (Seed)
    bleiben vorhandene Felder, fehlende werden mit `system` freigegeben."""
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    for lang in ir.LANGUAGES:
        group = new.get(lang)
        if not isinstance(group, dict):
            continue
        old_group = _group(old, lang)
        changed = not old_group or any(group.get(f) != old_group.get(f) for f in ("LABEL", "TAGS"))
        if actor is not None:
            if changed or group.get("STATUS") != "approved":
                previous = old_group.get("VERSION")
                group.update({"STATUS": "approved", "VERSION": bump_version(previous) if previous else "v1.0.0",
                              "APPROVED_BY": actor, "APPROVED_AT": now})
            else:
                for f in ("VERSION", "APPROVED_BY", "APPROVED_AT"):
                    group[f] = old_group.get(f)
        elif not group.get("STATUS"):
            group.update({"STATUS": "approved", "VERSION": "v1.0.0", "APPROVED_BY": "system", "APPROVED_AT": now})


def _is_blank(value: Any) -> bool:
    if isinstance(value, dict):
        return all(_is_blank(v) for v in value.values())
    return value in (None, "", False, 0, [], ())


def _is_blank_shell(new: Mapping[str, Any]) -> bool:
    """Leerer Satz aus der Vorlage: kein Inhalt und keine Bezeichnung (der Anlage-Schritt des Dialogs)."""
    if any(not _is_blank(new.get(name)) for name in ir.CONTENT_GROUP.values()):
        return False
    return all(not str(_group(new, lang).get("LABEL") or "").strip() for lang in ir.LANGUAGES)


def _normalize_record(new: Dict[str, Any], root: Dict[str, Any]) -> None:
    """Vorgaben und Schreibweisen, damit Masken (Dialog/Frame) nur die Felder pflegen muessen:
    KIND `custom` bei vorhandener Datei, ACTIVE/SELF_NAME/SOURCE-Vorgaben, TAGS als Liste (Komma-getrennte Eingabe),
    Buchstabe der App in Grossbuchstaben und Inhaltsgruppen anderer Arten, die leer sind, entfernen."""
    if not root.get("KIND") and not _is_blank(_group(new, "FILE").get("DATA")):
        root["KIND"] = "custom"
    if root.get("ACTIVE") in (None, ""):
        root["ACTIVE"] = True
    if not root.get("KEY") and str(root.get("SELF_NAME") or "").strip():
        root["KEY"] = str(root["SELF_NAME"]).strip()  # der Name aus dem Anlegen-Fenster wird zum Schluessel
    if root.get("KEY"):
        root["SELF_NAME"] = root["KEY"]
    root.setdefault("CATEGORY", "")
    if root.get("KIND") == "custom":
        root.setdefault("SOURCE", "upload")
    for lang in ir.LANGUAGES:
        group = new.get(lang)
        if isinstance(group, dict) and isinstance(group.get("TAGS"), str):
            group["TAGS"] = _split_tags(group["TAGS"])
    app = new.get("APP")
    if isinstance(app, dict) and isinstance(app.get("LETTER"), str):
        app["LETTER"] = app["LETTER"].strip().upper()
    own = ir.CONTENT_GROUP.get(root.get("KIND"))
    for name in ir.CONTENT_GROUP.values():
        if name != own and name in new and _is_blank(new[name]):
            del new[name]


async def _lookup(pool: Any, where: str, params: tuple) -> List[Dict[str, Any]]:
    try:
        return await PdvmDatabase(TABLE, system_pool=pool).get_all(where=f"{ACTIVE_ROWS} AND {where}", params=params, order_by="created_at")
    except RuntimeError:  # kein Systempool (interner Aufruf ohne Sitzung): Pruefung entfaellt
        return []


async def guard_write(
    *, table: str, uid: Any, new_daten: Dict[str, Any], gcs: Any, actor_user_uid: Any, system_pool: Any, mandant_pool: Any,
) -> Dict[str, Any]:
    """Prueft und normalisiert einen Schreibzugriff auf sys_icons; liefert die zu speichernden Daten."""
    if str(uid) in RESERVED_UIDS:
        return new_daten
    if gcs is not None and WRITE_ROLE not in _roles_of(gcs):
        raise IconPermissionError(f"Keine Berechtigung zur Pflege von Icons (Rolle '{WRITE_ROLE}' erforderlich)")

    new = copy.deepcopy(new_daten) if isinstance(new_daten, dict) else {}
    root = new.get("ROOT")
    if not isinstance(root, dict):
        raise IconError("ROOT fehlt")
    uid_obj = uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))
    try:
        row = await PdvmDatabase(table, system_pool=system_pool, mandant_pool=mandant_pool).get_by_uid(uid_obj)
    except Exception:
        row = None
    old = _group(row or {}, "daten")
    old_root = _group(old, "ROOT")
    if row is None and _is_blank_shell(new):
        # Neuanlage aus der Vorlage (Dialog): erst entsteht der leere Satz, danach folgt das Speichern mit Inhalt
        root["ACTIVE"] = False
        return new
    _normalize_record(new, root)
    for field in ("KEY", "KIND"):
        if old_root.get(field) and old_root.get(field) != root.get(field):
            raise IconError(f"{field} ist nach der Anlage unveränderlich")

    kind = root.get("KIND")
    if kind == "custom":
        new["FILE"] = prepare_file_group(_group(new, "FILE"))
    group_name = ir.CONTENT_GROUP.get(kind)
    if group_name and isinstance(new.get(group_name), dict):
        root["HASH"] = ir.content_hash(new[group_name])
    if "ACTIVE" in root:
        root["ACTIVE"] = root["ACTIVE"] is True or str(root["ACTIVE"]).lower() == "true"
    _apply_release(new, old, _actor_label(gcs, actor_user_uid) if gcs is not None else None)

    errors = ir.validate_icon_daten(new)
    if errors:
        raise IconError("; ".join(errors))

    key = str(root.get("KEY"))
    clash = [r for r in await _lookup(system_pool, "lower(daten->'ROOT'->>'KEY') = $1", (key.lower(),))
             if _group(_group(r, "daten"), "ROOT").get("KIND") == kind and str(r.get("uid")) != str(uid_obj)
             and _group(_group(r, "daten"), "ROOT").get("ACTIVE") is not False]
    if clash:
        raise IconError(f"KEY '{key}' ist für {kind} bereits vergeben")
    if kind == "app":
        scheme_key = str(_group(new, "APP").get("SCHEME") or "")
        schemes = [r for r in await _lookup(system_pool, "lower(daten->'ROOT'->>'KEY') = $1", (scheme_key.lower(),))
                   if _group(_group(r, "daten"), "ROOT").get("KIND") == "scheme"]
        if system_pool is not None and not schemes:
            raise IconError(f"Farbschema '{scheme_key}' existiert nicht")
    return new


async def after_write(*, table: str, uid: Any, daten: Dict[str, Any], system_pool: Any, mandant_pool: Any) -> None:
    invalidate_icon_cache()


async def guard_delete(*, gcs: Any) -> None:
    """Entfernen (Historisieren) ist wie Schreiben nur fuer `superadmin`; ohne Sitzung vertrauenswuerdig."""
    if gcs is not None and WRITE_ROLE not in _roles_of(gcs):
        raise IconPermissionError(f"Keine Berechtigung zur Pflege von Icons (Rolle '{WRITE_ROLE}' erforderlich)")


# --- Upload ---------------------------------------------------------------------------------------------------------


def _split_tags(value: str) -> List[str]:
    return [t.strip() for t in str(value or "").split(",") if t.strip()][:20]


async def save_custom_icon(
    *, gcs: Any, key: str, label_de: str, label_en: str, category: str, tags_de: str, tags_en: str, mono: bool, data: bytes,
) -> Dict[str, Any]:
    """Legt ein individuelles Icon an oder ersetzt das vorhandene mit demselben Schluessel (nur `superadmin`)."""
    if len(data) > MAX_UPLOAD_BYTES - 1:
        raise IconError("Datei ist zu groß")
    prepared = prepare_file_group({**classify_upload(data), "MONO": bool(mono)})
    labels = {"DE-DE": label_de.strip(), "EN-US": label_en.strip()}
    if not all(labels.values()):
        raise IconError("Bezeichnung in Deutsch und Englisch ist erforderlich")
    uid = uuid.UUID(ir.icon_uid("custom", key))
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    daten = ir.build_custom(key, prepared, labels, {"DE-DE": _split_tags(tags_de), "EN-US": _split_tags(tags_en)},
                            category.strip(), now, now)
    errors = ir.validate_icon_daten(daten)
    if errors:
        raise IconError("; ".join(errors))

    existing = None
    try:
        existing = await PdvmDatabase(TABLE, system_pool=getattr(gcs, "_system_pool", None)).get_by_uid(uid)
    except Exception:
        existing = None
    if existing:
        merged = copy.deepcopy(_group(existing, "daten"))
        merged["FILE"] = prepared
        merged.setdefault("ROOT", {}).update({"ACTIVE": True, "CATEGORY": daten["ROOT"]["CATEGORY"]})
        for lang in ir.LANGUAGES:
            merged.setdefault(lang, {}).update({"LABEL": labels[lang], "TAGS": daten[lang]["TAGS"]})
        await update_record_central(table_name=TABLE, uid=uid, daten=merged, name=key, gcs=gcs)
    else:
        await create_record_central(table_name=TABLE, daten=daten, name=key, uid=uid, gcs=gcs)
    # Der Guard bereinigt die bereits bereinigte Datei erneut (idempotent) und setzt den HASH daraus
    final_hash = ir.content_hash(prepare_file_group(prepared))
    return {"key": key, "ref": f"sys:{key}", "hash": final_hash, "replaced": bool(existing)}
