import json
import logging

from odoo import api, fields, models
from odoo.exceptions import UserError

from .rpcms_db import (domain_for, explain_rule, household_members, list_registrants,
                       programme_households, recipient_count_field)

_logger = logging.getLogger(__name__)


class G2PBeneficiaryList(models.Model):
    _inherit = "g2p.beneficiary.list"

    rpcms_rules_snapshot = fields.Text(help="The eligibility rules this list ran with (JSON).")
    rpcms_collected = fields.Boolean(help="Results have been read back from PBMS's worker.")

    @api.model_create_multi
    def create(self, vals_list):
        # A closed cycle hands out nothing more, so it takes no new list.
        for vals in vals_list:
            cycle = self.env["g2p.disbursement.cycle"].browse(vals.get("disbursement_cycle_id"))
            if cycle and cycle.program_id.is_refugee_programme and cycle.rpcms_closed:
                raise UserError(f"{cycle.display_name} is closed: create a new cycle.")
        recs = super().create(vals_list)
        # The rules an enrolment list runs with, kept with it: the Household
        # results explain a list with ITS rules, even after they are edited.
        for rec in recs.filtered(lambda r: r.list_stage == "enrollment"
                                 and r.program_id.is_refugee_programme
                                 and not r.rpcms_rules_snapshot):
            rec.rpcms_rules_snapshot = json.dumps(rec.program_id._rpcms_rules_snapshot())
        return recs

    def write(self, vals):
        """RPCMS makes no payments. OPM approves a refugee disbursement list in
        Approvals, as on OpenG2P's play PBMS, and that opens the distribution
        desk - but PBMS's beat producer turns an approved disbursement list
        into a payment envelope (and so a G2P Bridge call) only while its
        envelope status is "pending". Every path that sets it - the approval
        itself, the list summary's approve button - writes it here, so a
        refugee list's is never "pending". (Until 18 Dec 2026 refugee
        disbursement lists could not be approved at all.)"""
        if vals.get("envelope_creation_status") == "pending":
            refugee = self.filtered(lambda r: r.list_stage == "disbursement"
                                    and r.program_id.is_refugee_programme)
            if refugee:
                res = super(G2PBeneficiaryList, refugee).write(
                    dict(vals, envelope_creation_status="not_applicable"))
                rest = self - refugee
                return super(G2PBeneficiaryList, rest).write(vals) if rest else res
        return super().write(vals)

    def _rpcms_collect(self):
        """Read this list's results back from PBMS. Returns True when done."""
        done = True
        for rec in self:
            if not rec.program_id.is_refugee_programme:
                continue
            if rec.eligibility_process_status != "complete":
                done = False
                continue
            if not rec._rpcms_is_latest():
                # An older list must never overwrite a newer result: results
                # always reflect the latest run of a programme / cycle.
                rec.rpcms_collected = True
                continue
            if rec.list_stage == "enrollment":
                rec._rpcms_collect_eligibility()
            else:
                done = rec._rpcms_collect_entitlements() and done
        return done

    def _rpcms_is_latest(self):
        self.ensure_one()
        domain = ([("program_id", "=", self.program_id.id), ("list_stage", "=", "enrollment")]
                  if self.list_stage == "enrollment"
                  else [("disbursement_cycle_id", "=", self.disbursement_cycle_id.id)])
        latest = self.search(domain + [("eligibility_process_status", "=", "complete")],
                             order="id desc", limit=1)
        return latest == self

    def _rpcms_locations(self):
        return {loc.code: loc.complete_name for loc in
                self.env["g2p.refugee.location"].with_context(active_test=False).search([])}

    def _rpcms_collect_eligibility(self):
        self.ensure_one()
        program = self.program_id
        rules = self._rpcms_rules()
        eligible_ids = set(list_registrants(self.beneficiary_list_id))
        locations = self._rpcms_locations()
        serving = program._rpcms_serving_by_zone()
        Result = self.env["g2p.refugee.eligibility.result"].sudo()
        existing = {r.household_ref: r for r in Result.search([("program_id", "=", program.id)])}
        now = fields.Datetime.now()
        multiplier = recipient_count_field(program.rpcms_recipient, program.rpcms_given)
        for hh in programme_households(program.program_mnemonic):
            # Every household read here is assigned to the programme.
            hh = dict(hh, enrolled_in=program.program_mnemonic)
            reasons = [dict(explain_rule(r, hh), operator=r["operator"]) for r in rules]
            eligible = hh["internal_record_id"] in eligible_ids
            vals = {
                "program_id": program.id, "list_id": self.id,
                "household_ref": hh["functional_record_id"],
                "internal_record_id": hh["internal_record_id"],
                "household_size": hh["household_size"] or 0,
                "children": hh["number_of_children"] or 0,
                "recipient_count": (hh.get(multiplier) or 0) if multiplier else 1,
                "location": locations.get(hh["location_code"], hh["location_code"]),
                "partner_ref": hh["registered_by_partner"],
                "serving_partners": serving.get(hh["location_code"]) or False,
                "eligible": eligible,
                "explanation": "\n".join(_line(x) for x in reasons),
                "mismatch": _mismatch(eligible, reasons),
                "evaluated_at": now,
            }
            rec = existing.get(hh["functional_record_id"])
            if rec:
                rec.write(vals)
            else:
                Result.create(vals)
        self.rpcms_collected = True

    def _rpcms_rules(self):
        """The rules this list ran with. Lists from before 18 Dec 2026 kept
        RPCMS's own simple rules ({field, operator, value}); read those as the
        PBMS rules they were compiled into."""
        self.ensure_one()
        rules = json.loads(self.rpcms_rules_snapshot or "null")
        if rules is None:
            return self.program_id._rpcms_rules_snapshot()
        if rules and "field" in rules[0]:
            code = self.program_id.program_mnemonic
            return ([{"description": "Households assigned to this programme", "scope": True,
                      "operator": "NONE", "domain": domain_for("enrolled_in", "=", code)}]
                    + [{"description": f"{r['field']} {r['operator']} {r['value']}",
                        "scope": False, "operator": "INTERSECT",
                        "domain": domain_for(r["field"], r["operator"], r["value"])}
                       for r in rules])
        return rules

    def _rpcms_collect_entitlements(self):
        self.ensure_one()
        computed = list_registrants(self.beneficiary_list_id)
        expected = self.number_of_registrants or 0
        if len(computed) < expected or not all(v["complete"] for v in computed.values()):
            return False  # PBMS is still computing; the cron will come back
        cycle = self.disbursement_cycle_id
        program = cycle.program_id
        eligible = {r.internal_record_id: r for r in program.rpcms_result_ids.filtered("eligible")}
        Ent = self.env["g2p.refugee.entitlement"].sudo()
        existing = {e.household_ref: e for e in Ent.search([("cycle_id", "=", cycle.id)])}
        seen, now = set(), fields.Datetime.now()
        # Who in each household receives it (models/distribution.py).
        members = household_members([rid for rid in computed if rid in eligible])
        for rid, ent in computed.items():
            res = eligible.get(rid)
            # Only eligible households: checked here as well as by PBMS.
            if not res or ent["amount"] <= 0:
                continue
            seen.add(res.household_ref)
            old = existing.get(res.household_ref)
            if old and old.distribution_started:
                # Distribution started: what refugees received is history. A
                # re-assignment never changes it, whatever the new amount.
                continue
            vals = {"cycle_id": cycle.id, "list_id": self.id, "household_ref": res.household_ref,
                    "internal_record_id": rid, "location": res.location,
                    "partner_ref": res.partner_ref,
                    "serving_partners": res.serving_partners,
                    "benefit_type": program.rpcms_benefit_type,
                    "amount": ent["amount"], "state": "assigned", "assigned_at": now}
            if res.household_ref in existing:
                rec = existing[res.household_ref]
                rec.write(vals)
            else:
                rec = Ent.create(vals)
            rec._rpcms_build_distribution(members.get(rid, []))
        for ref, old in existing.items():
            if ref not in seen and old.state == "assigned" and not old.distribution_started:
                old.state = "superseded"
        self.rpcms_collected = True
        return True

    @api.model
    def _cron_rpcms_collect(self):
        pending = self.search([("program_id.is_refugee_programme", "=", True),
                               ("eligibility_process_status", "=", "complete"),
                               ("rpcms_collected", "=", False)], limit=20)
        for rec in pending:
            try:
                rec._rpcms_collect()
            except Exception as exc:  # noqa: BLE001 - one bad list must not stop the rest
                _logger.warning("RPCMS collect failed for list %s: %s", rec.id, exc)


def _line(why):
    mark = {True: "✓", False: "✗", None: "?"}[why["passed"]]
    return f"{mark} {why['text']}" + (f" ({why['actual']})" if why["actual"] else "")


def _mismatch(eligible, reasons):
    """Does PBMS's decision differ from what the rules say? Rule 1 starts the
    set; INTERSECT keeps those that also pass, EXCEPT drops those that pass.
    Unknown when a rule cannot be read here: then never flagged."""
    expected = True
    for x in reasons:
        if x["passed"] is None:
            return False
        if x["operator"] == "EXCEPT":
            expected = expected and not x["passed"]
        else:
            expected = expected and x["passed"]
    return eligible != expected
