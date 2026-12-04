"""
Migration `MEINEAPPS` -> Anwendungskatalog und Mandantenfreigabe (Berechtigungskonzept Phase 2).

Spezifikation: docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md (Abschnitte 3 und 8).

- Legt die Tabelle `sys_anwendungen` an (falls noetig) und je Anwendung einen Satz mit dem Menue, das die Benutzer heute in
  `MEINEAPPS.<APP>.MENU` haben (haeufigster Wert), sowie den Satz `start` mit dem Standard-Startmenue (`MEINEAPPS.START.MENU`).
- Setzt `asy_mandanten.CONFIG.APPS` (`{schluessel: true}`) bei Mandanten, die den Schluessel noch nicht fuehren.
- Mit `--drop-meineapps` wird `MEINEAPPS` aus den Benutzersaetzen entfernt. Der Code liest es nicht mehr; erst nach der
  Pruefung im Betrieb ausfuehren (Snapshot der geaenderten Benutzer ist Pflicht).

Aufruf aus backend/ (Dry-Run Standard):
  ..\\.venv\\Scripts\\python.exe tools\\migrate_apps_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\migrate_apps_v1.py --apply --confirm-backup --snapshot <Pfad.json> [--drop-meineapps]
Danach fuer die Basissaetze: `seed_base_records.py --db pdvm_system --apply --confirm-backup`.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core import access_records as ar  # noqa: E402
from app.core.mandant_db_maintenance import MandantDatabaseMaintenance  # noqa: E402
from app.core.mandant_tombstone import is_deleted_mandant_row  # noqa: E402
from app.core.pdvm_datetime import now_pdvm_str  # noqa: E402
from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402

RESERVED_UIDS = {"00000000-0000-0000-0000-000000000000", "55555555-5555-5555-5555-555555555555", "66666666-6666-6666-6666-666666666666"}
LABELS = {  # Schluessel -> (DE, EN, Reihenfolge)
    "administration": ("Administration", "Administration", 10),
    "benutzerdaten": ("Benutzerdaten", "User data", 20),
    "testbereich": ("Testbereich", "Test area", 30),
    "personalwesen": ("Personalwesen", "Human resources", 40),
    "finanzwesen": ("Finanzwesen", "Finance", 50),
}


def collect_menus(users_daten: list[dict]) -> dict[str, str]:
    """Schluessel (klein) -> haeufigster nicht leerer Menue-GUID aus `MEINEAPPS`; `start` fuer `START`."""
    votes: dict[str, Counter] = {}
    for daten in users_daten:
        for name, cfg in as_dict(daten.get("MEINEAPPS")).items():
            menu = str(as_dict(cfg).get("MENU") or "").strip().lower()
            if menu:
                votes.setdefault(str(name).strip().lower(), Counter())[menu] += 1
    return {key: counter.most_common(1)[0][0] for key, counter in votes.items()}


def application_records(menus: dict[str, str], stamp: str) -> list[tuple[str, str, dict]]:
    out = []
    if menus.get("start"):
        out.append(("start", "start", ar.build_application("start", "start", menus["start"], {"DE-DE": "Startmenü", "EN-US": "Start menu"}, stamp, stamp, sort=0)))
    for key, menu in sorted(menus.items()):
        if key == "start":
            continue
        de, en, sort = LABELS.get(key, (key.capitalize(), key.capitalize(), 100))
        out.append((key, key, ar.build_application(key, "app", menu, {"DE-DE": de, "EN-US": en}, stamp, stamp, sort=sort)))
    return [(ar.application_uid(k), name, d) for k, name, d in out]


def apps_config(config: dict, keys: list[str]) -> dict | None:
    """`CONFIG.APPS` ergaenzen (vorhandene Werte bleiben); None = nichts zu tun."""
    current = as_dict(config.get("APPS"))
    missing = [k for k in keys if k not in current and k.upper() not in current]
    if not missing:
        return None
    return {**current, **{k: True for k in missing}}


async def run(args) -> int:
    stamp = now_pdvm_str()
    host = load_env_url()
    system = await connect(host, "pdvm_system", read_only=not args.apply)
    auth = await connect(host, "auth", read_only=not args.apply)
    try:
        users = [dict(r) for r in await auth.fetch("select uid::text as uid, name, daten from asy_benutzer where coalesce(historisch,0)=0")]
        users = [u for u in users if u["uid"] not in RESERVED_UIDS]
        menus = collect_menus([as_dict(u["daten"]) for u in users])
        records = application_records(menus, stamp)
        app_keys = sorted(k for k in menus if k != "start")
        print(f"{'APPLY' if args.apply else 'Dry-Run'}: Menues aus MEINEAPPS: " + ", ".join(f"{k}={v[:8]}" for k, v in sorted(menus.items())))

        has_table = bool(await system.fetchval("select to_regclass('public.' || $1) is not null", ar.APPLICATIONS_TABLE))
        existing = {r["uid"] for r in await system.fetch(f"select uid::text as uid from {ar.APPLICATIONS_TABLE}")} if has_table else set()
        inserts = [(uid, name, json.dumps(d, ensure_ascii=False)) for uid, name, d in records if uid not in existing]
        print(f"  {ar.APPLICATIONS_TABLE}: {'vorhanden' if has_table else 'wird angelegt'}, neu {len(inserts)}, vorhanden {len(records) - len(inserts)}")

        mandant_updates = []
        for r in await auth.fetch("select uid::text as uid, name, daten, gilt_bis, created_at from asy_mandanten where coalesce(historisch,0)=0"):
            row = dict(r)
            daten = as_dict(row["daten"])
            if row["uid"] in RESERVED_UIDS or is_deleted_mandant_row(row) or not str(as_dict(daten.get("MANDANT")).get("DATABASE") or "").strip():
                continue
            new_apps = apps_config(as_dict(daten.get("CONFIG")), app_keys)
            if new_apps is not None:
                mandant_updates.append((row["uid"], row["name"], daten, new_apps))
        print(f"  CONFIG.APPS zu ergaenzen bei {len(mandant_updates)} Mandanten")

        drops = [u for u in users if "MEINEAPPS" in as_dict(u["daten"])] if args.drop_meineapps else []
        if args.drop_meineapps:
            print(f"  MEINEAPPS entfernen bei {len(drops)} Benutzern")
        if not args.apply:
            return 0

        snapshot: dict[str, Any] = {"users": {}, "mandants": {}}
        async with system.transaction():
            if not has_table:
                await MandantDatabaseMaintenance(None, "", {})._create_pdvm_table(system, ar.APPLICATIONS_TABLE)
            if inserts:
                await system.executemany(
                    f"insert into {ar.APPLICATIONS_TABLE} (uid, name, daten, historisch, link_uid) values ($1::uuid, $2, $3::jsonb, 0, $1::uuid)", inserts)
        async with auth.transaction():
            for uid, _, daten, new_apps in mandant_updates:
                snapshot["mandants"][uid] = copy.deepcopy(daten)
                new = copy.deepcopy(daten)
                new.setdefault("CONFIG", {})["APPS"] = new_apps
                await auth.execute("update asy_mandanten set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", json.dumps(new, ensure_ascii=False), uid)
            for u in drops:
                daten = as_dict(u["daten"])
                snapshot["users"][u["uid"]] = copy.deepcopy(daten)
                new = {k: v for k, v in daten.items() if k != "MEINEAPPS"}
                await auth.execute("update asy_benutzer set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", json.dumps(new, ensure_ascii=False), u["uid"])
        Path(args.snapshot).write_text(json.dumps(snapshot, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"Snapshot: {args.snapshot}")
        return 0
    finally:
        await system.close()
        await auth.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true")
    ap.add_argument("--snapshot", help="Pfad fuer den Snapshot der geaenderten Mandanten/Benutzer (ausserhalb des Repositorys)")
    ap.add_argument("--drop-meineapps", action="store_true", help="MEINEAPPS aus den Benutzersaetzen entfernen")
    args = ap.parse_args()
    if args.apply and not (args.confirm_backup and args.snapshot):
        raise SystemExit("--apply verlangt --confirm-backup und --snapshot")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
