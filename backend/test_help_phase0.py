"""Hilfe und Tooltips, Phase 0: Policy, Tabellen, Rollen und Rechte (docs/specs/PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Regel 1.27)."""
import asyncio
import json
import re
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

from app.core import access_records as ar  # noqa: E402
from app.core import dialog_frame_helpers as helpers  # noqa: E402
from app.core import help_policy  # noqa: E402
from app.core.mandant_db_maintenance import STANDARD_MANDANT_TABLES  # noqa: E402
from app.core.pdvm_table_schema import PDVM_SYSTEM_TABLES  # noqa: E402
import seed_access_v1 as seed  # noqa: E402

CONFIG = Path(__file__).resolve().parent / "config"


def test_help_policy_is_consistent_with_the_i18n_policy():
    assert help_policy.check_consistency() == []
    assert help_policy.languages() == ["DE-DE", "EN-US"]  # kein Italienisch (Entscheidung 2026-12-06)
    assert help_policy.help_language("en") == "EN-US" and help_policy.help_language("de") == "DE-DE"
    assert help_policy.help_language("it") == "DE-DE"  # nicht angeboten: Standardsprache


def test_help_policy_defines_the_block_types_limits_and_images():
    policy = help_policy.policy()
    assert set(policy["block_types"]) == {"h1", "h2", "h3", "p", "note", "important", "warning", "tip", "ul", "ol", "image", "code", "divider"}
    assert policy["block_types"]["p"]["variants"] == ["normal", "lead", "small"]
    assert re.match(help_policy.limit("block_id_pattern"), "b1") and not re.match(help_policy.limit("block_id_pattern"), "B 1")
    assert help_policy.limit("max_tooltip_chars") == 200 and help_policy.limit("max_blocks") == 200
    assert policy["images"]["formats"] == ["png", "svg"] and policy["images"]["png_max_bytes"] > 64 * 1024  # groesser als bei Icons
    assert set(policy["target_types"]["help"]) == {"control", "frame", "frame_tab", "view", "dialog", "app", "menu", "chapter"}
    assert set(policy["target_types"]["tooltip"]) == {"menu_item", "action"}


def test_the_four_tables_are_registered_everywhere():
    tables = help_policy.all_tables()
    assert tables == ["sys_beschreibungen", "msy_beschreibungen", "sys_tooltipdaten", "msy_tooltipdaten"]
    assert {"sys_beschreibungen", "sys_tooltipdaten"} <= set(PDVM_SYSTEM_TABLES)
    assert {"msy_beschreibungen", "msy_tooltipdaten"} <= set(STANDARD_MANDANT_TABLES)
    for name in ("i18n_translation_mode_per_table_v1.json", "i18n_language_release_model_v1.json"):
        assert set(tables) <= set(json.loads((CONFIG / name).read_text(encoding="utf-8"))["in_scope_tables"])
    modes = json.loads((CONFIG / "i18n_translation_mode_per_table_v1.json").read_text(encoding="utf-8"))["assignments"]
    for table in tables:
        assert modes[table]["mode"] == "MANUAL" and modes[table]["decision_locked"] is True  # kein Uebersetzungsdienst


def test_roles_and_rights_for_help_exist_with_the_right_scopes():
    records = seed.build_records("2026340.0")
    roles = {name: daten for _, name, daten in records[ar.ROLES_TABLE]}
    rights = {name: daten for _, name, daten in records[ar.RIGHTS_TABLE]}
    assert roles["sys_hilfe"]["ROOT"]["SCOPE"] == "system" and roles["sys_hilfe"]["ROOT"]["DELEGABLE_BY"] == ["superadmin"]
    assert roles["man_hilfe"]["ROOT"]["SCOPE"] == "mandant" and set(roles["man_hilfe"]["ROOT"]["DELEGABLE_BY"]) == {"admin", "superadmin"}
    assert roles["sys_hilfe"]["RIGHTS"] == {"hilfe.system": "w"} and roles["man_hilfe"]["RIGHTS"] == {"hilfe.mandant": "w"}
    assert rights["hilfe.system"]["ROOT"]["TABLES"] == ["sys_beschreibungen", "sys_tooltipdaten"]
    assert rights["hilfe.mandant"]["ROOT"]["TABLES"] == ["msy_beschreibungen", "msy_tooltipdaten"]
    assert ar.validate_role(roles["sys_hilfe"]) == [] and ar.validate_role(roles["man_hilfe"]) == []
    assert ar.validate_right(rights["hilfe.system"]) == [] and ar.validate_right(rights["hilfe.mandant"]) == []
    assert roles["sys_hilfe"]["ROOT"]["KEY"] == help_policy.policy()["roles"]["system"]
    assert roles["man_hilfe"]["ROOT"]["KEY"] == help_policy.policy()["roles"]["mandant"]


def test_every_table_belongs_to_exactly_one_right():
    """Eine Tabelle haengt an genau einem Recht (Regel 1.26): die Hilfetabellen gehoeren nicht mehr zu `system.tabellen`."""
    owners = {}
    for key, _, tables, _ in seed.RIGHTS:
        for table in tables:
            owners.setdefault(table, []).append(key)
    for table in help_policy.all_tables():
        assert len(owners.get(table, [])) == 1, f"{table}: {owners.get(table)}"
    assert "system.tabellen" not in owners["sys_beschreibungen"]


def test_the_tooltip_resolver_reads_en_us_and_still_the_legacy_en_en_group(monkeypatch):
    key = str(uuid.uuid4())

    class FakeDb:
        def __init__(self, *a, **k):
            pass

        async def get_by_uid(self, uid):
            return {"daten": {"ROOT": {}, "EN-US": {"f": {"text": "Save"}}, "EN-EN": {"g": {"text": "Old"}}}}

    monkeypatch.setattr(helpers, "PdvmDatabase", FakeDb)
    gcs = type("G", (), {"_system_pool": None, "_mandant_pool": None})()

    def resolve(feld, gruppe):
        return asyncio.run(helpers._resolve_tooltip_text_from_ref(gcs, {"table": "sys_tooltipdaten", "key": key, "feld": feld, "gruppe": gruppe}))

    assert resolve("f", "EN-US") == "Save"
    assert resolve("g", "EN-EN") == "Old"  # Altsaetze bleiben lesbar
    assert resolve("f", "") == "Save"  # Rueckfallkette enthaelt EN-US
