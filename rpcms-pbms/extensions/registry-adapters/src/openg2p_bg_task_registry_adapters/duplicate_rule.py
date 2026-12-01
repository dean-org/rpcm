"""The cross-partner duplicate rule. PBMS owns this decision.

WHY THIS IS CUSTOM CODE AND NOT AN ELIGIBILITY DOMAIN
  PBMS eligibility rules are Odoo-style `pbms_domain` strings compiled by
  `domain.sqlalchemy_clause(domain, model, allowed)` against ONE model — the
  register being read. The duplicate question spans two tables: "is this
  household in the ASSISTANCE LEDGER for this type and cycle?" A single-model
  domain cannot express that, so a plain eligibility rule cannot do this job.

  That is why the workflow document lists step 5's build type as
  **Custom (cross-partner rule, referral)**. This module is that custom rule.

WHAT IT DOES
  Given candidate households and a (assistance_type, cycle_code) pair, it
  returns the ones that must be EXCLUDED because some partner — any partner —
  already recorded that assistance for them in that cycle, plus the evidence
  needed to refer the case.

WHAT IT CANNOT SEE
  Rows that have not synced. A handover captured offline on another officer's
  device is invisible until it arrives. The rule reports the count of such rows
  so a caller can say the answer is provisional rather than pretend it is final.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from sqlalchemy import select

from .engine import sync_session
from .models.register_assistance_ledger import G2PRegisterAssistanceLedger

SYNCED = "SYNCED"
PENDING = "PENDING"

# PHASE 4 WIRING POINT
#   The assistance type and cycle belong to the PROGRAMME and the DISBURSEMENT
#   CYCLE being processed. Until the rule is wired to that context they come
#   from configuration, so the behaviour is explicit rather than guessed.
ENV_ASSISTANCE_TYPE = "REGISTRY_ADAPTERS_DUPLICATE_ASSISTANCE_TYPE"
ENV_CYCLE_CODE = "REGISTRY_ADAPTERS_DUPLICATE_CYCLE_CODE"


@dataclass
class DuplicateFinding:
    """One household that must not receive assistance again this cycle."""

    household_progres_id: str
    partner_functional_id: str | None
    ledger_record_id: str | None
    value_ugx: str | None
    handover_at: str | None

    def referral_message(self, assistance_type: str, cycle_code: str) -> str:
        return (
            f"Duplicate flagged. {self.partner_functional_id or 'another partner'} "
            f"already recorded {assistance_type} for household "
            f"{self.household_progres_id} in cycle {cycle_code} "
            f"(ref {self.ledger_record_id}). Do not issue; refer the case to the "
            f"settlement commandant."
        )


@dataclass
class DuplicateRuleResult:
    assistance_type: str
    cycle_code: str
    findings: list[DuplicateFinding] = field(default_factory=list)
    unsynced_count: int = 0

    @property
    def excluded_ids(self) -> set[str]:
        return {f.household_progres_id for f in self.findings}

    @property
    def is_provisional(self) -> bool:
        """True when unsynced records exist, so a clean pass is not proof."""
        return self.unsynced_count > 0


class CrossPartnerDuplicateRule:
    """Reads the Registry's shared ledger and decides who is excluded."""

    def __init__(self, assistance_type: str | None = None, cycle_code: str | None = None):
        self.assistance_type = assistance_type or os.environ.get(ENV_ASSISTANCE_TYPE, "")
        self.cycle_code = cycle_code or os.environ.get(ENV_CYCLE_CODE, "")

    @property
    def configured(self) -> bool:
        """Without both halves of the key the rule cannot run.

        It then does NOTHING rather than guessing — silently excluding or
        silently passing everyone would both be worse than being switched off.
        """
        return bool(self.assistance_type and self.cycle_code)

    def evaluate(self, connection, household_progres_ids: list[str]) -> DuplicateRuleResult:
        result = DuplicateRuleResult(self.assistance_type, self.cycle_code)
        if not self.configured or not household_progres_ids:
            return result

        session = sync_session(connection)
        try:
            L = G2PRegisterAssistanceLedger
            rows = session.execute(
                select(
                    L.household_progres_id, L.partner_functional_id,
                    L.functional_record_id, L.value_ugx, L.handover_at, L.sync_status,
                ).where(
                    L.household_progres_id.in_(household_progres_ids),
                    L.assistance_type == self.assistance_type,
                    L.cycle_code == self.cycle_code,
                )
            ).all()

            for hh, partner, ref, value, at, sync in rows:
                if sync == PENDING:
                    # Not nationally visible yet; count it, do not act on it.
                    result.unsynced_count += 1
                    continue
                result.findings.append(
                    DuplicateFinding(
                        household_progres_id=hh,
                        partner_functional_id=partner,
                        ledger_record_id=ref,
                        value_ugx=str(value) if value is not None else None,
                        handover_at=at.isoformat() if at is not None else None,
                    )
                )
        finally:
            session.close()
        return result
