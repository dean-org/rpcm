"""RPCMS refugee-household computations.

Reuses HouseholdSummaries deliberately: the beneficiary-list summary is about
household composition statistics, which are the same question for a refugee
household as for any other. A summary row is keyed by beneficiary_list_id, and
a beneficiary list belongs to exactly one register, so the two registers can
never collide in that table.
"""

import logging

from sqlalchemy import select

from ..dci import identifier_value
from ..duplicate_rule import CrossPartnerDuplicateRule
from ..models import G2PRegisterRefugeeHousehold
from ..schema import G2PRegisterRefugeeHouseholdPayload
from ._base import RegistryDB, RegistryDCI
from ._dci_records import as_int
from ._summary import HouseholdSummaries


_logger = logging.getLogger("rpcms-duplicate-rule")


class RefugeeHouseholdDB(HouseholdSummaries, RegistryDB):
    model = G2PRegisterRefugeeHousehold
    payload = G2PRegisterRefugeeHouseholdPayload

    # C1: PBMS owns the cross-partner duplicate DECISION. The Registry owns the
    # ledger and its UNIQUE constraint, which remains the backstop. A plain
    # eligibility domain cannot express this because it spans two tables, so the
    # rule runs here, over each batch of eligible households.
    duplicate_rule_class = CrossPartnerDuplicateRule

    def iter_eligible_ids(self, rules, batch_size: int):
        rule = self.duplicate_rule_class()
        if not rule.configured:
            # Not configured = switched off. Do not guess a type or a cycle:
            # excluding or passing everyone silently would both be worse.
            yield from super().iter_eligible_ids(rules, batch_size)
            return

        for batch in super().iter_eligible_ids(rules, batch_size):
            yield self._drop_duplicates(batch, rule)

    def _drop_duplicates(self, internal_record_ids: list[str], rule) -> list[str]:
        """Remove households that already received this assistance this cycle."""
        if not internal_record_ids:
            return internal_record_ids

        from ..engine import sync_session

        session = sync_session(self.connection)
        try:
            model = self.model
            rows = session.execute(
                select(model.internal_record_id, model.progres_id).where(
                    model.internal_record_id.in_(internal_record_ids)
                )
            ).all()
        finally:
            session.close()

        progres_by_record = {str(rid): pid for rid, pid in rows if pid}
        if not progres_by_record:
            return internal_record_ids

        result = rule.evaluate(self.connection, list(progres_by_record.values()))
        if not result.findings and not result.is_provisional:
            return internal_record_ids

        excluded = result.excluded_ids
        kept = [
            rid for rid in internal_record_ids
            if progres_by_record.get(str(rid)) not in excluded
        ]
        for finding in result.findings:
            _logger.info(
                "%s", finding.referral_message(rule.assistance_type, rule.cycle_code)
            )
        if result.is_provisional:
            _logger.warning(
                "Duplicate check is PROVISIONAL: %d record(s) for these households "
                "are captured offline and not yet synced.",
                result.unsynced_count,
            )
        return kept


class RefugeeHouseholdDCI(HouseholdSummaries, RegistryDCI):
    payload = G2PRegisterRefugeeHouseholdPayload
    reg_type = "RefugeeHousehold"
    reg_record_type = "RefugeeHousehold"
    match_field = "functional_record_id"
    fields = {
        "functional_record_id",
        "progres_id",
        "latitude",
        "longitude",
        "address_line_1",
        "household_size",
        "number_of_children",
        "number_of_female_members",
        "number_of_male_members",
        "settlement",
        "zone",
        "created_at",
        "last_approved_at",
    }

    @staticmethod
    def flat(record: dict) -> dict:
        family = record.get("family_details") or {}
        place = family.get("place") or {}
        geo = place.get("geo") or {}
        extra = (record.get("additional_attributes") or [{}])[0]
        functional_record_id = identifier_value(
            record, ("family_details", "group_identifier")
        )
        return {
            "functional_record_id": functional_record_id,
            # The ProGres ID IS the functional record id for a refugee
            # household. It is an identifier, never a key into ProGres data.
            "progres_id": functional_record_id,
            "latitude": geo.get("latitude"),
            "longitude": geo.get("longitude"),
            "address_line_1": place.get("name"),
            "household_size": as_int(family.get("group_size")),
            "number_of_children": as_int(extra.get("number_of_children")),
            "number_of_female_members": as_int(extra.get("number_of_female_members")),
            "number_of_male_members": as_int(extra.get("number_of_male_members")),
            "settlement": extra.get("settlement"),
            "zone": extra.get("zone"),
            "created_at": family.get("registration_date"),
            "last_approved_at": family.get("last_updated"),
        }
