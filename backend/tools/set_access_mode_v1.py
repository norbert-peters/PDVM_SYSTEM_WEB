"""
Setzt den Zugriffsmodus (`asy_mandanten.CONFIG.ACCESS_MODE`) eines Mandanten (Berechtigungskonzept Phase 3).

Modi (Spezifikation Abschnitt 4.2):
- `off`:     keine Pruefung der Tabellen- und Menuerechte
- `audit`:   Verstoesse werden protokolliert (`GET /api/access/audit`, Log `ACCESS_AUDIT`), nichts wird blockiert
- `enforce`: Tabellenzugriff ohne Recht wird verweigert (403), Menueeintraege ohne Recht entfallen; `superadmin` ist ausgenommen

Ohne `--mandant` werden die Mandanten und ihr Modus nur aufgelistet. Die Sitzungen uebernehmen den neuen Modus spaetestens
nach 60 Sekunden. Idempotent; Dry-Run Standard.
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\set_access_mode_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\set_access_mode_v1.py --mandant <Name|UID|all> --mode enforce
  ..\\.venv\\Scripts\\python.exe tools\\set_access_mode_v1.py --mandant <Name|UID|all> --mode enforce --apply --confirm-backup
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core.access_records import ACCESS_MODES, DEFAULT_ACCESS_MODE  # noqa: E402
from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402


def with_mode(daten: dict, mode: str) -> dict | None:
    """Daten mit gesetztem Modus; None, wenn er schon so steht."""
    config = as_dict(daten.get("CONFIG"))
    if "ACCESS_MODE" in config and str(config["ACCESS_MODE"]).lower() == mode:
        return None
    new = dict(daten)
    new["CONFIG"] = {**config, "ACCESS_MODE": mode}
    return new


def matches(row: dict, wanted: str) -> bool:
    wanted = wanted.strip().lower()
    return wanted == "all" or wanted in (str(row["uid"]).lower(), str(row["name"] or "").lower())


async def run(args) -> int:
    auth = await connect(load_env_url(), "auth", read_only=not args.apply)
    try:
        rows = await auth.fetch(
            "select uid::text as uid, name, daten from asy_mandanten where coalesce(historisch,0)=0 and gilt_bis > now() order by name")
        parsed = [{"uid": r["uid"], "name": r["name"], "daten": as_dict(json.loads(r["daten"]) if isinstance(r["daten"], str) else r["daten"])}
                  for r in rows if not r["uid"].startswith(("00000000", "55555555", "66666666"))]  # Basissaetze nie anfassen
        if not args.mandant:
            for row in parsed:
                mode = as_dict(row["daten"].get("CONFIG")).get("ACCESS_MODE") or DEFAULT_ACCESS_MODE
                print(f"  {row['name'] or '-':30} {row['uid']}  ACCESS_MODE={mode}")
            return 0
        selected = [r for r in parsed if matches(r, args.mandant)]
        if not selected:
            raise SystemExit(f"Mandant nicht gefunden: {args.mandant}")
        writes = []
        for row in selected:
            new = with_mode(row["daten"], args.mode)
            print(f"  {row['name']}: {'bereits ' + args.mode if new is None else 'ACCESS_MODE -> ' + args.mode}")
            if new is not None:
                writes.append((json.dumps(new, ensure_ascii=False), row["uid"]))
        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {len(writes)} Mandant(en) zu ändern")
        if not args.apply or not writes:
            return 0
        async with auth.transaction():
            for daten, uid in writes:
                await auth.execute("update asy_mandanten set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", daten, uid)
        return 0
    finally:
        await auth.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mandant", help="Name, UID oder `all`")
    ap.add_argument("--mode", choices=ACCESS_MODES, default=DEFAULT_ACCESS_MODE)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true")
    args = ap.parse_args()
    if args.apply and not args.confirm_backup:
        raise SystemExit("--apply verlangt --confirm-backup")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
