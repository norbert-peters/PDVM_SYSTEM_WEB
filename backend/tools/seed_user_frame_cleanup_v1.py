"""
Bereinigt die Benutzermaske ("Benutzer Edit", asy_benutzer) nach dem Berechtigungskonzept (Stand 2026-12-06).

Maske (pdvm_system.sys_framedaten / sys_control_dict):
- entfaellt: Reiter "Start & Apps" (`MEINEAPPS.MENU`, MEINEAPPS gibt es nicht mehr, Apps kommen aus den Rechten),
  `PERMISSIONS.PROFILES` (Profile liegen in `asy_rechte`), `CONFIG.THEME_DARK/THEME_LIGHT`, `SETTINGS.THEME`
  (Themes stehen im Mandanten und in `msy_systemsteuerung`, nicht im Benutzersatz), `SETTINGS.MODE/MODE_NAME` (Altrolle,
  die Anzeige im Kopf wird aus den Rollen abgeleitet).
- umgestellt auf die echten Felder, nur lesbar: `SECURITY.FAILED_LOGIN_ATTEMPTS`, `PASSWORD_CHANGE_REQUIRED`, `ACCOUNT_LOCKED`
  (vorher LOGIN_ATTEMPTS/CHANGE_REQUIRED/LOCKED, die es im Datensatz nicht gibt).
- Auswahlen aus den Katalogen (Control `access_picker`): `PERMISSIONS.ROLES` (Systemrollen), `MANDANTEN.LIST` (Mandanten),
  `MANDANTEN.DEFAULT` (Einzelauswahl).
- neu: `MANDANTEN.HOME` (Heimat-Mandant, nur lesbar).

Die nicht mehr verwendeten Controls bleiben im Control-Katalog stehen (nur aus der Maske entfernt). Idempotent; Dry-Run Standard;
`--snapshot` sichert den Vorzustand der geaenderten Saetze als JSON.

Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\seed_user_frame_cleanup_v1.py
  ..\\.venv\\Scripts\\python.exe tools\\seed_user_frame_cleanup_v1.py --apply --confirm-backup --snapshot %TEMP%\\user_frame_snapshot.json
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
from audit_system_data import U666, as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402
from seed_text_template_dialogs_v1 import root_block, uid_for  # noqa: E402

TABLE = "asy_benutzer"
FRAME_NAME = "Benutzer Edit"
REMOVE_TAB_HEAD = "Start & Apps"
REMOVE_FIELDS = [
    ("MEINEAPPS", "MENU"), ("PERMISSIONS", "PROFILES"), ("CONFIG", "THEME_DARK"), ("CONFIG", "THEME_LIGHT"),
    ("SETTINGS", "THEME"), ("SETTINGS", "MODE"), ("SETTINGS", "MODE_NAME"),
]
# (Gruppe, altes Feld) -> (neues Feld, Label); alle nur lesbar
SECURITY_RENAMES = {
    ("SECURITY", "LOGIN_ATTEMPTS"): ("FAILED_LOGIN_ATTEMPTS", "Fehlerhafte Anmeldungen", "string"),
    ("SECURITY", "CHANGE_REQUIRED"): ("PASSWORD_CHANGE_REQUIRED", "Passwortänderung erforderlich", "true_false"),
    ("SECURITY", "LOCKED"): ("ACCOUNT_LOCKED", "Account gesperrt", "true_false"),
}
# (Gruppe, Feld) -> (Label, access_picker-Konfiguration)
PICKERS = {
    ("PERMISSIONS", "ROLES"): ("Systemrollen", {"source": "roles_system"}),
    ("MANDANTEN", "LIST"): ("Zugelassene Mandanten", {"source": "mandants"}),
    ("MANDANTEN", "DEFAULT"): ("Standard-Mandant", {"source": "mandants", "single": True}),
}
HOME = ("MANDANTEN", "HOME")
HOME_ORDER = 100


async def run(args) -> int:
    stamp = now_pdvm_str()
    system = await connect(load_env_url(), "pdvm_system", read_only=not args.apply)
    try:
        log, writes, before = [], [], {}
        rows = await system.fetch("select uid::text u, name, daten from sys_control_dict")
        controls = {}
        for r in rows:
            data = as_dict(json.loads(r["daten"]) if isinstance(r["daten"], str) else r["daten"])
            ctrl = as_dict(data.get("CONTROL"))
            if ctrl.get("TABLE") == TABLE:
                controls[(ctrl.get("GRUPPE"), ctrl.get("FIELD"))] = (r["u"], r["name"], data)
        taken = {r["name"] for r in rows}

        def save_control(uid: str, name: str, data: dict, what: str) -> None:
            before.setdefault("controls", {})[uid] = None if uid not in {c[0] for c in controls.values()} else copy.deepcopy(
                next(c[2] for c in controls.values() if c[0] == uid))
            data.setdefault("ROOT", {})["SELF_MODIFIED_AT"] = stamp
            writes.append(("update sys_control_dict set name=$1, daten=$2::jsonb, modified_at=now() where uid=$3::uuid",
                           (name, json.dumps(data, ensure_ascii=False), uid)))
            log.append(what)

        # 1. Sicherheitsfelder auf die echten Felder (nur lesbar)
        for (gruppe, old), (new, label, typ) in SECURITY_RENAMES.items():
            found = controls.get((gruppe, old)) or controls.get((gruppe, new))
            if not found:
                log.append(f"Control {gruppe}.{old} fehlt (übersprungen)")
                continue
            uid, name, data = found
            wanted = f"ASY_{new}"
            ctrl = data["CONTROL"]
            if ctrl.get("FIELD") == new and ctrl.get("READ_ONLY") is True and name == wanted:
                continue
            if wanted != name and wanted in taken:
                raise SystemExit(f"Name {wanted} ist schon vergeben")
            new_data = copy.deepcopy(data)
            new_data["CONTROL"].update({"FIELD": new, "NAME": wanted, "LABEL": label, "TYPE": typ, "READ_ONLY": True})
            new_data["ROOT"]["SELF_NAME"] = wanted
            save_control(uid, wanted, new_data, f"Control {name} -> {wanted} ({gruppe}.{new}, nur lesbar)")

        # 2. Auswahlen aus den Katalogen
        for (gruppe, feld), (label, cfg) in PICKERS.items():
            found = controls.get((gruppe, feld))
            if not found:
                log.append(f"Control {gruppe}.{feld} fehlt (übersprungen)")
                continue
            uid, name, data = found
            ctrl = data["CONTROL"]
            wanted_cfg = {"access_picker": cfg}
            if ctrl.get("TYPE") == "access_picker" and ctrl.get("CONFIGS") == wanted_cfg and ctrl.get("LABEL") == label:
                continue
            new_data = copy.deepcopy(data)
            new_data["CONTROL"].update({"TYPE": "access_picker", "LABEL": label, "CONFIGS": wanted_cfg})
            save_control(uid, name, new_data, f"Control {name}: Auswahl `{cfg['source']}`{' (einzeln)' if cfg.get('single') else ''}")

        # 3. Heimat-Mandant (neues Control, nur lesbar)
        home_uid = uid_for("control", "ASY_HOME")
        home_exists = HOME in controls
        if not home_exists:
            if "ASY_HOME" in taken:
                raise SystemExit("Name ASY_HOME ist schon vergeben")
            mother = as_dict(await system.fetchval("select daten from sys_control_dict where uid = $1::uuid", U666))["CONTROL"]
            ctrl = copy.deepcopy(mother)
            ctrl.pop("FELD", None)
            ctrl.update({"NAME": "ASY_HOME", "FIELD": "HOME", "TYPE": "access_picker", "LABEL": "Heimat-Mandant", "TABLE": TABLE,
                         "GRUPPE": "MANDANTEN", "READ_ONLY": True, "CONFIGS": {"access_picker": {"source": "mandants", "single": True}}})
            home_data = {"ROOT": root_block("sys_control_dict", home_uid, "ASY_HOME", stamp), "CONTROL": ctrl}
            writes.append(("insert into sys_control_dict (uid, name, daten, historisch, link_uid) values ($1::uuid, $2, $3::jsonb, 0, $1::uuid)",
                           (home_uid, "ASY_HOME", json.dumps(home_data, ensure_ascii=False))))
            log.append("Control ASY_HOME (Heimat-Mandant, nur lesbar) neu")
        else:
            home_uid = controls[HOME][0]

        # 4. Maske
        frame = await system.fetchrow("select uid::text u, daten from sys_framedaten where name = $1", FRAME_NAME)
        if frame is None:
            raise SystemExit(f"Frame '{FRAME_NAME}' nicht gefunden")
        fdata = as_dict(json.loads(frame["daten"]) if isinstance(frame["daten"], str) else frame["daten"])
        new_frame = copy.deepcopy(fdata)
        fields = new_frame.setdefault("FIELDS", {})
        for key in REMOVE_FIELDS:
            found = controls.get(key)
            if found and found[0] in fields:
                del fields[found[0]]
                log.append(f"Maske: Feld {key[0]}.{key[1]} entfernt")
        tabs = new_frame.setdefault("ROOT", {}).setdefault("TAB_ELEMENTS", {})
        for tab_uid in [u for u, t in tabs.items() if as_dict(t).get("HEAD") == REMOVE_TAB_HEAD]:
            del tabs[tab_uid]
            log.append(f"Maske: Reiter '{REMOVE_TAB_HEAD}' entfernt")
        for tab in tabs.values():
            if as_dict(tab).get("GRUPPE") == "CONFIG/SETTINGS":
                tab["GRUPPE"] = "SETTINGS"
        new_frame["ROOT"]["TABS"] = len(tabs)
        security_tab = next((as_dict(t).get("TAB") for t in tabs.values() if as_dict(t).get("HEAD") == "Sicherheit & Rechte"), 3)
        if home_uid not in fields:
            fields[home_uid] = {"TAB": security_tab, "DISPLAY_ORDER": HOME_ORDER}
            log.append("Maske: Feld MANDANTEN.HOME ergänzt")
        if new_frame != fdata:
            before["frame"] = {frame["u"]: fdata}
            new_frame["ROOT"]["SELF_MODIFIED_AT"] = stamp
            writes.append(("update sys_framedaten set daten=$1::jsonb, modified_at=now() where uid=$2::uuid",
                           (json.dumps(new_frame, ensure_ascii=False), frame["u"])))

        for line in log:
            print(f"  {line}")
        print(f"{'APPLY' if args.apply else 'Dry-Run'}: {len(writes)} Schreibvorgang/-vorgänge")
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
