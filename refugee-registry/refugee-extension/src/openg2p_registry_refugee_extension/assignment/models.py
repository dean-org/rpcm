"""Programme enrolments, and the assignment log.

G2PRpcmsProgrammeEnrolment (since 8 Dec 2026) is the SYSTEM OF RECORD for
"which programmes is this household in". A household may be in several at once
- cash for food and education support, say - so it is a table, one row per
household per programme, not a column on the household. PBMS scopes each
programme's eligibility through it (rule 1: enrolled_in = <programme>). An
enrolment is never deleted: withdrawing ends it, with who, when and why.

G2PRpcmsAssignment is the TRAIL: one row per change, carrying what it was
before, so that

  * an enrolment or a withdrawal can be explained afterwards,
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
from sqlalchemy import DateTime, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column


class AssignmentKind:
    """What changed."""

    # Rows from before 8 Dec 2026 only: a partner is no longer assigned.
    PARTNER = "PARTNER"
    # Enrolled (previous_value empty, new_value the programme) or withdrawn
    # (previous_value the programme, new_value empty, note the reason).
    PROGRAMME = "PROGRAMME"


class EnrolmentStatus:
    ACTIVE = "ACTIVE"
    WITHDRAWN = "WITHDRAWN"


class G2PRpcmsProgrammeEnrolment(BaseORMModel):
    """One household in one programme.

    At most one ACTIVE row per (household, programme): the partial unique index
    below is the backstop for the service's own check. A withdrawn row stays,
    and the household may be enrolled again later with a new row.
    """

    __tablename__ = "g2p_rpcms_programme_enrolments"

    enrolment_id: Mapped[str] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4()))
    internal_record_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    progres_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    programme_code: Mapped[str] = mapped_column(String, nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String, nullable=False, default=EnrolmentStatus.ACTIVE, index=True)

    enrolled_by: Mapped[str | None] = mapped_column(String, nullable=True)
    enrolled_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.now)
    withdrawn_by: Mapped[str | None] = mapped_column(String, nullable=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    withdrawn_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ux_rpcms_enrolment_active", "internal_record_id", "programme_code",
              unique=True, postgresql_where=text("status = 'ACTIVE'")),
        Index("ix_rpcms_enrolment_programme_status", "programme_code", "status"),
    )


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

    # For a PROGRAMME row: the partners serving the household at the time,
    # joined. Worked out from its zone, kept so the trail still reads
    # correctly after a partner is linked or unlinked.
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
