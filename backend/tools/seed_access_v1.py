"""
Legt die Kataloge des Berechtigungskonzepts an (Phase 1): Tabellen und Seed-Saetze.

Spezifikation: docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md, Abschnitte 3 und 8.

- pdvm_system: `sys_rollen`, `sys_rechte`, `sys_dimensionen`, `sys_zugriffsprofile` (Tabellen und Saetze)
- auth: Tabelle `asy_rechte` (Saetze entstehen mit `migrate_access_v1.py`)

Die Zuordnung Tabelle -> Recht (`RIGHTS`) ist der Vorschlag der Pruefung P1-A; durchgesetzt wird sie ab Phase 3 je Mandant ueber
`CONFIG.ACCESS_MODE` (`audit` protokolliert, `enforce` sperrt). Idempotent; Dry-Run Standard, `--refresh` aktualisiert Inhalte bereits angelegter Seed-Saetze.
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\seed_access_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\seed_access_v1.py --apply --confirm-backup
Danach fuer die Basissaetze 000/555/666: `seed_base_records.py --db pdvm_system --apply --confirm-backup` (und `--db auth`).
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

from app.core import access_records as ar  # noqa: E402
from app.core.mandant_db_maintenance import MandantDatabaseMaintenance  # noqa: E402
from app.core.pdvm_datetime import now_pdvm_str  # noqa: E402
from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402

DE_EN = lambda de, en: {"DE-DE": de, "EN-US": en}  # noqa: E731

ROLES = [
    # key, scope, labels, delegable_by, rights
    ("superadmin", "system", DE_EN("Superadministrator", "Super administrator"), ["superadmin"], {}),
    ("develop", "system", DE_EN("Entwickler", "Developer"), ["superadmin"], {"system.tabellen": "w"}),
    ("overlay", "system", DE_EN("Design des Mandanten", "Tenant design"), ["superadmin"], {"design.mandant": "w"}),
    ("vorlagen", "system", DE_EN("Systemvorlagen", "System templates"), ["superadmin"], {"vorlagen.system": "w", "vorlagen.mandant": "w"}),
    ("delmand", "system", DE_EN("Mandanten löschen", "Delete tenants"), ["superadmin"], {"mandant.loeschen": "w"}),
    ("sys_hilfe", "system", DE_EN("Hilfe des Systems", "System help"), ["superadmin"], {"hilfe.system": "w"}),
    ("man_hilfe", "mandant", DE_EN("Hilfe des Mandanten", "Tenant help"), ["admin", "superadmin"], {"hilfe.mandant": "w"}),
    ("admin", "mandant", DE_EN("Administrator", "Administrator"), ["admin", "superadmin"],
     {"admin.benutzer": "w", "admin.profile": "w", "vorlagen.mandant": "w"}),
    ("user", "mandant", DE_EN("Benutzer", "User"), ["admin", "superadmin"], {}),
]

SYSTEM_TABLES = [
    "sys_dropdowndaten", "sys_menudaten", "sys_dialogdaten", "sys_viewdaten", "sys_framedaten", "sys_layout",
    "sys_systemdaten", "sys_control_dict", "sys_feld_aenderungshistorie", "sys_rechte", "sys_rollen", "sys_dimensionen",
    "sys_zugriffsprofile", "sys_anwendungen", "asy_systemdaten", "asy_feld_aenderungshistorie",
    # Phase 3 (Pruefung der Dialog-/View-Tabellen): Entwicklungs-, Release- und Importtabellen des Systems
    "sys_ext_table", "sys_change_log", "sys_release_log", "sys_release_state",
    "dev_release", "dev_release_item", "dev_workflow_draft", "dev_workflow_draft_item",
]

RIGHTS = [
    # key, kind, tables, labels
    ("app.administration", "app", [], DE_EN("Anwendung Administration", "Administration application")),
    ("app.benutzerdaten", "app", [], DE_EN("Anwendung Benutzerdaten", "User data application")),
    ("app.testbereich", "app", [], DE_EN("Anwendung Testbereich", "Test area application")),
    ("app.personalwesen", "app", [], DE_EN("Anwendung Personalwesen", "Human resources application")),
    ("app.finanzwesen", "app", [], DE_EN("Anwendung Finanzwesen", "Finance application")),
    ("admin.benutzer", "funktion", ["asy_benutzer", "asy_rechte"], DE_EN("Benutzer und Rechte des Mandanten", "Users and rights of the tenant")),
    ("admin.profile", "funktion", ["msy_security"], DE_EN("Zugriffsprofile des Mandanten", "Access profiles of the tenant")),
    ("system.tabellen", "funktion", SYSTEM_TABLES, DE_EN("Systemtabellen", "System tables")),
    ("design.mandant", "funktion", ["msy_layout"], DE_EN("Design des Mandanten", "Tenant design")),
    ("vorlagen.system", "funktion", ["sys_textvorlagen"], DE_EN("Systemvorlagen (Texte)", "System templates (texts)")),
    ("vorlagen.mandant", "funktion", ["msy_textvorlagen"], DE_EN("Vorlagen des Mandanten (Texte)", "Tenant templates (texts)")),
    ("hilfe.system", "funktion", ["sys_beschreibungen", "sys_tooltipdaten"], DE_EN("Hilfe und Tooltips des Systems", "System help and tooltips")),
    ("hilfe.mandant", "funktion", ["msy_beschreibungen", "msy_tooltipdaten"], DE_EN("Hilfe und Tooltips des Mandanten", "Tenant help and tooltips")),
    ("icons.pflege", "funktion", ["sys_icons"], DE_EN("Icons pflegen", "Maintain icons")),
    ("mandant.verwalten", "funktion",
     ["asy_mandanten", "asy_credentials", "msy_systemdaten", "msy_anwendungsdaten", "msy_ext_table", "msy_error_log",
      "msy_error_acknowledgments", "msy_feld_aenderungshistorie", "msy_systemsteuerung"], DE_EN("Mandanten verwalten", "Manage tenants")),
    ("mandant.loeschen", "funktion", [], DE_EN("Mandanten löschen", "Delete tenants")),
    ("personal.stamm", "daten", ["tst_persondaten"], DE_EN("Personalstammdaten", "Personnel master data")),
    ("personal.stamm.versetzen", "funktion", [], DE_EN("Personen versetzen (Abteilung ändern)", "Transfer persons (change department)")),
    ("personal.finanzen", "daten", ["tst_finanzdaten"], DE_EN("Finanzdaten der Personen", "Financial data of persons")),
]

DIMENSIONS = [
    ("ABTEILUNG", DE_EN("Abteilung", "Department"), {
        "tst_persondaten": {"PATH": "ORGDATEN.ABTEILUNG"},
        "tst_finanzdaten": {"INHERIT_FROM": "tst_persondaten", "VIA_PATH": "FINANZDATEN.FINANZDATEN-FINANZDATEN"},
    }),
]

PROFILE_TEMPLATES = [
    ("standard-admin", DE_EN("Standard: Administrator", "Standard: administrator"), [
        {"RIGHT": "admin.benutzer", "LEVEL": "w"}, {"RIGHT": "admin.profile", "LEVEL": "w"},
        {"RIGHT": "app.administration", "LEVEL": "r"}, {"RIGHT": "app.benutzerdaten", "LEVEL": "r"},
    ]),
    ("standard-benutzer", DE_EN("Standard: Benutzer", "Standard: user"), [{"RIGHT": "app.benutzerdaten", "LEVEL": "r"}]),
]


def build_records(stamp: str) -> dict[str, list[tuple[str, str, dict]]]:
    """Tabelle -> [(uid, name, daten)]"""
    out: dict[str, list[tuple[str, str, dict]]] = {t: [] for t in (ar.ROLES_TABLE, ar.RIGHTS_TABLE, ar.DIMENSIONS_TABLE, ar.PROFILE_TEMPLATE_TABLE)}
    for key, scope, labels, delegable, rights in ROLES:
        out[ar.ROLES_TABLE].append((ar.role_uid(key), key, ar.build_role(key, scope, labels, stamp, stamp, delegable_by=delegable, rights=rights)))
    for key, kind, tables, labels in RIGHTS:
        out[ar.RIGHTS_TABLE].append((ar.right_uid(key), key, ar.build_right(key, kind, tables, labels, stamp, stamp)))
    for key, labels, tables in DIMENSIONS:
        out[ar.DIMENSIONS_TABLE].append((ar.dimension_uid(key), key, ar.build_dimension(key, tables, labels, stamp, stamp)))
    for key, labels, grants in PROFILE_TEMPLATES:
        out[ar.PROFILE_TEMPLATE_TABLE].append((ar.profile_template_uid(key), key, ar.build_profile_template(key, grants, labels, stamp, stamp)))
    return out


def refreshed(existing: dict, new: dict) -> dict | None:
    """Seed-Inhalt in einen vorhandenen Satz uebernehmen (ROOT-Metadaten und Freigabefelder bleiben); None = unveraendert."""
    out = copy.deepcopy(existing)
    for group, value in new.items():
        if group in ("ROOT", "DE-DE", "EN-US"):
            continue
        out[group] = copy.deepcopy(value)
    for field in ("SCOPE", "DELEGABLE_BY", "IMPLIES", "KIND", "TABLES", "LEVELS", "VALUES_SOURCE"):
        if field in new["ROOT"]:
            out.setdefault("ROOT", {})[field] = copy.deepcopy(new["ROOT"][field])
    if out == existing:
        return None
    out["ROOT"]["SELF_MODIFIED_AT"] = new["ROOT"]["SELF_MODIFIED_AT"]
    return out


async def run(args) -> int:
    stamp = now_pdvm_str()
    records = build_records(stamp)
    print(f"{'APPLY' if args.apply else 'Dry-Run'}: " + ", ".join(f"{t} {len(v)}" for t, v in records.items()))

    system = await connect(load_env_url(), "pdvm_system", read_only=not args.apply)
    auth = await connect(load_env_url(), "auth", read_only=not args.apply)
    try:
        plan: dict[str, dict] = {}
        for table, rows in records.items():
            has_table = bool(await system.fetchval("select to_regclass('public.' || $1) is not null", table))
            existing = {r["uid"]: as_dict(r["daten"]) for r in await system.fetch(f"select uid::text as uid, daten from {table}")} if has_table else {}
            inserts = [(uid, name, json.dumps(d, ensure_ascii=False)) for uid, name, d in rows if uid not in existing]
            updates = []
            if args.refresh:
                for uid, _, d in rows:
                    new = refreshed(existing[uid], d) if uid in existing else None
                    if new is not None:
                        updates.append((json.dumps(new, ensure_ascii=False), uid))
            plan[table] = {"has_table": has_table, "inserts": inserts, "updates": updates}
            print(f"  {table}: {'vorhanden' if has_table else 'wird angelegt'}, neu {len(inserts)}, vorhanden {len(rows) - len(inserts)}"
                  + (f", zu aktualisieren {len(updates)}" if args.refresh else ""))
        auth_has = bool(await auth.fetchval("select to_regclass('public.' || $1) is not null", ar.USER_RIGHTS_TABLE))
        print(f"  {ar.USER_RIGHTS_TABLE} (auth): {'vorhanden' if auth_has else 'wird angelegt'}")
        if not args.apply:
            return 0

        maintenance = MandantDatabaseMaintenance(None, "", {})
        async with system.transaction():
            for table, p in plan.items():
                if not p["has_table"]:
                    await maintenance._create_pdvm_table(system, table)
                if p["inserts"]:
                    await system.executemany(
                        f"insert into {table} (uid, name, daten, historisch, link_uid) values ($1::uuid, $2, $3::jsonb, 0, $1::uuid)", p["inserts"])
                if p["updates"]:
                    await system.executemany(f"update {table} set daten = $1::jsonb, modified_at = now() where uid = $2::uuid", p["updates"])
        if not auth_has:
            async with auth.transaction():
                await maintenance._create_pdvm_table(auth, ar.USER_RIGHTS_TABLE)
        print("fertig")
        return 0
    finally:
        await system.close()
        await auth.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true")
    ap.add_argument("--refresh", action="store_true", help="Inhalte bereits angelegter Seed-Saetze aktualisieren")
    args = ap.parse_args()
    if args.apply and not args.confirm_backup:
        raise SystemExit("--apply verlangt --confirm-backup")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
