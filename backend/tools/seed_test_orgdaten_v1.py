"""
Testdaten fuer die Datenbereiche (Berechtigungskonzept Phase 4): Gruppe `ORGDATEN` mit dem zeitabhaengigen Feld `ABTEILUNG`
an jeder Person der Tabelle `tst_persondaten` (Datenbank `mandant`).

Je Person (sortiert nach Name, UID; Index i; die Basissaetze 000/555/666 bleiben unberuehrt):
- ab `1001.00000` (fruehestes Datum): Abteilung `A`..`F` reihum (`i mod 6`)
- zwei Wechsel an zwei verschiedenen Tagen vom 29.11.2026 (`2026333`) bis 04.12.2026 (`2026338`), jeweils in die naechste
  Abteilung der Reihenfolge A..F (nie gleich der vorigen); die Tagespaare wechseln reihum (15 Paare)

Beispiel i=0: `{"1001.00000": "A", "2026333.00000": "B", "2026334.00000": "C"}`.
Idempotent: Personen mit vorhandener `ORGDATEN.ABTEILUNG` bleiben unveraendert. Dry-Run Standard.
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\seed_test_orgdaten_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\seed_test_orgdaten_v1.py --apply --confirm-backup --snapshot <Pfad.json>
"""
from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402

DATABASE = "mandant"
TABLE = "tst_persondaten"
GROUP, FIELD = "ORGDATEN", "ABTEILUNG"
DEPARTMENTS = "ABCDEF"
START_KEY = "1001.00000"
CHANGE_DAYS = range(2026333, 2026339)  # 29.11.2026 .. 04.12.2026
DAY_PAIRS = list(itertools.combinations(CHANGE_DAYS, 2))
RESERVED = ("00000000-0000-0000-0000-000000000000", "55555555-5555-5555-5555-555555555555", "66666666-6666-6666-6666-666666666666")


def abteilung_series(i: int) -> dict[str, str]:
    """Zeitreihe der Abteilung fuer die Person mit Index i."""
    first, second = DAY_PAIRS[i % len(DAY_PAIRS)]
    return {
        START_KEY: DEPARTMENTS[i % 6],
        f"{first}.00000": DEPARTMENTS[(i + 1) % 6],
        f"{second}.00000": DEPARTMENTS[(i + 2) % 6],
    }


def with_orgdaten(daten: dict, i: int) -> dict | None:
    """Daten mit ORGDATEN.ABTEILUNG; None, wenn die Person das Feld schon hat."""
    if FIELD in as_dict(daten.get(GROUP)):
        return None
    new = dict(daten)
    new[GROUP] = {**as_dict(daten.get(GROUP)), FIELD: abteilung_series(i)}
    return new


async def run(args) -> int:
    conn = await connect(load_env_url(), DATABASE, read_only=not args.apply)
    try:
        rows = await conn.fetch(f"select uid::text as uid, name, daten from {TABLE} order by name, uid")
        persons = [r for r in rows if r["uid"] not in RESERVED]
        writes, before = [], {}
        for i, row in enumerate(persons):
            daten = as_dict(json.loads(row["daten"]) if isinstance(row["daten"], str) else row["daten"])
            new = with_orgdaten(daten, i)
            series = abteilung_series(i)
            print(f"  {i:2} {row['name'][:40]:40} {'schon vorhanden' if new is None else json.dumps(series)}")
            if new is not None:
                before[row["uid"]] = daten
                writes.append((json.dumps(new, ensure_ascii=False), row["uid"]))
        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {len(writes)} von {len(persons)} Personen")
        if not args.apply or not writes:
            return 0
        Path(args.snapshot).write_text(json.dumps(before, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        async with conn.transaction():
            for daten, uid in writes:
                await conn.execute(f"update {TABLE} set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", daten, uid)
        print(f"Snapshot: {args.snapshot}")
        return 0
    finally:
        await conn.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true")
    ap.add_argument("--snapshot", help="Pfad fuer den Snapshot der geaenderten Personen (ausserhalb des Repositorys)")
    args = ap.parse_args()
    if args.apply and not (args.confirm_backup and args.snapshot):
        raise SystemExit("--apply verlangt --confirm-backup und --snapshot")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
