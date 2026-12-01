"""The cross-partner duplicate rule — PBMS's side of C1.

Exercises the decision logic against a real SQLite database carrying the same
ledger shape, so the SQL actually runs. No PBMS runtime is needed.
"""

import importlib.util
import pathlib
import sys
from dataclasses import dataclass
from datetime import datetime

import pytest
from sqlalchemy import Column, DateTime, MetaData, Numeric, String, Table, create_engine, insert

REPO = pathlib.Path(__file__).resolve().parent.parent
ADAPTERS = REPO / "extensions" / "registry-adapters" / "src" / "openg2p_bg_task_registry_adapters"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# duplicate_rule imports .engine and .models; load it with a stub package so the
# relative imports resolve without pulling in the PBMS runtime.
@pytest.fixture(scope="module")
def rule_module(tmp_path_factory):
    import types

    pkg = types.ModuleType("rpcms_adapters_stub")
    pkg.__path__ = [str(ADAPTERS)]
    sys.modules["rpcms_adapters_stub"] = pkg

    engine_stub = types.ModuleType("rpcms_adapters_stub.engine")
    models_stub = types.ModuleType("rpcms_adapters_stub.models")
    ledger_stub = types.ModuleType("rpcms_adapters_stub.models.register_assistance_ledger")
    sys.modules["rpcms_adapters_stub.engine"] = engine_stub
    sys.modules["rpcms_adapters_stub.models"] = models_stub
    sys.modules["rpcms_adapters_stub.models.register_assistance_ledger"] = ledger_stub

    # A standalone mapping of the ledger with the same columns the rule reads.
    md = MetaData()
    ledger = Table(
        "g2p_register_assistance_ledger", md,
        Column("internal_record_id", String, primary_key=True),
        Column("functional_record_id", String),
        Column("household_progres_id", String),
        Column("assistance_type", String),
        Column("cycle_code", String),
        Column("partner_functional_id", String),
        Column("value_ugx", Numeric(18, 2)),
        Column("handover_at", DateTime),
        Column("sync_status", String),
    )

    class Ledger:
        pass

    from sqlalchemy.orm import registry as sa_registry
    sa_registry().map_imperatively(Ledger, ledger)
    ledger_stub.G2PRegisterAssistanceLedger = Ledger

    db = tmp_path_factory.mktemp("dup") / "ledger.sqlite"
    eng = create_engine(f"sqlite:///{db}")
    md.create_all(eng)

    from sqlalchemy.orm import sessionmaker
    Session = sessionmaker(bind=eng)
    engine_stub.sync_session = lambda connection: Session()

    with eng.begin() as conn:
        conn.execute(insert(ledger), [
            # Another partner already gave cash-for-food in March 2026.
            dict(internal_record_id="1", functional_record_id="DST-WNRP-0302-0188",
                 household_progres_id="UGA-00419907", assistance_type="CASH_FOR_FOOD",
                 cycle_code="2026-03", partner_functional_id="WNRP",
                 value_ugx=150000, handover_at=datetime(2026, 3, 2, 10, 0),
                 sync_status="SYNCED"),
            # Same household, DIFFERENT cycle - not a duplicate.
            dict(internal_record_id="2", functional_record_id="DST-WNRP-0202-0101",
                 household_progres_id="UGA-00419907", assistance_type="CASH_FOR_FOOD",
                 cycle_code="2026-02", partner_functional_id="WNRP",
                 value_ugx=150000, handover_at=datetime(2026, 2, 2, 10, 0),
                 sync_status="SYNCED"),
            # Captured offline, not yet synced - invisible to the decision.
            dict(internal_record_id="3", functional_record_id="DST-NHU-0304-0210",
                 household_progres_id="UGA-00431145", assistance_type="CASH_FOR_FOOD",
                 cycle_code="2026-03", partner_functional_id="NHU",
                 value_ugx=150000, handover_at=datetime(2026, 3, 4, 9, 0),
                 sync_status="PENDING"),
        ])

    return _load("rpcms_adapters_stub.duplicate_rule", ADAPTERS / "duplicate_rule.py")


MARY = "UGA-00423318"
DUPLICATE_HH = "UGA-00419907"
OFFLINE_HH = "UGA-00431145"


def test_rule_is_off_unless_both_halves_of_the_key_are_configured(rule_module):
    assert rule_module.CrossPartnerDuplicateRule("CASH_FOR_FOOD", "").configured is False
    assert rule_module.CrossPartnerDuplicateRule("", "2026-03").configured is False
    assert rule_module.CrossPartnerDuplicateRule("CASH_FOR_FOOD", "2026-03").configured is True


def test_unconfigured_rule_excludes_nobody(rule_module):
    rule = rule_module.CrossPartnerDuplicateRule("", "")
    out = rule.evaluate(None, [MARY, DUPLICATE_HH])
    assert out.excluded_ids == set()


def test_mary_poni_passes(rule_module):
    rule = rule_module.CrossPartnerDuplicateRule("CASH_FOR_FOOD", "2026-03")
    out = rule.evaluate(None, [MARY])
    assert out.excluded_ids == set()
    assert out.findings == []


def test_household_already_served_by_another_partner_is_blocked(rule_module):
    rule = rule_module.CrossPartnerDuplicateRule("CASH_FOR_FOOD", "2026-03")
    out = rule.evaluate(None, [MARY, DUPLICATE_HH])
    assert out.excluded_ids == {DUPLICATE_HH}
    finding = out.findings[0]
    assert finding.partner_functional_id == "WNRP"
    assert finding.ledger_record_id == "DST-WNRP-0302-0188"
    assert finding.value_ugx == "150000.00"
    msg = finding.referral_message("CASH_FOR_FOOD", "2026-03")
    assert "WNRP" in msg and "settlement commandant" in msg


def test_a_different_cycle_is_not_a_duplicate(rule_module):
    """The cycle is part of the key: February does not block March."""
    rule = rule_module.CrossPartnerDuplicateRule("CASH_FOR_FOOD", "2026-04")
    assert rule.evaluate(None, [DUPLICATE_HH]).excluded_ids == set()


def test_a_different_assistance_type_is_not_a_duplicate(rule_module):
    rule = rule_module.CrossPartnerDuplicateRule("NFI_KIT", "2026-03")
    assert rule.evaluate(None, [DUPLICATE_HH]).excluded_ids == set()


def test_unsynced_records_do_not_block_but_make_the_answer_provisional(rule_module):
    """Q8: an offline record is invisible nationally. It must not silently
    block, and it must not silently be ignored either."""
    rule = rule_module.CrossPartnerDuplicateRule("CASH_FOR_FOOD", "2026-03")
    out = rule.evaluate(None, [OFFLINE_HH])
    assert out.excluded_ids == set()
    assert out.unsynced_count == 1
    assert out.is_provisional is True


def test_a_clean_result_with_no_pending_rows_is_not_provisional(rule_module):
    rule = rule_module.CrossPartnerDuplicateRule("CASH_FOR_FOOD", "2026-03")
    out = rule.evaluate(None, [MARY])
    assert out.is_provisional is False
