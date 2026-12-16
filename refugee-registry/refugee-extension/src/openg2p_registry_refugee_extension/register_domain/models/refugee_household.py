"""RefugeeHousehold — the household RPCMS tracks assistance against.

DESIGN RULE (non-negotiable): the ProGres ID is an IDENTIFIER ONLY.
ProGres v4 is an authentication service for RPCMS: it answers "is this person
the holder of this ID, and is the record active?" and nothing else. No name,
photograph, date of birth, sex, nationality, legal status, protection or case
history is copied from ProGres into this table, because refugees have not
consented to their ProGres data being shared.

Fields below are therefore either (a) the opaque ProGres ID, (b) data the
household gives RPCMS directly, or (c) data RPCMS itself produces.
"""

from openg2p_registry_core.models import (
    G2PGeo,
    G2PGeoHistory,
    G2PRegister,
    G2PRegisterHistory,
)
from openg2p_registry_core.models.g2p_intake_form import G2PIntakeForm
from sqlalchemy import Boolean, Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column


class G2PRefugeeHousehold:
    """Shared column set for the register, its history and its intake form.

    `functional_record_id` (inherited from G2PRegister) is the household's
    own reference, HH-<year>-<number>, issued by RPCMS when the household is
    registered (register_domain/services/household_ids.py). It is already
    unique and indexed on the base model, so it is not redeclared here.

    Until 8 Dec 2026 it carried the head's ProGres ID, e.g. 'UGA-00423318', and
    households registered before then keep that reference.

    `progres_id` is the HEAD's individual ProGres ID, taken from the members
    list (each member has their own; see household_member.py). The assistance
    ledger and PBMS key on it.
    """

    # --- identity (opaque identifiers only) ---------------------------------
    progres_id: Mapped[str] = mapped_column(
        String,
        nullable=True,
        index=True,
        comment="UNHCR ProGres v4 individual ID of the head of household, from the "
        "members list. "
        "Opaque identifier. NOT a key into any data RPCMS holds about the person.",
    )
    id_expiry_date: Mapped[Date] = mapped_column(
        Date,
        nullable=True,
        index=True,
        comment="Expiry printed on the refugee ID card, read at the point of scan. "
        "RPCMS only FLAGS expiry; renewal happens in ProGres v4. Drives demo step 7.",
    )

    # --- household composition (given to RPCMS directly, not from ProGres) --
    household_size: Mapped[int] = mapped_column(Integer, nullable=True)
    number_of_children: Mapped[int] = mapped_column(Integer, nullable=True)
    number_of_female_members: Mapped[int] = mapped_column(Integer, nullable=True)
    number_of_male_members: Mapped[int] = mapped_column(Integer, nullable=True)
    # Members aged ELDERLY_AGE (60) or over, counted from the members like
    # the others (8 Dec 2026). What an elderly-support or pension programme
    # asks: "has a member aged 60+" is number_of_elderly_members >= 1.
    number_of_elderly_members: Mapped[int] = mapped_column(Integer, nullable=True)

    # Latest approved survey inputs used by the Registry score worker.
    pmt_surveyed_on: Mapped[Date] = mapped_column(Date, nullable=True)
    main_food_source: Mapped[str] = mapped_column(String, nullable=True)
    has_income_source: Mapped[bool] = mapped_column(Boolean, nullable=True)
    children_in_school: Mapped[int] = mapped_column(Integer, nullable=True)
    savings_group_member: Mapped[bool] = mapped_column(Boolean, nullable=True)

    # --- where they are ------------------------------------------------------
    # AUTHORITY: `geo_lowest_level_value_id`, inherited from G2PGeo, which
    # references the Master Data Service geo hierarchy (district -> settlement
    # -> zone -> village). Setting it makes the platform populate
    # `geo_code_hierarchy_json` from the Master Data API automatically — see
    # G2PGeo.update_geo_hierarchy and G2PGeoHierarchyService.
    #
    # The four columns below are DERIVED copies, flattened out of that
    # hierarchy for dashboards and for the duplicate advisory text. They are
    # never authored by hand and never the source of truth; if they disagree
    # with the hierarchy, the hierarchy wins. See C2 in docs/DECISIONS.md.
    region: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="DERIVED from the Master Data geo hierarchy. Not authoritative.",
    )
    settlement: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="DERIVED from the Master Data geo hierarchy. Not authoritative.",
    )
    zone: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="DERIVED from the Master Data geo hierarchy. Not authoritative.",
    )
    village: Mapped[str] = mapped_column(
        String, nullable=True,
        comment="DERIVED from the Master Data geo hierarchy. Not authoritative.",
    )
    district: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="DERIVED from the Master Data geo hierarchy. Not authoritative.",
    )

    # --- programmes (workflow step 6) ---------------------------------------
    # Since 8 Dec 2026 a household may be in SEVERAL programmes. The system of
    # record is g2p_rpcms_programme_enrolments (assignment/models.py), and PBMS
    # scopes eligibility through it. `programmes` is a read-only copy for the
    # record screen, rewritten on every enrolment and withdrawal.
    programmes: Mapped[str] = mapped_column(
        String, nullable=True,
        comment="DERIVED: the household's active programmes, comma-separated. "
                "The enrolments table is the authority.",
    )
    # SUPERSEDED (8 Dec 2026) by the enrolments table. Read once, at upgrade,
    # to enrol each household in the programme it was under; never written or
    # read after that. The column is kept: dropping it would be the only
    # destructive step in an additive migration.
    programme_code: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="SUPERSEDED by g2p_rpcms_programme_enrolments. Not read.",
    )
    registered_by_partner: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="functional_record_id of the NGOPartner that registered it.",
    )

    # --- last ProGres authentication (result only) --------------------------
    last_auth_outcome: Mapped[str] = mapped_column(
        String, nullable=True,
        comment="AuthOutcomeEnum. The ONLY thing ProGres returns, besides ref+time.",
    )
    last_auth_reference: Mapped[str] = mapped_column(
        String, nullable=True,
        comment="ProGres transaction reference, e.g. 'PGV4-AUTH-20260305-9A61C2'.",
    )
    last_auth_at: Mapped[Date] = mapped_column(Date, nullable=True)


class G2PRegisterRefugeeHousehold(G2PRegister, G2PGeo, G2PRefugeeHousehold):
    __tablename__ = "g2p_register_refugee_households"

    def get_search_text_fields(self) -> list[str]:
        # The platform adds functional_record_id (the HH-... reference) itself.
        return [self.progres_id or "", self.settlement or "", self.zone or ""]

    def get_record_name_fields(self) -> list[str]:
        return [self.progres_id or ""]


class G2PRegisterHistoryRefugeeHousehold(
    G2PRegisterHistory, G2PGeoHistory, G2PRefugeeHousehold
):
    __tablename__ = "g2p_register_history_refugee_households"


class G2PIntakeFormRefugeeHousehold(
    G2PIntakeForm, G2PRegister, G2PGeo, G2PRefugeeHousehold
):
    __tablename__ = "g2p_intake_form_refugee_households"

    def get_search_text_fields(self) -> list[str]:
        return [self.progres_id or "", self.settlement or "", self.zone or ""]

    def get_record_name_fields(self) -> list[str]:
        return [self.progres_id or ""]
