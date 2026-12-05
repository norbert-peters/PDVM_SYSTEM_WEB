"""Berechtigungskonzept Phase 3: Tabellenpruefung (E3), Menuerechte (E2), Modus audit/enforce (docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md)."""
import ast
import asyncio
import sys
import types
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

from app.api import menu  # noqa: E402
from app.core import access_records as ar  # noqa: E402
from app.core import access_service as svc  # noqa: E402
from app.core import dialog_service, frame_action_service as actions, frame_runtime_service as frames  # noqa: E402
from app.core.access_errors import AccessDeniedError  # noqa: E402
from app.core.pdvm_datenbank import PdvmDatabase  # noqa: E402
import assign_menu_rights_v1 as assign  # noqa: E402
import set_access_mode_v1 as setmode  # noqa: E402
from test_access_phase1 import ME, MANDANT, STAMP, catalog, gcs_with, snapshot  # noqa: E402

APP_DIR = Path(__file__).resolve().parent / "app"


def profile(*grants):
    return {"ROOT": {"SELF_GUID": str(uuid.uuid4())}, "GRANTS": {f"g{i}": {"RIGHT": r, "LEVEL": lv} for i, (r, lv) in enumerate(grants)}}


@pytest.fixture(autouse=True)
def _clean_audit():
    svc.clear_audit()
    yield
    svc.clear_audit()


# --- Entscheidung -----------------------------------------------------------------------------------------------------

def test_a_table_needs_the_right_it_hangs_on_and_the_level():
    s = snapshot("user", profiles=[profile(("personal.stamm", "r"))])
    assert svc.table_decision(s, "tst_persondaten", "r") == (True, "personal.stamm", "")
    assert svc.table_decision(s, "tst_persondaten", "w") == (False, "personal.stamm", "level")
    assert svc.table_decision(s, "TST_PERSONDATEN", "r")[0]  # Schreibweise egal
    assert svc.table_decision(s, "tst_finanzdaten", "r") == (False, "personal.finanzen", "level")
    assert [svc.table_level(s, t) for t in ("tst_persondaten", "tst_finanzdaten", "unbekannt_x")] == ["r", "", ""]
    w = snapshot("user", profiles=[profile(("personal.stamm", "w"))])
    assert svc.table_level(w, "tst_persondaten") == "w"


def test_a_table_without_a_right_is_locked_except_for_superadmin():
    s = snapshot("user")
    assert svc.table_decision(s, "irgendeine_tabelle", "r") == (False, "", "unmapped")
    sup = snapshot(system=["superadmin"])
    assert sup.unrestricted and svc.table_decision(sup, "irgendeine_tabelle", "w")[0]


def test_roles_bring_their_implicit_table_rights():
    admin = snapshot("admin")
    assert svc.table_decision(admin, "asy_rechte", "w")[0] and svc.table_decision(admin, "msy_security", "w")[0]
    assert not svc.table_decision(admin, "sys_menudaten", "r")[0]  # nur `develop`
    assert svc.table_decision(snapshot(system=["develop"]), "sys_menudaten", "w")[0]


def test_user_records_and_a_missing_catalog_are_not_checked_by_table():
    assert svc.table_decision(snapshot("user"), "asy_benutzer", "w")[0]  # user_access (Phase 0) entscheidet
    legacy = svc.compose(user=ME, mandant=MANDANT, legacy_roles=["admin"], rights_row=None, profiles=[], catalog=svc.Catalog())
    assert not legacy.catalog_active and svc.table_decision(legacy, "irgendeine_tabelle", "w")[0]


def test_the_seed_assigns_every_table_to_exactly_one_right():
    import seed_access_v1 as seed

    seen = {}
    for key, _kind, tables, _labels in seed.RIGHTS:
        for table in tables:
            assert table not in seen, f"{table} hängt an {seen[table]} und {key}"
            seen[table] = key
    for table in ("dev_workflow_draft", "sys_ext_table", "msy_systemsteuerung", "sys_icons", "tst_persondaten"):
        assert table in seen


# --- Modus ------------------------------------------------------------------------------------------------------------

def test_off_checks_nothing_audit_records_and_enforce_denies():
    for mode, denied in (("off", False), ("audit", False), ("enforce", True)):
        svc.clear_audit()
        g = gcs_with(snapshot("user", mode=mode))
        if denied:
            with pytest.raises(AccessDeniedError, match="sys_menudaten"):
                asyncio.run(svc.require_table(g, "sys_menudaten", "r", action="dialog.rows"))
        else:
            asyncio.run(svc.require_table(g, "sys_menudaten", "r", action="dialog.rows"))
        assert [e["mode"] for e in svc.audit_entries()] == ([] if mode == "off" else [mode])  # `off` protokolliert nichts


def test_enforce_names_the_missing_right_and_the_locked_table():
    g = gcs_with(snapshot("user", mode="enforce", profiles=[profile(("personal.stamm", "r"))]))
    with pytest.raises(AccessDeniedError, match="personal.stamm"):
        asyncio.run(svc.require_table(g, "tst_persondaten", "w"))
    with pytest.raises(AccessDeniedError, match="gesperrt"):
        asyncio.run(svc.require_table(g, "keine_zuordnung", "r"))
    asyncio.run(svc.require_table(g, "tst_persondaten", "r"))  # erlaubt


def test_superadmin_and_internal_calls_are_never_checked():
    asyncio.run(svc.require_table(gcs_with(snapshot(system=["superadmin"], mode="enforce")), "sys_menudaten", "w"))
    asyncio.run(svc.require_table(None, "sys_menudaten", "w"))
    assert svc.audit_entries() == []


def test_violations_are_counted_once_per_user_table_level_and_action():
    g = gcs_with(snapshot("user", mode="audit"))
    for _ in range(3):
        asyncio.run(svc.require_table(g, "sys_menudaten", "r", action="view.base"))
    asyncio.run(svc.require_table(g, "sys_menudaten", "w", action="dialog.save"))
    entries = svc.audit_entries()
    assert len(entries) == 2 and sorted(e["count"] for e in entries) == [1, 3]
    assert {e["table"] for e in entries} == {"sys_menudaten"} and all(e["reason"] == "level" or e["reason"] == "unmapped" for e in entries)


def test_the_audit_log_is_capped(monkeypatch):
    monkeypatch.setattr(svc, "AUDIT_LIMIT", 5)
    g = gcs_with(snapshot("user", mode="audit"))
    for i in range(12):
        asyncio.run(svc.require_table(g, f"fremd_tabelle_{i}", "r"))
    assert len(svc.audit_entries()) == 5


def test_the_ui_level_only_applies_in_enforce_mode():
    audit = gcs_with(snapshot("user", mode="audit"))
    assert svc.effective_table_level(audit, "sys_menudaten") == "w"  # Verhalten wie bisher
    enforce = gcs_with(snapshot("user", mode="enforce", profiles=[profile(("personal.stamm", "r"))]))
    assert svc.effective_table_level(enforce, "tst_persondaten") == "r"
    assert svc.effective_table_level(enforce, "sys_menudaten") == ""
    assert svc.effective_table_level(types.SimpleNamespace(), "x") == "w"  # ohne Snapshot


# --- Einstiege --------------------------------------------------------------------------------------------------------

def test_dialog_entries_check_the_table(monkeypatch):
    async def get_all(self, **kw):
        return [{"uid": uuid.uuid4(), "name": "x"}]

    async def get_by_uid(self, uid, **kw):
        return {"uid": uid, "name": "x", "daten": {}, "historisch": 0, "modified_at": None}

    monkeypatch.setattr(PdvmDatabase, "get_all", get_all)
    monkeypatch.setattr(PdvmDatabase, "get_by_uid", get_by_uid)
    denied = gcs_with(snapshot("user", mode="enforce"))
    denied._system_pool = denied._mandant_pool = None
    with pytest.raises(AccessDeniedError):
        asyncio.run(dialog_service.load_dialog_rows_uid_name(denied, root_table="sys_menudaten"))
    with pytest.raises(AccessDeniedError):
        asyncio.run(dialog_service.load_dialog_record(denied, root_table="sys_menudaten", record_uuid=uuid.uuid4()))
    with pytest.raises(AccessDeniedError):
        asyncio.run(dialog_service.update_dialog_record_json(denied, root_table="sys_menudaten", record_uuid=uuid.uuid4(), daten={}))
    with pytest.raises(AccessDeniedError):
        asyncio.run(dialog_service.create_dialog_record_from_template(denied, root_table="sys_menudaten", name="n"))

    reader = gcs_with(snapshot("user", mode="enforce", profiles=[profile(("personal.stamm", "r"))]))
    assert asyncio.run(dialog_service.load_dialog_rows_uid_name(reader, root_table="tst_persondaten"))[0]["name"] == "x"
    with pytest.raises(AccessDeniedError):  # lesen reicht nicht zum Aendern
        asyncio.run(dialog_service.update_dialog_record_json(reader, root_table="tst_persondaten", record_uuid=uuid.uuid4(), daten={}))


def _calls_require_table(path: Path, names: set) -> dict:
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)) and node.name in names:
            found[node.name] = any(isinstance(n, ast.Attribute) and n.attr == "require_table" for n in ast.walk(node))
    return found


def test_every_user_entry_calls_require_table():
    """Architekturtest (E3): die Einstiege fuer Tabellendaten laufen alle ueber `access_service.require_table`."""
    entries = {
        APP_DIR / "api" / "tables.py": {"read_all_records", "read_record", "create_record", "update_record", "delete_record"},
        APP_DIR / "api" / "lookups.py": {"get_lookup"},
        APP_DIR / "core" / "view_service.py": {"load_view_base_rows"},
        APP_DIR / "core" / "dialog_service.py": {
            "load_dialog_rows_uid_name", "load_dialog_record", "update_dialog_record_json", "update_dialog_record_central",
            "create_dialog_record_from_template", "build_dialog_draft_from_template",
        },
    }
    for path, names in entries.items():
        found = _calls_require_table(path, names)
        assert set(found) == names, f"{path.name}: Einstieg nicht gefunden"
        assert all(found.values()), f"{path.name}: {[n for n, ok in found.items() if not ok]} ohne require_table"


# --- Menue (E2) -------------------------------------------------------------------------------------------------------

def menu_items():
    return {
        "frei": {"label": "Frei", "type": "BUTTON"},
        "lesen": {"label": "Lesen", "right": "personal.stamm", "level": "r"},
        "schreiben": {"label": "Schreiben", "right": "personal.stamm", "level": "w"},
        "zweig": {"label": "System", "type": "SUBMENU"},
        "kind": {"label": "Menüs", "parent_guid": "zweig", "right": "system.tabellen"},
        "gross": {"label": "Groß", "right": "PERSONAL.STAMM"},
    }


def test_menu_items_without_the_right_are_hidden_in_enforce_and_empty_branches_go_with_them():
    s = snapshot("user", mode="enforce", profiles=[profile(("personal.stamm", "r"))])
    assert set(menu.filter_menu_group_by_rights(menu_items(), s)) == {"frei", "lesen", "gross"}  # Stufe w fehlt, Zweig ist leer
    assert set(menu.filter_menu_group_by_rights(menu_items(), snapshot("user", mode="enforce", profiles=[profile(("personal.stamm", "w"))]))) == {"frei", "lesen", "schreiben", "gross"}


def test_menu_rights_only_log_in_audit_and_do_not_apply_to_superadmin_or_mode_off():
    audit = snapshot("user", mode="audit")
    assert menu.filter_menu_group_by_rights(menu_items(), audit) == menu_items()
    assert {e["table"] for e in svc.audit_entries()} >= {"menu:Lesen", "menu:Menüs"}
    svc.clear_audit()
    for s in (snapshot("user", mode="off"), snapshot(system=["superadmin"], mode="enforce")):
        assert menu.filter_menu_group_by_rights(menu_items(), s) == menu_items()
    assert svc.audit_entries() == []


# --- Frames und Aktionen ----------------------------------------------------------------------------------------------

def test_a_frame_with_a_right_needs_it_in_enforce_mode():
    root = {"SELF_NAME": "Personal", "RIGHT": "personal.stamm"}
    plain = {"SELF_NAME": "Offen"}
    user = {"sub": ME}
    frames.ensure_frame_access(user, plain, gcs_with(snapshot("user", mode="enforce")))
    frames.ensure_frame_access(user, root, None)  # Masken vor der Mandantenwahl
    frames.ensure_frame_access(user, root, gcs_with(snapshot("user", mode="audit")))
    assert svc.audit_entries()[0]["action"] == "frame.runtime"
    with pytest.raises(AccessDeniedError, match="personal.stamm"):
        frames.ensure_frame_access(user, root, gcs_with(snapshot("user", mode="enforce")))
    frames.ensure_frame_access(user, root, gcs_with(snapshot("user", mode="enforce", profiles=[profile(("personal.stamm", "r"))])))
    with pytest.raises(AccessDeniedError):  # eigene Stufe am Frame
        frames.ensure_frame_access(user, {**root, "RIGHT_LEVEL": "w"}, gcs_with(snapshot("user", mode="enforce", profiles=[profile(("personal.stamm", "r"))])))


def test_a_user_action_is_also_allowed_through_the_right():
    action = actions.get_action("user.lock")
    assert action.right == "admin.benutzer"
    assert actions._allowed(action, "asy_benutzer", gcs_with(snapshot("user")))[0] is False
    assert actions._allowed(action, "asy_benutzer", gcs_with(snapshot("user", profiles=[profile(("admin.benutzer", "w"))])))[0] is True
    assert actions._allowed(action, "asy_benutzer", gcs_with(snapshot("user", profiles=[profile(("admin.benutzer", "r"))])))[0] is False
    assert actions._allowed(action, "asy_benutzer", gcs_with(snapshot("admin")))[0] is True


# --- Werkzeuge --------------------------------------------------------------------------------------------------------

def test_menu_rights_follow_the_table_of_the_item_dialog_or_view():
    dialogs = {"d1": "sys_menudaten", "d2": "persondaten"}
    views = {"v1": "tst_persondaten"}
    rights = {"sys_menudaten": "system.tabellen", "tst_persondaten": "personal.stamm"}
    items = {
        "a": {"label": "A", "command": {"handler": "go_pdvm_dialog", "params": {"table": "sys_menudaten", "dialog_guid": "d2"}}},
        "b": {"label": "B", "command": {"handler": "go_dialog", "params": {"table": "", "dialog_guid": "d1"}}},
        "c": {"label": "C", "command": {"handler": "go_view", "params": {"view_guid": "v1"}}},
        "d": {"label": "D", "command": {"handler": "go_dialog", "params": {"dialog_guid": "d2"}}},  # Platzhalter ohne Praefix
        "e": {"label": "E", "right": "mein.recht", "command": {"handler": "go_pdvm_dialog", "params": {"table": "sys_menudaten"}}},
        "f": {"label": "F", "command": {"handler": "go_pdvm_dialog", "params": {"table": "msy_unbekannt"}}},
    }
    new, changes, unmapped = assign.assign_rights({"GRUND": items}, rights, dialogs, views)
    got = {k: (v.get("right"), v.get("level")) for k, v in new["GRUND"].items()}
    assert got == {"a": ("system.tabellen", "r"), "b": ("system.tabellen", "r"), "c": ("personal.stamm", "r"), "d": (None, None),
                   "e": ("mein.recht", None), "f": (None, None)}
    assert len(changes) == 3 and unmapped == ["msy_unbekannt"]
    assert assign.assign_rights(new, rights, dialogs, views)[1] == []  # idempotent


def test_set_access_mode_changes_only_what_differs():
    daten = {"CONFIG": {"APPS": {"a": True}, "ACCESS_MODE": "audit"}}
    assert setmode.with_mode(daten, "audit") is None
    new = setmode.with_mode(daten, "enforce")
    assert new["CONFIG"] == {"APPS": {"a": True}, "ACCESS_MODE": "enforce"} and daten["CONFIG"]["ACCESS_MODE"] == "audit"
    assert setmode.with_mode({}, "enforce") == {"CONFIG": {"ACCESS_MODE": "enforce"}}
    assert setmode.matches({"uid": "U1", "name": "Test"}, "test") and setmode.matches({"uid": "U1", "name": "x"}, "all")
