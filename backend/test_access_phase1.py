"""Berechtigungskonzept Phase 1: Datensatzformen, wirksamer Zugriff, Guards, Migration (docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md)."""
import asyncio
import copy
import sys
import types
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

from app.core import access_guard as guard  # noqa: E402
from app.core import access_records as ar  # noqa: E402
from app.core import access_service as svc  # noqa: E402
from app.core import central_write_service as central  # noqa: E402
from app.core import mandant_member_service as members  # noqa: E402
from app.core import security  # noqa: E402
from app.core.access_errors import AccessDeniedError  # noqa: E402
from app.core.pdvm_datenbank import PdvmDatabase  # noqa: E402
from app.core.user_manager import UserManager  # noqa: E402
import migrate_access_v1 as migrate  # noqa: E402
import seed_access_v1 as seed  # noqa: E402

MANDANT = str(uuid.uuid4())
OTHER = str(uuid.uuid4())
ME = str(uuid.uuid4())
TARGET = str(uuid.uuid4())
STAMP = "2026338.0"


def catalog() -> svc.Catalog:
    records = seed.build_records(STAMP)
    roles = {d["ROOT"]["KEY"]: {"scope": d["ROOT"]["SCOPE"], "implies": d["ROOT"]["IMPLIES"], "delegable_by": d["ROOT"]["DELEGABLE_BY"],
                                "rights": d["RIGHTS"]} for _, _, d in records[ar.ROLES_TABLE]}
    rights = {d["ROOT"]["KEY"]: {"kind": d["ROOT"]["KIND"], "tables": d["ROOT"]["TABLES"]} for _, _, d in records[ar.RIGHTS_TABLE]}
    return svc.Catalog(roles, rights)


def snapshot(*roles, mandant=MANDANT, row=True, profiles=(), mode="audit", system=()):
    """Wirksamer Zugriff: `roles` sind Mandantenrollen (asy_rechte), `system` Systemrollen (PERMISSIONS.ROLES)."""
    rights_row = ar.build_user_rights(ME, mandant, "me", roles, [], STAMP) if row else None
    legacy = list(system) + ([] if row else list(roles))
    return svc.compose(user=ME, mandant=mandant, legacy_roles=legacy, rights_row=rights_row, profiles=list(profiles), catalog=catalog(), mode=mode)


def gcs_with(snap, mandant=MANDANT):
    return types.SimpleNamespace(access=snap, user_guid=ME, mandant_guid=mandant, _system_pool=None, _mandant_pool=None,
                                 benutzer=types.SimpleNamespace(data={"PERMISSIONS": {"ROLES": sorted(snap.roles)}}))


# --- Datensatzformen --------------------------------------------------------------------------------------------------

def test_uids_are_stable_and_levels_compare_as_expected():
    assert ar.user_rights_uid(ME, MANDANT) == ar.user_rights_uid(ME.upper(), MANDANT.upper())
    assert ar.user_rights_uid(ME, MANDANT) != ar.user_rights_uid(ME, OTHER)
    assert ar.profile_uid(MANDANT, "a") != ar.profile_uid(OTHER, "a")
    assert ar.level_allows("w", "r") and ar.level_allows("w", "w") and ar.level_allows("r", "r")
    assert not ar.level_allows("r", "w") and not ar.level_allows("", "r") and not ar.level_allows("w", "x")
    assert ar.max_level("r", "w") == "w" and ar.max_level("", "r") == "r"


def test_seed_records_are_valid_and_carry_german_and_english_labels():
    records = seed.build_records(STAMP)
    for table, rows in records.items():
        keys = [name for _, name, _ in rows]
        assert len(keys) == len(set(keys)), table
        for uid, name, daten in rows:
            assert daten["ROOT"]["SELF_GUID"] == uid and daten["ROOT"]["KEY"] == name
            assert all(daten[lang]["LABEL"] and daten[lang]["STATUS"] == "approved" for lang in ar.LANGUAGES), name
    assert not [e for _, _, d in records[ar.RIGHTS_TABLE] for e in ar.validate_right(d)]
    assert not [e for _, _, d in records[ar.ROLES_TABLE] for e in ar.validate_role(d)]
    assert not [e for _, _, d in records[ar.PROFILE_TEMPLATE_TABLE] for e in ar.validate_profile(d)]
    roles = {d["ROOT"]["KEY"]: d for _, _, d in records[ar.ROLES_TABLE]}
    assert roles["admin"]["ROOT"]["SCOPE"] == "mandant" and "admin" in roles["admin"]["ROOT"]["DELEGABLE_BY"]
    assert roles["superadmin"]["ROOT"]["SCOPE"] == "system" and roles["superadmin"]["ROOT"]["DELEGABLE_BY"] == ["superadmin"]
    tables = [t for _, _, d in records[ar.RIGHTS_TABLE] for t in d["ROOT"]["TABLES"]]
    assert len(tables) == len(set(tables)), "eine Tabelle haengt an hoechstens einem Recht"


def test_validators_reject_broken_records():
    assert ar.validate_grants({"g": {"RIGHT": "Falsch Schluessel", "LEVEL": "x", "SCOPE": {"abteilung": ["A"]}}})
    assert not ar.validate_grants({"g": {"RIGHT": "personal.stamm", "LEVEL": "w", "SCOPE": {"ABTEILUNG": ["A", {"FROM": "C", "TO": "F"}]}}})
    assert ar.validate_user_rights({"ROOT": {"USER": "x", "MANDANT": MANDANT}, "ACCESS": {"ROLES": ["Ungueltig!"], "PROFILES": ["kein-uuid"]}})
    assert not ar.validate_user_rights(ar.build_user_rights(ME, MANDANT, "n", ["admin"], [str(uuid.uuid4())], STAMP))


# --- Wirksamer Zugriff ------------------------------------------------------------------------------------------------

def test_without_a_catalog_everything_stays_global_like_before():
    snap = svc.compose(user=ME, mandant=MANDANT, legacy_roles=["Admin", "developer"], rights_row=None, profiles=[], catalog=svc.Catalog())
    assert snap.roles == {"admin", "develop"} and snap.legacy and snap.system_roles == snap.roles and not snap.mandant_roles


def test_mandant_roles_come_from_the_rights_record_and_legacy_roles_are_ignored_once_it_exists():
    migrated = svc.compose(user=ME, mandant=MANDANT, legacy_roles=["superadmin", "admin"],
                           rights_row=ar.build_user_rights(ME, MANDANT, "n", ["user"], [], STAMP), profiles=[], catalog=catalog())
    assert migrated.roles == {"superadmin", "user"} and not migrated.legacy and migrated.unrestricted
    assert snapshot("admin", system=["develop"]).roles == {"admin", "develop"}
    assert snapshot("admin", row=False).legacy  # Rueckfall: noch nicht migriert
    assert snapshot("admin", row=False).roles == {"admin"}


def test_admin_is_admin_only_in_its_own_mandant_rights_record():
    here, there = snapshot("admin", mandant=MANDANT), snapshot("user", mandant=OTHER)
    assert here.has_role("admin") and not there.has_role("admin")
    assert here.allows("admin.benutzer", "w") and not there.allows("admin.benutzer", "r")


def test_rights_are_the_highest_level_from_roles_and_profiles_and_unknown_roles_stay_global():
    profile = {"ROOT": {"SELF_GUID": str(uuid.uuid4())}, "GRANTS": {
        "g1": {"RIGHT": "personal.stamm", "LEVEL": "r", "SCOPE": {"ABTEILUNG": ["A", {"FROM": "C", "TO": "F"}]}},
        "g2": {"RIGHT": "personal.stamm", "LEVEL": "w", "SCOPE": {"ABTEILUNG": ["A"]}},
        "g3": {"RIGHT": "app.personalwesen", "LEVEL": "r"}, "g4": {"RIGHT": "kaputt", "LEVEL": "x"}}}
    snap = snapshot("user", profiles=[profile])
    assert snap.rights["personal.stamm"] == "w" and snap.allows("personal.stamm", "r") and snap.allows("app.personalwesen", "r")
    assert not snap.allows("app.personalwesen", "w") and "kaputt" not in snap.rights and len(snap.grants) == 3
    assert snap.grants[0].scope["ABTEILUNG"][1] == (("FROM", "C"), ("TO", "F"))
    assert snapshot("admin").rights["admin.benutzer"] == "w" and snapshot("user").rights == {}
    odd = svc.compose(user=ME, mandant=MANDANT, legacy_roles=["gibtsnicht"], rights_row=None, profiles=[], catalog=catalog())
    assert odd.system_roles == {"gibtsnicht"}


def test_superadmin_is_unrestricted_and_mode_falls_back_to_audit():
    snap = snapshot(system=["superadmin"], mode="nonsense")
    assert snap.unrestricted and snap.allows("personal.stamm", "w") and snap.level_of("x.y") == "w" and snap.mode == "audit"


def test_snapshot_expires_after_a_change_and_roles_follow_the_session_snapshot(monkeypatch):
    snap = snapshot("admin")
    gcs = gcs_with(snap)
    assert asyncio.run(svc.get_access(gcs)) is snap
    svc.invalidate_access()
    monkeypatch.setattr(svc, "build_access", lambda g: asyncio.sleep(0, result=snapshot("user")))
    assert asyncio.run(svc.get_access(gcs)).roles == {"user"}
    assert security.session_roles(gcs) == {"user"}
    assert security.session_has_admin_rights(gcs_with(snapshot("admin"))) and not security.session_has_admin_rights(gcs_with(snapshot("user")))


def test_token_roles_are_replaced_by_the_effective_roles_of_the_session(monkeypatch):
    from app.core import pdvm_central_systemsteuerung as pcs

    gcs = gcs_with(snapshot("admin", system=["overlay"]))
    monkeypatch.setattr(pcs, "peek_gcs_session", lambda token: gcs if token == "t" else None)
    token_data = {"PERMISSIONS": {"ROLES": ["superadmin", "admin", "user"]}, "USER": {"X": 1}}
    out = asyncio.run(security._with_effective_roles("t", token_data))
    assert out["PERMISSIONS"]["ROLES"] == ["admin", "overlay"] and out["USER"] == {"X": 1}
    assert token_data["PERMISSIONS"]["ROLES"] == ["superadmin", "admin", "user"]  # Original unveraendert
    assert asyncio.run(security._with_effective_roles("anderes", token_data)) is token_data


# --- Guards ---------------------------------------------------------------------------------------------------------

@pytest.fixture
def db(monkeypatch):
    state = {"admins": 1, "profiles": {}, "old": None, "rows": [], "updates": [], "created": []}

    async def get_all(self, where="", params=(), **kw):
        if self.table_name == ar.USER_RIGHTS_TABLE:
            return [{"uid": uuid.uuid4()} for _ in range(state["admins"])]
        if self.table_name == ar.PROFILE_TABLE:
            return [{"uid": uuid.UUID(u), "daten": d} for u, d in state["profiles"].items() if uuid.UUID(u) in params[0]]
        return state["rows"]

    async def get_by_uid(self, uid, **kw):
        return {"daten": copy.deepcopy(state["old"])} if state["old"] is not None else None

    async def update(self, uid, **kw):
        state["updates"].append(kw)
        return {"uid": uid}

    async def create(self, **kw):
        state["created"].append(kw)
        return {"uid": kw["uid"]}

    async def load_catalog(pool):
        return catalog()

    async def no_immutable(**kw):
        return None

    monkeypatch.setattr(PdvmDatabase, "get_all", get_all)
    monkeypatch.setattr(PdvmDatabase, "get_by_uid", get_by_uid)
    monkeypatch.setattr(PdvmDatabase, "update", update)
    monkeypatch.setattr(PdvmDatabase, "create", create)
    monkeypatch.setattr(svc, "load_catalog", load_catalog)
    monkeypatch.setattr(central, "enforce_immutable_fields", no_immutable)
    return state


def run(coro):
    return asyncio.run(coro)


def rights_record(roles=("user",), profiles=(), user=TARGET, mandant=MANDANT):
    return ar.build_user_rights(user, mandant, "n", roles, profiles, STAMP)


def write_rights(daten, snap, *, old=None, user=TARGET, mandant=MANDANT):
    uid = uuid.UUID(ar.user_rights_uid(user, mandant))
    return run(guard.guard_write(table=ar.USER_RIGHTS_TABLE, uid=uid, new_daten=daten, old_daten=old, gcs=gcs_with(snap, mandant=MANDANT)))


def test_catalog_tables_are_for_superadmin_only(db):
    admin = snapshot("admin")
    role = seed.build_records(STAMP)[ar.ROLES_TABLE][0][2]
    with pytest.raises(AccessDeniedError):
        run(guard.guard_write(table=ar.ROLES_TABLE, uid=uuid.uuid4(), new_daten=role, old_daten=None, gcs=gcs_with(admin)))
    run(guard.guard_write(table=ar.ROLES_TABLE, uid=uuid.uuid4(), new_daten=role, old_daten=None, gcs=gcs_with(snapshot(system=["superadmin"]))))
    broken = copy.deepcopy(role)
    broken["ROOT"]["SCOPE"] = "irgendwas"
    with pytest.raises(ValueError):
        run(guard.guard_write(table=ar.ROLES_TABLE, uid=uuid.uuid4(), new_daten=broken, old_daten=None, gcs=gcs_with(snapshot(system=["superadmin"]))))
    # ohne Session (Seed, Migration) keine Pruefung
    assert run(guard.guard_write(table=ar.ROLES_TABLE, uid=uuid.uuid4(), new_daten={}, old_daten=None, gcs=None)) == {}


def test_admin_appoints_admins_and_users_in_the_own_mandant(db):
    admin = snapshot("admin")
    write_rights(rights_record(["user", "admin"]), admin, old=rights_record(["user"]))
    with pytest.raises(AccessDeniedError, match="Mandanten"):
        write_rights(rights_record(["user"], mandant=OTHER), admin, mandant=OTHER)
    with pytest.raises(AccessDeniedError):
        write_rights(rights_record(["user"]), snapshot("user"))  # ohne Recht admin.benutzer


def test_admin_cannot_hand_out_system_roles_or_unknown_roles_or_drop_the_last_admin(db):
    admin = snapshot("admin")
    for role in ("superadmin", "overlay", "gibtsnicht"):
        with pytest.raises(AccessDeniedError, match="nicht vergeben"):
            write_rights(rights_record(["user", role]), admin, old=rights_record(["user"]))
    db["admins"] = 0
    with pytest.raises(AccessDeniedError, match="letzte admin"):
        write_rights(rights_record(["user"]), admin, old=rights_record(["admin"]))
    db["admins"] = 1
    write_rights(rights_record(["user"]), admin, old=rights_record(["admin"]))
    # der Rechtesatz gehoert unveraenderlich zu Benutzer und Mandant
    with pytest.raises(AccessDeniedError):
        write_rights(rights_record(["user"], user=ME), admin, old=rights_record(["user"]))


def test_superadmin_may_hand_out_any_role_validated(db):
    sup = snapshot(system=["superadmin"])
    write_rights(rights_record(["admin"]), sup, old=None)
    bad = rights_record(["admin"])
    bad["ACCESS"]["PROFILES"] = ["kein-uuid"]
    with pytest.raises(ValueError):
        write_rights(bad, sup)


def test_profiles_must_belong_to_the_mandant_and_stay_within_the_admins_own_rights(db):
    admin = snapshot("admin")
    inside, outside = str(uuid.uuid4()), str(uuid.uuid4())
    db["profiles"][inside] = {"GRANTS": {"g": {"RIGHT": "admin.benutzer", "LEVEL": "r"}}}
    db["profiles"][outside] = {"GRANTS": {"g": {"RIGHT": "personal.stamm", "LEVEL": "w"}}}  # hat der Admin selbst nicht
    write_rights(rights_record(["user"], [inside]), admin, old=rights_record(["user"]))
    with pytest.raises(AccessDeniedError, match="über die eigenen Rechte"):
        write_rights(rights_record(["user"], [outside]), admin, old=rights_record(["user"]))
    with pytest.raises(AccessDeniedError, match="nicht zum angemeldeten Mandanten"):
        write_rights(rights_record(["user"], [str(uuid.uuid4())]), admin, old=rights_record(["user"]))


def test_admin_maintains_profiles_only_within_own_rights_and_known_rights(db):
    admin = snapshot("admin")
    uid = uuid.uuid4()

    def profile(*grants):
        return {"ROOT": {"KEY": "p"}, "GRANTS": {f"g{i}": g for i, g in enumerate(grants)}}

    ok = profile({"RIGHT": "admin.benutzer", "LEVEL": "r"})
    assert run(guard.guard_write(table=ar.PROFILE_TABLE, uid=uid, new_daten=ok, old_daten=None, gcs=gcs_with(admin))) == ok
    with pytest.raises(AccessDeniedError, match="eigenen Rechte"):
        run(guard.guard_write(table=ar.PROFILE_TABLE, uid=uid, new_daten=profile({"RIGHT": "personal.stamm", "LEVEL": "r"}), old_daten=None, gcs=gcs_with(admin)))
    with pytest.raises(ValueError, match="Unbekanntes Recht"):
        run(guard.guard_write(table=ar.PROFILE_TABLE, uid=uid, new_daten=profile({"RIGHT": "gibt.es.nicht", "LEVEL": "r"}), old_daten=None, gcs=gcs_with(admin)))
    with pytest.raises(AccessDeniedError):
        run(guard.guard_write(table=ar.PROFILE_TABLE, uid=uid, new_daten=ok, old_daten=None, gcs=gcs_with(snapshot("user"))))
    reserved = uuid.UUID("66666666-6666-6666-6666-666666666666")
    assert run(guard.guard_write(table=ar.PROFILE_TABLE, uid=reserved, new_daten={"X": 1}, old_daten=None, gcs=gcs_with(snapshot("user")))) == {"X": 1}


def test_gateway_runs_the_guards_and_invalidates_the_access_of_all_sessions(db):
    before = svc._epoch
    sup = gcs_with(snapshot(system=["superadmin"]))
    run(central.create_record_central(table_name=ar.USER_RIGHTS_TABLE, uid=ar.user_rights_uid(TARGET, MANDANT), daten=rights_record(["admin"]),
                                      name="n", gcs=sup))
    assert svc._epoch > before and len(db["created"]) == 1
    with pytest.raises(AccessDeniedError):
        run(central.create_record_central(table_name=ar.USER_RIGHTS_TABLE, uid=ar.user_rights_uid(TARGET, MANDANT), daten=rights_record(["admin"]),
                                          name="n", gcs=gcs_with(snapshot("user"))))
    with pytest.raises(AccessDeniedError):
        run(central.delete_record_central(table_name=ar.RIGHTS_TABLE, uid=uuid.uuid4(), gcs=gcs_with(snapshot("admin"))))


def test_assigning_a_mandant_later_creates_the_missing_rights_record(db, monkeypatch):
    seen = []

    async def ensure(user_uid, daten):
        seen.append((str(user_uid), daten["MANDANTEN"]["LIST"]))
        return 1

    monkeypatch.setattr(members, "ensure_rights_for_new_user", ensure)
    daten = {"MANDANTEN": {"LIST": [MANDANT], "DEFAULT": MANDANT}}
    run(central.update_record_central(table_name="asy_benutzer", uid=TARGET, daten=daten, name="n"))
    assert seen == [(TARGET, [MANDANT])]


# --- Mitglieder und neue Benutzer ---------------------------------------------------------------------------------------

def test_admin_adds_existing_users_by_email_without_revealing_more_than_the_outcome(db, monkeypatch):
    calls = []

    async def get_user_by_email(self, email):
        return {"uid": TARGET, "name": "Neu"} if email == "neu@example.de" else None

    async def grant(**kw):
        calls.append(kw)
        return True

    monkeypatch.setattr(UserManager, "get_user_by_email", get_user_by_email)
    monkeypatch.setattr(members, "grant_mandant_access", grant)
    gcs = gcs_with(snapshot("admin"))
    assert run(members.add_user_by_email(gcs, "unbekannt@example.de")) == {"status": "not_found"}
    assert run(members.add_user_by_email(gcs, "Neu@Example.de"))["status"] == "added"
    assert calls[0]["mandant_id"] == MANDANT and db["created"][0]["daten"]["ACCESS"]["ROLES"] == []
    with pytest.raises(ValueError):
        run(members.add_user_by_email(gcs, "keine-mail"))
    with pytest.raises(AccessDeniedError):
        run(members.add_user_by_email(gcs_with(snapshot("user")), "neu@example.de"))


def test_new_users_have_no_password_and_cannot_log_in():
    from app.core import user_access

    assert user_access.NO_PASSWORD == "" and not UserManager.verify_password("irgendwas", user_access.NO_PASSWORD)
    assert not user_access.is_activated({"passwort": ""}) and not user_access.is_activated(None)
    assert user_access.is_activated({"passwort": "$2b$12$abc"})


# --- Migration --------------------------------------------------------------------------------------------------------

def old_user(roles, apps=("ADMINISTRATION", "PERSONALWESEN"), **extra):
    return {"PERMISSIONS": {"ROLES": roles}, "MEINEAPPS": {"START": {"MENU": "x"}, **{a.upper(): {"MENU": "m"} for a in apps},
                                                            "FINANZWESEN": {"MENU": ""}}, **extra}


def test_migration_splits_roles_by_scope_and_keeps_the_effective_roles_equal():
    plan = migrate.plan_user(ME, old_user(["superadmin", "Admin", "develop", "overlay", "man_admin", "gibtsnicht"]), [MANDANT, OTHER], catalog(), STAMP)
    assert plan["parity_ok"] and plan["remaining_roles"] == ["superadmin", "develop", "overlay", "gibtsnicht"]
    assert [r["ACCESS"]["ROLES"] for r in plan["rows"]] == [["admin"], ["admin"]]
    assert any("gibtsnicht" in n for n in plan["notes"])
    assert {p["mandant"] for p in plan["profiles"]} == {MANDANT, OTHER}
    assert plan["profiles"][0]["rights"] == ["app.administration", "app.personalwesen"]
    assert migrate.profile_key(plan["profiles"][0]["rights"]) == "migration-apps-administration-personalwesen"


def test_migration_reports_the_dropped_settings_mode_and_builds_loadable_profiles():
    plan = migrate.plan_user(ME, old_user(["user"], SETTINGS={"MODE": "admin"}), [MANDANT], catalog(), STAMP)
    assert any("SETTINGS.MODE" in n for n in plan["notes"]) and plan["rows"][0]["ACCESS"]["ROLES"] == ["user"]
    profile = migrate.profile_record(MANDANT, "migration-apps-administration", ["app.administration"], STAMP)
    assert not ar.validate_profile(profile) and profile["ROOT"]["SOURCE"] == "migration"
    snap = svc.compose(user=ME, mandant=MANDANT, legacy_roles=[], rights_row=plan["rows"][0], profiles=[profile], catalog=catalog())
    assert snap.allows("app.administration", "r") and not snap.allows("app.personalwesen", "r")


def test_template_profiles_are_copied_per_mandant_and_marked_with_their_source():
    template = seed.build_records(STAMP)[ar.PROFILE_TEMPLATE_TABLE][0][2]
    profile = ar.build_mandant_profile(MANDANT, template, "2026339.0")
    assert profile["ROOT"]["SELF_GUID"] == ar.profile_uid(MANDANT, template["ROOT"]["KEY"]) != ar.profile_uid(OTHER, template["ROOT"]["KEY"])
    assert profile["ROOT"]["SOURCE_TEMPLATE"] == template["ROOT"]["SELF_GUID"] and profile["GRANTS"] == template["GRANTS"]
    assert profile["GRANTS"] is not template["GRANTS"] and not ar.validate_profile(profile)
