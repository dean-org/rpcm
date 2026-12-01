"""IdRenewalRequest — demo step 7.

RPCMS flags the upcoming expiry, informs the refugee and books an appointment.
THE RENEWAL ITSELF HAPPENS IN UNHCR ProGres v4, OUTSIDE RPCMS.

ASSUMPTION (flagged in the demo): with an authentication-only integration,
ProGres v4 does not notify RPCMS when a renewal completes. The OPM officer
therefore closes the request by hand. If UNHCR later agrees even a minimal
done/not-done status feed, `closed_by` and `closed_at` are where it lands.

The reminder SMS is LOGGED, NEVER SENT.

PAUSED (25 Nov 2026, client decision). The ID renewal flow is not part of RPCMS
for now, and neither is the ID expiry date it depends on: the expiry field is
off the household form, the record, the list and the CSV import. Nothing here
is deleted - this model, its domain service, its register definition and its
tables all remain - and nothing in the staff UI or the 9-step flow reaches it.
To bring it back, restore the expiry widget in
scripts/generate_register_metadata.py first.
"""

from openg2p_registry_core.models import G2PRegister, G2PRegisterHistory
from openg2p_registry_core.models.g2p_intake_form import G2PIntakeForm
from sqlalchemy import Date, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column


class G2PIdRenewalRequest:
    """A child TABLE of RefugeeHousehold."""

    household_progres_id: Mapped[str] = mapped_column(String, nullable=True, index=True)
    id_expiry_date: Mapped[Date] = mapped_column(Date, nullable=True, index=True)

    status: Mapped[str] = mapped_column(
        String, nullable=True, index=True, default="FLAGGED",
        comment="RenewalRequestStatusEnum.",
    )

    flagged_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)
    appointment_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)
    appointment_location: Mapped[str] = mapped_column(
        String, nullable=True, comment="e.g. 'OPM office Bidibidi'.",
    )

    closed_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)
    closed_by: Mapped[str] = mapped_column(
        String, nullable=True,
        comment="OPM officer who closed it. ProGres sends RPCMS nothing on renewal.",
    )

    notification_log: Mapped[str] = mapped_column(
        Text, nullable=True,
        comment="MOCK SMS messages, logged and never sent. No gateway is configured.",
    )


# NOTE ON THE BASE CLASS
#   This is a child TABLE by register_purpose, but it still extends
#   G2PRegister, not G2PTable - exactly as farmer-registry does for its own
#   TABLE registers (Crop, Land, Livestock). G2PTable carries only
#   internal_record_id, so a G2PTable-based register has no
#   functional_record_id, record_status or audit columns, and the platform's
#   G2PRegisterBaseSchema - which declares them - would then describe fields
#   that do not exist. The purpose is metadata; the base class is structure.
class G2PRegisterIdRenewalRequest(G2PRegister, G2PIdRenewalRequest):
    __tablename__ = "g2p_register_id_renewal_requests"


class G2PRegisterHistoryIdRenewalRequest(G2PRegisterHistory, G2PIdRenewalRequest):
    __tablename__ = "g2p_register_history_id_renewal_requests"


class G2PIntakeFormIdRenewalRequest(G2PIntakeForm, G2PRegister, G2PIdRenewalRequest):
    __tablename__ = "g2p_intake_form_id_renewal_requests"
