"""Schemas for the self-reliance survey and the ID renewal request."""

from datetime import date, datetime
from typing import Optional

from openg2p_registry_core.schemas import (
    G2PIntakeFormSchemaBase,
    G2PRegisterBaseSchema,
    G2PRegisterHistorySchema,
)


class G2PSchemaSelfRelianceSurvey:
    household_progres_id: Optional[str] = None
    survey_round: Optional[str] = None
    surveyed_on: Optional[date] = None

    main_food_source: Optional[str] = None
    has_income_source: Optional[bool] = None
    income_source_description: Optional[str] = None
    children_in_school: Optional[int] = None
    savings_group_member: Optional[bool] = None

    # ILLUSTRATIVE PLACEHOLDER - not an agreed OPM measure. The formula
    # version is stamped so rounds scored differently are never compared.
    self_reliance_index: Optional[int] = None
    index_formula_version: Optional[str] = None
    sync_status: Optional[str] = None


class G2PRegisterSchemaSelfRelianceSurvey(
    G2PRegisterBaseSchema, G2PSchemaSelfRelianceSurvey
):
    """One survey round for one household."""


class G2PRegisterHistorySchemaSelfRelianceSurvey(
    G2PRegisterHistorySchema, G2PSchemaSelfRelianceSurvey
):
    """A past version of a survey round."""


class G2PIntakeFormSchemaSelfRelianceSurvey(
    G2PIntakeFormSchemaBase, G2PRegisterBaseSchema, G2PSchemaSelfRelianceSurvey
):
    """A survey submitted through an intake form."""


class G2PSchemaIdRenewalRequest:
    household_progres_id: Optional[str] = None
    id_expiry_date: Optional[date] = None
    status: Optional[str] = None
    flagged_at: Optional[datetime] = None
    appointment_at: Optional[datetime] = None
    appointment_location: Optional[str] = None
    closed_at: Optional[datetime] = None
    # ProGres does not notify RPCMS when a renewal completes, so an OPM
    # officer closes the request by hand.
    closed_by: Optional[str] = None
    notification_log: Optional[str] = None


class G2PRegisterSchemaIdRenewalRequest(
    G2PRegisterBaseSchema, G2PSchemaIdRenewalRequest
):
    """An ID renewal request."""


class G2PRegisterHistorySchemaIdRenewalRequest(
    G2PRegisterHistorySchema, G2PSchemaIdRenewalRequest
):
    """A past version of a renewal request."""


class G2PIntakeFormSchemaIdRenewalRequest(
    G2PIntakeFormSchemaBase, G2PRegisterBaseSchema, G2PSchemaIdRenewalRequest
):
    """A renewal request submitted through an intake form."""
