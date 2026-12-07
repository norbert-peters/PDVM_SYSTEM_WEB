"""Hilfe und Tooltips, Phase 1: Blockprüfung, Satzregeln, Auflösung, Rollen, Sichtbarkeit, Gateway und API
(docs/specs/PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Regel 1.27)."""
import asyncio
import copy
import sys
import types
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

from app.api import help as help_api  # noqa: E402
from app.api.gcs import get_gcs_instance  # noqa: E402
from app.core import access_records as ar  # noqa: E402
from app.core import access_service as svc  # noqa: E402
from app.core import help_blocks as blocks  # noqa: E402
from app.core import help_records as rec  # noqa: E402
from app.core import help_service as service  # noqa: E402
from app.core import help_visibility as visibility  # noqa: E402
from app.core.access_errors import AccessDeniedError  # noqa: E402
from app.core.error_handlers import register_error_handlers  # noqa: E402
from app.core.help_blocks import HelpValidationError  # noqa: E402
import seed_access_v1 as seed  # noqa: E402

ME, MANDANT, OTHER_MANDANT = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
CONTROL, MENU, ITEM, FRAME = (str(uuid.uuid4()) for _ in range(4))
STAMP = "2026340.0"


def run(coro):
    return asyncio.run(coro)


# --- Blockprüfung ------------------------------------------------------------------------------------------------------------

def block(kind="p", **fields):
    return {"ID": "b1", "TYPE": kind, "TEXT": "Text", **fields}


def test_valid_blocks_are_normalized_and_all_types_are_accepted():
    ok = [
        {"ID": "a1", "TYPE": "h1", "TEXT": " Titel "}, {"ID": "a2", "TYPE": "h2", "TEXT": "Teil"}, {"ID": "a3", "TYPE": "h3", "TEXT": "Unterteil"},
        {"ID": "a4", "TYPE": "p", "TEXT": "Mit **fett**, *kursiv*, `code` und [Hilfe](help:control/%s)." % CONTROL, "VARIANT": "lead"},
        {"ID": "a5", "TYPE": "p", "TEXT": "Normal", "VARIANT": "normal"},
        {"ID": "a6", "TYPE": "note", "TEXT": "Hinweis", "TITLE": "Zur Info"}, {"ID": "a7", "TYPE": "important", "TEXT": "Wichtig"},
        {"ID": "a8", "TYPE": "warning", "TEXT": "Achtung"}, {"ID": "a9", "TYPE": "tip", "TEXT": "Tipp"},
        {"ID": "b1", "TYPE": "ul", "ITEMS": ["Eins", "Zwei [Link](https://example.org/a)"]}, {"ID": "b2", "TYPE": "ol", "ITEMS": ["Erst"]},
        {"ID": "b3", "TYPE": "image", "REF": str(uuid.uuid4()).upper(), "ALT": "Maske", "CAPTION": "Abbildung", "WIDTH": 50},
        {"ID": "b4", "TYPE": "code", "TEXT": "C:\\Pfad\\<x>"}, {"ID": "b5", "TYPE": "divider"},
    ]
    clean = blocks.validate_blocks(ok)
    assert [b["TYPE"] for b in clean] == [b["TYPE"] for b in ok]
    assert clean[0]["TEXT"] == "Titel" and "VARIANT" not in clean[4]  # normal ist der Standard
    assert clean[11]["REF"] == clean[11]["REF"].lower() and clean[11]["WIDTH"] == 50


@pytest.mark.parametrize("bad", [
    {"ID": "b1", "TYPE": "html", "TEXT": "x"}, {"ID": "B 1", "TYPE": "p", "TEXT": "x"}, {"ID": "b1", "TYPE": "p"},
    {"ID": "b1", "TYPE": "p", "TEXT": "x", "STYLE": "color:red"}, {"ID": "b1", "TYPE": "p", "TEXT": "x", "VARIANT": "huge"},
    {"ID": "b1", "TYPE": "p", "TEXT": "   "}, {"ID": "b1", "TYPE": "p", "TEXT": "a\x00b"}, {"ID": "b1", "TYPE": "p", "TEXT": "x" * 5001},
    {"ID": "b1", "TYPE": "ul", "ITEMS": []}, {"ID": "b1", "TYPE": "ul", "ITEMS": ["x"] * 51},
    {"ID": "b1", "TYPE": "image", "REF": "kein-guid", "ALT": "x"}, {"ID": "b1", "TYPE": "image", "REF": str(uuid.uuid4()), "ALT": "x", "WIDTH": 33},
    {"ID": "b1", "TYPE": "p", "TEXT": "[x](javascript:alert(1))"}, {"ID": "b1", "TYPE": "p", "TEXT": "[x](http://example.org)"},
    {"ID": "b1", "TYPE": "p", "TEXT": "[x](https://a b)"}, {"ID": "b1", "TYPE": "p", "TEXT": "[](https://example.org)"},
    {"ID": "b1", "TYPE": "p", "TEXT": "[x](help:app/kein-guid)"}, {"ID": "b1", "TYPE": "p", "TEXT": "[x](help:unbekannt/%s)" % CONTROL},
])
def test_invalid_blocks_are_rejected(bad):
    with pytest.raises(HelpValidationError):
        blocks.validate_blocks([bad])


def test_block_list_limits_and_duplicate_ids():
    with pytest.raises(HelpValidationError, match="doppelt"):
        blocks.validate_blocks([block(), block()])
    many = [{"ID": f"b{i}", "TYPE": "divider"} for i in range(201)]
    with pytest.raises(HelpValidationError, match="höchstens"):
        blocks.validate_blocks(many)
    with pytest.raises(HelpValidationError):
        blocks.validate_blocks("kein Liste")


def test_content_rules_for_scope_and_tooltips():
    assert blocks.validate_help_content({"TITLE": "T", "BLOCKS": [block()]}, scope="system")["TITLE"] == "T"
    with pytest.raises(HelpValidationError, match="MODE"):
        blocks.validate_help_content({"BLOCKS": []}, scope="mandant")  # Mandantentext braucht replace/append
    assert blocks.validate_help_content({"BLOCKS": [], "MODE": "append"}, scope="mandant")["MODE"] == "append"
    with pytest.raises(HelpValidationError, match="Mandantentexten"):
        blocks.validate_help_content({"BLOCKS": [], "MODE": "append"}, scope="system")
    assert blocks.validate_tooltip_content({"TEXT": " Öffnet die Liste "}) == {"TEXT": "Öffnet die Liste"}
    for bad in ({"TEXT": ""}, {"TEXT": "x" * 201}, {"TEXT": "x", "TITLE": "y"}):
        with pytest.raises(HelpValidationError):
            blocks.validate_tooltip_content(bad)


# --- Satzregeln ----------------------------------------------------------------------------------------------------------------

def new_record(kind="help", target_type="control", target=CONTROL, **groups):
    uid = rec.target_uuid(target_type, target)
    root = rec.root_block("sys_beschreibungen", uid, "x", STAMP, RECORD_TYPE=kind, TARGET_TYPE=target_type, TARGET_UID=target)
    return str(uid), {"ROOT": root, **groups}


def rules(kind, scope, uid, old, new, actor=ME, trusted=False):
    return rec.apply_write_rules(kind=kind, scope=scope, uid=uid, old=old, new=new, actor=actor, trusted=trusted, now="2026341.0")


def draft(text="Hilfe", **extra):
    return {"TITLE": "T", "BLOCKS": [block(TEXT=text)], **extra}


def test_target_uids_are_stable_and_validated():
    assert rec.target_uuid("control", CONTROL) == rec.target_uuid("control", CONTROL.upper())
    assert rec.target_uuid("control", CONTROL) != rec.target_uuid("frame", CONTROL)
    for bad in (("control", "kein-guid"), ("unbekannt", CONTROL)):
        with pytest.raises(HelpValidationError):
            rec.target_uuid(*bad)
    assert rec.kind_of_type("menu_item") == "tooltip" and rec.kind_of_type("dialog") == "help"
    assert rec.new_version(None) == "v1.0.0" and rec.new_version("v1.0.0") == "v1.0.1" and rec.new_version("kaputt") == "v1.0.0"


def test_frame_tab_targets_combine_frame_and_tab_number():
    assert rec.target_uuid("frame_tab", f"{CONTROL}:2") == rec.target_uuid("frame_tab", f"{CONTROL.upper()}:2")
    assert rec.target_uuid("frame_tab", f"{CONTROL}:2") != rec.target_uuid("frame_tab", f"{CONTROL}:3")
    assert rec.target_uuid("frame_tab", f"{CONTROL}:2") != rec.target_uuid("frame", CONTROL)
    assert rec.split_frame_tab(f"{CONTROL.upper()}:12") == (CONTROL.lower(), 12)
    for bad in (CONTROL, f"{CONTROL}:0", f"{CONTROL}:100", f"{CONTROL}:x", f"{CONTROL}:02", "kein-guid:1"):
        with pytest.raises(HelpValidationError):
            rec.target_uuid("frame_tab", bad)
    assert rec.kind_of_type("frame_tab") == "help"


def test_a_session_write_creates_a_draft_and_never_an_approved_text():
    uid, new = new_record(**{"DE-DE": {"DRAFT": draft()}})
    saved = rules("help", "system", uid, None, new)
    assert saved["DE-DE"]["DRAFT"]["STATUS"] == "review" and saved["DE-DE"]["DRAFT"]["UPDATED_BY"] == ME
    assert "STATUS" not in saved["DE-DE"] and "BLOCKS" not in saved["DE-DE"]
    direct = copy.deepcopy(new)
    direct["DE-DE"].update(draft())
    with pytest.raises(HelpValidationError, match="Freigabe"):
        rules("help", "system", uid, None, direct)


def test_approval_promotes_the_draft_and_the_server_sets_the_approval_fields():
    uid, new = new_record(**{"DE-DE": {"DRAFT": draft()}})
    saved = rules("help", "system", uid, None, new)
    promoted = copy.deepcopy(saved)
    promoted["DE-DE"] = {**draft(), "STATUS": "approved", "VERSION": "v9.9.9", "APPROVED_BY": "gefälscht"}
    approved = rules("help", "system", uid, saved, promoted, actor="Freigeber")
    group = approved["DE-DE"]
    assert group["STATUS"] == "approved" and group["VERSION"] == "v1.0.0" and group["APPROVED_BY"] == "Freigeber" and group["APPROVED_AT"] == "2026341.0"
    assert "DRAFT" not in group
    # zweite Freigabe: Patch-Version steigt; unveränderte Freigabefelder lassen sich nicht fälschen
    again = rules("help", "system", uid, approved, {**approved, "DE-DE": {**approved["DE-DE"], "DRAFT": draft("neu")}})
    promoted2 = copy.deepcopy(again)
    promoted2["DE-DE"] = {**draft("neu"), "STATUS": "approved"}
    assert rules("help", "system", uid, again, promoted2)["DE-DE"]["VERSION"] == "v1.0.1"
    tampered = copy.deepcopy(approved)
    tampered["DE-DE"].update({"VERSION": "v7.0.0", "APPROVED_BY": "x"})
    kept = rules("help", "system", uid, approved, tampered)["DE-DE"]
    assert kept["VERSION"] == "v1.0.0" and kept["APPROVED_BY"] == "Freigeber"
    changed = copy.deepcopy(approved)
    changed["DE-DE"]["BLOCKS"] = [block(TEXT="anders")]
    with pytest.raises(HelpValidationError, match="Freigabe"):
        rules("help", "system", uid, approved, changed)
    removed = {k: v for k, v in approved.items() if k != "DE-DE"}
    with pytest.raises(HelpValidationError, match="entfernt"):
        rules("help", "system", uid, approved, removed)


def test_an_unchanged_draft_keeps_its_stamp_and_a_changed_one_gets_a_new_one():
    uid, new = new_record(**{"DE-DE": {"DRAFT": draft()}})
    first = rules("help", "system", uid, None, new, actor="A")
    same = rules("help", "system", uid, first, first, actor="B")
    assert same["DE-DE"]["DRAFT"]["UPDATED_BY"] == "A"
    edited = copy.deepcopy(first)
    edited["DE-DE"]["DRAFT"]["BLOCKS"] = [block(TEXT="geändert")]
    assert rules("help", "system", uid, first, edited, actor="B")["DE-DE"]["DRAFT"]["UPDATED_BY"] == "B"


def test_structure_rules_languages_mode_and_uid():
    uid, new = new_record(**{"IT-IT": {"DRAFT": draft()}})
    with pytest.raises(HelpValidationError, match="Sprache"):
        rules("help", "system", uid, None, new)
    uid, new = new_record(**{"DE-DE": {"DRAFT": draft()}})
    with pytest.raises(HelpValidationError, match="MODE"):
        rules("help", "mandant", uid, None, new)  # Mandantentext ohne replace/append
    with pytest.raises(HelpValidationError, match="UID"):
        rules("help", "system", str(uuid.uuid4()), None, new)
    uid_t, tip = new_record("tooltip", "menu_item", ITEM, **{"DE-DE": {"DRAFT": {"TEXT": "Öffnet"}}})
    assert rules("tooltip", "system", uid_t, None, tip)["DE-DE"]["DRAFT"]["TEXT"] == "Öffnet"
    wrong_type = copy.deepcopy(tip)
    wrong_type["ROOT"]["RECORD_TYPE"] = "help"
    with pytest.raises(HelpValidationError, match="RECORD_TYPE"):
        rules("tooltip", "system", uid_t, None, wrong_type)


def test_seeds_without_a_session_are_checked_but_may_carry_approval_fields_and_reserved_rows_pass():
    uid, new = new_record(**{"DE-DE": {**draft(), "STATUS": "approved", "VERSION": "v1.0.0", "APPROVED_BY": "system", "APPROVED_AT": STAMP}})
    assert rules("help", "system", uid, None, new, trusted=True)["DE-DE"]["APPROVED_BY"] == "system"
    broken = copy.deepcopy(new)
    broken["DE-DE"]["BLOCKS"] = [{"ID": "x", "TYPE": "script", "TEXT": "<script>"}]
    with pytest.raises(HelpValidationError):
        rules("help", "system", uid, None, broken, trusted=True)
    assert rules("help", "system", "66666666-6666-6666-6666-666666666666", None, {"TEMPLATES": {}}) == {"TEMPLATES": {}}


def approved_record(kind="help", scope="system", target_type="control", target=CONTROL, lang="DE-DE", content=None, **extra):
    uid, base = new_record(kind, target_type, target)
    group = {**(content if content is not None else draft()), "STATUS": "approved", "VERSION": "v1.0.0", "APPROVED_BY": "x", "APPROVED_AT": STAMP, **extra}
    base[lang] = group
    return base


def test_compose_shows_only_approved_texts_to_normal_users_and_drafts_to_editors():
    system = approved_record(content=draft("freigegeben"))
    system["DE-DE"]["DRAFT"] = {**draft("Entwurf"), "STATUS": "review"}
    plain = rec.compose_help(system, None, "DE-DE", see_system_draft=False, see_mandant_draft=False)
    assert plain["sections"][0]["blocks"][0]["TEXT"] == "freigegeben" and plain["draft"] is False and plain["source"] == "system"
    editor = rec.compose_help(system, None, "DE-DE", see_system_draft=True, see_mandant_draft=False)
    assert editor["sections"][0]["blocks"][0]["TEXT"] == "Entwurf" and editor["draft"] is True
    only_draft = {"DE-DE": {"DRAFT": draft()}}
    assert rec.compose_help(only_draft, None, "DE-DE", see_system_draft=False, see_mandant_draft=False)["exists"] is False
    assert rec.compose_help(only_draft, None, "DE-DE", see_system_draft=True, see_mandant_draft=False)["exists"] is True


def test_compose_replaces_or_appends_the_mandant_text_and_falls_back_to_german():
    system = approved_record(content=draft("System"))
    replace = approved_record(content=draft("Mandant", MODE="replace"))
    append = approved_record(content=draft("Zusatz", MODE="append"))
    out = rec.compose_help(system, replace, "DE-DE", see_system_draft=False, see_mandant_draft=False)
    assert out["source"] == "mandant" and [s["blocks"][0]["TEXT"] for s in out["sections"]] == ["Mandant"]
    out = rec.compose_help(system, append, "DE-DE", see_system_draft=False, see_mandant_draft=False)
    assert out["source"] == "both" and [(s["source"], s["blocks"][0]["TEXT"]) for s in out["sections"]] == [("system", "System"), ("mandant", "Zusatz")]
    assert out["title"] == "T"
    english = rec.compose_help(system, None, "EN-US", see_system_draft=False, see_mandant_draft=False)
    assert english["fallback"] is True and english["language"] == "DE-DE"
    assert rec.compose_help(None, None, "EN-US", see_system_draft=True, see_mandant_draft=True) == {
        "exists": False, "language": "EN-US", "fallback": False, "title": "", "sections": [], "source": "none", "draft": False}


def test_compose_tooltip_prefers_the_mandant_and_falls_back_to_german():
    system = approved_record("tooltip", "system", "menu_item", ITEM, content={"TEXT": "System"})
    system["EN-US"] = {"TEXT": "System EN", "STATUS": "approved"}
    mandant = approved_record("tooltip", "mandant", "menu_item", ITEM, content={"TEXT": "Mandant"})
    args = {"see_system_draft": False, "see_mandant_draft": False}
    assert rec.compose_tooltip(system, mandant, "DE-DE", **args) == "Mandant"
    assert rec.compose_tooltip(system, mandant, "EN-US", **args) == "System EN"  # Mandant hat kein Englisch
    assert rec.compose_tooltip(system, None, "EN-US", **args) == "System EN"
    assert rec.compose_tooltip(None, None, "DE-DE", **args) is None


# --- Dienst mit Speicher im Arbeitsspeicher ---------------------------------------------------------------------------------------

def catalog() -> svc.Catalog:
    records = seed.build_records(STAMP)
    roles = {d["ROOT"]["KEY"]: {"scope": d["ROOT"]["SCOPE"], "implies": d["ROOT"]["IMPLIES"], "delegable_by": d["ROOT"]["DELEGABLE_BY"],
                                "rights": d["RIGHTS"]} for _, _, d in records[ar.ROLES_TABLE]}
    rights = {d["ROOT"]["KEY"]: {"kind": d["ROOT"]["KIND"], "tables": d["ROOT"]["TABLES"]} for _, _, d in records[ar.RIGHTS_TABLE]}
    return svc.Catalog(roles, rights)


def session(*, system=(), mandant_roles=(), mode="audit", mandant=MANDANT, roles_data=()):
    rights_row = ar.build_user_rights(ME, mandant, "me", mandant_roles, [], STAMP) if mandant_roles else None
    snap = svc.compose(user=ME, mandant=mandant, legacy_roles=list(system), rights_row=rights_row, profiles=[], catalog=catalog(), mode=mode)
    return types.SimpleNamespace(access=snap, user_guid=ME, mandant_guid=mandant, _system_pool=None, _mandant_pool=None,
                                 benutzer=types.SimpleNamespace(data={"PERMISSIONS": {"ROLES": list(system)}}))


class Store:
    def __init__(self):
        self.rows = {}  # (Tabelle, uid) -> Zeile
        self.sources = {}  # (Tabelle, uid) -> daten (Quellsätze der Ziele)
        self.table_queries = {}  # Tabelle -> Anzahl gebündelter Abfragen (get_all)


@pytest.fixture
def store(monkeypatch):
    st = Store()

    class FakeDb:
        def __init__(self, table, **kw):
            self.table = table

        async def get_by_uid(self, uid, **kw):
            row = st.rows.get((self.table, str(uid)))
            if row is not None:
                return copy.deepcopy(row)
            source = st.sources.get((self.table, str(uid)))
            return {"uid": uid, "daten": copy.deepcopy(source), "gilt_bis": None} if source is not None else None

        async def get_all(self, where="", params=(), **kw):
            st.table_queries[self.table] = st.table_queries.get(self.table, 0) + 1
            wanted = {str(u) for u in params[0]}
            return [copy.deepcopy(r) for (t, u), r in st.rows.items() if t == self.table and u in wanted and not service._is_ended(r)]

    async def store_row(table, uid, daten, name, gcs, creating):
        daten = await service.guard_write(table=table, uid=uid, new_daten=daten, gcs=gcs)  # wie der Gateway
        ended = None
        gilt = (daten.get("ROOT") or {}).get("SELF_GILT_BIS")
        if gilt and not str(gilt).startswith("9999"):
            ended = datetime.now() - timedelta(seconds=1)
        st.rows[(table, str(uid))] = {"uid": uuid.UUID(str(uid)), "daten": copy.deepcopy(daten), "name": name, "gilt_bis": ended}

    async def create(*, table_name, uid, daten, name="", gcs=None, **kw):
        await store_row(table_name, uid, daten, name, gcs, True)

    async def update(*, table_name, uid, daten, name=None, gcs=None, **kw):
        await store_row(table_name, uid, daten, name, gcs, False)

    monkeypatch.setattr(service, "PdvmDatabase", FakeDb)
    monkeypatch.setattr(visibility, "PdvmDatabase", FakeDb)
    monkeypatch.setattr(service, "create_record_central", create)
    monkeypatch.setattr(service, "update_record_central", update)
    st.sources[("sys_control_dict", CONTROL)] = {"CONTROL": {"TABLE": "tst_persondaten", "TYPE": "string"}}
    st.sources[("sys_control_dict", FRAME)] = {"CONTROL": {"TABLE": "tst_persondaten", "TYPE": "action"}}
    st.sources[("sys_menudaten", MENU)] = {"MENU": {ITEM: {"label": "x", "roles": ["admin"]}}}
    service.invalidate_help_cache()
    yield st
    service.invalidate_help_cache()


EDITOR = dict(system=["sys_hilfe"])
BLOCKS = [{"ID": "b1", "TYPE": "p", "TEXT": "Hier steht die Anmelde-Adresse."}]


def save(gcs, scope="system", target_type="control", target=CONTROL, text="Anmelde-Adresse", lang="DE-DE", mode=None):
    content = {"TITLE": "E-Mail", "BLOCKS": [{"ID": "b1", "TYPE": "p", "TEXT": text}]}
    if mode:
        content["MODE"] = mode
    run(service.save_draft(gcs, scope, target_type, target, {lang: content}))


def approve(gcs, scope="system", kind="help", target_type="control", target=CONTROL, langs=("DE-DE",)):
    run(service.approve(gcs, scope, kind, target_type, target, list(langs)))


def resolve(gcs, target_type="control", target=CONTROL, language="DE-DE", **kw):
    return run(service.resolve_help(gcs, target_type, target, language, **kw))


def test_draft_then_approval_makes_the_text_visible_to_everybody(store):
    editor, user = session(**EDITOR), session()
    save(editor)
    assert resolve(editor)["draft"] is True and resolve(editor)["sections"][0]["blocks"][0]["TEXT"] == "Anmelde-Adresse"
    assert resolve(user)["exists"] is False  # nur ein Entwurf
    row = store.rows[("sys_beschreibungen", str(rec.target_uuid("control", CONTROL)))]["daten"]
    assert row["DE-DE"]["DRAFT"]["STATUS"] == "review" and "BLOCKS" not in row["DE-DE"]
    approve(editor)
    seen = resolve(user)
    assert seen["exists"] and seen["title"] == "E-Mail" and seen["draft"] is False and seen["can_edit"] == {"system": False, "mandant": False}
    row = store.rows[("sys_beschreibungen", str(rec.target_uuid("control", CONTROL)))]["daten"]["DE-DE"]
    assert row["STATUS"] == "approved" and row["VERSION"] == "v1.0.0" and row["APPROVED_BY"] == ME and "DRAFT" not in row
    save(editor, text="zweite Fassung")
    assert resolve(user)["sections"][0]["blocks"][0]["TEXT"] == "Anmelde-Adresse"  # freigegebene Fassung bleibt sichtbar
    assert resolve(editor)["sections"][0]["blocks"][0]["TEXT"] == "zweite Fassung"
    approve(editor)
    assert store.rows[("sys_beschreibungen", str(rec.target_uuid("control", CONTROL)))]["daten"]["DE-DE"]["VERSION"] == "v1.0.1"


def test_roles_decide_who_may_write_which_scope(store):
    plain, sys_editor, man_editor = session(), session(**EDITOR), session(mandant_roles=["man_hilfe"])
    with pytest.raises(AccessDeniedError):
        save(plain)
    with pytest.raises(AccessDeniedError):
        save(man_editor)  # man_hilfe darf keine Systemtexte
    with pytest.raises(AccessDeniedError):
        save(sys_editor, scope="mandant", mode="append")  # sys_hilfe darf keine Mandantentexte
    save(man_editor, scope="mandant", mode="append")
    with pytest.raises(AccessDeniedError):
        approve(plain)
    with pytest.raises(AccessDeniedError):
        run(service.load_edit(plain, "control", CONTROL))
    superadmin = session(system=["superadmin"])
    save(superadmin)
    save(superadmin, scope="mandant", mode="replace")


def test_the_gateway_guard_rejects_a_direct_write_of_an_approved_text(store):
    editor = session(**EDITOR)
    uid, base = new_record(**{"DE-DE": draft()})
    with pytest.raises(HelpValidationError, match="Freigabe"):
        run(service.guard_write(table="sys_beschreibungen", uid=uid, new_daten=base, gcs=editor))
    with pytest.raises(AccessDeniedError):
        run(service.guard_write(table="sys_beschreibungen", uid=uid, new_daten=base, gcs=session()))
    assert run(service.guard_write(table="sys_beschreibungen", uid=uid, new_daten={"ROOT": base["ROOT"], "DE-DE": {**draft(), "STATUS": "approved"}}, gcs=None))
    with pytest.raises(AccessDeniedError):
        run(service.guard_delete(gcs=session(), table="msy_beschreibungen"))
    run(service.guard_delete(gcs=session(mandant_roles=["man_hilfe"]), table="msy_beschreibungen"))
    run(service.guard_delete(gcs=None, table="sys_beschreibungen"))


def test_mandant_text_replaces_or_appends_and_can_be_reset_and_recreated(store):
    sys_editor, man_editor, user = session(**EDITOR), session(mandant_roles=["man_hilfe"]), session(mandant_roles=["user"])
    save(sys_editor, text="Systemtext")
    approve(sys_editor)
    save(man_editor, scope="mandant", text="Zusatz", mode="append")
    assert resolve(user)["source"] == "system"  # Entwurf des Mandanten ist für Benutzer unsichtbar
    approve(man_editor, scope="mandant")
    both = resolve(user)
    assert both["source"] == "both" and [s["blocks"][0]["TEXT"] for s in both["sections"]] == ["Systemtext", "Zusatz"]
    save(man_editor, scope="mandant", text="Ersatz", mode="replace")
    approve(man_editor, scope="mandant")
    assert resolve(user)["source"] == "mandant" and resolve(user)["sections"][0]["blocks"][0]["TEXT"] == "Ersatz"
    assert run(service.reset_mandant(man_editor, "control", CONTROL)) is True
    assert resolve(user)["source"] == "system"  # Standard gilt wieder
    assert run(service.reset_mandant(man_editor, "control", CONTROL)) is False
    save(man_editor, scope="mandant", text="Neu", mode="append")  # wieder anlegen (beendeter Satz wird neu belebt)
    approve(man_editor, scope="mandant")
    assert resolve(user)["source"] == "both"


def test_visibility_follows_the_table_rights_and_managers_see_everything(store):
    snap_enforce = session(mandant_roles=["user"], mode="enforce")
    with pytest.raises(service.HelpNotFound):
        resolve(snap_enforce)  # tst_persondaten ohne Recht (E3) im Modus enforce
    assert resolve(session(mandant_roles=["user"], mode="audit"))["exists"] is False  # audit blendet nichts aus
    editor = session(system=["sys_hilfe"], mode="enforce")
    assert resolve(editor)["exists"] is False  # Rolleninhaber sehen das Ziel (noch ohne Text)
    with pytest.raises(service.HelpNotFound):
        resolve(session(mandant_roles=["user"]), "control", str(uuid.uuid4()))  # unbekanntes Ziel
    assert resolve(session(mandant_roles=["user"]), "chapter", str(uuid.uuid4()))["exists"] is False  # Kapitel sind frei


def test_target_must_exist_before_text_is_saved(store):
    editor = session(**EDITOR)
    with pytest.raises(service.HelpNotFound):
        save(editor, target=str(uuid.uuid4()))
    with pytest.raises(HelpValidationError):
        run(service.save_draft(editor, "system", "menu_item", ITEM, {"DE-DE": {"TITLE": "", "BLOCKS": []}}))  # Tooltip-Ziel ohne Hilfe
    run(service.save_draft(editor, "system", "chapter", str(uuid.uuid4()), {"DE-DE": {"TITLE": "Einführung", "BLOCKS": BLOCKS}}, root_extra={"SORT": 10, "PARENT": ""}))


def test_tooltips_are_saved_approved_and_resolved_in_one_batch(store):
    editor, admin, plain = session(**EDITOR), session(mandant_roles=["admin"]), session(mandant_roles=["user"])
    run(service.save_tooltips(editor, "system", "menu_item", ITEM, {"DE-DE": "Öffnet die Liste", "EN-US": "Opens the list"}, approve_now=True, context=MENU))
    run(service.save_tooltips(editor, "system", "action", FRAME, {"DE-DE": "Sperrt das Konto"}, approve_now=True))
    store.sources[("sys_control_dict", FRAME)] = {"CONTROL": {"TABLE": "tst_persondaten", "TYPE": "action"}}
    targets = [("menu_item", ITEM, MENU), ("action", FRAME, None)]
    assert run(service.resolve_tooltips(admin, targets, "EN-US")) == {f"menu_item:{ITEM}": "Opens the list", f"action:{FRAME}": "Sperrt das Konto"}
    assert f"menu_item:{ITEM}" not in run(service.resolve_tooltips(plain, targets, "DE-DE"))  # Eintrag nur für Rolle admin
    assert run(service.resolve_tooltips(admin, [("menu_item", ITEM, None)], "DE-DE")) == {}  # ohne Menü-UID nicht prüfbar
    with pytest.raises(HelpValidationError):
        run(service.resolve_tooltips(admin, [("control", CONTROL, None)], "DE-DE"))
    with pytest.raises(HelpValidationError):
        run(service.resolve_tooltips(admin, [("menu_item", str(uuid.uuid4()), MENU)] * 201, "DE-DE"))
    with pytest.raises(HelpValidationError):
        run(service.save_tooltips(editor, "system", "menu_item", ITEM, {"DE-DE": "x" * 201}, context=MENU))
    draft_only = session(**EDITOR)
    run(service.save_tooltips(draft_only, "system", "menu_item", ITEM, {"DE-DE": "Nur Entwurf"}, context=MENU))
    assert run(service.resolve_tooltips(admin, targets, "DE-DE"))[f"menu_item:{ITEM}"] == "Öffnet die Liste"
    assert run(service.resolve_tooltips(editor, targets, "DE-DE"))[f"menu_item:{ITEM}"] == "Nur Entwurf"


def test_the_cache_serves_repeated_reads_and_every_write_clears_it(store):
    editor = session(**EDITOR)
    save(editor)
    approve(editor)
    user = session()
    resolve(user)
    cold = dict(store.table_queries)
    assert cold.get("sys_beschreibungen") == 1 and cold.get("msy_beschreibungen") == 1  # je Ebene ein gebündelter Zugriff
    resolve(user)
    resolve(user)
    assert store.table_queries == cold  # warm: keine weiteren Abfragen der Hilfetabellen
    save(editor, text="neu")
    approve(editor)
    assert resolve(user)["sections"][0]["blocks"][0]["TEXT"] == "neu"  # der Schreibzugriff hat den Cache geleert
    assert store.table_queries["sys_beschreibungen"] > cold["sys_beschreibungen"]


def test_each_mandant_has_its_own_cache_entries(store):
    key = lambda gcs: service._scope_key(gcs, "mandant")  # noqa: E731
    assert key(session(mandant=MANDANT)) != key(session(mandant=OTHER_MANDANT))
    assert service._scope_key(session(mandant=MANDANT), "system") == service._scope_key(session(mandant=OTHER_MANDANT), "system") == ""


# --- API ------------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def client(store):
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(help_api.router, prefix="/api/help")
    current = {"gcs": session(**EDITOR)}
    app.dependency_overrides[get_gcs_instance] = lambda: current["gcs"]
    test_client = TestClient(app)
    test_client.current = current
    return test_client


def test_api_roundtrip_with_error_codes(client):
    body = {"languages": {"DE-DE": {"title": "E-Mail", "blocks": BLOCKS}}}
    assert client.put(f"/api/help/system/control/{CONTROL}", json=body).json() == {"status": "ok"}
    assert client.post(f"/api/help/system/control/{CONTROL}/approve", json={"languages": ["DE-DE"]}).status_code == 200
    got = client.get(f"/api/help/control/{CONTROL}?language=en")
    assert got.status_code == 200 and got.json()["fallback"] is True and got.headers["etag"] and got.headers["cache-control"] == "private, no-cache"
    edit = client.get(f"/api/help/control/{CONTROL}/edit").json()
    assert edit["system"]["languages"]["DE-DE"]["STATUS"] == "approved" and edit["languages"] == ["DE-DE", "EN-US"]
    bad = {"languages": {"DE-DE": {"title": "x", "blocks": [{"ID": "b1", "TYPE": "script", "TEXT": "x"}]}}}
    assert client.put(f"/api/help/system/control/{CONTROL}", json=bad).status_code == 400
    assert client.put(f"/api/help/system/control/{uuid.uuid4()}", json=body).status_code == 404
    assert client.post(f"/api/help/system/control/{CONTROL}/approve", json={"languages": ["EN-US"]}).status_code == 400  # kein Entwurf
    client.current["gcs"] = session()
    assert client.put(f"/api/help/system/control/{CONTROL}", json=body).status_code == 403
    assert client.get(f"/api/help/control/{CONTROL}/edit").status_code == 403
    assert client.get(f"/api/help/control/{CONTROL}").status_code == 200
    assert client.get("/api/help/control/kein-guid").status_code == 400
    assert client.get(f"/api/help/menu_item/{ITEM}").status_code == 400  # Tooltip-Ziel hat keine Hilfe


def test_api_tooltips_and_reset(client):
    body = {"texts": {"DE-DE": "Öffnet die Liste"}, "approve": True, "context": MENU}
    assert client.put(f"/api/help/tooltip/system/menu_item/{ITEM}", json=body).status_code == 200
    out = client.get(f"/api/help/tooltips?targets=menu_item:{ITEM}:{MENU}&language=de").json()
    assert out == {"tooltips": {f"menu_item:{ITEM}": "Öffnet die Liste"}}
    assert client.get("/api/help/tooltips?targets=falsch").status_code == 400
    assert client.delete(f"/api/help/mandant/control/{CONTROL}").status_code == 403  # sys_hilfe hat kein man_hilfe
    client.current["gcs"] = session(mandant_roles=["man_hilfe"])
    assert client.delete(f"/api/help/mandant/control/{CONTROL}").json() == {"status": "ok", "removed": False}
