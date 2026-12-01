"""Pydantic schemas for the NGO Partner register.

WHY THESE EXIST
  The platform resolves three classes per register by name:
      G2PRegisterSchema{Mnemonic}
      G2PRegisterHistorySchema{Mnemonic}
      G2PIntakeFormSchema{Mnemonic}
  from `openg2p_registry_extensions.register_domain.schemas`. Without them,
  saving an intake form fails with SYS-ERR-001 and the log line
  "No module named 'openg2p_registry_extensions.register_domain.schemas'".

  The field list must mirror the SQLAlchemy model in ../models/ngo_partner.py.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from openg2p_registry_core.schemas import (
    G2PGeoHistorySchema,
    G2PGeoSchema,
    G2PIntakeFormSchemaBase,
    G2PRegisterBaseSchema,
    G2PRegisterHistorySchema,
)


class G2PSchemaNGOPartner:
    organisation_name: Optional[str] = None
    country_director: Optional[str] = None
    contact_person: Optional[str] = None
    contact_email: Optional[str] = None

    # Statutory registration, verified against URSB and the NGO Bureau.
    ursb_registration_no: Optional[str] = None
    ursb_verified: Optional[bool] = None
    ursb_check_reference: Optional[str] = None
    ursb_checked_at: Optional[datetime] = None
    ngo_bureau_permit_no: Optional[str] = None
    ngo_bureau_verified: Optional[bool] = None
    ngo_bureau_check_reference: Optional[str] = None
    ngo_bureau_checked_at: Optional[datetime] = None
    permit_expiry_date: Optional[date] = None
    compliance_status: Optional[str] = None
    validation_status: Optional[str] = None
    validated_by: Optional[str] = None
    validated_at: Optional[datetime] = None
    validation_note: Optional[str] = None

    # Where the partner may operate.
    operating_region: Optional[str] = None
    operating_districts: Optional[str] = None
    operating_settlements: Optional[str] = None
    operating_zones: Optional[str] = None
    sectors: Optional[str] = None

    # The MoU is what clears a partner to operate.
    mou_reference: Optional[str] = None
    mou_status: Optional[str] = None
    mou_signed_at: Optional[datetime] = None
    mou_signed_by: Optional[str] = None
    mou_sign_requested: Optional[bool] = None
    mou_valid_from: Optional[date] = None
    mou_valid_to: Optional[date] = None
    mou_document_id: Optional[str] = None
    mou_document_sha256: Optional[str] = None
    mou_budget_ugx: Optional[Decimal] = None


class G2PRegisterSchemaNGOPartner(
    G2PRegisterBaseSchema, G2PGeoSchema, G2PSchemaNGOPartner
):
    """The NGO partner register record."""


class G2PRegisterHistorySchemaNGOPartner(
    G2PRegisterHistorySchema, G2PGeoHistorySchema, G2PSchemaNGOPartner
):
    """A past version of an NGO partner record."""


class G2PIntakeFormSchemaNGOPartner(
    G2PIntakeFormSchemaBase, G2PRegisterBaseSchema, G2PGeoSchema, G2PSchemaNGOPartner
):
    """The NGO partner intake form submission."""
