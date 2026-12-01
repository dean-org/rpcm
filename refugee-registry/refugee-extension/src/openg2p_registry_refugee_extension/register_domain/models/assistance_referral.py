"""AssistanceReferral — a blocked duplicate attempt, never silently discarded.

Gen 1 ideas 1.2 and 1.3 (docs/gen1-reuse-notes.md); covers C4 from the workflow
document, which asks for "a small referral workflow for flagged cases".

WHY A RECORD AND NOT A MESSAGE
  A blocked handover is a real event with real consequences: a refugee was
  turned away at a distribution point. Someone — the settlement commandant —
  has to look at it and decide whether it was genuine double-dipping, a data
  error, or a household that legitimately needs a second intervention. A log
  line cannot be assigned, reviewed or closed. This can.

  It is also where the demo's "UGX 150,000 duplicate avoided" figure comes
  from: sum `value_ugx_avoided` over open referrals.

THE TWO WAYS A DUPLICATE IS FOUND — BOTH MUST LAND HERE
  `detection` records which layer caught it:

    PRECHECK  The duplicate check ran before the handover and said no. The
              civil path: the officer is told, and nothing is written to the
              ledger.
    RACE      The pre-check passed, but the database UNIQUE constraint rejected
              the insert, because another partner committed the same key in
              between.

  RACE is the case that is easy to get wrong. Under concurrency the pre-check
  and the constraint WILL disagree, and when the constraint wins the system
  still owes the commandant a referral — otherwise a genuine double-dipping
  attempt becomes an error message in a log and nobody is ever told. Gen 1
  learned this; we are not relearning it.
"""

from openg2p_registry_core.models import G2PRegister, G2PRegisterHistory
from openg2p_registry_core.models.g2p_intake_form import G2PIntakeForm
from sqlalchemy import DateTime, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column


class G2PAssistanceReferral:
    """A child TABLE: one row per blocked attempt."""

    # --- what was attempted -------------------------------------------------
    household_progres_id: Mapped[str] = mapped_column(String, nullable=True, index=True)
    assistance_type: Mapped[str] = mapped_column(String, nullable=True, index=True)
    cycle_code: Mapped[str] = mapped_column(String, nullable=True, index=True)

    attempted_partner_id: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="The partner that tried to hand over and was blocked.",
    )
    attempted_project_reference: Mapped[str] = mapped_column(String, nullable=True)
    attempted_by: Mapped[str] = mapped_column(
        String, nullable=True, comment="Field officer who attempted the handover.",
    )
    attempted_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)
    attempted_client_event_uuid: Mapped[str] = mapped_column(
        String, nullable=True,
        comment="The device UUID of the blocked attempt, so a retry of the same "
        "blocked handover is recognised and does not create a second referral.",
    )

    # --- what it collided with ----------------------------------------------
    conflicting_ledger_record_id: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="functional_record_id of the ledger row already holding the key.",
    )
    conflicting_partner_id: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="The partner that got there first. NOTE: disclosing this to the "
        "blocked partner is a POLICY question — see Q16 in docs/DECISIONS.md. "
        "Storing it is not the same as showing it.",
    )
    conflicting_handover_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)

    # --- how it was caught ---------------------------------------------------
    detection: Mapped[str] = mapped_column(
        String, nullable=True, index=True, default="PRECHECK",
        comment="PRECHECK (found before insert) or RACE (the database UNIQUE "
        "constraint rejected the insert under concurrency). Both are real; both "
        "must produce a referral.",
    )
    detected_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True, index=True)

    # --- the saving, for reporting -------------------------------------------
    value_ugx_avoided: Mapped[Numeric] = mapped_column(
        Numeric(18, 2), nullable=True,
        comment="Value of the assistance NOT issued. Feeds the national "
        "'duplicate assistance avoided' figure.",
    )

    # --- the review workflow -------------------------------------------------
    state: Mapped[str] = mapped_column(
        String, nullable=True, index=True, default="OPEN",
        comment="ReferralStateEnum: OPEN -> REVIEWED | DISMISSED. OPEN means "
        "nobody has looked at it yet. Who reviews, and how fast, is an open "
        "question for OPM.",
    )
    reviewed_by: Mapped[str] = mapped_column(String, nullable=True)
    reviewed_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=True)

    # --- provenance -----------------------------------------------------------
    adapter_mode: Mapped[str] = mapped_column(
        String, nullable=True,
        comment="MOCK | LIVE — whether the authentication behind the blocked "
        "attempt came from a mock or a real ProGres connector.",
    )


# NOTE ON THE BASE CLASS
#   This is a child TABLE by register_purpose, but it still extends
#   G2PRegister, not G2PTable - exactly as farmer-registry does for its own
#   TABLE registers (Crop, Land, Livestock). G2PTable carries only
#   internal_record_id, so a G2PTable-based register has no
#   functional_record_id, record_status or audit columns, and the platform's
#   G2PRegisterBaseSchema - which declares them - would then describe fields
#   that do not exist. The purpose is metadata; the base class is structure.
class G2PRegisterAssistanceReferral(G2PRegister, G2PAssistanceReferral):
    __tablename__ = "g2p_register_assistance_referrals"


class G2PRegisterHistoryAssistanceReferral(G2PRegisterHistory, G2PAssistanceReferral):
    __tablename__ = "g2p_register_history_assistance_referrals"


class G2PIntakeFormAssistanceReferral(G2PIntakeForm, G2PRegister, G2PAssistanceReferral):
    __tablename__ = "g2p_intake_form_assistance_referrals"
