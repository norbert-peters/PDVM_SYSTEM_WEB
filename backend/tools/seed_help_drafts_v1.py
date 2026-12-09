"""
Hilfe und Tooltips, Phase 5: Erstbefuellung mit Entwuerfen (docs/specs/PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitt 12).

Erzeugt fuer jedes Ziel (Anwendung, Menue, Dialog, View, Frame, Frame-Reiter, Control) in `sys_beschreibungen` einen **Entwurf**
(`DRAFT`, `STATUS = new`, `UPDATED_BY = system`), nie eine Freigabe. Idempotent: Sprachen, die bereits einen Text oder Entwurf haben,
bleiben unveraendert; Englisch entsteht nur dort, wo Bezeichnungen in Englisch vorliegen (Anwendungen).

Ausserdem entfaellt die Referenz `CONFIGS.help` auf den Testsatz `help: SYS_TEST` (altes Textmodell) im Control `SYS_TABLE`; danach beendet
`migrate_help_tables_v1.py --apply` den Testsatz.

Dry-Run Standard; `--apply` verlangt `--confirm-backup` und `--snapshot` (Vorzustand der geaenderten Saetze und Liste der neuen UIDs).
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\seed_help_drafts_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\seed_help_drafts_v1.py --apply --confirm-backup --snapshot reports\\help_drafts_snapshot.json
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import copy
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import asyncpg  # noqa: E402

from app.core import help_catalog, help_drafts, help_policy, help_records  # noqa: E402
from app.core.central_write_service import create_record_central, update_record_central  # noqa: E402
from app.core.connection_manager import ConnectionManager  # noqa: E402
from app.core.pdvm_datenbank import PdvmDatabase  # noqa: E402
from app.core.pdvm_datetime import now_pdvm_str  # noqa: E402

TABLE = "sys_beschreibungen"
TEST_RECORD_UID = "442682f2-52cb-48bc-a1ba-d66311810675"


def as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def with_drafts(
    existing: Optional[Dict[str, Any]], drafts: help_drafts.Drafts, new_record: Dict[str, Any], stamp: str, refresh: bool = False
) -> Optional[Dict[str, Any]]:
    """Satz mit den neuen Entwuerfen (None, wenn nichts zu ergaenzen ist); vorhandene Texte und Entwuerfe bleiben.

    `refresh`: Entwuerfe, die noch unveraendert vom Werkzeug stammen (`UPDATED_BY = system`, `STATUS = new`, kein freigegebener Text),
    werden durch den aktuellen Vorschlag ersetzt; bearbeitete Entwuerfe (Status `review`) und Freigaben bleiben immer.
    """
    daten = copy.deepcopy(existing) if existing is not None else new_record
    changed = existing is None
    for lang, content in drafts.items():
        group = as_dict(daten.get(lang))
        draft = as_dict(group.get("DRAFT"))
        untouched = draft.get("UPDATED_BY") == "system" and draft.get("STATUS") == "new" and not help_records.content_of("help", group)
        if help_records.content_of("help", group) or (draft and not (refresh and untouched)):
            continue
        if draft and all(draft.get(k) == v for k, v in content.items()):
            continue
        group["DRAFT"] = {**content, "STATUS": "new", "UPDATED_BY": "system", "UPDATED_AT": stamp}
        daten[lang] = group
        changed = True
    return daten if changed else None


def new_record(target_type: str, target_uid: str, stamp: str) -> Tuple[Any, Dict[str, Any]]:
    uid = help_records.target_uuid(target_type, target_uid)
    root = help_records.root_block(
        TABLE, uid, help_records.record_name(target_type, target_uid), stamp,
        RECORD_TYPE="help", TARGET_TYPE=target_type, TARGET_UID=str(target_uid).lower(),
    )
    return uid, {"ROOT": root}


async def run(args) -> int:
    config = await ConnectionManager.get_system_config("pdvm_system")
    pool = await asyncpg.create_pool(config.to_url(), min_size=1, max_size=2)
    try:
        stamp = now_pdvm_str()
        catalog = await help_catalog.load_catalog(pool)
        db = PdvmDatabase(TABLE, system_pool=pool)
        plan: List[Tuple[str, str, Any, Optional[Dict[str, Any]], Dict[str, Any]]] = []  # Typ, Ziel, UID, alt, neu
        stats: Dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        problems = 0
        for target in catalog.targets():
            if args.types and target.type not in args.types:
                continue
            try:
                drafts = help_drafts.validate(target.drafts())
                uid, fresh = new_record(target.type, target.uid, stamp)
            except Exception as exc:
                print(f"  ! {target.type}:{target.uid} ({target.name}): {exc}")
                problems += 1
                continue
            row = await db.get_by_uid(uid)
            ended = bool(row) and isinstance(row.get("gilt_bis"), datetime) and row["gilt_bis"] <= datetime.now()
            if ended:
                print(f"  ! {target.type}:{target.uid}: Satz beendet, uebersprungen")
                continue
            existing = as_dict(row.get("daten")) if row else None
            result = with_drafts(existing, drafts, fresh, stamp, args.refresh)
            stats[target.type]["neu" if existing is None and result else "ergaenzt" if result else "vorhanden"] += 1
            if result is not None:
                plan.append((target.type, target.uid, uid, existing, result))

        for kind in help_catalog.TARGET_ORDER:
            counts = stats.get(kind)
            if counts:
                print(f"  {kind:10} neu {counts['neu']:4}  ergaenzt {counts['ergaenzt']:3}  vorhanden {counts['vorhanden']:3}")

        # Referenz auf den Testsatz im altem Textmodell entfernen
        control_updates: List[Tuple[str, Dict[str, Any], Dict[str, Any]]] = []
        for row in await pool.fetch("select uid::text u, name, daten from sys_control_dict"):
            daten = as_dict(json.loads(row["daten"]) if isinstance(row["daten"], str) else row["daten"])
            configs = as_dict(as_dict(daten.get("CONTROL")).get("CONFIGS"))
            if str(as_dict(configs.get("help")).get("KEY") or "").lower() == TEST_RECORD_UID:
                new = copy.deepcopy(daten)
                new["CONTROL"]["CONFIGS"].pop("help")
                control_updates.append((row["u"], daten, new))
                print(f"  Control {row['name']}: Referenz auf den Testsatz help: SYS_TEST entfaellt")

        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {len(plan)} Satz/Saetze mit Entwuerfen, {len(control_updates)} Control(s), {problems} Problem(e)")
        if problems:
            print("Abbruch: Probleme zuerst beheben.")
            return 1
        if not args.apply or not (plan or control_updates):
            return 0

        snapshot = {
            "created": [str(uid) for _, _, uid, old, _ in plan if old is None],
            "updated": {str(uid): old for _, _, uid, old, _ in plan if old is not None},
            "controls": {uid: old for uid, old, _ in control_updates},
        }
        Path(args.snapshot).write_text(json.dumps(snapshot, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"Vorzustand gesichert: {args.snapshot}")
        for target_type, target_uid, uid, old, daten in plan:
            name = help_records.record_name(target_type, target_uid)
            if old is None:
                await create_record_central(table_name=TABLE, uid=uid, daten=daten, name=name, system_pool=pool)
            else:
                await update_record_central(table_name=TABLE, uid=uid, daten=daten, name=name, system_pool=pool)
        async with pool.acquire() as conn:
            async with conn.transaction():
                for uid, _, new in control_updates:
                    await conn.execute("update sys_control_dict set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", json.dumps(new, ensure_ascii=False), uid)
        return 0
    finally:
        await pool.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true", help="Bestaetigt, dass ein Backup der System-DB existiert")
    ap.add_argument("--snapshot", help="Pfad fuer den JSON-Snapshot des Vorzustands (Pflicht mit --apply)")
    ap.add_argument("--types", nargs="*", choices=help_catalog.TARGET_ORDER, help="nur diese Zieltypen")
    ap.add_argument("--refresh", action="store_true", help="unveraenderte Werkzeug-Entwuerfe (UPDATED_BY system, STATUS new) neu erzeugen")
    args = ap.parse_args()
    if args.apply and not (args.confirm_backup and args.snapshot):
        raise SystemExit("--apply verlangt --confirm-backup und --snapshot")
    help_policy.policy()  # Policy frueh laden: Fehler vor dem ersten Schreibzugriff
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
