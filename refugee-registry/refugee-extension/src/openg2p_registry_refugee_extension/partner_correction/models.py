"""Which rejected partner registration a correction draft corrects.

One row per correction started. The rejected submission is never touched - it
stays REJECTED in the submissions list, with its reviewer's remarks - so the
link has to live somewhere else, and the platform's submission table has no
column for it. Kept here, beside the other RPCMS tables, and cleared by
reset-demo with them.
"""

import uuid
from datetime import datetime

from openg2p_fastapi_common.models import BaseORMModel
from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column


class G2PRpcmsPartnerCorrection(BaseORMModel):
    __tablename__ = "g2p_rpcms_partner_corrections"

    correction_id: Mapped[str] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4()))
    rejected_submission_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    new_submission_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    created_by: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.now)
