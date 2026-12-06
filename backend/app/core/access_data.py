"""Datenbereiche je Datensatz (Ebene E4, Berechtigungskonzept Phase 4, Abschnitte 5.3 und 5.4).

Berechtigungen aus Profilen koennen einen Datenbereich tragen (`SCOPE`: `{"ABTEILUNG": ["A", {"FROM": "C", "TO": "F"}]}`). Wer ein Recht nur
mit Datenbereich hat, sieht und aendert nur Saetze, die zum **Stichtag der Sitzung** in diesem Bereich liegen:

- Innerhalb einer Berechtigung gilt fuer Dimensionen UND, innerhalb einer Dimension ODER; mehrere Berechtigungen wirken als ODER.
- Rechte aus Rollen und Berechtigungen ohne `SCOPE` gelten fuer alle Saetze (keine Bedingung, keine Kosten); `superadmin` ist ausgenommen.
- Ein Satz ohne Wert in der Dimension zum Stichtag ist nur fuer nicht eingeschraenkte Benutzer sichtbar.
- Lesen: `list_condition` liefert eine SQL-Bedingung auf den Index `msy_zugriff` (wie `user_access.user_list_condition`), `row_allowed` prueft einen Satz.
- Schreiben (`guard_write`, vom zentralen Gateway gerufen): bestehender Satz im Schreibbereich, neuer Satz nach dem Speichern im Schreibbereich,
  Aenderung der Zeitreihe (Versetzung) nur mit dem Recht `<tabellenrecht>.versetzen`.

Wie bei der Tabellenpruefung gilt `ACCESS_MODE`: `off` prueft nichts, `audit` protokolliert Verstoesse einzelner Saetze (Listen werden
nicht gefiltert), `enforce` filtert und verweigert (`AccessDeniedError`).
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from app.core import access_index, access_records as ar, access_service
from app.core.access_errors import AccessDeniedError
from app.core.pdvm_datenbank import PdvmDatabase
from app.core.pdvm_datetime import now_pdvm, pdvm_to_datetime

Scope = Mapping[str, Tuple[Any, ...]]


def _lit(value: Any) -> str:
    """SQL-Textliteral (standard_conforming_strings; Werte stammen aus gepflegten Profilen und werden dennoch maskiert)."""
    return "'" + str(value).replace("\x00", "").replace("'", "''") + "'"


def stichtag_of(gcs: Any) -> float:
    try:
        return float(getattr(gcs, "stichtag"))
    except (AttributeError, TypeError, ValueError):
        return now_pdvm()


def data_scopes(snap: access_service.AccessSnapshot, table: Any, level: str) -> Optional[List[Scope]]:
    """Datenbereiche der Sitzung fuer die Tabelle: None = keine Einschraenkung, [] = nichts erlaubt, sonst Liste (ODER)."""
    name = str(table or "").strip().lower()
    dims = snap.table_dimensions.get(name)
    right = snap.table_rights.get(name)
    if snap.unrestricted or not snap.catalog_active or not dims or not right:
        return None
    if ar.level_allows(snap.role_rights.get(right), level):
        return None
    scopes: List[Scope] = []
    for grant in snap.grants:
        if grant.right != right or not ar.level_allows(grant.level, level):
            continue
        if not grant.scope:
            return None
        if set(grant.scope) <= dims and grant.scope not in scopes:  # unbekannte Dimension: Berechtigung greift nie (fail-closed)
            scopes.append(grant.scope)
    return scopes


def _value_predicate(values: Sequence[Any]) -> str:
    singles = [v for v in values if not isinstance(v, tuple)]
    parts = []
    if singles:
        parts.append("z.wert IN (" + ", ".join(_lit(v) for v in singles) + ")")
    for v in values:
        if isinstance(v, tuple):
            bounds = dict(v)
            parts.append(f"(z.wert >= {_lit(bounds.get('FROM', ''))} AND z.wert <= {_lit(bounds.get('TO', ''))})")
    return " OR ".join(parts) or "FALSE"


def _merge_single_dimension(scopes: Sequence[Scope]) -> List[Scope]:
    """Berechtigungen mit nur einer Dimension zusammenfassen (Vereinigung der Werte)."""
    merged: Dict[str, List[Any]] = {}
    rest: List[Scope] = []
    for scope in scopes:
        if len(scope) == 1:
            (dim, values), = scope.items()
            bucket = merged.setdefault(dim, [])
            bucket.extend(v for v in values if v not in bucket)
        else:
            rest.append(scope)
    return [{dim: tuple(values)} for dim, values in merged.items()] + rest


def condition(snap: access_service.AccessSnapshot, table: Any, level: str, stichtag: float, *, alias: str = "") -> str:
    """SQL-Bedingung fuer die Saetze der Tabelle im Datenbereich (leer = keine Einschraenkung, `FALSE` = nichts)."""
    scopes = data_scopes(snap, table, level)
    if scopes is None:
        return ""
    if not scopes:
        return "FALSE"
    name = str(table).strip().lower()
    if not access_index.TABLE_RE.match(name):
        return "FALSE"
    when = "'" + pdvm_to_datetime(stichtag).strftime("%Y-%m-%d %H:%M:%S") + "'::timestamp"
    column = f"{alias}.uid" if alias else "uid"
    ors = []
    for scope in _merge_single_dimension(scopes):
        ands = [
            f"{column} IN (SELECT z.uid FROM {access_index.TABLE} z WHERE z.tabelle = {_lit(name)} AND z.dim = {_lit(dim)} "
            f"AND ({_value_predicate(values)}) AND z.von <= {when} AND z.bis > {when})"
            for dim, values in scope.items()
        ]
        ors.append("(" + " AND ".join(ands) + ")")
    return "(" + " OR ".join(ors) + ")"


def _hidden_superadmin_rows(gcs: Any, unrestricted: bool) -> str:
    """Rechtesaetze von Superadmins: fuer Mandanten-Admins nie, fuer Superadmins nur im Heimat-Mandanten des Betroffenen
    (eigener Satz immer sichtbar). Ergebnis ist die Bedingung fuer *verborgene* Saetze."""
    try:
        me = str(uuid.UUID(str(getattr(gcs, "user_guid", ""))))
    except (ValueError, AttributeError):
        me = "00000000-0000-0000-0000-000000000000"
    exceptions = f" AND b.uid <> '{me}'::uuid"
    if unrestricted:
        try:
            home = str(uuid.UUID(str(getattr(gcs, "mandant_guid", ""))))
        except (ValueError, AttributeError):
            home = ""
        exceptions += f" AND lower(COALESCE(b.daten #>> '{{MANDANTEN,HOME}}', '')) <> '{home}'"
    return (
        "EXISTS (SELECT 1 FROM asy_benutzer b WHERE b.uid::text = asy_rechte.daten #>> '{ROOT,USER}' "
        "AND COALESCE(b.daten #>> '{PERMISSIONS,ROLES}', '') ILIKE '%superadmin%'" + exceptions + ")"
    )


def mandant_condition(gcs: Any, table: Any) -> str:
    """Harte Regel (unabhaengig vom Modus): `asy_rechte` liegt in der Auth-DB, ein `admin` sieht nur die Saetze seines Mandanten;
    Rechtesaetze von Superadmins sieht ein Mandanten-Admin nie (Superadmin nur im Heimat-Mandanten, siehe `user_access`)."""
    if gcs is None or str(table or "").strip().lower() != ar.USER_RIGHTS_TABLE:
        return ""
    snap = access_service.peek(gcs)
    unrestricted = snap is not None and snap.unrestricted
    visible = f"NOT {_hidden_superadmin_rows(gcs, unrestricted)}"
    if unrestricted:
        return visible
    try:
        mandant = str(uuid.UUID(str(getattr(gcs, "mandant_guid", ""))))
    except (ValueError, AttributeError):
        return "FALSE"
    return "daten @> '" + json.dumps({"ROOT": {"MANDANT": mandant}}) + f"'::jsonb AND {visible}"


def _join(*parts: str) -> str:
    parts = tuple(p for p in parts if p)
    if "FALSE" in parts:
        return "FALSE"
    return " AND ".join(parts) if len(parts) > 1 else (parts[0] if parts else "")


async def list_condition(gcs: Any, table: Any, level: str = "r", *, alias: str = "") -> str:
    """Bedingung fuer Listen: Mandantenregel immer, Datenbereich nur im Modus `enforce`."""
    if gcs is None:
        return ""
    hard = mandant_condition(gcs, table)
    snap = await access_service.get_access(gcs)
    if snap.mode != "enforce":
        return hard
    return _join(hard, condition(snap, table, level, stichtag_of(gcs), alias=alias))


async def _matches(gcs: Any, table: Any, uid: Any, cond: str) -> bool:
    if not cond:
        return True
    if cond == "FALSE":
        return False
    db = PdvmDatabase(str(table), system_pool=getattr(gcs, "_system_pool", None), mandant_pool=getattr(gcs, "_mandant_pool", None))
    async with db.get_pool().acquire() as conn:
        return bool(await conn.fetchval(f"SELECT 1 FROM {str(table).strip().lower()} WHERE uid = $1 AND {cond}", uuid.UUID(str(uid))))


async def row_allowed(gcs: Any, table: Any, uid: Any, level: str = "r") -> bool:
    """Liegt der bestehende Satz im Datenbereich (Stichtag) und, bei `asy_rechte`, im Mandanten? (ohne Einschraenkung ohne Datenbankzugriff)"""
    if gcs is None:
        return True
    snap = await access_service.get_access(gcs)
    cond = "" if snap.mode == "off" else condition(snap, table, level, stichtag_of(gcs))
    return await _matches(gcs, table, uid, _join(mandant_condition(gcs, table), cond))


async def require_row(gcs: Any, table: Any, uid: Any, level: str = "r", *, action: str = "") -> bool:
    """Prueft einen bestehenden Satz; Verstoss gegen den Datenbereich: `audit` protokolliert und erlaubt, `enforce` liefert False
    (Aufrufer: nicht gefunden). Die Mandantenregel gilt in jedem Modus."""
    if gcs is None:
        return True
    hard = mandant_condition(gcs, table)
    if hard and not await _matches(gcs, table, uid, hard):
        return False
    snap = await access_service.get_access(gcs)
    if snap.mode == "off" or await row_allowed(gcs, table, uid, level):
        return True
    name = str(table).strip().lower()
    access_service.record_violation(snap, f"{name}:{str(uid)[:8]}", level, snap.table_rights.get(name, ""), "data", action)
    return snap.mode != "enforce"


# --- Schreiben --------------------------------------------------------------------------------------------------------

def _scope_matches(scopes: Sequence[Scope], values: Mapping[str, Optional[str]]) -> bool:
    for scope in scopes:
        for dim, allowed in scope.items():
            value = values.get(dim)
            if value is None or not any(
                (value == a) if not isinstance(a, tuple) else (dict(a).get("FROM", "") <= value <= dict(a).get("TO", ""))
                for a in allowed
            ):
                break
        else:
            return True
    return False


def values_at(plan: access_index.Plan, table: str, daten: Mapping[str, Any], pdvm: float) -> Dict[str, Optional[str]]:
    """Eigene Dimensionswerte des Satzes zum Stichtag (None = kein Wert)."""
    out: Dict[str, Optional[str]] = {}
    for dim, path in plan.own.get(table, ()):
        value = access_index.value_at(access_index.get_series(daten, path), pdvm)
        out[dim] = None if value is None or not str(value).strip() else str(value).strip()
    return out


def series_changed(plan: access_index.Plan, table: str, old: Mapping[str, Any], new: Mapping[str, Any], *, transfer_only: bool = True) -> bool:
    """Hat sich die Zeitreihe einer Dimension geaendert? Mit `transfer_only` zaehlt nur eine Aenderung, die vorher Werte hatte (Versetzung);
    die erste Vergabe ist keine Versetzung, muss aber im Schreibbereich landen."""
    for _dim, path in plan.own.get(table, ()):
        before, after = access_index.get_series(old, path), access_index.get_series(new, path)
        if before != after and (not transfer_only or any(v not in (None, "") for _t, v in before)):
            return True
    return False


def applies(gcs: Any, table: Any) -> bool:
    """Schnelltest ohne Datenbankzugriff: hat die Tabelle Datenbereiche, und prueft der Modus der Sitzung?"""
    snap = access_service.peek(gcs) if gcs is not None else None
    if snap is None or snap.mode == "off" or snap.unrestricted:
        return False
    return str(table or "").strip().lower() in snap.table_dimensions


async def guard_write(
    *, table: str, uid: uuid.UUID, old_daten: Optional[Mapping[str, Any]], new_daten: Optional[Mapping[str, Any]], gcs: Any, system_pool: Any = None,
) -> None:
    """Datenbereich beim Schreiben (`new_daten` None = Loeschen). Aufruf nur nach `applies`."""
    snap = await access_service.get_access(gcs)
    name = str(table).strip().lower()
    action = "data.create" if old_daten is None else ("data.delete" if new_daten is None else "data.update")
    right = snap.table_rights.get(name, "")

    def violate(reason: str, message: str) -> None:
        access_service.record_violation(snap, f"{name}:{str(uid)[:8]}", "w", right, reason, action)
        if snap.mode == "enforce":
            raise AccessDeniedError(message)

    scopes = data_scopes(snap, name, "w")
    plan = await access_index.get_plan(system_pool or getattr(gcs, "_system_pool", None))

    if old_daten is not None and scopes is not None and not await row_allowed(gcs, name, uid, "w"):
        violate("data", f"Keine Berechtigung: Der Datensatz liegt zum Stichtag nicht in Ihrem Schreibbereich ({name})")
        return
    if new_daten is None:
        return
    own = name in plan.own and old_daten is not None
    changed = own and series_changed(plan, name, old_daten, new_daten)
    if changed and right and not snap.allows(f"{right}.versetzen", "w"):
        violate("transfer", f"Keine Berechtigung: Zuordnung ändern (Versetzung) erfordert das Recht {right}.versetzen")
        return
    if scopes is not None and (old_daten is None or (own and series_changed(plan, name, old_daten, new_daten, transfer_only=False))):
        if name not in plan.own:
            violate("data", f"Keine Berechtigung: Neue Sätze in {name} erben ihren Datenbereich und können nur ohne Einschränkung angelegt werden")
            return
        if not _scope_matches(scopes, values_at(plan, name, new_daten, stichtag_of(gcs))):
            violate("data", f"Keine Berechtigung: Der Datensatz läge nach dem Speichern zum Stichtag nicht in Ihrem Schreibbereich ({name})")
