"""Pydantic schemas for the Refugee Household register.

The ProGres ID is an IDENTIFIER ONLY. There is deliberately no field here for
a name, photograph, date of birth, sex, nationality, legal status or case
history — refugees have not consented to their ProGres data being shared, so
the integration is authentication, not eKYC. Adding such a field is a POLICY
decision, not a technical one.
"""

from datetime import date
from typing import Optional

from openg2p_registry_core.schemas import (
    G2PGeoHistorySchema,
    G2PGeoSchema,
    G2PIntakeFormSchemaBase,
    G2PRegisterBaseSchema,
    G2PRegisterHistorySchema,
)


class G2PSchemaRefugeeHousehold:
    progres_id: Optional[str] = None
    id_expiry_date: Optional[date] = None

    # Composition, given to RPCMS directly - never copied from ProGres.
    household_size: Optional[int] = None
    number_of_children: Optional[int] = None
    number_of_female_members: Optional[int] = None
    number_of_male_members: Optional[int] = None
    number_of_elderly_members: Optional[int] = None

    pmt_surveyed_on: Optional[date] = None
    main_food_source: Optional[str] = None
    has_income_source: Optional[bool] = None
    children_in_school: Optional[int] = None
    savings_group_member: Optional[bool] = None

    # Derived from the Master Data geo hierarchy; not authoritative.
    region: Optional[str] = None
    programmes: Optional[str] = None
    programme_code: Optional[str] = None  # superseded, not read
    registered_by_partner: Optional[str] = None
    settlement: Optional[str] = None
    zone: Optional[str] = None
    village: Optional[str] = None
    district: Optional[str] = None

    # The last ProGres answer: outcome, reference and time. Nothing else.
    last_auth_outcome: Optional[str] = None
    last_auth_reference: Optional[str] = None
    last_auth_at: Optional[date] = None


class G2PRegisterSchemaRefugeeHousehold(
    G2PRegisterBaseSchema, G2PGeoSchema, G2PSchemaRefugeeHousehold
):
    """The refugee household register record."""


class G2PRegisterHistorySchemaRefugeeHousehold(
    G2PRegisterHistorySchema, G2PGeoHistorySchema, G2PSchemaRefugeeHousehold
):
    """A past version of a refugee household record."""


class G2PIntakeFormSchemaRefugeeHousehold(
    G2PIntakeFormSchemaBase, G2PRegisterBaseSchema, G2PGeoSchema,
    G2PSchemaRefugeeHousehold,
):
    """The refugee household intake form submission."""
