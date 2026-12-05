"""
Verwaltungsdialoge der Berechtigungen (Berechtigungskonzept Phase 5): Controls, Dropdowns, Frames, Views, Dialoge und Menueeintraege.

Spezifikation: docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md, Abschnitt 8 (Phase 5), Regel 1.26 / 2.15 / 2.16.

Dialoge (alle im Menue `Admin-Administration` unter „Berechtigungen“; Felder und Layout stehen in Controls und Frames, nicht im Code):
- Benutzerrechte   `asy_rechte`          Mandantenrollen und Profile je Benutzer (Recht admin.benutzer; ein Admin sieht nur den eigenen Mandanten)
- Zugriffsprofile  `msy_security`        Profile des Mandanten mit Berechtigungsliste, Recht, Stufe und Datenbereich (Recht admin.profile)
- Profilvorlagen   `sys_zugriffsprofile` nur superadmin
- Rechte           `sys_rechte`          nur superadmin
- Rollen           `sys_rollen`          nur superadmin (Rechte der Rolle als Zuordnung)
- Anwendungen      `sys_anwendungen`     nur superadmin
- Mandantenfreigabe: Reiter „Zugriff“ im Frame `Mandanten Edit` (CONFIG.APPS, START_MENU, ACCESS_MODE; nur superadmin)
- Benutzerliste: Spalte „Aktiviert“ (Konto mit Passwort) in der View `Benutzerdaten`
Die Dimensionen (`sys_dimensionen`) bleiben im JSON-Dialog der Systemtabellen.

Neue Controltypen (Frontend `PdvmAccessControls`): `access_picker`, `access_map`, `grant_list`, `string_list`; Auswahllisten aus
`GET /api/access/catalog/{quelle}`. Neuanlage im generischen Dialog gibt es nur fuer Profile des Mandanten (Katalogsaetze und Rechtesaetze
entstehen ueber Seed bzw. mit dem Benutzer).

Idempotent; vorhandene Controls werden bei geaenderter Konfiguration nachgezogen, vorhandene Frames/Views/Dialoge bleiben. Dry-Run Standard.
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\seed_access_dialogs_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\seed_access_dialogs_v1.py --apply --confirm-backup --snapshot <Pfad.json>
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

from app.core.mandant_record_rules import MANDANT_FRAME_GUID  # noqa: E402
from app.core.pdvm_datetime import now_pdvm_str  # noqa: E402
from audit_system_data import U666, as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402
from seed_text_template_dialogs_v1 import BENUTZER_VIEW_UID, MENU_UID, root_block, uid_for  # noqa: E402

LANGUAGES = ("DE-DE", "EN-US")
SUBMENU_KEY = "berechtigungen"
SUBMENU_SORT = 190
STATIC_DROPDOWNS = {
    "rechte_art": ("Rechte::art", {"app": ("Anwendung", "Application"), "funktion": ("Funktion", "Function"), "daten": ("Daten", "Data")}),
    "rollen_bereich": ("Rollen::bereich", {"system": ("System (global)", "System (global)"), "mandant": ("Mandant", "Tenant")}),
    "anwendung_art": ("Anwendungen::art", {"app": ("Anwendung", "Application"), "start": ("Startmenü", "Start menu")}),
    "zugriffsmodus": ("Zugriffsmodus", {"off": ("aus (keine Prüfung)", "off (no check)"),
                                        "audit": ("protokollieren (audit)", "log only (audit)"),
                                        "enforce": ("erzwingen (enforce)", "enforce")}),
}
ROLES_PICKER = {"access_picker": {"source": "roles_all"}}


def dd(name: str) -> dict:
    return {"dropdown": {"key": uid_for("dropdown", name), "feld": "", "table": "sys_dropdowndaten", "gruppe": ""}}


def labels(tab: int = 3, group_label: str = "Bezeichnung") -> list[tuple]:
    return [("DE-DE", "LABEL", "string", f"{group_label} (Deutsch)", {}, tab), ("EN-US", "LABEL", "string", f"{group_label} (English)", {}, tab)]


# Dialoge: key, Tabelle, Titel, Tooltip, Reiter, Spalten der View, Controls (Gruppe, Feld, Typ, Label, Eigenschaften, Reiter), Menue
DIALOGS = [
    {
        "key": "benutzerrechte", "table": "asy_rechte", "title": "Benutzerrechte",
        "tooltip": "Mandantenrollen und Zugriffsprofile der Benutzer des angemeldeten Mandanten vergeben.",
        "tabs": [(1, "Benutzer", "ACCESS")], "columns": [("ROOT", "KEY"), ("ROOT", "ACTIVE")],
        "fields": [
            ("ROOT", "KEY", "string", "Benutzer", {"READ_ONLY": True}, 1),
            ("ROOT", "ACTIVE", "true_false", "Aktiv (wird verwendet)", {}, 1),
            ("ACCESS", "ROLES", "access_picker", "Rollen im Mandanten", {"CONFIGS": {"access_picker": {"source": "roles_mandant"}}}, 1),
            ("ACCESS", "PROFILES", "access_picker", "Zugriffsprofile", {"CONFIGS": {"access_picker": {"source": "profiles"}}}, 1),
        ],
        "menu": {"label": "Benutzerrechte", "icon": "glyph:Users", "sort": 10, "right": "admin.benutzer"},
    },
    {
        "key": "zugriffsprofile", "table": "msy_security", "title": "Zugriffsprofile",
        "tooltip": "Zugriffsprofile des Mandanten: Berechtigungen mit Recht, Stufe und Datenbereich.",
        "tabs": [(1, "Profil", "ROOT"), (2, "Berechtigungen", "GRANTS"), (3, "Bezeichnung", "DE-DE")],
        "columns": [("ROOT", "KEY"), ("ROOT", "SOURCE")], "go_new_set": True,
        "fields": [
            ("ROOT", "KEY", "string", "Schlüssel", {}, 1),
            ("ROOT", "SOURCE", "string", "Herkunft", {"READ_ONLY": True}, 1),
            ("ROOT", "SOURCE_TEMPLATE", "string", "Vorlage", {"READ_ONLY": True}, 1),
            ("GRANTS", "GRANTS", "grant_list", "Berechtigungen", {}, 2),
            *labels(),
        ],
        "menu": {"label": "Zugriffsprofile", "icon": "glyph:ShieldCheck", "sort": 20, "right": "admin.profile"},
    },
    {
        "key": "profilvorlagen", "table": "sys_zugriffsprofile", "title": "Profilvorlagen",
        "tooltip": "Profilvorlagen des Systems (werden bei der Mandantenwahl in die Mandanten kopiert).",
        "tabs": [(1, "Vorlage", "ROOT"), (2, "Berechtigungen", "GRANTS"), (3, "Bezeichnung", "DE-DE")],
        "columns": [("ROOT", "KEY"), ("ROOT", "ACTIVE")],
        "fields": [
            ("ROOT", "KEY", "string", "Schlüssel", {"IMMUTABLE": True}, 1),
            ("ROOT", "ACTIVE", "true_false", "Aktiv (wird verwendet)", {}, 1),
            ("GRANTS", "GRANTS", "grant_list", "Berechtigungen", {}, 2),
            *labels(),
        ],
        "menu": {"label": "Profilvorlagen", "icon": "glyph:Copy", "sort": 30, "roles": ["superadmin"]},
    },
    {
        "key": "rechte", "table": "sys_rechte", "title": "Rechte",
        "tooltip": "Rechtekatalog: Schlüssel, Art und die Tabellen, die an einem Recht hängen.",
        "tabs": [(1, "Recht", "ROOT"), (2, "Bezeichnung", "DE-DE")], "columns": [("ROOT", "KEY"), ("ROOT", "KIND"), ("ROOT", "ACTIVE")],
        "fields": [
            ("ROOT", "KEY", "string", "Schlüssel", {"IMMUTABLE": True}, 1),
            ("ROOT", "KIND", "dropdown", "Art", {"CONFIGS": dd("rechte_art")}, 1),
            ("ROOT", "ACTIVE", "true_false", "Aktiv (wird verwendet)", {}, 1),
            ("ROOT", "TABLES", "string_list", "Tabellen des Rechts", {}, 1),
            *labels(2),
        ],
        "menu": {"label": "Rechte", "icon": "glyph:KeyRound", "sort": 40, "roles": ["superadmin"]},
    },
    {
        "key": "rollen", "table": "sys_rollen", "title": "Rollen",
        "tooltip": "Rollenkatalog: Geltungsbereich, wer die Rolle vergeben darf, eingeschlossene Rollen und Rechte der Rolle.",
        "tabs": [(1, "Rolle", "ROOT"), (2, "Rechte", "RIGHTS"), (3, "Bezeichnung", "DE-DE")],
        "columns": [("ROOT", "KEY"), ("ROOT", "SCOPE"), ("ROOT", "ACTIVE")],
        "fields": [
            ("ROOT", "KEY", "string", "Schlüssel", {"IMMUTABLE": True}, 1),
            ("ROOT", "SCOPE", "dropdown", "Geltungsbereich", {"CONFIGS": dd("rollen_bereich")}, 1),
            ("ROOT", "ACTIVE", "true_false", "Aktiv (wird verwendet)", {}, 1),
            ("ROOT", "DELEGABLE_BY", "access_picker", "Darf vergeben werden von", {"CONFIGS": ROLES_PICKER}, 1),
            ("ROOT", "IMPLIES", "access_picker", "Schließt Rollen ein", {"CONFIGS": ROLES_PICKER}, 1),
            ("RIGHTS", "RIGHTS", "access_map", "Rechte der Rolle", {"CONFIGS": {"access_map": {"source": "rights", "kind": "level"}}}, 2),
            *labels(),
        ],
        "menu": {"label": "Rollen", "icon": "glyph:UserCog", "sort": 50, "roles": ["superadmin"]},
    },
    {
        "key": "anwendungen", "table": "sys_anwendungen", "title": "Anwendungen",
        "tooltip": "Anwendungskatalog: Menü, Sortierung und Standardfreigabe der Anwendungen.",
        "tabs": [(1, "Anwendung", "ROOT"), (2, "Bezeichnung", "DE-DE")], "columns": [("ROOT", "KEY"), ("ROOT", "KIND"), ("ROOT", "ACTIVE")],
        "fields": [
            ("ROOT", "KEY", "string", "Schlüssel", {"IMMUTABLE": True}, 1),
            ("ROOT", "KIND", "dropdown", "Art", {"IMMUTABLE": True, "CONFIGS": dd("anwendung_art")}, 1),
            ("ROOT", "MENU", "go_select_view", "Menü", {"CONFIGS": {"go_select_view": {"table": "sys_menudaten"}}}, 1),
            ("ROOT", "SORT", "number", "Sortierung", {}, 1),
            ("ROOT", "DEFAULT_ENABLED", "true_false", "Standardmäßig für Mandanten freigegeben", {}, 1),
            ("ROOT", "ACTIVE", "true_false", "Aktiv (wird verwendet)", {}, 1),
            ("ROOT", "RIGHT", "string", "Recht", {"READ_ONLY": True}, 1),
            *labels(2),
        ],
        "menu": {"label": "Anwendungen", "icon": "glyph:LayoutGrid", "sort": 60, "roles": ["superadmin"]},
    },
]

# Reiter „Zugriff“ im Frame der Mandanten (Mandantenfreigabe): Gruppe, Feld, Typ, Label, Eigenschaften, Reiter, Reihenfolge
MANDANT_FIELDS = [
    ("CONFIG", "APPS", "access_map", "Freigegebene Anwendungen", {"CONFIGS": {"access_map": {"source": "apps", "kind": "bool"}}}, 5, 10),
    ("CONFIG", "START_MENU", "go_select_view", "Startmenü (leer = Standard)", {"CONFIGS": {"go_select_view": {"table": "sys_menudaten"}}}, 5, 20),
    ("CONFIG", "ACCESS_MODE", "dropdown", "Zugriffsmodus", {"CONFIGS": dd("zugriffsmodus")}, 5, 30),
]
MANDANT_TAB = ("Zugriff", "CONFIG", 5)
ACTIVATED_COLUMN_UID = uid_for("viewcolumn", "benutzer-aktiviert")
ACTIVATED_COLUMN = {
    "feld": "ACTIVATED", "show": True, "type": "true_false", "label": "Aktiviert", "table": "asy_benutzer", "gruppe": "SYSTEM", "default": "",
    "dropdown": None, "sortable": True, "filterType": "contains", "searchable": True, "expert_mode": True, "control_type": "base",
    "expert_order": 6, "display_order": 6, "sortDirection": "asc", "sortByOriginal": False,
}


def key_of(table: str, gruppe: str, feld: str) -> tuple:
    return (table, gruppe, feld)


def control_specs() -> list[dict]:
    """Controls ohne Namen; `allocate_names` vergibt sie nach Regel 1.10."""
    out = []
    for dialog in DIALOGS:
        for order, (gruppe, feld, typ, label, props, tab) in enumerate(dialog["fields"], start=1):
            out.append({"table": dialog["table"], "gruppe": gruppe, "feld": feld, "type": typ, "label": label, "props": props,
                        "tab": tab, "order": order * 10, "dialog": dialog["key"]})
    for gruppe, feld, typ, label, props, tab, order in MANDANT_FIELDS:
        out.append({"table": "asy_mandanten", "gruppe": gruppe, "feld": feld, "type": typ, "label": label, "props": props,
                    "tab": tab, "order": order, "dialog": "mandanten"})
    return out


def allocate_names(specs: list[dict], taken: dict) -> dict:
    """Namen nach Regel 1.10: `<PREFIX>_<FELD>`, bei Kollision `<PREFIX>_<GRUPPE>_<FELD>`, dann mit Zaehler `_2`, `_3`.

    `taken` sind die vorhandenen Controls: Name -> (Tabelle, Gruppe, Feld). Ein vorhandener Name gehoert uns nur, wenn Tabelle, Gruppe und
    Feld uebereinstimmen (eigener Lauf davor), sonst ist er fremd. Bei gleicher Reihenfolge der Specs und gleichem Bestand ist die Vergabe stabil.
    Liefert (Tabelle, Gruppe, Feld) -> Name.
    """
    claimed: set[str] = set()
    names: dict = {}
    for spec in specs:
        prefix = spec["table"].split("_")[0].upper()
        field = spec["feld"].upper()
        group = spec["gruppe"].replace(".", "_").replace("-", "_").strip("_").upper()
        mine = (spec["table"].lower(), spec["gruppe"].upper(), field)

        def free(candidate: str) -> bool:
            return candidate not in claimed and (candidate not in taken or taken[candidate] == mine)

        name = next((c for c in (f"{prefix}_{field}", f"{prefix}_{group}_{field}") if free(c)), None)
        counter = 2
        while name is None:
            candidate = f"{prefix}_{group}_{field}_{counter}"
            name = candidate if free(candidate) else None
            counter += 1
        claimed.add(name)
        spec["name"] = name
        names[key_of(spec["table"], spec["gruppe"], spec["feld"])] = name
    return names


def build_control(mother: dict, spec: dict, uid: str, stamp: str) -> dict:
    ctrl = copy.deepcopy(mother)
    ctrl.pop("FELD", None)
    ctrl.update({"NAME": spec["name"], "FIELD": spec["feld"], "TYPE": spec["type"], "LABEL": spec["label"],
                 "TABLE": spec["table"], "GRUPPE": spec["gruppe"]})
    ctrl.update(copy.deepcopy(spec["props"]))
    return {"ROOT": root_block("sys_control_dict", uid, spec["name"], stamp), "CONTROL": ctrl}


def wanted_properties(spec: dict) -> dict:
    return {"TYPE": spec["type"], "LABEL": spec["label"], "GRUPPE": spec["gruppe"], "TABLE": spec["table"], **copy.deepcopy(spec["props"])}


def control_differs(row: dict, spec: dict) -> bool:
    ctrl = as_dict(row.get("CONTROL"))
    return any(ctrl.get(k) != v for k, v in wanted_properties(spec).items())


def build_dropdown(key: str, stamp: str) -> dict:
    name, options = STATIC_DROPDOWNS[key]
    uid = uid_for("dropdown", key)
    return {
        "ROOT": root_block("sys_dropdowndaten", uid, name, stamp, FIELD_KEY=key, RECORD_TYPE="dropdown_definition",
                           DEFAULT_LANGUAGE="DE-DE", SUPPORTED_LANGUAGES=list(LANGUAGES)),
        "OPTIONS": {k: {"DE-DE": de, "EN-US": en} for k, (de, en) in options.items()},
    }


def build_frame(dialog: dict, frame_uid: str, control_uids: dict, stamp: str) -> dict:
    fields = {control_uids[key_of(dialog["table"], g, f)]: {"TAB": tab, "DISPLAY_ORDER": order * 10}
              for order, (g, f, _t, _l, _p, tab) in enumerate(dialog["fields"], start=1)}
    return {
        "ROOT": {
            **root_block("sys_framedaten", frame_uid, f"{dialog['title']} Edit", stamp),
            "TABS": len(dialog["tabs"]), "TABLE": "", "EDIT_TYPE": "pdvm_edit", "FRAME_TYPE": "standard", "GO_NEW_SET": bool(dialog.get("go_new_set")),
            "ROOT_TABLE": dialog["table"],
            "TAB_ELEMENTS": {uid_for("frame-tab", f"{frame_uid}:{no}"): {"TAB": no, "HEAD": head, "GRUPPE": grp} for no, head, grp in dialog["tabs"]},
        },
        "FIELDS": fields,
    }


def build_view(dialog: dict, view_uid: str, control_uids: dict, benutzer_view: dict, stamp: str) -> dict:
    group = {control_uids[key_of(dialog["table"], g, f)]: {"show": True, "display_order": order * 10}
             for order, (g, f) in enumerate(dialog["columns"], start=1)}
    return {
        "ROOT": {
            **root_block("sys_viewdaten", view_uid, dialog["title"], stamp),
            "TABLE": dialog["table"], "NO_DATA": False, "ALLOW_SORT": True, "ALLOW_FILTER": True, "HEADER_TEXT": dialog["title"],
            "PROJECTION_MODE": "standard", "DEFAULT_SORT_COLUMN": "", "DEFAULT_SORT_REVERSE": False,
        },
        "**SYSTEM": copy.deepcopy(benutzer_view.get("**SYSTEM", {})),
        dialog["table"].upper(): group,
    }


def build_dialog(dialog: dict, dialog_uid: str, view_uid: str, frame_uid: str, stamp: str) -> dict:
    table = dialog["table"]
    tab = {"OPEN_EDIT": "double_click", "SELECTION_MODE": "single", "TABLE": table, "EDIT_TYPE": "pdvm_edit"}
    return {"ROOT": {
        **root_block("sys_dialogdaten", dialog_uid, dialog["title"], stamp),
        "TABS": 2, "TABLE": table, "HEADER": dialog["title"], "EDIT_TYPE": "pdvm_edit", "OPEN_EDIT": "double_click",
        "GO_NEW_SET": bool(dialog.get("go_new_set")), "SHOW_TABLE": False, "DIALOG_TYPE": "norm", "SELECTION_MODE": "single",
        "TAB_ELEMENTS": {
            "TAB_01": {"TAB": 1, "GUID": view_uid, "HEAD": "Übersicht", "MODULE": "view", "ICON": "glyph:List", **tab},
            "TAB_02": {"TAB": 2, "GUID": frame_uid, "HEAD": "Bearbeiten", "MODULE": "edit", "ICON": "glyph:SquarePen", **tab},
        },
    }}


def menu_items(dialog_uids: dict) -> dict:
    """Untermenue „Berechtigungen“ und je Dialog ein Eintrag (Recht am Eintrag bzw. Rolle superadmin)."""
    submenu_uid = uid_for("menu", SUBMENU_KEY)
    items = {submenu_uid: {
        "type": "SUBMENU", "label": "Berechtigungen", "icon": "glyph:ShieldCheck", "enabled": True, "visible": True,
        "sort_order": SUBMENU_SORT, "parent_guid": None, "tooltip": "Rechte, Rollen, Profile und Anwendungen verwalten.",
    }}
    for dialog in DIALOGS:
        meta = dialog["menu"]
        item = {
            "type": "BUTTON", "label": meta["label"], "icon": meta["icon"], "enabled": True, "visible": True, "sort_order": meta["sort"],
            "parent_guid": submenu_uid, "tooltip": dialog["tooltip"],
            "command": {"handler": "go_pdvm_dialog", "params": {"table": dialog["table"], "dialog_guid": dialog_uids[dialog["key"]]}},
        }
        if meta.get("right"):
            item.update({"right": meta["right"], "level": "r"})
        if meta.get("roles"):
            item["roles"] = meta["roles"]
        items[uid_for("menu", dialog["key"])] = item
    return items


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

        def update(table: str, uid: str, daten: dict, what: str) -> None:
            writes.append((f"update {table} set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", (json.dumps(daten, ensure_ascii=False), uid)))
            log.append(what)

        mother = as_dict(await system.fetchval("select daten from sys_control_dict where uid = $1::uuid", U666))["CONTROL"]
        existing = {r["name"]: str(r["uid"]) for r in await system.fetch("select uid, name from sys_control_dict")}
        taken = {r["name"]: (str(r["t"] or "").lower(), str(r["g"] or "").upper(), str(r["f"] or "").upper()) for r in await system.fetch(
            "select name, daten->'CONTROL'->>'TABLE' t, daten->'CONTROL'->>'GRUPPE' g, daten->'CONTROL'->>'FIELD' f from sys_control_dict")}
        specs = control_specs()
        allocate_names(specs, taken)
        control_uids: dict = {}
        for spec in specs:
            uid = uid_for("control", spec["name"])
            control_uids[key_of(spec["table"], spec["gruppe"], spec["feld"])] = uid
            if spec["name"] not in existing:
                insert("sys_control_dict", uid, spec["name"], build_control(mother, spec, uid, stamp), f"Control {spec['name']}")
                continue
            row = as_dict(await system.fetchval("select daten from sys_control_dict where uid = $1::uuid", uid))
            if control_differs(row, spec):
                before.setdefault("controls", {})[uid] = copy.deepcopy(row)
                row.setdefault("CONTROL", {}).update(wanted_properties(spec))
                row.setdefault("ROOT", {})["SELF_MODIFIED_AT"] = stamp
                update("sys_control_dict", uid, row, f"Control {spec['name']}: Konfiguration nachgezogen")

        for key in STATIC_DROPDOWNS:
            uid = uid_for("dropdown", key)
            if await missing("sys_dropdowndaten", uid):
                insert("sys_dropdowndaten", uid, STATIC_DROPDOWNS[key][0], build_dropdown(key, stamp), f"Dropdown {STATIC_DROPDOWNS[key][0]}")

        benutzer_view = as_dict(await system.fetchval("select daten from sys_viewdaten where uid = $1::uuid", BENUTZER_VIEW_UID))
        dialog_uids: dict[str, str] = {}
        for dialog in DIALOGS:
            frame_uid, view_uid, dialog_uid = (uid_for(k, dialog["table"]) for k in ("frame", "view", "dialog"))
            dialog_uids[dialog["key"]] = dialog_uid
            if await missing("sys_framedaten", frame_uid):
                insert("sys_framedaten", frame_uid, f"{dialog['title']} Edit", build_frame(dialog, frame_uid, control_uids, stamp), f"Frame {dialog['title']}")
            if await missing("sys_viewdaten", view_uid):
                insert("sys_viewdaten", view_uid, dialog["title"], build_view(dialog, view_uid, control_uids, benutzer_view, stamp), f"View {dialog['title']}")
            if await missing("sys_dialogdaten", dialog_uid):
                insert("sys_dialogdaten", dialog_uid, dialog["title"], build_dialog(dialog, dialog_uid, view_uid, frame_uid, stamp), f"Dialog {dialog['title']}")

        # Mandantenfreigabe: Reiter „Zugriff“ im Frame der Mandanten
        frame = as_dict(await system.fetchval("select daten from sys_framedaten where uid = $1::uuid", MANDANT_FRAME_GUID))
        new_frame, changed = copy.deepcopy(frame), False
        for gruppe, feld, _t, _l, _p, tab, order in MANDANT_FIELDS:
            uid = control_uids[key_of("asy_mandanten", gruppe, feld)]
            if uid not in new_frame.setdefault("FIELDS", {}):
                new_frame["FIELDS"][uid] = {"TAB": tab, "DISPLAY_ORDER": order}
                changed = True
        head, group, number = MANDANT_TAB
        tabs = new_frame["ROOT"].setdefault("TAB_ELEMENTS", {})
        if not any(as_dict(t).get("TAB") == number for t in tabs.values()):
            tabs[uid_for("frame-tab", f"{MANDANT_FRAME_GUID}:{number}")] = {"TAB": number, "HEAD": head, "GRUPPE": group}
            new_frame["ROOT"]["TABS"] = max(int(new_frame["ROOT"].get("TABS") or 0), number)
            changed = True
        if changed:
            before["mandant_frame"] = frame
            new_frame["ROOT"]["SELF_MODIFIED_AT"] = stamp
            update("sys_framedaten", MANDANT_FRAME_GUID, new_frame, "Frame Mandanten Edit: Reiter Zugriff (Mandantenfreigabe)")

        # Benutzerliste: Spalte „Aktiviert“
        if ACTIVATED_COLUMN_UID not in as_dict(benutzer_view.get("ASY_BENUTZER")):
            before["benutzer_view"] = copy.deepcopy(benutzer_view)
            new_view = copy.deepcopy(benutzer_view)
            new_view["ASY_BENUTZER"][ACTIVATED_COLUMN_UID] = copy.deepcopy(ACTIVATED_COLUMN)
            new_view["ROOT"]["SELF_MODIFIED_AT"] = stamp
            update("sys_viewdaten", BENUTZER_VIEW_UID, new_view, "View Benutzerdaten: Spalte Aktiviert")

        # Menue
        menu = as_dict(await system.fetchval("select daten from sys_menudaten where uid = $1::uuid", MENU_UID))
        wanted = menu_items(dialog_uids)
        group_items = menu.setdefault("GRUND", {})
        new_items = {uid: item for uid, item in wanted.items() if uid not in group_items}
        if new_items:
            before["menu"] = copy.deepcopy(menu)
            group_items.update(new_items)
            menu["ROOT"]["SELF_MODIFIED_AT"] = stamp
            update("sys_menudaten", MENU_UID, menu, f"Menü: {len(new_items)} Einträge (Berechtigungen)")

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
