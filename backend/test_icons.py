"""Icons Phase 2: Dateipruefung, Stand (Manifest/Bundle), Schreib-Guard, Gateway und Endpunkte (docs/specs/PDVM_ICONS_SPEC_V1.md)."""
import asyncio
import copy
import gzip
import json
import struct
import sys
import types
import uuid
import zlib
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND / "tools"))

from app.api import icons as icons_api  # noqa: E402
from app.core import central_write_service as central  # noqa: E402
from app.core import icon_files as files  # noqa: E402
from app.core import icon_records as ir  # noqa: E402
from app.core import icon_service as service  # noqa: E402
from app.core.pdvm_datenbank import PdvmDatabase  # noqa: E402
from app.core.rate_limit import RateLimiter  # noqa: E402
from app.core.security import get_current_user  # noqa: E402
from seed_icons_v1 import APPS, build_records  # noqa: E402

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24"><path d="M1 1h22v22H1z" fill="#ff0000"/></svg>'


def png(width=16, height=16, bad_crc=False, truncate=False):
    def chunk(kind, body):
        crc = zlib.crc32(kind + body) & 0xFFFFFFFF
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc ^ 1 if bad_crc else crc)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    data = files.PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\x00" * (width * 3 + 1) * height)) + chunk(b"IEND", b"")
    return data[:-5] if truncate else data


@pytest.fixture(scope="module")
def records():
    return [daten for _, _, daten in build_records("2026001.0")]


@pytest.fixture(scope="module")
def custom_record():
    return ir.build_custom("kassenlogo", service.prepare_file_group({"FORMAT": "svg", "DATA": SVG, "MONO": True}),
                           {"DE-DE": "Kassenlogo", "EN-US": "Register logo"}, {"DE-DE": ["kasse"], "EN-US": ["register"]},
                           "geschaeft", "2026001.0", "2026-12-02T10:00:00+00:00")


@pytest.fixture(scope="module")
def snapshot(records, custom_record):
    return service.build_snapshot(records + [custom_record])


# --- Dateien ---------------------------------------------------------------------------------------------------------


def test_svg_is_rebuilt_with_viewbox_and_is_idempotent():
    clean, size = files.sanitize_svg(SVG)
    assert size == {"width": 24, "height": 24}
    assert clean.startswith('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"') and "width=" not in clean.split(">")[0]
    assert files.sanitize_svg(clean)[0] == clean


def test_svg_without_viewbox_uses_pixel_size_and_otherwise_fails():
    clean, size = files.sanitize_svg('<svg xmlns="http://www.w3.org/2000/svg" width="32px" height="16"><path d="M0 0h1"/></svg>')
    assert 'viewBox="0 0 32 16"' in clean and size == {"width": 32, "height": 16}
    with pytest.raises(files.IconFileError):
        files.sanitize_svg('<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0h1"/></svg>')


def test_editor_data_is_dropped_and_styles_become_attributes():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
        'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" viewBox="0 0 10 10">'
        '<sodipodi:namedview inkscape:zoom="2"/><metadata>x</metadata><title>Logo</title>'
        '<path inkscape:label="a" class="c" d="M0 0h5" style="fill:#00ff00;stroke:none;-inkscape-stroke:hairline"/></svg>'
    )
    clean, _ = files.sanitize_svg(svg)
    assert "inkscape" not in clean and "sodipodi" not in clean and "metadata" not in clean and "title" not in clean
    assert 'fill="#00ff00"' in clean and 'stroke="none"' in clean and "style=" not in clean and "class=" not in clean


@pytest.mark.parametrize("bad", [
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><script>alert(1)</script></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><foreignObject><div/></foreignObject></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><image href="http://x/a.png"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><style>*{fill:red}</style><path d="M0 0"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><text>x</text></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><a href="x"><path d="M0 0"/></a></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1" onload="alert(1)"><path d="M0 0"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="M0 0" onclick="x()"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="M0 0" fill="url(http://evil/x)"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="M0 0" style="fill:url(//evil/x)"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="M0 0" fill="javascript:alert(1)"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><linearGradient href="http://evil/g"/><path d="M0 0"/></svg>',
    '<!DOCTYPE svg [<!ENTITY a "aaaa">]><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="M0 0"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="M0 0"',
    '<html xmlns="http://www.w3.org/1999/xhtml"><body/></html>',
    '<svg viewBox="0 0 1 1"><path d="M0 0"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"></svg>',
])
def test_dangerous_or_broken_svg_is_rejected(bad):
    with pytest.raises(files.IconFileError):
        files.sanitize_svg(bad)


def test_svg_size_element_and_depth_limits():
    with pytest.raises(files.IconFileError):
        files.sanitize_svg(SVG.replace('d="M1 1h22v22H1z"', 'd="' + "M0 0" * 30000 + '"'))
    many = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1">' + '<path d="M0 0"/>' * 1001 + "</svg>"
    with pytest.raises(files.IconFileError):
        files.sanitize_svg(many)
    deep = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1">' + "<g>" * 20 + '<path d="M0 0"/>' + "</g>" * 20 + "</svg>"
    with pytest.raises(files.IconFileError):
        files.sanitize_svg(deep)


def test_gradient_fragment_references_are_kept():
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 2 2">'
           '<linearGradient id="a"><stop offset="0" stop-color="#fff"/></linearGradient>'
           '<linearGradient id="b" xlink:href="#a"/><path d="M0 0h1" fill="url(#b)"/></svg>')
    clean, _ = files.sanitize_svg(svg)
    assert 'href="#a"' in clean and "url(#b)" in clean


def test_png_is_checked_structurally():
    assert files.inspect_png(png(16, 8)) == {"width": 16, "height": 8}
    for bad in (png(bad_crc=True), png(truncate=True), png(300, 10), b"GIF89a", png(16, 16)[:20]):
        with pytest.raises(files.IconFileError):
            files.inspect_png(bad)
    with pytest.raises(files.IconFileError):
        files.inspect_png(png() + b"\x00" * files.MAX_PNG_BYTES)


def test_upload_kind_is_detected_by_content_not_by_name():
    assert service.classify_upload(png())["FORMAT"] == "png"
    assert service.classify_upload(SVG.encode())["FORMAT"] == "svg"
    for bad in (b"MZ\x90\x00", b"\xff\xfe\x00", b"plain text"):
        with pytest.raises(service.IconError):
            service.classify_upload(bad)


# --- Stand ---------------------------------------------------------------------------------------------------------------


def test_snapshot_contains_glyphs_aliases_and_composed_apps(snapshot):
    bundle = json.loads(snapshot.bundle)
    assert len(bundle["glyphs"]) >= 250 and bundle["aliases"]["Home"] == "House" and bundle["aliases"]["Edit"] == "SquarePen"
    assert set(bundle["apps"]) == {a[0] for a in APPS}
    assert set(bundle["apps"]["system"]) == {"light", "dark"} and set(bundle["apps"]["system"]["light"]) == {"full", "mini"}
    assert len(snapshot.app_svgs) == 4 * len(APPS) and "<text" not in snapshot.app_svgs[("system", "light", "full")]
    assert snapshot.app_svgs[("system", "light", "full")] != snapshot.app_svgs[("system", "dark", "full")]
    assert len(snapshot.bundle_hash) == 16 and gzip.decompress(snapshot.bundle_gz) == snapshot.bundle


def test_bundle_stays_within_budget(snapshot):
    assert len(snapshot.bundle_gz) < 60 * 1024


def test_manifest_is_small_and_complete(snapshot, custom_record):
    manifest = snapshot.manifest
    assert manifest["bundle"] == snapshot.bundle_hash and manifest["mini_below_px"] == 48
    assert manifest["apps"]["system"]["letter"] == "S" and len(manifest["apps"]["system"]["hash"]) == 16
    assert manifest["schemes"]["blau"]["glyph"].keys() == {"light", "dark"}
    swatch = manifest["schemes"]["blau"]["swatch"]
    assert swatch["light"].keys() == {"hell", "dunkel"} and swatch["light"]["hell"] != swatch["dark"]["hell"]
    entry = manifest["custom"]["kassenlogo"]
    assert entry["format"] == "svg" and entry["mono"] is True and entry["hash"] in snapshot.files
    assert len(json.dumps(manifest)) < 10 * 1024


def test_snapshot_is_deterministic_and_changes_with_content(records, snapshot):
    without_custom = service.build_snapshot(records)
    assert without_custom.version != snapshot.version  # das individuelle Icon zaehlt zur Version
    assert service.build_snapshot(list(reversed(records))).version == without_custom.version
    changed = copy.deepcopy(records)
    next(r for r in changed if r["ROOT"]["KEY"] == "Save")["DE-DE"]["LABEL"] = "Sichern"
    assert service.build_snapshot(changed).version != without_custom.version  # Bezeichnungen zaehlen zur Version


def test_inactive_and_broken_records_are_skipped(records):
    inactive = copy.deepcopy(records)
    next(r for r in inactive if r["ROOT"]["KEY"] == "kasse")["ROOT"]["ACTIVE"] = False
    assert set(json.loads(service.build_snapshot(inactive).bundle)["apps"]) == {a[0] for a in APPS} - {"kasse"}
    broken = copy.deepcopy(records)
    next(r for r in broken if r["ROOT"]["KEY"] == "system" and r["ROOT"]["KIND"] == "app")["APP"]["SCHEME"] = "gibt_es_nicht"
    assert "system" not in json.loads(service.build_snapshot(broken).bundle)["apps"]
    tampered = copy.deepcopy(records)
    next(r for r in tampered if r["ROOT"]["KEY"] == "Save")["GLYPH"]["NODES"] = [["script", {}]]
    assert "Save" not in json.loads(service.build_snapshot(tampered).bundle)["glyphs"]


def test_missing_master_skips_apps_but_keeps_glyphs(records):
    no_master = [r for r in records if r["ROOT"]["KIND"] != "master"]
    bundle = json.loads(service.build_snapshot(no_master).bundle)
    assert bundle["apps"] == {} and bundle["glyphs"]


def test_catalog_is_language_specific_and_searchable_in_both(snapshot):
    de = service.catalog_for_language(snapshot, "de")
    en = service.catalog_for_language(snapshot, "EN-US")
    assert de["language"] == "DE-DE" and en["language"] == "EN-US"
    save_de = next(i for i in de["icons"] if i["ref"] == "glyph:Save")
    save_en = next(i for i in en["icons"] if i["ref"] == "glyph:Save")
    assert save_de["label"] == "Speichern" and save_en["label"] == "Save"
    assert "sichern" in save_de["tags"] and "sichern" in save_en["tags"]  # Tags der anderen Sprache helfen bei der Suche
    assert "disk" in " ".join(save_de["tags"]).lower() or "floppy" in " ".join(save_de["tags"]).lower()
    assert {c["key"] for c in de["categories"]} == set(ir.CATEGORIES)
    assert {i["kind"] for i in de["icons"]} == {"glyph", "app", "scheme", "custom"}
    assert service.catalog_for_language(snapshot, "xx")["language"] == "DE-DE"


# --- Schreib-Guard -----------------------------------------------------------------------------------------------------


def gcs(*roles):
    return types.SimpleNamespace(benutzer=types.SimpleNamespace(data={"PERMISSIONS": {"ROLES": list(roles)}}), user_guid="u1",
                                 _system_pool=None)


@pytest.fixture
def fake_db(monkeypatch):
    state = {"old": None, "rows": []}

    async def get_by_uid(self, uid, **kw):
        return {"daten": state["old"]} if state["old"] is not None else None

    async def get_all(self, where="", params=(), **kw):
        return state["rows"]

    monkeypatch.setattr(PdvmDatabase, "get_by_uid", get_by_uid)
    monkeypatch.setattr(PdvmDatabase, "get_all", get_all)
    return state


def guard(new, who=None, pool=None, uid=None):
    return asyncio.run(service.guard_write(table="sys_icons", uid=uid or uuid.uuid4(), new_daten=new, gcs=who, actor_user_uid=None,
                                           system_pool=pool, mandant_pool=None))


def test_only_superadmin_may_write_with_a_session(fake_db, custom_record):
    for roles in (("user",), ("admin",), ("vorlagen",), ()):
        with pytest.raises(service.IconPermissionError):
            guard(copy.deepcopy(custom_record), gcs(*roles))
    assert guard(copy.deepcopy(custom_record), gcs("superadmin"))["ROOT"]["KEY"] == "kassenlogo"
    assert guard(copy.deepcopy(custom_record), None)["ROOT"]["KEY"] == "kassenlogo"  # Seed ohne Sitzung


def test_guard_sets_hash_sanitizes_files_and_approves(fake_db, custom_record):
    new = copy.deepcopy(custom_record)
    new["FILE"]["DATA"] = SVG.replace("<path", '<metadata>x</metadata><path')
    new["ROOT"]["HASH"] = "0" * 16
    out = guard(new, gcs("superadmin"))
    assert out["ROOT"]["HASH"] == ir.content_hash(out["FILE"]) and "metadata" not in out["FILE"]["DATA"]
    assert out["FILE"]["WIDTH"] == 24 and out["FILE"]["BYTES"] > 0
    assert out["DE-DE"]["STATUS"] == "approved" and out["DE-DE"]["APPROVED_BY"] == "u1"


def test_guard_rejects_dangerous_files(fake_db, custom_record):
    new = copy.deepcopy(custom_record)
    new["FILE"]["DATA"] = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><script/></svg>'
    with pytest.raises(service.IconError):
        guard(new, gcs("superadmin"))
    new["FILE"] = {"FORMAT": "png", "DATA": "not-base64!!", "MONO": False}
    with pytest.raises(service.IconError):
        guard(new, gcs("superadmin"))


def test_key_and_kind_are_immutable_after_creation(fake_db, custom_record):
    fake_db["old"] = copy.deepcopy(custom_record)
    changed = copy.deepcopy(custom_record)
    changed["ROOT"]["KEY"] = "anders"
    with pytest.raises(service.IconError, match="KEY"):
        guard(changed, gcs("superadmin"))
    changed["ROOT"]["KEY"], changed["ROOT"]["KIND"] = "kassenlogo", "glyph"
    with pytest.raises(service.IconError, match="KIND"):
        guard(changed, gcs("superadmin"))


def test_release_version_only_changes_with_the_text(fake_db, custom_record):
    first = guard(copy.deepcopy(custom_record), gcs("superadmin"))
    fake_db["old"] = first
    unchanged = guard(copy.deepcopy(first), gcs("superadmin"))
    assert unchanged["DE-DE"]["VERSION"] == first["DE-DE"]["VERSION"]
    edited = copy.deepcopy(first)
    edited["DE-DE"]["LABEL"] = "Neu"
    assert guard(edited, gcs("superadmin"))["DE-DE"]["VERSION"] == "v1.0.1"


def test_key_must_be_unique_per_kind(fake_db, custom_record):
    other = copy.deepcopy(custom_record)
    fake_db["rows"] = [{"uid": str(uuid.uuid4()), "daten": other}]
    with pytest.raises(service.IconError, match="bereits vergeben"):
        guard(copy.deepcopy(custom_record), gcs("superadmin"), pool=object())
    fake_db["rows"] = [{"uid": str(uuid.UUID(ir.icon_uid("custom", "kassenlogo"))), "daten": other}]  # derselbe Satz
    guard(copy.deepcopy(custom_record), gcs("superadmin"), pool=object(), uid=uuid.UUID(ir.icon_uid("custom", "kassenlogo")))


def test_app_needs_an_existing_scheme(fake_db, records):
    app = copy.deepcopy(next(r for r in records if r["ROOT"]["KIND"] == "app"))
    with pytest.raises(service.IconError, match="Farbschema"):
        guard(app, gcs("superadmin"), pool=object())
    fake_db["rows"] = [{"uid": "x", "daten": next(r for r in records if r["ROOT"]["KIND"] == "scheme" and r["ROOT"]["KEY"] == "system")}]
    assert guard(app, gcs("superadmin"), pool=object())["APP"]["SCHEME"] == "system"


def test_reserved_base_records_pass_untouched(fake_db):
    base = {"ROOT": {}}
    assert guard(base, gcs("user"), uid=uuid.UUID("66666666-6666-6666-6666-666666666666")) is base


def dialog_record(**changes):
    """So kommt ein Satz aus dem Dialog (pdvm_edit): alle Felder des Frames, auch leere Gruppen anderer Arten."""
    record = {
        "ROOT": {"KEY": "neues_logo", "KIND": "", "CATEGORY": "", "ACTIVE": ""},
        "DE-DE": {"LABEL": "Neues Logo", "TAGS": "firma, marke", "STATUS": "", "VERSION": ""},
        "EN-US": {"LABEL": "New logo", "TAGS": "", "STATUS": "", "VERSION": ""},
        "FILE": {"DATA": SVG, "MONO": False, "FORMAT": ""},
        "APP": {"LETTER": "", "SCHEME": ""},
    }
    for path, value in changes.items():
        group, _, field = path.partition(".")
        record[group][field] = value
    return record


def test_dialog_record_gets_defaults_lists_and_a_clean_shape(fake_db):
    out = guard(dialog_record(), gcs("superadmin"))
    assert out["ROOT"]["KIND"] == "custom" and out["ROOT"]["ACTIVE"] is True and out["ROOT"]["SELF_NAME"] == "neues_logo"
    assert out["ROOT"]["SOURCE"] == "upload" and out["DE-DE"]["TAGS"] == ["firma", "marke"] and out["EN-US"]["TAGS"] == []
    assert "APP" not in out and out["FILE"]["FORMAT"] == "svg" and out["ROOT"]["HASH"] == ir.content_hash(out["FILE"])
    assert out["DE-DE"]["STATUS"] == "approved" and out["DE-DE"]["APPROVED_BY"] == "u1"


def test_empty_shell_from_the_template_is_stored_inactive_and_filled_by_the_next_save(fake_db):
    shell = {"ROOT": {"KEY": "", "KIND": "custom", "ACTIVE": True, "SELF_NAME": "administrationApp"},
             "DE-DE": {"LABEL": "", "TAGS": []}, "EN-US": {"LABEL": "", "TAGS": []},
             "FILE": {"FORMAT": "", "DATA": "", "MONO": False, "WIDTH": 0, "HEIGHT": 0, "BYTES": 0}, "APP": {"LETTER": "", "SCHEME": ""}}
    out = guard(shell, gcs("superadmin"))
    assert out["ROOT"]["ACTIVE"] is False
    # das Speichern mit Inhalt (Satz existiert jetzt) wird voll geprueft und aktiviert
    fake_db["old"] = out
    with pytest.raises(service.IconError, match="FILE.DATA fehlt"):
        guard(dialog_record(**{"FILE.DATA": "", "ROOT.KIND": "custom"}), gcs("superadmin"))
    assert guard(dialog_record(**{"ROOT.KIND": "custom"}), gcs("superadmin"))["ROOT"]["ACTIVE"] is True


def test_name_from_the_create_window_becomes_the_key(fake_db):
    record = dialog_record(**{"ROOT.KEY": ""})
    record["ROOT"]["SELF_NAME"] = "administrationApp"
    out = guard(record, gcs("superadmin"))
    assert out["ROOT"]["KEY"] == out["ROOT"]["SELF_NAME"] == "administrationApp"


def test_file_format_follows_the_content_not_the_declaration(fake_db):
    import base64

    out = guard(dialog_record(**{"FILE.DATA": base64.b64encode(png(8, 8)).decode(), "FILE.FORMAT": "svg"}), gcs("superadmin"))
    assert out["FILE"]["FORMAT"] == "png" and out["FILE"]["WIDTH"] == 8
    out = guard(dialog_record(**{"FILE.FORMAT": "png"}), gcs("superadmin"))
    assert out["FILE"]["FORMAT"] == "svg"
    with pytest.raises(service.IconError, match="Nur SVG"):
        guard(dialog_record(**{"FILE.DATA": "dGV4dA=="}), gcs("superadmin"))


def test_app_record_from_the_dialog_uppercases_the_letter_and_drops_the_empty_file_group(fake_db):
    record = dialog_record(**{"ROOT.KIND": "app", "ROOT.KEY": "lager", "APP.LETTER": " l ", "APP.SCHEME": "orange", "FILE.DATA": ""})
    out = guard(record, gcs("superadmin"))
    assert out["APP"]["LETTER"] == "L" and "FILE" not in out and out["ROOT"]["HASH"] == ir.content_hash(out["APP"])
    with pytest.raises(service.IconError, match="APP.LETTER"):
        guard(dialog_record(**{"ROOT.KIND": "app", "APP.LETTER": "ÄÖ", "APP.SCHEME": "orange", "FILE.DATA": ""}), gcs("superadmin"))


def test_nonempty_content_of_the_own_kind_is_kept(fake_db, records):
    glyph = copy.deepcopy(next(r for r in records if r["ROOT"]["KIND"] == "glyph"))
    glyph["FILE"] = {"DATA": "", "MONO": False}
    out = guard(glyph, gcs("superadmin"))
    assert out["GLYPH"]["NODES"] and "FILE" not in out


# --- Gateway ---------------------------------------------------------------------------------------------------------------


def test_gateway_runs_guard_and_after_write_for_sys_icons(monkeypatch, custom_record):
    calls = []

    class FakeDb:
        def __init__(self, *a, **k):
            pass

        async def update(self, uid, **kw):
            calls.append(("update", kw["daten"]))
            return {"uid": str(uid)}

        async def create(self, **kw):
            calls.append(("create", kw["daten"]))
            return {"uid": str(kw["uid"])}

    async def immutable(**kw):
        return None

    async def fake_guard(**kw):
        calls.append(("guard", kw["gcs"]))
        return {**kw["new_daten"], "GUARDED": True}

    async def fake_after(**kw):
        calls.append(("after", kw["daten"].get("GUARDED")))

    monkeypatch.setattr(central, "PdvmDatabase", FakeDb)
    monkeypatch.setattr(central, "enforce_immutable_fields", immutable)
    monkeypatch.setattr(service, "guard_write", fake_guard)
    monkeypatch.setattr(service, "after_write", fake_after)
    session = gcs("superadmin")
    asyncio.run(central.update_record_central(table_name="sys_icons", uid=uuid.uuid4(), daten=copy.deepcopy(custom_record), gcs=session))
    asyncio.run(central.create_record_central(table_name="sys_icons", daten=copy.deepcopy(custom_record), gcs=session))
    assert [c[0] for c in calls] == ["guard", "update", "after", "guard", "create", "after"]
    assert calls[0][1] is session and calls[1][1]["GUARDED"] is True and calls[2][1] is True


def test_deleting_icons_needs_superadmin(monkeypatch):
    class FakeDb:
        def __init__(self, *a, **k):
            pass

        async def delete(self, uid, soft_delete=True):
            return True

    monkeypatch.setattr(central, "PdvmDatabase", FakeDb)
    with pytest.raises(service.IconPermissionError):
        asyncio.run(central.delete_record_central(table_name="sys_icons", uid=uuid.uuid4(), gcs=gcs("admin")))
    assert asyncio.run(central.delete_record_central(table_name="sys_icons", uid=uuid.uuid4(), gcs=gcs("superadmin"))) is True


def test_any_write_to_sys_icons_drops_the_cache(snapshot):
    service._cache[1] = (10**12, snapshot)
    PdvmDatabase("sys_icons", system_pool=object())._invalidate_caches_after_write()
    assert service._cache == {}
    service._cache[1] = (10**12, snapshot)
    asyncio.run(service.after_write(table="sys_icons", uid=uuid.uuid4(), daten={}, system_pool=None, mandant_pool=None))
    assert service._cache == {}


def test_snapshot_is_cached_for_a_short_time(monkeypatch, records):
    reads = []

    async def get_all(self, **kw):
        reads.append(1)
        return [{"daten": r} for r in records]

    async def get_by_uid(self, uid, **kw):
        return None

    monkeypatch.setattr(PdvmDatabase, "get_all", get_all)
    monkeypatch.setattr(PdvmDatabase, "get_by_uid", get_by_uid)
    service.invalidate_icon_cache()
    pool = object()
    first = asyncio.run(service.get_snapshot(pool))
    assert asyncio.run(service.get_snapshot(pool)) is first and len(reads) == 1
    service.invalidate_icon_cache()
    assert asyncio.run(service.get_snapshot(pool)) is not first and len(reads) == 2
    service.invalidate_icon_cache()


# --- Endpunkte ---------------------------------------------------------------------------------------------------------


SUPERADMIN = {"sub": "u1", "token": "t", "client_ip": "1.2.3.4", "user_data": {"PERMISSIONS": {"ROLES": ["superadmin"]}}}
NORMAL_USER = {"sub": "u2", "token": "t", "client_ip": "1.2.3.4", "user_data": {"PERMISSIONS": {"ROLES": ["admin"]}}}


@pytest.fixture
def client(monkeypatch, snapshot):
    async def get_snapshot(system_pool=None):
        return snapshot

    monkeypatch.setattr(service, "get_snapshot", get_snapshot)
    monkeypatch.setattr(icons_api, "_limiter", RateLimiter(limit=1000, window_seconds=60))
    app = FastAPI()
    app.include_router(icons_api.router, prefix="/api/icons")
    return TestClient(app, raise_server_exceptions=False)


def test_public_reads_need_no_token_and_manifest_is_revalidated(client, snapshot):
    ok = client.get("/api/icons/manifest")
    assert ok.status_code == 200 and ok.json()["bundle"] == snapshot.bundle_hash
    assert ok.headers["etag"] == f'"{snapshot.version}"' and ok.headers["cache-control"] == "no-cache"
    assert ok.headers["x-content-type-options"] == "nosniff"
    again = client.get("/api/icons/manifest", headers={"If-None-Match": ok.headers["etag"]})
    assert again.status_code == 304 and again.content == b""
    assert client.get("/api/icons/manifest", headers={"If-None-Match": '"alt"'}).status_code == 200


def test_bundle_is_immutable_gzipped_on_request_and_old_hashes_are_gone(client, snapshot):
    url = f"/api/icons/bundle/{snapshot.bundle_hash}.json"
    plain = client.get(url, headers={"Accept-Encoding": "identity"})
    assert plain.status_code == 200 and plain.content == snapshot.bundle
    assert "immutable" in plain.headers["cache-control"] and "content-encoding" not in plain.headers
    raw = client.get(url, headers={"Accept-Encoding": "gzip"})
    assert raw.headers["content-encoding"] == "gzip" and raw.headers["vary"] == "Accept-Encoding"
    assert raw.json()["apps"].keys() == {a[0] for a in APPS}
    assert client.get("/api/icons/bundle/0000000000000000.json").status_code == 404
    assert client.get("/api/icons/bundle/evil.json").status_code == 404
    assert client.get(f"/api/icons/bundle/{snapshot.bundle_hash}.txt").status_code == 404


def test_custom_files_are_served_with_safe_headers(client, snapshot):
    file_hash = snapshot.manifest["custom"]["kassenlogo"]["hash"]
    res = client.get(f"/api/icons/file/{file_hash}")
    assert res.status_code == 200 and res.headers["content-type"] == "image/svg+xml"
    assert "sandbox" in res.headers["content-security-policy"] and res.headers["x-content-type-options"] == "nosniff"
    assert "immutable" in res.headers["cache-control"]
    assert client.get("/api/icons/file/ffffffffffffffff").status_code == 404
    assert client.get("/api/icons/file/..%2f..%2fetc").status_code == 404
    assert client.get("/api/icons/file/XYZ").status_code == 404


def test_app_icon_endpoint_validates_input_and_caches_by_hash(client, snapshot):
    res = client.get("/api/icons/app/system.svg?mode=dark&layout=mini")
    assert res.status_code == 200 and res.text == snapshot.app_svgs[("system", "dark", "mini")]
    assert res.headers["cache-control"] == "public, max-age=300" and "sandbox" in res.headers["content-security-policy"]
    pinned = client.get(f"/api/icons/app/system.svg?v={snapshot.app_hashes['system']}")
    assert "immutable" in pinned.headers["cache-control"]
    assert client.get("/api/icons/app/system.svg?mode=sepia").status_code == 400
    assert client.get("/api/icons/app/system.svg?layout=huge").status_code == 400
    assert client.get("/api/icons/app/gibtesnicht.svg").status_code == 404
    assert client.get("/api/icons/app/system.png").status_code == 404
    assert client.get("/api/icons/app/1bad.svg").status_code == 404


def test_public_reads_are_rate_limited_per_ip(client, monkeypatch):
    monkeypatch.setattr(icons_api, "_limiter", RateLimiter(limit=2, window_seconds=60))
    assert client.get("/api/icons/manifest").status_code == 200
    assert client.get("/api/icons/manifest").status_code == 200
    assert client.get("/api/icons/manifest").status_code == 429


def test_unavailable_store_gives_generic_503(client, monkeypatch):
    async def boom(system_pool=None):
        raise RuntimeError("Passwort=geheim")

    monkeypatch.setattr(service, "get_snapshot", boom)
    res = client.get("/api/icons/manifest")
    assert res.status_code == 503 and "geheim" not in res.text


def test_catalog_needs_a_token_and_follows_the_language(client, snapshot):
    assert client.get("/api/icons/catalog").status_code == 401
    client.app.dependency_overrides[get_current_user] = lambda: NORMAL_USER
    res = client.get("/api/icons/catalog?language=EN-US")
    assert res.status_code == 200 and res.json()["language"] == "EN-US"
    assert next(i for i in res.json()["icons"] if i["ref"] == "glyph:Save")["label"] == "Save"
    assert client.get("/api/icons/catalog?language=EN-US", headers={"If-None-Match": res.headers["etag"]}).status_code == 304
    assert client.get("/api/icons/catalog?language=DE-DE").headers["etag"] != res.headers["etag"]


def upload(client, user, svg=SVG, key="neues_icon", **extra):
    client.app.dependency_overrides[get_current_user] = lambda: user
    client.app.dependency_overrides[icons_api.get_gcs_instance] = lambda: gcs(*user["user_data"]["PERMISSIONS"]["ROLES"])
    form = {"key": key, "label_de": "Neu", "label_en": "New", "category": "aktion", "tags_de": "a, b", "tags_en": "c", **extra}
    return client.post("/api/icons/upload", data=form, files={"file": ("x.svg", svg if isinstance(svg, bytes) else svg.encode(), "image/svg+xml")})


def test_upload_is_limited_to_superadmin(client, monkeypatch):
    called = []

    async def fake_save(**kw):
        called.append(kw)
        return {"key": kw["key"], "ref": "sys:" + kw["key"], "hash": "0" * 16, "replaced": False}

    monkeypatch.setattr(service, "save_custom_icon", fake_save)
    assert upload(client, NORMAL_USER).status_code == 403 and called == []
    client.app.dependency_overrides.clear()
    assert client.post("/api/icons/upload", data={"key": "a", "label_de": "a", "label_en": "a"},
                       files={"file": ("x.svg", SVG.encode())}).status_code == 401
    ok = upload(client, SUPERADMIN)
    assert ok.status_code == 200 and ok.json()["ref"] == "sys:neues_icon" and called[0]["mono"] is False
    assert upload(client, SUPERADMIN, mono="true").status_code == 200 and called[1]["mono"] is True
    assert upload(client, SUPERADMIN, key="1 ungueltig").status_code == 400


def test_upload_creates_then_replaces_through_the_gateway(client, monkeypatch):
    written = []
    existing = {"daten": None}

    async def create(**kw):
        written.append(("create", kw))

    async def update(**kw):
        written.append(("update", kw))

    async def get_by_uid(self, uid, **kw):
        return existing["daten"] and {"daten": existing["daten"]}

    monkeypatch.setattr(service, "create_record_central", create)
    monkeypatch.setattr(service, "update_record_central", update)
    monkeypatch.setattr(PdvmDatabase, "get_by_uid", get_by_uid)

    first = upload(client, SUPERADMIN)
    assert first.status_code == 200 and first.json()["replaced"] is False
    kind, kw = written[0]
    assert kind == "create" and kw["table_name"] == "sys_icons" and kw["uid"] == uuid.UUID(ir.icon_uid("custom", "neues_icon"))
    assert kw["daten"]["ROOT"]["HASH"] == first.json()["hash"] and kw["daten"]["ROOT"]["SOURCE"] == "upload"
    assert kw["daten"]["DE-DE"]["TAGS"] == ["a", "b"] and kw["gcs"].benutzer is not None

    existing["daten"] = kw["daten"]
    second = upload(client, SUPERADMIN, svg=SVG.replace("#ff0000", "#00ff00"))
    assert second.json()["replaced"] is True and written[1][0] == "update"
    assert written[1][1]["daten"]["FILE"]["DATA"].count("#00ff00") == 1 and second.json()["hash"] != first.json()["hash"]


@pytest.mark.parametrize("payload, message", [
    (b"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'><script/></svg>", "nicht erlaubt"),
    (b"MZ\x90\x00 programm", "Nur SVG"),
    (b"<svg xmlns='http://www.w3.org/2000/svg'><path d='M0 0'/></svg>", "viewBox"),
])
def test_upload_reports_invalid_files_as_400(client, monkeypatch, payload, message):
    async def never(**kw):
        raise AssertionError("darf nicht geschrieben werden")

    monkeypatch.setattr(service, "create_record_central", never)
    monkeypatch.setattr(service, "update_record_central", never)
    res = upload(client, SUPERADMIN, svg=payload)
    assert res.status_code == 400 and message in res.json()["detail"]


def test_upload_requires_both_labels_and_limits_the_size(client, monkeypatch):
    async def never(**kw):
        raise AssertionError("darf nicht geschrieben werden")

    monkeypatch.setattr(service, "create_record_central", never)
    assert upload(client, SUPERADMIN, label_en=" ").status_code == 400
    big = SVG.replace("<path", "<g>" + " " * (files.MAX_SVG_BYTES + 10) + "</g><path")
    assert upload(client, SUPERADMIN, svg=big).status_code == 400
    assert upload(client, SUPERADMIN, svg=png() + b"\x00" * (service.MAX_UPLOAD_BYTES + 5)).status_code == 400


# --- ICON_MODE (Benutzerwahl neben THEME_MODE) -----------------------------------------------------------------------------


def _session(stored=None):
    from app.core.pdvm_central_systemsteuerung import PdvmCentralSystemsteuerung as Gcs

    data = {"u1": {"ICON_MODE": stored}} if stored is not None else {}
    session = types.SimpleNamespace(user_guid="u1", systemsteuerung=types.SimpleNamespace(data=data), stichtag=1.0, saved=0, writes=[])
    session._raw_value = Gcs._raw_value
    return Gcs, session


@pytest.mark.parametrize("stored, expected", [(None, "auto"), ("auto", "auto"), ("light", "light"), ("dark", "dark"), ("sepia", "auto"), ("", "auto")])
def test_icon_mode_defaults_to_auto_and_ignores_unknown_values(stored, expected):
    gcs_class, session = _session(stored)
    assert gcs_class.get_user_icon_mode(session) == expected


def test_icon_preference_is_saved_like_the_theme_mode_and_validated(monkeypatch):
    from app.api import layout as layout_api

    saved = []

    class Systemsteuerung:
        def set_value(self, group, field, value, stichtag):
            saved.append((group, field, value))

    async def save_all_values():
        saved.append("saved")

    session = types.SimpleNamespace(user_guid="u1", systemsteuerung=Systemsteuerung(), stichtag=1.0, save_all_values=save_all_values)
    app = FastAPI()
    app.include_router(layout_api.router, prefix="/api/layout")
    app.dependency_overrides[get_current_user] = lambda: NORMAL_USER
    app.dependency_overrides[layout_api.get_gcs_instance] = lambda: session
    client = TestClient(app, raise_server_exceptions=False)

    assert client.post("/api/layout/preferences/icon", params={"icon_mode": "dark"}).json() == {"success": True, "icon_mode": "dark"}
    assert saved == [("u1", "ICON_MODE", "dark"), "saved"]
    saved.clear()
    assert client.post("/api/layout/preferences/icon", params={"icon_mode": "sepia"}).status_code == 400
    assert client.post("/api/layout/preferences/icon").status_code == 422 and saved == []
