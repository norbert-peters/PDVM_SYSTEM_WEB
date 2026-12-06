"""Datenbank-Zugaenge: Berechtigung je Rolle und Mandant, Verbindungstest vor dem Speichern, Rueckweg (PREVIOUS)."""
import asyncio
import types
import uuid

import pytest

from app.core import access_guard as guard
from app.core import access_service
from app.core import connection_manager
from app.core import credential_policy as policy
from app.core import credential_service as svc
from app.core import credential_store as store
from app.core import db_connection_check as check
from app.core import secret_box
from app.core.access_errors import AccessDeniedError
from app.core.config import settings

ME = str(uuid.uuid4())
OTHER = str(uuid.uuid4())
ADMIN, SUPER = {"admin"}, {"superadmin", "admin"}


def run(coro):
    return asyncio.run(coro)


def refs(*items):
    return [policy.Reference(m, f) for m, f in items]


def decide(roles, *, mandant=ME, references=(), exists=True, owner=None, is_env=False):
    return policy.decide(name="x", roles=roles, mandant=mandant, refs=refs(*references), exists=exists, owner=owner, is_env=is_env)


def test_superadmin_changes_every_stored_credential_but_never_env_ones():
    assert decide(SUPER, references=[(OTHER, policy.SYSTEM_FIELD)]).can_change
    assert not decide(SUPER, is_env=True).can_change


def test_admin_changes_only_credentials_used_exclusively_by_the_own_mandant():
    assert decide(ADMIN, references=[(ME, policy.DB_FIELD)]).can_change
    assert decide(ADMIN, references=[(ME, policy.DB_FIELD), (ME, policy.MAIL_FIELD)]).can_change
    assert not decide(ADMIN, references=[(ME, policy.DB_FIELD), (OTHER, policy.DB_FIELD)]).can_change
    assert not decide(ADMIN, references=[(ME, policy.SYSTEM_FIELD)]).can_change  # System-DB gehoert allen Mandanten
    other = decide(ADMIN, references=[(OTHER, policy.DB_FIELD)])
    assert not other.can_change and not other.can_read


def test_admin_unused_credentials_depend_on_the_owner_and_env_credentials_stay_locked():
    assert decide(ADMIN, exists=False).can_change
    assert decide(ADMIN, owner=ME).can_change
    assert not decide(ADMIN, owner=OTHER).can_change and not decide(ADMIN, owner=None).can_change
    env = decide(ADMIN, references=[(ME, policy.DB_FIELD)], is_env=True)
    assert env.can_read and not env.can_change


def test_other_roles_and_admins_without_a_mandant_get_nothing():
    assert not decide({"user"}).can_read
    assert not decide(ADMIN, mandant=None).can_read


def test_references_find_all_credential_fields_of_the_mandant_records():
    rows = [
        {"uid": ME, "daten": {"MANDANT": {"CREDENTIAL": "db-1", "SYSTEM_CREDENTIAL": "db-1"}, "SEND_EMAIL": {"CREDENTIAL": "mail-1"}}},
        {"uid": OTHER, "daten": {"MANDANT": {"CREDENTIAL": "db-2"}}},
    ]
    assert policy.references_in(rows, "db-1") == refs((ME, policy.DB_FIELD), (ME, policy.SYSTEM_FIELD))
    assert policy.references_in(rows, "mail-1") == refs((ME, policy.MAIL_FIELD))
    assert policy.references_in(rows, "unknown") == []


# --- Verbindungsfelder im Mandantensatz -------------------------------------------------------------------------------

def mandant(**fields):
    base = {"HOST": "localhost", "PORT": 5432, "DATABASE": "mandant", "USER": "postgres", "CREDENTIAL": "db-1", "SYSTEM_DB": "pdvm_system"}
    base.update(fields)
    return {"MANDANT": base, "ROOT": {"DB_CREATED_AT": "2026300.0"}}


@pytest.fixture
def conn(monkeypatch):
    state = {"login": None, "decision": policy.Decision(True, True), "tested": []}

    async def decide_for(name, *, roles, mandant):
        return state["decision"]

    async def login(config, **kw):
        state["tested"].append(config)
        return state["login"]

    async def fresh():
        return None

    monkeypatch.setattr(policy, "decide_for", decide_for)
    monkeypatch.setattr(check, "check_login", login)
    monkeypatch.setattr(svc, "ensure_fresh", fresh)
    monkeypatch.setattr(access_service, "roles_of", lambda gcs: {"admin"})
    monkeypatch.setattr(connection_manager, "get_credential", lambda name: store.Credential(user=None, password="pw"))
    return state


def guard_mandant(new, old, *, uid=ME, session=ME):
    gcs = types.SimpleNamespace(mandant_guid=session)
    return run(guard._guard_mandant_connection(uuid.UUID(uid), new, old, gcs))


def test_admin_cannot_repoint_server_database_or_system_db(conn):
    old = mandant()
    for field, value in (("HOST", "evil"), ("PORT", 6543), ("DATABASE", "other_tenant"), ("SYSTEM_DB", "x"), ("SYSTEM_CREDENTIAL", "c")):
        with pytest.raises(AccessDeniedError):
            guard_mandant(mandant(**{field: value}), old)
    guard_mandant(mandant(PORT="5432"), old)  # gleicher Wert in anderer Schreibweise ist keine Aenderung
    assert conn["tested"] == []


def test_admin_changes_user_or_credential_only_after_a_successful_login_test(conn):
    old = mandant()
    guard_mandant(mandant(USER="app_user"), old)
    assert conn["tested"][0].user == "app_user" and conn["tested"][0].database == "mandant"
    conn["login"] = "password authentication failed"
    with pytest.raises(ValueError, match="nichts gespeichert"):
        guard_mandant(mandant(CREDENTIAL="db-2"), old)


def test_admin_changes_the_connection_only_in_the_logged_in_mandant_and_with_an_own_credential(conn):
    with pytest.raises(AccessDeniedError, match="angemeldeten Mandanten"):
        guard_mandant(mandant(USER="x"), mandant(), uid=OTHER, session=ME)
    conn["decision"] = policy.Decision(True, False, "Dieser Zugang gehört nicht zum angemeldeten Mandanten")
    with pytest.raises(AccessDeniedError, match="gehört nicht"):
        guard_mandant(mandant(CREDENTIAL="fremd"), mandant())


def test_no_login_test_before_the_database_exists(conn):
    new = mandant(USER="x")
    del new["ROOT"]["DB_CREATED_AT"]
    guard_mandant(new, mandant())
    assert conn["tested"] == []


# --- set_checked / PREVIOUS -------------------------------------------------------------------------------------------

@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(settings, "PDVM_SECRET_KEY", secret_box.generate_key())
    monkeypatch.setattr(settings, "PDVM_DB_CREDENTIALS", "")
    store.replace_stored_credentials({})
    yield
    store.replace_stored_credentials({})


@pytest.fixture
def rows(key, monkeypatch):
    data = []

    async def load_rows():
        return data

    async def create(**kw):
        data.append({"uid": kw["uid"], "name": kw["name"], "daten": kw["daten"]})

    async def update(**kw):
        for row in data:
            if row["uid"] == kw["uid"]:
                row["daten"] = kw["daten"]

    monkeypatch.setattr(svc, "_load_rows", load_rows)
    monkeypatch.setattr(svc, "create_record_central", create)
    monkeypatch.setattr(svc, "update_record_central", update)
    return data


def test_changing_a_password_keeps_the_previous_value_user_and_owner_and_rollback_swaps(rows):
    run(svc.set_credential("db-1", "alt", user="app", owner=ME))
    run(svc.set_credential("db-1", "neu"))
    entry = rows[0]["daten"]["CREDENTIAL"]
    assert entry["USER"] == "app" and rows[0]["daten"]["ROOT"]["OWNER"] == ME
    assert secret_box.decrypt(entry["PREVIOUS"]["PASSWORD"]) == "alt" and store.get_credential("db-1").password == "neu"
    info = run(svc.rollback_credential("db-1"))
    assert store.get_credential("db-1").password == "alt" and info["has_previous"]
    run(svc.rollback_credential("db-1"))
    assert store.get_credential("db-1").password == "neu"
    with pytest.raises(svc.CredentialError):
        run(svc.rollback_credential("unbekannt"))


def checked(rows, monkeypatch, *, roles, references=(), login=None, password="neu", user=None):
    tested = []

    async def test_login(mandant, pw, cred_user):
        tested.append((pw, cred_user))
        if login:
            raise svc.CredentialError(f"Verbindungstest fehlgeschlagen, es wurde nichts gespeichert: {login}")

    async def all_refs(name):
        return refs(*references)

    monkeypatch.setattr(policy, "references", all_refs)
    monkeypatch.setattr(policy, "_test_mandant_login", test_login)
    out = run(policy.set_checked("db-1", password, user=user, ssl=None, roles=roles, mandant=ME, actor_user_uid=None, actor_ip=None))
    return out, tested


def test_admin_password_change_is_tested_first_and_stays_unchanged_on_failure(rows, monkeypatch):
    run(svc.set_credential("db-1", "alt", owner=ME))
    out, tested = checked(rows, monkeypatch, roles=ADMIN, references=[(ME, policy.DB_FIELD)])
    assert tested == [("neu", None)] and store.get_credential("db-1").password == "neu"
    with pytest.raises(svc.CredentialError, match="nichts gespeichert"):
        checked(rows, monkeypatch, roles=ADMIN, references=[(ME, policy.DB_FIELD)], login="Zeitüberschreitung", password="kaputt")
    assert store.get_credential("db-1").password == "neu"


def test_admin_cannot_touch_foreign_or_system_credentials_and_superadmin_is_not_tested(rows, monkeypatch):
    run(svc.set_credential("db-1", "alt"))
    with pytest.raises(svc.CredentialDenied):
        checked(rows, monkeypatch, roles=ADMIN, references=[(OTHER, policy.DB_FIELD)])
    with pytest.raises(svc.CredentialDenied):
        checked(rows, monkeypatch, roles=ADMIN, references=[(ME, policy.SYSTEM_FIELD)])
    _, tested = checked(rows, monkeypatch, roles=SUPER, references=[(OTHER, policy.DB_FIELD)])
    assert tested == [] and store.get_credential("db-1").password == "neu"


def test_login_check_reports_errors_without_the_password(monkeypatch):
    import asyncpg

    async def fail(**kw):
        raise OSError(f"Zugriff mit {kw['password']} verweigert")

    monkeypatch.setattr(asyncpg, "connect", fail)
    cfg = check.ConnectionConfig("localhost", 5432, "u", "Geheim!", "db")
    message = run(check.check_login(cfg))
    assert "Geheim!" not in message and "u@localhost:5432/db" in message
