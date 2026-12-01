"""RPCMS refugee household, as PBMS sees it.

This mirrors the RefugeeHousehold register in the RPCMS registry extension.
PBMS reads it to build beneficiary lists; it never writes to it.

DELIBERATELY ABSENT: every field the generic G2PRegisterHousehold carries about
dwelling, roof, wall, floor, tenure, water, sanitation, lighting and cooking
fuel. RPCMS does not collect them, and a refugee household's identity here is a
ProGres ID plus a settlement location — nothing copied from ProGres v4.
"""

from openg2p_pbms_models.models import G2PRegistry
from sqlalchemy import JSON, Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column


class G2PRegisterRefugeeHousehold(G2PRegistry):
    __tablename__ = "g2p_register_refugee_households"

    # G2PRegister identity fields
    functional_record_id: Mapped[str] = mapped_column(String, nullable=True)
    link_internal_record_id: Mapped[str] = mapped_column(String, nullable=True)
    link_foundational_id: Mapped[str] = mapped_column(String, nullable=True)
    record_name: Mapped[str] = mapped_column(String, nullable=True)
    record_status: Mapped[str] = mapped_column(String, nullable=True)
    record_status_reason: Mapped[str] = mapped_column(String, nullable=True)

    # Geo
    latitude: Mapped[str] = mapped_column(String, nullable=True)
    longitude: Mapped[str] = mapped_column(String, nullable=True)
    altitude: Mapped[str] = mapped_column(String, nullable=True)
    plus_code: Mapped[str] = mapped_column(String, nullable=True)
    address_line_1: Mapped[str] = mapped_column(String, nullable=True)
    address_line_2: Mapped[str] = mapped_column(String, nullable=True)
    postal_code: Mapped[str] = mapped_column(String, nullable=True)
    country_code: Mapped[str] = mapped_column(String, nullable=True)
    geo_lowest_level_value_id: Mapped[str] = mapped_column(String, nullable=True)
    geo_code_hierarchy_json: Mapped[dict] = mapped_column(JSON, nullable=True)

    # Identity — opaque identifier only
    progres_id: Mapped[str] = mapped_column(String, nullable=True)
    id_expiry_date: Mapped[Date] = mapped_column(Date, nullable=True)

    # Composition
    household_size: Mapped[int] = mapped_column(Integer, nullable=True)
    number_of_children: Mapped[int] = mapped_column(Integer, nullable=True)
    number_of_female_members: Mapped[int] = mapped_column(Integer, nullable=True)
    number_of_male_members: Mapped[int] = mapped_column(Integer, nullable=True)

    # Settlement location
    settlement: Mapped[str] = mapped_column(String, nullable=True)
    zone: Mapped[str] = mapped_column(String, nullable=True)
    village: Mapped[str] = mapped_column(String, nullable=True)
    district: Mapped[str] = mapped_column(String, nullable=True)
    region: Mapped[str] = mapped_column(String, nullable=True)

    # Registration context. Every refugee programme scopes its eligibility to
    # the households registered under it: rule 1 of each programme is
    # [('programme_code', '=', <mnemonic>)] and the user's rules INTERSECT it.
    programme_code: Mapped[str] = mapped_column(String, nullable=True)
    registered_by_partner: Mapped[str] = mapped_column(String, nullable=True)
