"""Hilfeentwürfe aus den Quelldaten (Regel 1.27, Spezifikation docs/specs/PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitt 12).

Reine Funktionen ohne Datenbankzugriff: Aus den Daten eines Controls, Frames, Dialogs, einer View, Anwendung oder eines Menüs
entsteht ein Vorschlag je Sprache (`{"TITLE": ..., "BLOCKS": [...]}`), der als `DRAFT` mit `STATUS = new` gespeichert wird. Die Texte
sind Vorschläge für den Betreiber, nie eine Freigabe. Englisch gibt es nur dort, wo Bezeichnungen in Englisch vorliegen (Anwendungen).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from app.core import help_policy
from app.core.help_blocks import validate_help_content

Draft = Dict[str, Any]  # {"TITLE": str, "BLOCKS": [...]}
Drafts = Dict[str, Draft]  # Sprache -> Entwurf

_GUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_MARKUP = re.compile(r"[*`\[\]\r\n]+")
_SKIPPED_ITEM_TYPES = {"SEPARATOR", "SPACER"}

TYPE_TEXT = {
    "string": "Textfeld", "text": "mehrzeiliger Text", "text_popup": "Langtext", "number": "Zahl", "true_false": "Ja/Nein-Feld",
    "datetime": "Datum und Uhrzeit", "date": "Datum", "time": "Uhrzeit", "dropdown": "Auswahlfeld",
    "multi_dropdown": "Mehrfachauswahl", "go_select_view": "Auswahl aus einer Liste", "action": "Schaltfläche",
    "info": "Hinweisfeld", "password": "Passwortfeld", "password_input": "Passworteingabe",
    "access_picker": "Auswahl von Rollen oder Profilen", "access_map": "Freigaben je Eintrag", "grant_list": "Liste von Berechtigungen",
    "string_list": "Liste von Texten", "element_list": "Liste von Einträgen", "elemente_list": "Liste von Einträgen",
    "group_list": "Liste von Gruppen", "element": "Eintrag einer Liste", "icon_picker": "Icon-Auswahl",
    "icon_color": "Farbschema-Auswahl", "icon_upload": "Icon-Datei", "color": "Farbe", "css_length": "Längenangabe",
    "css_border": "Rahmenangabe", "font_family": "Schriftart", "theme_preview": "Vorschau des Designs",
}
MODULE_TEXT = {"view": "Liste", "edit": "Bearbeiten", "show": "Anzeige", "acti": "Aktionen"}


def plain(value: Any) -> str:
    """Text ohne Auszeichnungszeichen (die Hilfe kennt `*`, Backticks und Klammern als Auszeichnung)."""
    return _MARKUP.sub(" ", str(value or "")).strip()


def is_guid(value: Any) -> bool:
    return bool(_GUID.match(str(value or "").strip()))


def link(text: Any, target_type: str, uid: Any) -> str:
    return f"[{plain(text) or str(uid)}](help:{target_type}/{str(uid).strip().lower()})"


class _Blocks:
    """Sammelt Blöcke mit fortlaufenden IDs (`b1`, `b2`, …); lange Listen werden auf mehrere Blöcke verteilt."""

    def __init__(self) -> None:
        self.items: List[Dict[str, Any]] = []

    def _add(self, block: Dict[str, Any]) -> None:
        self.items.append({"ID": f"b{len(self.items) + 1}", **block})

    def text(self, kind: str, text: str, **extra: Any) -> None:
        if text.strip():
            self._add({"TYPE": kind, "TEXT": text.strip(), **extra})

    def lead(self, text: str) -> None:
        self.text("p", text, VARIANT="lead")

    def small(self, text: str) -> None:
        self.text("p", text, VARIANT="small")

    def bullets(self, entries: Iterable[str], kind: str = "ul") -> None:
        clean = [e.strip() for e in entries if str(e).strip()]
        limit = int(help_policy.policy()["limits"]["max_list_items"])
        for start in range(0, len(clean), limit):
            self._add({"TYPE": kind, "ITEMS": clean[start : start + limit]})


def _finish(title: str, blocks: _Blocks) -> Draft:
    return {"TITLE": plain(title)[: int(help_policy.policy()["limits"]["max_title_chars"])], "BLOCKS": blocks.items}


def validate(drafts: Drafts) -> Drafts:
    """Prüft jeden Entwurf wie der Gateway (Block- und Längenprüfung); gibt die normalisierten Entwürfe zurück."""
    return {lang: validate_help_content(draft, scope="system", where=lang) for lang, draft in drafts.items()}


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _flag(value: Any) -> bool:
    return value is True or str(value).strip().lower() in ("true", "1", "ja", "yes")


# --- Controls -----------------------------------------------------------------------------------------------------------------

def control_draft(name: str, control: Dict[str, Any], options: Sequence[str] = ()) -> Drafts:
    """Hilfeentwurf zu einem Control aus `sys_control_dict` (`CONTROL`-Gruppe); `options` sind die Auswahlwerte eines Dropdowns."""
    ctl = _as_dict(control)
    label = plain(ctl.get("LABEL")) or plain(name)
    kind = str(ctl.get("TYPE") or "").strip().lower()
    kind_text = TYPE_TEXT.get(kind, "Eingabefeld")
    configs = _as_dict(ctl.get("CONFIGS"))
    blocks = _Blocks()
    blocks.lead(f"**{label}** (Feldtyp: {kind_text})." if kind not in ("action", "info") else f"**{label}**: {kind_text}.")

    if kind == "action":
        action = _as_dict(configs.get("action"))
        confirm = _as_dict(action.get("confirm"))
        blocks.text("p", "Die Aktion wird erst nach einer Rückfrage ausgeführt." if confirm else "Die Aktion wird sofort ausgeführt.")
        blocks.text("warning", plain(confirm.get("message")), TITLE=plain(confirm.get("title")) or "Rückfrage")
        params = [plain(p.get("label") or p.get("name")) for p in action.get("params") or [] if isinstance(p, dict)]
        if params:
            blocks.text("p", "Dabei werden folgende Angaben abgefragt:")
            blocks.bullets(params)
    elif kind in ("dropdown", "multi_dropdown") and options:
        blocks.text("p", "Mögliche Werte:")
        blocks.bullets(plain(o) for o in options)
    elif kind in ("password", "password_input"):
        blocks.text("note", "Das Passwort wird nie angezeigt. Ein gespeichertes Passwort kann nur ersetzt, nicht gelesen werden.")
    elif kind == "true_false":
        blocks.text("p", "Ja bedeutet eingeschaltet, Nein ausgeschaltet.")

    if _flag(ctl.get("READ_ONLY")) and kind not in ("action", "info"):
        blocks.text("note", "Dieses Feld ist schreibgeschützt und kann hier nicht geändert werden.")
    if _flag(ctl.get("IMMUTABLE")):
        after = plain(ctl.get("IMMUTABLE_AFTER"))
        blocks.text(
            "important",
            f"Der Wert kann nach der Anlage nicht mehr geändert werden{f', sobald {after} gesetzt ist' if after else ''}.",
        )
    if _flag(ctl.get("UPPER_CASE")):
        blocks.text("tip", "Eingaben werden automatisch in Großbuchstaben umgewandelt.")
    if _flag(ctl.get("HISTORICAL")) or _flag(ctl.get("ABDATUM")):
        blocks.text("note", "Der Wert ist zeitabhängig: Änderungen gelten ab einem Datum, frühere Stände bleiben erhalten.")

    table, group, field = plain(ctl.get("TABLE")), plain(ctl.get("GRUPPE")), plain(ctl.get("FIELD") or ctl.get("FELD"))
    if table or field:
        where = ".".join(p for p in (group, field) if p)
        blocks.small(f"Gespeichert in Tabelle `{table or '-'}`" + (f", Feld `{where}`." if where else "."))
    return {"DE-DE": _finish(label, blocks)}


# --- Frames -------------------------------------------------------------------------------------------------------------------

def frame_tabs(root: Dict[str, Any], fields: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Reiter eines Frames wie im Laufzeitmodell (gleiche Nummern und Überschriften wie die Maske)."""
    from app.core.frame_runtime_service import _build_tabs

    return _build_tabs(_as_dict(root), [{"tab": f["tab"]} for f in fields])


def _field_links(fields: Iterable[Dict[str, Any]]) -> List[str]:
    return [link(f["label"], "control", f["control_uid"]) if f.get("control_uid") else plain(f["label"]) for f in fields]


def _is_input(field: Dict[str, Any]) -> bool:
    return str(field.get("type") or "").lower() not in ("action", "info")


def frame_draft(name: str, root: Dict[str, Any], fields: Sequence[Dict[str, Any]]) -> Drafts:
    """Entwurf zu einem Frame. `fields`: `{"tab", "order", "label", "type", "control_uid"}` je Feld."""
    root = _as_dict(root)
    ordered = sorted(fields, key=lambda f: (f["tab"], f["order"], str(f["label"]).lower()))
    table = plain(root.get("ROOT_TABLE") or root.get("TABLE"))
    frame_type = str(root.get("FRAME_TYPE") or "").lower()
    blocks = _Blocks()
    if frame_type == "public_form":
        blocks.lead(f"Maske **{plain(name)}** vor der Anmeldung.")
    elif frame_type in ("element", "element_list", "popup"):
        blocks.lead(f"Teilmaske **{plain(name)}** für einen Eintrag einer Liste.")
    elif table:
        blocks.lead(f"Maske **{plain(name)}** zur Bearbeitung eines Datensatzes der Tabelle `{table}`.")
    else:
        blocks.lead(f"Maske **{plain(name)}**.")
    tabs = frame_tabs(root, ordered)
    inputs = [f for f in ordered if _is_input(f)]
    if len(tabs) > 1:
        blocks.text("p", "Die Maske hat mehrere Reiter. Jeder Reiter hat eine eigene Hilfe (Fragezeichen am Reiter).")
        for tab in tabs:
            tab_fields = [f for f in inputs if f["tab"] == tab["index"]]
            blocks.text("h2", tab["head"])
            blocks.bullets(_field_links(tab_fields))
    elif inputs:
        blocks.text("h2", "Felder")
        blocks.bullets(_field_links(inputs))
    actions = [f for f in ordered if str(f.get("type") or "").lower() == "action"]
    if actions:
        blocks.text("h2", "Aktionen")
        blocks.bullets(_field_links(actions))
    return {"DE-DE": _finish(name, blocks)}


def frame_tab_draft(frame_name: str, head: str, fields: Sequence[Dict[str, Any]]) -> Drafts:
    """Entwurf zu einem Reiter eines Frames (`fields`: nur die Felder dieses Reiters)."""
    blocks = _Blocks()
    blocks.lead(f"Reiter **{plain(head)}** der Maske **{plain(frame_name)}**.")
    inputs = [f for f in sorted(fields, key=lambda f: (f["order"], str(f["label"]).lower())) if _is_input(f)]
    if inputs:
        blocks.text("p", "Dieser Reiter enthält folgende Felder:")
        blocks.bullets(_field_links(inputs))
    return {"DE-DE": _finish(head, blocks)}


# --- Views und Dialoge ------------------------------------------------------------------------------------------------------

def view_draft(name: str, root: Dict[str, Any], columns: Sequence[Dict[str, Any]]) -> Drafts:
    """Entwurf zu einer View. `columns`: `{"order", "label", "control_uid"}` je sichtbarer Spalte."""
    root = _as_dict(root)
    header = plain(root.get("HEADER_TEXT"))
    title = header if header and header.lower() != "view" else plain(name)
    table = plain(root.get("TABLE"))
    blocks = _Blocks()
    blocks.lead(f"Liste **{title}**" + (f" mit den Datensätzen der Tabelle `{table}`." if table else "."))
    if columns:
        blocks.text("h2", "Spalten")
        blocks.bullets(_field_links(sorted(columns, key=lambda c: (c["order"], str(c["label"]).lower()))))
    abilities = [t for key, t in (("ALLOW_SORT", "sortieren"), ("ALLOW_FILTER", "filtern")) if _flag(root.get(key))]
    if abilities:
        blocks.text("tip", f"Die Liste lässt sich {' und '.join(abilities)}.")
    return {"DE-DE": _finish(title, blocks)}


def dialog_draft(
    name: str, root: Dict[str, Any], known_views: Iterable[str] = (), known_frames: Iterable[str] = ()
) -> Drafts:
    """Entwurf zu einem Dialog; die Reiter verweisen auf die Hilfe ihrer View bzw. ihres Frames, soweit sie existieren."""
    root = _as_dict(root)
    views, frames = {str(v).lower() for v in known_views}, {str(f).lower() for f in known_frames}
    title = plain(root.get("HEADER")) or plain(name)
    table = plain(root.get("TABLE"))
    blocks = _Blocks()
    blocks.lead(f"Dialog **{title}**" + (f" zur Pflege der Tabelle `{table}`." if table else "."))
    entries: List[str] = []
    for key, tab in sorted(_as_dict(root.get("TAB_ELEMENTS")).items()):
        tab = _as_dict(tab)
        head = plain(tab.get("HEAD")) or plain(key)
        module = str(tab.get("MODULE") or "").lower()
        guid = str(tab.get("GUID") or "").strip().lower()
        target = "view" if module == "view" and guid in views else "frame" if module != "view" and guid in frames else None
        text = f"**{head}** ({MODULE_TEXT.get(module, module or 'Reiter')})"
        entries.append(f"{link(head, target, guid)} ({MODULE_TEXT.get(module, module or 'Reiter')})" if target else text)
    if entries:
        blocks.text("h2", "Reiter")
        blocks.bullets(entries)
    if str(root.get("OPEN_EDIT") or "").lower() == "double_click":
        blocks.text("tip", "Ein Datensatz wird mit einem Doppelklick in der Liste zum Bearbeiten geöffnet.")
    if _flag(root.get("GO_NEW_SET")):
        blocks.text("p", "Neue Datensätze können hier angelegt werden.")
    return {"DE-DE": _finish(title, blocks)}


# --- Anwendungen und Menüs ----------------------------------------------------------------------------------------------------

def menu_structure(menu: Dict[str, Any]) -> List[Tuple[str, List[str]]]:
    """[(Eintrag oder Zweig, [Unterpunkte])] aus allen Gruppen eines Menüsatzes, nach `sort_order`."""
    entries: Dict[str, Dict[str, Any]] = {}
    for group, items in _as_dict(menu).items():
        if group == "ROOT" or not isinstance(items, dict):
            continue
        for key, item in items.items():
            item = _as_dict(item)
            label = plain(item.get("label"))
            if not label or str(item.get("type") or "").upper() in _SKIPPED_ITEM_TYPES or label.upper() in ("SEPERATOR", "SEPARATOR"):
                continue
            entries[str(key)] = item
    children: Dict[str, List[Dict[str, Any]]] = {}
    for item in entries.values():
        children.setdefault(str(item.get("parent_guid") or ""), []).append(item)

    def order(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return sorted(items, key=lambda i: (float(i.get("sort_order") or 0), plain(i.get("label")).lower()))

    out: List[Tuple[str, List[str]]] = []
    for key, item in sorted(entries.items(), key=lambda kv: (float(kv[1].get("sort_order") or 0), plain(kv[1].get("label")).lower())):
        parent = str(item.get("parent_guid") or "")
        if parent and parent in entries:
            continue
        out.append((plain(item.get("label")), [plain(c.get("label")) for c in order(children.get(str(key), []))]))
    return out


def _menu_blocks(menu: Dict[str, Any], blocks: _Blocks) -> None:
    structure = menu_structure(menu)
    single = [label for label, subs in structure if not subs]
    for label, subs in structure:
        if subs:
            blocks.text("h3", label)
            blocks.bullets(subs)
    if single:
        blocks.text("h3", "Weitere Einträge")
        blocks.bullets(single)


def menu_draft(name: str, menu: Dict[str, Any]) -> Drafts:
    title = plain(_as_dict(_as_dict(menu).get("ROOT")).get("NAME")) or plain(name)
    blocks = _Blocks()
    blocks.lead(f"Menü **{title}**.")
    _menu_blocks(menu, blocks)
    return {"DE-DE": _finish(title, blocks)}


def app_draft(name: str, root: Dict[str, Any], labels: Dict[str, str], menu: Optional[Dict[str, Any]] = None, menu_uid: Optional[str] = None) -> Drafts:
    """Entwurf zu einer Anwendung des Katalogs: Deutsch immer, Englisch, wenn die Bezeichnung (`EN-US.LABEL`) vorliegt."""
    root = _as_dict(root)
    out: Drafts = {}
    for lang in help_policy.languages():
        label = plain(labels.get(lang))
        if not label and lang != help_policy.default_language():
            continue
        label = label or plain(name)
        blocks = _Blocks()
        english = lang.startswith("EN")
        blocks.lead(f"Application **{label}**." if english else f"Anwendung **{label}**.")
        if menu_uid and is_guid(menu_uid):
            text = "The application opens the menu" if english else "Die Anwendung öffnet das Menü"
            blocks.text("p", f"{text} {link(plain(_as_dict(_as_dict(menu).get('ROOT')).get('NAME')) or label, 'menu', menu_uid)}.")
        out[lang] = _finish(label, blocks)
    return out
