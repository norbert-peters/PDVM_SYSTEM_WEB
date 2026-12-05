"""Berechtigungskonzept Phase 4: Datenbereiche, Zugriffsindex `msy_zugriff`, historischer Zugriff (docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md)."""
import asyncio
import sys
import types
import uuid
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

from app.core import access_data as data  # noqa: E402
from app.core import access_index as index  # noqa: E402
from app.core import access_records as ar  # noqa: E402
from app.core import access_service as svc  # noqa: E402
from app.core import central_write_service as central  # noqa: E402
from app.core.access_errors import AccessDeniedError  # noqa: E402
import check_zugriff_index_v1  # noqa: E402,F401
import seed_access_v1 as seed  # noqa: E402
import seed_test_orgdaten_v1 as orgdaten  # noqa: E402
from test_access_phase1 import ME, MANDANT, STAMP, catalog  # noqa: E402

PERSON, CHILD, OTHER_CHILD = (str(uuid.uuid4()) for _ in range(3))
D = datetime
STICHTAG_31_03 = 2026090.0  # 31.03.2026
STICHTAG_01_04 = 2026091.0  # 01.04.2026
ORG = "ORGDATEN.ABTEILUNG"


def cat():
    base = catalog()
    dims = {key: {t: dict(c) for t, c in tables.items()} for key, _labels, tables in seed.DIMENSIONS}
    return svc.Catalog(base.roles, base.rights, dims)


def profile(*grants):
    """grants: (Recht, Stufe, Datenbereich oder None)"""
    out = {}
    for i, (right, level, scope) in enumerate(grants):
        out[f"g{i}"] = {"RIGHT": right, "LEVEL": level, **({"SCOPE": scope} if scope else {})}
    return {"ROOT": {"SELF_GUID": str(uuid.uuid4())}, "GRANTS": out}


def snap(*, roles=("user",), system=(), grants=(), mode="enforce"):
    row = ar.build_user_rights(ME, MANDANT, "me", roles, [], STAMP)
    return svc.compose(user=ME, mandant=MANDANT, legacy_roles=list(system), rights_row=row, profiles=[profile(*grants)] if grants else [],
                       catalog=cat(), mode=mode)


def gcs_of(snapshot, stichtag=STICHTAG_31_03):
    return types.SimpleNamespace(access=snapshot, user_guid=ME, mandant_guid=MANDANT, _system_pool=None, _mandant_pool=None,
                                 benutzer=types.SimpleNamespace(data={"PERMISSIONS": {"ROLES": sorted(snapshot.roles)}}), stichtag=stichtag)


def person(*series, finanz=None):
    daten = {"ORGDATEN": {"ABTEILUNG": dict(series)}}
    if finanz:
        daten["FINANZDATEN"] = {"FINANZDATEN-FINANZDATEN": dict(finanz)}
    return daten


# --- Zeitreihen und Intervalle ----------------------------------------------------------------------------------------

def test_a_series_becomes_half_open_intervals_with_an_open_end():
    points = index.get_series(person(("1001.00000", "A"), ("2026091.00000", "C")), ORG)
    assert index.intervals(points) == [("A", D(1, 1, 1), D(2026, 4, 1)), ("C", D(2026, 4, 1), D(9999, 12, 31, 23, 59, 59))]
    assert index.value_at(points, STICHTAG_31_03) == "A" and index.value_at(points, STICHTAG_01_04) == "C"
    assert index.value_at(points, 500.0) is None  # vor dem ersten Zeitpunkt


def test_gaps_and_equal_neighbours_are_handled():
    points = index.get_series(person(("1001.0", "A"), ("2026001.0", "A"), ("2026091.0", None), ("2026152.0", "B")), ORG)
    assert index.intervals(points) == [("A", D(1, 1, 1), D(2026, 4, 1)), ("B", D(2026, 6, 1), D(9999, 12, 31, 23, 59, 59))]
    assert index.get_series({}, ORG) == [] and index.get_series({"ORGDATEN": {"ABTEILUNG": "A"}}, ORG) == []  # kein Zeitobjekt
    assert index.get_series({"orgdaten": {"ABTEILUNG": {"1001.0": "A"}}}, ORG)[0][1] == "A"  # Gruppe ohne Beachtung der Schreibweise


def test_the_dimension_catalog_becomes_a_plan_with_inheritance():
    plan = index.build_plan(cat())
    assert plan.own == {"tst_persondaten": (("ABTEILUNG", ORG),)}
    assert plan.children == {"tst_persondaten": (("ABTEILUNG", "tst_finanzdaten", "FINANZDATEN.FINANZDATEN-FINANZDATEN"),)}
    assert plan.managed_tables() == ["tst_finanzdaten", "tst_persondaten"] and plan.applies("tst_finanzdaten") is False
    assert not index.is_candidate("msy_security") and not index.is_candidate("sys_menudaten") and index.is_candidate("tst_persondaten")


def test_own_rows_and_inherited_rows_follow_the_link_intervals():
    plan = index.build_plan(cat())
    uid = uuid.UUID(PERSON)
    daten = person(("1001.0", "A"), ("2026091.0", "C"), finanz=[("2026001.0", CHILD), ("2026152.0", None)])
    rows = index.compute_rows(plan, "tst_persondaten", uid, daten)
    own = rows[("tst_persondaten", "ABTEILUNG")]
    assert [(r[3], r[4], r[5]) for r in own] == [("A", D(1, 1, 1), D(2026, 4, 1)), ("C", D(2026, 4, 1), index.OPEN_END)]
    child = rows[("tst_finanzdaten", "ABTEILUNG")]
    # Verweis nur 01.01. bis 01.06.2026: A bis 31.03., C ab 01.04.
    assert [(str(r[1]), r[3], r[4], r[5], str(r[6])) for r in child] == [
        (CHILD, "A", D(2026, 1, 1), D(2026, 4, 1), PERSON), (CHILD, "C", D(2026, 4, 1), D(2026, 6, 1), PERSON)]


def test_a_child_referenced_by_two_persons_has_rows_from_both_sources():
    plan = index.build_plan(cat())
    other = uuid.uuid4()
    rows_a = index.compute_rows(plan, "tst_persondaten", uuid.UUID(PERSON), person(("1001.0", "A"), finanz=[("2026001.0", CHILD)]))
    rows_b = index.compute_rows(plan, "tst_persondaten", other, person(("1001.0", "B"), finanz=[("2026001.0", CHILD)]))
    merged = index.merge_rows(rows_a[("tst_finanzdaten", "ABTEILUNG")] + rows_b[("tst_finanzdaten", "ABTEILUNG")])
    assert sorted((r[3], str(r[6])) for r in merged) == sorted([("A", PERSON), ("B", str(other))])  # Vereinigung, je Quelle eine Zeile


def test_changed_series_clear_old_rows_and_invalid_links_are_ignored():
    plan = index.build_plan(cat())
    rows = index.compute_rows(plan, "tst_persondaten", uuid.UUID(PERSON), person(("1001.0", None), finanz=[("2026001.0", "kein-guid")]))
    assert rows == {("tst_persondaten", "ABTEILUNG"): [], ("tst_finanzdaten", "ABTEILUNG"): []}  # Schluessel bleiben, damit alte Zeilen entfallen


def test_diff_reports_missing_extra_and_changed_rows():
    plan = index.build_plan(cat())
    uid = uuid.UUID(PERSON)
    expected = index.compute_rows(plan, "tst_persondaten", uid, person(("1001.0", "A"), ("2026091.0", "C")))[("tst_persondaten", "ABTEILUNG")]
    assert index.diff_rows(expected, expected) == ([], [])
    missing, extra = index.diff_rows(expected, expected[:1])
    assert [r[3] for r in missing] == ["C"] and extra == []
    wrong = [expected[0][:5] + (D(2026, 5, 1),) + expected[0][6:], expected[1]]
    missing, extra = index.diff_rows(expected, wrong)
    assert len(missing) == 1 and len(extra) == 1  # anderes `bis`


# --- Datenbereich -----------------------------------------------------------------------------------------------------

def test_scopes_apply_only_without_an_unrestricted_source():
    scoped = snap(grants=[("personal.stamm", "r", {"ABTEILUNG": ["A", "B"]})])
    assert data.data_scopes(scoped, "tst_persondaten", "r") == [{"ABTEILUNG": ("A", "B")}]
    assert data.data_scopes(scoped, "tst_persondaten", "w") == []  # Schreiben ist nicht freigegeben
    assert data.data_scopes(scoped, "tst_finanzdaten", "r") == []  # anderes Recht
    assert data.data_scopes(snap(system=["superadmin"]), "tst_persondaten", "r") is None
    assert data.data_scopes(snap(grants=[("personal.stamm", "r", None)]), "tst_persondaten", "r") is None  # ohne SCOPE: alle Saetze
    mixed = snap(grants=[("personal.stamm", "r", {"ABTEILUNG": ["A"]}), ("personal.stamm", "r", None)])
    assert data.data_scopes(mixed, "tst_persondaten", "r") is None
    assert data.data_scopes(scoped, "msy_security", "r") is None  # Tabelle ohne Dimension


def test_a_scope_with_an_unknown_dimension_never_matches():
    bad = snap(grants=[("personal.stamm", "r", {"STANDORT": ["Ulm"]})])
    assert data.data_scopes(bad, "tst_persondaten", "r") == []
    assert data.condition(bad, "tst_persondaten", "r", STICHTAG_31_03) == "FALSE"


def test_the_condition_reads_the_index_at_the_stichtag():
    scoped = snap(grants=[("personal.stamm", "r", {"ABTEILUNG": ["A", {"FROM": "C", "TO": "F"}]})])
    sql = data.condition(scoped, "tst_persondaten", "r", STICHTAG_31_03)
    assert "FROM msy_zugriff z" in sql and "z.tabelle = 'tst_persondaten'" in sql and "z.dim = 'ABTEILUNG'" in sql
    assert "z.wert IN ('A')" in sql and "z.wert >= 'C' AND z.wert <= 'F'" in sql
    assert "z.von <= '2026-03-31 00:00:00'::timestamp AND z.bis > '2026-03-31 00:00:00'::timestamp" in sql
    assert data.condition(scoped, "tst_persondaten", "r", STICHTAG_01_04).count("2026-04-01 00:00:00") == 2
    assert data.condition(snap(system=["superadmin"]), "tst_persondaten", "r", STICHTAG_31_03) == ""


def test_single_dimension_grants_are_merged_and_values_are_escaped():
    scoped = snap(grants=[("personal.stamm", "r", {"ABTEILUNG": ["A"]}), ("personal.stamm", "r", {"ABTEILUNG": ["B", "A"]}),
                          ("personal.stamm", "r", {"ABTEILUNG": ["O'Hara"]})])
    sql = data.condition(scoped, "tst_persondaten", "r", STICHTAG_31_03)
    assert sql.count("FROM msy_zugriff") == 1 and "z.wert IN ('A', 'B', 'O''Hara')" in sql


def test_the_list_condition_applies_only_in_enforce_mode():
    grants = [("personal.stamm", "r", {"ABTEILUNG": ["A"]})]
    assert asyncio.run(data.list_condition(gcs_of(snap(grants=grants, mode="enforce")), "tst_persondaten"))
    assert asyncio.run(data.list_condition(gcs_of(snap(grants=grants, mode="audit")), "tst_persondaten")) == ""
    assert asyncio.run(data.list_condition(gcs_of(snap(grants=grants, mode="off")), "tst_persondaten")) == ""
    assert asyncio.run(data.list_condition(None, "tst_persondaten")) == ""


class FakeConn:
    def __init__(self, result):
        self.result, self.sql = result, []

    async def fetchval(self, sql, *args):
        self.sql.append(sql)
        return self.result


def fake_pool(monkeypatch, result):
    conn = FakeConn(result)

    class Acquire:
        async def __aenter__(self):
            return conn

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

    monkeypatch.setattr(data, "PdvmDatabase", FakeDb)
    return conn


def test_a_single_record_is_checked_against_the_index(monkeypatch):
    conn = fake_pool(monkeypatch, 1)
    scoped = gcs_of(snap(grants=[("personal.stamm", "r", {"ABTEILUNG": ["A"]})]))
    assert asyncio.run(data.row_allowed(scoped, "tst_persondaten", PERSON, "r")) is True
    assert "WHERE uid = $1 AND" in conn.sql[0] and "msy_zugriff" in conn.sql[0]
    conn = fake_pool(monkeypatch, None)
    assert asyncio.run(data.row_allowed(scoped, "tst_persondaten", PERSON, "r")) is False
    assert asyncio.run(data.row_allowed(scoped, "tst_persondaten", PERSON, "w")) is False  # Schreiben nicht freigegeben, ohne Datenbankzugriff
    assert len(conn.sql) == 1
    unrestricted = gcs_of(snap(system=["superadmin"]))
    assert asyncio.run(data.row_allowed(unrestricted, "tst_persondaten", PERSON)) is True and len(conn.sql) == 1


def test_require_row_hides_in_enforce_and_logs_in_audit(monkeypatch):
    svc.clear_audit()
    fake_pool(monkeypatch, None)
    grants = [("personal.stamm", "r", {"ABTEILUNG": ["A"]})]
    assert asyncio.run(data.require_row(gcs_of(snap(grants=grants, mode="enforce")), "tst_persondaten", PERSON, "r", action="dialog.record")) is False
    assert asyncio.run(data.require_row(gcs_of(snap(grants=grants, mode="audit")), "tst_persondaten", PERSON, "r", action="dialog.record")) is True
    assert asyncio.run(data.require_row(gcs_of(snap(grants=grants, mode="off")), "tst_persondaten", PERSON, "r")) is True
    assert {e["mode"] for e in svc.audit_entries()} == {"audit"} or {e["reason"] for e in svc.audit_entries()} == {"data"}
    svc.clear_audit()


# --- Schreiben --------------------------------------------------------------------------------------------------------

@pytest.fixture
def plan_and_rows(monkeypatch):
    plan = index.build_plan(cat())

    async def get_plan(pool):
        return plan

    monkeypatch.setattr(index, "get_plan", get_plan)
    state = {"allowed": True}

    async def row_allowed(gcs, table, uid, level="r"):
        return state["allowed"]

    monkeypatch.setattr(data, "row_allowed", row_allowed)
    svc.clear_audit()
    return state


def run_guard(gcs, old, new, table="tst_persondaten"):
    return asyncio.run(data.guard_write(table=table, uid=uuid.UUID(PERSON), old_daten=old, new_daten=new, gcs=gcs))


WRITER = [("personal.stamm", "w", {"ABTEILUNG": ["A", "B"]})]


def test_changing_a_record_outside_the_write_scope_is_denied(plan_and_rows):
    g = gcs_of(snap(grants=WRITER))
    old = person(("1001.0", "A"))
    run_guard(g, old, person(("1001.0", "A")))  # im Bereich
    plan_and_rows["allowed"] = False
    with pytest.raises(AccessDeniedError, match="Schreibbereich"):
        run_guard(g, old, old)
    run_guard(gcs_of(snap(grants=WRITER, mode="audit")), old, old)  # audit: nur protokolliert
    assert svc.audit_entries()[0]["reason"] == "data"


def test_a_transfer_needs_the_transfer_right(plan_and_rows):
    g = gcs_of(snap(grants=WRITER))
    old, moved = person(("1001.0", "A")), person(("1001.0", "A"), ("2026091.0", "B"))
    with pytest.raises(AccessDeniedError, match="personal.stamm.versetzen"):
        run_guard(g, old, moved)
    allowed = gcs_of(snap(grants=WRITER + [("personal.stamm.versetzen", "w", None)]))
    run_guard(allowed, old, moved)  # Wechsel nach B bleibt im Schreibbereich
    with pytest.raises(AccessDeniedError, match="Schreibbereich"):  # Ziel ausserhalb des Bereichs
        run_guard(allowed, old, person(("1001.0", "A"), ("2026001.0", "D")))
    run_guard(g, old, person(("1001.0", "A"), ("5000.0", None)) | {"X": 1} if False else person(("1001.0", "A")))  # unveraenderte Reihe braucht es nicht


def test_the_first_assignment_is_not_a_transfer_but_must_land_in_scope(plan_and_rows):
    g = gcs_of(snap(grants=WRITER))
    old = {"ORGDATEN": {}}
    run_guard(g, old, person(("1001.0", "B")))
    with pytest.raises(AccessDeniedError, match="Schreibbereich"):
        run_guard(g, old, person(("1001.0", "E")))


def test_new_records_must_land_in_the_write_scope(plan_and_rows):
    g = gcs_of(snap(grants=WRITER))
    run_guard(g, None, person(("1001.0", "A")))
    with pytest.raises(AccessDeniedError, match="Schreibbereich"):
        run_guard(g, None, person(("1001.0", "C")))
    with pytest.raises(AccessDeniedError, match="Schreibbereich"):  # ohne Wert zum Stichtag
        run_guard(g, None, person(("2026200.0", "A")))
    with pytest.raises(AccessDeniedError, match="erben"):  # Kindtabelle: kein eigener Wert
        run_guard(gcs_of(snap(grants=[("personal.finanzen", "w", {"ABTEILUNG": ["A"]})])), None, {"FINANZDATEN": {}}, table="tst_finanzdaten")


def test_unrestricted_writers_are_not_limited_but_still_need_the_transfer_right(plan_and_rows):
    plan_and_rows["allowed"] = False  # wird nicht gefragt
    free = gcs_of(snap(grants=[("personal.stamm", "w", None)]))
    run_guard(free, None, person(("1001.0", "Z")))
    with pytest.raises(AccessDeniedError, match="versetzen"):
        run_guard(free, person(("1001.0", "A")), person(("1001.0", "B")))
    run_guard(gcs_of(snap(system=["superadmin"])), person(("1001.0", "A")), person(("1001.0", "B")))


def test_deleting_a_record_needs_the_write_scope(plan_and_rows):
    g = gcs_of(snap(grants=WRITER))
    run_guard(g, person(("1001.0", "A")), None)
    plan_and_rows["allowed"] = False
    with pytest.raises(AccessDeniedError, match="Schreibbereich"):
        run_guard(g, person(("1001.0", "A")), None)


def test_the_gateway_guards_and_maintains_the_index(monkeypatch):
    calls = []

    async def guard(**kw):
        calls.append(("guard", kw["table"], kw["old_daten"] is None, kw["new_daten"] is None))

    async def after_write(table, uid, daten, **kw):
        calls.append(("index", table))

    async def after_delete(table, uid, **kw):
        calls.append(("delete", table))

    class FakeDb:
        def __init__(self, *a, **k):
            pass

        async def get_by_uid(self, uid, **kw):
            return {"daten": {"old": 1}}

        async def update(self, uid, **kw):
            return {"uid": uid}

        async def create(self, **kw):
            return {"uid": kw["uid"]}

        async def delete(self, uid, **kw):
            return True

    monkeypatch.setattr(central, "PdvmDatabase", FakeDb)
    monkeypatch.setattr(central, "enforce_immutable_fields", lambda **kw: _noop())
    monkeypatch.setattr(data, "guard_write", guard)
    monkeypatch.setattr(index, "after_write", after_write)
    monkeypatch.setattr(index, "after_delete", after_delete)
    g = gcs_of(snap(grants=WRITER))
    uid = uuid.uuid4()
    asyncio.run(central.update_record_central(table_name="tst_persondaten", uid=uid, daten={"a": 1}, gcs=g))
    asyncio.run(central.create_record_central(table_name="tst_persondaten", uid=uid, daten={"a": 1}, gcs=g))
    asyncio.run(central.delete_record_central(table_name="tst_persondaten", uid=uid, gcs=g))
    assert calls == [("guard", "tst_persondaten", False, False), ("index", "tst_persondaten"),
                     ("guard", "tst_persondaten", True, False), ("index", "tst_persondaten"),
                     ("guard", "tst_persondaten", False, True), ("delete", "tst_persondaten")]
    calls.clear()  # Tabellen ohne Datenbereich und interne Aufrufer ohne Sitzung: kein Guard
    asyncio.run(central.update_record_central(table_name="tst_andere", uid=uid, daten={"a": 1}, gcs=g))
    asyncio.run(central.update_record_central(table_name="tst_persondaten", uid=uid, daten={"a": 1}))
    assert [c for c in calls if c[0] == "guard"] == []


async def _noop():
    return None


def test_the_index_is_maintained_only_for_tables_with_dimensions(monkeypatch):
    plan = index.build_plan(cat())

    async def get_plan(pool):
        return plan

    monkeypatch.setattr(index, "get_plan", get_plan)
    assert asyncio.run(index.after_write("sys_menudaten", uuid.uuid4(), {}, mandant_pool=object())) is False
    assert asyncio.run(index.after_write("tst_andere", uuid.uuid4(), {}, mandant_pool=object())) is False
    assert asyncio.run(index.after_write("tst_persondaten", uuid.uuid4(), {}, mandant_pool=None)) is False  # ohne Mandanten-Pool nichts zu tun


# --- Testdaten --------------------------------------------------------------------------------------------------------

def test_the_test_data_follow_the_agreed_pattern():
    seen_pairs = set()
    for i in range(30):
        series = orgdaten.abteilung_series(i)
        assert list(series.values())[0] == "ABCDEF"[i % 6] and "1001.00000" in series and len(series) == 3
        keys = sorted(series, key=float)
        assert keys[0] == "1001.00000" and all(2026333 <= float(k) <= 2026338 for k in keys[1:]) and float(keys[1]) < float(keys[2])
        values = [series[k] for k in keys]
        assert values[0] != values[1] != values[2]  # nie gleich der vorigen
        seen_pairs.add(tuple(keys[1:]))
    assert len(seen_pairs) == 15
    base = {"PERSDATEN": {}}
    new = orgdaten.with_orgdaten(base, 0)
    assert new["ORGDATEN"]["ABTEILUNG"] == {"1001.00000": "A", "2026333.00000": "B", "2026334.00000": "C"} and "ORGDATEN" not in base
    assert orgdaten.with_orgdaten(new, 1) is None  # idempotent


def test_the_seed_places_the_dimension_on_orgdaten():
    (key, _labels, tables), = seed.DIMENSIONS
    assert key == "ABTEILUNG" and tables["tst_persondaten"] == {"PATH": ORG}
    assert tables["tst_finanzdaten"]["INHERIT_FROM"] == "tst_persondaten"
