"""RPCMS refugee household, as PBMS sees it.

This mirrors the RefugeeHousehold register in the RPCMS registry extension.
PBMS reads it to build beneficiary lists; it never writes to it.

DELIBERATELY ABSENT: every field the generic G2PRegisterHousehold carries about
dwelling, roof, wall, floor, tenure, water, sanitation, lighting and cooking
fuel. RPCMS does not collect them, and a refugee household's identity here is a
ProGres ID plus a settlement location — nothing copied from ProGres v4.
"""

from openg2p_pbms_models.models import G2PRegistry
from sqlalchemy import JSON, Date, Integer, String, and_, column, exists, table
from sqlalchemy.ext.hybrid import Comparator, hybrid_property
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import operators

# The registry's enrolment table (8 Dec 2026). Not mapped here - PBMS never
# writes it - only named, for the EXISTS below.
ENROLMENTS = table(
    "g2p_rpcms_programme_enrolments",
    column("internal_record_id"), column("programme_code"), column("status"),
)


class EnrolledIn(Comparator):
    """`enrolled_in` in a pbms_domain: the household has an ACTIVE enrolment in
    that programme. A household may be in several programmes, so this is an
    EXISTS on the enrolment rows, not a column - but it compiles through the
    stock domain compiler exactly like one: =, !=, in, not in.
    """

    def __init__(self, household_id):
        super().__init__(household_id)
        self.household_id = household_id

    def _enrolled(self, codes):
        return exists().where(and_(
            ENROLMENTS.c.internal_record_id == self.household_id,
            ENROLMENTS.c.status == "ACTIVE",
            ENROLMENTS.c.programme_code.in_([str(c) for c in codes])))

    def operate(self, op, *other, **kwargs):
        value = other[0] if other else None
        if op is operators.eq:
            return self._enrolled([value])
        if op is operators.ne:
            return ~self._enrolled([value])
        if op is operators.in_op:
            return self._enrolled(list(value))
        if op is operators.not_in_op:
            return ~self._enrolled(list(value))
        raise NotImplementedError(f"enrolled_in does not support {op.__name__}")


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
    # Members aged 60 or over (8 Dec 2026), for elderly-support programmes.
    number_of_elderly_members: Mapped[int] = mapped_column(Integer, nullable=True)

    # Settlement location
    settlement: Mapped[str] = mapped_column(String, nullable=True)
    zone: Mapped[str] = mapped_column(String, nullable=True)
    village: Mapped[str] = mapped_column(String, nullable=True)
    district: Mapped[str] = mapped_column(String, nullable=True)
    region: Mapped[str] = mapped_column(String, nullable=True)

    # Registration context. Since 8 Dec 2026 a household may be in several
    # programmes; the registry's enrolment table is the authority. Rule 1 of
    # each programme is [('enrolled_in', '=', <mnemonic>)] and the user's rules
    # INTERSECT it. `programme_code` is superseded and no longer read.
    programme_code: Mapped[str] = mapped_column(String, nullable=True)
    programmes: Mapped[str] = mapped_column(String, nullable=True)
    registered_by_partner: Mapped[str] = mapped_column(String, nullable=True)

    @hybrid_property
    def enrolled_in(self):
        """Only meaningful in a query; see EnrolledIn."""
        return None

    @enrolled_in.comparator
    def enrolled_in(cls):  # noqa: N805
        return EnrolledIn(cls.internal_record_id)
