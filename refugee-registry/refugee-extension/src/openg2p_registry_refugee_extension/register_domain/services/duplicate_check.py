"""The cross-partner duplicate check (demo step 5).

WHO OWNS WHAT (C1 in docs/DECISIONS.md — resolved)
  The workflow document gives PBMS "eligibility and duplicate rule" and keeps
  the assistance activity log in the Registry. So the split is:

    Registry (here)  the ledger table, its UNIQUE constraint, and this
                     read-only lookup. The constraint cannot live anywhere
                     else: it belongs to the data.
    PBMS             the DECISION. `CrossPartnerDuplicateRule` in
                     the PBMS connectors repo/extensions/registry-adapters decides which
                     households are excluded from a beneficiary list and
                     produces the referral message.

  A plain PBMS eligibility domain could not do this: domains compile against a
  single model, and the question spans the household register and the ledger.
  That is why the document lists step 5 as Custom (cross-partner rule, referral).

  This service remains useful on the Registry side as the pre-check a field
  officer or partner API caller runs before a handover, and as the lookup PBMS
  reads. It is not the authority on enrolment.

TWO LAYERS, DELIBERATELY
  1. `DuplicateAssistanceCheckService.check()` — a PRE-CHECK a field officer or
     partner API caller runs BEFORE handing anything over. It gives a civil,
     explanatory answer ("West Nile Relief Partners recorded UGX 150,000 on
     02 Mar 2026, ref DST-WNRP-0302-0188") instead of a constraint violation.
  2. The UNIQUE constraint on g2p_register_assistance_ledger — the backstop.
     If the pre-check is skipped, raced or bypassed, the database still refuses
     the second row. See models/assistance_ledger.py.

Layer 1 alone is a race condition. Layer 2 alone is unusable by a human. Both.

HONEST LIMITATION
  This can only see rows that have SYNCED. A handover captured offline on
  another officer's phone is invisible until it arrives. The check reports how
  many PENDING rows exist for the household so the officer knows the answer is
  provisional rather than believing a clean result is proof.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from datetime import datetime, timezone

from openg2p_fastapi_common.service import BaseService
from sqlalchemy import select

from ..models import G2PRegisterAssistanceLedger, G2PRegisterAssistanceReferral
from ..models.enums import DetectionEnum, ReferralStateEnum, SyncStatusEnum


@dataclass
class DuplicateCheckResult:
    is_duplicate: bool
    household_progres_id: str
    assistance_type: str
    cycle_code: str
    # Populated when is_duplicate is True.
    existing_partner_id: str | None = None
    existing_record_id: str | None = None
    existing_handover_at: str | None = None
    existing_value_ugx: str | None = None
    # Always populated. A clean result with pending_unsynced > 0 is PROVISIONAL.
    pending_unsynced: int = 0
    advisory: str = ""
    warnings: list[str] = field(default_factory=list)


class DuplicateAssistanceCheckService(BaseService):
    """Answers: has ANY partner already given this household this assistance
    type in this cycle?"""

    async def check(
        self,
        session,
        household_progres_id: str,
        assistance_type: str,
        cycle_code: str,
    ) -> DuplicateCheckResult:
        existing = (
            await session.execute(
                select(G2PRegisterAssistanceLedger).where(
                    G2PRegisterAssistanceLedger.household_progres_id == household_progres_id,
                    G2PRegisterAssistanceLedger.assistance_type == assistance_type,
                    G2PRegisterAssistanceLedger.cycle_code == cycle_code,
                )
            )
        ).scalars().first()

        pending = (
            await session.execute(
                select(G2PRegisterAssistanceLedger).where(
                    G2PRegisterAssistanceLedger.household_progres_id == household_progres_id,
                    G2PRegisterAssistanceLedger.sync_status == SyncStatusEnum.PENDING.value,
                )
            )
        ).scalars().all()

        result = DuplicateCheckResult(
            is_duplicate=existing is not None,
            household_progres_id=household_progres_id,
            assistance_type=assistance_type,
            cycle_code=cycle_code,
            pending_unsynced=len(pending),
        )

        if existing is not None:
            result.existing_partner_id = existing.partner_functional_id
            result.existing_record_id = existing.functional_record_id
            result.existing_handover_at = (
                existing.handover_at.isoformat() if existing.handover_at else None
            )
            result.existing_value_ugx = (
                str(existing.value_ugx) if existing.value_ugx is not None else None
            )
            result.advisory = (
                f"Duplicate flagged. {existing.partner_functional_id} already recorded "
                f"{assistance_type} for household {household_progres_id} in cycle "
                f"{cycle_code} (ref {existing.functional_record_id}). Do not issue; "
                f"refer the case to the settlement commandant."
            )
        else:
            result.advisory = (
                f"No {assistance_type} recorded for household {household_progres_id} "
                f"in cycle {cycle_code}. Handover may proceed."
            )

        if result.pending_unsynced:
            result.warnings.append(
                f"{result.pending_unsynced} record(s) for this household are captured "
                f"offline and not yet synced. This result is PROVISIONAL."
            )

        return result


class AssistanceReferralService(BaseService):
    """Turns a blocked handover into a referral record.

    Called from BOTH detection paths, which is the whole point:

      PRECHECK  `check()` above said no, so nothing was written.
      RACE      the pre-check passed but the database UNIQUE constraint
                rejected the insert, because another partner committed the
                same key in between.

    The RACE path is the one systems forget. Under concurrency the pre-check
    and the constraint will disagree, and when the constraint wins an
    `IntegrityError` is raised deep in a transaction — the easy thing is to
    return an error and move on. That silently loses a genuine double-dipping
    attempt. Catch the violation, call `from_race()`, and the commandant still
    gets the case.
    """

    @staticmethod
    def _base(
        household_progres_id: str,
        assistance_type: str,
        cycle_code: str,
        attempted_partner_id: str | None,
        attempted_by: str | None,
        attempted_client_event_uuid: str | None,
        value_ugx_avoided,
        adapter_mode: str | None,
    ) -> G2PRegisterAssistanceReferral:
        now = datetime.now(timezone.utc)
        return G2PRegisterAssistanceReferral(
            household_progres_id=household_progres_id,
            assistance_type=assistance_type,
            cycle_code=cycle_code,
            attempted_partner_id=attempted_partner_id,
            attempted_by=attempted_by,
            attempted_client_event_uuid=attempted_client_event_uuid,
            attempted_at=now,
            detected_at=now,
            value_ugx_avoided=value_ugx_avoided,
            state=ReferralStateEnum.OPEN.value,
            adapter_mode=adapter_mode,
        )

    def from_precheck(
        self,
        result: DuplicateCheckResult,
        *,
        attempted_partner_id: str | None = None,
        attempted_by: str | None = None,
        attempted_client_event_uuid: str | None = None,
        value_ugx_avoided=None,
        adapter_mode: str | None = None,
    ) -> G2PRegisterAssistanceReferral:
        """Build a referral from a pre-check that found a duplicate."""
        if not result.is_duplicate:
            raise ValueError("from_precheck called on a result that is not a duplicate")
        referral = self._base(
            result.household_progres_id, result.assistance_type, result.cycle_code,
            attempted_partner_id, attempted_by, attempted_client_event_uuid,
            value_ugx_avoided, adapter_mode,
        )
        referral.detection = DetectionEnum.PRECHECK.value
        referral.conflicting_ledger_record_id = result.existing_record_id
        referral.conflicting_partner_id = result.existing_partner_id
        return referral

    def from_race(
        self,
        household_progres_id: str,
        assistance_type: str,
        cycle_code: str,
        *,
        attempted_partner_id: str | None = None,
        attempted_by: str | None = None,
        attempted_client_event_uuid: str | None = None,
        value_ugx_avoided=None,
        adapter_mode: str | None = None,
        conflicting_ledger_record_id: str | None = None,
        conflicting_partner_id: str | None = None,
    ) -> G2PRegisterAssistanceReferral:
        """Build a referral after the DATABASE rejected the insert.

        Call this from the IntegrityError handler around the ledger insert —
        and only for a violation of the duplicate-key constraint. A violation
        of `uq_refugee_assistance_client_event_uuid` is a RETRY of the same
        handover, not a duplicate, and must NOT produce a referral.
        """
        referral = self._base(
            household_progres_id, assistance_type, cycle_code,
            attempted_partner_id, attempted_by, attempted_client_event_uuid,
            value_ugx_avoided, adapter_mode,
        )
        referral.detection = DetectionEnum.RACE.value
        referral.conflicting_ledger_record_id = conflicting_ledger_record_id
        referral.conflicting_partner_id = conflicting_partner_id
        return referral

    @staticmethod
    def is_retry_not_duplicate(constraint_name: str | None) -> bool:
        """Distinguish a retried sync from a duplicate-assistance attempt.

        Both surface as an IntegrityError on insert. Treating a retry as
        double-dipping would accuse a partner of fraud for a flaky network.
        """
        return (constraint_name or "") == "uq_refugee_assistance_client_event_uuid"
