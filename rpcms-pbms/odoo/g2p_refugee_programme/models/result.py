from odoo import api, fields, models


class G2PRefugeeEligibilityResult(models.Model):
    """PBMS's eligibility verdict for one household, with the reason.

    One row per (programme, household): a re-run updates it in place, so
    results never duplicate. `eligible` is PBMS's decision (the household is on
    PBMS's list); `explanation` evaluates the same rules to say why.
    """

    _name = "g2p.refugee.eligibility.result"
    _description = "RPCMS household eligibility result"
    _order = "eligible desc, household_ref"

    program_id = fields.Many2one("g2p.program.definition", required=True, ondelete="cascade",
                                 index=True)
    list_id = fields.Many2one("g2p.beneficiary.list", string="PBMS list", ondelete="set null")
    household_ref = fields.Char("Household", required=True,
                                help="The household's reference in the registry: HH-<year>-<number>, "
                                     "or the head's ProGres ID for a household registered "
                                     "before 8 Dec 2026.")
    internal_record_id = fields.Char(required=True)
    household_size = fields.Integer()
    children = fields.Integer()
    recipient_count = fields.Integer(
        "People receiving", help="How many in the household receive the aid: 1 for a "
                                 "programme for the whole household, else the household's "
                                 "count of the programme's group (e.g. its children).")
    location = fields.Char()
    partner_ref = fields.Char("Registered by")
    serving_partners = fields.Char(
        "Served by", help="The partner linked to this programme who works in the "
                          "household's zone, when the result was collected - one "
                          "partner per zone. Worked out from where the household "
                          "is; nobody assigns it.")
    eligible = fields.Boolean()
    status = fields.Selection([("eligible", "Eligible"), ("not_eligible", "Not eligible")],
                              compute="_compute_status")
    explanation = fields.Text()
    mismatch = fields.Boolean(help="PBMS's verdict differs from the rule explanation")
    evaluated_at = fields.Datetime()

    _sql_constraints = [("program_household_unique", "unique(program_id, household_ref)",
                         "One result per household per programme.")]

    def _compute_status(self):
        for rec in self:
            rec.status = "eligible" if rec.eligible else "not_eligible"


class G2PRefugeeEntitlement(models.Model):
    """The entitlement PBMS computed for one household in one cycle.

    Recorded, never paid. One row per (cycle, household); a household a later
    run no longer lists is marked superseded, not deleted.

    Distribution (models/distribution.py) splits it into one line per person
    who receives it - the head, for a programme for the whole household - and
    each line is verified biometrically and marked distributed on its own.
    """

    _name = "g2p.refugee.entitlement"
    _inherit = ["rpcms.money.fields"]
    _description = "RPCMS household entitlement"
    _order = "cycle_id desc, household_ref"

    cycle_id = fields.Many2one("g2p.disbursement.cycle", required=True, ondelete="cascade",
                               index=True)
    program_id = fields.Many2one(related="cycle_id.program_id", store=True)
    list_id = fields.Many2one("g2p.beneficiary.list", string="PBMS list", ondelete="set null")
    household_ref = fields.Char("Household", required=True,
                                help="The household's reference in the registry: HH-<year>-<number>, "
                                     "or the head's ProGres ID for a household registered "
                                     "before 8 Dec 2026.")
    internal_record_id = fields.Char(required=True)
    location = fields.Char()
    partner_ref = fields.Char("Registered by")
    serving_partners = fields.Char(
        "Served by", help="The partner linked to the programme who works in the "
                          "household's zone, when the entitlement was assigned - "
                          "one partner per zone.")
    benefit_type = fields.Char()
    amount = fields.Float("Amount", digits=(16, 0))
    state = fields.Selection([("assigned", "Assigned"), ("superseded", "Superseded")],
                             default="assigned", required=True)
    assigned_at = fields.Datetime()
    cycle_state = fields.Selection(related="cycle_id.rpcms_state", string="Cycle status")

    _sql_constraints = [("cycle_household_unique", "unique(cycle_id, household_ref)",
                         "One entitlement per household per cycle.")]

    @api.depends("household_ref", "cycle_id.rpcms_name")
    def _compute_display_name(self):
        for rec in self:
            cycle = rec.cycle_id.rpcms_name or rec.cycle_id.display_name or ""
            rec.display_name = f"{rec.household_ref} · {cycle}" if cycle else rec.household_ref
