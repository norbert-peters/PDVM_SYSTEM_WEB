"""Berechtigungskonzept Phase 5: Verwaltungsdialoge (Auswahllisten, Mandantenregel, Profile, Seed der Dialoge)."""
import asyncio
import sys
import types
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

from app.core import access_catalog as catalog_mod  # noqa: E402
from app.core import access_data as data  # noqa: E402
from app.core import access_guard as guard  # noqa: E402
from app.core import access_records as ar  # noqa: E402
from app.core import access_service as svc  # noqa: E402
from app.core import mandant_member_service as members  # noqa: E402
from app.core import mandant_record_rules as rules  # noqa: E402
from app.core import view_service  # noqa: E402
from app.core.access_errors import AccessDeniedError  # noqa: E402
import seed_access_dialogs_v1 as seed  # noqa: E402
import seed_security_base_v1 as base  # noqa: E402
from test_access_phase1 import ME, MANDANT, STAMP, catalog as cat1, gcs_with, snapshot  # noqa: E402

OTHER = str(uuid.uuid4())


def rich_catalog():
    base_cat = cat1()
    roles = {k: {**v, "labels": {"DE-DE": k.title()}} for k, v in base_cat.roles.items()}
    rights = {k: {**v, "labels": {"DE-DE": f"Recht {k}"}} for k, v in base_cat.rights.items()}
    return svc.Catalog(roles, rights, {"ABTEILUNG": {"tst_persondaten": {"PATH": "ORGDATEN.ABTEILUNG"}}})


@pytest.fixture(autouse=True)
def _catalog(monkeypatch):
    async def load_catalog(pool):
        return rich_catalog()

    async def load_applications(pool):
        return {"start": {"kind": "start", "sort": 0}, "personalwesen": {"kind": "app", "sort": 40}, "administration": {"kind": "app", "sort": 10}}

    monkeypatch.setattr(svc, "load_catalog", load_catalog)
    monkeypatch.setattr(svc, "load_applications", load_applications)


def options(snap, source):
    return asyncio.run(catalog_mod.options(gcs_with(snap), source))


# --- Auswahllisten ----------------------------------------------------------------------------------------------------

def test_catalog_options_come_from_the_catalogs():
    admin = snapshot("admin")
    assert [o["value"] for o in options(admin, "apps")] == ["administration", "personalwesen"]  # Startmenue ist keine Anwendung, nach Sortierung
    assert "admin.benutzer" in [o["value"] for o in options(admin, "rights")]
    assert options(admin, "dimensions") == [{"value": "ABTEILUNG", "label": "ABTEILUNG"}]
    labels = {o["value"]: o["label"] for o in options(admin, "rights")}
    assert labels["admin.benutzer"].endswith("(admin.benutzer)")


def test_an_admin_may_only_offer_roles_he_can_delegate():
    roles = {o["value"]: o for o in options(snapshot("admin"), "roles_mandant")}
    assert set(roles) == {"admin", "user", "man_hilfe"} and not roles["admin"]["disabled"] and not roles["user"]["disabled"]  # DELEGABLE_BY enthaelt admin
    assert {"superadmin", "develop"} <= {o["value"] for o in options(snapshot("admin"), "roles_all")}


def test_catalog_options_need_a_role_that_manages_users_profiles_or_tenants():
    plain = snapshot("user")
    with pytest.raises(AccessDeniedError):
        options(plain, "rights")
    assert options(snapshot(system=["superadmin"]), "rights")
    with pytest.raises(ValueError):
        options(snapshot("admin"), "unbekannt")


def test_catalog_offers_system_roles_and_only_the_visible_mandants(monkeypatch):
    system = {o["value"] for o in options(snapshot(system=["superadmin"]), "roles_system")}
    assert {"superadmin", "develop"} <= system and not system & {"admin", "user"}  # nur Systemrollen

    class FakeDb:
        def __init__(self, table, **kw):
            pass

        async def get_all(self, **kw):
            return [{"uid": uuid.UUID(MANDANT), "name": "Eigener"}, {"uid": uuid.UUID(OTHER), "name": "Fremder"}]

    monkeypatch.setattr(catalog_mod, "PdvmDatabase", FakeDb)
    assert [o["label"] for o in options(snapshot(system=["superadmin"]), "mandants")] == ["Eigener", "Fremder"]
    assert options(snapshot("admin"), "mandants") == [{"value": MANDANT, "label": "Eigener"}]  # Admin kennt nur den eigenen Mandanten


def test_profiles_come_from_the_tenant_table(monkeypatch):
    seen = {}

    class FakeDb:
        def __init__(self, table, **kw):
            seen["table"] = table

        async def get_all(self, **kw):
            seen["where"] = kw.get("where")
            return [{"uid": uuid.UUID(OTHER), "name": "Abteilung AB", "daten": {"ROOT": {"KEY": "ab"}}}]

    monkeypatch.setattr(catalog_mod, "PdvmDatabase", FakeDb)
    assert options(snapshot("admin"), "profiles") == [{"value": OTHER, "label": "Abteilung AB"}]
    assert seen["table"] == "msy_security" and "55555555" in seen["where"]  # Basissaetze ausgenommen


# --- Mandantenregel fuer asy_rechte -------------------------------------------------------------------------------------

def test_rights_records_are_limited_to_the_session_mandant_in_every_mode():
    for mode in ("off", "audit", "enforce"):
        g = gcs_with(snapshot("admin", mode=mode))
        cond = data.mandant_condition(g, "asy_rechte")
        assert MANDANT in cond and "'::jsonb" in cond and "AND NOT EXISTS" in cond and "HOME" not in cond  # Superadmin-Saetze nie sichtbar
        assert asyncio.run(data.list_condition(g, "asy_rechte")) == cond  # Datenbereich kommt nur in enforce dazu, ist hier aber leer
    sup = data.mandant_condition(gcs_with(snapshot(system=["superadmin"])), "asy_rechte")
    assert sup.startswith("NOT EXISTS") and "HOME" in sup and "@>" not in sup  # nur Heimat-Mandant, kein Mandantenfilter
    assert data.mandant_condition(gcs_with(snapshot("admin")), "tst_persondaten") == ""
    assert data.mandant_condition(None, "asy_rechte") == ""
    foreign = gcs_with(snapshot("admin"), mandant="kein-guid")
    assert data.mandant_condition(foreign, "asy_rechte") == "FALSE"


def test_a_record_of_another_mandant_is_not_found(monkeypatch):
    conds = []

    async def matches(gcs, table, uid, cond):
        conds.append(cond)
        return False

    monkeypatch.setattr(data, "_matches", matches)
    g = gcs_with(snapshot("admin", mode="off"))
    assert asyncio.run(data.require_row(g, "asy_rechte", OTHER, "r")) is False  # auch im Modus off
    assert MANDANT in conds[0]


# --- Profile im Dialog -------------------------------------------------------------------------------------------------

def test_a_new_profile_takes_its_name_as_key():
    shell = {"ROOT": {"SELF_NAME": "Abteilung AB", "KEY": ""}, "DE-DE": {"LABEL": ""}}
    done = guard._complete_profile_shell(shell)
    assert done["ROOT"]["KEY"] == "Abteilung AB" and done["ROOT"]["KIND"] == "PROFILE" and done["ROOT"]["SOURCE"] == "mandant"
    assert done["GRANTS"] == {} and "GRANTS" not in shell  # Eingabe bleibt unveraendert
    assert ar.validate_profile(done) == []
    kept = guard._complete_profile_shell({"ROOT": {"SELF_NAME": "x", "KEY": "eigener"}, "GRANTS": {"g01": {"RIGHT": "a.b", "LEVEL": "r"}}})
    assert kept["ROOT"]["KEY"] == "eigener" and "g01" in kept["GRANTS"]


def test_profile_groups_are_replaced_as_a_whole():
    assert ar.REPLACE_GROUPS[ar.PROFILE_TABLE] == ("GRANTS",) and ar.REPLACE_GROUPS[ar.PROFILE_TEMPLATE_TABLE] == ("GRANTS",)
    assert ar.REPLACE_GROUPS[ar.ROLES_TABLE] == ("RIGHTS",)


def test_catalog_and_rights_records_cannot_be_created_in_the_generic_dialog():
    for table in ("asy_rechte", "sys_rechte", "sys_rollen", "sys_anwendungen", "sys_zugriffsprofile"):
        assert rules.dialog_create_blocked_reason(table)
    assert rules.dialog_create_blocked_reason("msy_security") == ""  # Profile legt der Admin an


def test_the_security_base_templates_carry_defaults_and_group_templates():
    d555 = {"ROOT": {"TABLE": "msy_security"}, "TEMPLATES": {}}
    d666 = {"ROOT": {"TABLE": "msy_security"}, "TEMPLATES": {"TABLE_INFO": {"version": "2.0"}}}
    assert base.needs_templates(d555, d666)
    new555, new666 = base.build_templates(d555, d666)
    assert "TEMPLATES" not in new555 and new555["ROOT"]["KIND"] == "PROFILE" and new555["DE-DE"] == {} and new555["EN-US"] == {}
    assert set(new666["TEMPLATES"]) == {"TABLE_INFO", "DE-DE", "EN-US"} and "ROOT" in d555 and "KIND" not in d555["ROOT"]
    assert not base.needs_templates(new555, new666)  # idempotent


# --- Benutzer und Aktivierung -------------------------------------------------------------------------------------------

def test_a_new_user_gets_an_empty_rights_record_per_mandant(monkeypatch):
    created = []
    user = str(uuid.uuid4())

    class FakeDb:
        def __init__(self, table, **kw):
            pass

        async def get_by_uid(self, uid):
            return None

    async def create(**kw):
        created.append(kw)
        return {}

    monkeypatch.setattr(members, "PdvmDatabase", FakeDb)
    monkeypatch.setattr(members, "create_record_central", create)
    daten = {"ROOT": {"SELF_NAME": "Neu"}, "MANDANTEN": {"LIST": [MANDANT, OTHER]}}
    assert asyncio.run(members.ensure_rights_for_new_user(user, daten)) == 2
    assert {c["uid"] for c in created} == {uuid.UUID(ar.user_rights_uid(user, MANDANT)), uuid.UUID(ar.user_rights_uid(user, OTHER))}
    assert all(c["gcs"] is None and c["daten"]["ACCESS"] == {"ROLES": [], "PROFILES": []} for c in created)  # Basissatz ohne Rechte


def test_the_view_adds_the_login_name_and_the_activation_of_users_without_exposing_the_password(monkeypatch):
    first, second = uuid.uuid4(), uuid.uuid4()
    sql_seen = []

    class Conn:
        async def fetch(self, sql, uids):
            sql_seen.append(sql)
            return [{"uid": first, "benutzer": "a@b.de", "unactivated": True}, {"uid": second, "benutzer": None, "unactivated": False}]

    class Acquire:
        async def __aenter__(self):
            return Conn()

        async def __aexit__(self, *exc):
            return False

    class Pool:
        def acquire(self):
            return Acquire()

    class FakeDb:
        def __init__(self, *a, **k):
            pass

        def get_pool(self):
            return Pool()

    monkeypatch.setattr(view_service, "PdvmDatabase", FakeDb)
    out = asyncio.run(view_service._user_columns([{"uid": first}, {"uid": second}, {"uid": "kein-guid"}]))
    assert out == {str(first): {"benutzer": "a@b.de", "activated": False}, str(second): {"benutzer": "", "activated": True}}
    assert "SELECT uid, benutzer, COALESCE(passwort, '') = '' AS unactivated" in sql_seen[0]  # nur die Pruefung, nie der Hash
    assert asyncio.run(view_service._user_columns([])) == {}


# --- Seed der Dialoge --------------------------------------------------------------------------------------------------

def test_control_names_follow_rule_1_10_and_never_take_foreign_controls():
    specs = seed.control_specs()
    taken = {"SYS_ROOT_KEY": ("sys_icons", "ROOT", "KEY"), "SYS_ACTIVE": ("sys_icons", "ROOT", "ACTIVE")}
    names = seed.allocate_names(specs, taken)
    assert len(set(names.values())) == len(names)  # eindeutig
    assert "SYS_ROOT_KEY" not in names.values() and "SYS_ACTIVE" not in names.values()
    for spec in specs:
        prefix = spec["table"].split("_")[0].upper()
        assert spec["name"].startswith(prefix + "_") and spec["name"].isupper()
    assert names[("asy_mandanten", "CONFIG", "APPS")] == "ASY_APPS"
    # stabil: ein erneuter Lauf mit den eigenen Controls im Bestand liefert dieselben Namen
    own = {spec["name"]: (spec["table"].lower(), spec["gruppe"].upper(), spec["feld"].upper()) for spec in specs}
    assert seed.allocate_names(seed.control_specs(), {**taken, **own}) == names


def test_every_dialog_has_consistent_frame_view_and_menu_data():
    specs = seed.control_specs()
    seed.allocate_names(specs, {})
    uids = {seed.key_of(s["table"], s["gruppe"], s["feld"]): seed.uid_for("control", s["name"]) for s in specs}
    dialog_uids = {}
    for dialog in seed.DIALOGS:
        frame_uid, view_uid, dialog_uid = (seed.uid_for(k, dialog["table"]) for k in ("frame", "view", "dialog"))
        dialog_uids[dialog["key"]] = dialog_uid
        frame = seed.build_frame(dialog, frame_uid, uids, STAMP)
        tabs = {t["TAB"] for t in frame["ROOT"]["TAB_ELEMENTS"].values()}
        assert {f["TAB"] for f in frame["FIELDS"].values()} <= tabs and frame["ROOT"]["TABS"] == len(tabs) == max(tabs)  # keine Luecken
        view = seed.build_view(dialog, view_uid, uids, {"**SYSTEM": {}}, STAMP)
        assert set(view[dialog["table"].upper()]) <= set(uids.values())
        assert seed.build_dialog(dialog, dialog_uid, view_uid, frame_uid, STAMP)["ROOT"]["TABLE"] == dialog["table"]
        assert {f[2] for f in dialog["fields"]} <= {"string", "true_false", "dropdown", "string_list", "access_picker", "access_map", "grant_list", "go_select_view", "number"}
    items = seed.menu_items(dialog_uids)
    submenu = seed.uid_for("menu", seed.SUBMENU_KEY)
    children = {u: i for u, i in items.items() if i.get("parent_guid") == submenu}
    assert len(children) == len(seed.DIALOGS)
    for item in children.values():
        assert item.get("right") or item.get("roles") == ["superadmin"]  # jeder Eintrag ist abgesichert
    assert {i["right"] for i in children.values() if i.get("right")} == {"admin.benutzer", "admin.profile"}


def test_group_value_controls_use_the_group_as_field():
    for dialog in seed.DIALOGS:
        for gruppe, feld, typ, *_ in dialog["fields"]:
            if typ in ("grant_list",) or (typ == "access_map" and gruppe == "RIGHTS"):
                assert gruppe == feld  # Wert ist die ganze Gruppe (GRANTS, RIGHTS)
    assert {(d["table"], f[0]) for d in seed.DIALOGS for f in d["fields"] if f[2] == "grant_list"} == {("msy_security", "GRANTS"), ("sys_zugriffsprofile", "GRANTS")}
