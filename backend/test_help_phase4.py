"""Hilfe Phase 4: Tooltips (Menüs, Aktionen, Migration). Spezifikation PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitte 4.2, 10 und 13."""
import sys
import types
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

from app.api import menu  # noqa: E402
from app.core import dialog_frame_helpers as helpers  # noqa: E402
from app.core import frame_runtime_service as frames  # noqa: E402
from app.core import help_service as service  # noqa: E402
from app.core import help_visibility as visibility  # noqa: E402
import migrate_tooltips_phase4_v1 as migration  # noqa: E402
from test_help_phase1 import EDITOR, FRAME, ITEM, MENU, run, session, store  # noqa: E402,F401  (Fixtures und Hilfsfunktionen)

TEMPLATE_MENU, TEMPLATE_ITEM = str(uuid.uuid4()), str(uuid.uuid4())


def save_menu_tooltip(gcs, item, menu_uid, de, en=None):
    texts = {"DE-DE": de, **({"EN-US": en} if en else {})}
    run(service.save_tooltips(gcs, "system", "menu_item", item, texts, approve_now=True, context=menu_uid))


def menu_groups():
    return (
        {ITEM: {"type": "BUTTON", "label": "Liste", "tooltip": "alter Text im Datensatz"}, "kein-guid": {"type": "BUTTON", "label": "Frei"}},
        {str(uuid.uuid4()): {"type": "BUTTON", "label": "Klon", "tooltip_ref": {"uid": TEMPLATE_ITEM, "menu": TEMPLATE_MENU}}},
    )


# --- Sichtbarkeit von Menüeinträgen -----------------------------------------------------------------------------------------------

def test_menu_items_are_found_in_every_group_of_the_menu_record():
    record = {"ROOT": {}, "GRUND": {"a": {"label": "A"}}, "TEMPLATE": {"b": {"label": "B"}}, "VERTIKAL": "kein dict"}
    assert visibility.menu_item_of(record, "a") == {"label": "A"} and visibility.menu_item_of(record, "b") == {"label": "B"}
    assert visibility.menu_item_of(record, "ROOT") == {} and visibility.menu_item_of(None, "a") == {}


def test_menu_item_tooltips_respect_the_roles_of_the_item_in_a_real_menu_layout(store):
    store.sources[("sys_menudaten", MENU)] = {"ROOT": {}, "GRUND": {ITEM: {"label": "x", "roles": ["admin"]}}}
    editor, admin, plain = session(**EDITOR), session(mandant_roles=["admin"]), session(mandant_roles=["user"])
    save_menu_tooltip(editor, ITEM, MENU, "Öffnet die Liste")
    targets = [("menu_item", ITEM, MENU)]
    assert run(service.resolve_tooltips(admin, targets, "DE-DE")) == {f"menu_item:{ITEM}": "Öffnet die Liste"}
    assert run(service.resolve_tooltips(plain, targets, "DE-DE")) == {}


# --- Menüantworten -------------------------------------------------------------------------------------------------------------------

def test_menu_responses_carry_the_resolved_tooltip_and_drop_the_legacy_field(store):
    editor, admin = session(**EDITOR), session(mandant_roles=["admin"])
    save_menu_tooltip(editor, ITEM, MENU, "Öffnet die Liste", "Opens the list")
    save_menu_tooltip(editor, TEMPLATE_ITEM, TEMPLATE_MENU, "Aus der Vorlage")
    plain_group, clone_group = menu_groups()
    run(menu.attach_tooltips(admin, MENU, "EN-US", plain_group, clone_group))
    assert plain_group[ITEM]["tooltip"] == "Opens the list"
    assert plain_group["kein-guid"]["tooltip"] is None  # ohne UID-Schlüssel kein Tooltip
    clone = next(iter(clone_group.values()))
    assert clone["tooltip"] == "Aus der Vorlage" and "tooltip_ref" not in clone  # der Klon trägt den Tooltip seiner Vorlage
    plain_group, clone_group = menu_groups()
    run(menu.attach_tooltips(admin, MENU, "DE-DE", plain_group, clone_group))
    assert plain_group[ITEM]["tooltip"] == "Öffnet die Liste"


def test_a_mandant_tooltip_replaces_the_system_text_in_the_menu(store):
    editor = session(system=["sys_hilfe"], mandant_roles=["man_hilfe"])
    admin = session(mandant_roles=["admin"])
    save_menu_tooltip(editor, ITEM, MENU, "Systemtext")
    run(service.save_tooltips(editor, "mandant", "menu_item", ITEM, {"DE-DE": "Mandantentext"}, approve_now=True, context=MENU))
    group, _ = menu_groups()
    run(menu.attach_tooltips(admin, MENU, "DE-DE", group))
    assert group[ITEM]["tooltip"] == "Mandantentext"
    run(service.reset_mandant(editor, "menu_item", ITEM))
    group, _ = menu_groups()
    run(menu.attach_tooltips(admin, MENU, "DE-DE", group))
    assert group[ITEM]["tooltip"] == "Systemtext"


def test_a_menu_without_tooltip_records_has_none_and_a_failure_does_not_break_it(store, monkeypatch):
    admin = session(mandant_roles=["admin"])
    group, clones = menu_groups()
    run(menu.attach_tooltips(admin, MENU, "DE-DE", group, clones))
    assert group[ITEM]["tooltip"] is None  # der alte Text im Datensatz gilt nicht mehr

    async def broken(*args, **kwargs):
        raise RuntimeError("Datenbank weg")

    monkeypatch.setattr(service, "resolve_tooltips", broken)
    group, _ = menu_groups()
    run(menu.attach_tooltips(admin, MENU, "DE-DE", group))
    assert group[ITEM]["tooltip"] is None


def test_template_clones_remember_their_origin():
    template = {TEMPLATE_ITEM: {"type": "BUTTON", "label": "T", "parent_guid": None, "sort_order": 10}}
    cloned = menu._clone_template_items(template, {"parent_guid": None, "sort_order": 5})
    (new_uid, clone), = cloned.items()
    assert new_uid != TEMPLATE_ITEM and clone["tooltip_ref"] == {"uid": TEMPLATE_ITEM}


# --- Aktionen im Frame ------------------------------------------------------------------------------------------------------------

def frame_payload(action_uid):
    def field(kind, uid):
        return {"type": kind, "control_uid": uid, "tooltip": None}

    return {"fields": [field("action", action_uid), field("string", str(uuid.uuid4())), field("action", None)]}


def test_action_fields_get_their_tooltip_and_inputs_never_do(store):
    editor, admin = session(**EDITOR), session(mandant_roles=["admin"])
    run(service.save_tooltips(editor, "system", "action", FRAME, {"DE-DE": "Sperrt das Konto", "EN-US": "Locks the account"}, approve_now=True))
    store.sources[("sys_control_dict", FRAME)] = {"CONTROL": {"TABLE": "tst_persondaten", "TYPE": "action"}}
    payload = frame_payload(FRAME)
    run(frames.attach_action_tooltips(admin, payload, "EN-US"))
    assert [f["tooltip"] for f in payload["fields"]] == ["Locks the account", None, None]
    payload = frame_payload(FRAME)
    run(frames.attach_action_tooltips(None, payload, "DE-DE"))  # ohne Sitzung (Masken vor der Mandantenwahl) kein Tooltip
    assert all(f["tooltip"] is None for f in payload["fields"])


def test_runtime_fields_do_not_deliver_input_tooltips():
    field = frames._build_field("k", {"type": "string", "feld": "X", "label": "X", "tooltip": "alter Text"})
    assert field["tooltip"] is None


def test_dialog_frames_drop_the_legacy_field_tooltips():
    daten = {"ROOT": {}, "FIELDS": {"a": {"label": "A", "tooltip": "x", "TOOLTIP": "y", "help_text": "z", "TOOLTIP_REF": {}}, "b": "kein dict"}}
    clean = helpers.without_field_tooltips(daten)
    assert clean["FIELDS"] == {"a": {"label": "A"}, "b": "kein dict"} and "tooltip" in daten["FIELDS"]["a"]  # Original bleibt unverändert


# --- Migration ----------------------------------------------------------------------------------------------------------------------

def test_the_migration_moves_menu_and_action_tooltips_into_approved_records():
    daten = {
        "ROOT": {"NAME": "m"},
        "GRUND": {ITEM: {"label": "A", "tooltip": " Öffnet A "}, "x": {"label": "B", "tooltip": None}, "y": {"label": "C"}},
        "TEMPLATE": {TEMPLATE_ITEM: {"label": "T", "tooltip": "Vorlage"}},
    }
    new, found = migration.menu_changes(MENU, daten)
    assert found == [(ITEM, MENU, "Öffnet A"), (TEMPLATE_ITEM, MENU, "Vorlage")]
    assert all("tooltip" not in item for group in ("GRUND", "TEMPLATE") for item in new[group].values())
    assert daten["GRUND"][ITEM]["tooltip"] == " Öffnet A "  # Original bleibt unverändert
    assert migration.menu_changes(MENU, new) == (None, [])  # idempotent

    new_control, text = migration.control_changes({"CONTROL": {"TYPE": "action", "TOOLTIP": "Sperrt", "LABEL": "L"}})
    assert text == "Sperrt" and new_control == {"CONTROL": {"TYPE": "action", "LABEL": "L"}}
    assert migration.control_changes({"CONTROL": {"TYPE": "string", "TOOLTIP": "bleibt"}}) == (None, None)

    uid, record = migration.tooltip_record("menu_item", ITEM, MENU, "Öffnet A", "2026340.0")
    assert str(uid) == record["ROOT"]["SELF_GUID"] and record["ROOT"]["CONTEXT_UID"] == MENU
    assert record["DE-DE"]["STATUS"] == "approved" and record["DE-DE"]["VERSION"] == "v1.0.0"
    result = service.help_records.apply_write_rules(kind="tooltip", scope="system", uid=uid, old=None, new=record, actor=None, trusted=True)
    assert result["DE-DE"]["TEXT"] == "Öffnet A"  # der Gateway-Guard nimmt den Satz an
