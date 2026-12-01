"""AssistanceLedger — ONE shared ledger across all partners.

This is the register that makes RPCMS worth building. Every partner records
every handover here, and the national duplicate rule is enforced on it:

    same household  +  same assistance type  +  same cycle  =  DUPLICATE
    regardless of which partner, settlement or project.

WHY A NORMAL REGISTER AND NOT AN APPEND-ONLY ACTIVITY REGISTER
  Registry 1.2 has no append-only ACTIVITY register kind (that exists only on
  develop). So the ledger is an ordinary extension register and the rule is
  enforced by a DATABASE constraint, which cannot be bypassed by application
  code, plus a pre-check service that gives the field officer a civil answer
  before they attempt the handover.

WHAT THE CONSTRAINT DOES AND DOES NOT CATCH
  It catches a second APPROVED ledger row for the same key — the real "double
  dipping" case. It does NOT catch:
    * two intake-form submissions still in draft (they live in a separate
      table, by design — drafts must not collide), and
    * a handover recorded offline on another officer's device and not yet
      synced, which is invisible nationally until it arrives.
  The second is a genuine limitation of offline-first field capture, is listed
  as an open question in docs/DECISIONS.md, and must be stated plainly in the
  demo rather than papered over.

RPCMS RECORDS ASSISTANCE. IT DOES NOT PAY.
  `value_ugx` is the value of assistance the partner delivered through its own
  channel, recorded for duplicate detection and reporting. No payment
  instruction, no disbursement, no G2P Bridge.
"""

from openg2p_registry_core.models import (
    G2PGeo,
    G2PGeoHistory,
    G2PRegister,
    G2PRegisterHistory,
)
from openg2p_registry_core.models.g2p_intake_form import G2PIntakeForm
from sqlalchemy import CheckConstraint, DateTime, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class G2PAssistanceLedger:
    """Shared column set. The first three columns form the national duplicate key."""

    # --- the duplicate key --------------------------------------------------
    household_progres_id: Mapped[str] = mapped_column(
        String,
        nullable=True,
        index=True,
        comment="ProGres ID the assistance was recorded against. Denormalised "
        "deliberately: the duplicate check must work across partners without a "
        "join, and the ledger is keyed on the identifier every partner shares.",
    )
    assistance_type: Mapped[str] = mapped_column(
        String,
        nullable=True,
        index=True,
        comment="A Master Data code from the ASSISTANCE_TYPE attribute list, NOT "
        "an enum in this codebase. It is two thirds of the national duplicate "
        "key, so every partner must resolve it against the SAME list — which is "
        "only true if the list lives in the Master Data Service. Validated by "
        "the platform's G2PAttributeValueValidator. See C2 in docs/DECISIONS.md.",
    )
    cycle_code: Mapped[str] = mapped_column(
        String,
        nullable=True,
        index=True,
        comment="National cycle identity, e.g. '2026-03'. OPEN QUESTION: partners "
        "run different cycles (monthly, quarterly, ad-hoc). Until OPM rules on it "
        "the demo uses a calendar month.",
    )

    # --- who delivered it ---------------------------------------------------
    partner_functional_id: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="NGOPartner.functional_record_id of the delivering partner.",
    )
    project_reference: Mapped[str] = mapped_column(
        String, nullable=True, index=True,
        comment="PBMS project reference, e.g. 'PRJ-BDB-2026-022'.",
    )

    # --- what was delivered -------------------------------------------------
    value_ugx: Mapped[Numeric] = mapped_column(
        Numeric(18, 2), nullable=True,
        comment="Value of assistance DELIVERED BY THE PARTNER. RPCMS makes no payment.",
    )

    # --- when and by whom ---------------------------------------------------
    handover_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True, index=True)
    officer_name: Mapped[str] = mapped_column(String, nullable=True)
    distribution_point: Mapped[str] = mapped_column(String, nullable=True)
    # DERIVED from the Master Data geo hierarchy via G2PGeo's
    # geo_lowest_level_value_id, for dashboards. Not authoritative.
    settlement: Mapped[str] = mapped_column(String, nullable=True, index=True)
    zone: Mapped[str] = mapped_column(String, nullable=True, index=True)

    # --- proof the beneficiary was authenticated ----------------------------
    progres_auth_reference: Mapped[str] = mapped_column(
        String, nullable=True,
        comment="ProGres v4 transaction reference captured at authentication. "
        "Evidence the handover was authenticated; carries no personal data.",
    )

    # --- offline idempotency (Gen 1 idea 1.1, docs/gen1-reuse-notes.md) -----
    client_event_uuid: Mapped[str] = mapped_column(
        String,
        nullable=True,
        index=True,
        comment="UUID generated ON THE DEVICE when the handover is captured, "
        "before any sync. It is NOT part of the duplicate key and has its own "
        "UNIQUE constraint. Without it, a retried sync — a timeout, an app "
        "restart, a double tap on 'sync' — resends the same handover and the "
        "national duplicate rule rejects it as DOUBLE DIPPING, which is both "
        "wrong and alarming. This column is what distinguishes 'this is the "
        "same handover arriving twice' from 'this household is being served "
        "twice'. Taken from Gen 1, which hit exactly this problem.",
    )

    capture_mode: Mapped[str] = mapped_column(
        String, nullable=True, default="ONLINE",
        comment="ONLINE | OFFLINE. How the record was captured, as distinct "
        "from whether it has synced yet.",
    )

    # --- offline field capture ----------------------------------------------
    sync_status: Mapped[str] = mapped_column(
        String, nullable=True, index=True, default="SYNCED",
        comment="SyncStatusEnum. PENDING rows were captured offline and are NOT "
        "yet visible to the national duplicate check.",
    )
    captured_offline_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)
    synced_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)


class G2PRegisterAssistanceLedger(G2PRegister, G2PGeo, G2PAssistanceLedger):
    """The shared ledger. GPS comes from G2PGeo (latitude/longitude/altitude)."""

    __tablename__ = "g2p_register_assistance_ledger"

    # THE national duplicate rule. Enforced by PostgreSQL, not by application
    # code, so no partner integration and no API caller can route around it.
    __table_args__ = (
        # 0. The key columns are nullable on the MIXIN, because the intake-form
        #    and history tables share it and a draft is partial by nature. On
        #    THIS table they must never be NULL: PostgreSQL treats NULLs as
        #    distinct in a UNIQUE index, so a single NULL would silently defeat
        #    the duplicate rule below.
        CheckConstraint(
            "household_progres_id IS NOT NULL "
            "AND assistance_type IS NOT NULL "
            "AND cycle_code IS NOT NULL",
            name="ck_refugee_assistance_duplicate_key_complete",
        ),
        # 1. THE national duplicate rule: one household, one assistance type,
        #    one cycle — across every partner. Enforced by PostgreSQL, so no
        #    partner integration and no API caller can route around it.
        UniqueConstraint(
            "household_progres_id",
            "assistance_type",
            "cycle_code",
            name="uq_refugee_assistance_household_type_cycle",
        ),
        # 2. Idempotency, a SEPARATE concern. A retried sync of the SAME
        #    handover collides here and is recognised as a retry; it must never
        #    surface as a duplicate-assistance case. Two constraints because
        #    they answer two different questions.
        UniqueConstraint(
            "client_event_uuid",
            name="uq_refugee_assistance_client_event_uuid",
        ),
    )

    def get_search_text_fields(self) -> list[str]:
        return [
            self.household_progres_id or "",
            self.assistance_type or "",
            self.cycle_code or "",
            self.partner_functional_id or "",
        ]

    def get_record_name_fields(self) -> list[str]:
        return [self.functional_record_id or ""]


class G2PRegisterHistoryAssistanceLedger(
    G2PRegisterHistory, G2PGeoHistory, G2PAssistanceLedger
):
    """History carries NO unique constraint — successive versions of one ledger
    row necessarily repeat the same key."""

    __tablename__ = "g2p_register_history_assistance_ledger"


class G2PIntakeFormAssistanceLedger(
    G2PIntakeForm, G2PRegister, G2PGeo, G2PAssistanceLedger
):
    """Intake forms carry NO unique constraint — two officers may legitimately
    have competing DRAFTS; the collision is resolved when one is approved."""

    __tablename__ = "g2p_intake_form_assistance_ledger"

    def get_search_text_fields(self) -> list[str]:
        return [self.household_progres_id or "", self.assistance_type or ""]

    def get_record_name_fields(self) -> list[str]:
        return [self.functional_record_id or ""]
