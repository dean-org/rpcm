"""Schemas for the shared assistance ledger and its referrals."""

from datetime import datetime
from decimal import Decimal
from typing import Optional

from openg2p_registry_core.schemas import (
    G2PGeoHistorySchema,
    G2PGeoSchema,
    G2PIntakeFormSchemaBase,
    G2PRegisterBaseSchema,
    G2PRegisterHistorySchema,
)


class G2PSchemaAssistanceLedger:
    # The national duplicate key.
    household_progres_id: Optional[str] = None
    assistance_type: Optional[str] = None
    cycle_code: Optional[str] = None

    partner_functional_id: Optional[str] = None
    project_reference: Optional[str] = None
    value_ugx: Optional[Decimal] = None

    handover_at: Optional[datetime] = None
    officer_name: Optional[str] = None
    distribution_point: Optional[str] = None
    settlement: Optional[str] = None
    zone: Optional[str] = None
    progres_auth_reference: Optional[str] = None

    # Offline capture. client_event_uuid is the idempotency key: a retried sync
    # collides on it and must be recognised as a retry, not double-dipping.
    client_event_uuid: Optional[str] = None
    capture_mode: Optional[str] = None
    sync_status: Optional[str] = None
    captured_offline_at: Optional[datetime] = None
    synced_at: Optional[datetime] = None


class G2PRegisterSchemaAssistanceLedger(
    G2PRegisterBaseSchema, G2PGeoSchema, G2PSchemaAssistanceLedger
):
    """One handover, recorded once, visible to every partner."""


class G2PRegisterHistorySchemaAssistanceLedger(
    G2PRegisterHistorySchema, G2PGeoHistorySchema, G2PSchemaAssistanceLedger
):
    """A past version of a ledger row."""


class G2PIntakeFormSchemaAssistanceLedger(
    G2PIntakeFormSchemaBase, G2PRegisterBaseSchema, G2PGeoSchema,
    G2PSchemaAssistanceLedger,
):
    """An assistance record submitted through an intake form."""


class G2PSchemaAssistanceReferral:
    household_progres_id: Optional[str] = None
    assistance_type: Optional[str] = None
    cycle_code: Optional[str] = None

    attempted_partner_id: Optional[str] = None
    attempted_project_reference: Optional[str] = None
    attempted_by: Optional[str] = None
    attempted_at: Optional[datetime] = None
    attempted_client_event_uuid: Optional[str] = None

    conflicting_ledger_record_id: Optional[str] = None
    conflicting_partner_id: Optional[str] = None
    conflicting_handover_at: Optional[datetime] = None

    # PRECHECK (found before insert) or RACE (the database constraint caught it).
    detection: Optional[str] = None
    detected_at: Optional[datetime] = None
    value_ugx_avoided: Optional[Decimal] = None

    state: Optional[str] = None
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    notes: Optional[str] = None
    adapter_mode: Optional[str] = None


class G2PRegisterSchemaAssistanceReferral(
    G2PRegisterBaseSchema, G2PSchemaAssistanceReferral
):
    """A blocked duplicate attempt, referred for review."""


class G2PRegisterHistorySchemaAssistanceReferral(
    G2PRegisterHistorySchema, G2PSchemaAssistanceReferral
):
    """A past version of a referral."""


class G2PIntakeFormSchemaAssistanceReferral(
    G2PIntakeFormSchemaBase, G2PRegisterBaseSchema, G2PSchemaAssistanceReferral
):
    """A referral submitted through an intake form."""
