"""Berechtigungskonzept Phase 2: Anwendungskatalog, Mandantenfreigabe, Startmenue je Mandant (docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md)."""
import asyncio
import copy
import sys
import types
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

from app.api import menu  # noqa: E402
from app.core import access_guard as guard  # noqa: E402
from app.core import access_records as ar  # noqa: E402
from app.core import access_service as svc  # noqa: E402
from app.core.access_errors import AccessDeniedError  # noqa: E402
import migrate_apps_v1 as mig  # noqa: E402
import seed_access_v1 as seed  # noqa: E402
from test_access_phase1 import catalog  # noqa: E402

MANDANT = str(uuid.uuid4())
ME = str(uuid.uuid4())
STAMP = "2026338.0"
M_ADMIN, M_PERSONAL, M_START, M_OTHER_START = (str(uuid.uuid4()) for _ in range(4))

APPS = {
    "start": {"kind": "start", "menu": M_START, "right": "", "default_enabled": True, "sort": 0},
    "administration": {"kind": "app", "menu": M_ADMIN, "right": "app.administration", "default_enabled": True, "sort": 10},
    "personalwesen": {"kind": "app", "menu": M_PERSONAL, "right": "app.personalwesen", "default_enabled": True, "sort": 40},
    "kasse": {"kind": "app", "menu": str(uuid.uuid4()), "right": "app.kasse", "default_enabled": False, "sort": 60},
}


def snap(*, roles=("user",), system=(), grants=(), config=None, apps=None):
    profile = {"ROOT": {"SELF_GUID": str(uuid.uuid4())}, "GRANTS": {f"g{i}": {"RIGHT": r, "LEVEL": "r"} for i, r in enumerate(grants)}}
    row = ar.build_user_rights(ME, MANDANT, "me", roles, [], STAMP)
    return svc.compose(user=ME, mandant=MANDANT, legacy_roles=list(system), rights_row=row, profiles=[profile], catalog=catalog(),
                       applications=APPS if apps is None else apps, mandant_config=config or {})


# --- Verfuegbarkeit ---------------------------------------------------------------------------------------------------

def test_an_app_needs_catalog_mandant_release_and_the_users_right():
    s = snap(grants=["app.administration"])
    assert s.apps == {"administration"} and s.app_menus == {"administration": M_ADMIN} and s.app_available("ADMINISTRATION")
    assert not s.app_available("personalwesen") and not s.app_available("unbekannt")  # ohne Recht bzw. nicht im Katalog

    blocked = snap(grants=["app.administration", "app.personalwesen"], config={"APPS": {"personalwesen": False}})
    assert blocked.apps == {"administration"}  # der Mandant sperrt
    assert snap(grants=["app.personalwesen"], config={"APPS": {"PERSONALWESEN": True}}).apps == {"personalwesen"}  # Grossschreibung egal


def test_apps_that_are_not_enabled_by_default_need_an_explicit_release():
    assert "kasse" not in snap(grants=["app.kasse"]).apps
    assert "kasse" in snap(grants=["app.kasse"], config={"APPS": {"kasse": True}}).apps


def test_superadmin_sees_every_active_app_even_if_the_mandant_blocks_it():
    s = snap(system=["superadmin"], config={"APPS": {"personalwesen": False}})
    assert s.apps == {"administration", "personalwesen", "kasse"} and set(s.app_menus) == s.apps
    assert "start" not in s.apps  # das Startmenue ist keine Anwendung


def test_start_menu_comes_from_the_catalog_and_the_mandant_may_override_it():
    assert snap().start_menu == M_START
    assert snap(config={"START_MENU": M_OTHER_START.upper()}).start_menu == M_OTHER_START
    assert snap(apps={}).start_menu == "" and snap(apps={}).apps == frozenset()  # ohne Katalog nichts verfuegbar


def test_admin_role_alone_grants_no_apps_they_come_from_profiles_or_roles_with_rights():
    assert snap(roles=("admin",)).apps == frozenset()
    assert snap(roles=("admin",), grants=["app.administration"]).apps == {"administration"}


# --- Menuefilter -------------------------------------------------------------------------------------------------------

def _start_menu():
    def app(name):
        return {"label": name, "command": {"handler": "open_app_menu", "params": {"app_name": name.upper()}}}

    return {
        "admin": app("Administration"), "personal": app("Personalwesen"),
        "branch": {"label": "Fachbereiche", "type": "SUBMENU"},
        "kasse": {**app("Kasse"), "parent_guid": "branch"},
        "logout": {"label": "Abmelden", "command": {"handler": "logout"}},
    }


def test_start_menu_hides_unavailable_apps_and_branches_that_become_empty():
    visible = menu.filter_menu_group_by_apps(_start_menu(), {"administration"})
    assert set(visible) == {"admin", "logout"}  # Personalwesen, Kasse und der leere Zweig entfallen
    assert set(menu.filter_menu_group_by_apps(_start_menu(), {"administration", "kasse", "personalwesen"})) == set(_start_menu())
    assert menu.filter_menu_group_by_apps(_start_menu(), {"ADMINISTRATION"}).keys() == {"admin", "logout"}


def test_plain_entries_and_missing_params_stay_visible():
    items = {"a": {"label": "A"}, "b": {"label": "B", "command": {"handler": "open_app_menu"}}, "c": {"label": "C", "command": None}}
    assert menu.filter_menu_group_by_apps(items, set()) == items


# --- Endpunkte ---------------------------------------------------------------------------------------------------------

class FakeMenu:
    def __init__(self, groups):
        self.groups = groups

    def get_value_by_group(self, name):
        return copy.deepcopy(self.groups.get(name, {}))


def endpoint_gcs(snapshot):
    return types.SimpleNamespace(access=snapshot, user_guid=ME, mandant_guid=MANDANT, _system_pool=None, _mandant_pool=None,
                                 benutzer=types.SimpleNamespace(data={}))


@pytest.fixture
def menus(monkeypatch):
    loaded = []

    async def load(table, guid, system_pool=None):
        loaded.append(guid)
        return FakeMenu({"ROOT": {"NAME": "x"}, "GRUND": {}, "VERTIKAL": _start_menu()})

    async def expand(items, group, pool):
        return items

    async def no_tooltips(*args, **kwargs):
        return None

    monkeypatch.setattr(menu.PdvmCentralDatabase, "load", load)
    monkeypatch.setattr(menu, "expand_templates", expand)
    monkeypatch.setattr(menu, "attach_tooltips", no_tooltips)
    return loaded


def run(coro):
    return asyncio.run(coro)


def test_start_menu_endpoint_uses_the_mandant_menu_and_filters_the_apps(menus):
    result = run(menu.get_start_menu(current_user={}, gcs=endpoint_gcs(snap(grants=["app.administration"], config={"START_MENU": M_OTHER_START}))))
    assert menus == [M_OTHER_START] and result["uid"] == M_OTHER_START
    assert {i["label"] for i in result["menu_data"]["VERTIKAL"].values()} == {"Administration", "Abmelden"}
    with pytest.raises(Exception, match="Kein Startmenü"):
        run(menu.get_start_menu(current_user={}, gcs=endpoint_gcs(snap(apps={}))))


def test_app_menu_endpoint_answers_no_permission_without_availability_and_loads_the_catalog_menu(menus):
    gcs = endpoint_gcs(snap(grants=["app.administration"]))
    denied = run(menu.get_app_menu("PERSONALWESEN", current_user={}, gcs=gcs))
    assert denied["error"] == "NO_PERMISSION" and menus == []
    ok = run(menu.get_app_menu("Administration", current_user={}, gcs=gcs))
    assert menus == [M_ADMIN] and ok["name"] == "Administration" and "error" not in ok
    no_menu = snap(grants=["app.administration"], apps={"administration": {**APPS["administration"], "menu": ""}})
    assert run(menu.get_app_menu("administration", current_user={}, gcs=endpoint_gcs(no_menu)))["error"] == "NO_MENU"


# --- Schreib-Guard ------------------------------------------------------------------------------------------------------

def mandant_record(**config):
    return {"ROOT": {"X": 1}, "CONFIG": {"THEME_GUID": "t", **config}}


def write_mandant(new, old, snapshot):
    return run(guard.guard_write(table="asy_mandanten", uid=uuid.UUID(MANDANT), new_daten=new, old_daten=old,
                                 gcs=types.SimpleNamespace(access=snapshot, mandant_guid=MANDANT, user_guid=ME, _system_pool=None)))


def test_only_the_superadmin_changes_app_release_start_menu_and_access_mode():
    admin, sup = snap(roles=("admin",)), snap(system=["superadmin"])
    old = mandant_record(APPS={"a": True})
    write_mandant(mandant_record(APPS={"a": True}, THEME_GUID="neu"), old, admin)  # andere Einstellungen bleiben dem Admin
    for change in ({"APPS": {"a": False}}, {"START_MENU": M_START}, {"ACCESS_MODE": "off"}):
        with pytest.raises(AccessDeniedError, match="superadmin"):
            write_mandant(mandant_record(**{"APPS": {"a": True}, **change}), old, admin)
        write_mandant(mandant_record(**{"APPS": {"a": True}, **change}), old, sup)


def test_the_application_catalog_is_for_superadmin_only_and_validated():
    record = ar.build_application("kasse", "app", M_ADMIN, {"DE-DE": "Kasse", "EN-US": "Register"}, STAMP, STAMP)
    kwargs = dict(table=ar.APPLICATIONS_TABLE, uid=uuid.uuid4(), old_daten=None)
    with pytest.raises(AccessDeniedError):
        run(guard.guard_write(new_daten=record, gcs=types.SimpleNamespace(access=snap(roles=("admin",)), mandant_guid=MANDANT, user_guid=ME), **kwargs))
    sup = types.SimpleNamespace(access=snap(system=["superadmin"]), mandant_guid=MANDANT, user_guid=ME)
    assert run(guard.guard_write(new_daten=record, gcs=sup, **kwargs)) == record
    broken = copy.deepcopy(record)
    broken["ROOT"]["RIGHT"] = "app.falsch"
    broken["ROOT"]["MENU"] = "keine-guid"
    errors = ar.validate_application(broken)
    assert len(errors) == 2
    with pytest.raises(ValueError):
        run(guard.guard_write(new_daten=broken, gcs=sup, **kwargs))


# --- Migration ----------------------------------------------------------------------------------------------------------

def test_migration_takes_the_most_common_menu_and_builds_valid_catalog_records():
    users = [{"MEINEAPPS": {"START": {"MENU": "S1"}, "ADMINISTRATION": {"MENU": M_ADMIN}, "FINANZWESEN": {"MENU": ""}}},
             {"MEINEAPPS": {"START": {"MENU": "S1"}, "ADMINISTRATION": {"MENU": M_ADMIN.upper()}, "PERSONALWESEN": {"MENU": M_PERSONAL}}},
             {"MEINEAPPS": {"ADMINISTRATION": {"MENU": M_START}}}, {}]
    menus = mig.collect_menus(users)
    assert menus == {"start": "s1", "administration": M_ADMIN, "personalwesen": M_PERSONAL}
    menus["start"] = M_START
    records = mig.application_records(menus, STAMP)
    assert [name for _, name, _ in records] == ["start", "administration", "personalwesen"]
    assert not [e for _, _, d in records for e in ar.validate_application(d)]
    admin = next(d for _, n, d in records if n == "administration")
    assert admin["ROOT"]["RIGHT"] == "app.administration" and admin["ROOT"]["KIND"] == "app" and admin["DE-DE"]["LABEL"] == "Administration"
    assert next(d for _, n, d in records if n == "start")["ROOT"]["RIGHT"] == ""


def test_migration_only_adds_missing_app_keys_to_the_mandant_config():
    assert mig.apps_config({}, ["a", "b"]) == {"a": True, "b": True}
    assert mig.apps_config({"APPS": {"a": False}}, ["a", "b"]) == {"a": False, "b": True}
    assert mig.apps_config({"APPS": {"A": False, "b": True}}, ["a", "b"]) is None
    assert ar.APPLICATIONS_TABLE == "sys_anwendungen" and "sys_anwendungen" in seed.SYSTEM_TABLES
