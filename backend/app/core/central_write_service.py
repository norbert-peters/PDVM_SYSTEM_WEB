"""Central write gateway for unified DB update operations.

Provides a single update path that prefers actor context from GCS while
still allowing explicit overrides for non-standard callers.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, Optional, Tuple

from app.core.immutable_fields_service import enforce_immutable_fields
from app.core.pdvm_datenbank import PdvmDatabase


def _is_text_template_table(table_name: str) -> bool:
    return str(table_name or "").strip().lower() in {"sys_textvorlagen", "msy_textvorlagen"}


def _is_icon_table(table_name: str) -> bool:
    return str(table_name or "").strip().lower() == "sys_icons"


def _is_help_table(table_name: str) -> bool:
    from app.core import help_records  # Lazy: Hilfe und Tooltips (Regel 1.27)

    return help_records.is_help_table(table_name)


def _help():
    # Lazy: help_service importiert diesen Gateway.
    from app.core import help_service

    return help_service


def _user_access():
    # Lazy: user_access importiert security (Berechtigungskonzept, Phase 0).
    from app.core import user_access

    return user_access


def _access_guard():
    # Lazy: access_guard importiert access_service und PdvmDatabase (Berechtigungskonzept, Phase 1).
    from app.core import access_guard

    return access_guard


def _access_data():
    # Lazy: Datenbereiche je Satz (Berechtigungskonzept, Phase 4)
    from app.core import access_data

    return access_data


def _access_index():
    # Lazy: Zugriffsindex msy_zugriff (Berechtigungskonzept, Phase 4)
    from app.core import access_index

    return access_index


def _text_templates():
    # Lazy: text_template_service importiert diesen Gateway.
    from app.core import text_template_service

    return text_template_service


def _icons():
    # Lazy: icon_service importiert diesen Gateway.
    from app.core import icon_service

    return icon_service


def _parse_uuid_optional(value: Any) -> Optional[uuid.UUID]:
    if value is None:
        return None
    try:
        return uuid.UUID(str(value))
    except Exception:
        return None


def _normalize_storage_scope(storage_scope: Optional[str]) -> str:
    scope = str(storage_scope or "live").strip().lower() or "live"
    if scope not in {"live", "draft"}:
        raise ValueError("storage_scope muss 'live' oder 'draft' sein")
    return scope


def _validate_scope_contract(*, storage_scope: Optional[str], draft_guid: Optional[Any]) -> Tuple[str, Optional[uuid.UUID]]:
    scope = _normalize_storage_scope(storage_scope)
    draft_guid_uuid = _parse_uuid_optional(draft_guid)
    if scope == "draft" and draft_guid_uuid is None:
        raise ValueError("Bei storage_scope='draft' ist draft_guid verpflichtend")
    return scope, draft_guid_uuid


def resolve_actor_context(
    *,
    gcs=None,
    actor_user_uid: Optional[Any] = None,
    actor_ip: Optional[str] = None,
) -> Tuple[Optional[uuid.UUID], Optional[str]]:
    """Resolve actor context with GCS as default source of truth.

    Priority:
    1) Explicit parameters
    2) Values from GCS session
    """
    resolved_user_uid = _parse_uuid_optional(actor_user_uid)
    if resolved_user_uid is None and gcs is not None:
        resolved_user_uid = _parse_uuid_optional(getattr(gcs, "user_guid", None))

    resolved_ip = actor_ip
    if resolved_ip is None and gcs is not None:
        resolved_ip = getattr(gcs, "actor_ip", None)

    return resolved_user_uid, resolved_ip


async def update_record_central(
    *,
    table_name: str,
    uid: Any,
    daten: Dict[str, Any],
    name: Optional[str] = None,
    historisch: Optional[int] = None,
    expected_snapshot_daten: Optional[Dict[str, Any]] = None,
    gcs=None,
    system_pool=None,
    mandant_pool=None,
    actor_user_uid: Optional[Any] = None,
    actor_ip: Optional[str] = None,
    storage_scope: Optional[str] = "live",
    draft_guid: Optional[Any] = None,
) -> Optional[Dict[str, Any]]:
    """Unified update path for PDVM writes.

    Uses PdvmDatabase.update and attaches actor metadata from GCS by default.
    """
    scope, _ = _validate_scope_contract(storage_scope=storage_scope, draft_guid=draft_guid)
    if scope != "live":
        raise ValueError("update_record_central unterstützt aktuell nur storage_scope='live'")

    resolved_system_pool = system_pool if system_pool is not None else getattr(gcs, "_system_pool", None)
    resolved_mandant_pool = mandant_pool if mandant_pool is not None else getattr(gcs, "_mandant_pool", None)

    db = PdvmDatabase(
        table_name,
        system_pool=resolved_system_pool,
        mandant_pool=resolved_mandant_pool,
    )

    uid_obj = uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))
    await enforce_immutable_fields(
        table_name=table_name,
        uid=uid_obj,
        new_daten=daten,
        system_pool=resolved_system_pool,
        mandant_pool=resolved_mandant_pool,
    )
    guarded = _is_text_template_table(table_name)
    if guarded:
        daten = await _text_templates().guard_write(
            table=table_name, uid=uid_obj, new_daten=daten, gcs=gcs, actor_user_uid=actor_user_uid,
            system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool,
        )
    icon_guarded = _is_icon_table(table_name)
    if icon_guarded:
        daten = await _icons().guard_write(
            table=table_name, uid=uid_obj, new_daten=daten, gcs=gcs, actor_user_uid=actor_user_uid,
            system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool,
        )
    if _is_help_table(table_name):
        daten = await _help().guard_write(
            table=table_name, uid=uid_obj, new_daten=daten, gcs=gcs, actor_user_uid=actor_user_uid,
            system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool,
        )
    if gcs is not None and _user_access().is_user_table(table_name):
        old_row = await db.get_by_uid(uid_obj)
        _user_access().guard_user_update(gcs, uid_obj, (old_row or {}).get("daten"), daten)
        daten = _user_access().complete_home(gcs, daten)
    if gcs is not None and _access_guard().is_watched(table_name):
        old_row = await db.get_by_uid(uid_obj)
        daten = await _access_guard().guard_write(
            table=table_name, uid=uid_obj, new_daten=daten, old_daten=(old_row or {}).get("daten"), gcs=gcs)
    if gcs is not None and _access_data().applies(gcs, table_name):
        old_row = await db.get_by_uid(uid_obj)
        await _access_data().guard_write(
            table=table_name, uid=uid_obj, old_daten=(old_row or {}).get("daten"), new_daten=daten, gcs=gcs, system_pool=resolved_system_pool)
    resolved_actor_user_uid, resolved_actor_ip = resolve_actor_context(
        gcs=gcs,
        actor_user_uid=actor_user_uid,
        actor_ip=actor_ip,
    )

    result = await db.update(
        uid_obj,
        daten=daten,
        name=name,
        historisch=historisch,
        expected_snapshot_daten=expected_snapshot_daten,
        actor_user_uid=resolved_actor_user_uid,
        actor_ip=resolved_actor_ip,
    )
    if guarded and result is not None:
        await _text_templates().after_write(
            table=table_name, uid=uid_obj, daten=daten,
            system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool,
        )
    if icon_guarded and result is not None:
        await _icons().after_write(
            table=table_name, uid=uid_obj, daten=daten,
            system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool,
        )
    if result is not None:
        _access_guard().after_write(table_name)
        await _access_index().after_write(table_name, uid_obj, daten, system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool)
        if _user_access().is_user_table(table_name):
            from app.core import mandant_member_service  # Lazy: importiert diesen Gateway

            # Wird ein Mandant erst nachtraeglich zugeordnet, braucht der Benutzer dort ebenfalls einen (leeren) Rechtesatz
            await mandant_member_service.ensure_rights_for_new_user(uid_obj, daten)
    return result


async def create_record_central(
    *,
    table_name: str,
    daten: Dict[str, Any],
    name: str = "",
    uid: Optional[Any] = None,
    historisch: int = 0,
    sec_id: Optional[Any] = None,
    link_uid: Optional[Any] = None,
    gcs=None,
    system_pool=None,
    mandant_pool=None,
    actor_user_uid: Optional[Any] = None,
    actor_ip: Optional[str] = None,
    storage_scope: Optional[str] = "live",
    draft_guid: Optional[Any] = None,
) -> Dict[str, Any]:
    """Unified create path for PDVM writes."""
    scope, _ = _validate_scope_contract(storage_scope=storage_scope, draft_guid=draft_guid)
    if scope != "live":
        raise ValueError("create_record_central unterstützt aktuell nur storage_scope='live'")

    resolved_system_pool = system_pool if system_pool is not None else getattr(gcs, "_system_pool", None)
    resolved_mandant_pool = mandant_pool if mandant_pool is not None else getattr(gcs, "_mandant_pool", None)

    db = PdvmDatabase(
        table_name,
        system_pool=resolved_system_pool,
        mandant_pool=resolved_mandant_pool,
    )

    uid_obj = uid if isinstance(uid, uuid.UUID) else _parse_uuid_optional(uid)
    if uid_obj is None:
        uid_obj = uuid.uuid4()

    sec_id_obj = _parse_uuid_optional(sec_id)
    link_uid_obj = _parse_uuid_optional(link_uid)

    guarded = _is_text_template_table(table_name)
    if guarded:
        daten = await _text_templates().guard_write(
            table=table_name, uid=uid_obj, new_daten=daten, gcs=gcs, actor_user_uid=actor_user_uid,
            system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool,
        )
    icon_guarded = _is_icon_table(table_name)
    if icon_guarded:
        daten = await _icons().guard_write(
            table=table_name, uid=uid_obj, new_daten=daten, gcs=gcs, actor_user_uid=actor_user_uid,
            system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool,
        )
    if _is_help_table(table_name):
        daten = await _help().guard_write(
            table=table_name, uid=uid_obj, new_daten=daten, gcs=gcs, actor_user_uid=actor_user_uid,
            system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool,
        )
    if gcs is not None and _user_access().is_user_table(table_name):
        daten = _user_access().prepare_new_user(gcs, daten)
    if gcs is not None and _access_guard().is_watched(table_name):
        daten = await _access_guard().guard_write(table=table_name, uid=uid_obj, new_daten=daten, old_daten=None, gcs=gcs)
    if gcs is not None and _access_data().applies(gcs, table_name):
        await _access_data().guard_write(
            table=table_name, uid=uid_obj, old_daten=None, new_daten=daten, gcs=gcs, system_pool=resolved_system_pool)

    created = await db.create(
        uid=uid_obj,
        daten=daten,
        name=name,
        historisch=historisch,
        sec_id=sec_id_obj,
        link_uid=link_uid_obj,
    )
    if guarded:
        await _text_templates().after_write(
            table=table_name, uid=uid_obj, daten=daten,
            system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool,
        )
    if icon_guarded:
        await _icons().after_write(
            table=table_name, uid=uid_obj, daten=daten,
            system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool,
        )
    _access_guard().after_write(table_name)
    await _access_index().after_write(table_name, uid_obj, daten, system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool)
    if gcs is not None and _user_access().is_user_table(table_name):
        from app.core import mandant_member_service  # Lazy: importiert diesen Gateway

        await mandant_member_service.ensure_rights_for_new_user(uid_obj, daten)
    return created


async def delete_record_central(
    *,
    table_name: str,
    uid: Any,
    soft_delete: bool = True,
    gcs=None,
    system_pool=None,
    mandant_pool=None,
    storage_scope: Optional[str] = "live",
    draft_guid: Optional[Any] = None,
) -> bool:
    """Unified delete path for PDVM writes."""
    scope, _ = _validate_scope_contract(storage_scope=storage_scope, draft_guid=draft_guid)
    if scope != "live":
        raise ValueError("delete_record_central unterstützt aktuell nur storage_scope='live'")

    resolved_system_pool = system_pool if system_pool is not None else getattr(gcs, "_system_pool", None)
    resolved_mandant_pool = mandant_pool if mandant_pool is not None else getattr(gcs, "_mandant_pool", None)

    db = PdvmDatabase(
        table_name,
        system_pool=resolved_system_pool,
        mandant_pool=resolved_mandant_pool,
    )
    uid_obj = uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))
    if _is_icon_table(table_name):
        await _icons().guard_delete(gcs=gcs)
    if _is_help_table(table_name):
        await _help().guard_delete(gcs=gcs, table=table_name)
    if gcs is not None and _user_access().is_user_table(table_name):
        old_row = await db.get_by_uid(uid_obj)
        _user_access().guard_user_delete(gcs, uid_obj, (old_row or {}).get("daten"))
    _access_guard().guard_delete(gcs, table_name)
    if gcs is not None and _access_data().applies(gcs, table_name):
        old_row = await db.get_by_uid(uid_obj)
        await _access_data().guard_write(
            table=table_name, uid=uid_obj, old_daten=(old_row or {}).get("daten"), new_daten=None, gcs=gcs, system_pool=resolved_system_pool)
    result = await db.delete(uid_obj, soft_delete=soft_delete)
    _access_guard().after_write(table_name)
    if result:
        await _access_index().after_delete(table_name, uid_obj, system_pool=resolved_system_pool, mandant_pool=resolved_mandant_pool)
    return result
