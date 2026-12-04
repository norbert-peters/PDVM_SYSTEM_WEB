"""sys_icons Phase 1: Datendateien, Seed-Saetze und Zusammensetzen der App-Icons (docs/specs/PDVM_ICONS_SPEC_V1.md)."""
import copy
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND / "tools"))

from app.core import icon_records as ir  # noqa: E402
from app.core.icon_compose import COLOR_ROLES, compose_app_svg, resolve_colors  # noqa: E402
from seed_icons_v1 import APPS, build_records  # noqa: E402

CONFIG = BACKEND / "config" / "icons"
LETTERS_ALL = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def load(name):
    return json.loads((CONFIG / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def schemes():
    return load("color_schemes_v1.json")["schemes"]


@pytest.fixture(scope="module")
def master():
    return load("app_master_v1.json")["master"]


@pytest.fixture(scope="module")
def letters():
    return load("app_letters_v1.json")["letters"]


@pytest.fixture(scope="module")
def glyphs():
    return load("glyphs_lucide_v1.json")["glyphs"]


def luminance(color):
    channels = []
    for i in (1, 3, 5):
        c = int(color[i:i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# --- Farbschemen ---------------------------------------------------------------------------------------------------

def test_schemes_complete_and_valid(schemes):
    keys = [s["key"] for s in schemes]
    assert len(keys) == len(set(keys)) >= 35
    assert {"system", "kasse"} <= set(keys)
    for s in schemes:
        for mode in ("LIGHT", "DARK"):
            assert set(s[mode]) == set(COLOR_ROLES), s["key"]
            assert all(re.match(r"^#[0-9A-F]{6}$", v) for v in s[mode].values()), s["key"]
        assert s["label"]["DE-DE"] and s["label"]["EN-US"]


def test_default_glyph_colors_reach_minimum_contrast(schemes):
    for s in schemes:
        assert contrast(s["GLYPH"]["LIGHT"], "#FFFFFF") >= 3.0, s["key"]
        assert contrast(s["GLYPH"]["DARK"], "#1E1E1E") >= 3.0, s["key"]


def test_apps_reference_existing_schemes(schemes):
    keys = {s["key"] for s in schemes}
    assert {a[0] for a in APPS} == {"system", "kasse", "administration", "benutzerdaten", "testbereich", "personalwesen", "finanzwesen"}
    assert all(a[2] in keys and len(a[1]) == 1 for a in APPS)


# --- Glyphen -------------------------------------------------------------------------------------------------------

def test_glyph_catalog_is_consistent(glyphs):
    keys = [g["key"].lower() for g in glyphs]
    assert len(keys) == len(set(keys))
    aliases = [a for g in glyphs for a in g["aliases"]]
    assert len(aliases) == len(set(aliases))
    assert not set(aliases) & {g["key"] for g in glyphs}
    for g in glyphs:
        assert g["category"] in ir.CATEGORIES, g["key"]
        assert g["de"]["label"] and g["en"]["label"], g["key"]
        assert g["nodes"], g["key"]


def test_glyph_nodes_use_only_drawing_elements(glyphs):
    for g in glyphs:
        for tag, attrs in g["nodes"]:
            assert tag in ir.GLYPH_TAGS, (g["key"], tag)
            assert not any(k.lower().startswith("on") or k.lower() in {"href", "style"} for k in attrs), g["key"]


LEGACY_MENU_ICONS = (
    "Home LayoutDashboard FileText Folder BookOpen Users User Shield Lock Key Settings Wrench Search Plus Edit Save Trash2 "
    "RefreshCcw LogIn LogOut Info CircleHelp AlertTriangle Check X ChevronRight ChevronLeft ChevronUp ChevronDown Menu List "
    "Grid2x2 Layers Database Calendar Bell Mail Phone Globe Printer Download Upload"
).split()


def test_existing_menu_icons_still_resolve(glyphs):
    """Die frühere feste Auswahlliste des Menü-Editors und die in sys_menudaten verwendeten Namen bleiben gültig."""
    known = {g["key"] for g in glyphs} | {a for g in glyphs for a in g["aliases"]}
    assert sorted(set(LEGACY_MENU_ICONS) - known) == []


# --- Zusammensetzen ------------------------------------------------------------------------------------------------

def compose(master, letters, schemes, key="blau", letter="A", mode="light", layout="full"):
    scheme = next(s for s in schemes if s["key"] == key)
    return compose_app_svg(master, letters, letter=letter, colors=resolve_colors(scheme, mode), layout=layout)


def test_compose_is_deterministic_and_wellformed(master, letters, schemes):
    first = compose(master, letters, schemes)
    assert first == compose(master, letters, schemes)
    root = ET.fromstring(first)
    assert root.tag.endswith("svg") and root.get("viewBox") == "0 0 1024 1024"
    assert "{{" not in first and "<text" not in first and "href" not in first


def test_compose_every_letter_in_every_layout_and_mode(master, letters, schemes):
    for letter in LETTERS_ALL:
        for layout in ("full", "mini"):
            for mode in ("light", "dark"):
                ET.fromstring(compose(master, letters, schemes, letter=letter, mode=mode, layout=layout))


def test_mini_layout_has_no_wordmark(master, letters, schemes):
    full = compose(master, letters, schemes, layout="full")
    mini = compose(master, letters, schemes, layout="mini")
    assert len(mini) < len(full) / 2
    assert full.count("<path") == 3 and mini.count("<path") == 2


def test_letter_is_fitted_into_its_box(master, letters, schemes):
    for layout in ("full", "mini"):
        box = master["LETTER_BOX"][layout.upper()]
        for letter in LETTERS_ALL:
            svg = compose(master, letters, schemes, letter=letter, layout=layout)
            m = re.findall(r'translate\(([-\d.]+) ([-\d.]+)\) scale\(([-\d.]+)\)', svg)[-1]
            tx, ty, s = map(float, m)
            xmin, ymin, xmax, ymax = letters["GLYPHS"][letter]["BBOX"]
            assert box["X"] - 1 <= tx + s * xmin and tx + s * xmax <= box["X"] + box["W"] + 1, (layout, letter)
            assert ty == box["Y"] + box["H"]
            assert ty + s * ymin >= box["Y"] - 0.02 * box["H"], (layout, letter)


def test_compose_rejects_bad_input(master, letters, schemes):
    scheme = next(s for s in schemes if s["key"] == "blau")
    colors = resolve_colors(scheme, "light")
    with pytest.raises(ValueError):
        compose_app_svg(master, letters, letter="a", colors=colors)
    with pytest.raises(ValueError):
        compose_app_svg(master, letters, letter="Ä", colors=colors)
    with pytest.raises(ValueError):
        compose_app_svg(master, letters, letter="A", colors={**colors, "HELL": '"/><script>'})
    with pytest.raises(ValueError):
        compose_app_svg(master, letters, letter="A", colors=colors, layout="huge")
    with pytest.raises(ValueError):
        resolve_colors(scheme, "sepia")
    broken = copy.deepcopy(scheme)
    broken["LIGHT"]["BUCH"] = "red"
    with pytest.raises(ValueError):
        resolve_colors(broken, "light")


def test_override_changes_single_role(schemes):
    scheme = next(s for s in schemes if s["key"] == "blau")
    colors = resolve_colors(scheme, "dark", {"DARK": {"HELL": "#112233"}})
    assert colors["HELL"] == "#112233" and colors["BUCH"] == scheme["DARK"]["BUCH"]


def test_wordmark_and_letters_are_paths_with_license(letters):
    assert letters["LICENSE"] == "OFL-1.1" and letters["CAP_HEIGHT"] > 0
    assert set(letters["GLYPHS"]) == set(LETTERS_ALL)


# --- Seed-Saetze ---------------------------------------------------------------------------------------------------

def test_seed_records_are_valid_and_unique():
    records = build_records("2026001.0")
    kinds = {}
    for uid, name, daten in records:
        assert ir.validate_icon_daten(daten) == [], daten["ROOT"]["KEY"]
        assert daten["ROOT"]["SELF_GUID"] == uid and name == daten["ROOT"]["KEY"]
        kinds[daten["ROOT"]["KIND"]] = kinds.get(daten["ROOT"]["KIND"], 0) + 1
    assert len({r[0] for r in records}) == len(records)
    assert kinds["master"] == 1 and kinds["letters"] == 1 and kinds["app"] == len(APPS) and kinds["scheme"] >= 35 and kinds["glyph"] >= 250


def test_uids_are_stable():
    assert ir.icon_uid("glyph", "Save") == ir.icon_uid("glyph", "Save")
    assert ir.icon_uid("glyph", "Save") != ir.icon_uid("app", "Save")


def test_validation_detects_broken_records():
    _, _, daten = next(r for r in build_records("2026001.0") if r[2]["ROOT"]["KIND"] == "scheme")
    bad_color = copy.deepcopy(daten)
    bad_color["SCHEME"]["LIGHT"]["HELL"] = "blue"
    assert any("HELL" in e for e in ir.validate_icon_daten(bad_color))
    bad_hash = copy.deepcopy(daten)
    bad_hash["ROOT"]["HASH"] = "0" * 16
    assert "HASH passt nicht zum Inhalt" in ir.validate_icon_daten(bad_hash)
    no_label = copy.deepcopy(daten)
    no_label["EN-US"]["LABEL"] = ""
    assert any("EN-US.LABEL" in e for e in ir.validate_icon_daten(no_label))
    bad_key = copy.deepcopy(daten)
    bad_key["ROOT"]["KEY"] = "1 bad key"
    assert any("KEY" in e for e in ir.validate_icon_daten(bad_key))


def test_category_dropdown_has_both_languages():
    dropdown = ir.build_category_dropdown("2026001.0")
    assert set(dropdown["OPTIONS"]) == set(ir.CATEGORIES)
    assert all(set(v) == {"DE-DE", "EN-US"} for v in dropdown["OPTIONS"].values())


def test_data_files_stay_within_budget(glyphs, letters):
    total = sum(p.stat().st_size for p in CONFIG.glob("*.json"))
    assert total < 250 * 1024


# --- Verwaltung (Phase 4): Seed der Controls, Frame, View, Dialog und Menue ---------------------------------------------------

def test_management_seed_is_consistent():
    import seed_icon_dialogs_v1 as seed

    specs = seed.control_specs()
    names = [s["name"] for s in specs]
    assert len(names) == len(set(names)) and all(n.startswith("SYS_") for n in names)
    assert {"SYS_ROOT_KEY", "SYS_DE_DE_LABEL", "SYS_EN_US_LABEL", "SYS_KIND", "SYS_DATA", "SYS_SCHEME"} <= set(names)
    assert {s["type"] for s in specs} == {"string", "dropdown", "true_false", "icon_upload", "icon_color"}
    by_path = {(s["gruppe"], s["feld"]): s for s in specs}

    # Felder, die der Guard setzt, sind nicht bearbeitbar; Schluessel und Art nur beim Anlegen
    for path in [("ROOT", "HASH"), ("ROOT", "SOURCE"), ("FILE", "FORMAT"), ("FILE", "WIDTH"), ("DE-DE", "STATUS"), ("EN-US", "VERSION")]:
        assert by_path[path]["props"].get("READ_ONLY") is True, path
    assert by_path[("ROOT", "KEY")]["props"]["IMMUTABLE"] and by_path[("ROOT", "KIND")]["props"]["IMMUTABLE"]
    assert by_path[("APP", "SCHEME")]["props"]["CONFIGS"]["icon_color"]["source"] == "scheme"
    assert by_path[("ROOT", "CATEGORY")]["props"]["CONFIGS"]["dropdown"]["key"] == ir.category_dropdown_uid()

    uids = {n: seed.uid_for("control", n) for n in names}
    frame = seed.build_frame("f", uids, "2026001.0")
    assert set(frame["FIELDS"]) == set(uids.values())
    assert {f["TAB"] for f in frame["FIELDS"].values()} == {te["TAB"] for te in frame["ROOT"]["TAB_ELEMENTS"].values()}
    view = seed.build_view("v", uids, {}, "2026001.0")
    assert set(view["SYS_ICONS"]) <= set(uids.values())
    assert set(seed.KIND_LABELS) == set(ir.KINDS)
    item = seed.build_menu_item("d")
    assert item["roles"] == ["superadmin"] and item["command"]["params"]["table"] == "sys_icons"


def test_base_templates_give_the_create_dialog_groups_and_templates():
    import seed_icon_dialogs_v1 as seed

    d555 = {"ROOT": {}, "TEMPLATES": {}}
    d666 = {"ROOT": {"TABLE_INFO": "x"}, "TEMPLATES": {}}
    assert seed.needs_base_templates(d555, d666)
    new555, new666 = seed.build_base_templates(d555, d666)
    assert "TEMPLATES" not in new555 and set(seed.GROUP_TEMPLATES) <= set(new555)
    assert all(new555[g] == {} for g in seed.GROUP_TEMPLATES) and new555["ROOT"]["KIND"] == "custom"
    assert set(new666["TEMPLATES"]) == set(seed.GROUP_TEMPLATES) and new666["ROOT"]["TABLE_INFO"] == "x"
    assert not seed.needs_base_templates(new555, new666)
    assert seed.build_base_templates(new555, new666) == (new555, new666)


def test_app_icons_are_assigned_only_to_app_entries_without_an_icon():
    from seed_menu_app_icons_v1 import assign_app_icons

    app = lambda name, **extra: {"label": name, "command": {"handler": "open_app_menu", "params": {"app_name": name}}, **extra}  # noqa: E731
    daten = {"VERTIKAL": {"a": app("ADMINISTRATION", icon=None), "b": app("BENUTZERDATEN", icon="Users"), "c": app("UNBEKANNT"),
                          "d": {"label": "x", "command": {"handler": "logout"}}}}
    assert assign_app_icons(daten, {"administration", "benutzerdaten"}) == ["ADMINISTRATION"]
    assert daten["VERTIKAL"]["a"]["icon"] == "app:administration" and daten["VERTIKAL"]["b"]["icon"] == "Users"
    assert "icon" not in daten["VERTIKAL"]["c"] and "icon" not in daten["VERTIKAL"]["d"]
    assert assign_app_icons(daten, {"administration"}) == []


def test_tab_icons_reach_the_runtime_config_and_the_seed_tabs_have_them():
    import seed_icon_dialogs_v1 as seed
    from app.core.dialog_runtime_config import extract_dialog_runtime_config

    dialog = seed.build_dialog("d", "v", "f", "2026001.0")
    tabs = extract_dialog_runtime_config({"daten": dialog, "root": dialog["ROOT"]})["tab_modules"]
    assert [t["icon"] for t in tabs] == ["glyph:List", "glyph:SquarePen"] and tabs[0]["icon_color"] == ""
    frame = seed.build_frame("f", {s["name"]: seed.uid_for("control", s["name"]) for s in seed.control_specs()}, "2026001.0")
    assert all(el["ICON"] for el in frame["ROOT"]["TAB_ELEMENTS"].values())

    legacy = {"ROOT": {"TAB_ELEMENTS": {"a": {"TAB": 1, "HEAD": "x", "ICON": "glyph:Info"}, "b": {"TAB": 2, "HEAD": "y"}}}}
    assert seed.apply_tab_icons(legacy, {1: "glyph:Image", 2: "glyph:List"}) is True
    assert [e["ICON"] for e in legacy["ROOT"]["TAB_ELEMENTS"].values()] == ["glyph:Info", "glyph:List"]  # vorhandene bleiben
    assert seed.apply_tab_icons(legacy, {1: "glyph:Image", 2: "glyph:List"}) is False


def test_reference_check_resolves_old_names_aliases_and_flags_unknowns():
    from app.core import icon_service
    from check_icon_references_v1 import Catalog, iter_references

    snapshot = icon_service.build_snapshot([d for _, _, d in build_records("2026001.0")])
    catalog = Catalog(json.loads(snapshot.bundle), snapshot.manifest)
    for ok in ("Home", "file-text", "glyph:House", "app:system", "app:administration"):
        assert catalog.problem(ok) is None, ok
    assert catalog.problem("glyph:GibtEsNicht") and catalog.problem("app:nix") and catalog.problem("foo:Home") and catalog.problem("sys:nix")
    assert catalog.problem("Home", "blau") is None and catalog.problem("Home", "kein_schema")
    menu = {"VERTIKAL": {"g": {"label": "A", "icon": "app:system"}, "h": {"label": "B"}}}
    assert list(iter_references("sys_menudaten", menu)) == [("VERTIKAL.A", "app:system", None)]
    frame = {"ROOT": {"TAB_ELEMENTS": {"t": {"HEAD": "H", "ICON": "glyph:Image", "ICON_COLOR": "blau"}}}}
    assert list(iter_references("sys_framedaten", frame)) == [("TAB_ELEMENTS.H", "glyph:Image", "blau")]


def test_every_frame_field_is_a_field_the_guard_understands():
    import seed_icon_dialogs_v1 as seed

    for s in seed.control_specs():
        assert s["gruppe"] in {"ROOT", "DE-DE", "EN-US", "FILE", "APP"}, s["name"]
        if s["gruppe"] in ("DE-DE", "EN-US"):
            assert s["feld"] in {"LABEL", "TAGS", "STATUS", "VERSION"}, s["name"]
