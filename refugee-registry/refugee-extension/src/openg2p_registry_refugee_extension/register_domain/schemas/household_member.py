"""Schemas for HouseholdMember (see models/household_member.py for the consent note)."""

from typing import Optional

from openg2p_registry_core.schemas import (
    G2PIntakeFormSchemaBase,
    G2PRegisterBaseSchema,
    G2PRegisterHistorySchema,
)


class G2PSchemaHouseholdMember:
    household_progres_id: Optional[str] = None
    member_name: Optional[str] = None
    sex: Optional[str] = None
    age: Optional[int] = None
    relationship_to_head: Optional[str] = None


class G2PRegisterSchemaHouseholdMember(G2PRegisterBaseSchema, G2PSchemaHouseholdMember):
    """One member of a refugee household."""


class G2PRegisterHistorySchemaHouseholdMember(G2PRegisterHistorySchema, G2PSchemaHouseholdMember):
    """A past version of a member record."""


class G2PIntakeFormSchemaHouseholdMember(
    G2PIntakeFormSchemaBase, G2PRegisterBaseSchema, G2PSchemaHouseholdMember
):
    """A member submitted through an intake form."""
