"""HouseholdMember — the people in a refugee household (workflow step 6).

A child TABLE of RefugeeHousehold: `link_internal_record_id` points at the
household, `household_progres_id` carries its ProGres ID for readability.

CONSENT — READ BEFORE PUTTING REAL DATA IN HERE.
  This register was added at the client's request for the management demo.
  It holds per-person data (name, sex, age, relationship) captured BY THE
  PARTNER from the household at registration. It is NEVER copied from
  ProGres v4, which stays authentication-only (Yes/No, reference, time).

  Holding per-person refugee data is a consent question for OPM and UNHCR
  before it is a schema question. Until that is settled this register must
  only ever contain FICTIONAL demo data.

`household_size` on RefugeeHousehold is DERIVED from the member count when a
household is registered through the programme console, so the eligibility rule
(household size > 4) is evaluated against the members actually listed.
"""

from openg2p_registry_core.models import G2PRegister, G2PRegisterHistory
from openg2p_registry_core.models.g2p_intake_form import G2PIntakeForm
from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column


class G2PHouseholdMember:
    household_progres_id: Mapped[str] = mapped_column(String, nullable=True, index=True)
    member_name: Mapped[str] = mapped_column(String, nullable=True)
    sex: Mapped[str] = mapped_column(String, nullable=True, comment="SexEnum")
    age: Mapped[int] = mapped_column(Integer, nullable=True)
    relationship_to_head: Mapped[str] = mapped_column(
        String, nullable=True, comment="RelationshipEnum"
    )


# Same base-class choice as SelfRelianceSurvey: a TABLE by purpose, but built on
# G2PRegister so the platform's base schema describes columns that exist.
class G2PRegisterHouseholdMember(G2PRegister, G2PHouseholdMember):
    __tablename__ = "g2p_register_household_members"

    def get_search_text_fields(self) -> list[str]:
        return [self.household_progres_id or "", self.member_name or ""]

    def get_record_name_fields(self) -> list[str]:
        return [self.member_name or ""]


class G2PRegisterHistoryHouseholdMember(G2PRegisterHistory, G2PHouseholdMember):
    __tablename__ = "g2p_register_history_household_members"


class G2PIntakeFormHouseholdMember(G2PIntakeForm, G2PRegister, G2PHouseholdMember):
    __tablename__ = "g2p_intake_form_household_members"
