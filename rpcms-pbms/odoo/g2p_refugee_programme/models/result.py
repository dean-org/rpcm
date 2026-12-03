from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .currency import money
from .program import _notify

# Who may authenticate a refugee and record a handover: the people who run
# distributions, and programme administrators.
HANDOVER_GROUPS = ("g2p_pbms.group_disbursement_operation",
                   "g2p_pbms.group_program_administration",
                   "g2p_pbms.group_program_super_administration")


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
    household_ref = fields.Char("Household (ProGres ID)", required=True)
    internal_record_id = fields.Char(required=True)
    household_size = fields.Integer()
    children = fields.Integer()
    location = fields.Char()
    partner_ref = fields.Char("Registered by")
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

    AT DISTRIBUTION the refugee comes to the office. The officer presses
    Authenticate: the browser goes to eSignet, the refugee's fingerprint or
    face is matched (by UNHCR BIMS, mocked here) against the household's
    ProGres ID, and the entitlement shows Authenticated for the provider's
    validity window. The officer hands the assistance over and presses Record
    handover: the entitlement becomes Collected, with who, when and the
    authentication reference. One authentication, one handover.

    RPCMS records the handover; it pays nothing.
    """

    _name = "g2p.refugee.entitlement"
    _inherit = ["rpcms.money.fields", "g2p.beneficiary.auth.mixin"]
    _description = "RPCMS household entitlement"
    _order = "cycle_id desc, household_ref"

    cycle_id = fields.Many2one("g2p.disbursement.cycle", required=True, ondelete="cascade",
                               index=True)
    program_id = fields.Many2one(related="cycle_id.program_id", store=True)
    list_id = fields.Many2one("g2p.beneficiary.list", string="PBMS list", ondelete="set null")
    household_ref = fields.Char("Household (ProGres ID)", required=True)
    internal_record_id = fields.Char(required=True)
    location = fields.Char()
    partner_ref = fields.Char("Registered by")
    benefit_type = fields.Char()
    amount = fields.Float("Amount", digits=(16, 0))
    state = fields.Selection([("assigned", "Assigned"), ("superseded", "Superseded")],
                             default="assigned", required=True)
    assigned_at = fields.Datetime()
    cycle_state = fields.Selection(related="cycle_id.rpcms_state", string="Cycle status")

    # --- distribution -------------------------------------------------------
    collected = fields.Boolean(readonly=True, copy=False, index=True)
    collected_at = fields.Datetime("Handed over at", readonly=True, copy=False)
    collected_by_id = fields.Many2one("res.users", "Handed over by", readonly=True, copy=False)
    collected_auth_reference = fields.Char("Authentication reference (handover)",
                                           readonly=True, copy=False)
    distribution_status = fields.Selection(
        [("not_authenticated", "Not authenticated"), ("authenticated", "Authenticated"),
         ("expired", "Authentication expired"), ("collected", "Collected"),
         ("superseded", "Superseded")],
        string="Status", compute="_compute_distribution_status")

    _sql_constraints = [("cycle_household_unique", "unique(cycle_id, household_ref)",
                         "One entitlement per household per cycle.")]

    @api.depends("household_ref", "cycle_id.rpcms_name")
    def _compute_display_name(self):
        for rec in self:
            cycle = rec.cycle_id.rpcms_name or rec.cycle_id.display_name or ""
            rec.display_name = f"{rec.household_ref} · {cycle}" if cycle else rec.household_ref

    @api.depends("state", "collected", "beneficiary_authenticated_at")
    def _compute_distribution_status(self):
        for rec in self:
            if rec.collected:
                rec.distribution_status = "collected"
            elif rec.state == "superseded":
                rec.distribution_status = "superseded"
            elif rec.beneficiary_auth_fresh:
                rec.distribution_status = "authenticated"
            elif rec.beneficiary_authenticated_at:
                rec.distribution_status = "expired"
            else:
                rec.distribution_status = "not_authenticated"

    # --- authentication hooks (g2p_beneficiary_authentication) ---------------
    def _beneficiary_auth_subject(self):
        # The household's ProGres ID: the refugee must prove they are it.
        return self.household_ref

    def _rpcms_check_may_distribute(self):
        if not self.env.is_superuser() and \
                not any(self.env.user.has_group(g) for g in HANDOVER_GROUPS):
            raise UserError(_("Only distribution officers and programme administrators can "
                              "authenticate refugees and record handovers."))
        for rec in self:
            if rec.collected:
                raise UserError(_("%(hh)s already collected this entitlement on %(at)s.",
                                  hh=rec.household_ref, at=rec.collected_at))
            if rec.state != "assigned":
                raise UserError(_("%s's entitlement was superseded by a later assignment.",
                                  rec.household_ref))
            if rec.cycle_id.rpcms_state != "active":
                raise UserError(_("Distribution happens in an active cycle; %s is not active.",
                                  rec.cycle_id.rpcms_name or rec.cycle_id.display_name))

    def _beneficiary_auth_check(self):
        self._rpcms_check_may_distribute()

    def _beneficiary_auth_return_url(self):
        # Back to the cycle, where the officer works through the list.
        return f"/web#id={self.cycle_id.id}&model=g2p.disbursement.cycle&view_type=form"

    # --- handover -------------------------------------------------------------
    def action_rpcms_authenticate(self):
        return self.action_beneficiary_authenticate()

    def action_rpcms_record_handover(self):
        """The refugee has been authenticated and has received the assistance."""
        self.ensure_one()
        self._rpcms_check_may_distribute()
        if not self.beneficiary_auth_fresh:
            raise UserError(_("Authenticate %s first: a handover needs a valid biometric "
                              "authentication of the household's ProGres ID.",
                              self.household_ref))
        ref = self.beneficiary_auth_reference
        self._beneficiary_auth_consume()
        self.sudo().write({"collected": True, "collected_at": fields.Datetime.now(),
                           "collected_by_id": self.env.user.id,
                           "collected_auth_reference": ref})
        return _notify(_("%(hh)s: handover recorded (%(amount)s, authentication %(ref)s).",
                         hh=self.household_ref, amount=money(self.env, self.amount),
                         ref=ref), "success")
