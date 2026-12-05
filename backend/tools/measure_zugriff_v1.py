"""
Misst den Datenbereich mit synthetischen Personen (Berechtigungskonzept Phase 4, Abschnitt 5.5). Legt ein temporaeres Schema an und loescht es wieder;
die echten Tabellen werden nicht beruehrt.

- Personen: `--persons` (Standard 100000), zwei Dimensionen (ABTEILUNG, STANDORT) mit je drei Zeitpunkten
- gemessen: Indexaufbau, Liste mit und ohne Datenbereich (200 Zeilen sortiert nach Name; Anzahl), Einzelsatz, Speichern einer Person (Indexpflege)
- Zielwerte: Liste mit Datenbereich <= 120 % der ungefilterten Abfrage, Speichern + <= 10 ms

Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\measure_zugriff_v1.py [--persons 100000] [--db mandant]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import unquote

import asyncpg

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core import access_data, access_index, access_records as ar, access_service as svc  # noqa: E402
from audit_system_data import load_env_url  # noqa: E402

SCHEMA = "zugriff_perf"
DEPTS = "ABCDEF"
SITES = ["Ulm", "Bonn", "Kiel", "Jena"]
TABLE = "tst_persondaten"
DAYS = (2026001, 2026091, 2026152)  # drei Zeitpunkte je Dimension


def person(i: int, rng: random.Random) -> dict:
    return {
        "ROOT": {"SELF_GUID": ""},
        "PERSDATEN": {"FAMILIENNAME": {"1001.00000": f"Name{i:06d}"}},
        "ORGDATEN": {
            "ABTEILUNG": {"1001.00000": rng.choice(DEPTS), f"{DAYS[1]}.00000": rng.choice(DEPTS), f"{DAYS[2]}.00000": rng.choice(DEPTS)},
            "STANDORT": {"1001.00000": rng.choice(SITES), f"{DAYS[1]}.00000": rng.choice(SITES), f"{DAYS[2]}.00000": rng.choice(SITES)},
        },
    }


def timed(samples: list[float]) -> str:
    return f"{statistics.median(samples) * 1000:8.1f} ms (Median von {len(samples)})"


async def measure(conn, sql: str, n: int = 7) -> list[float]:
    out = []
    for _ in range(n):
        start = time.perf_counter()
        await conn.fetch(sql)
        out.append(time.perf_counter() - start)
    return out


async def run(args) -> int:
    url = load_env_url()
    kw = dict(host=url.hostname, port=url.port, user=unquote(url.username), password=unquote(url.password), database=args.db)
    admin = await asyncpg.connect(**kw)
    try:
        await admin.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await admin.execute(f"CREATE SCHEMA {SCHEMA}")
    finally:
        await admin.close()
    pool = await asyncpg.create_pool(**kw, min_size=1, max_size=3, server_settings={"search_path": SCHEMA})
    try:
        async with pool.acquire() as conn:
            await conn.execute(f"CREATE TABLE {TABLE} (uid uuid PRIMARY KEY, daten jsonb, name text, historisch int DEFAULT 0, "
                               "modified_at timestamp DEFAULT now())")
            catalog = svc.Catalog(dimensions={
                "ABTEILUNG": {TABLE: {"PATH": "ORGDATEN.ABTEILUNG"}}, "STANDORT": {TABLE: {"PATH": "ORGDATEN.STANDORT"}}})
            plan = access_index.build_plan(catalog)
            rng = random.Random(7)
            persons = [(uuid.uuid4(), i) for i in range(args.persons)]
            docs = [(u, json.dumps(person(i, rng)), f"Name{i:06d}") for u, i in persons]
            start = time.perf_counter()
            await conn.copy_records_to_table(TABLE, records=docs, columns=["uid", "daten", "name"])
            print(f"{args.persons} Personen geschrieben:        {time.perf_counter() - start:6.1f} s")

            start = time.perf_counter()
            rows = await access_index.rebuild(conn, plan)
            print(f"Index aufgebaut:                  {time.perf_counter() - start:6.1f} s, {rows} Zeilen")
            await conn.execute("VACUUM ANALYZE")
            size = await conn.fetchval(f"select pg_total_relation_size('{access_index.TABLE}')")
            print(f"Indexgroesse:                     {size / 1e6:6.1f} MB ({size / max(rows, 1):.0f} Byte je Zeile)")

            base = f"SELECT uid, name FROM {TABLE} ORDER BY name LIMIT 200"
            snap_scope = svc.compose(
                user="u", mandant="m", legacy_roles=[], catalog=svc.Catalog(roles={"user": {"scope": "mandant", "rights": {}}},
                                                                          rights={"personal.stamm": {"tables": [TABLE]}}, dimensions=catalog.dimensions),
                rights_row=ar.build_user_rights("u", "m", "u", ["user"], [], "2026338.0"), mode="enforce",
                profiles=[{"ROOT": {"SELF_GUID": "p"}, "GRANTS": {"g": {"RIGHT": "personal.stamm", "LEVEL": "r",
                                                                         "SCOPE": {"ABTEILUNG": ["A", "B", "C"], "STANDORT": ["Ulm", "Bonn"]}}}}])
            cond = access_data.condition(snap_scope, TABLE, "r", 2026337.0)
            scoped = f"SELECT uid, name FROM {TABLE} WHERE {cond} ORDER BY name LIMIT 200"
            count_plain = f"SELECT count(*) FROM {TABLE}"
            count_scoped = f"SELECT count(*) FROM {TABLE} WHERE {cond}"
            await measure(conn, scoped, 2)
            t_plain, t_scoped = await measure(conn, base), await measure(conn, scoped)
            t_cplain, t_cscoped = await measure(conn, count_plain), await measure(conn, count_scoped)
            seen = await conn.fetchval(count_scoped)
            print(f"Liste 200 Zeilen ohne Bereich:    {timed(t_plain)}")
            print(f"Liste 200 Zeilen mit Bereich:     {timed(t_scoped)}  -> {statistics.median(t_scoped) / statistics.median(t_plain) * 100:5.0f} %  ({seen} Treffer)")
            print(f"Anzahl ohne / mit Bereich:        {timed(t_cplain)} / {timed(t_cscoped)}")
            if args.explain:
                for line in await conn.fetch(f"EXPLAIN (ANALYZE, BUFFERS) {count_scoped}"):
                    print("   ", line[0])

            uid = persons[args.persons // 2][0]
            single = await measure(conn, f"SELECT 1 FROM {TABLE} WHERE uid = '{uid}' AND {cond}", 20)
            print(f"Einzelsatz im Bereich:            {timed(single)}")

            saves = []
            for k in range(20):
                daten = person(k, rng)
                computed = access_index.compute_rows(plan, TABLE, uid, daten)
                start = time.perf_counter()
                async with pool.acquire() as c2:
                    async with c2.transaction():
                        await access_index.write_rows(c2, uid, computed)
                saves.append(time.perf_counter() - start)
            print(f"Indexpflege je Speichern:         {timed(saves)}")
        ratio = statistics.median(t_scoped) / statistics.median(t_plain)
        ok = ratio <= 1.2 and statistics.median(saves) <= 0.010
        print("Zielwerte erreicht" if ok else "Zielwerte NICHT erreicht (siehe Abschnitt 5.5)")
        return 0
    finally:
        await pool.close()
        if not args.keep:
            admin = await asyncpg.connect(**kw)
            try:
                await admin.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
            finally:
                await admin.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--persons", type=int, default=100000)
    ap.add_argument("--db", default="mandant")
    ap.add_argument("--explain", action="store_true", help="Plan der Abfrage mit Bereich ausgeben")
    ap.add_argument("--keep", action="store_true", help="das temporaere Schema nicht loeschen (zum Ausprobieren von Abfragen)")
    sys.exit(asyncio.run(run(ap.parse_args())))


if __name__ == "__main__":
    main()
