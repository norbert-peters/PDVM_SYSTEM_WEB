"""
Setzt `right` und `level` an den Menueeintraegen, die einen Dialog oder eine View auf einer Tabelle oeffnen (Berechtigungskonzept Phase 3).

Spezifikation: docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md, Abschnitt 4.2 (Ebene E2) und 8.

- Tabelle des Eintrags: `command.params.table`, sonst `ROOT.TABLE` des Dialogs (`dialog_guid`) bzw. der View (`view_guid`).
  Platzhalter ohne Praefix (z. B. `persondaten` im JSON-Dialog) zaehlen nicht.
- Recht: das Recht, an dem die Tabelle im Katalog `sys_rechte` haengt (`TABLES`); `level` = `r` (Schreiben prueft die Tabellenstufe).
- Bereits gesetzte `right`-Angaben bleiben unveraendert (manuelle Pflege im Menue-Editor hat Vorrang).
- Tabellen ohne Zuordnung werden gemeldet; sie sind im Modus `enforce` gesperrt (E3).

Idempotent; Dry-Run Standard. Das Ausblenden wirkt erst im Modus `enforce` (`set_access_mode_v1.py`).
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\assign_menu_rights_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\assign_menu_rights_v1.py --apply --confirm-backup --snapshot <Pfad.json>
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

from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402

GROUPS = ("GRUND", "ZUSATZ", "VERTIKAL", "TEMPLATE")
RESERVED = ("00000000", "55555555", "66666666")


def item_table(item: dict, dialog_tables: dict, view_tables: dict) -> str:
    """Tabelle, die der Eintrag oeffnet (leer, wenn unbekannt oder kein Datenzugriff)."""
    command = as_dict(item.get("command"))
    params = as_dict(command.get("params"))
    table = str(params.get("table") or "").strip().lower()
    if not table and params.get("dialog_guid"):
        table = dialog_tables.get(str(params["dialog_guid"]).lower(), "")
    if not table and params.get("view_guid"):
        table = view_tables.get(str(params["view_guid"]).lower(), "")
    return table if "_" in table else ""


def assign_rights(menu: dict, table_rights: dict, dialog_tables: dict, view_tables: dict) -> tuple[dict, list[str], list[str]]:
    """(neues Menue, Beschreibung der Aenderungen, Tabellen ohne Recht)"""
    daten = copy.deepcopy(menu)
    changes: list[str] = []
    unmapped: list[str] = []
    for group in GROUPS:
        for uid, item in as_dict(daten.get(group)).items():
            if not isinstance(item, dict) or item.get("right"):
                continue
            table = item_table(item, dialog_tables, view_tables)
            if not table:
                continue
            right = table_rights.get(table)
            if not right:
                unmapped.append(table)
                continue
            item["right"], item["level"] = right, "r"
            changes.append(f"{group}/{item.get('label') or uid}: {table} -> {right}")
    return daten, changes, unmapped


async def run(args) -> int:
    system = await connect(load_env_url(), "pdvm_system", read_only=not args.apply)
    try:
        table_rights: dict[str, str] = {}
        for row in await system.fetch("select daten from sys_rechte where coalesce(historisch,0)=0"):
            daten = as_dict(row["daten"] if not isinstance(row["daten"], str) else json.loads(row["daten"]))
            root = as_dict(daten.get("ROOT"))
            for table in root.get("TABLES") or []:
                table_rights.setdefault(str(table).lower(), str(root.get("KEY")))

        def parsed(value):
            return json.loads(value) if isinstance(value, str) else value

        dialog_tables = {str(r["uid"]).lower(): str(as_dict(as_dict(parsed(r["daten"])).get("ROOT")).get("TABLE") or "").lower()
                         for r in await system.fetch("select uid, daten from sys_dialogdaten")}
        view_tables = {str(r["uid"]).lower(): str(as_dict(as_dict(parsed(r["daten"])).get("ROOT")).get("TABLE") or "").lower()
                       for r in await system.fetch("select uid, daten from sys_viewdaten")}

        writes, before, total, unmapped_all = [], {}, 0, {}
        for row in await system.fetch("select uid::text as uid, name, daten from sys_menudaten where coalesce(historisch,0)=0"):
            if str(row["uid"]).startswith(RESERVED):
                continue
            menu = as_dict(parsed(row["daten"]))
            new_menu, changes, unmapped = assign_rights(menu, table_rights, dialog_tables, view_tables)
            for table in unmapped:
                unmapped_all.setdefault(table, set()).add(row["name"])
            if not changes:
                continue
            total += len(changes)
            print(f"  Menü {row['name']} ({row['uid'][:8]}): {len(changes)} Eintrag/Einträge")
            if args.verbose:
                for line in changes:
                    print(f"    {line}")
            before[row["uid"]] = menu
            writes.append((json.dumps(new_menu, ensure_ascii=False), row["uid"]))

        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {total} Menüeinträge in {len(writes)} Menüs")
        if unmapped_all:
            print("Tabellen ohne Recht (im Modus enforce gesperrt):")
            for table, menus in sorted(unmapped_all.items()):
                print(f"  {table}  (Menüs: {', '.join(sorted(menus))})")
        if not args.apply or not writes:
            return 0
        Path(args.snapshot).write_text(json.dumps(before, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        async with system.transaction():
            for daten, uid in writes:
                await system.execute("update sys_menudaten set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", daten, uid)
        print(f"Snapshot: {args.snapshot}")
        return 0
    finally:
        await system.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true")
    ap.add_argument("--snapshot", help="Pfad fuer den Snapshot der geaenderten Menues (ausserhalb des Repositorys)")
    ap.add_argument("--verbose", action="store_true", help="jeden Eintrag ausgeben")
    args = ap.parse_args()
    if args.apply and not (args.confirm_backup and args.snapshot):
        raise SystemExit("--apply verlangt --confirm-backup und --snapshot")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
