"""
Basissaetze 555/666 von `msy_security` (Zugriffsprofile des Mandanten) fuer die Neuanlage im Dialog (Berechtigungskonzept Phase 5, Regel 1.13).

Das Profil „Neuer Satz“ im Dialog `Zugriffsprofile` legt einen Satz aus den Basissaetzen an:
- 555 traegt die ROOT-Vorgaben (Art `PROFILE`, aktiv, Herkunft `mandant`) und die leeren Gruppen `DE-DE`/`EN-US` (Bezeichnung),
- 666.TEMPLATES traegt die gleichnamigen Vorlagen.
Die Gruppe `GRANTS` entsteht beim Speichern (`access_guard._complete_profile_shell`); der eingegebene Name wird der Schluessel.

Der Standard-Seeder legt dort nur leere Platzhalter an (`TEMPLATES: {}`). Idempotent; Dry-Run Standard. Ohne `--db` werden alle Datenbanken
mit der Tabelle `msy_security` bearbeitet.
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\seed_security_base_v1.py [--db mandant]
  ..\\.venv\\Scripts\\python.exe tools\\seed_security_base_v1.py --apply --confirm-backup --snapshot <Pfad.json> [--db mandant]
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

from app.core.access_records import PROFILE_TABLE  # noqa: E402
from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402

U555, U666 = "55555555-5555-5555-5555-555555555555", "66666666-6666-6666-6666-666666666666"
ROOT_DEFAULTS = {"KEY": "", "KIND": "PROFILE", "ACTIVE": True, "SOURCE": "mandant", "SOURCE_TEMPLATE": ""}
LANGUAGE_TEMPLATE = {"LABEL": "", "STATUS": "", "VERSION": "", "APPROVED_BY": "", "APPROVED_AT": ""}
GROUP_TEMPLATES = {"DE-DE": LANGUAGE_TEMPLATE, "EN-US": LANGUAGE_TEMPLATE}


def needs_templates(d555: dict, d666: dict) -> bool:
    templates = as_dict(d666.get("TEMPLATES"))
    return ("TEMPLATES" in d555 or any(k not in as_dict(d555.get("ROOT")) for k in ROOT_DEFAULTS)
            or any(g not in d555 for g in GROUP_TEMPLATES) or any(g not in templates for g in GROUP_TEMPLATES))


def build_templates(d555: dict, d666: dict) -> tuple[dict, dict]:
    """555 mit ROOT-Vorgaben und leeren Gruppen, 666.TEMPLATES mit den Vorlagen (TABLE_INFO bleibt); der Platzhalter `TEMPLATES: {}` entfaellt."""
    new555 = copy.deepcopy(d555)
    new555.pop("TEMPLATES", None)
    root = new555.setdefault("ROOT", {})
    for key, value in ROOT_DEFAULTS.items():
        root.setdefault(key, value)
    for group in GROUP_TEMPLATES:
        new555.setdefault(group, {})
    new666 = copy.deepcopy(d666)
    templates = new666.setdefault("TEMPLATES", {})
    for group, template in GROUP_TEMPLATES.items():
        templates.setdefault(group, copy.deepcopy(template))
    return new555, new666


async def databases(url, wanted: list[str]) -> list[str]:
    if wanted:
        return wanted
    admin = await connect(url, "postgres", True)
    try:
        names = [r[0] for r in await admin.fetch("select datname from pg_database where not datistemplate and datname not in ('postgres', 'pdvm_system', 'auth')")]
    finally:
        await admin.close()
    out = []
    for name in names:
        conn = await connect(url, name, True)
        try:
            if await conn.fetchval("select to_regclass('public.' || $1) is not null", PROFILE_TABLE):
                out.append(name)
        finally:
            await conn.close()
    return out


async def run(args) -> int:
    url = load_env_url()
    before: dict = {}
    for db in await databases(url, args.db):
        conn = await connect(url, db, read_only=not args.apply)
        try:
            rows = {u: as_dict(json.loads(d) if isinstance(d, str) else d) for u, d in
                    ((r["u"], r["daten"]) for r in await conn.fetch(f"select uid::text u, daten from {PROFILE_TABLE} where uid in ($1::uuid, $2::uuid)", U555, U666))}
            if U555 not in rows or U666 not in rows:
                print(f"  {db}: Basissätze 555/666 fehlen (zuerst seed_base_records.py)")
                continue
            if not needs_templates(rows[U555], rows[U666]):
                print(f"  {db}: bereits vorhanden")
                continue
            print(f"  {db}: Basissätze 555/666 von {PROFILE_TABLE} {'werden gesetzt' if args.apply else 'zu setzen'}")
            if not args.apply:
                continue
            before[db] = {U555: rows[U555], U666: rows[U666]}
            new555, new666 = build_templates(rows[U555], rows[U666])
            async with conn.transaction():
                for uid, daten in ((U555, new555), (U666, new666)):
                    await conn.execute(f"update {PROFILE_TABLE} set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", json.dumps(daten, ensure_ascii=False), uid)
        finally:
            await conn.close()
    if args.apply and before:
        Path(args.snapshot).write_text(json.dumps(before, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"Snapshot: {args.snapshot}")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", action="append", default=[], help="Datenbank (mehrfach); Standard: alle mit msy_security")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true")
    ap.add_argument("--snapshot", help="Pfad fuer den Snapshot der Vorher-Staende (ausserhalb des Repositorys)")
    args = ap.parse_args()
    if args.apply and not (args.confirm_backup and args.snapshot):
        raise SystemExit("--apply verlangt --confirm-backup und --snapshot")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
