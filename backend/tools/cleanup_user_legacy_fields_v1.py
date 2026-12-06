"""
Entfernt veraltete Felder aus den Benutzersaetzen (`asy_benutzer`, AUTH-DB) und aus der Vorlage 666.

Entfaellt (wird nicht mehr gelesen, siehe Berechtigungskonzept, Nachtrag Benutzermaske):
- `CONFIG.THEME_DARK`, `CONFIG.THEME_LIGHT`, `SETTINGS.THEME` (Themes: Mandant und `msy_systemsteuerung`)
- `SETTINGS.MODE`, `SETTINGS.MODE_NAME` (Altrolle; Rollen stehen in `PERMISSIONS.ROLES` und `asy_rechte`)
- `PERMISSIONS.SEC_PROFILES`, `PERMISSIONS.PROFILES` (Profile liegen in `asy_rechte`)
- die Gruppe `MEINEAPPS` (Apps kommen aus den Rechten)
Leere Gruppen (z. B. `CONFIG`) entfallen. In der Vorlage 666 (reservierter Basissatz, Inhalt unter `TEMPLATES`) werden dieselben
Felder entfernt und `MANDANTEN.LIST/DEFAULT` geleert (dort standen UIDs geloeschter Test-Mandanten; neue Benutzer bekommen den
angemeldeten Mandanten). Rollen, Mandantenzuordnung und Sicherheitsangaben bleiben unveraendert.

Idempotent; Dry-Run Standard; `--snapshot` sichert den Vorzustand der geaenderten Saetze.
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\cleanup_user_legacy_fields_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\cleanup_user_legacy_fields_v1.py --apply --confirm-backup --snapshot %TEMP%\\user_legacy_snapshot.json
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

TEMPLATE_UID = "66666666-6666-6666-6666-666666666666"
BASE_UIDS = ("00000000-0000-0000-0000-000000000000", "55555555-5555-5555-5555-555555555555")
REMOVE_FIELDS = [
    ("CONFIG", "THEME_DARK"), ("CONFIG", "THEME_LIGHT"), ("SETTINGS", "THEME"), ("SETTINGS", "MODE"), ("SETTINGS", "MODE_NAME"),
    ("PERMISSIONS", "SEC_PROFILES"), ("PERMISSIONS", "PROFILES"),
]
REMOVE_GROUPS = ["MEINEAPPS"]


def clean_groups(groups: dict, *, template: bool) -> list[str]:
    """Entfernt veraltete Felder in `groups` (Gruppen -> Felder); liefert die Meldungen."""
    done = []
    for group, field in REMOVE_FIELDS:
        node = groups.get(group)
        if isinstance(node, dict) and field in node:
            del node[field]
            done.append(f"{group}.{field}")
            if not node and group != "PERMISSIONS":
                del groups[group]
    for group in REMOVE_GROUPS:
        if group in groups:
            del groups[group]
            done.append(group)
    if template:
        mandanten = groups.get("MANDANTEN")
        if isinstance(mandanten, dict) and (mandanten.get("LIST") or mandanten.get("DEFAULT")):
            mandanten["LIST"], mandanten["DEFAULT"] = [], ""
            done.append("MANDANTEN.LIST/DEFAULT geleert")
    return done


def cleaned(daten: dict, uid: str) -> tuple[dict, list[str]]:
    new = copy.deepcopy(daten)
    if uid == TEMPLATE_UID:
        return new, clean_groups(new.setdefault("TEMPLATES", {}), template=True)
    return new, clean_groups(new, template=False)


async def run(args) -> int:
    stamp = now_pdvm_str()
    auth = await connect(load_env_url(), "auth", read_only=not args.apply)
    try:
        rows = await auth.fetch("select uid::text u, name, daten from asy_benutzer")
        writes, before = [], {}
        for row in rows:
            if row["u"] in BASE_UIDS:
                continue
            daten = as_dict(json.loads(row["daten"]) if isinstance(row["daten"], str) else row["daten"])
            new, done = cleaned(daten, row["u"])
            if not done:
                continue
            new.setdefault("ROOT", {})["SELF_MODIFIED_AT"] = stamp
            before[row["u"]] = daten
            writes.append((json.dumps(new, ensure_ascii=False), row["u"]))
            print(f"  {row['name'] or row['u']}: {', '.join(done)}")
        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {len(writes)} Satz/Sätze zu bereinigen")
        if not args.apply or not writes:
            return 0
        if args.snapshot:
            Path(args.snapshot).write_text(json.dumps(before, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            print(f"Vorzustand gesichert: {args.snapshot}")
        async with auth.transaction():
            for daten, uid in writes:
                await auth.execute("update asy_benutzer set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", daten, uid)
        return 0
    finally:
        await auth.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true", help="Bestaetigt, dass ein Backup der AUTH-DB existiert")
    ap.add_argument("--snapshot", help="Pfad fuer den JSON-Snapshot des Vorzustands")
    args = ap.parse_args()
    if args.apply and not args.confirm_backup:
        raise SystemExit("--apply verlangt --confirm-backup")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
