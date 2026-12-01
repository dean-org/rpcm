"""The two Gen 1 ideas folded in: idempotency and the referral record.

See docs/gen1-reuse-notes.md §1.1, §1.2, §1.3.
"""

import sys
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import UniqueConstraint

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from openg2p_registry_refugee_extension.register_domain.models import (  # noqa: E402
    DetectionEnum,
    G2PRegisterAssistanceLedger,
    G2PRegisterAssistanceReferral,
    ReferralStateEnum,
)
from openg2p_registry_refugee_extension.register_domain.services import (  # noqa: E402
    AssistanceReferralService,
    DuplicateCheckResult,
)

DUP_KEY = ("household_progres_id", "assistance_type", "cycle_code")
IDEMPOTENCY_KEY = ("client_event_uuid",)


def _uniques(model):
    return {
        tuple(c.name for c in uc.columns): uc.name
        for uc in model.__table__.constraints
        if isinstance(uc, UniqueConstraint)
    }


# ----------------------------------------------- 1.1 offline idempotency
def test_ledger_has_TWO_separate_unique_constraints():
    """The duplicate key and the idempotency key answer different questions
    and must not be conflated."""
    u = _uniques(G2PRegisterAssistanceLedger)
    assert DUP_KEY in u, "the national duplicate key is missing"
    assert IDEMPOTENCY_KEY in u, "client_event_uuid needs its own UNIQUE constraint"
    assert u[DUP_KEY] != u[IDEMPOTENCY_KEY]


def test_client_event_uuid_is_not_part_of_the_duplicate_key():
    """If it were, every retry would look like a fresh handover and the
    duplicate rule would never fire."""
    assert "client_event_uuid" not in DUP_KEY


def test_client_event_uuid_is_nullable():
    """Records created server-side (not from a device) have no device UUID.
    NULLs do not collide in a Postgres UNIQUE index, so this is safe."""
    assert G2PRegisterAssistanceLedger.__table__.c["client_event_uuid"].nullable is True


def test_capture_mode_is_distinct_from_sync_status():
    cols = set(G2PRegisterAssistanceLedger.__table__.c.keys())
    assert {"capture_mode", "sync_status"} <= cols


# ------------------------------------------- distinguishing retry from dup
@pytest.mark.parametrize(
    "constraint, is_retry",
    [
        ("uq_refugee_assistance_client_event_uuid", True),
        ("uq_refugee_assistance_household_type_cycle", False),
        (None, False),
        ("", False),
    ],
)
def test_a_retried_sync_is_never_mistaken_for_double_dipping(constraint, is_retry):
    """Both surface as an IntegrityError. Treating a retry as double-dipping
    would accuse a partner of fraud for a flaky network."""
    assert AssistanceReferralService.is_retry_not_duplicate(constraint) is is_retry


# ------------------------------------------------ 1.2 / 1.3 the referral
def test_referral_records_the_precheck_path():
    result = DuplicateCheckResult(
        is_duplicate=True,
        household_progres_id="UGA-00419907",
        assistance_type="CASH_FOR_FOOD",
        cycle_code="2026-03",
        existing_partner_id="WNRP",
        existing_record_id="DST-WNRP-0302-0188",
    )
    r = AssistanceReferralService().from_precheck(
        result, attempted_partner_id="NHU", attempted_by="Emmanuel Taban",
        value_ugx_avoided=Decimal("150000.00"), adapter_mode="MOCK",
    )
    assert r.detection == DetectionEnum.PRECHECK.value
    assert r.state == ReferralStateEnum.OPEN.value
    assert r.conflicting_partner_id == "WNRP"
    assert r.conflicting_ledger_record_id == "DST-WNRP-0302-0188"
    assert r.attempted_partner_id == "NHU"
    assert r.value_ugx_avoided == Decimal("150000.00")
    assert r.adapter_mode == "MOCK"


def test_referral_records_the_RACE_path():
    """The case that is easy to lose: the pre-check passed, the database
    constraint rejected the insert, and the commandant must still be told."""
    r = AssistanceReferralService().from_race(
        "UGA-00419907", "CASH_FOR_FOOD", "2026-03",
        attempted_partner_id="NHU", attempted_by="Emmanuel Taban",
        value_ugx_avoided=Decimal("150000.00"),
        conflicting_ledger_record_id="DST-WNRP-0302-0188",
        conflicting_partner_id="WNRP",
    )
    assert r.detection == DetectionEnum.RACE.value
    assert r.state == ReferralStateEnum.OPEN.value
    assert r.household_progres_id == "UGA-00419907"


def test_from_precheck_refuses_a_clean_result():
    clean = DuplicateCheckResult(
        is_duplicate=False, household_progres_id="UGA-00423318",
        assistance_type="CASH_FOR_FOOD", cycle_code="2026-03",
    )
    with pytest.raises(ValueError):
        AssistanceReferralService().from_precheck(clean)


def test_every_referral_starts_OPEN_and_can_be_closed():
    assert [e.value for e in ReferralStateEnum] == ["OPEN", "REVIEWED", "DISMISSED"]


def test_referral_table_has_no_unique_constraint_on_the_duplicate_key():
    """One household can be blocked more than once - by different partners, or
    in different cycles. Referrals must not collide."""
    assert DUP_KEY not in _uniques(G2PRegisterAssistanceReferral)


def test_referral_carries_the_avoided_value_for_national_reporting():
    assert "value_ugx_avoided" in G2PRegisterAssistanceReferral.__table__.c.keys()
