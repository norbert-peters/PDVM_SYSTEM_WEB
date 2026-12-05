"""
Ergaenzt im Frame „Menüdaten Edit“ (Menue-Editor) die Felder `right` (Recht) und `level` (Stufe) am Menueeintrag
(Berechtigungskonzept Phase 3, Ebene E2; Spezifikation Abschnitt 4.2).

- `right`: Rechteschluessel aus dem Katalog `sys_rechte` (Auswahl im Editor), leer = fuer alle sichtbar
- `level`: `r` (lesen, Standard) oder `w` (Zugriff)
- `roles` bleibt unveraendert (Regel 2.2); sind beide gesetzt, muessen beide erfuellt sein

Die Felder stehen wie die uebrigen Felder des Frames (`tooltip`, `icon`) direkt in `sys_framedaten.FIELDS`. Idempotent; Dry-Run Standard.
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\seed_menu_right_fields_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\seed_menu_right_fields_v1.py --apply --confirm-backup --snapshot <Pfad.json>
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
from seed_text_template_dialogs_v1 import uid_for  # noqa: E402

FRAME_UID = "405fa88b-8691-463e-ad11-e775ac3a52c5"  # Menüdaten Edit
EMPTY_REF = {"key": "", "feld": "", "table": "", "gruppe": ""}
FIELDS = (
    ("right", "menu_right", "Recht (Rechteschlüssel)", 70),
    ("level", "menu_level", "Stufe (r = lesen, w = Zugriff)", 80),
)


def build_field(feld: str, name: str, label: str, order: int) -> dict:
    return {
        "tab": 1, "feld": feld, "name": name, "type": "string", "label": label, "table": "SYS_MENUDATEN", "gruppe": "MENU",
        "abdatum": False, "configs": {"help": dict(EMPTY_REF), "dropdown": dict(EMPTY_REF), "tooltips": dict(EMPTY_REF)},
        "read_only": False, "historical": False, "source_path": "root", "display_order": order,
    }


def add_fields(daten: dict, stamp: str) -> tuple[dict, list[str]]:
    """(neue Frame-Daten, ergaenzte Felder); vorhandene Felder bleiben unveraendert."""
    new = copy.deepcopy(daten)
    fields = new.setdefault("FIELDS", {})
    present = {str(as_dict(f).get("feld") or "").lower() for f in fields.values() if isinstance(f, dict)}
    added = []
    for feld, name, label, order in FIELDS:
        if feld in present:
            continue
        fields[uid_for("menu-field", name)] = build_field(feld, name, label, order)
        added.append(feld)
    if added:
        new.setdefault("ROOT", {})["SELF_MODIFIED_AT"] = stamp
    return new, added


async def run(args) -> int:
    system = await connect(load_env_url(), "pdvm_system", read_only=not args.apply)
    try:
        raw = await system.fetchval("select daten from sys_framedaten where uid = $1::uuid", FRAME_UID)
        if raw is None:
            raise SystemExit("Frame „Menüdaten Edit“ nicht gefunden")
        daten = as_dict(json.loads(raw) if isinstance(raw, str) else raw)
        new, added = add_fields(daten, now_pdvm_str())
        print(f"{'APPLY' if args.apply else 'Dry-Run'}: Felder ergänzen: {', '.join(added) or '-'}")
        if not args.apply or not added:
            return 0
        Path(args.snapshot).write_text(json.dumps({FRAME_UID: daten}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        await system.execute("update sys_framedaten set daten=$1::jsonb, modified_at=now() where uid=$2::uuid",
                             json.dumps(new, ensure_ascii=False), FRAME_UID)
        print(f"Snapshot: {args.snapshot}")
        return 0
    finally:
        await system.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-backup", action="store_true")
    ap.add_argument("--snapshot", help="Pfad fuer den Snapshot des Frames (ausserhalb des Repositorys)")
    args = ap.parse_args()
    if args.apply and not (args.confirm_backup and args.snapshot):
        raise SystemExit("--apply verlangt --confirm-backup und --snapshot")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
