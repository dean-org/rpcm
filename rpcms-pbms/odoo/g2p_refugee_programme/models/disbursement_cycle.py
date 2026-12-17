import uuid

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .currency import money
from .program import _notify


class G2PDisbursementCycle(models.Model):
    """Step 8 and 9: a refugee programme's cycle, Draft -> Active -> Closed."""

    _name = "g2p.disbursement.cycle"          # required beside a list _inherit
    _inherit = ["g2p.disbursement.cycle", "rpcms.money.fields"]

    rpcms_name = fields.Char("Cycle name", help="e.g. 2026-11")
    rpcms_end_date = fields.Date("Cycle end")
    rpcms_state = fields.Selection([("draft", "Draft"), ("active", "Active"), ("closed", "Closed")],
                                   string="Cycle status", default="draft", required=True,
                                   copy=False, tracking=False)
    is_refugee_cycle = fields.Boolean(related="program_id.is_refugee_programme")
    rpcms_entitlement_ids = fields.One2many("g2p.refugee.entitlement", "cycle_id",
                                            string="Entitlements")
    rpcms_entitlement_count = fields.Integer(compute="_compute_rpcms_totals", string="Entitled")
    rpcms_entitlement_total = fields.Float(compute="_compute_rpcms_totals",
                                           string="Total", digits=(16, 0))
    rpcms_assignment_state = fields.Char(compute="_compute_rpcms_assignment",
                                         string="Assignment")
    # Distribution: the people who receive this cycle's aid (one per household
    # for a whole-household programme, else one per eligible person), how many
    # are verified right now and how many have received their share.
    rpcms_distribution_ids = fields.One2many("g2p.refugee.distribution", "cycle_id")
    rpcms_share_count = fields.Integer(compute="_compute_rpcms_distribution",
                                       string="People to receive")
    rpcms_verified_count = fields.Integer(compute="_compute_rpcms_distribution",
                                          string="Verified now")
    rpcms_distributed_count = fields.Integer(compute="_compute_rpcms_distribution",
                                             string="Distributed")
    rpcms_distributed_total = fields.Float(compute="_compute_rpcms_distribution",
                                           string="Distributed value", digits=(16, 0))

    @api.depends("rpcms_entitlement_ids.amount", "rpcms_entitlement_ids.state")
    def _compute_rpcms_totals(self):
        for rec in self:
            live = rec.rpcms_entitlement_ids.filtered(lambda e: e.state == "assigned")
            rec.rpcms_entitlement_count = len(live)
            rec.rpcms_entitlement_total = sum(live.mapped("amount"))

    def _compute_rpcms_distribution(self):
        for rec in self:
            lines = rec.rpcms_distribution_ids.filtered(
                lambda d: d.distributed or d.entitlement_state == "assigned")
            done = lines.filtered("distributed")
            rec.rpcms_share_count = len(lines)
            rec.rpcms_distributed_count = len(done)
            rec.rpcms_distributed_total = sum(done.mapped("amount"))
            rec.rpcms_verified_count = len(lines.filtered(lambda d: d.status == "verified"))

    def action_rpcms_open_distribution(self):
        """The distribution desk for this cycle: one row per person to receive."""
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "g2p_refugee_programme.action_rpcms_distribution")
        action["domain"] = [("cycle_id", "=", self.id)]
        action["context"] = {"create": False, "search_default_to_distribute": 1,
                             "search_default_group_household": 1}
        action["name"] = f"Distribution · {self.rpcms_name or self.display_name}"
        return action

    def _rpcms_latest_list(self):
        self.ensure_one()
        return self.env["g2p.beneficiary.list"].search(
            [("disbursement_cycle_id", "=", self.id)], order="id desc", limit=1)

    def _compute_rpcms_assignment(self):
        for rec in self:
            lst = rec._rpcms_latest_list() if rec.id else False
            if not lst:
                rec.rpcms_assignment_state = "Not started"
            elif lst.eligibility_process_status in ("pending", "processing") or not lst.rpcms_collected:
                rec.rpcms_assignment_state = "PBMS computing…"
            elif lst.eligibility_process_status == "failed":
                rec.rpcms_assignment_state = "Failed"
            else:
                rec.rpcms_assignment_state = "Complete"

    @api.constrains("program_id", "disbursement_schedule_date", "rpcms_end_date")
    def _check_rpcms_dates(self):
        for rec in self.filtered("is_refugee_cycle"):
            p = rec.program_id
            start, end = rec.disbursement_schedule_date, rec.rpcms_end_date
            if start and end and end < start:
                raise ValidationError("The cycle ends before it starts.")
            if p.rpcms_start_date and start and start < p.rpcms_start_date or \
               p.rpcms_end_date and end and end > p.rpcms_end_date:
                raise ValidationError(f"The cycle must fall within the programme "
                                      f"({p.rpcms_start_date} to {p.rpcms_end_date}).")
            rec._rpcms_refuse_overlap()

    def _rpcms_refuse_overlap(self):
        """Two cycles of one programme never cover the same days.

        A household is entitled once per cycle, so overlapping cycles would
        entitle it twice for one period. Every state counts - a closed cycle
        was still handed out. A cycle without an end covers its start day.
        """
        start = self.disbursement_schedule_date
        if not start:
            return
        end = self.rpcms_end_date or start
        for other in self.search([("program_id", "=", self.program_id.id),
                                  ("id", "!=", self.id),
                                  ("disbursement_schedule_date", "!=", False),
                                  ("disbursement_schedule_date", "<=", end)]):
            o_start = other.disbursement_schedule_date
            o_end = other.rpcms_end_date or o_start
            if o_end >= start:
                name = self.rpcms_name or self.display_name
                o_name = other.rpcms_name or other.display_name
                raise ValidationError(
                    f"{name} overlaps {o_name} ({o_start} to {o_end}): two cycles of one "
                    f"programme cannot cover the same days.")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            program = self.env["g2p.program.definition"].browse(vals.get("program_id"))
            if program.is_refugee_programme:
                if program.program_status != "ACTIVE":
                    raise UserError(f"{program.program_mnemonic} is closed.")
                if not program._rpcms_approved_enrolment_list():
                    raise UserError("Run and approve eligibility first (step 7): a cycle pays "
                                    "out to an approved eligibility list.")
                if vals.get("rpcms_name") and self.search_count(
                        [("program_id", "=", program.id), ("rpcms_name", "=", vals["rpcms_name"])]):
                    raise UserError(f"{program.program_mnemonic} already has a cycle "
                                    f"called {vals['rpcms_name']}.")
        return super().create(vals_list)

    # --------------------------------------------------------------- buttons
    def action_rpcms_activate(self):
        self.ensure_one()
        if self.rpcms_state != "draft":
            raise UserError("Only a draft cycle can be activated.")
        other = self.search([("program_id", "=", self.program_id.id),
                             ("rpcms_state", "=", "active"), ("id", "!=", self.id)], limit=1)
        if other:
            raise UserError(f"Close {other.rpcms_name or other.display_name} first: "
                            "one cycle is active at a time.")
        self.rpcms_state = "active"
        return _notify("Cycle active. Assign entitlements next.", "success")

    def action_rpcms_close(self):
        self.ensure_one()
        if self.rpcms_state != "active":
            raise UserError("Only an active cycle can be closed.")
        if self.rpcms_assignment_state == "PBMS computing…":
            raise UserError("Entitlements are still being computed in this cycle.")
        self.rpcms_state = "closed"
        return _notify("Cycle closed.", "success")

    def action_rpcms_assign(self):
        """Step 9: PBMS takes the households from the approved eligibility list
        and computes each one's entitlement. Re-running replaces, never duplicates."""
        self.ensure_one()
        if self.rpcms_state != "active":
            raise UserError("Activate the cycle first.")
        if self.rpcms_assignment_state == "PBMS computing…" and self._rpcms_latest_list():
            raise UserError("Entitlements are already being computed.")
        p = self.program_id
        if not p.rpcms_eligible_count:
            raise UserError("No household is eligible, so there is nothing to assign.")
        warning = self._rpcms_budget_warning()
        # PBMS computes from its own entitlement rule. Re-assert the amount the
        # programme shows, so what is assigned is always what the user set.
        rule = p.rpcms_entitlement_rule_id
        if rule and rule.quantity != p.rpcms_benefit_amount:
            rule.sudo().write({"quantity": p.rpcms_benefit_amount})
        self.env["g2p.beneficiary.list"].create({
            "disbursement_cycle_id": self.id, "beneficiary_list_id": str(uuid.uuid4())})
        sent = "Sent to PBMS: computing entitlements. Press Refresh in a few seconds."
        if warning:
            return _notify(f"{warning} {sent}", "warning")
        return _notify(sent)

    def _rpcms_budget_warning(self):
        """Warn — do not block — when this assignment outruns the programme amount.

        Whether a programme may be over-committed is OPM's policy call and is
        not settled, and RPCMS pays nothing, so this records and reports rather
        than refusing.
        """
        self.ensure_one()
        p = self.program_id
        if not p.rpcms_total_amount:
            return False
        # Re-assigning replaces this cycle's own entitlements, so what it
        # already holds is available again.
        available = p.rpcms_amount_remaining + self.rpcms_entitlement_total
        # Per household, or per eligible person: PBMS multiplies by the count.
        people = (p.rpcms_eligible_count if (p.rpcms_recipient or "household") == "household"
                  else sum(p.rpcms_result_ids.filtered("eligible").mapped("recipient_count")))
        projected = people * p.rpcms_benefit_amount
        if projected <= available:
            return False
        who = (f"{p.rpcms_eligible_count} households"
               if (p.rpcms_recipient or "household") == "household"
               else f"{people} {p._rpcms_per_label(plural=True)} in "
                    f"{p.rpcms_eligible_count} households")
        return (f"Budget: this assigns about {money(self.env, projected)} to "
                f"{who}, but only "
                f"{money(self.env, available)} of the amount allocated to the programme "
                f"({money(self.env, p.rpcms_total_amount)}) is left. Recorded "
                f"anyway — RPCMS makes no payments — but the programme is "
                f"over-committed.")

    def action_rpcms_refresh(self):
        self.ensure_one()
        lst = self._rpcms_latest_list()
        if not lst:
            raise UserError("Entitlements have not been assigned yet.")
        if not lst._rpcms_collect():
            return _notify("PBMS is still computing entitlements.", "warning")
        p = self.program_id
        msg = (f"{self.rpcms_entitlement_count} entitlements, "
               f"{money(self.env, self.rpcms_entitlement_total)} in this cycle.")
        if p.rpcms_total_amount:
            msg += (f" Programme: {money(self.env, p.rpcms_amount_remaining)} of "
                    f"{money(self.env, p.rpcms_total_amount)} remaining.")
        return _notify(msg, "warning" if p.rpcms_over_budget else "success")
