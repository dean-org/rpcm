"""Structural tests on the RPCMS registers themselves.

These import the real SQLAlchemy models against the real
`openg2p_registry_core` base classes, so they check what actually reaches the
database rather than what the source looks like.
"""

import sys
from pathlib import Path

import pytest
from sqlalchemy import UniqueConstraint

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from openg2p_registry_refugee_extension.register_domain.models import (  # noqa: E402
    G2PIntakeFormAssistanceLedger,
    G2PRegisterAssistanceLedger,
    G2PRegisterHistoryAssistanceLedger,
    G2PRegisterIdRenewalRequest,
    G2PRegisterNGOPartner,
    G2PRegisterRefugeeHousehold,
    G2PRegisterSelfRelianceSurvey,
)

DUPLICATE_KEY = ("household_progres_id", "assistance_type", "cycle_code")


def _unique_constraints(model):
    return [c for c in model.__table__.constraints if isinstance(c, UniqueConstraint)]


# --------------------------------------------------------------- the ledger
def test_ledger_enforces_the_national_duplicate_key_in_the_database():
    """The rule must be a DB constraint, not application code (D20)."""
    cols = {
        tuple(c.name for c in uc.columns) for uc in _unique_constraints(G2PRegisterAssistanceLedger)
    }
    assert DUPLICATE_KEY in cols, (
        f"g2p_register_assistance_ledger must carry UNIQUE{DUPLICATE_KEY}; found {cols}"
    )


@pytest.mark.parametrize(
    "model", [G2PRegisterHistoryAssistanceLedger, G2PIntakeFormAssistanceLedger]
)
def test_history_and_intake_form_do_NOT_carry_the_constraint(model):
    """History repeats the key across versions; drafts may legitimately collide
    until one is approved (D20)."""
    cols = {tuple(c.name for c in uc.columns) for uc in _unique_constraints(model)}
    assert DUPLICATE_KEY not in cols, f"{model.__tablename__} must not carry the duplicate key"


def test_duplicate_key_is_protected_against_nulls():
    """PostgreSQL treats NULLs as distinct in a UNIQUE index, so a NULL in any
    key column would silently defeat the duplicate rule.

    The columns themselves are nullable, because the intake-form and history
    tables share the same mixin and a draft is partial by nature. The REGISTER
    table therefore carries a CHECK instead.
    """
    from sqlalchemy import CheckConstraint

    checks = [
        c for c in G2PRegisterAssistanceLedger.__table__.constraints
        if isinstance(c, CheckConstraint)
    ]
    names = {c.name for c in checks}
    assert "ck_refugee_assistance_duplicate_key_complete" in names, (
        f"the ledger must CHECK that the duplicate key is complete; found {names}"
    )
    body = " ".join(str(c.sqltext) for c in checks)
    for col in DUPLICATE_KEY:
        assert col in body, f"{col} is not covered by the CHECK"


def test_intake_form_columns_are_nullable_so_partial_drafts_save():
    """Each form SECTION saves independently. A NOT NULL column in one section
    makes saving a DIFFERENT section fail - which is how
    'organisation_name violates not-null constraint' appeared when only the
    registration section was submitted."""
    for model in (G2PIntakeFormAssistanceLedger,):
        for name in DUPLICATE_KEY:
            assert model.__table__.c[name].nullable is True, (
                f"{model.__tablename__}.{name} must be nullable for partial drafts"
            )


def test_ledger_carries_gps_for_the_handover_record():
    t = G2PRegisterAssistanceLedger.__table__
    assert {"latitude", "longitude"} <= set(t.c.keys())


# ------------------------------------------------- the privacy design rules
def test_refugee_household_holds_no_progres_profile_data():
    """ProGres v4 is authentication only: no profile is copied (D6)."""
    forbidden = {
        "name", "given_name", "family_name", "full_name", "photo", "photograph",
        "date_of_birth", "dob", "sex", "gender", "nationality", "legal_status",
        "protection_status", "case_history", "biometric", "biometric_template",
    }
    present = forbidden & set(G2PRegisterRefugeeHousehold.__table__.c.keys())
    assert not present, f"RefugeeHousehold must not hold ProGres profile data: {present}"


def test_household_member_register_is_a_child_table_with_no_progres_data():
    """D18 revisited (client request, Nov 2026): members are captured by the
    partner. Still nothing that could only have come from ProGres v4."""
    from openg2p_registry_refugee_extension.register_domain.models import (
        G2PRegisterHouseholdMember,
    )

    cols = set(G2PRegisterHouseholdMember.__table__.c.keys())
    assert {"link_internal_record_id", "household_progres_id", "member_name", "sex",
            "age", "relationship_to_head"} <= cols
    forbidden = {"photo", "photograph", "date_of_birth", "nationality", "legal_status",
                 "protection_status", "case_history", "biometric", "biometric_template",
                 "progres_individual_id"}
    assert not (forbidden & cols)


def test_ledger_has_no_payment_or_disbursement_columns():
    """RPCMS records assistance. It does not pay (D5)."""
    cols = set(G2PRegisterAssistanceLedger.__table__.c.keys())
    forbidden = {
        "payment_id", "disbursement_id", "account_number", "bank_code",
        "payment_status", "entitlement_id", "envelope_id", "batch_id",
    }
    assert not (forbidden & cols)


# ----------------------------------------------------------- table wiring
@pytest.mark.parametrize(
    "model, table",
    [
        (G2PRegisterRefugeeHousehold, "g2p_register_refugee_households"),
        (G2PRegisterNGOPartner, "g2p_register_ngo_partners"),
        (G2PRegisterAssistanceLedger, "g2p_register_assistance_ledger"),
        (G2PRegisterSelfRelianceSurvey, "g2p_register_self_reliance_surveys"),
        (G2PRegisterIdRenewalRequest, "g2p_register_id_renewal_requests"),
    ],
)
def test_table_names(model, table):
    assert model.__tablename__ == table


def test_geo_columns_come_from_the_master_data_mixin():
    """C2: geo_lowest_level_value_id is the authority, not the derived strings."""
    cols = set(G2PRegisterRefugeeHousehold.__table__.c.keys())
    assert "geo_lowest_level_value_id" in cols
    assert "geo_code_hierarchy_json" in cols
