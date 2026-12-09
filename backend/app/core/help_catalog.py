"""Alle Ziele der Hilfe und ihre Entwürfe aus den Quelltabellen (Regel 1.27, Spezifikation Abschnitte 3, 9 und 12).

`load_catalog(system_pool)` liest Controls, Frames, Views, Dialoge, Anwendungen, Menüs und Dropdowns der System-DB einmal und liefert
`Target`-Objekte (Typ, UID, Name, Entwurfsbaustein). Genutzt von der Erstbefüllung (`tools/seed_help_drafts_v1.py`) und vom Bericht
`GET /api/help/coverage`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from app.core import access_service, help_drafts
from app.core.dropdown_service import _parse_dataset
from app.core.help_records import RESERVED_UIDS
from app.core.pdvm_datenbank import PdvmDatabase

SOURCES = {
    "control": "sys_control_dict", "frame": "sys_framedaten", "view": "sys_viewdaten", "dialog": "sys_dialogdaten",
    "app": "sys_anwendungen", "menu": "sys_menudaten", "dropdown": "sys_dropdowndaten",
}
TARGET_ORDER = ("app", "menu", "dialog", "view", "frame", "frame_tab", "control")
_VIEW_SKIPPED_GROUPS = {"ROOT", "TEMPLATES", "TABLE_INFO"}


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _int(value: Any, default: int) -> int:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


@dataclass
class Target:
    type: str
    uid: str
    name: str
    build: Callable[[], help_drafts.Drafts] = field(repr=False, default=lambda: {})

    def drafts(self) -> help_drafts.Drafts:
        return self.build()


@dataclass
class Catalog:
    rows: Dict[str, Dict[str, Dict[str, Any]]]  # Typ -> UID -> {"name", "daten"}

    def _daten(self, kind: str, uid: str) -> Dict[str, Any]:
        return _as_dict(self.rows.get(kind, {}).get(uid, {}).get("daten"))

    def control_of(self, uid: Any) -> Optional[Dict[str, Any]]:
        daten = self.rows["control"].get(str(uid or "").lower())
        return _as_dict(_as_dict(daten["daten"]).get("CONTROL")) if daten else None

    def dropdown_options(self, control: Dict[str, Any]) -> List[str]:
        key = str(_as_dict(_as_dict(control.get("CONFIGS")).get("dropdown")).get("key") or "").strip().lower()
        row = self.rows["dropdown"].get(key)
        if not row:
            return []
        _, _, by_field = _parse_dataset(row["daten"], language="DE-DE")
        first = next((opts for opts in by_field.values() if opts), [])
        return [o["value"] for o in first if o.get("value")]

    # --- Felder und Spalten -------------------------------------------------------------------------------------------------
    def frame_fields(self, daten: Dict[str, Any]) -> List[Dict[str, Any]]:
        out = []
        for key, raw in _as_dict(daten.get("FIELDS")).items():
            item = _as_dict(raw)
            ref = str(item.get("dict_ref") or key).lower()
            control = self.control_of(ref) if help_drafts.is_guid(ref) else None
            ctl = control or {}
            label = item.get("label") or ctl.get("LABEL") or item.get("feld") or item.get("name")
            if not label:
                continue
            tab = item.get("tab") if item.get("tab") is not None else (ctl.get("TAB") or 1)
            order = item.get("display_order") if item.get("display_order") is not None else ctl.get("DISPLAY_ORDER")
            out.append({
                "tab": _int(tab, 1), "order": _int(order, 0), "label": str(label), "type": str(item.get("type") or ctl.get("TYPE") or "string"),
                "control_uid": ref if control is not None else None,
            })
        return out

    def view_columns(self, daten: Dict[str, Any]) -> List[Dict[str, Any]]:
        out = []
        for group, items in daten.items():
            if group in _VIEW_SKIPPED_GROUPS or not isinstance(items, dict):
                continue
            for key, raw in items.items():
                item = _as_dict(raw)
                if item.get("show") is False:
                    continue
                uid = str(key).lower()
                control = self.control_of(uid) if help_drafts.is_guid(uid) else None
                label = item.get("label") or (control or {}).get("LABEL")
                if label:
                    out.append({"order": _int(item.get("display_order"), 0), "label": str(label), "control_uid": uid if control is not None else None})
        return out

    # --- Ziele -------------------------------------------------------------------------------------------------------------
    def targets(self) -> List[Target]:
        out: List[Target] = []
        for uid, row in self.rows["app"].items():
            root = _as_dict(row["daten"].get("ROOT"))
            labels = {lang: _as_dict(row["daten"].get(lang)).get("LABEL") for lang in ("DE-DE", "EN-US")}
            menu_uid = str(root.get("MENU") or "").lower()
            menu = self._daten("menu", menu_uid) or None
            out.append(Target("app", uid, row["name"], lambda r=root, n=row["name"], l=labels, m=menu, mu=menu_uid: help_drafts.app_draft(n, r, l, m, mu)))
        for uid, row in self.rows["menu"].items():
            out.append(Target("menu", uid, row["name"], lambda n=row["name"], d=row["daten"]: help_drafts.menu_draft(n, d)))
        for uid, row in self.rows["dialog"].items():
            root = _as_dict(row["daten"].get("ROOT"))
            out.append(Target(
                "dialog", uid, row["name"],
                lambda n=row["name"], r=root: help_drafts.dialog_draft(n, r, self.rows["view"], self.rows["frame"]),
            ))
        for uid, row in self.rows["view"].items():
            root = _as_dict(row["daten"].get("ROOT"))
            out.append(Target("view", uid, row["name"], lambda n=row["name"], r=root, d=row["daten"]: help_drafts.view_draft(n, r, self.view_columns(d))))
        for uid, row in self.rows["frame"].items():
            root, fields = _as_dict(row["daten"].get("ROOT")), self.frame_fields(row["daten"])
            out.append(Target("frame", uid, row["name"], lambda n=row["name"], r=root, f=fields: help_drafts.frame_draft(n, r, f)))
            tabs = help_drafts.frame_tabs(root, fields)
            if len(tabs) > 1:  # die Maske zeigt eine Reiterleiste (und das „?“ am Reiter) nur bei mehreren Reitern
                for tab in tabs:
                    tab_fields = [f for f in fields if f["tab"] == tab["index"]]
                    out.append(Target(
                        "frame_tab", f"{uid}:{tab['index']}", f"{row['name']} / {tab['head']}",
                        lambda n=row["name"], h=tab["head"], f=tab_fields: help_drafts.frame_tab_draft(n, h, f),
                    ))
        for uid, row in self.rows["control"].items():
            control = _as_dict(row["daten"].get("CONTROL"))
            out.append(Target(
                "control", uid, row["name"],
                lambda n=row["name"], c=control: help_drafts.control_draft(n, c, self.dropdown_options(c)),
            ))
        order = {t: i for i, t in enumerate(TARGET_ORDER)}
        return sorted(out, key=lambda t: (order[t.type], t.name.lower(), t.uid))


def _usable(kind: str, uid: str, daten: Dict[str, Any]) -> bool:
    if uid in RESERVED_UIDS or _as_dict(daten.get("ROOT")).get("IS_TEMPLATE") is True:
        return False
    return kind != "control" or bool(str(_as_dict(daten.get("CONTROL")).get("TYPE") or "").strip())


async def load_catalog(system_pool: Any) -> Catalog:
    """Liest die Quelltabellen (nur aktive Sätze, ohne Basissätze und Vorlagen) und baut den Katalog."""
    rows: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for kind, table in SOURCES.items():
        found = await PdvmDatabase(table, system_pool=system_pool).get_all(where=access_service.ACTIVE_ROWS)
        rows[kind] = {
            str(r["uid"]).lower(): {"name": str(r.get("name") or ""), "daten": _as_dict(r.get("daten"))}
            for r in found
            if _usable(kind, str(r["uid"]).lower(), _as_dict(r.get("daten"))) or kind == "dropdown"
        }
    return Catalog(rows)
