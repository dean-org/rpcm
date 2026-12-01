"""SelfRelianceSurvey — demo step 8. Mary's index moves 31 -> 54 over two rounds.

THE FORMULA IS NOT AGREED.
`self_reliance_index` is computed by a clearly labelled ILLUSTRATIVE placeholder
(see services/self_reliance_score.py). It is NOT an OPM-sanctioned measure. The
real formula, its owner and its relationship to the 18 NIMES / NDP IV Refugee
Protection & Management indicators are open questions for the client.

The raw answers are stored alongside the computed index so that when the real
formula arrives, every historical round can simply be recomputed.
"""

from openg2p_registry_core.models import G2PRegister, G2PRegisterHistory
from openg2p_registry_core.models.g2p_intake_form import G2PIntakeForm
from sqlalchemy import Boolean, Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column


class G2PSelfRelianceSurvey:
    """A child TABLE of RefugeeHousehold: `link_internal_record_id` points at it."""

    household_progres_id: Mapped[str] = mapped_column(String, nullable=True, index=True)
    survey_round: Mapped[str] = mapped_column(
        String, nullable=True, index=True, comment="e.g. 'R1', 'R2'.",
    )
    surveyed_on: Mapped[Date] = mapped_column(Date, nullable=True, index=True)

    # --- raw answers (demo step 8 question set) -----------------------------
    main_food_source: Mapped[str] = mapped_column(
        String, nullable=True,
        comment="ASSISTANCE_ONLY | OWN_PRODUCTION_PLUS_ASSISTANCE | MARKET_INCOME",
    )
    has_income_source: Mapped[bool] = mapped_column(Boolean, nullable=True)
    income_source_description: Mapped[str] = mapped_column(String, nullable=True)
    children_in_school: Mapped[int] = mapped_column(Integer, nullable=True)
    savings_group_member: Mapped[bool] = mapped_column(Boolean, nullable=True)

    # --- computed ------------------------------------------------------------
    self_reliance_index: Mapped[int] = mapped_column(
        Integer, nullable=True, index=True,
        comment="0-100. ILLUSTRATIVE PLACEHOLDER — not an agreed OPM measure.",
    )
    index_formula_version: Mapped[str] = mapped_column(
        String, nullable=True, default="placeholder-v0",
        comment="Stamped on every row so rounds scored by different formula "
        "versions are never silently compared.",
    )

    # --- offline capture -----------------------------------------------------
    sync_status: Mapped[str] = mapped_column(String, nullable=True, default="SYNCED")


# NOTE ON THE BASE CLASS
#   This is a child TABLE by register_purpose, but it still extends
#   G2PRegister, not G2PTable - exactly as farmer-registry does for its own
#   TABLE registers (Crop, Land, Livestock). G2PTable carries only
#   internal_record_id, so a G2PTable-based register has no
#   functional_record_id, record_status or audit columns, and the platform's
#   G2PRegisterBaseSchema - which declares them - would then describe fields
#   that do not exist. The purpose is metadata; the base class is structure.
class G2PRegisterSelfRelianceSurvey(G2PRegister, G2PSelfRelianceSurvey):
    __tablename__ = "g2p_register_self_reliance_surveys"


class G2PRegisterHistorySelfRelianceSurvey(G2PRegisterHistory, G2PSelfRelianceSurvey):
    __tablename__ = "g2p_register_history_self_reliance_surveys"


class G2PIntakeFormSelfRelianceSurvey(G2PIntakeForm, G2PRegister, G2PSelfRelianceSurvey):
    __tablename__ = "g2p_intake_form_self_reliance_surveys"
