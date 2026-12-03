"""
Weist den Menueeintraegen, die eine Anwendung oeffnen (`open_app_menu`), das App-Icon zu (`icon: app:<schluessel>`).

Spezifikation: docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 13 (Phase 5).

Der Schluessel des App-Icons ist der Anwendungsname (`params.app_name`) in Kleinbuchstaben. Es werden nur Eintraege ohne eigenes
Icon gesetzt, und nur, wenn in `sys_icons` ein aktives App-Icon mit diesem Schluessel existiert. Idempotent.
Aufruf aus backend/ (Dry-Run Standard):
  ..\\.venv\\Scripts\\python.exe tools\\seed_menu_app_icons_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\seed_menu_app_icons_v1.py --apply --confirm-backup --snapshot <Pfad.json>
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sys
from pathlib import Path
from typing import Any, Iterable

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core.pdvm_datetime import now_pdvm_str  # noqa: E402
from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402

MENU_GROUPS = ("GRUND", "ZUSATZ", "VERTIKAL")
RESERVED_UIDS = {"00000000-0000-0000-0000-000000000000", "55555555-5555-5555-5555-555555555555", "66666666-6666-6666-6666-666666666666"}


def assign_app_icons(daten: dict, app_keys: Iterable[str]) -> list[str]:
    """Setzt `icon: app:<schluessel>` an Eintraegen, die eine Anwendung oeffnen und noch kein Icon haben; liefert die Bezeichnungen."""
    known = set(app_keys)
    changed: list[str] = []
    for group in MENU_GROUPS:
        items = daten.get(group)
        if not isinstance(items, dict):
            continue
        for item in items.values():
            command = item.get("command") if isinstance(item, dict) else None
            if not isinstance(command, dict) or command.get("handler") != "open_app_menu":
                continue
            app_name = str(as_dict(command.get("params")).get("app_name") or "").strip().lower()
            if app_name in known and not item.get("icon"):
                item["icon"] = f"app:{app_name}"
                changed.append(str(item.get("label") or app_name))
    return changed


async def run(args) -> int:
    stamp = now_pdvm_str()
    system = await connect(load_env_url(), "pdvm_system", read_only=not args.apply)
    try:
        app_keys = [r["k"] for r in await system.fetch(
            "select daten->'ROOT'->>'KEY' as k from sys_icons where historisch = 0 and daten->'ROOT'->>'KIND' = 'app' "
            "and coalesce(daten->'ROOT'->>'ACTIVE', 'true') <> 'false'")]
        writes: list[tuple[str, tuple]] = []
        before: dict[str, Any] = {}
        for row in await system.fetch("select uid::text as uid, name, daten from sys_menudaten where historisch = 0"):
            if row["uid"] in RESERVED_UIDS:
                continue
            daten = as_dict(row["daten"])
            original = copy.deepcopy(daten)
            changed = assign_app_icons(daten, app_keys)
            if not changed:
                continue
            before[row["uid"]] = original
            daten.setdefault("ROOT", {})["SELF_MODIFIED_AT"] = stamp
            writes.append(("update sys_menudaten set daten=$1::jsonb, modified_at=now() where uid=$2::uuid",
                           (json.dumps(daten, ensure_ascii=False), row["uid"])))
            print(f"  {row['name']}: {', '.join(changed)}")
        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {len(writes)} Menüsatz/-sätze")
        if not args.apply or not writes:
            return 0
        Path(args.snapshot).write_text(json.dumps(before, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        async with system.transaction():
            for sql, params in writes:
                await system.execute(sql, *params)
        print(f"Snapshot: {args.snapshot}")
        return 0
    finally:
        await system.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true")
    ap.add_argument("--snapshot", help="Pfad fuer den Snapshot der geaenderten Saetze (ausserhalb des Repositorys)")
    args = ap.parse_args()
    if args.apply and not (args.confirm_backup and args.snapshot):
        raise SystemExit("--apply verlangt --confirm-backup und --snapshot")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
