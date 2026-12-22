"""Distribution: the step after entitlements are assigned (10 Dec 2026).

WHO A LINE IS FOR
  A programme is for the WHOLE HOUSEHOLD (cash for food, shelter support) or
  for a GROUP of people in it (children, adults, the elderly...), set on the
  programme as "Who receives it". A household-wide entitlement is one line,
  for the head. A group entitlement is one line PER ELIGIBLE PERSON, each with
  its share: a household with three children has three lines, and one child's
  share may be collected today and another's next week.

WHO IS AUTHENTICATED
  The person collecting. An adult collects their own share. A child's share
  is collected by an adult of the same household (the head unless the
  officer picks another), and it is that adult who is authenticated: a small
  child cannot give a usable fingerprint. The receipt names both.

THE STEPS
  Not verified -> Verify (eSignet: fingerprint or face, matched by UNHCR BIMS
  against the collector's own ProGres ID) -> Verified, for the provider's
  validity window -> Mark distributed -> Distributed, with a numbered receipt.
  One verification, one distribution.

RPCMS records what was handed over; it pays nothing.
"""

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .currency import money
from .rpcms_db import ADULT_AGE, BENEFIT_TYPES

# Who may verify a refugee and mark aid distributed: the people who run
# distributions, and programme administrators.
DISTRIBUTION_GROUPS = ("g2p_pbms.group_disbursement_operation",
                       "g2p_pbms.group_program_administration",
                       "g2p_pbms.group_program_super_administration")

STATUSES = [("not_verified", "Not verified"), ("verified", "Verified"),
            ("expired", "Verification expired"), ("distributed", "Distributed"),
            ("superseded", "Superseded")]


class G2PRefugeeHouseholdMember(models.Model):
    """The household's members when the entitlement was assigned.

    A copy, so that a line and its receipt keep saying who the aid was for
    even if the household changes in the registry later. Name, sex, age and
    relationship were given to RPCMS at registration; none of it comes from
    ProGres, which only authenticates.
    """

    _name = "g2p.refugee.household.member"
    _description = "RPCMS household member (at assignment)"
    _order = "entitlement_id, is_head desc, age desc, id"

    entitlement_id = fields.Many2one("g2p.refugee.entitlement", required=True,
                                     ondelete="cascade", index=True)
    progres_id = fields.Char("ProGres ID", required=True)
    name = fields.Char()
    sex = fields.Char()
    age = fields.Integer()
    relationship = fields.Char()
    is_head = fields.Boolean(compute="_compute_is_head", store=True)
    is_adult = fields.Boolean(compute="_compute_is_head", store=True)

    @api.depends("relationship", "age")
    def _compute_is_head(self):
        for rec in self:
            rec.is_head = rec.relationship == "HEAD"
            rec.is_adult = (rec.age or 0) >= ADULT_AGE

    @api.depends("name", "progres_id", "age", "relationship")
    def _compute_display_name(self):
        for rec in self:
            rel = (rec.relationship or "").replace("_", " ").lower()
            rec.display_name = (f"{rec.name or '?'} ({rec.progres_id}), {rec.age}"
                                + (f", {rel}" if rel else ""))


class G2PRefugeeDistribution(models.Model):
    """One person's share of one entitlement, and its distribution."""

    _name = "g2p.refugee.distribution"
    _inherit = ["rpcms.money.fields", "g2p.beneficiary.auth.mixin"]
    _description = "RPCMS distribution line"
    _order = "cycle_id desc, household_ref, recipient_age desc, id"
    _rec_name = "recipient_name"

    entitlement_id = fields.Many2one("g2p.refugee.entitlement", required=True,
                                     ondelete="cascade", index=True, readonly=True)
    cycle_id = fields.Many2one(related="entitlement_id.cycle_id", store=True, index=True)
    program_id = fields.Many2one(related="entitlement_id.program_id", store=True, index=True)
    household_ref = fields.Char(related="entitlement_id.household_ref", store=True,
                                string="Household")
    location = fields.Char(related="entitlement_id.location")
    serving_partners = fields.Char(related="entitlement_id.serving_partners")
    benefit_type = fields.Char(related="entitlement_id.benefit_type")
    entitlement_state = fields.Selection(related="entitlement_id.state")
    cycle_state = fields.Selection(related="cycle_id.rpcms_state", string="Cycle status")

    recipient_id = fields.Many2one("g2p.refugee.household.member", "Receives",
                                   required=True, readonly=True, ondelete="restrict")
    recipient_name = fields.Char(related="recipient_id.name", store=True, string="Recipient")
    recipient_progres_id = fields.Char(related="recipient_id.progres_id", store=True,
                                       string="Recipient's ProGres ID")
    # Name and ID in one column, so the ID is never cut off in a narrow table.
    recipient_label = fields.Char("Recipient", compute="_compute_recipient_label")
    recipient_age = fields.Integer(related="recipient_id.age", store=True, string="Age")
    recipient_is_minor = fields.Boolean(compute="_compute_recipient_is_minor", store=True)
    # Who stands at the scanner and takes the aid. The recipient, unless a minor.
    collector_id = fields.Many2one(
        "g2p.refugee.household.member", "Collected by", ondelete="restrict",
        domain="[('entitlement_id', '=', entitlement_id), ('is_adult', '=', True)]",
        help="The person who is authenticated and takes the aid. For a child, an "
             "adult of the same household; otherwise the recipient themselves.")
    collector_progres_id = fields.Char(related="collector_id.progres_id",
                                       string="Collector's ProGres ID")
    amount = fields.Float("Amount", digits=(16, 0), readonly=True)

    distributed = fields.Boolean(readonly=True, copy=False, index=True)
    distributed_at = fields.Datetime(readonly=True, copy=False)
    distributed_by_id = fields.Many2one("res.users", "Distributed by", readonly=True,
                                        copy=False)
    distributed_auth_reference = fields.Char("Verification reference", readonly=True,
                                             copy=False)
    # Frozen at distribution: who actually collected, as authenticated.
    collected_by_name = fields.Char("Collected by (name)", readonly=True, copy=False)
    collected_by_progres_id = fields.Char("Collected by (ProGres ID)", readonly=True,
                                          copy=False)
    receipt_number = fields.Char(readonly=True, copy=False, index=True)
    receipt_prints = fields.Integer(readonly=True, copy=False)

    status = fields.Selection(STATUSES, compute="_compute_status")

    _sql_constraints = [
        ("entitlement_recipient_unique", "unique(entitlement_id, recipient_id)",
         "One line per person per entitlement."),
        ("receipt_unique", "unique(receipt_number)", "Receipt numbers are unique."),
    ]

    @api.depends("recipient_age")
    def _compute_recipient_is_minor(self):
        for rec in self:
            rec.recipient_is_minor = (rec.recipient_age or 0) < ADULT_AGE

    @api.depends("recipient_name", "household_ref")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = f"{rec.recipient_name or '?'} · {rec.household_ref or ''}"

    @api.depends("distributed", "entitlement_state", "beneficiary_authenticated_at")
    def _compute_status(self):
        for rec in self:
            if rec.distributed:
                rec.status = "distributed"
            elif rec.entitlement_state == "superseded":
                rec.status = "superseded"
            elif rec.beneficiary_auth_fresh:
                rec.status = "verified"
            elif rec.beneficiary_authenticated_at:
                rec.status = "expired"
            else:
                rec.status = "not_verified"

    @api.constrains("collector_id", "recipient_id")
    def _check_collector(self):
        for rec in self:
            c = rec.collector_id
            if not c:
                continue
            if c.entitlement_id != rec.entitlement_id:
                raise ValidationError(_("%s is not in household %s.", c.display_name,
                                        rec.household_ref))
            if c != rec.recipient_id and not rec.recipient_is_minor:
                raise ValidationError(_("%s is an adult and collects their own share.",
                                        rec.recipient_name))
            if not c.is_adult:
                raise ValidationError(_("%s is a minor: a share is collected by an adult.",
                                        c.display_name))

    def write(self, vals):
        # `readonly` is only a screen hint: through the API anyone with write
        # access could mark a share distributed without a verification. Users
        # may choose who collects, nothing else; our own code writes with sudo.
        protected = set(vals) - {"collector_id"}
        if protected and not self.env.su:
            raise AccessError(_("Only who collects a share can be changed directly, "
                                "not: %s.", ", ".join(sorted(protected))))
        if "collector_id" in vals:
            for rec in self:
                if rec.distributed and vals["collector_id"] != rec.collector_id.id:
                    raise UserError(_("%s was already distributed; who collected it is "
                                      "history.", rec.display_name))
            res = super().write(vals)
            # A verification proved the PREVIOUS collector. It does not carry over.
            self.filtered(lambda r: not r.distributed and r.beneficiary_auth_transaction_id) \
                .sudo().write({"beneficiary_auth_transaction_id": False,
                               "beneficiary_authenticated_at": False,
                               "beneficiary_auth_reference": False})
            return res
        return super().write(vals)

    # --- checks ----------------------------------------------------------------
    def _rpcms_check_may_distribute(self):
        if not self.env.is_superuser() and \
                not any(self.env.user.has_group(g) for g in DISTRIBUTION_GROUPS):
            raise UserError(_("Only distribution officers and programme administrators can "
                              "verify refugees and mark aid distributed."))
        for rec in self:
            if rec.distributed:
                raise UserError(_("%(who)s's share was already distributed on %(at)s "
                                  "(receipt %(no)s).", who=rec.recipient_name,
                                  at=rec.distributed_at, no=rec.receipt_number))
            if rec.entitlement_state != "assigned":
                raise UserError(_("%s's entitlement was superseded by a later assignment.",
                                  rec.household_ref))
            if rec.cycle_state != "active":
                raise UserError(_("%s is not open for distribution: its list is not "
                                  "approved yet, or the cycle is closed.",
                                  rec.cycle_id.rpcms_name or rec.cycle_id.display_name))
            if not rec.collector_id:
                raise UserError(_("%s is a child: choose the adult of the household who "
                                  "collects the share first.", rec.recipient_name))

    # --- authentication hooks (g2p_beneficiary_authentication) ---------------
    def _beneficiary_auth_subject(self):
        # The person at the scanner must prove their OWN ProGres ID.
        return self.collector_id.progres_id

    def _beneficiary_auth_check(self):
        self._rpcms_check_may_distribute()

    def _beneficiary_auth_return_url(self):
        # Back to this line: it now says Verified, and Mark distributed is on it.
        return f"/web#id={self.id}&model={self._name}&view_type=form"

    # --- actions -----------------------------------------------------------------
    @api.depends("recipient_name", "recipient_progres_id")
    def _compute_recipient_label(self):
        for rec in self:
            rec.recipient_label = " · ".join(
                x for x in (rec.recipient_name, rec.recipient_progres_id) if x)

    def action_rpcms_verify(self):
        return self.action_beneficiary_authenticate()

    def action_rpcms_mark_distributed(self):
        """The collector was verified and has received the aid."""
        self.ensure_one()
        self._rpcms_check_may_distribute()
        # One share per person per cycle: someone who moved household
        # mid-cycle may hold a line in both, but only one is ever handed over.
        other = self.sudo().search([
            ("cycle_id", "=", self.cycle_id.id), ("id", "!=", self.id),
            ("recipient_progres_id", "=", self.recipient_progres_id),
            ("distributed", "=", True)], limit=1)
        if other:
            raise UserError(_("%(who)s already received a share in this cycle with "
                              "household %(hh)s (receipt %(receipt)s).",
                              who=f"{self.recipient_name} ({self.recipient_progres_id})",
                              hh=other.household_ref, receipt=other.receipt_number))
        if not self.beneficiary_auth_fresh:
            raise UserError(_("Verify %s first: distribution needs a valid biometric "
                              "verification of the person collecting.",
                              self.collector_id.display_name))
        ref = self.beneficiary_auth_reference
        self._beneficiary_auth_consume()
        number = self.env["ir.sequence"].sudo().next_by_code("g2p.refugee.distribution.receipt")
        self.sudo().write({"distributed": True, "distributed_at": fields.Datetime.now(),
                           "distributed_by_id": self.env.user.id,
                           "distributed_auth_reference": ref,
                           "collected_by_name": self.collector_id.name,
                           "collected_by_progres_id": self.collector_id.progres_id,
                           "receipt_number": number, "receipt_prints": 1})
        # The receipt is the answer: the officer prints it and hands it over.
        return self._rpcms_receipt_action()

    def action_rpcms_print_receipt(self):
        """Print the receipt again. Every print after the first says COPY."""
        done = self.filtered("distributed")
        if not done:
            raise UserError(_("Only a distributed share has a receipt."))
        for rec in done:
            rec.sudo().receipt_prints = rec.receipt_prints + 1
        return done._rpcms_receipt_action()

    def _rpcms_receipt_action(self):
        return self.env.ref("g2p_refugee_programme.action_report_distribution_receipt") \
            .report_action(self, config=False)  # never the layout wizard instead

    def _rpcms_receipt_values(self):
        """What the receipt prints, in one place (also used by the tests)."""
        self.ensure_one()
        return {
            "number": self.receipt_number,
            "copy": self.receipt_prints > 1,
            "programme": self.program_id.description or self.program_id.program_mnemonic,
            "programme_code": self.program_id.program_mnemonic,
            "cycle": self.cycle_id.rpcms_name or self.cycle_id.display_name,
            "household": self.household_ref,
            "location": self.location or "",
            "recipient": f"{self.recipient_name} ({self.recipient_progres_id})",
            "collected_by": (f"{self.collected_by_name} ({self.collected_by_progres_id})"
                             if self.collected_by_progres_id != self.recipient_progres_id
                             else ""),
            "benefit": dict(BENEFIT_TYPES).get(self.benefit_type, self.benefit_type or ""),
            "amount": money(self.env, self.amount),
            "at": fields.Datetime.context_timestamp(self, self.distributed_at)
            .strftime("%d %b %Y %H:%M") if self.distributed_at else "",
            "officer": self.distributed_by_id.name or "",
            "partner": self.serving_partners or "",
            "verification": self.distributed_auth_reference or "",
        }


class G2PRefugeeEntitlementDistribution(models.Model):
    """The household entitlement's side of distribution."""

    _inherit = "g2p.refugee.entitlement"

    member_ids = fields.One2many("g2p.refugee.household.member", "entitlement_id",
                                 string="Members (at assignment)")
    distribution_ids = fields.One2many("g2p.refugee.distribution", "entitlement_id",
                                       string="Distribution")
    # Stored, so assignment can see at a glance that the household's
    # entitlement is history and must not be re-assigned.
    distribution_started = fields.Boolean(compute="_compute_distribution", store=True,
                                          index=True)
    line_count = fields.Integer("Shares", compute="_compute_distribution", store=True)
    distributed_count = fields.Integer("Distributed", compute="_compute_distribution",
                                       store=True)
    distributed_amount = fields.Float("Amount distributed", digits=(16, 0),
                                      compute="_compute_distribution", store=True)
    distribution_status = fields.Selection(
        [("no_recipient", "Nobody to receive it"), ("waiting", "Not distributed"),
         ("partly", "Partly distributed"), ("distributed", "Distributed"),
         ("superseded", "Superseded")],
        string="Status", compute="_compute_distribution_status")
    distribution_progress = fields.Char("Distributed", compute="_compute_distribution_status")
    rpcms_elsewhere_note = fields.Char(
        "Receives elsewhere", readonly=True,
        help="Members left without a share here because they already receive in "
             "another household this cycle (they moved after distribution started).")

    @api.depends("distribution_ids.distributed", "distribution_ids.amount")
    def _compute_distribution(self):
        for rec in self:
            done = rec.distribution_ids.filtered("distributed")
            rec.line_count = len(rec.distribution_ids)
            rec.distributed_count = len(done)
            rec.distributed_amount = sum(done.mapped("amount"))
            rec.distribution_started = bool(done)

    @api.depends("state", "line_count", "distributed_count")
    def _compute_distribution_status(self):
        for rec in self:
            rec.distribution_progress = f"{rec.distributed_count} of {rec.line_count}"
            if rec.line_count and rec.distributed_count == rec.line_count:
                rec.distribution_status = "distributed"
            elif rec.state == "superseded":
                rec.distribution_status = "superseded"
            elif rec.distributed_count:
                rec.distribution_status = "partly"
            elif not rec.line_count:
                rec.distribution_status = "no_recipient"
            else:
                rec.distribution_status = "waiting"

    def _rpcms_build_distribution(self, members):
        """(Re)make this entitlement's lines from the household's members.

        Never touches an entitlement that has started distributing: what was
        handed out is history. Otherwise the lines are replaced, never
        duplicated, so assigning again is always safe.

        One share per person per cycle: a member who already holds a line in
        another household this cycle - handed over, or in a household that has
        started distributing - gets none here (see _rpcms_held_elsewhere). The
        share stays what it would have been, so nobody's share grows.
        """
        from .rpcms_db import default_collector, line_group, may_collect_for, recipients

        self.ensure_one()
        if self.distribution_started:
            return
        program = self.program_id
        chosen = recipients(line_group(program.rpcms_recipient, program.rpcms_given), members)
        share = (self.amount or 0.0) / len(chosen) if chosen else 0.0
        held = self._rpcms_held_elsewhere([m["individual_progres_id"] for m in chosen])
        note = " ".join(f"{pid} already receives in {hh} this cycle."
                        for pid, hh in sorted(held.items())) or False
        if self.rpcms_elsewhere_note != note:
            self.sudo().rpcms_elsewhere_note = note
        chosen = [m for m in chosen if m["individual_progres_id"] not in held]
        same = sorted((m["individual_progres_id"], share) for m in chosen) == sorted(
            (line.recipient_progres_id, line.amount) for line in self.distribution_ids)
        if same and self.distribution_ids:
            # Nothing changed (a Refresh): keep the lines, and with them any
            # verification an officer has just done.
            return
        self.distribution_ids.sudo().unlink()
        self.member_ids.sudo().unlink()
        Member = self.env["g2p.refugee.household.member"].sudo()
        snap = {}
        for m in members:
            if not m.get("individual_progres_id"):
                continue
            snap[m["individual_progres_id"]] = Member.create({
                "entitlement_id": self.id, "progres_id": m["individual_progres_id"],
                "name": m.get("member_name"), "sex": m.get("sex"), "age": m.get("age") or 0,
                "relationship": m.get("relationship_to_head")})
        if not chosen:
            return
        adult = default_collector(members)
        Line = self.env["g2p.refugee.distribution"].sudo()
        for m in chosen:
            collector = (adult if may_collect_for(m) else m)
            Line.create({
                "entitlement_id": self.id,
                "recipient_id": snap[m["individual_progres_id"]].id,
                "collector_id": snap[collector["individual_progres_id"]].id if collector else False,
                "amount": share})

    def _rpcms_held_elsewhere(self, progres_ids):
        """{progres_id: household_ref} for those already served this cycle elsewhere.

        Held elsewhere = a line in this cycle under another entitlement that
        was handed over, or whose entitlement has started distributing and is
        not superseded (its lines are frozen, so it will be handed over).
        Entitlements still being rebuilt do not count: they are rebuilt from
        the registry's current members in the same pass.
        """
        self.ensure_one()
        if not progres_ids:
            return {}
        lines = self.env["g2p.refugee.distribution"].sudo().search([
            ("cycle_id", "=", self.cycle_id.id),
            ("entitlement_id", "!=", self.id),
            ("recipient_progres_id", "in", progres_ids),
            "|", ("distributed", "=", True),
            "&", ("entitlement_id.distribution_started", "=", True),
                 ("entitlement_id.state", "!=", "superseded")])
        return {line.recipient_progres_id: line.household_ref for line in lines}

    def action_rpcms_open_distribution(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "g2p_refugee_programme.action_rpcms_distribution")
        action["domain"] = [("entitlement_id", "=", self.id)]
        action["context"] = {"create": False}
        action["name"] = f"Distribution · {self.household_ref}"
        return action
