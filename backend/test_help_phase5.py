"""Hilfe Phase 5: Entwürfe aus den Quelldaten und Bericht `coverage`. Spezifikation PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitte 9 und 12."""
import sys
import copy
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

from app.core import help_catalog, help_drafts as drafts  # noqa: E402
from app.core import help_records as rec  # noqa: E402
from app.core import help_service as service  # noqa: E402
from app.core.access_errors import AccessDeniedError  # noqa: E402
import seed_help_drafts_v1 as seed  # noqa: E402
from test_help_phase1 import EDITOR, run, session, store  # noqa: E402,F401  (Fixtures und Hilfsfunktionen)

U = lambda: str(uuid.uuid4())  # noqa: E731
CTL_A, CTL_B, FRAME, VIEW, DIALOG, MENU, APP, DROPDOWN = (U() for _ in range(8))


def texts(draft):
    return [b.get("TEXT") or " | ".join(b.get("ITEMS", [])) for b in draft["BLOCKS"]]


# --- Bausteine ----------------------------------------------------------------------------------------------------------------

def test_control_drafts_describe_type_flags_and_options_and_pass_the_block_validation():
    control = {"LABEL": "Spra*che", "TYPE": "dropdown", "TABLE": "asy_mandanten", "GRUPPE": "CONFIG", "FIELD": "LANG", "READ_ONLY": True,
               "IMMUTABLE": True, "IMMUTABLE_AFTER": "ROOT.NAME", "UPPER_CASE": True, "HISTORICAL": True}
    result = drafts.validate(drafts.control_draft("X", control, ["Deutsch", "Englisch"]))
    assert list(result) == ["DE-DE"] and result["DE-DE"]["TITLE"] == "Spra che"  # Auszeichnungszeichen entfallen
    joined = "\n".join(texts(result["DE-DE"]))
    for part in ("Auswahlfeld", "Deutsch | Englisch", "schreibgeschützt", "ROOT.NAME", "Großbuchstaben", "zeitabhängig", "`asy_mandanten`", "CONFIG.LANG"):
        assert part in joined
    action = {"LABEL": "Sperren", "TYPE": "action", "CONFIGS": {"action": {"confirm": {"title": "Sperren?", "message": "Wirklich?"}, "params": [{"name": "reason", "label": "Grund"}]}}}
    out = texts(drafts.validate(drafts.control_draft("A", action))["DE-DE"])
    assert any("Rückfrage" in t for t in out) and "Wirklich?" in out and "Grund" in out
    assert "Passwort" in " ".join(texts(drafts.validate(drafts.control_draft("P", {"LABEL": "PW", "TYPE": "password"}))["DE-DE"]))


def field(label, tab=1, order=10, uid=None, kind="string"):
    return {"tab": tab, "order": order, "label": label, "type": kind, "control_uid": uid}


def test_frame_view_dialog_and_app_drafts_link_only_to_existing_targets():
    fields = [field("Name", 1, 20, CTL_A), field("Alter", 1, 10, CTL_B), field("Mehr", 2, 10), field("Sperren", 2, 20, None, "action")]
    frame = drafts.validate(drafts.frame_draft("Person", {"ROOT_TABLE": "persondaten", "TAB_ELEMENTS": {"a": {"TAB": 2, "HEAD": "Weiteres"}}}, fields))["DE-DE"]
    assert frame["BLOCKS"][0]["TEXT"].endswith("`persondaten`.")
    assert [b["TEXT"] for b in frame["BLOCKS"] if b["TYPE"] == "h2"] == ["Tab 1", "Weiteres", "Aktionen"]
    first = [b for b in frame["BLOCKS"] if b["TYPE"] == "ul"][0]["ITEMS"]
    assert first == [f"[Alter](help:control/{CTL_B})", f"[Name](help:control/{CTL_A})"]  # nach Reihenfolge, mit Links
    tab = drafts.validate(drafts.frame_tab_draft("Person", "Weiteres", [f for f in fields if f["tab"] == 2]))["DE-DE"]
    assert tab["TITLE"] == "Weiteres" and texts(tab)[-1] == "Mehr"  # Aktionen gehören nicht in die Feldliste

    view = drafts.validate(drafts.view_draft("V", {"TABLE": "t", "HEADER_TEXT": "View", "ALLOW_SORT": True, "ALLOW_FILTER": True},
                                              [{"order": 2, "label": "B", "control_uid": None}, {"order": 1, "label": "A", "control_uid": CTL_A}]))["DE-DE"]
    assert view["TITLE"] == "V" and "sortieren und filtern" in " ".join(texts(view))  # der Standardtitel „View“ ist kein Titel

    root = {"HEADER": "Personen", "TABLE": "persondaten", "OPEN_EDIT": "double_click", "GO_NEW_SET": True, "TAB_ELEMENTS": {
        "TAB_01": {"HEAD": "Liste", "MODULE": "view", "GUID": VIEW}, "TAB_02": {"HEAD": "Maske", "MODULE": "edit", "GUID": FRAME},
        "TAB_03": {"HEAD": "Fremd", "MODULE": "edit", "GUID": U()}}}
    dialog = drafts.validate(drafts.dialog_draft("D", root, [VIEW], [FRAME]))["DE-DE"]
    items = [b for b in dialog["BLOCKS"] if b["TYPE"] == "ul"][0]["ITEMS"]
    assert items[0].startswith(f"[Liste](help:view/{VIEW})") and items[1].startswith(f"[Maske](help:frame/{FRAME})") and items[2].startswith("**Fremd**")

    menu = {"ROOT": {"NAME": "Haupt"}, "GRUND": {
        "a": {"label": "Ordner", "sort_order": 10}, "b": {"label": "Zwei", "parent_guid": "a", "sort_order": 20}, "c": {"label": "Eins", "parent_guid": "a", "sort_order": 10},
        "d": {"label": "Einzeln", "sort_order": 20}, "e": {"label": "SEPERATOR", "sort_order": 30}, "f": {"label": "x", "type": "SPACER"}}}
    assert drafts.menu_structure(menu) == [("Ordner", ["Eins", "Zwei"]), ("Einzeln", [])]
    app = drafts.validate(drafts.app_draft("kasse", {}, {"DE-DE": "Kasse", "EN-US": "Register"}, menu, MENU))
    assert set(app) == {"DE-DE", "EN-US"} and f"help:menu/{MENU}" in texts(app["EN-US"])[1] and app["EN-US"]["TITLE"] == "Register"
    assert set(drafts.app_draft("kasse", {}, {"DE-DE": "Kasse"})) == {"DE-DE"}  # Englisch nur mit englischer Bezeichnung


def test_long_lists_are_split_into_several_blocks():
    many = [field(f"Feld {i}", 1, i) for i in range(120)]
    blocks = drafts.validate(drafts.frame_draft("Groß", {}, many))["DE-DE"]["BLOCKS"]
    assert [len(b["ITEMS"]) for b in blocks if b["TYPE"] == "ul"] == [50, 50, 20]
    assert len({b["ID"] for b in blocks}) == len(blocks)


# --- Katalog ------------------------------------------------------------------------------------------------------------------

def catalog():
    def row(name, daten):
        return {"name": name, "daten": daten}

    ctl = lambda label, kind="string", **extra: {"CONTROL": {"LABEL": label, "TYPE": kind, "TABLE": "t", "FIELD": label.upper(), **extra}}  # noqa: E731
    rows = {
        "control": {
            CTL_A: row("A", ctl("Auswahl", "dropdown", CONFIGS={"dropdown": {"key": DROPDOWN}})), CTL_B: row("B", ctl("Name")),
        },
        "dropdown": {DROPDOWN: row("D", {"ROOT": {"FIELD_KEY": "f", "DEFAULT_LANGUAGE": "DE-DE"}, "OPTIONS": {"ja": {"DE-DE": "Ja", "EN-US": "Yes"}, "nein": {"DE-DE": "Nein", "EN-US": "No"}}})},
        "frame": {FRAME: row("Maske", {"ROOT": {"ROOT_TABLE": "t", "TAB_ELEMENTS": {"a": {"TAB": 2, "HEAD": "Zwei"}}},
                                       "FIELDS": {CTL_A: {"tab": 1}, CTL_B: {"tab": 2, "label": "Eigener Name"}, "ohne": {"tab": 1}}})},
        "view": {VIEW: row("Liste", {"ROOT": {"TABLE": "t"}, "**SYSTEM": {CTL_B: {"show": True}, U(): {"show": False, "label": "weg"}}})},
        "dialog": {DIALOG: row("Dialog", {"ROOT": {"TABLE": "t", "TAB_ELEMENTS": {"T1": {"HEAD": "L", "MODULE": "view", "GUID": VIEW}}}})},
        "menu": {MENU: row("Menü", {"ROOT": {}, "GRUND": {U(): {"label": "Eintrag"}}})},
        "app": {APP: row("kasse", {"ROOT": {"KEY": "kasse", "MENU": MENU}, "DE-DE": {"LABEL": "Kasse"}, "EN-US": {"LABEL": "Register"}})},
    }
    return help_catalog.Catalog(rows)


def test_the_catalog_lists_every_target_with_a_valid_draft():
    targets = catalog().targets()
    kinds = [(t.type, t.name) for t in targets]
    assert [t for t, _ in kinds] == ["app", "menu", "dialog", "view", "frame", "frame_tab", "frame_tab", "control", "control"]
    assert (("frame_tab", "Maske / Tab 1") in kinds) and (("frame_tab", "Maske / Zwei") in kinds)
    tab_uids = {t.uid for t in targets if t.type == "frame_tab"}
    assert tab_uids == {f"{FRAME}:1", f"{FRAME}:2"}
    for target in targets:
        valid = drafts.validate(target.drafts())
        assert "DE-DE" in valid and valid["DE-DE"]["BLOCKS"], target
        rec.target_uuid(target.type, target.uid)  # jede Ziel-UID ist gültig
    control = next(t for t in targets if t.type == "control" and t.name == "A")
    assert "Ja | Nein" in " ".join(texts(control.drafts()["DE-DE"]))  # Dropdown-Werte aus sys_dropdowndaten
    frame = next(t for t in targets if t.type == "frame").drafts()["DE-DE"]
    assert f"help:control/{CTL_A}" in " ".join(texts(frame)) and "Eigener Name" in " ".join(texts(frame))  # Feld ohne Control: nur der Name entfällt
    view = next(t for t in targets if t.type == "view").drafts()["DE-DE"]
    assert "weg" not in " ".join(texts(view))  # ausgeblendete Spalten fehlen


def test_reserved_and_template_rows_are_not_targets():
    daten = {"ROOT": {"IS_TEMPLATE": True}}
    assert not help_catalog._usable("frame", U(), daten)
    assert not help_catalog._usable("frame", "00000000-0000-0000-0000-000000000000", {})
    assert not help_catalog._usable("control", U(), {"CONTROL": {"TYPE": ""}})
    assert help_catalog._usable("control", U(), {"CONTROL": {"TYPE": "string"}})


# --- Erstbefüllung (Werkzeug) -----------------------------------------------------------------------------------------------------

def test_seeding_adds_drafts_only_where_a_language_has_no_text_yet():
    stamp = "2026343.0"
    content = {"DE-DE": {"TITLE": "T", "BLOCKS": [{"ID": "b1", "TYPE": "p", "TEXT": "x"}]}, "EN-US": {"TITLE": "E", "BLOCKS": [{"ID": "b1", "TYPE": "p", "TEXT": "y"}]}}
    _, fresh = seed.new_record("frame", FRAME, stamp)
    created = seed.with_drafts(None, content, fresh, stamp)
    for lang in content:
        assert created[lang]["DRAFT"]["STATUS"] == "new" and created[lang]["DRAFT"]["UPDATED_BY"] == "system" and "STATUS" not in created[lang]
    assert seed.with_drafts(created, content, fresh, stamp) is None  # zweiter Lauf: nichts zu tun
    newer = {"DE-DE": {"TITLE": "T2", "BLOCKS": content["DE-DE"]["BLOCKS"]}}
    assert seed.with_drafts(created, newer, fresh, stamp) is None  # ohne --refresh bleibt der Entwurf
    refreshed = seed.with_drafts(created, newer, fresh, stamp, refresh=True)
    assert refreshed["DE-DE"]["DRAFT"]["TITLE"] == "T2" and refreshed["EN-US"]["DRAFT"]["TITLE"] == "E"  # unveränderte Werkzeug-Entwürfe werden ersetzt
    edited = copy.deepcopy(created)
    edited["DE-DE"]["DRAFT"].update({"STATUS": "review", "UPDATED_BY": "user-1"})
    assert seed.with_drafts(edited, newer, fresh, stamp, refresh=True) is None  # bearbeitete Entwürfe bleiben
    approved = {"ROOT": created["ROOT"], "DE-DE": {"TITLE": "Frei", "BLOCKS": [{"ID": "b1", "TYPE": "p", "TEXT": "z"}], "STATUS": "approved"}}
    extended = seed.with_drafts(approved, content, fresh, stamp)
    assert "DRAFT" not in extended["DE-DE"] and extended["DE-DE"]["TITLE"] == "Frei"  # freigegebener Text bleibt
    assert extended["EN-US"]["DRAFT"]["TITLE"] == "E"
    uid = rec.target_uuid("frame", FRAME)
    checked = rec.apply_write_rules(kind="help", scope="system", uid=uid, old=None, new=created, actor=None, trusted=True)
    assert checked["DE-DE"]["DRAFT"]["STATUS"] == "new"  # der Gateway-Guard nimmt den Satz an


# --- Bericht ------------------------------------------------------------------------------------------------------------------------

def test_coverage_reports_missing_draft_and_approved_targets_for_role_holders(store, monkeypatch):
    async def load(pool):
        return catalog()

    monkeypatch.setattr(service.help_catalog, "load_catalog", load)
    editor, plain_user = session(**EDITOR), session(mandant_roles=["user"])
    with pytest.raises(AccessDeniedError):
        run(service.coverage(plain_user))
    report = run(service.coverage(editor))
    assert report["summary"]["control"] == {"total": 2, "approved": 0, "draft": 0, "missing": 2, "en_missing": 2}
    assert len(report["targets"]) == 9 and {t["state"] for t in report["targets"]} == {"missing"}

    service_save = lambda kind_type, uid, lang="DE-DE": run(service.save_draft(editor, "system", kind_type, uid, {lang: {"TITLE": "T", "BLOCKS": [{"ID": "b1", "TYPE": "p", "TEXT": "x"}]}}))  # noqa: E731
    store.sources[("sys_framedaten", FRAME)] = {"ROOT": {}}
    store.sources[("sys_control_dict", CTL_A)] = {"CONTROL": {"TABLE": "t", "TYPE": "string"}}
    store.sources[("sys_control_dict", CTL_B)] = {"CONTROL": {"TABLE": "t", "TYPE": "string"}}
    service_save("frame", FRAME)
    service_save("control", CTL_A)
    run(service.approve(editor, "system", "help", "control", CTL_A, ["DE-DE"]))
    service_save("control", CTL_A, "EN-US")  # freigegeben, dazu ein englischer Entwurf
    report = run(service.coverage(editor))
    states = {(t["type"], t["uid"]): t["state"] for t in report["targets"]}
    assert states[("frame", FRAME)] == "draft" and states[("control", CTL_A)] == "draft" and states[("control", CTL_B)] == "missing"
    assert report["summary"]["control"]["en_missing"] == 1 and report["summary"]["frame"]["draft"] == 1
    only = run(service.coverage(editor, target_type="control", state="missing"))
    assert [t["uid"] for t in only["targets"]] == [CTL_B] and only["summary"]["control"]["total"] == 2  # die Summe bleibt vollständig
    assert next(t for t in report["targets"] if t["uid"] == CTL_A)["de"] == "approved" and report["targets"][0]["en"] == {"EN-US": "none"}
