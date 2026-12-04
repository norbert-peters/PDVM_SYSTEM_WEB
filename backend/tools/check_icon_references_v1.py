"""
Prueft die Icon-Referenzen der Bestandsdaten gegen den aktiven Katalog in `sys_icons` (nur lesend).

Spezifikation: docs/specs/PDVM_ICONS_SPEC_V1.md, Abschnitt 10 (Zuordnung), Phase 5.

Geprueft werden `icon`/`icon_color` der Menueeintraege (`sys_menudaten`) und `ICON`/`ICON_COLOR` der Tab-Elemente in
`sys_framedaten` und `sys_dialogdaten`. Altwerte (`Home`, `file-text`) gelten ueber Aliase und Namensnormalisierung als gueltig.
Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\check_icon_references_v1.py
Exit-Code 1, wenn unbekannte Referenzen gefunden wurden.
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterator

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core import icon_service  # noqa: E402
from audit_system_data import as_dict, load_env_url  # noqa: E402
from seed_base_records import connect  # noqa: E402

PREFIXES = {"glyph": "glyph", "app": "app", "sys": "custom"}
MENU_GROUPS = ("GRUND", "ZUSATZ", "VERTIKAL")


def normalize_name(value: str) -> str:
    """Wie `normalizeIconName` im Frontend: 'file-text' -> 'FileText'."""
    raw = value.strip()
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", raw):
        return raw
    return "".join(part[:1].upper() + part[1:].lower() for part in re.split(r"[^A-Za-z0-9]+", raw) if part)


class Catalog:
    def __init__(self, bundle: dict, manifest: dict):
        self.glyphs = set(bundle.get("glyphs", {})) | set(bundle.get("aliases", {}))
        self.apps = set(bundle.get("apps", {}))
        self.custom = set(manifest.get("custom", {}))
        self.schemes = set(manifest.get("schemes", {}))

    def problem(self, ref: Any, color: Any = None) -> str | None:
        raw = str(ref or "").strip()
        if raw:
            prefix, _, rest = raw.partition(":")
            kind = PREFIXES.get(prefix.lower()) if _ else "glyph"
            key = rest.strip() if _ else normalize_name(raw)
            known = {"glyph": self.glyphs, "app": self.apps, "custom": self.custom}.get(kind or "")
            if known is None:
                return f"unbekanntes Präfix in '{raw}'"
            if key not in known:
                return f"'{raw}' ist nicht im Katalog"
        scheme = str(color or "").strip()
        if scheme and scheme not in self.schemes:
            return f"Farbschema '{scheme}' ist nicht im Katalog"
        return None


def iter_references(table: str, daten: dict) -> Iterator[tuple[str, Any, Any]]:
    """Liefert (Ort, Icon, Farbe) aller Referenzen eines Satzes."""
    if table == "sys_menudaten":
        for group in MENU_GROUPS:
            for guid, item in as_dict(daten.get(group)).items():
                if isinstance(item, dict) and (item.get("icon") or item.get("icon_color")):
                    yield f"{group}.{item.get('label') or guid}", item.get("icon"), item.get("icon_color")
    else:
        for guid, element in as_dict(as_dict(daten.get("ROOT")).get("TAB_ELEMENTS")).items():
            if isinstance(element, dict) and (element.get("ICON") or element.get("ICON_COLOR")):
                yield f"TAB_ELEMENTS.{element.get('HEAD') or guid}", element.get("ICON"), element.get("ICON_COLOR")


async def run() -> int:
    system = await connect(load_env_url(), "pdvm_system", read_only=True)
    try:
        records = [as_dict(r["daten"]) for r in await system.fetch("select daten from sys_icons where historisch = 0 and uid::text <> all($1::text[])",
                                                                   sorted(icon_service.RESERVED_UIDS))]
        snapshot = icon_service.build_snapshot([r for r in records if r])
        catalog = Catalog(json.loads(snapshot.bundle), snapshot.manifest)
        checked, problems = 0, []
        for table in ("sys_menudaten", "sys_framedaten", "sys_dialogdaten"):
            for row in await system.fetch(f"select uid::text as uid, name, daten from {table} where historisch = 0"):
                for where, icon, color in iter_references(table, as_dict(row["daten"])):
                    checked += 1
                    problem = catalog.problem(icon, color)
                    if problem:
                        problems.append(f"{table} {row['name']} ({row['uid'][:8]}) {where}: {problem}")
        print(f"{checked} Referenzen geprüft, {len(problems)} unbekannt")
        for line in problems:
            print(f"  {line}")
        return 1 if problems else 0
    finally:
        await system.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
