"""
Hilfe und Tooltips, Phase 4: vorhandene Tooltips in die Tooltiptabelle ueberfuehren
(docs/specs/PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitte 4.2 und 10).

pdvm_system:
- Menueeintraege (`sys_menudaten`, Gruppen `GRUND`, `VERTIKAL`, `TEMPLATE`, ...): der Text im Feld `tooltip` wird zum Tooltipsatz
  `menu_item:<Eintrags-UID>` in `sys_tooltipdaten` (Sprache `DE-DE`, freigegeben, `CONTEXT_UID` = Menue-UID); das Feld `tooltip`
  entfaellt am Eintrag.
- Aktionen (`sys_control_dict`, `CONTROL.TYPE` = `action`): `CONTROL.TOOLTIP` wird zum Tooltipsatz `action:<Control-UID>`;
  das Feld entfaellt.
- Die Feld-Tooltips der Eingabefelder (`frame_tooltips_*`, `CONFIGS.tooltips`) entfallen im Frontend; ihre Texte werden in Phase 5
  als Hilfeentwurf der Controls uebernommen und hier nicht angefasst.

Idempotent (vorhandene Tooltipsaetze bleiben); Dry-Run Standard; `--snapshot` sichert den Vorzustand der geaenderten Saetze.
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\migrate_tooltips_phase4_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\migrate_tooltips_phase4_v1.py --apply --confirm-backup --snapshot %TEMP%\\tooltips_snapshot.json
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import asyncpg  # noqa: E402

from app.core import help_blocks, help_records  # noqa: E402
from app.core.central_write_service import create_record_central  # noqa: E402
from app.core.connection_manager import ConnectionManager  # noqa: E402
from app.core.pdvm_datenbank import PdvmDatabase  # noqa: E402
from app.core.pdvm_datetime import now_pdvm_str  # noqa: E402
from audit_system_data import as_dict  # noqa: E402

TABLE = "sys_tooltipdaten"
LANGUAGE = "DE-DE"
MIGRATED_BY = "migration"


def tooltip_record(target_type: str, target_uid: str, context: Optional[str], text: str, stamp: str) -> Tuple[uuid.UUID, Dict[str, Any]]:
    uid = help_records.target_uuid(target_type, target_uid)
    extra = {"CONTEXT_UID": context} if context else {}
    root = help_records.root_block(
        TABLE, uid, help_records.record_name(target_type, target_uid), stamp,
        RECORD_TYPE="tooltip", TARGET_TYPE=target_type, TARGET_UID=str(target_uid).lower(), **extra,
    )
    group = {"TEXT": text, "STATUS": "approved", "VERSION": "v1.0.0", "APPROVED_BY": MIGRATED_BY, "APPROVED_AT": stamp}
    return uid, {"ROOT": root, LANGUAGE: group}


def menu_changes(menu_uid: str, daten: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], List[Tuple[str, str, str]]]:
    """(neuer Menuesatz oder None, [(Eintrags-UID, Menue-UID, Text)]): entfernt `tooltip` an allen Eintraegen."""
    new = copy.deepcopy(daten)
    found: List[Tuple[str, str, str]] = []
    changed = False
    for group, items in new.items():
        if group == "ROOT" or not isinstance(items, dict):
            continue
        for key, item in items.items():
            if not isinstance(item, dict) or "tooltip" not in item:
                continue
            text = item.pop("tooltip")
            changed = True
            if isinstance(text, str) and text.strip():
                found.append((str(key), menu_uid, text.strip()))
    return (new if changed else None), found


def control_changes(daten: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """(neuer Controlsatz oder None, Text) fuer Aktions-Controls mit `CONTROL.TOOLTIP`."""
    control = as_dict(daten.get("CONTROL"))
    if str(control.get("TYPE") or "").lower() != "action" or "TOOLTIP" not in control:
        return None, None
    new = copy.deepcopy(daten)
    text = new["CONTROL"].pop("TOOLTIP")
    return new, (text.strip() if isinstance(text, str) and text.strip() else None)


async def run(args) -> int:
    config = await ConnectionManager.get_system_config("pdvm_system")
    pool = await asyncpg.create_pool(config.to_url(), min_size=1, max_size=2)
    try:
        stamp = now_pdvm_str()
        creates: List[Tuple[str, str, Optional[str], str]] = []
        updates: List[Tuple[str, str, Dict[str, Any]]] = []  # (Tabelle, UID, neue Daten)
        before: Dict[str, Any] = {}
        problems = 0

        for row in await pool.fetch("select uid::text u, name, daten from sys_menudaten"):
            daten = as_dict(json.loads(row["daten"]) if isinstance(row["daten"], str) else row["daten"])
            new, found = menu_changes(row["u"], daten)
            if new is None:
                continue
            before[f"sys_menudaten:{row['u']}"] = daten
            updates.append(("sys_menudaten", row["u"], new))
            for item_uid, menu_uid, text in found:
                creates.append(("menu_item", item_uid, menu_uid, text))
            print(f"  sys_menudaten {row['name']}: {len(found)} Tooltip(s)")

        for row in await pool.fetch("select uid::text u, name, daten from sys_control_dict"):
            daten = as_dict(json.loads(row["daten"]) if isinstance(row["daten"], str) else row["daten"])
            new, text = control_changes(daten)
            if new is None:
                continue
            before[f"sys_control_dict:{row['u']}"] = daten
            updates.append(("sys_control_dict", row["u"], new))
            if text:
                creates.append(("action", row["u"], None, text))
            print(f"  sys_control_dict {row['name']}: Aktion, Tooltip {'uebernommen' if text else 'leer'}")

        records = []
        db = PdvmDatabase(TABLE, system_pool=pool)
        for target_type, target_uid, context, text in creates:
            try:
                help_blocks.validate_tooltip_content({"TEXT": text}, where=f"{target_type}:{target_uid}")
                uid, daten = tooltip_record(target_type, target_uid, context, text, stamp)
            except Exception as exc:  # z. B. kein UUID-Schluessel oder mehr als 200 Zeichen
                print(f"  ! {target_type}:{target_uid}: {exc}")
                problems += 1
                continue
            existing = await db.get_by_uid(uid)
            if existing and not (isinstance(existing.get("gilt_bis"), datetime) and existing["gilt_bis"] <= datetime.now()):
                continue  # Tooltipsatz besteht bereits
            records.append((uid, target_type, target_uid, daten))

        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {len(records)} Tooltipsatz/-saetze, {len(updates)} Satz/Saetze ohne Alt-Tooltip, {problems} Problem(e)")
        if problems:
            print("Abbruch: Probleme zuerst beheben (die betroffenen Tooltips wuerden sonst verloren gehen).")
            return 1
        if not args.apply or not (records or updates):
            return 0
        if args.snapshot:
            Path(args.snapshot).write_text(json.dumps(before, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            print(f"Vorzustand gesichert: {args.snapshot}")
        for uid, target_type, target_uid, daten in records:  # zuerst die neuen Saetze, dann die Alt-Felder entfernen
            await create_record_central(
                table_name=TABLE, uid=uid, daten=daten, name=help_records.record_name(target_type, target_uid), system_pool=pool)
        async with pool.acquire() as conn:
            async with conn.transaction():
                for table, uid, daten in updates:
                    await conn.execute(f"update {table} set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", json.dumps(daten, ensure_ascii=False), uid)
        return 0
    finally:
        await pool.close()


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
