"""
Nimmt die Systemspalte `benutzer` (Anmeldename, Spalte der Tabelle `asy_benutzer`, nicht in `daten`) in die View
"Benutzerdaten" auf (pdvm_system.sys_viewdaten, Abschnitt `**SYSTEM`).

Der View-Dienst liefert den Wert als `SYSTEM.benutzer` (`view_service._user_columns`, eine Abfrage je Liste, nie das Passwort).
Idempotent; Dry-Run Standard; `--snapshot` sichert den Vorzustand der View.

Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\seed_benutzer_view_column_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\seed_benutzer_view_column_v1.py --apply --confirm-backup --snapshot %TEMP%\\benutzer_view_snapshot.json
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
from seed_text_template_dialogs_v1 import BENUTZER_VIEW_UID, uid_for  # noqa: E402

COLUMN_UID = uid_for("viewcolumn", "benutzer-anmeldename")
COLUMN = {
    "feld": "benutzer", "show": True, "type": "string", "label": "Benutzer", "table": "asy_benutzer", "gruppe": "SYSTEM", "default": "",
    "dropdown": None, "sortable": True, "filterType": "contains", "searchable": True, "expert_mode": True, "control_type": "base",
    "expert_order": 1, "display_order": 1, "sortDirection": "asc", "sortByOriginal": False,
}


async def run(args) -> int:
    system = await connect(load_env_url(), "pdvm_system", read_only=not args.apply)
    try:
        raw = await system.fetchval("select daten from sys_viewdaten where uid = $1::uuid", BENUTZER_VIEW_UID)
        view = as_dict(json.loads(raw) if isinstance(raw, str) else raw)
        present = any(str(as_dict(c).get("feld", "")).lower() == "benutzer" for c in as_dict(view.get("**SYSTEM")).values())
        if present:
            print("  Spalte `benutzer` ist schon in der View")
            return 0
        print("  View Benutzerdaten: Systemspalte `benutzer` (Anmeldename) ergänzt")
        print(f"{'APPLY' if args.apply else 'Dry-Run'}: 1 Änderung")
        if not args.apply:
            return 0
        new = copy.deepcopy(view)
        new.setdefault("**SYSTEM", {})[COLUMN_UID] = copy.deepcopy(COLUMN)
        new.setdefault("ROOT", {})["SELF_MODIFIED_AT"] = now_pdvm_str()
        if args.snapshot:
            Path(args.snapshot).write_text(json.dumps(view, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"Vorzustand gesichert: {args.snapshot}")
        await system.execute("update sys_viewdaten set daten=$1::jsonb, modified_at=now() where uid=$2::uuid",
                             json.dumps(new, ensure_ascii=False), BENUTZER_VIEW_UID)
        return 0
    finally:
        await system.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true", help="Bestaetigt, dass ein Backup der System-DB existiert")
    ap.add_argument("--snapshot", help="Pfad fuer den JSON-Snapshot des Vorzustands")
    args = ap.parse_args()
    if args.apply and not args.confirm_backup:
        raise SystemExit("--apply verlangt --confirm-backup")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
