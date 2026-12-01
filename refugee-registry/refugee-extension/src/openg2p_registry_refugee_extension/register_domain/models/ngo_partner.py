"""NGOPartner — the partner organisation register (demo steps 1 and 2).

OPEN QUESTION (docs/DECISIONS.md): the workflow puts the partner record in the
Registry, but PBMS already has `g2p.agency`. Holding it here keeps the partner
beside the assistance ledger that references it, and keeps PBMS optional. If OPM
rules the other way this register becomes a read-only projection of g2p.agency.

Both verification sources are MOCK in the demo: URSB (Uganda Registration
Services Bureau) and the NGO Bureau. Each check writes its outcome, reference
and timestamp here, exactly as a real connector would.
"""

from openg2p_registry_core.models import (
    G2PGeo,
    G2PGeoHistory,
    G2PRegister,
    G2PRegisterHistory,
)
from openg2p_registry_core.models.g2p_intake_form import G2PIntakeForm
from sqlalchemy import Boolean, Date, DateTime, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column


class G2PNGOPartner:
    """`functional_record_id` carries the RPCMS partner reference, e.g. 'PRT-2026-0187'."""

    organisation_name: Mapped[str] = mapped_column(String, nullable=True, index=True)

    # --- statutory registration (verified against MOCK URSB) ----------------
    ursb_registration_no: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="Uganda Registration Services Bureau number, e.g. '80020003318742'.",
    )
    ursb_verified: Mapped[bool] = mapped_column(Boolean, nullable=True, default=False)
    ursb_check_reference: Mapped[str] = mapped_column(String, nullable=True)
    ursb_checked_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)

    # --- NGO Bureau permit (verified against MOCK NGO Bureau) ---------------
    ngo_bureau_permit_no: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="NGO Bureau permit, e.g. 'NGO/PMT/2025/4418'.",
    )
    ngo_bureau_verified: Mapped[bool] = mapped_column(Boolean, nullable=True, default=False)
    ngo_bureau_check_reference: Mapped[str] = mapped_column(String, nullable=True)
    ngo_bureau_checked_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)
    permit_expiry_date: Mapped[Date] = mapped_column(
        Date, nullable=True, index=True,
        comment="Drives the renewal reminder. Demo step 1 alerts 60 days before.",
    )

    # --- overall compliance -------------------------------------------------
    compliance_status: Mapped[str] = mapped_column(
        String, nullable=True, index=True, default="NOT_CHECKED",
        comment="ComplianceStatusEnum, derived from the two checks above and the permit expiry.",
    )

    # --- OPM validation (workflow step 3) ----------------------------------
    # The URSB / NGO Bureau checks above are EVIDENCE. Validation is the
    # reviewer's DECISION, taken with that evidence on screen. Only a VALIDATED
    # partner may sign an MoU, and only a VALIDATED partner with a SIGNED MoU
    # may be linked to a programme. Server-owned: ignored if a form submits it.
    validation_status: Mapped[str] = mapped_column(
        String, nullable=True, index=True, default="PENDING",
        comment="ValidationStatusEnum: PENDING | VALIDATED | REJECTED.",
    )
    validated_by: Mapped[str] = mapped_column(String, nullable=True)
    validated_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)
    validation_note: Mapped[str] = mapped_column(Text, nullable=True)

    # --- where they may operate ---------------------------------------------
    # CODES, derived from the Master Data geo hierarchy picked on the form
    # (geo_lowest_level_value_id + geo_code_hierarchy_json, from G2PGeo).
    operating_region: Mapped[str] = mapped_column(String, nullable=True)
    operating_districts: Mapped[str] = mapped_column(String, nullable=True)
    operating_settlements: Mapped[str] = mapped_column(String, nullable=True, index=True)
    operating_zones: Mapped[str] = mapped_column(
        String, nullable=True,
        comment="Feeds the service-point overlap check in demo step 3.",
    )
    sectors: Mapped[str] = mapped_column(String, nullable=True)

    # --- MoU (demo step 2) ---------------------------------------------------
    mou_reference: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="e.g. 'OPM/DoR/NHU/2026/014'.",
    )
    mou_status: Mapped[str] = mapped_column(
        String, nullable=True, index=True, default="DRAFT",
        comment="MoUStatusEnum. ASSUMPTION: no project may be created before "
        "SIGNED, and the budget is locked after SIGNED. Flagged in the demo.",
    )
    mou_signed_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)
    mou_sign_requested: Mapped[bool] = mapped_column(
        Boolean, nullable=True, default=False,
        comment="'Sign MoU (demo)' ticked on a change request. Applied and cleared "
        "on approval by the NGOPartner domain service; never stays True.",
    )
    mou_signed_by: Mapped[str] = mapped_column(
        String, nullable=True,
        comment="Who signed. DEMO signing only - no UGPass integration.",
    )
    mou_valid_from: Mapped[Date] = mapped_column(Date, nullable=True)
    mou_valid_to: Mapped[Date] = mapped_column(Date, nullable=True)
    mou_document_id: Mapped[str] = mapped_column(
        Text, nullable=True, comment="MinIO document id of the signed PDF.",
    )
    mou_document_sha256: Mapped[str] = mapped_column(
        String, nullable=True,
        comment="Document fingerprint carried in the MOCK UGPass verification QR.",
    )
    mou_budget_ugx: Mapped[Numeric] = mapped_column(
        Numeric(18, 2), nullable=True,
        comment="Agreed project value. Locked once mou_status = SIGNED.",
    )

    country_director: Mapped[str] = mapped_column(String, nullable=True)
    contact_person: Mapped[str] = mapped_column(String, nullable=True)
    contact_email: Mapped[str] = mapped_column(String, nullable=True)


class G2PRegisterNGOPartner(G2PRegister, G2PGeo, G2PNGOPartner):
    __tablename__ = "g2p_register_ngo_partners"

    def get_search_text_fields(self) -> list[str]:
        return [
            self.organisation_name or "",
            self.ursb_registration_no or "",
            self.ngo_bureau_permit_no or "",
        ]

    def get_record_name_fields(self) -> list[str]:
        return [self.organisation_name or ""]


class G2PRegisterHistoryNGOPartner(G2PRegisterHistory, G2PGeoHistory, G2PNGOPartner):
    __tablename__ = "g2p_register_history_ngo_partners"


class G2PIntakeFormNGOPartner(G2PIntakeForm, G2PRegister, G2PGeo, G2PNGOPartner):
    __tablename__ = "g2p_intake_form_ngo_partners"

    def get_search_text_fields(self) -> list[str]:
        return [self.organisation_name or "", self.ursb_registration_no or ""]

    def get_record_name_fields(self) -> list[str]:
        return [self.organisation_name or ""]
