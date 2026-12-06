"""
DATABASE_UPDATE-Schritt `help_tables`: legt `msy_beschreibungen` und `msy_tooltipdaten` samt Basissaetzen in bestehenden
Mandanten-DBs an (Hilfe und Tooltips, Regel 1.20 und 1.27; neue Mandanten bekommen die Tabellen von der Mandanten-Wartung).

Je Mandant (asy_mandanten, ohne reservierte Saetze):
1. Fehlen die Tabellen, laeuft mit `--apply` dieselbe Mandanten-Wartung wie beim Login (legt fehlende Standardtabellen an).
2. Fehlende Basissaetze 000/555/666 der beiden Tabellen werden angelegt (nur Ergaenzen, nichts wird veraendert).

Ausschliesslich Inserts bzw. Tabellenanlage; Wiederholung erzeugt keine Seiteneffekte.

Aufruf aus backend/ (Standard ist Dry-Run, mit PYTHONUTF8=1):
  ..\\.venv\\Scripts\\python.exe tools\\mandant_help_tables_update_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\mandant_help_tables_update_v1.py --apply --confirm-backup
  ..\\.venv\\Scripts\\python.exe tools\\mandant_help_tables_update_v1.py --mandant <UID> [--mandant <UID> ...]
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

import asyncpg

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core import credential_service, help_policy  # noqa: E402
from app.core.connection_manager import ConnectionManager  # noqa: E402
from app.core.database import DatabasePool  # noqa: E402
from app.core.mandant_db_maintenance import run_mandant_maintenance  # noqa: E402
from audit_system_data import as_dict  # noqa: E402
from seed_base_records import apply_work, plan_table  # noqa: E402

RESERVED_PREFIXES = ("0000", "5555", "6666")
TABLES = [help_policy.table_for("help", "mandant"), help_policy.table_for("tooltip", "mandant")]


async def exists(conn: asyncpg.Connection, table: str) -> bool:
    return bool(await conn.fetchval("select to_regclass('public.' || $1) is not null", table))


async def base_records(conn: asyncpg.Connection, table: str, apply: bool) -> list[str]:
    """Fehlende Basissaetze 000/555/666 von `table` (nur Anlage)."""
    cols = {
        r["column_name"]: r["data_type"]
        for r in await conn.fetch(
            "select column_name, data_type from information_schema.columns where table_schema='public' and table_name=$1", table)
    }
    sel = "uid, name, daten, " + ("gilt_bis" if "gilt_bis" in cols else "null as gilt_bis") + ", " + (
        "link_uid" if "link_uid" in cols else "null::uuid as link_uid")
    rows = await conn.fetch(f"select {sel} from {table}")
    created = [w for w in plan_table(table, rows, "link_uid" in cols) if w.created]
    if apply:
        async with conn.transaction():
            for w in created:
                await apply_work(conn, table, cols, w, allow_reserved=False)
    return [w.uid for w in created]


async def update_mandant(row, args) -> int:
    apply = args.apply
    daten = as_dict(row["daten"])
    info = as_dict(daten.get("MANDANT"))
    _, mandant_cfg = ConnectionManager.resolve_mandant_connections(info)
    pool = await asyncpg.create_pool(**mandant_cfg.to_dict(), min_size=1, max_size=2)
    try:
        async with pool.acquire() as conn:
            missing = [t for t in TABLES if not await exists(conn, t)]
        if missing and apply:
            stats = await run_mandant_maintenance(pool, row["uid"], daten)  # dieselbe Wartung wie beim Mandanten-Login
            print(f"  {row['name']}: Mandanten-Wartung ausgefuehrt (Tabellen angelegt: {stats.get('tables_created') or 0}, "
                  f"Fehler: {stats.get('errors') or 0})")
            async with pool.acquire() as conn:
                missing = [t for t in TABLES if not await exists(conn, t)]
        if missing:
            print(f"  {row['name']} ({mandant_cfg.database}): Tabellen {', '.join(missing)} {'fehlen weiterhin' if apply else 'wuerden angelegt'}")
            return 0 if apply else len(missing)
        total = 0
        async with pool.acquire() as conn:
            for table in TABLES:
                created = await base_records(conn, table, apply)
                total += len(created)
        verb = "angelegt" if apply else "wuerden angelegt"
        print(f"  {row['name']} ({mandant_cfg.database}): Tabellen vorhanden; Basissaetze {verb}: {total}")
        return total
    finally:
        await pool.close()


async def run(args) -> int:
    await DatabasePool.create_pool()
    try:
        await credential_service.ensure_fresh()
        rows = await DatabasePool._pool_auth.fetch(
            "select uid::text as uid, name, daten from asy_mandanten where COALESCE(historisch, 0) = 0 and gilt_bis > now() order by name")
        wanted = {m.lower() for m in (args.mandant or [])}
        total = failed = 0
        print(f"{'APPLY' if args.apply else 'Dry-Run'}: Hilfetabellen in Mandanten-DBs ({', '.join(TABLES)})")
        for row in rows:
            if row["uid"].startswith(RESERVED_PREFIXES) or (wanted and row["uid"].lower() not in wanted):
                continue
            if not as_dict(as_dict(row["daten"]).get("ROOT")).get("DB_CREATED_AT"):
                print(f"  {row['name']}: Datenbank noch nicht eingerichtet - uebersprungen")
                continue
            try:
                total += await update_mandant(row, args)
            except Exception as exc:  # ein nicht erreichbarer Mandant stoppt die uebrigen nicht
                failed += 1
                print(f"  {row['name']}: FEHLER {exc}")
        print(f"Ergebnis: {total} Anlage(n) {'ausgefuehrt' if args.apply else 'geplant'}, {failed} Mandant(en) mit Fehler")
        return 1 if failed else 0
    finally:
        await DatabasePool.close_pool()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="Anlagen ausfuehren (sonst Dry-Run)")
    ap.add_argument("--confirm-backup", action="store_true", help="Bestaetigt, dass ein Backup vorliegt (Pflicht fuer --apply)")
    ap.add_argument("--mandant", action="append", help="Nur diese Mandanten-UID (mehrfach moeglich)")
    args = ap.parse_args()
    if args.apply and not args.confirm_backup:
        raise SystemExit("--apply verlangt --confirm-backup (Backup muss vorher vorliegen).")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
