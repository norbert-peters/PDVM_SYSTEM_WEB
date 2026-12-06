"""
Hilfe und Tooltips, Phase 0: Bereinigung der Systemtabellen (docs/specs/PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitt 15).

pdvm_system:
- `sys_tooltipdaten`: die Sprachgruppe `EN-EN` heisst nach der I18N-Policy `EN-US` (Regel 1.16). Betroffen sind auch die
  reservierten Basissaetze 000/555/666 (nur die Gruppenbezeichnung; ausdrueckliche Freigabe 2026-12-06, wie bei den
  Mandanten-Controls ohne Umschluesselung der UIDs).
- `sys_beschreibungen`: der Testsatz `help: SYS_TEST` (Schluessel `"VALUES:"` mit Doppelpunkt, altes Textmodell) wird beendet
  (`gilt_bis`, Regel 1.23). Sein Inhalt ist nur ein Test; die Hilfetexte entstehen neu im Blockmodell (Phase 5).
  Der Satz wird nur beendet, wenn kein anderer Satz seiner UID in sys_* Tabellen nennt.

Idempotent; Dry-Run Standard; `--snapshot` sichert den Vorzustand der geaenderten Saetze als JSON.
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\migrate_help_tables_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\migrate_help_tables_v1.py --apply --confirm-backup --snapshot %TEMP%\\help_tables_snapshot.json
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sys
from datetime import datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core.pdvm_datetime import datetime_to_pdvm  # noqa: E402
from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402

LEGACY_LANGUAGE, LANGUAGE = "EN-EN", "EN-US"
REFERENCE_TABLES = ("sys_framedaten", "sys_viewdaten", "sys_dialogdaten", "sys_menudaten", "sys_control_dict", "sys_anwendungen")


def rename_language(daten: dict) -> dict | None:
    """`EN-EN` -> `EN-US` (zusammengefuehrt, falls beide existieren); None, wenn nichts zu tun ist."""
    if LEGACY_LANGUAGE not in daten:
        return None
    new = copy.deepcopy(daten)
    legacy = new.pop(LEGACY_LANGUAGE)
    current = new.get(LANGUAGE)
    if isinstance(current, dict) and isinstance(legacy, dict):
        merged = dict(legacy)
        merged.update(current)
        new[LANGUAGE] = merged
    else:
        new[LANGUAGE] = legacy
    return new


async def run(args) -> int:
    system = await connect(load_env_url(), "pdvm_system", read_only=not args.apply)
    try:
        writes, before = [], {}
        for r in await system.fetch("select uid::text u, name, daten from sys_tooltipdaten"):
            daten = as_dict(json.loads(r["daten"]) if isinstance(r["daten"], str) else r["daten"])
            new = rename_language(daten)
            if new is not None:
                before[f"sys_tooltipdaten:{r['u']}"] = daten
                writes.append(("update sys_tooltipdaten set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", (json.dumps(new, ensure_ascii=False), r["u"])))
                print(f"  sys_tooltipdaten {r['u'][:8]} ({r['name']}): {LEGACY_LANGUAGE} -> {LANGUAGE}")

        for r in await system.fetch("select uid::text u, name, daten from sys_beschreibungen where gilt_bis > now()"):
            daten = as_dict(json.loads(r["daten"]) if isinstance(r["daten"], str) else r["daten"])
            texts = as_dict(daten.get("TEXTS"))
            legacy = any(isinstance(t, dict) and "VALUES:" in t for t in texts.values())
            if not legacy or r["u"].startswith(("00000000", "55555555", "66666666")):
                continue
            refs = []
            for table in REFERENCE_TABLES:
                found = await system.fetch(f"select name from {table} where daten::text like $1", f"%{r['u']}%")
                refs += [f"{table}:{x['name']}" for x in found]
            if refs:
                print(f"  sys_beschreibungen {r['u'][:8]} ({r['name']}): wird noch referenziert ({', '.join(refs[:3])}), nicht beendet")
                continue
            now = datetime.now()
            new = copy.deepcopy(daten)
            new.setdefault("ROOT", {})["SELF_GILT_BIS"] = f"{datetime_to_pdvm(now):.5f}"
            before[f"sys_beschreibungen:{r['u']}"] = daten
            writes.append(("update sys_beschreibungen set daten=$1::jsonb, gilt_bis=$3, modified_at=now() where uid=$2::uuid",
                           (json.dumps(new, ensure_ascii=False), r["u"], now)))
            print(f"  sys_beschreibungen {r['u'][:8]} ({r['name']}): Testsatz beendet (gilt_bis)")

        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {len(writes)} Änderung(en)")
        if not args.apply or not writes:
            return 0
        if args.snapshot:
            Path(args.snapshot).write_text(json.dumps(before, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            print(f"Vorzustand gesichert: {args.snapshot}")
        async with system.transaction():
            for sql, params in writes:
                await system.execute(sql, *params)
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
