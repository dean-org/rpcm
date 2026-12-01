"""The shared assistance ledger, as PBMS reads it.

PBMS does not own this table — the Registry does, and the Registry holds the
`UNIQUE (household_progres_id, assistance_type, cycle_code)` constraint that is
the ultimate backstop. PBMS reads it to make the cross-partner duplicate
DECISION, which the workflow document assigns to PBMS ("eligibility and
duplicate rule"). See C1 in docs/DECISIONS.md.

Only the columns the rule needs are mapped. This is a read model, never written.
"""

from openg2p_pbms_models.models import G2PRegistry
from sqlalchemy import DateTime, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column


class G2PRegisterAssistanceLedger(G2PRegistry):
    __tablename__ = "g2p_register_assistance_ledger"

    functional_record_id: Mapped[str] = mapped_column(String, nullable=True)
    record_status: Mapped[str] = mapped_column(String, nullable=True)

    # The national duplicate key.
    household_progres_id: Mapped[str] = mapped_column(String, nullable=True)
    assistance_type: Mapped[str] = mapped_column(String, nullable=True)
    cycle_code: Mapped[str] = mapped_column(String, nullable=True)

    # Context for the referral message.
    partner_functional_id: Mapped[str] = mapped_column(String, nullable=True)
    value_ugx: Mapped[Numeric] = mapped_column(Numeric(18, 2), nullable=True)
    handover_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)

    # Only SYNCED rows are nationally visible. See Q8 in docs/DECISIONS.md.
    sync_status: Mapped[str] = mapped_column(String, nullable=True)
