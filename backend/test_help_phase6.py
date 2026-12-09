"""Hilfe Phase 6: Anwendungshilfe (Inhaltsverzeichnis, Felder einer Maske, Suche). Spezifikation PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitt 11."""
import copy
import dataclasses
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core import help_records as rec  # noqa: E402
from app.core import help_service as service  # noqa: E402
from app.core import help_toc as toc  # noqa: E402
from app.core import help_visibility as visibility  # noqa: E402
from app.core.help_blocks import HelpValidationError  # noqa: E402
from test_help_phase1 import EDITOR, run, session  # noqa: E402

U = lambda: str(uuid.uuid4())  # noqa: E731
APP, MENU, DIALOG, VIEW, FRAME, CTL_A, CTL_B, CTL_ACTION, CH_ROOT, CH_CHILD, CH_HIDDEN, SUB, ITEM_D, ITEM_V, ITEM_ADMIN, ADMIN_VIEW = (U() for _ in range(16))
STAMP = "2026340.0"


def help_record(target_type, uid, title, text, *, lang="DE-DE", approved=True, scope="system", **root_extra):
    chapter = target_type == "chapter"
    table = "sys_beschreibungen" if scope == "system" else "msy_beschreibungen"
    target = rec.target_uuid(target_type, uid)
    root = rec.root_block(table, target, "x", STAMP, RECORD_TYPE="chapter" if chapter else "help", TARGET_TYPE=target_type, TARGET_UID=uid, **root_extra)
    content = {"TITLE": title, "BLOCKS": [{"ID": "b1", "TYPE": "p", "TEXT": text}], **({"MODE": "replace"} if scope == "mandant" else {})}
    group = {**content, "STATUS": "approved", "VERSION": "v1.0.0"} if approved else {"DRAFT": {**content, "STATUS": "review"}}
    return str(target), {"ROOT": root, lang: group}


class Db:
    rows = {}

    def __init__(self, table, **kw):
        self.table = table

    async def get_by_uid(self, uid, **kw):
        return copy.deepcopy(self.rows.get((self.table, str(uid))))

    async def get_all(self, where="", params=(), **kw):
        found = [r for (t, _), r in self.rows.items() if t == self.table]
        if "RECORD_TYPE" in where:
            found = [r for r in found if r["daten"]["ROOT"].get("RECORD_TYPE") in params[0]]
        elif "uid = ANY" in where:
            wanted = {str(u) for u in params[0]}
            found = [r for r in found if str(r["uid"]) in wanted]
        return copy.deepcopy(found)


def put(table, uid, daten, name="n"):
    Db.rows[(table, str(uid))] = {"uid": uuid.UUID(str(uid)), "daten": daten, "name": name, "gilt_bis": None}


def put_help(*args, **kwargs):
    uid, daten = help_record(*args, **kwargs)
    scope = kwargs.get("scope", "system")
    put("sys_beschreibungen" if scope == "system" else "msy_beschreibungen", uid, daten)


@pytest.fixture
def world(monkeypatch):
    Db.rows = {}
    monkeypatch.setattr(toc, "_db", lambda table, gcs=None, **kw: Db(table))
    monkeypatch.setattr(service, "_db", lambda table, gcs=None, **kw: Db(table))
    monkeypatch.setattr(visibility, "PdvmDatabase", Db)
    service.invalidate_help_cache()
    put("sys_anwendungen", APP, {"ROOT": {"KEY": "kasse", "MENU": MENU, "SORT": 5}, "DE-DE": {"LABEL": "Kasse"}, "EN-US": {"LABEL": "Register"}})
    put("sys_menudaten", MENU, {"ROOT": {}, "GRUND": {
        SUB: {"label": "Stammdaten", "type": "SUBMENU", "sort_order": 10},
        ITEM_D: {"label": "Personen", "parent_guid": SUB, "sort_order": 10, "command": {"handler": "go_pdvm_dialog", "params": {"dialog_guid": DIALOG}}},
        ITEM_V: {"label": "Ohne Hilfe", "parent_guid": SUB, "sort_order": 20, "command": {"handler": "go_view", "params": {"view_guid": VIEW}}},
        ITEM_ADMIN: {"label": "Verwaltung", "parent_guid": SUB, "sort_order": 30, "roles": ["admin"], "command": {"handler": "go_view", "params": {"view_guid": ADMIN_VIEW}}},
        "out": {"label": "Abmelden", "sort_order": 50, "command": {"handler": "logout", "params": {}}},
    }})
    put("sys_dialogdaten", DIALOG, {"ROOT": {"TABLE": "tst_personen", "TAB_ELEMENTS": {"T1": {"MODULE": "view", "GUID": VIEW}, "T2": {"MODULE": "edit", "GUID": FRAME}}}})
    put("sys_framedaten", FRAME, {"ROOT": {}, "FIELDS": {
        CTL_A: {"tab": 1, "display_order": 20}, CTL_B: {"tab": 1, "display_order": 10}, CTL_ACTION: {"tab": 1, "display_order": 30}, "ohne-guid": {"tab": 1}}})
    put("sys_control_dict", CTL_A, {"CONTROL": {"TABLE": "tst_personen", "TYPE": "string", "LABEL": "Name"}})
    put("sys_control_dict", CTL_B, {"CONTROL": {"TABLE": "tst_personen", "TYPE": "string", "LABEL": "Alter"}})
    put("sys_control_dict", CTL_ACTION, {"CONTROL": {"TABLE": "tst_personen", "TYPE": "action", "LABEL": "Sperren"}})
    put("sys_viewdaten", ADMIN_VIEW, {"ROOT": {"TABLE": "tst_personen"}})
    put_help("view", ADMIN_VIEW, "Verwaltungsliste", "Nur für Administratoren.")
    put_help("app", APP, "Kassenanwendung", "Die Kasse bucht Verkäufe.")
    put_help("dialog", DIALOG, "Personen bearbeiten", "Hier pflegen Sie die Personen der Firma.")
    put_help("control", CTL_A, "Name des Kunden", "Der vollständige Name erscheint auf der Rechnung.")
    put_help("control", CTL_B, "Alter", "Das Alter in Jahren.")
    put_help("control", CTL_ACTION, "Sperren", "Sperrt die Person.")
    put_help("chapter", CH_ROOT, "Einführung", "Willkommen im System.", SORT=10)
    put_help("chapter", CH_CHILD, "Erste Schritte", "So melden Sie sich an.", PARENT=CH_ROOT, SORT=5)
    put_help("chapter", CH_HIDDEN, "Nur Lager", "Lagerthemen.", APP="lager", SORT=20)
    yield
    service.invalidate_help_cache()


def user(*, with_app=True, **kwargs):
    gcs = session(**kwargs)
    gcs.access = dataclasses.replace(gcs.access, apps=frozenset({"kasse"} if with_app else ()))
    return gcs


def titles(nodes):
    return [(n["title"], titles(n["children"])) if n["children"] else n["title"] for n in nodes]


# --- Inhaltsverzeichnis ---------------------------------------------------------------------------------------------------------------

def test_toc_lists_chapters_nested_and_the_menus_of_available_apps_with_help_only(world):
    sections = {s["key"]: s["nodes"] for s in run(toc.toc(user(mandant_roles=["user"]), "DE-DE"))["sections"]}
    assert titles(sections["general"]) == [("Einführung", ["Erste Schritte"])]  # Kapitel der nicht verfügbaren Anwendung „lager“ fehlt
    assert titles(sections["apps"]) == [("Kassenanwendung", [("Stammdaten", ["Personen"])])]  # Einträge ohne Hilfe oder Rolle und Abmelden fehlen
    node = sections["apps"][0]
    assert (node["type"], node["uid"]) == ("app", APP) and node["children"][0]["children"][0]["type"] == "dialog"
    assert titles(run(toc.toc(user(with_app=False, mandant_roles=["user"]), "DE-DE"))["sections"][1]["nodes"]) == []
    admin = {s["key"]: s["nodes"] for s in run(toc.toc(user(mandant_roles=["admin"]), "DE-DE"))["sections"]}
    assert titles(admin["apps"]) == [("Kassenanwendung", [("Stammdaten", ["Personen", "Verwaltung"])])]  # Eintrag nur für die Rolle admin


def test_toc_hides_drafts_from_normal_users_and_shows_them_to_editors_on_request(world):
    put_help("chapter", U(), "Neues Kapitel", "Noch nicht freigegeben.", approved=False, SORT=1)
    plain, editor = user(mandant_roles=["user"]), user(**EDITOR)
    assert "Neues Kapitel" not in str(run(toc.toc(plain, "DE-DE", True)))  # der Wunsch allein genügt nicht
    assert "Neues Kapitel" not in str(run(toc.toc(editor, "DE-DE", False)))
    shown = run(toc.toc(editor, "DE-DE", True))["sections"][0]["nodes"]
    assert [n["title"] for n in shown][:1] == ["Neues Kapitel"] and shown[0]["draft"] is True  # SORT 1 steht vor der Einführung


def test_toc_uses_the_requested_language_with_german_as_fallback(world):
    put_help("chapter", CH_ROOT, "Introduction", "Welcome.", lang="EN-US", SORT=10)
    # der Satz wird ersetzt: nur Englisch vorhanden, Deutsch fehlt -> der Rückfall greift nicht, Englisch gilt
    english = run(toc.toc(user(mandant_roles=["user"]), "EN-US"))["sections"][0]["nodes"]
    assert english[0]["title"] == "Introduction"
    assert run(toc.toc(user(mandant_roles=["user"]), "EN-US"))["sections"][1]["nodes"][0]["title"] == "Kassenanwendung"  # nur Deutsch vorhanden
    assert run(toc.toc(user(mandant_roles=["user"]), "FR-FR"))["language"] == "DE-DE"


# --- Felder einer Maske ----------------------------------------------------------------------------------------------------------------

def test_fields_of_a_dialog_follow_the_frame_order_and_skip_actions_and_missing_help(world):
    plain = user(mandant_roles=["user"])
    result = run(toc.fields_of(plain, "dialog", DIALOG, "DE-DE"))
    assert [f["title"] for f in result["fields"]] == ["Alter", "Name des Kunden"]  # display_order, ohne Aktion
    assert result["fields"][1]["sections"][0]["blocks"][0]["TEXT"].startswith("Der vollständige Name")
    assert [f["uid"] for f in run(toc.fields_of(plain, "frame", FRAME, "DE-DE"))["fields"]] == [CTL_B, CTL_A]
    with pytest.raises(HelpValidationError):
        run(toc.fields_of(plain, "control", CTL_A, "DE-DE"))
    with pytest.raises(service.HelpNotFound):
        run(toc.fields_of(plain, "dialog", U(), "DE-DE"))


# --- Suche ------------------------------------------------------------------------------------------------------------------------------

def test_search_needs_every_word_ranks_titles_first_and_returns_snippets(world):
    plain = user(mandant_roles=["user"])
    hits = run(toc.search(plain, "name rechnung", "DE-DE"))["hits"]
    assert [h["uid"] for h in hits] == [CTL_A] and "Rechnung" in hits[0]["snippet"]
    ranked = run(toc.search(plain, "personen", "DE-DE"))["hits"]
    assert ranked[0]["uid"] == DIALOG  # „Personen“ steht im Titel des Dialogs, die Beschreibung der Anwendung nennt es nicht
    assert run(toc.search(plain, "a", "DE-DE"))["hits"] == []  # zu kurz
    assert run(toc.search(plain, "gibtesnicht", "DE-DE"))["hits"] == []


def test_search_covers_both_languages_and_hides_drafts_and_unavailable_chapters(world):
    put_help("control", CTL_B, "Age", "The age in years.", lang="EN-US")  # ersetzt den Satz: jetzt nur Englisch
    put_help("chapter", U(), "Geheim", "unterlagen im entwurf", approved=False)
    plain, editor = user(mandant_roles=["user"]), user(**EDITOR)
    assert [h["uid"] for h in run(toc.search(plain, "years", "EN-US"))["hits"]] == [CTL_B]
    assert run(toc.search(plain, "unterlagen", "DE-DE"))["hits"] == []
    assert len(run(toc.search(editor, "unterlagen", "DE-DE", True))["hits"]) == 1
    assert run(toc.search(editor, "unterlagen", "DE-DE", False))["hits"] == []
    assert run(toc.search(plain, "lagerthemen", "DE-DE"))["hits"] == []  # Kapitel einer nicht verfügbaren Anwendung


def test_the_index_is_rebuilt_after_a_write(world):
    plain = user(mandant_roles=["user"])
    assert run(toc.search(plain, "neuartig", "DE-DE"))["hits"] == []
    put_help("chapter", U(), "Neuartig", "Ein neues Kapitel.", SORT=1)
    assert run(toc.search(plain, "neuartig", "DE-DE"))["hits"] == []  # noch der gecachte Stand
    service.invalidate_help_cache()  # PdvmDatabase ruft das nach jedem Schreibzugriff auf die Hilfetabellen
    assert len(run(toc.search(plain, "neuartig", "DE-DE"))["hits"]) == 1


def test_the_inline_markup_is_removed_from_the_searchable_text():
    assert toc.inline_text("Mit **fett**, *kursiv*, `code` und [Link](help:control/x).") == "Mit fett, kursiv, code und Link."
    assert "Tipp" in toc.blocks_text([{"TYPE": "tip", "TITLE": "Tipp", "TEXT": "x"}, {"TYPE": "ul", "ITEMS": ["eins", "zwei"]}])


def test_api_routes_are_not_shadowed_and_chapters_can_be_created_and_moved(world, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api import help as help_api
    from app.api.gcs import get_gcs_instance
    from app.core.error_handlers import register_error_handlers

    app = FastAPI()
    register_error_handlers(app)
    app.include_router(help_api.router, prefix="/api/help")
    current = {"gcs": user(mandant_roles=["user"])}
    app.dependency_overrides[get_gcs_instance] = lambda: current["gcs"]
    client = TestClient(app)

    toc_body = client.get("/api/help/toc?language=de").json()
    assert toc_body["language"] == "DE-DE" and [s["key"] for s in toc_body["sections"]] == ["general", "apps"] and toc_body["can_edit"] == {"system": False, "mandant": False}
    assert client.get("/api/help/search?q=rechnung&language=DE-DE").json()["hits"][0]["uid"] == CTL_A
    assert [f["uid"] for f in client.get(f"/api/help/fields/dialog/{DIALOG}").json()["fields"]] == [CTL_B, CTL_A]
    assert client.get("/api/help/fields/control/" + CTL_A).status_code == 400
    assert client.get(f"/api/help/fields/dialog/{U()}").status_code == 404

    editor = user(**EDITOR)
    current["gcs"] = editor

    async def fake_write(gcs, kind, scope, target_type, target_uid, mutate, root_extra=None):
        # nur die Weitergabe von Struktur (PARENT/SORT/APP) und Entwurf prüfen; Speichern selbst deckt Phase 1 ab
        daten = {"ROOT": {}}
        mutate(daten)
        seen.append((target_type, str(target_uid), root_extra, daten))

    seen = []

    async def fake_target(gcs, target_type, target_uid):
        return None

    monkeypatch.setattr(service, "_write", fake_write)
    monkeypatch.setattr(service, "_require_target", fake_target)
    chapter = U()
    body = {"languages": {"DE-DE": {"title": "Neu", "blocks": []}}, "root": {"PARENT": CH_ROOT, "SORT": 3, "APP": "kasse"}}
    assert client.put(f"/api/help/system/chapter/{chapter}", json=body).status_code == 200
    assert seen[0][2] == {"PARENT": CH_ROOT, "SORT": 3, "APP": "kasse"} and seen[0][3]["DE-DE"]["DRAFT"]["TITLE"] == "Neu"
    assert client.put(f"/api/help/system/chapter/{chapter}", json={"languages": {}, "root": {"SORT": 9}}).status_code == 200  # nur verschieben
    assert seen[1][2] == {"SORT": 9} and seen[1][3] == {"ROOT": {}}
