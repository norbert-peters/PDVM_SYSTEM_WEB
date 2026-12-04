"""
Migration auf das Berechtigungskonzept (Phase 1, Schritte 1-4 aus Abschnitt 7 des Konzepts).

Spezifikation: docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md. Voraussetzung: `seed_access_v1.py --apply` (Katalog und Tabellen).

Je Benutzer und Mandant (aus `MANDANTEN.LIST`, Mandant vorhanden und nicht geloescht) entsteht ein Satz `asy_rechte`:

- `ACCESS.ROLES`: Rollen des Benutzers mit Geltungsbereich `mandant` im Rollenkatalog (`admin`, `user`; Altschreibweise
  `man_admin` -> `admin`).
- `ACCESS.PROFILES`: ein Profil `Migration Apps: ...` je Mandant mit den Rechten `app.<schluessel>` der Anwendungen, die der
  Benutzer heute ueber `MEINEAPPS.<APP>.MENU` zugelassen hat (gleiche Mengen teilen sich ein Profil, Ablage in `msy_security`).
- `PERMISSIONS.ROLES` behaelt nur die Systemrollen (und unbekannte Rollen) - nur mit `--strip-roles`.
- `asy_mandanten.CONFIG.ACCESS_MODE = audit`, falls nicht gesetzt.

`MEINEAPPS` und `SETTINGS.MODE` bleiben unveraendert (Phase 2). Vor dem Schreiben prueft das Werkzeug die **Paritaet**: die
wirksamen Rollen je Benutzer und Mandant muessen vorher und nachher gleich sein; sonst wird nichts geschrieben.
Abweichungen der alten Nebenquelle `SETTINGS.MODE` werden nur gemeldet.

Aufruf aus backend/ (Dry-Run Standard):
  ..\\.venv\\Scripts\\python.exe tools\\migrate_access_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\migrate_access_v1.py --apply --confirm-backup --snapshot <Pfad.json> [--strip-roles]
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core import access_records as ar  # noqa: E402
from app.core import access_service as svc  # noqa: E402
from app.core.mandant_tombstone import is_deleted_mandant_row  # noqa: E402
from app.core.pdvm_datetime import now_pdvm_str  # noqa: E402
from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402

RESERVED_UIDS = {"00000000-0000-0000-0000-000000000000", "55555555-5555-5555-5555-555555555555", "66666666-6666-6666-6666-666666666666"}


def apps_of(user_daten: dict) -> list[str]:
    """Rechteschluessel der Anwendungen, die der Benutzer ueber `MEINEAPPS.<APP>.MENU` zugelassen hat (ohne START)."""
    out = []
    for name, cfg in as_dict(user_daten.get("MEINEAPPS")).items():
        if str(name).strip().upper() != "START" and str(as_dict(cfg).get("MENU") or "").strip():
            out.append(f"app.{str(name).strip().lower()}")
    return sorted(out)


def profile_key(app_rights: list[str]) -> str:
    return "migration-apps-" + "-".join(r.split(".", 1)[1] for r in app_rights)


def plan_user(user_uid: str, user_daten: dict, mandants: list[str], catalog: svc.Catalog, stamp: str, user_name: str = "") -> dict[str, Any]:
    """Plan fuer einen Benutzer (reine Funktion): neue Rechtesaetze, Profile, neue Systemrollen und Paritaetspruefung."""
    old_roles = svc.parse_roles(as_dict(user_daten.get("PERMISSIONS")).get("ROLES"))
    mandant_roles = [r for r in old_roles if catalog.scope_of(r) == "mandant"]
    remaining = [r for r in old_roles if catalog.scope_of(r) != "mandant"]
    app_rights = apps_of(user_daten)
    notes: list[str] = []

    mode = str(as_dict(user_daten.get("SETTINGS")).get("MODE") or "").strip().lower()
    if mode and svc.ROLE_ALIASES.get(mode, mode) not in old_roles and mode in {"admin", "superadmin", "develop", "developer"}:
        notes.append(f"SETTINGS.MODE '{mode}' ohne entsprechende Rolle (zaehlt seit Phase 0 nicht mehr)")
    unknown = [r for r in old_roles if r not in catalog.roles]
    if unknown:
        notes.append(f"Rollen nicht im Katalog (bleiben in PERMISSIONS.ROLES): {unknown}")

    rows, profiles = [], []
    for mandant in mandants:
        profile_uids = []
        if app_rights:
            key = profile_key(app_rights)
            profile_uids.append(ar.profile_uid(mandant, key))
            profiles.append({"mandant": mandant, "key": key, "rights": app_rights})
        rows.append(ar.build_user_rights(user_uid, mandant, user_name or user_uid, mandant_roles, profile_uids, stamp))

    # Paritaet: wirksame Rollen vorher (Legacy) = nachher (asy_rechte + verbleibende Systemrollen)
    parity_ok = True
    for row, mandant in zip(rows, mandants):
        before = svc.compose(user=user_uid, mandant=mandant, legacy_roles=old_roles, rights_row=None, profiles=[], catalog=catalog).roles
        after = svc.compose(user=user_uid, mandant=mandant, legacy_roles=remaining, rights_row=row, profiles=[], catalog=catalog).roles
        if before != after:
            parity_ok = False
            notes.append(f"Paritaet verletzt fuer Mandant {mandant}: {sorted(before)} != {sorted(after)}")
    return {"rows": rows, "profiles": profiles, "remaining_roles": remaining, "mandants": mandants, "notes": notes, "parity_ok": parity_ok}


async def load_catalog_from(conn) -> svc.Catalog:
    roles, rights = {}, {}
    for r in await conn.fetch(f"select daten from {ar.ROLES_TABLE} where coalesce(historisch,0)=0"):
        d = as_dict(r["daten"]); root = as_dict(d.get("ROOT"))
        roles[str(root.get("KEY"))] = {"scope": root.get("SCOPE"), "implies": svc.parse_roles(root.get("IMPLIES")),
                                       "delegable_by": svc.parse_roles(root.get("DELEGABLE_BY")), "rights": as_dict(d.get("RIGHTS"))}
    for r in await conn.fetch(f"select daten from {ar.RIGHTS_TABLE} where coalesce(historisch,0)=0"):
        root = as_dict(as_dict(r["daten"]).get("ROOT"))
        rights[str(root.get("KEY"))] = {"kind": root.get("KIND"), "tables": list(root.get("TABLES") or [])}
    return svc.Catalog(roles, rights)


def profile_record(mandant: str, key: str, rights: list[str], stamp: str) -> dict:
    labels = {"DE-DE": "Migration: Anwendungen " + ", ".join(r.split(".", 1)[1] for r in rights),
              "EN-US": "Migration: applications " + ", ".join(r.split(".", 1)[1] for r in rights)}
    template = ar.build_profile_template(key, [{"RIGHT": r, "LEVEL": "r"} for r in rights], labels, stamp, stamp)
    daten = ar.build_mandant_profile(mandant, template, stamp)
    daten["ROOT"]["SOURCE"] = "migration"
    daten["ROOT"].pop("SOURCE_TEMPLATE", None)
    return daten


async def run(args) -> int:
    stamp = now_pdvm_str()
    host = load_env_url()
    system = await connect(host, "pdvm_system", read_only=True)
    auth = await connect(host, "auth", read_only=not args.apply)
    try:
        if not await system.fetchval("select to_regclass('public.' || $1) is not null", ar.ROLES_TABLE) or \
                not await auth.fetchval("select to_regclass('public.' || $1) is not null", ar.USER_RIGHTS_TABLE):
            raise SystemExit("Katalog fehlt: zuerst seed_access_v1.py --apply ausfuehren")
        catalog = await load_catalog_from(system)

        mandants: dict[str, dict] = {}
        for r in await auth.fetch("select uid::text as uid, name, daten, gilt_bis, created_at from asy_mandanten where coalesce(historisch,0)=0"):
            row = dict(r)
            daten = as_dict(row["daten"])
            if is_deleted_mandant_row(row) or not str(as_dict(daten.get("MANDANT")).get("DATABASE") or "").strip():
                continue
            mandants[row["uid"]] = {"name": row["name"], "database": daten["MANDANT"]["DATABASE"], "daten": daten}

        users = [dict(r) for r in await auth.fetch("select uid::text as uid, name, daten from asy_benutzer where coalesce(historisch,0)=0")]
        plans, problems = {}, 0
        for u in users:
            if u["uid"] in RESERVED_UIDS:
                continue
            daten = as_dict(u["daten"])
            lst = [str(m).lower() for m in (as_dict(daten.get("MANDANTEN")).get("LIST") or [])]
            usable = [m for m in lst if m in mandants]
            if not usable:
                print(f"  {u['name']}: keine gueltigen Mandanten, uebersprungen")
                continue
            plan = plan_user(u["uid"], daten, usable, catalog, stamp, u["name"])
            plans[u["uid"]] = (u, plan)
            problems += 0 if plan["parity_ok"] else 1
            print(f"  {u['name']}: Mandanten {len(usable)}, Mandantenrollen {plan['rows'][0]['ACCESS']['ROLES']}, "
                  f"Systemrollen {plan['remaining_roles']}, Apps {apps_of(daten)}")
            for note in plan["notes"]:
                print(f"      Hinweis: {note}")

        existing_rights = {r["uid"] for r in await auth.fetch("select uid::text as uid from asy_rechte")}
        new_rows = [(r["ROOT"]["SELF_GUID"], r["ROOT"]["SELF_NAME"], r) for _, (_, p) in plans.items() for r in p["rows"]
                    if r["ROOT"]["SELF_GUID"] not in existing_rights]
        needs_mode = [(uid, m) for uid, m in mandants.items() if not as_dict(m["daten"].get("CONFIG")).get("ACCESS_MODE")]
        print(f"{'APPLY' if args.apply else 'Dry-Run'}: Rechtesaetze neu {len(new_rows)}, vorhanden {sum(len(p['rows']) for _, p in plans.values()) - len(new_rows)}, "
              f"ACCESS_MODE zu setzen bei {len(needs_mode)} Mandanten, Paritaetsfehler {problems}"
              + (", PERMISSIONS.ROLES bereinigen" if args.strip_roles else ""))
        if problems:
            print("Abbruch: Paritaet nicht erfuellt, es wird nichts geschrieben.")
            return 1
        if not args.apply:
            return 0

        snapshot: dict[str, Any] = {"users": {}, "mandants": {}}
        async with auth.transaction():
            for uid, name, daten in new_rows:
                await auth.execute(
                    "insert into asy_rechte (uid, name, daten, historisch, link_uid) values ($1::uuid, $2, $3::jsonb, 0, $1::uuid)",
                    uid, name, json.dumps(daten, ensure_ascii=False))
            for uid, m in needs_mode:
                snapshot["mandants"][uid] = copy.deepcopy(m["daten"])
                new = copy.deepcopy(m["daten"])
                new.setdefault("CONFIG", {})["ACCESS_MODE"] = ar.DEFAULT_ACCESS_MODE
                await auth.execute("update asy_mandanten set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", json.dumps(new, ensure_ascii=False), uid)
            if args.strip_roles:
                for uid, (u, plan) in plans.items():
                    daten = as_dict(u["daten"])
                    current = svc.parse_roles(as_dict(daten.get("PERMISSIONS")).get("ROLES"))
                    if current != plan["remaining_roles"]:
                        snapshot["users"][uid] = copy.deepcopy(daten)
                        new = copy.deepcopy(daten)
                        new.setdefault("PERMISSIONS", {})["ROLES"] = plan["remaining_roles"]
                        await auth.execute("update asy_benutzer set daten=$1::jsonb, modified_at=now() where uid=$2::uuid", json.dumps(new, ensure_ascii=False), uid)

        # Profile je Mandanten-Datenbank
        wanted: dict[str, dict[str, list[str]]] = {}
        for _, (_, plan) in plans.items():
            for p in plan["profiles"]:
                wanted.setdefault(p["mandant"], {})[p["key"]] = p["rights"]
        for mandant, profiles in wanted.items():
            conn = await connect(host, mandants[mandant]["database"], read_only=False)
            try:
                if not await conn.fetchval("select to_regclass('public.msy_security') is not null"):
                    print(f"  Mandant {mandants[mandant]['name']}: msy_security fehlt, Profile bei der naechsten Anmeldung/Wartung")
                    continue
                for key, rights in profiles.items():
                    uid = ar.profile_uid(mandant, key)
                    if await conn.fetchval("select 1 from msy_security where uid=$1::uuid", uid):
                        continue
                    await conn.execute(
                        "insert into msy_security (uid, name, daten, historisch, link_uid) values ($1::uuid, $2, $3::jsonb, 0, $1::uuid)",
                        uid, key, json.dumps(profile_record(mandant, key, rights, stamp), ensure_ascii=False))
            finally:
                await conn.close()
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
    ap.add_argument("--snapshot", help="Pfad fuer den Snapshot der geaenderten Benutzer/Mandanten (ausserhalb des Repositorys)")
    ap.add_argument("--strip-roles", action="store_true", help="Mandantenrollen aus PERMISSIONS.ROLES entfernen (nach der Paritaetspruefung)")
    args = ap.parse_args()
    if args.apply and not (args.confirm_backup and args.snapshot):
        raise SystemExit("--apply verlangt --confirm-backup und --snapshot")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
