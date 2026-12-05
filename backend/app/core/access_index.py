"""Zugriffsindex `msy_zugriff` (Berechtigungskonzept Phase 4, docs/specs/PDVM_BERECHTIGUNGEN_KONZEPT_V1.md Abschnitt 5).

Die Personendaten sind zeitabhaengig (`{"1001.00000": "A", "2026333.00000": "B"}`); ein Fachwert im JSON ist nicht indizierbar. Deshalb
fuehrt jede Mandanten-DB einen **abgeleiteten, jederzeit rekonstruierbaren** Index mit einer Zeile je Dimension, Wert und Zeitintervall:

| Spalte   | Inhalt                                                                                                |
|----------|-------------------------------------------------------------------------------------------------------|
| `tabelle`| Fachtabelle (`tst_persondaten`, bei Vererbung die Kindtabelle `tst_finanzdaten`)                       |
| `uid`    | Satz, fuer den die Zeile gilt                                                                         |
| `dim`    | Dimension (`ABTEILUNG`)                                                                               |
| `wert`   | Wert (`A`)                                                                                            |
| `von`    | gueltig ab (einschliesslich)                                                                          |
| `bis`    | gueltig bis (ausschliesslich), offen = `9999-12-31 23:59:59` (Regel 1.15)                              |
| `quelle` | Satz, aus dem die Zeile abgeleitet wurde (eigener Satz oder die Person, deren Datenbereich vererbt)    |

`quelle` (Abweichung vom Konzept) macht die Pflege einfach: beim Speichern einer Person werden ihre eigenen Zeilen und die
vererbten Zeilen der Kindsaetze mit `quelle = Person` ersetzt; verweisen mehrere Personen auf einen Kindsatz, gilt die Vereinigung.

Die Pflege laeuft nach jedem Schreibzugriff ueber den zentralen Gateway (`after_write`/`after_delete`) in einer eigenen Transaktion;
`check_zugriff_index_v1.py` findet Abweichungen, `rebuild_zugriff_index_v1.py` stellt den Index neu her. Technische Tabelle ohne
Standardschema (Ausnahme von Regel 1.12; `TECHNICAL_TABLES` nimmt sie aus der Wartung aus).
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

from app.core import access_service
from app.core.pdvm_datetime import pdvm_to_datetime

logger = logging.getLogger(__name__)

TABLE = "msy_zugriff"
TECHNICAL_TABLES = frozenset({TABLE})
OPEN_END = datetime(9999, 12, 31, 23, 59, 59)
OPEN_PDVM = 9999365.0
SKIP_PREFIXES = ("asy_", "sys_", "msy_", "dev_")  # Systemtabellen haben keine Datenbereiche
TABLE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
RESERVED_UIDS = ("00000000-0000-0000-0000-000000000000", "55555555-5555-5555-5555-555555555555", "66666666-6666-6666-6666-666666666666")

DDL = (
    f"""CREATE TABLE IF NOT EXISTS {TABLE} (
        tabelle text NOT NULL, uid uuid NOT NULL, dim text NOT NULL, wert text NOT NULL,
        von timestamp NOT NULL, bis timestamp NOT NULL, quelle uuid NOT NULL,
        PRIMARY KEY (tabelle, uid, dim, wert, von, quelle))""",
    f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_lookup ON {TABLE} (tabelle, dim, wert, bis, von) INCLUDE (uid)",
    f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_quelle ON {TABLE} (quelle)",
)

Row = Tuple[str, uuid.UUID, str, str, datetime, datetime, uuid.UUID]  # tabelle, uid, dim, wert, von, bis, quelle
Interval = Tuple[str, datetime, datetime]


def is_candidate(table: Any) -> bool:
    """Fachtabelle (App-Praefix); Systemtabellen und der Index selbst haben keine Datenbereiche."""
    name = str(table or "").strip().lower()
    return bool(name) and "_" in name and not name.startswith(SKIP_PREFIXES)


# --- Zeitreihen -------------------------------------------------------------------------------------------------------

@lru_cache(maxsize=100_000)
def to_datetime(pdvm: float) -> datetime:
    """PDVM-Zeitpunkt als datetime (gecacht: die Umrechnung kostet ~80 µs, die Zeitpunkte wiederholen sich stark)."""
    return OPEN_END if pdvm >= OPEN_PDVM else pdvm_to_datetime(pdvm)


def get_series(daten: Any, path: str) -> List[Tuple[float, Any]]:
    """Zeitreihe `Gruppe.Feld` als sortierte Liste (Zeitpunkt, Wert); kein Zeitobjekt = leer."""
    if not isinstance(daten, Mapping):
        return []
    group, _, field = str(path or "").partition(".")
    block = daten.get(group)
    if block is None:
        block = next((v for k, v in daten.items() if str(k).upper() == group.upper()), None)
    raw = block.get(field) if isinstance(block, Mapping) else None
    if not isinstance(raw, Mapping):
        return []
    points = []
    for key, value in raw.items():
        try:
            points.append((float(key), value))
        except (TypeError, ValueError):
            continue
    return sorted(points, key=lambda p: p[0])


def value_at(points: Sequence[Tuple[float, Any]], pdvm: float) -> Any:
    """Wert zum Stichtag (letzter Zeitpunkt <= Stichtag), sonst None."""
    result = None
    for ts, value in points:
        if ts > pdvm:
            break
        result = value
    return result


def intervals(points: Sequence[Tuple[float, Any]]) -> List[Interval]:
    """Intervalle (Wert, von, bis) aus einer Zeitreihe; leere Werte sind Luecken, gleiche Nachbarwerte werden zusammengefasst."""
    out: List[Interval] = []
    for index, (ts, value) in enumerate(points):
        text = "" if value is None else str(value).strip()
        if not text:
            continue
        try:
            von = to_datetime(ts)
            bis = to_datetime(points[index + 1][0]) if index + 1 < len(points) else OPEN_END
        except (ValueError, OverflowError):
            continue
        if bis <= von:
            continue
        if out and out[-1][0] == text and out[-1][2] == von:
            out[-1] = (text, out[-1][1], bis)
        else:
            out.append((text, von, bis))
    return out


def intersect(values: Iterable[Interval], links: Iterable[Interval]) -> List[Tuple[str, str, datetime, datetime]]:
    """Schnittmenge: (Wert, Verweis, von, bis) fuer jedes Paar sich ueberlappender Intervalle."""
    links = list(links)
    out = []
    for wert, v1, v2 in values:
        for target, l1, l2 in links:
            lo, hi = max(v1, l1), min(v2, l2)
            if lo < hi:
                out.append((wert, target, lo, hi))
    return out


# --- Plan (aus dem Dimensionskatalog) ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Plan:
    own: Mapping[str, Tuple[Tuple[str, str], ...]]  # Tabelle -> ((Dimension, Pfad), ...)
    children: Mapping[str, Tuple[Tuple[str, str, str], ...]]  # Elterntabelle -> ((Dimension, Kindtabelle, Pfad der Verweise), ...)

    def applies(self, table: str) -> bool:
        return table in self.own or table in self.children

    def tables(self) -> List[str]:
        return sorted(set(self.own) | set(self.children))

    def managed_tables(self) -> List[str]:
        """Tabellen, deren Zeilen im Index stehen (eigene und vererbte)."""
        out = set(self.own)
        for entries in self.children.values():
            out.update(child for _dim, child, _via in entries)
        return sorted(out)


def build_plan(catalog: access_service.Catalog) -> Plan:
    own: Dict[str, List[Tuple[str, str]]] = {}
    children: Dict[str, List[Tuple[str, str, str]]] = {}
    for dim, tables in catalog.dimensions.items():
        for table, cfg in tables.items():
            if not TABLE_RE.match(table):
                continue
            path = str(cfg.get("PATH") or "").strip()
            parent = str(cfg.get("INHERIT_FROM") or "").strip().lower()
            via = str(cfg.get("VIA_PATH") or "").strip()
            if path:
                own.setdefault(table, []).append((dim, path))
            elif parent and via and TABLE_RE.match(parent):
                children.setdefault(parent, []).append((dim, table, via))
    return Plan({t: tuple(v) for t, v in own.items()}, {t: tuple(v) for t, v in children.items()})


_plan_cache: Dict[int, Tuple[access_service.Catalog, Plan]] = {}


async def get_plan(system_pool: Any) -> Plan:
    """Plan aus dem (gecachten) Dimensionskatalog; wechselt mit dem Katalog."""
    catalog = await access_service.load_catalog(await _system_pool(system_pool))
    cached = _plan_cache.get(0)
    if cached is not None and cached[0] is catalog:
        return cached[1]
    plan = build_plan(catalog)
    _plan_cache[0] = (catalog, plan)
    return plan


async def _system_pool(pool: Any) -> Any:
    """Interne Aufrufer ohne Systempool (Seeds, Dienste) nutzen den gemeinsamen Pool der System-DB."""
    if pool is not None:
        return pool
    from app.core.connection_manager import ConnectionManager
    from app.core.pool_registry import PoolRegistry

    url = (await ConnectionManager.get_system_config("pdvm_system")).to_url()
    return await PoolRegistry.get_pool(url, dsn=url, min_size=1, max_size=10)


# --- Zeilen berechnen -------------------------------------------------------------------------------------------------

def compute_rows(plan: Plan, table: str, uid: uuid.UUID, daten: Mapping[str, Any]) -> Dict[Tuple[str, str], List[Row]]:
    """Zeilen, die der Satz `uid` der Tabelle `table` im Index verantwortet: (Tabelle, Dimension) -> Zeilen (quelle = uid).

    Leere Listen stehen fuer Schluessel, die ersetzt (geleert) werden muessen: Aendert sich die Reihe, verschwinden alte Zeilen.
    """
    result: Dict[Tuple[str, str], List[Row]] = {}
    own_by_dim = dict(plan.own.get(table, ()))
    for dim, path in plan.own.get(table, ()):
        result[(table, dim)] = [(table, uid, dim, wert, von, bis, uid) for wert, von, bis in intervals(get_series(daten, path))]
    for dim, child_table, via_path in plan.children.get(table, ()):
        rows: List[Row] = []
        path = own_by_dim.get(dim)
        if path:
            values = intervals(get_series(daten, path))
            links = [(guid, von, bis) for guid, von, bis in intervals(get_series(daten, via_path)) if _is_uuid(guid)]
            for wert, guid, von, bis in intersect(values, links):
                rows.append((child_table, uuid.UUID(guid), dim, wert, von, bis, uid))
        result[(child_table, dim)] = rows
    return result


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, AttributeError):
        return False


# --- Pflege -----------------------------------------------------------------------------------------------------------

_ensured: set = set()
INSERT = (f"INSERT INTO {TABLE} (tabelle, uid, dim, wert, von, bis, quelle) VALUES ($1, $2, $3, $4, $5, $6, $7) "
          f"ON CONFLICT (tabelle, uid, dim, wert, von, quelle) DO UPDATE SET bis = GREATEST({TABLE}.bis, EXCLUDED.bis)")


async def ensure_table_conn(conn: Any) -> None:
    for statement in DDL:
        await conn.execute(statement)


async def ensure_table(pool: Any) -> None:
    if id(pool) in _ensured:
        return
    async with pool.acquire() as conn:
        await ensure_table_conn(conn)
    _ensured.add(id(pool))


async def write_rows(conn: Any, source: uuid.UUID, computed: Mapping[Tuple[str, str], Sequence[Row]]) -> None:
    for (tabelle, dim), rows in computed.items():
        await conn.execute(f"DELETE FROM {TABLE} WHERE tabelle = $1 AND quelle = $2 AND dim = $3", tabelle, source, dim)
        if rows:
            await conn.executemany(INSERT, [tuple(r) for r in rows])


async def after_write(table: str, uid: uuid.UUID, daten: Mapping[str, Any], *, system_pool: Any = None, mandant_pool: Any = None) -> bool:
    """Index des gespeicherten Satzes erneuern; True, wenn die Tabelle Datenbereiche hat."""
    name = str(table or "").strip().lower()
    if not is_candidate(name) or mandant_pool is None:
        return False
    plan = await get_plan(system_pool)
    if not plan.applies(name):
        return False
    computed = compute_rows(plan, name, uid, daten)
    await ensure_table(mandant_pool)
    async with mandant_pool.acquire() as conn:
        async with conn.transaction():
            await write_rows(conn, uid, computed)
    return True


async def after_delete(table: str, uid: uuid.UUID, *, system_pool: Any = None, mandant_pool: Any = None) -> None:
    """Zeilen des geloeschten Satzes (und die von ihm vererbten) entfernen."""
    name = str(table or "").strip().lower()
    if not is_candidate(name) or mandant_pool is None:
        return
    plan = await get_plan(system_pool)
    if name not in plan.managed_tables():
        return
    await ensure_table(mandant_pool)
    async with mandant_pool.acquire() as conn:
        await conn.execute(f"DELETE FROM {TABLE} WHERE (tabelle = $1 AND uid = $2) OR quelle = $2", name, uid)


# --- Neuaufbau und Pruefung (Werkzeuge) -------------------------------------------------------------------------------

async def expected_rows(conn: Any, plan: Plan, *, chunk: int = 5000) -> List[Row]:
    """Alle Zeilen, die der Index nach den Daten haben muesste (liest jede Tabelle mit Datenbereich einmal)."""
    out: List[Row] = []
    reserved = ", ".join(f"'{u}'" for u in RESERVED_UIDS)
    for table in plan.tables():
        if not TABLE_RE.match(table) or not await conn.fetchval("select to_regclass('public.' || $1) is not null", table):
            continue
        async with conn.transaction():
            cursor = conn.cursor(f"SELECT uid, daten FROM {table} WHERE uid::text NOT IN ({reserved})", prefetch=chunk)
            async for record in cursor:
                daten = record["daten"]
                if isinstance(daten, str):
                    daten = json.loads(daten)
                for rows in compute_rows(plan, table, record["uid"], daten or {}).values():
                    out.extend(rows)
    return out


def _key(row: Row) -> Tuple[str, str, str, str, datetime, datetime, str]:
    return (row[0], str(row[1]), row[2], row[3], row[4], row[5], str(row[6]))


async def actual_rows(conn: Any, plan: Plan) -> List[Row]:
    tables = plan.managed_tables()
    if not tables or not await conn.fetchval("select to_regclass('public.' || $1) is not null", TABLE):
        return []
    records = await conn.fetch(f"SELECT tabelle, uid, dim, wert, von, bis, quelle FROM {TABLE} WHERE tabelle = ANY($1::text[])", tables)
    return [(r["tabelle"], r["uid"], r["dim"], r["wert"], r["von"], r["bis"], r["quelle"]) for r in records]


def merge_rows(rows: Iterable[Row]) -> List[Row]:
    """Zeilen mit gleichem Schluessel (ohne `bis`) zusammenfuehren wie beim Schreiben (groesstes `bis`)."""
    merged: Dict[Tuple, Row] = {}
    for row in rows:
        key = (row[0], row[1], row[2], row[3], row[4], row[6])
        if key not in merged or merged[key][5] < row[5]:
            merged[key] = row
    return list(merged.values())


def diff_rows(expected: Iterable[Row], actual: Iterable[Row]) -> Tuple[List[Row], List[Row]]:
    """(fehlende, ueberzaehlige) Zeilen; gleiche Zeilen mit verschiedenem `bis` zaehlen als abweichend."""
    exp = {_key(r): r for r in merge_rows(expected)}
    act = {_key(r): r for r in actual}
    return [exp[k] for k in exp.keys() - act.keys()], [act[k] for k in act.keys() - exp.keys()]


async def rebuild(conn: Any, plan: Plan) -> int:
    """Index fuer alle Tabellen des Plans neu aufbauen (loescht deren Zeilen und schreibt sie neu); liefert die Zeilenzahl."""
    await ensure_table_conn(conn)
    rows = merge_rows(await expected_rows(conn, plan))
    async with conn.transaction():
        await conn.execute(f"DELETE FROM {TABLE} WHERE tabelle = ANY($1::text[])", plan.managed_tables())
        if rows:
            await conn.copy_records_to_table(TABLE, records=[tuple(r) for r in rows],
                                             columns=["tabelle", "uid", "dim", "wert", "von", "bis", "quelle"])
    return len(rows)
