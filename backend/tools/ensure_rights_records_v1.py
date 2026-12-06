"""
Legt fehlende Rechtesaetze (`asy_rechte`, ein Satz je Benutzer und Mandant) fuer bestehende Benutzer an.

Ein Benutzer braucht fuer jeden Mandanten in `MANDANTEN.LIST` einen Rechtesatz (zunaechst ohne Rollen), damit er in der
Rechteverwaltung des Mandanten erscheint und ihm dort Rollen (z. B. `admin`) gegeben werden koennen. Der Satz entsteht beim
Anlegen des Benutzers und beim spaeteren Aendern von `MANDANTEN.LIST`; dieses Werkzeug repariert aeltere Faelle. Vorhandene
Saetze bleiben unveraendert; Mandanten, die nicht (mehr) existieren, werden uebersprungen. Idempotent; Dry-Run Standard.

Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\ensure_rights_records_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\ensure_rights_records_v1.py --apply --confirm-backup
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.core import access_records as ar  # noqa: E402
from app.core import mandant_member_service, user_access  # noqa: E402
from app.core.database import DatabasePool  # noqa: E402
from app.core.pdvm_datenbank import PdvmDatabase  # noqa: E402

RESERVED = ("00000000", "55555555", "66666666")


async def run(args) -> int:
    await DatabasePool.create_pool()
    try:
        mandants = {str(m["uid"]).lower(): m.get("name") for m in await PdvmDatabase("asy_mandanten").get_all()}
        total = 0
        for user in await PdvmDatabase("asy_benutzer").get_all():
            uid = str(user["uid"]).lower()
            if uid.startswith(RESERVED):
                continue
            daten = user.get("daten") or {}
            missing = []
            for mandant in sorted(user_access.mandant_ids(daten)):
                if mandant not in mandants:
                    continue
                rights_uid = uuid.UUID(ar.user_rights_uid(uid, mandant))
                if await PdvmDatabase(ar.USER_RIGHTS_TABLE).get_by_uid(rights_uid) is None:
                    missing.append(mandant)
            for mandant in missing:
                print(f"  {user.get('name')}: Rechtesatz fehlt im Mandanten {mandants[mandant]} ({mandant[:8]})")
            total += len(missing)
            if missing and args.apply:
                await mandant_member_service.ensure_rights_for_new_user(uid, daten)
        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {total} Rechtesatz/-sätze {'angelegt' if args.apply else 'fehlen'}")
        return 0
    finally:
        await DatabasePool.close_pool()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true", help="Bestaetigt, dass ein Backup der AUTH-DB existiert")
    args = ap.parse_args()
    if args.apply and not args.confirm_backup:
        raise SystemExit("--apply verlangt --confirm-backup")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
