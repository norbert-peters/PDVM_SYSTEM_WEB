"""Berechtigungskonzept Phase 0: Rollenquelle und Zugriff auf Benutzersaetze (docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md)."""
import asyncio
import copy
import types
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import access_service
from app.core import central_write_service as central
from app.core import user_access as ua
from app.core import view_service
from app.core.access_errors import AccessDeniedError
from app.core.error_handlers import register_error_handlers
from app.core.pdvm_datenbank import PdvmDatabase
from app.core.security import has_admin_rights, has_develop_rights, normalized_roles

MANDANT = str(uuid.uuid4())
OTHER = str(uuid.uuid4())
ME = str(uuid.uuid4())
TARGET = str(uuid.uuid4())


def gcs(*roles, user=ME, mandant=MANDANT):
    data = {"PERMISSIONS": {"ROLES": list(roles)}}
    # Zugriffsmodus `off`: diese Tests pruefen den Benutzerzugriff (Phase 0), nicht die Tabellenrechte (Phase 3)
    snapshot = access_service.compose(user=user, mandant=mandant, legacy_roles=roles, rights_row=None, profiles=[],
                                      catalog=access_service.Catalog(), mode="off")
    return types.SimpleNamespace(
        benutzer=types.SimpleNamespace(data=data), user_guid=user, mandant_guid=mandant,
        _system_pool=None, _mandant_pool=None, stichtag=2026337.0, _pdvm_table_cache={}, access=snapshot,
    )


def user(*, mandants=(MANDANT,), roles=("user",), **extra):
    return {"USER": {"VORNAME": "A"}, "SETTINGS": {"THEME": "light"}, "SECURITY": {"ACCOUNT_LOCKED": False},
            "PERMISSIONS": {"ROLES": list(roles)}, "MANDANTEN": {"LIST": list(mandants), "DEFAULT": mandants[0] if mandants else ""}, **extra}


# --- Rollenquelle ---------------------------------------------------------------------------------------------------------

def test_roles_come_only_from_permissions_roles():
    assert normalized_roles({"PERMISSIONS": {"ROLES": ["Admin", " Develop "]}}) == {"admin", "develop"}
    assert normalized_roles({"PERMISSIONS": {"ROLES": "user, Overlay"}}) == {"user", "overlay"}
    legacy = {"SECURITY": {"ROLE": "superadmin", "ROLES": ["admin"], "IS_ADMIN": True}, "SETTINGS": {"MODE": "admin"}}
    assert normalized_roles(legacy) == set()
    assert not has_admin_rights({"user_data": legacy}) and not has_develop_rights({"user_data": {"SETTINGS": {"MODE": "develop"}}})


# --- Sichtbarkeit ---------------------------------------------------------------------------------------------------------

def test_visibility_superadmin_admin_of_the_mandant_and_self_only():
    mine, foreign = user(), user(mandants=(OTHER,))
    assert ua.can_see_user(gcs("superadmin"), TARGET, foreign)
    assert ua.can_see_user(gcs("admin"), TARGET, mine) and not ua.can_see_user(gcs("admin"), TARGET, foreign)
    assert not ua.can_see_user(gcs("admin"), TARGET, user(mandants=()))
    assert not ua.can_see_user(gcs("user"), TARGET, mine)
    assert ua.can_see_user(gcs("user"), ME, foreign)  # der eigene Satz


def test_user_list_condition_is_limited_to_the_session_mandant():
    condition = ua.user_list_condition(gcs("admin"))
    assert MANDANT in condition and condition.startswith("daten @> '") and "'::jsonb AND NOT (" in condition  # Superadmins nie
    with pytest.raises(AccessDeniedError):
        ua.user_list_condition(gcs("admin", mandant="kein-uuid' OR 1=1 --"))


def test_superadmins_are_only_visible_to_superadmins_in_their_home_mandant():
    super_user = user(roles=("superadmin",), mandants=(MANDANT, OTHER))
    super_user["MANDANTEN"]["HOME"] = OTHER
    assert not ua.can_see_user(gcs("admin"), TARGET, super_user)  # Mandanten-Admin nie, auch wenn der Mandant in der Liste steht
    assert not ua.can_see_user(gcs("superadmin"), TARGET, super_user)  # angemeldet in einem anderen Mandanten als dem Heimat-Mandanten
    assert ua.can_see_user(gcs("superadmin", mandant=OTHER), TARGET, super_user)
    assert ua.can_see_user(gcs("superadmin", user=TARGET), TARGET, super_user)  # der eigene Satz
    assert ua.can_see_user(gcs("superadmin"), TARGET, user())  # normale Benutzer sieht der Superadmin ueberall
    no_home = user(roles=("superadmin",))
    assert not ua.can_see_user(gcs("superadmin"), TARGET, no_home)  # ohne Heimat-Mandant nirgends fuer andere sichtbar


def test_superadmin_list_condition_hides_foreign_superadmins_but_keeps_the_own_record_and_the_home_mandant():
    condition = ua.user_list_condition(gcs("superadmin"))
    assert "NOT (" in condition and ME in condition and f"= '{MANDANT}'" in condition and "HOME" in condition


def test_nobody_manages_a_superadmin_outside_the_home_mandant():
    super_user = user(roles=("superadmin",))
    super_user["MANDANTEN"]["HOME"] = OTHER
    locked = copy.deepcopy(super_user)
    locked["SECURITY"]["ACCOUNT_LOCKED"] = True
    for who in (gcs("admin"), gcs("superadmin")):
        with pytest.raises(AccessDeniedError):
            ua.guard_user_update(who, TARGET, super_user, locked)
        with pytest.raises(AccessDeniedError):
            ua.guard_user_delete(who, TARGET, super_user)
    ua.guard_user_update(gcs("superadmin", mandant=OTHER), TARGET, super_user, locked)
    ua.guard_user_delete(gcs("superadmin", mandant=OTHER), TARGET, super_user)


def test_a_new_or_appointed_superadmin_gets_the_session_mandant_as_home_mandant():
    created = ua.prepare_new_user(gcs("superadmin"), user(roles=("superadmin",), mandants=()))
    assert created["MANDANTEN"]["HOME"] == MANDANT
    plain = ua.prepare_new_user(gcs("superadmin"), user(mandants=()))
    assert "HOME" not in plain["MANDANTEN"]
    assert ua.complete_home(gcs("superadmin", mandant=OTHER), user(roles=("superadmin",)))["MANDANTEN"]["HOME"] == OTHER
    kept = user(roles=("superadmin",))
    kept["MANDANTEN"]["HOME"] = MANDANT
    assert ua.complete_home(gcs("superadmin", mandant=OTHER), kept)["MANDANTEN"]["HOME"] == MANDANT
    assert "HOME" not in ua.complete_home(gcs("admin"), user(roles=("superadmin",)))["MANDANTEN"]


# --- Aendern --------------------------------------------------------------------------------------------------------------

def test_admin_edits_users_of_the_mandant_but_never_roles_or_mandants():
    old = user()
    harmless = copy.deepcopy(old)
    harmless["USER"]["VORNAME"] = "B"
    harmless["SECURITY"]["ACCOUNT_LOCKED"] = True  # Sperren ist Admin-Sache
    ua.guard_user_update(gcs("admin"), TARGET, old, harmless)

    roles = copy.deepcopy(old)
    roles["PERMISSIONS"]["ROLES"] = ["user", "superadmin"]
    with pytest.raises(AccessDeniedError, match="Rollen"):
        ua.guard_user_update(gcs("admin"), TARGET, old, roles)

    mandants = copy.deepcopy(old)
    mandants["MANDANTEN"]["LIST"] = [MANDANT, OTHER]
    with pytest.raises(AccessDeniedError, match="Mandantenzuordnung"):
        ua.guard_user_update(gcs("admin"), TARGET, old, mandants)

    with pytest.raises(AccessDeniedError, match="angemeldeten Mandanten"):
        ua.guard_user_update(gcs("admin"), TARGET, user(mandants=(OTHER,)), harmless)


def test_equal_roles_in_another_order_or_case_are_no_change():
    old = user(roles=("user", "overlay"))
    new = copy.deepcopy(old)
    new["PERMISSIONS"]["ROLES"] = ["Overlay", "USER"]
    ua.guard_user_update(gcs("admin"), TARGET, old, new)
    new["PERMISSIONS"]["ROLES"] = "user,overlay"
    ua.guard_user_update(gcs("admin"), TARGET, old, new)


def test_admin_cannot_raise_own_roles_and_normal_users_only_touch_their_own_settings():
    me = user()
    raised = copy.deepcopy(me)
    raised["PERMISSIONS"]["ROLES"] = ["user", "admin"]
    with pytest.raises(AccessDeniedError):
        ua.guard_user_update(gcs("admin"), ME, me, raised)

    settings = copy.deepcopy(me)
    settings["SETTINGS"]["THEME"] = "dark"
    ua.guard_user_update(gcs("user"), ME, me, settings)
    with pytest.raises(AccessDeniedError):
        ua.guard_user_update(gcs("user"), TARGET, user(), settings)
    locked = copy.deepcopy(me)
    locked["SECURITY"]["ACCOUNT_LOCKED"] = True
    with pytest.raises(AccessDeniedError, match="Sicherheitsangaben"):
        ua.guard_user_update(gcs("user"), ME, me, locked)


def test_superadmin_and_internal_calls_are_not_restricted():
    old, new = user(mandants=(OTHER,)), user(mandants=(OTHER, MANDANT), roles=("superadmin",))
    ua.guard_user_update(gcs("superadmin"), TARGET, old, new)
    ua.guard_user_update(None, TARGET, old, new)  # kein Sitzungskontext (Login, Passwort-Dienste, Wartung)
    ua.guard_user_delete(gcs("superadmin"), TARGET, old)


# --- Loeschen und Anlegen -------------------------------------------------------------------------------------------------

def test_admin_deletes_only_users_that_belong_to_the_own_mandant_alone():
    ua.guard_user_delete(gcs("admin"), TARGET, user())
    for victim, uid in ((user(mandants=(MANDANT, OTHER)), TARGET), (user(mandants=(OTHER,)), TARGET), (user(), ME)):
        with pytest.raises(AccessDeniedError):
            ua.guard_user_delete(gcs("admin"), uid, victim)
    with pytest.raises(AccessDeniedError):
        ua.guard_user_delete(gcs("user"), TARGET, user())


def test_new_users_of_an_admin_belong_to_the_mandant_and_start_without_roles():
    template = {"PERMISSIONS": {"ROLES": ["admin"]}, "MANDANTEN": {"LIST": [], "DEFAULT": ""}, "USER": {}}
    out = ua.prepare_new_user(gcs("admin"), template)
    assert out["PERMISSIONS"]["ROLES"] == [] and out["MANDANTEN"] == {"LIST": [MANDANT], "DEFAULT": MANDANT}
    assert template["PERMISSIONS"]["ROLES"] == ["admin"]  # Vorlage bleibt unveraendert

    sup = ua.prepare_new_user(gcs("superadmin"), {"PERMISSIONS": {"ROLES": ["user"]}, "MANDANTEN": {"LIST": [OTHER], "DEFAULT": OTHER}})
    assert sup["PERMISSIONS"]["ROLES"] == ["user"] and sup["MANDANTEN"]["LIST"] == [OTHER]
    assert ua.prepare_new_user(gcs("superadmin"), template)["MANDANTEN"]["LIST"] == [MANDANT]
    with pytest.raises(AccessDeniedError):
        ua.prepare_new_user(gcs("user"), template)


# --- Zentraler Schreibweg und Fehlerabbildung -----------------------------------------------------------------------------

@pytest.fixture
def fake_db(monkeypatch):
    state = {"old": user(), "updates": [], "created": []}

    async def get_by_uid(self, uid, **kw):
        return {"daten": copy.deepcopy(state["old"])} if state["old"] is not None else None

    async def update(self, uid, **kw):
        state["updates"].append(kw)
        return {"uid": uid}

    async def create(self, **kw):
        state["created"].append(kw)
        return {"uid": kw["uid"]}

    monkeypatch.setattr(PdvmDatabase, "get_by_uid", get_by_uid)
    monkeypatch.setattr(PdvmDatabase, "update", update)
    monkeypatch.setattr(PdvmDatabase, "create", create)

    async def no_immutable(**kw):
        return None

    monkeypatch.setattr(central, "enforce_immutable_fields", no_immutable)
    return state


def test_gateway_blocks_role_changes_of_an_admin_before_writing(fake_db):
    new = copy.deepcopy(fake_db["old"])
    new["PERMISSIONS"]["ROLES"] = ["superadmin"]
    with pytest.raises(AccessDeniedError):
        asyncio.run(central.update_record_central(table_name="asy_benutzer", uid=TARGET, daten=new, gcs=gcs("admin")))
    assert fake_db["updates"] == []

    new["PERMISSIONS"]["ROLES"] = ["user"]
    new["USER"]["VORNAME"] = "Neu"
    asyncio.run(central.update_record_central(table_name="asy_benutzer", uid=TARGET, daten=new, gcs=gcs("admin")))
    assert len(fake_db["updates"]) == 1


def test_gateway_create_and_delete_follow_the_user_rules(fake_db):
    created = asyncio.run(central.create_record_central(
        table_name="asy_benutzer", daten={"PERMISSIONS": {"ROLES": ["admin"]}, "MANDANTEN": {"LIST": []}}, name="n", gcs=gcs("admin")))
    stored = fake_db["created"][0]["daten"]
    assert stored["PERMISSIONS"]["ROLES"] == [] and stored["MANDANTEN"]["LIST"] == [MANDANT] and created["uid"]
    with pytest.raises(AccessDeniedError):
        asyncio.run(central.create_record_central(table_name="asy_benutzer", daten={}, name="n", gcs=gcs("user")))
    with pytest.raises(AccessDeniedError):
        asyncio.run(central.delete_record_central(table_name="asy_benutzer", uid=ME, gcs=gcs("admin")))


def test_other_tables_and_internal_callers_are_untouched(fake_db):
    asyncio.run(central.update_record_central(table_name="msy_layout", uid=TARGET, daten={"X": 1}, gcs=gcs("user")))
    broken = copy.deepcopy(fake_db["old"])
    broken["PERMISSIONS"]["ROLES"] = ["superadmin"]
    asyncio.run(central.update_record_central(table_name="asy_benutzer", uid=TARGET, daten=broken))  # ohne Sitzung
    assert len(fake_db["updates"]) == 2


def test_access_denied_becomes_403_with_a_readable_message():
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/x")
    def x():
        raise AccessDeniedError("Rollen darf nur ein superadmin ändern")

    res = TestClient(app).get("/x")
    assert res.status_code == 403 and res.json() == {"detail": "Rollen darf nur ein superadmin ändern"}


# --- Benutzerliste im View-Service ----------------------------------------------------------------------------------------

def test_view_user_list_is_empty_for_normal_users_and_limited_to_the_mandant_for_admins(monkeypatch):
    seen = []

    async def get_all(self, where="", **kw):
        seen.append(where)
        return []

    monkeypatch.setattr(PdvmDatabase, "get_all", get_all)

    assert asyncio.run(view_service.load_view_base_rows(gcs("user"), "asy_benutzer", limit=10)) == []
    assert seen == []
    asyncio.run(view_service.load_view_base_rows(gcs("admin"), "asy_benutzer", limit=10, include_historisch=False))
    assert MANDANT in seen[0] and seen[0].startswith("(historisch = 0) AND daten @>")
    seen.clear()
    asyncio.run(view_service.load_view_base_rows(gcs("superadmin"), "asy_benutzer", limit=10, include_historisch=False))
    assert seen[0].startswith("(historisch = 0) AND (NOT (") and "HOME" in seen[0]  # fremde Superadmins nur im Heimat-Mandanten
