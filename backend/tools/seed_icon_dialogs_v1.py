"""
Legt die Verwaltung der Icons an: Controls, Frame, View, Dialog, Dropdown `Icons::art` und den Menueeintrag (nur superadmin).

Spezifikation: docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 11 (Phase 4), Regel 1.25 / 2.15.

- Controls `SYS_*` (TABLE sys_icons; Namen nach Regel 1.10, bei vergebenem oder mehrfachem Feldnamen `SYS_<GRUPPE>_<FELD>`):
  Schluessel, Art, Kategorie, Aktiv, Bezeichnungen/Stichwoerter (DE/EN), Datei (Typ
  `icon_upload`), App-Icon (Buchstabe, Farbschema als Typ `icon_color` mit Quelle `scheme`).
- Schluessel und Art sind nach der Anlage unveraenderlich (CONTROL.IMMUTABLE); Hash, Format, Maße und Freigabefelder
  setzt der Schreib-Guard (`icon_service.guard_write`) und sind schreibgeschuetzt.
- Menueeintrag „Icons“ in Admin-Administration mit `roles: ["superadmin"]`.

Idempotent; vorhandene Controls werden nur bei geaenderter Konfiguration nachgezogen. Zusaetzlich bekommen die Basissaetze 555/666
von sys_icons die Gruppen und Vorlagen fuer die Neuanlage (Regel 1.13; der Standard-Seeder legt nur einen leeren Platzhalter an).
Aufruf aus backend/ (Dry-Run Standard):
  ..\\.venv\\Scripts\\python.exe tools\\seed_icon_dialogs_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\seed_icon_dialogs_v1.py --apply --confirm-backup --snapshot <Pfad.json>
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core import icon_records as ir  # noqa: E402
from app.core.pdvm_datetime import now_pdvm_str  # noqa: E402
from audit_system_data import U666, as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402
from seed_text_template_dialogs_v1 import BENUTZER_VIEW_UID, MENU_PARENT, MENU_UID, root_block, uid_for  # noqa: E402

TABLE = ir.ICON_TABLE
PREFIX = "SYS"  # Tabellenprefix von sys_icons (Regel 1.10)
# Felder, deren Name `SYS_<FELD>` schon anderweitig vergeben ist oder in mehreren Gruppen vorkommt, heissen `SYS_<GRUPPE>_<FELD>`
QUALIFIED_FIELDS = {"KEY", "HASH", "LABEL", "TAGS", "STATUS", "VERSION"}
KIND_DROPDOWN_NAME = "Icons::art"
KIND_DROPDOWN_UID = uid_for("dropdown", "icons_art")
CATEGORY_DROPDOWN = {"key": ir.category_dropdown_uid(), "feld": "", "table": "sys_dropdowndaten", "gruppe": ""}
KIND_DROPDOWN = {"key": KIND_DROPDOWN_UID, "feld": "", "table": "sys_dropdowndaten", "gruppe": ""}
KIND_LABELS = {
    "glyph": ("Glyph (Lucide)", "Glyph (Lucide)"),
    "app": ("App-Icon", "App icon"),
    "custom": ("Individuelles Icon", "Custom icon"),
    "scheme": ("Farbschema", "Color scheme"),
    "master": ("Master der App-Icons", "App icon master"),
    "letters": ("Buchstaben der App-Icons", "App icon letters"),
}
LANGUAGES = [("DE-DE", "Deutsch"), ("EN-US", "English")]
MENU_ITEM_SORT = 180
FRAME_NAME = "Icons Edit"
VIEW_NAME = "Icons"


def control_name(gruppe: str, feld: str) -> str:
    return f"{PREFIX}_{gruppe.replace('-', '_')}_{feld}" if feld in QUALIFIED_FIELDS else f"{PREFIX}_{feld}"


def control_specs() -> list[dict]:
    """Alle Controls: Name, Gruppe, Feld, Typ, Label, Eigenschaften, Tab, Reihenfolge."""
    rows = [
        ("ROOT", "KEY", "string", "Schlüssel", {"IMMUTABLE": True}, 1),
        ("ROOT", "KIND", "dropdown", "Art", {"IMMUTABLE": True, "DEFAULT": "custom", "CONFIGS": {"dropdown": KIND_DROPDOWN}}, 1),
        ("ROOT", "CATEGORY", "dropdown", "Kategorie", {"CONFIGS": {"dropdown": CATEGORY_DROPDOWN}}, 1),
        ("ROOT", "ACTIVE", "true_false", "Aktiv (wird verwendet)", {"DEFAULT": True}, 1),
        ("ROOT", "HASH", "string", "Inhalts-Hash", {"READ_ONLY": True}, 1),
        ("ROOT", "SOURCE", "string", "Quelle", {"READ_ONLY": True}, 1),
        ("ROOT", "LICENSE", "string", "Lizenz", {"READ_ONLY": True}, 1),
    ]
    for tab, (lang, _head) in enumerate(LANGUAGES, start=2):
        rows += [
            (lang, "LABEL", "string", "Bezeichnung", {}, tab),
            (lang, "TAGS", "string", "Stichwörter (Komma-getrennt)", {}, tab),
            (lang, "STATUS", "string", "Freigabestatus", {"READ_ONLY": True}, tab),
            (lang, "VERSION", "string", "Version", {"READ_ONLY": True}, tab),
        ]
    rows += [
        ("FILE", "DATA", "icon_upload", "Datei (SVG oder PNG)", {}, 4),
        ("FILE", "MONO", "true_false", "Einfarbig (Form wird in der Textfarbe gezeichnet)", {}, 4),
        ("FILE", "FORMAT", "string", "Format", {"READ_ONLY": True}, 4),
        ("FILE", "WIDTH", "string", "Breite (px)", {"READ_ONLY": True}, 4),
        ("FILE", "HEIGHT", "string", "Höhe (px)", {"READ_ONLY": True}, 4),
        ("FILE", "BYTES", "string", "Größe (Bytes)", {"READ_ONLY": True}, 4),
        ("APP", "LETTER", "string", "Buchstabe (A-Z, 0-9)", {}, 5),
        ("APP", "SCHEME", "icon_color", "Farbschema", {"CONFIGS": {"icon_color": {"source": "scheme"}}}, 5),
    ]
    out = []
    counters: dict[int, int] = {}
    for gruppe, feld, typ, label, props, tab in rows:
        counters[tab] = counters.get(tab, 0) + 10
        out.append({"name": control_name(gruppe, feld), "gruppe": gruppe, "feld": feld, "type": typ,
                    "label": label, "props": props, "tab": tab, "order": counters[tab]})
    return out


def build_control(mother: dict, spec: dict, uid: str, stamp: str) -> dict:
    ctrl = copy.deepcopy(mother)
    ctrl.pop("FELD", None)
    ctrl.update({"NAME": spec["name"], "FIELD": spec["feld"], "TYPE": spec["type"], "LABEL": spec["label"],
                 "TABLE": TABLE, "GRUPPE": spec["gruppe"]})
    ctrl.update(copy.deepcopy(spec["props"]))
    return {"ROOT": root_block("sys_control_dict", uid, spec["name"], stamp), "CONTROL": ctrl}


def wanted_properties(spec: dict) -> dict:
    return {"TYPE": spec["type"], "LABEL": spec["label"], "GRUPPE": spec["gruppe"], "TABLE": TABLE, **copy.deepcopy(spec["props"])}


def control_differs(row: dict, spec: dict) -> bool:
    ctrl = as_dict(row.get("CONTROL"))
    return any(ctrl.get(k) != v for k, v in wanted_properties(spec).items())


def build_kind_dropdown(stamp: str) -> dict:
    return {
        "ROOT": root_block("sys_dropdowndaten", KIND_DROPDOWN_UID, KIND_DROPDOWN_NAME, stamp, FIELD_KEY="icons_art",
                           RECORD_TYPE="dropdown_definition", DEFAULT_LANGUAGE="DE-DE", SUPPORTED_LANGUAGES=["DE-DE", "EN-US"]),
        "OPTIONS": {k: {"DE-DE": de, "EN-US": en} for k, (de, en) in KIND_LABELS.items()},
    }


TAB_ICONS = {  # Tab-Nummer -> Icon-Referenz (ICON in TAB_ELEMENTS)
    "frame": {1: "glyph:Image", 2: "glyph:Languages", 3: "glyph:Languages", 4: "glyph:FileImage", 5: "glyph:Palette"},
    "dialog": {1: "glyph:List", 2: "glyph:SquarePen"},
}


def apply_tab_icons(daten: dict, icons: dict) -> bool:
    """Setzt `ICON` an den Tab-Elementen (Nummer -> Referenz), sofern dort noch keines steht; liefert, ob etwas geaendert wurde."""
    changed = False
    for element in as_dict(as_dict(daten.get("ROOT")).get("TAB_ELEMENTS")).values():
        if isinstance(element, dict) and not element.get("ICON") and icons.get(element.get("TAB")):
            element["ICON"] = icons[element["TAB"]]
            changed = True
    return changed


def build_frame(frame_uid: str, control_uids: dict, stamp: str) -> dict:
    fields = {control_uids[s["name"]]: {"TAB": s["tab"], "DISPLAY_ORDER": s["order"]} for s in control_specs()}
    heads = [(1, "Icon", "ROOT")] + [(i, head, lang) for i, (lang, head) in enumerate(LANGUAGES, start=2)] + [
        (4, "Datei (individuell)", "FILE"), (5, "App-Icon", "APP")]
    return {
        "ROOT": {
            **root_block("sys_framedaten", frame_uid, FRAME_NAME, stamp),
            "TABS": len(heads), "TABLE": "", "EDIT_TYPE": "pdvm_edit", "FRAME_TYPE": "standard", "GO_NEW_SET": True,
            "ROOT_TABLE": TABLE,
            "TAB_ELEMENTS": {uid_for("frame-tab", f"{frame_uid}:{no}"): {"TAB": no, "HEAD": head, "GRUPPE": grp, "ICON": TAB_ICONS["frame"][no]}
                             for no, head, grp in heads},
        },
        "FIELDS": fields,
    }


def build_view(view_uid: str, control_uids: dict, benutzer_view: dict, stamp: str) -> dict:
    columns = ["KEY", "KIND", "CATEGORY", "ACTIVE", "SOURCE"]
    group = {control_uids[control_name("ROOT", feld)]: {"show": True, "display_order": order * 10}
             for order, feld in enumerate(columns, start=1)}
    return {
        "ROOT": {
            **root_block("sys_viewdaten", view_uid, VIEW_NAME, stamp),
            "TABLE": TABLE, "NO_DATA": False, "ALLOW_SORT": True, "ALLOW_FILTER": True,
            "HEADER_TEXT": VIEW_NAME, "PROJECTION_MODE": "standard", "DEFAULT_SORT_COLUMN": "", "DEFAULT_SORT_REVERSE": False,
        },
        "**SYSTEM": copy.deepcopy(benutzer_view.get("**SYSTEM", {})),
        TABLE.upper(): group,
    }


def build_dialog(dialog_uid: str, view_uid: str, frame_uid: str, stamp: str) -> dict:
    tab = {"OPEN_EDIT": "double_click", "SELECTION_MODE": "single", "TABLE": TABLE, "EDIT_TYPE": "pdvm_edit"}
    return {"ROOT": {
        **root_block("sys_dialogdaten", dialog_uid, VIEW_NAME, stamp),
        "TABS": 2, "TABLE": TABLE, "HEADER": VIEW_NAME, "EDIT_TYPE": "pdvm_edit", "OPEN_EDIT": "double_click",
        "GO_NEW_SET": True, "SHOW_TABLE": False, "DIALOG_TYPE": "norm", "SELECTION_MODE": "single",
        "TAB_ELEMENTS": {
            "TAB_01": {"TAB": 1, "GUID": view_uid, "HEAD": "Übersicht", "MODULE": "view", "ICON": TAB_ICONS["dialog"][1], **tab},
            "TAB_02": {"TAB": 2, "GUID": frame_uid, "HEAD": "Bearbeiten", "MODULE": "edit", "ICON": TAB_ICONS["dialog"][2], **tab},
        },
    }}


ROOT_DEFAULTS = {"KEY": "", "KIND": "custom", "CATEGORY": "", "ACTIVE": True, "HASH": "", "SOURCE": "upload", "LICENSE": ""}
LANGUAGE_TEMPLATE = {"LABEL": "", "TAGS": [], "STATUS": "", "VERSION": "", "APPROVED_BY": "", "APPROVED_AT": ""}
GROUP_TEMPLATES = {
    "DE-DE": LANGUAGE_TEMPLATE,
    "EN-US": LANGUAGE_TEMPLATE,
    "FILE": {"FORMAT": "", "DATA": "", "MONO": False, "WIDTH": 0, "HEIGHT": 0, "BYTES": 0},
    "APP": {"LETTER": "", "SCHEME": ""},
}


def needs_base_templates(d555: dict, d666: dict) -> bool:
    templates = as_dict(d666.get("TEMPLATES"))
    return "TEMPLATES" in d555 or any(g not in d555 for g in GROUP_TEMPLATES) or any(g not in templates for g in GROUP_TEMPLATES)


def build_base_templates(d555: dict, d666: dict) -> tuple[dict, dict]:
    """Basissaetze fuer die Neuanlage (Regel 1.13): 555 traegt ROOT-Vorgaben und die leeren Gruppen, 666.TEMPLATES die
    gleichnamigen Vorlagen (TABLE_INFO bleibt erhalten). Der Platzhalter `TEMPLATES: {}` des Standard-Seeders entfaellt."""
    new555 = copy.deepcopy(d555)
    new555.pop("TEMPLATES", None)
    new555.setdefault("ROOT", {}).update({k: v for k, v in ROOT_DEFAULTS.items() if k not in new555.get("ROOT", {})})
    for group in GROUP_TEMPLATES:
        new555.setdefault(group, {})
    new666 = copy.deepcopy(d666)
    templates = new666.setdefault("TEMPLATES", {})
    for group, template in GROUP_TEMPLATES.items():
        templates.setdefault(group, copy.deepcopy(template))
    return new555, new666


def build_menu_item(dialog_uid: str) -> dict:
    return {
        "icon": "glyph:Palette", "type": "BUTTON", "label": "Icons",
        "command": {"params": {"table": TABLE, "dialog_guid": dialog_uid}, "handler": "go_pdvm_dialog"},
        "enabled": True, "visible": True, "sort_order": MENU_ITEM_SORT, "parent_guid": MENU_PARENT,
        "tooltip": "Icons des Systems verwalten (Katalog, App-Icons, eigene Dateien).", "roles": ["superadmin"],
    }


async def run(args) -> int:
    stamp = now_pdvm_str()
    system = await connect(load_env_url(), "pdvm_system", read_only=not args.apply)
    try:
        writes: list[tuple[str, tuple]] = []
        log: list[str] = []
        before: dict = {}

        async def missing(table: str, uid: str) -> bool:
            return not await system.fetchval(f"select 1 from {table} where uid = $1::uuid", uid)

        def insert(table: str, uid: str, name: str, daten: dict, what: str) -> None:
            writes.append((f"insert into {table} (uid, name, daten, historisch, link_uid) values ($1::uuid, $2, $3::jsonb, 0, $1::uuid)",
                           (uid, name, json.dumps(daten, ensure_ascii=False))))
            log.append(what)

        mother = as_dict(await system.fetchval("select daten from sys_control_dict where uid = $1::uuid", U666))["CONTROL"]
        existing = {r["name"]: str(r["uid"]) for r in await system.fetch("select uid, name from sys_control_dict")}
        control_uids: dict[str, str] = {}
        for spec in control_specs():
            uid = uid_for("control", spec["name"])
            control_uids[spec["name"]] = uid
            if spec["name"] in existing and existing[spec["name"]] != uid:
                raise SystemExit(f"Controlname {spec['name']} ist bereits mit anderer UID vergeben")
            if spec["name"] not in existing:
                insert("sys_control_dict", uid, spec["name"], build_control(mother, spec, uid, stamp), f"Control {spec['name']}")
                continue
            row = as_dict(await system.fetchval("select daten from sys_control_dict where uid = $1::uuid", uid))
            if control_differs(row, spec):
                before.setdefault("controls", {})[uid] = copy.deepcopy(row)
                row.setdefault("CONTROL", {}).update(wanted_properties(spec))
                row.setdefault("ROOT", {})["SELF_MODIFIED_AT"] = stamp
                writes.append(("update sys_control_dict set daten=$1::jsonb, modified_at=now() where uid=$2::uuid",
                               (json.dumps(row, ensure_ascii=False), uid)))
                log.append(f"Control {spec['name']}: Konfiguration nachgezogen")

        if await missing("sys_dropdowndaten", KIND_DROPDOWN_UID):
            insert("sys_dropdowndaten", KIND_DROPDOWN_UID, KIND_DROPDOWN_NAME, build_kind_dropdown(stamp), f"Dropdown {KIND_DROPDOWN_NAME}")

        frame_uid, view_uid, dialog_uid, menu_item_uid = (uid_for(k, TABLE) for k in ("frame", "view", "dialog", "menu"))
        benutzer_view = as_dict(await system.fetchval("select daten from sys_viewdaten where uid = $1::uuid", BENUTZER_VIEW_UID))
        if await missing("sys_framedaten", frame_uid):
            insert("sys_framedaten", frame_uid, FRAME_NAME, build_frame(frame_uid, control_uids, stamp), f"Frame {FRAME_NAME}")
        if await missing("sys_viewdaten", view_uid):
            insert("sys_viewdaten", view_uid, VIEW_NAME, build_view(view_uid, control_uids, benutzer_view, stamp), f"View {VIEW_NAME}")
        if await missing("sys_dialogdaten", dialog_uid):
            insert("sys_dialogdaten", dialog_uid, VIEW_NAME, build_dialog(dialog_uid, view_uid, frame_uid, stamp), f"Dialog {VIEW_NAME}")

        for table, uid, key, name in (("sys_framedaten", frame_uid, "frame", FRAME_NAME), ("sys_dialogdaten", dialog_uid, "dialog", VIEW_NAME)):
            existing_row = await system.fetchval(f"select daten from {table} where uid = $1::uuid", uid)
            if existing_row is None:
                continue
            daten = as_dict(existing_row)
            original = copy.deepcopy(daten)
            if apply_tab_icons(daten, TAB_ICONS[key]):
                before.setdefault(table, {})[uid] = original
                daten["ROOT"]["SELF_MODIFIED_AT"] = stamp
                writes.append((f"update {table} set daten=$1::jsonb, modified_at=now() where uid=$2::uuid",
                               (json.dumps(daten, ensure_ascii=False), uid)))
                log.append(f"{table} {name}: Tab-Icons")

        d555 = as_dict(await system.fetchval(f"select daten from {TABLE} where uid = '55555555-5555-5555-5555-555555555555'::uuid"))
        d666 = as_dict(await system.fetchval(f"select daten from {TABLE} where uid = $1::uuid", U666))
        if needs_base_templates(d555, d666):
            new555, new666 = build_base_templates(d555, d666)
            before["templates"] = {"555": copy.deepcopy(d555), "666": copy.deepcopy(d666)}
            for uid, daten in (("55555555-5555-5555-5555-555555555555", new555), (U666, new666)):
                daten.setdefault("ROOT", {})["SELF_MODIFIED_AT"] = stamp
                writes.append((f"update {TABLE} set daten=$1::jsonb, modified_at=now() where uid=$2::uuid",
                               (json.dumps(daten, ensure_ascii=False), uid)))
            log.append("Basissätze 555/666 von sys_icons (Gruppen und Vorlagen für die Neuanlage)")

        menu = as_dict(await system.fetchval("select daten from sys_menudaten where uid = $1::uuid", MENU_UID))
        if menu_item_uid not in menu.get("GRUND", {}):
            before["menu"] = copy.deepcopy(menu)
            menu.setdefault("GRUND", {})[menu_item_uid] = build_menu_item(dialog_uid)
            menu["ROOT"]["SELF_MODIFIED_AT"] = stamp
            writes.append(("update sys_menudaten set daten=$1::jsonb, modified_at=now() where uid=$2::uuid",
                           (json.dumps(menu, ensure_ascii=False), MENU_UID)))
            log.append("Menü Icons (nur superadmin)")

        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {len(writes)} Schreibvorgang/-vorgaenge")
        for line in log:
            print(f"  {line}")
        if not args.apply or not writes:
            return 0
        Path(args.snapshot).write_text(json.dumps(before, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        async with system.transaction():
            for sql, params in writes:
                await system.execute(sql, *params)
        print(f"Snapshot: {args.snapshot}")
        return 0
    finally:
        await system.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true")
    ap.add_argument("--snapshot", help="Pfad fuer den Snapshot der geaenderten Saetze (ausserhalb des Repositorys)")
    args = ap.parse_args()
    if args.apply and not (args.confirm_backup and args.snapshot):
        raise SystemExit("--apply verlangt --confirm-backup und --snapshot")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
