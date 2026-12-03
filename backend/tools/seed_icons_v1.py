"""Legt die Tabelle sys_icons an und seedet Katalog, Farbschemen, Master, Buchstaben und App-Icons.

Spezifikation: docs/specs/PDVM_ICONS_SPEC_V1.md (Phase 1), Regel 1.25.

Quelle sind die Dateien in backend/config/icons/ (erzeugt von `icons_build_assets_v1.py`). Zusaetzlich wird das Dropdown
`Icons::kategorie` in sys_dropdowndaten angelegt (Regel 2.16). Die Basissaetze 000/555/666 legt anschliessend
`seed_base_records.py --db pdvm_system --apply` an.

Idempotent: vorhandene Saetze werden nie ueberschrieben. Mit --refresh werden die Inhaltsgruppen (Glyph, Schema, Master,
Buchstaben, App) vorhandener Seed-Saetze aktualisiert, wenn sich ihr HASH geaendert hat; Bezeichnungen, Tags und
ACTIVE bleiben unberuehrt.

Aufruf aus backend/ (Standard ist Dry-Run):
  ..\\.venv\\Scripts\\python.exe tools\\seed_icons_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\seed_icons_v1.py --apply --confirm-backup [--refresh]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core import icon_records as ir  # noqa: E402
from app.core.mandant_db_maintenance import MandantDatabaseMaintenance  # noqa: E402
from app.core.pdvm_datetime import now_pdvm_str  # noqa: E402
from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402

CONFIG_DIR = BACKEND_DIR / "config" / "icons"
APPS = [
    ("system", "S", "system", {"DE-DE": "PDVM System", "EN-US": "PDVM System"}),
    ("kasse", "K", "kasse", {"DE-DE": "PDVM Kasse", "EN-US": "PDVM Register"}),
    # Schluessel = Anwendungsname (open_app_menu.app_name) in Kleinbuchstaben, damit Favicon und Menues sie ohne Zusatzdaten finden
    ("administration", "A", "blau", {"DE-DE": "Administration", "EN-US": "Administration"}),
    ("benutzerdaten", "U", "teal_a", {"DE-DE": "Benutzerdaten", "EN-US": "User data"}),
    ("testbereich", "B", "hellgruen_a", {"DE-DE": "Testbereich", "EN-US": "Test area"}),
    ("personalwesen", "P", "deep_purple", {"DE-DE": "Personalwesen", "EN-US": "Human resources"}),
    ("finanzwesen", "F", "amber_a", {"DE-DE": "Finanzwesen", "EN-US": "Finance"}),
]


def load_json(name: str) -> dict:
    return json.loads((CONFIG_DIR / name).read_text(encoding="utf-8"))


def build_records(stamp: str) -> list[tuple[str, str, dict]]:
    """Alle Icon-Saetze als (uid, name, daten); die Reihenfolge ist stabil."""
    approved_at = ir.now_iso()
    records = [
        ir.build_master(load_json("app_master_v1.json")["master"], stamp),
        ir.build_letters(load_json("app_letters_v1.json")["letters"], stamp),
    ]
    schemes = load_json("color_schemes_v1.json")["schemes"]
    records += [ir.build_scheme(s, stamp, approved_at) for s in schemes]
    scheme_keys = {s["key"] for s in schemes}
    for key, letter, scheme_key, labels in APPS:
        if scheme_key not in scheme_keys:
            raise SystemExit(f"App {key}: Schema {scheme_key} fehlt")
        records.append(ir.build_app(key, letter, scheme_key, labels, stamp, approved_at))
    records += [ir.build_glyph(g, stamp, approved_at) for g in load_json("glyphs_lucide_v1.json")["glyphs"]]

    out, seen = [], set()
    for daten in records:
        errors = ir.validate_icon_daten(daten)
        root = daten["ROOT"]
        if errors:
            raise SystemExit(f"{root['KIND']}:{root['KEY']} ungueltig: {errors}")
        if root["SELF_GUID"] in seen:
            raise SystemExit(f"Doppelte UID fuer {root['KIND']}:{root['KEY']}")
        seen.add(root["SELF_GUID"])
        out.append((root["SELF_GUID"], root["SELF_NAME"], daten))
    keys = [(d["ROOT"]["KIND"], d["ROOT"]["KEY"].lower()) for _, _, d in out]
    if len(set(keys)) != len(keys):
        raise SystemExit("KEY ist je KIND (ohne Gross-/Kleinschreibung) nicht eindeutig")
    return out


def refreshed(existing: dict, new: dict) -> dict | None:
    """Vorhandenen Satz mit neuem Inhalt; None, wenn nichts zu aendern ist."""
    kind = new["ROOT"]["KIND"]
    group = ir.CONTENT_GROUP[kind]
    if as_dict(existing.get("ROOT")).get("HASH") == new["ROOT"]["HASH"] and existing.get(group) == new[group]:
        return None
    out = json.loads(json.dumps(existing))
    out[group] = new[group]
    for field in ("HASH", "CATEGORY", "ALIASES", "SOURCE", "LICENSE"):
        if field in new["ROOT"]:
            out["ROOT"][field] = new["ROOT"][field]
    out["ROOT"]["SELF_MODIFIED_AT"] = new["ROOT"]["SELF_MODIFIED_AT"]
    return out


async def run(args) -> int:
    stamp = now_pdvm_str()
    records = build_records(stamp)
    dropdown = ir.build_category_dropdown(stamp)
    dropdown_uid = ir.category_dropdown_uid()
    kinds: dict[str, int] = {}
    for _, _, d in records:
        kinds[d["ROOT"]["KIND"]] = kinds.get(d["ROOT"]["KIND"], 0) + 1
    print(f"{'APPLY' if args.apply else 'Dry-Run'}: {len(records)} Saetze ({', '.join(f'{k} {n}' for k, n in sorted(kinds.items()))})")

    conn = await connect(load_env_url(), "pdvm_system", read_only=not args.apply)
    try:
        has_table = bool(await conn.fetchval("select to_regclass('public.' || $1) is not null", ir.ICON_TABLE))
        print(f"Tabelle {ir.ICON_TABLE}: {'vorhanden' if has_table else 'wird angelegt'}")
        existing: dict[str, dict] = {}
        if has_table:
            for row in await conn.fetch(f"select uid::text as uid, daten from {ir.ICON_TABLE}"):
                existing[row["uid"]] = as_dict(row["daten"])

        inserts, updates = [], []
        for uid, name, daten in records:
            if uid not in existing:
                inserts.append((uid, name, json.dumps(daten, ensure_ascii=False)))
            elif args.refresh:
                new_daten = refreshed(existing[uid], daten)
                if new_daten is not None:
                    updates.append((json.dumps(new_daten, ensure_ascii=False), uid))
        seeded_uids = {r[0] for r in records}
        stale = [
            uid for uid, d in existing.items()
            if uid not in seeded_uids and as_dict(d.get("ROOT")).get("SOURCE") in {"lucide", "seed"}
        ]
        print(f"neu: {len(inserts)}, vorhanden: {len(records) - len(inserts)}"
              + (f", zu aktualisieren: {len(updates)}" if args.refresh else "")
              + (f", nicht mehr im Seed (bleiben erhalten): {len(stale)}" if stale else ""))

        has_dropdown = bool(await conn.fetchval("select 1 from sys_dropdowndaten where uid = $1::uuid", dropdown_uid))
        print(f"Dropdown {ir.CATEGORY_DROPDOWN_NAME}: {'vorhanden' if has_dropdown else 'wird angelegt'}")
        if not args.apply:
            return 0

        async with conn.transaction():
            if not has_table:
                await MandantDatabaseMaintenance(None, "", {})._create_pdvm_table(conn, ir.ICON_TABLE)
            if inserts:
                await conn.executemany(
                    f"insert into {ir.ICON_TABLE} (uid, name, daten, historisch, link_uid) "
                    "values ($1::uuid, $2, $3::jsonb, 0, $1::uuid)", inserts)
            if updates:
                await conn.executemany(
                    f"update {ir.ICON_TABLE} set daten = $1::jsonb, modified_at = now() where uid = $2::uuid", updates)
            if not has_dropdown:
                await conn.execute(
                    "insert into sys_dropdowndaten (uid, name, daten, historisch, link_uid) "
                    "values ($1::uuid, $2, $3::jsonb, 0, $1::uuid)",
                    dropdown_uid, ir.CATEGORY_DROPDOWN_NAME, json.dumps(dropdown, ensure_ascii=False))
        print(f"{len(inserts)} angelegt, {len(updates)} aktualisiert")
        return 0
    finally:
        await conn.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true")
    ap.add_argument("--refresh", action="store_true", help="Inhaltsgruppen vorhandener Seed-Saetze bei geaendertem HASH aktualisieren")
    args = ap.parse_args()
    if args.apply and not args.confirm_backup:
        raise SystemExit("--apply verlangt --confirm-backup")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
