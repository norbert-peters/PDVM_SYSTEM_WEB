"""
Vergleicht den Zugriffsindex `msy_zugriff` mit den Daten (Berechtigungskonzept Phase 4, Abschnitt 5.2). Nur lesend.

Exit-Code 1 bei Abweichung (fehlende oder ueberzaehlige Zeilen), sonst 0. Behebung: `rebuild_zugriff_index_v1.py --apply`.
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\check_zugriff_index_v1.py [--db mandant] [-v]
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core import access_index  # noqa: E402
from audit_system_data import load_env_url  # noqa: E402
from rebuild_zugriff_index_v1 import databases, load_plan  # noqa: E402
from seed_base_records import connect  # noqa: E402


async def run(args) -> int:
    url = load_env_url()
    plan = await load_plan(url)
    if not plan.tables():
        print("Keine Dimensionen im Katalog: nichts zu prüfen")
        return 0
    bad = 0
    for db in await databases(url, args.db, plan):
        conn = await connect(url, db, True)
        try:
            expected = await access_index.expected_rows(conn, plan)
            missing, extra = access_index.diff_rows(expected, await access_index.actual_rows(conn, plan))
            print(f"  {db}: {len(access_index.merge_rows(expected))} Zeilen erwartet, {len(missing)} fehlen, {len(extra)} überzählig")
            if args.verbose:
                for label, rows in (("fehlt", missing), ("überzählig", extra)):
                    for r in rows[:20]:
                        print(f"    {label}: {r[0]} {r[1]} {r[2]}={r[3]} {r[4]} .. {r[5]} (quelle {str(r[6])[:8]})")
            bad += bool(missing or extra)
        finally:
            await conn.close()
    print("ABWEICHUNG" if bad else "OK")
    return 1 if bad else 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", action="append", default=[])
    ap.add_argument("-v", "--verbose", action="store_true")
    sys.exit(asyncio.run(run(ap.parse_args())))


if __name__ == "__main__":
    main()
