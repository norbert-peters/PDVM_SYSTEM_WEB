"""
Stellt den Zugriffsindex `msy_zugriff` aus den Daten neu her (Berechtigungskonzept Phase 4, Abschnitt 5.2).

Der Index ist abgeleitet (siehe `app/core/access_index.py`): ein Verlust oder eine Abweichung ist nur ein Neuaufbau. Die Tabelle wird angelegt,
falls sie fehlt; geloescht und neu geschrieben werden nur die Zeilen der Tabellen mit Datenbereich (Dimensionskatalog `sys_dimensionen`).

Ohne `--db` werden alle Datenbanken bearbeitet, die mindestens eine solche Tabelle haben. Dry-Run Standard (zeigt Zeilenzahl und Abweichung).
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\rebuild_zugriff_index_v1.py [--db mandant]
  ..\\.venv\\Scripts\\python.exe tools\\rebuild_zugriff_index_v1.py --apply --confirm-backup [--db mandant]
Pruefen ohne Schreiben: `check_zugriff_index_v1.py`.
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
from app.core.access_service import Catalog  # noqa: E402
from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402


async def load_plan(url) -> access_index.Plan:
    """Dimensionskatalog aus `pdvm_system` (ohne Cache und Anwendung)."""
    import json

    system = await connect(url, "pdvm_system", True)
    try:
        dims = {}
        for row in await system.fetch("select daten from sys_dimensionen where coalesce(historisch,0)=0 and uid::text not in "
                                      "('00000000-0000-0000-0000-000000000000','55555555-5555-5555-5555-555555555555','66666666-6666-6666-6666-666666666666')"):
            daten = as_dict(json.loads(row["daten"]) if isinstance(row["daten"], str) else row["daten"])
            root = as_dict(daten.get("ROOT"))
            if root.get("KEY") and root.get("ACTIVE") is not False:
                dims[str(root["KEY"]).upper()] = {str(t).lower(): dict(as_dict(c)) for t, c in as_dict(daten.get("TABLES")).items()}
        return access_index.build_plan(Catalog(dimensions=dims))
    finally:
        await system.close()


async def databases(url, wanted: list[str], plan: access_index.Plan) -> list[str]:
    if wanted:
        return wanted
    admin = await connect(url, "postgres", True)
    try:
        names = [r[0] for r in await admin.fetch("select datname from pg_database where not datistemplate and datname not in ('postgres', 'pdvm_system', 'auth')")]
    finally:
        await admin.close()
    out = []
    for name in names:
        conn = await connect(url, name, True)
        try:
            if any([await conn.fetchval("select to_regclass('public.' || $1) is not null", t) for t in plan.tables()]):
                out.append(name)
        finally:
            await conn.close()
    return out


async def run(args) -> int:
    url = load_env_url()
    plan = await load_plan(url)
    if not plan.tables():
        print("Keine Dimensionen im Katalog: nichts zu tun")
        return 0
    print(f"Tabellen mit Datenbereich: {', '.join(plan.managed_tables())}")
    exit_code = 0
    for db in await databases(url, args.db, plan):
        conn = await connect(url, db, read_only=not args.apply)
        try:
            expected = access_index.merge_rows(await access_index.expected_rows(conn, plan))
            missing, extra = access_index.diff_rows(expected, await access_index.actual_rows(conn, plan))
            print(f"  {db}: {len(expected)} Zeilen erwartet, {len(missing)} fehlen, {len(extra)} überzählig")
            if args.apply and (missing or extra or args.force):
                print(f"  {db}: neu aufgebaut, {await access_index.rebuild(conn, plan)} Zeilen")
                await conn.execute(f"VACUUM ANALYZE {access_index.TABLE}")  # Sichtbarkeitskarte und Statistik fuer schnelle Index-only-Scans
        finally:
            await conn.close()
    print("APPLY" if args.apply else "Dry-Run")
    return exit_code


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", action="append", default=[], help="Datenbank (mehrfach); Standard: alle mit Datenbereich")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true")
    ap.add_argument("--force", action="store_true", help="auch ohne Abweichung neu aufbauen")
    args = ap.parse_args()
    if args.apply and not args.confirm_backup:
        raise SystemExit("--apply verlangt --confirm-backup")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
