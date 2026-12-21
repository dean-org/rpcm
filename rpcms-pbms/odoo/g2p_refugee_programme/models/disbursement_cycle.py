from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .program import _notify


class G2PDisbursementCycle(models.Model):
    """A refugee programme's disbursement cycle, run the PBMS way (18 Dec 2026).

    Created in Disbursement Cycles (Create New Cycle, with an end date), its
    list made there (PBMS works out each household's entitlement) and approved
    in Approvals, as on OpenG2P's play PBMS. RPCMS adds the distribution
    status, which FOLLOWS the list instead of being set by buttons:

      Awaiting approval     until OPM approves the cycle's list
      Open for distribution once it is approved: the desk verifies and hands out
      Closed                after Close cycle: nothing more is handed out

    (Until 18 Dec 2026 officers pressed Activate, Assign entitlements and
    Close, and a refugee list was never approved.)
    """

    _name = "g2p.disbursement.cycle"          # required beside a list _inherit
    _inherit = ["g2p.disbursement.cycle", "rpcms.money.fields"]

    rpcms_name = fields.Char("Cycle name", help="e.g. 2026-11")
    rpcms_end_date = fields.Date("Cycle end")
    # The stored values stay draft / active / closed, which the Distribution
    # screens already test; only the labels say what they now mean.
    rpcms_state = fields.Selection(
        [("draft", "Awaiting approval"), ("active", "Open for distribution"),
         ("closed", "Closed")],
        string="Distribution status", compute="_compute_rpcms_state", store=True,
        readonly=True, copy=False)
    rpcms_closed = fields.Boolean("Closed", readonly=True, copy=False)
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

    @api.depends("rpcms_closed", "beneficiary_list_ids.workflow_approval_status")
    def _compute_rpcms_state(self):
        for rec in self:
            if rec.rpcms_closed:
                rec.rpcms_state = "closed"
            elif rec.beneficiary_list_ids.filtered(
                    lambda b: b.workflow_approval_status == "APPROVED"):
                rec.rpcms_state = "active"
            else:
                rec.rpcms_state = "draft"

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
                # From the Create New Cycle wizard (wizards/disbursement_cycle_wizard.py).
                if not vals.get("rpcms_end_date") and self.env.context.get("rpcms_cycle_end"):
                    vals["rpcms_end_date"] = self.env.context["rpcms_cycle_end"]
                if program.program_status != "ACTIVE":
                    raise UserError(f"{program.program_mnemonic} is closed.")
                if not program._rpcms_approved_enrolment_list():
                    raise UserError("Approve an enrolment list first (Enrolment Cycles, then "
                                    "Approvals): a cycle's entitlements go to the households "
                                    "on the approved list.")
                if vals.get("rpcms_name") and self.search_count(
                        [("program_id", "=", program.id), ("rpcms_name", "=", vals["rpcms_name"])]):
                    raise UserError(f"{program.program_mnemonic} already has a cycle "
                                    f"called {vals['rpcms_name']}.")
        return super().create(vals_list)

    # --------------------------------------------------------------- buttons
    def action_rpcms_close(self):
        """Nothing more is handed out in this cycle."""
        self.ensure_one()
        if self.rpcms_state == "closed":
            raise UserError("This cycle is already closed.")
        if self.rpcms_assignment_state == "PBMS computing…":
            raise UserError("Entitlements are still being computed in this cycle.")
        self.rpcms_closed = True
        return _notify("Cycle closed.", "success")
