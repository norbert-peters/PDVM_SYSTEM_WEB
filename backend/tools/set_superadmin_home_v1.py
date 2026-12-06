"""
Setzt den Heimat-Mandanten (`MANDANTEN.HOME`) von Superadmins.

Ein Superadmin ist in der Benutzerpflege nur in seinem Heimat-Mandanten fuer andere Superadmins sichtbar und verwaltbar; ein
Mandanten-Admin sieht ihn nie (Berechtigungskonzept, `user_access`). Neue Superadmins bekommen den Mandanten, in dem sie
angelegt werden; dieses Werkzeug setzt den Wert fuer bestehende. Ohne `--set` werden die Superadmins nur aufgelistet.
Idempotent; Dry-Run Standard.

Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\set_superadmin_home_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\set_superadmin_home_v1.py --set "admin@super.de=Produktiver Hauptmandant" --set "Norbert Peters=PDVM Standardmandant"
  ..\\.venv\\Scripts\\python.exe tools\\set_superadmin_home_v1.py --set "<Benutzer|UID>=<Mandant|UID>" --apply --confirm-backup
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.core import user_access  # noqa: E402
from app.core.central_write_service import update_record_central  # noqa: E402
from app.core.database import DatabasePool  # noqa: E402
from app.core.pdvm_datenbank import PdvmDatabase  # noqa: E402


def find(rows: list, wanted: str, what: str) -> dict:
    wanted = wanted.strip().lower()
    hits = [r for r in rows if wanted in (str(r["uid"]).lower(), str(r.get("name") or "").lower(), str(r.get("benutzer") or "").lower())]
    if len(hits) != 1:
        raise SystemExit(f"{what} nicht eindeutig gefunden: {wanted} ({len(hits)} Treffer)")
    return hits[0]


async def run(args) -> int:
    await DatabasePool.create_pool()
    try:
        mandants = await PdvmDatabase("asy_mandanten").get_all()
        users = await PdvmDatabase("asy_benutzer").get_all()
        supers = [u for u in users if user_access.is_superadmin_user(u.get("daten"))]
        for user in supers:
            home = user_access.home_mandant(user.get("daten"))
            label = next((m["name"] for m in mandants if str(m["uid"]).lower() == home), "-") if home else "-"
            print(f"  {user.get('name') or '-':25} {str(user['uid'])[:8]}  HOME={home[:8] or '-'} ({label})")
        writes = []
        for item in args.set or []:
            user_name, _, mandant_name = item.partition("=")
            user = find(supers, user_name, "Superadmin")
            mandant = find(mandants, mandant_name, "Mandant")
            home = str(mandant["uid"]).lower()
            if user_access.home_mandant(user.get("daten")) == home:
                print(f"  {user.get('name')}: HOME bereits {mandant['name']}")
                continue
            print(f"  {user.get('name')}: HOME -> {mandant['name']} ({home[:8]})")
            writes.append((user, home))
        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {len(writes)} Superadmin(s) zu ändern")
        if args.apply:
            for user, home in writes:
                daten = copy.deepcopy(user["daten"])
                daten.setdefault("MANDANTEN", {})["HOME"] = home
                await update_record_central(
                    table_name="asy_benutzer", uid=user["uid"], daten=daten, name=user.get("name"), historisch=user.get("historisch"), gcs=None
                )
        return 0
    finally:
        await DatabasePool.close_pool()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", action="append", metavar="BENUTZER=MANDANT", help="Superadmin und sein Heimat-Mandant (mehrfach moeglich)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true", help="Bestaetigt, dass ein Backup der AUTH-DB existiert")
    args = ap.parse_args()
    if args.apply and not args.confirm_backup:
        raise SystemExit("--apply verlangt --confirm-backup")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
