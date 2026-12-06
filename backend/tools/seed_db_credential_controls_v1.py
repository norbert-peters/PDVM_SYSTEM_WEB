"""
Stellt die Credential-Felder der Datenbankverbindung im Mandantenframe auf den Control-Typ `password` um.

Betroffen (pdvm_system.sys_control_dict):
- ASY_MANDANT_CREDENTIAL  -> "Datenbank-Passwort"        (Namenspraefix `db`)
- ASY_SYSTEM_CREDENTIAL   -> "System-Datenbank-Passwort" (Namenspraefix `dbsys`)

Das Feld haelt weiter nur den Namen des Zugangsdatensatzes; das Passwort geht write-only an
PUT /api/credentials/{name} (verschluesselt in asy_credentials, Regel 2.15). `name_editable` erlaubt zusaetzlich,
auf einen benannten Zugang aus der .env (PDVM_DB_CREDENTIALS) zu verweisen. Der Datenbank-Benutzer bleibt in
USER bzw. SYSTEM_USER.

Aufruf aus backend/ (Standard ist Dry-Run):
  ..\\.venv\\Scripts\\python.exe tools\\seed_db_credential_controls_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\seed_db_credential_controls_v1.py --apply --confirm-backup
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core.pdvm_datetime import now_pdvm_str  # noqa: E402
from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402

TARGETS = {
    "ASY_MANDANT_CREDENTIAL": ("Datenbank-Passwort", "db"),
    "ASY_SYSTEM_CREDENTIAL": ("System-Datenbank-Passwort", "dbsys"),
}


async def run(args) -> int:
    system = await connect(load_env_url(), "pdvm_system", read_only=not args.apply)
    try:
        changes = []
        for name, (label, prefix) in TARGETS.items():
            row = await system.fetchrow("select uid::text u, daten::text d from sys_control_dict where name = $1", name)
            if row is None:
                print(f"  {name}: Control fehlt (seed_mandant_frame_v1.py ausfuehren)")
                continue
            daten = as_dict(row["d"])
            wanted = {"password": {"name_prefix": prefix, "name_editable": True}}
            if daten["CONTROL"].get("TYPE") == "password" and daten["CONTROL"].get("CONFIGS") == wanted:
                print(f"  {name}: bereits umgestellt")
                continue
            new = copy.deepcopy(daten)
            new["CONTROL"].update({"TYPE": "password", "LABEL": label, "CONFIGS": wanted})
            new["ROOT"]["SELF_MODIFIED_AT"] = now_pdvm_str()
            changes.append((name, row["u"], new))
            print(f"  {name}: Typ {daten['CONTROL'].get('TYPE')} -> password ('{label}')")

        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {len(changes)} Aenderung(en)")
        if args.apply:
            for name, uid, new in changes:
                await system.execute(
                    "update sys_control_dict set daten=$1::jsonb, modified_at=now() where uid=$2::uuid",
                    json.dumps(new, ensure_ascii=False), uid)
        return 0
    finally:
        await system.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true", help="Bestaetigt, dass ein Backup der System-DB existiert")
    args = ap.parse_args()
    if args.apply and not args.confirm_backup:
        raise SystemExit("--apply verlangt --confirm-backup")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
