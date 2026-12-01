"""The assignment log: who put which household with which partner, and when.

NOT a register, and not the system of record for the assignment itself. The
answer to "who serves this household" is the household's own
`registered_by_partner` / `programme_code`, on the register row. This table is
the TRAIL: one row per change, carrying what it was before, so that

  * reassigning a household to another partner can be explained afterwards,
  * a screen can show "250 of 1,000 assigned, by Grace, this morning",
  * and a mistake can be found without reading the register's own history.

Why not the platform's register history: a history row belongs to a change
request (see G2PRegisterHistoryService._create_history_record - every row
carries change_request_id, tab_id and section_id). An assignment is not a
change request and inventing one to get a history row would put a fabricated
approval in the register's audit trail. A separate, honest log is better than a
dishonest one in the right table.
"""

import uuid
from datetime import datetime

from openg2p_fastapi_common.models import BaseORMModel
from sqlalchemy import DateTime, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column


class AssignmentKind:
    """What was set. Two separate decisions, taken on two separate screens."""

    PARTNER = "PARTNER"      # which NGO partner serves the household
    PROGRAMME = "PROGRAMME"  # which PBMS programme it is registered under


class G2PRpcmsAssignment(BaseORMModel):
    __tablename__ = "g2p_rpcms_assignments"

    assignment_id: Mapped[str] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4()))

    # The household, by both of its names: the register's primary key, and the
    # ProGres ID an officer actually recognises.
    internal_record_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    progres_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)

    kind: Mapped[str] = mapped_column(String, nullable=False, index=True)
    previous_value: Mapped[str | None] = mapped_column(String, nullable=True)
    new_value: Mapped[str | None] = mapped_column(String, nullable=True)

    # For a PROGRAMME row: the partner the household belonged to at the time.
    # Kept so the trail still reads correctly after a later reassignment.
    partner_ref: Mapped[str | None] = mapped_column(String, nullable=True, index=True)

    # Where the household was, copied at the time of the decision. The target
    # area check was made against THIS, and the household may move later.
    location_code: Mapped[str | None] = mapped_column(String, nullable=True)
    location_name: Mapped[str | None] = mapped_column(String, nullable=True)

    assigned_by: Mapped[str | None] = mapped_column(String, nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.now, index=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        # "what happened to this household" and "what did this run do", which
        # are the two questions the screens and the support desk ask.
        Index("ix_rpcms_assignment_record_at", "internal_record_id", "assigned_at"),
        Index("ix_rpcms_assignment_kind_at", "kind", "assigned_at"),
    )
