import logging

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .currency import money
from .rpcms_db import (
    GIVEN_CHOICES,
    BENEFIT_TYPES,
    PBMS_BENEFIT_TYPE,
    RECIPIENT_CHOICES,
    connect,
    count_programme_households,
    domain_for,
    partner_area_code,
    registry_partners,
    rows,
)

_logger = logging.getLogger(__name__)

# Shown after the names when two linked partners work in one zone, which the
# one-partner-per-zone rule (10 Dec 2026) no longer allows.
CLASH_NOTE = " - two partners in one zone: move one in the registry"
REFUGEE = "refugee_household"


def _notify(message, kind="info", reload=True, sticky=False):
    """A toast. NOT sticky, so it closes by itself.

    Odoo closes a non-sticky notification after 4 s (AUTOCLOSE_DELAY in
    web/static/src/core/notifications/notification_service.js) and FREEZES that
    timer while the pointer is over it, so a message stays up as long as it is
    being read.

    This used to be `sticky: kind != "success"`, which made every info and
    warning toast permanent: each of the old Run eligibility / Assign
    entitlements / Refresh buttons left a panel on screen for the rest of the session and they stacked
    up down the right-hand side. Nothing here is important enough to demand a
    click - the programme page itself shows the state these messages describe.
    Pass sticky=True deliberately if a message ever must be acknowledged.
    """
    action = {"type": "ir.actions.client", "tag": "display_notification",
              "params": {"message": message, "type": kind, "sticky": sticky}}
    if reload:
        action["params"]["next"] = {"type": "ir.actions.client", "tag": "soft_reload"}
    return action


class G2PProgramDefinition(models.Model):
    # rpcms.money.fields adds `rpcms_currency`, shown once beside the amounts.
    # _name is required beside a list _inherit, or Odoo cannot tell which model
    # is being extended and which is the mixin.
    _name = "g2p.program.definition"
    _inherit = ["g2p.program.definition", "rpcms.money.fields"]

    is_refugee_programme = fields.Boolean(compute="_compute_is_refugee", store=True)

    # --- what a refugee programme needs that PBMS has no field for ----------
    rpcms_start_date = fields.Date("Start date")
    rpcms_end_date = fields.Date("End date")
    rpcms_benefit_type = fields.Selection(selection="_rpcms_benefit_types",
                                          string="Benefit type")
    # Two different amounts, deliberately kept apart. The programme page used to
    # show only the per-household one, which reads as the programme's own amount
    # and misled people, so the budget lives on the programme and the
    # per-household figure lives with the entitlement rule that applies it.
    #
    #   rpcms_total_amount    the whole programme's budget: its share of the
    #                         AMP record it draws on    (programme page)
    #   rpcms_benefit_amount  what ONE household receives    (entitlement rule)
    #
    # PBMS only knows the second: it is the entitlement rule's quantity (the
    # programme benefit code has no cap since 22 Dec 2026, so "each child" is
    # never cut back to one amount). The first is RPCMS's own budget
    # line — PBMS has no field for it — and is what the remaining amount is
    # measured against.
    rpcms_total_amount = fields.Float(
        "Amount allocated to this programme", digits=(16, 0),
        help="How much of the AMP record's commitment this programme takes: its "
             "whole budget, every household, every cycle. Several programmes may "
             "draw on one AMP record; together they can never take more than it "
             "commits. RPCMS tracks the entitlements assigned against this amount "
             "and shows what is left.")

    # --- funding: where the programme's money comes from --------------------
    # A programme draws on ONE AMP record and takes a share of it
    # (rpcms_total_amount). Several programmes may share a record; together
    # they never take more than it commits (_check_rpcms_amp_share). Until
    # 8 Dec 2026 a record funded exactly one programme, which took all of it.
    rpcms_amp_record_id = fields.Many2one(
        "g2p.amp.record", string="AMP record", ondelete="restrict", copy=False,
        help="The donor commitment this programme draws on. Choosing one is what "
             "gives the programme its budget and its donor.")
    rpcms_donor_name = fields.Char(related="rpcms_amp_record_id.donor_name",
                                   string="Donor", readonly=True)
    # The donor's whole commitment is deliberately NOT shown on the programme:
    # what matters here is what this programme takes and what is left.
    rpcms_amp_available = fields.Float(
        "Still available on the AMP record", digits=(16, 0),
        compute="_compute_rpcms_amp_available",
        help="What is left of the AMP record's commitment after every programme drawing "
             "on it, this one included, has taken its share.")
    rpcms_amount_delivered = fields.Float(
        "Recorded as delivered", digits=(16, 0), compute="_compute_rpcms_delivered",
        help="What the distribution desk has marked as handed over in this programme's "
             "cycles. RPCMS records assistance and makes no payments.")
    # THE AMOUNT AND WHO RECEIVES IT ARE PBMS'S ENTITLEMENT RULE (18 Dec 2026).
    # Officers set them in the Entitlement Rules tab, as on OpenG2P's play
    # PBMS; the programme only reads them. They used to be stored here too and
    # written to the rule, and the two copies once disagreed.
    rpcms_benefit_amount = fields.Float(
        "Amount", digits=(16, 0), compute="_compute_rpcms_from_rule",
        help="What one eligible household - or, for a programme for a group of "
             "people, one eligible PERSON - is entitled to in a cycle: the quantity "
             "of the programme's entitlement rule (Entitlement Rules tab).")
    # WHO RECEIVES IT (10 Dec 2026). The whole household (one amount, the head
    # collects) or a group of people in it (an amount per eligible person, each
    # person a distribution line of their own). See RECIPIENTS in rpcms_db.
    rpcms_recipient = fields.Selection(
        # Not required in the database: an empty value means the whole
        # household, which is what every programme did before 10 Dec 2026.
        # Stored, so a programme whose rule is gone keeps what it had.
        RECIPIENT_CHOICES, string="Who receives it", default="household",
        compute="_compute_rpcms_recipient", store=True, readonly=True,
        help="Read from the entitlement rule's multiplier (Entitlement Rules tab). "
             "Whole household: one amount per household, collected by the head "
             "(e.g. cash for food, shelter support). A group: the amount is per "
             "eligible person, PBMS multiplies it by how many the household has, and "
             "each person is authenticated and receives their share separately. A "
             "child's share is collected by an adult of the household, who is the "
             "one authenticated.")
    # How a group's amount is given (22 Dec 2026): to each of them, or once per
    # household that has any. Read from the entitlement rule; stored, like who
    # receives it, so distribution reads it without the rule.
    rpcms_given = fields.Selection(
        GIVEN_CHOICES, string="How it is given", default="each",
        compute="_compute_rpcms_recipient", store=True, readonly=True)
    rpcms_amount_basis = fields.Char("Amount is", compute="_compute_rpcms_amount_basis")
    rpcms_target_location_ids = fields.Many2many(
        "g2p.refugee.location", relation="g2p_refugee_program_location_rel",
        column1="program_id", column2="location_id", string="Target locations",
        help="Households must be registered inside one of these places.")
    rpcms_benefit_code_id = fields.Many2one("g2p.benefit.codes", readonly=True)
    rpcms_entitlement_rule_id = fields.Many2one(
        "g2p.entitlement.rule.definition", string="PBMS entitlement rule",
        compute="_compute_rpcms_entitlement_rule",
        help="The programme's one entitlement rule (Entitlement Rules tab). PBMS "
             "applies it to every household on the approved eligibility list.")
    rpcms_partner_link_ids = fields.One2many("g2p.agency.program.benefit.codes", "program_id",
                                             string="Linked partners")
    rpcms_result_ids = fields.One2many("g2p.refugee.eligibility.result", "program_id",
                                       string="Household results")
    rpcms_entitlement_ids = fields.One2many("g2p.refugee.entitlement", "program_id",
                                            string="Entitlements")
    rpcms_eligible_count = fields.Integer(compute="_compute_rpcms_counts")
    rpcms_result_count = fields.Integer(compute="_compute_rpcms_counts")
    rpcms_household_count = fields.Integer("Households registered",
                                           compute="_compute_rpcms_households")
    rpcms_next_step = fields.Char("Next step", compute="_compute_rpcms_next_step")

    rpcms_amount_assigned = fields.Float("Assigned so far", digits=(16, 0),
                                         compute="_compute_rpcms_budget")
    rpcms_amount_remaining = fields.Float("Remaining", digits=(16, 0),
                                          compute="_compute_rpcms_budget")
    rpcms_over_budget = fields.Boolean(compute="_compute_rpcms_budget")
    # A read-only mirror for the programme page. The same field cannot be shown
    # twice in one form with different modifiers: the web client keeps one entry
    # per field name, so a readonly="1" node makes EVERY copy readonly - which
    # silently froze the editable one in the old Cycles & entitlements tab.
    rpcms_benefit_amount_shown = fields.Float(
        "Amount", digits=(16, 0), compute="_compute_rpcms_budget",
        help="What one eligible household - or one eligible person, for a programme "
             "for a group - is entitled to. Set it as the Quantity of the programme's rule "
             "in the Entitlement Rules tab.")
    rpcms_total_amount_shown = fields.Float(
        "Amount allocated to this programme", digits=(16, 0),
        compute="_compute_rpcms_budget",
        help="The programme's share of its AMP record. Set it in the Funding group on the "
             "first tab.")
    rpcms_budget_note = fields.Char("Budget", compute="_compute_rpcms_budget")

    @api.model
    def _rpcms_benefit_types(self):
        try:
            data = rows("RPCMS_MASTER_DATA_DSN",
                        "select value_code, value_display from g2p_attribute_values "
                        "where attribute_id = 'ASSISTANCE_TYPE' order by sort_order")
            if data:
                return [(d["value_code"], d["value_display"]) for d in data]
        except Exception:  # noqa: BLE001 - fall back to the seeded list
            pass
        return BENEFIT_TYPES

    @api.depends("target_registry")
    def _compute_is_refugee(self):
        for rec in self:
            rec.is_refugee_programme = rec.target_registry == REFUGEE

    @api.depends("rpcms_result_ids.eligible")
    def _compute_rpcms_counts(self):
        for rec in self:
            rec.rpcms_result_count = len(rec.rpcms_result_ids)
            rec.rpcms_eligible_count = len(rec.rpcms_result_ids.filtered("eligible"))

    @api.depends("rpcms_recipient", "rpcms_given")
    def _compute_rpcms_amount_basis(self):
        for rec in self:
            rec.rpcms_amount_basis = rec._rpcms_per_label()

    def _rpcms_per_label(self, plural=False):
        """'per household' or 'per eligible child', for the officer."""
        self.ensure_one()
        if (self.rpcms_recipient or "household") == "household":
            return "households" if plural else "per household (the head collects)"
        unit = {"children": ("child", "children"), "adults": ("adult", "adults"),
                "female": ("female member", "female members"),
                "male": ("male member", "male members"),
                "elderly": ("member aged 60+", "members aged 60+"),
                "everyone": ("member", "members")}[self.rpcms_recipient]
        if self.rpcms_given == "once":
            return (f"households with {unit[1]}" if plural else
                    f"once per household with at least one {unit[0]} (the head collects)")
        return unit[1] if plural else f"per eligible {unit[0]} (each receives their own share)"

    @api.depends("entitlement_rule_ids.multiplier", "entitlement_rule_ids.pbms_domain")
    def _compute_rpcms_recipient(self):
        for rec in self:
            rule = rec.entitlement_rule_ids.sorted("id")[:1]
            if rule:
                rec.rpcms_recipient = rule.rpcms_recipient or "household"
                rec.rpcms_given = rule.rpcms_given or "each"
            else:
                rec.rpcms_recipient = rec.rpcms_recipient or "household"
                rec.rpcms_given = rec.rpcms_given or "each"

    @api.model
    def rpcms_uncap_benefit_codes(self):
        """No cap on a refugee programme's entitlement (22 Dec 2026).

        PBMS gives min(amount x count, cap). The cap was the amount per
        household, so "each child" was cut back to one amount and split. A
        programme's budget is RPCMS's own (rpcms_total_amount), so the cap has
        nothing to add. Returns how many caps were removed (the migration logs it).
        """
        capped = self.env["g2p.program.benefit.codes"].sudo().search([
            ("program_id.target_registry", "=", "refugee_household"),
            ("max_quantity", "!=", 0)])
        # One at a time: PBMS's write() on a programme benefit code reads
        # self.benefit_code_id, so several records at once raise "Expected
        # singleton" (the live upgrade on 22 Dec 2026).
        for code in capped:
            code.write({"max_quantity": 0})
        return len(capped)

    @api.depends("entitlement_rule_ids.quantity")
    def _compute_rpcms_from_rule(self):
        for rec in self:
            rec.rpcms_benefit_amount = rec.entitlement_rule_ids.sorted("id")[:1].quantity or 0.0

    @api.depends("entitlement_rule_ids")
    def _compute_rpcms_entitlement_rule(self):
        for rec in self:
            rec.rpcms_entitlement_rule_id = rec.entitlement_rule_ids.sorted("id")[:1]

    @api.depends("rpcms_total_amount", "entitlement_rule_ids.quantity",
                 "rpcms_entitlement_ids.amount", "rpcms_entitlement_ids.state")
    def _compute_rpcms_budget(self):
        """What is left of the programme amount, across every cycle.

        Only entitlements still `assigned` count: one superseded by a later run
        was replaced, not handed over twice.
        """
        for rec in self:
            assigned = sum(rec.rpcms_entitlement_ids
                           .filtered(lambda e: e.state == "assigned").mapped("amount"))
            total = rec.rpcms_total_amount or 0.0
            rec.rpcms_benefit_amount_shown = rec.rpcms_benefit_amount
            rec.rpcms_total_amount_shown = total
            rec.rpcms_amount_assigned = assigned
            rec.rpcms_amount_remaining = (total - assigned) if total else 0.0
            rec.rpcms_over_budget = bool(total) and assigned > total
            rec.rpcms_budget_note = rec._rpcms_budget_note(total, assigned, total - assigned)

    def _rpcms_budget_note(self, total, assigned, remaining):
        """One line an officer can read without doing the arithmetic."""
        self.ensure_one()
        if not self.is_refugee_programme:
            return False
        if not total:
            return "Set the amount allocated to this programme to track what is left."
        if remaining < 0:
            return (f"Over budget by {money(self.env, -remaining)} — "
                    f"{money(self.env, assigned)} assigned against a programme "
                    f"amount of {money(self.env, total)}.")
        so_far = (f"{money(self.env, assigned)} of {money(self.env, total)} "
                  f"assigned, {money(self.env, remaining)} left")
        per = self.rpcms_benefit_amount
        if per > 0:
            n = int(remaining // per)
            unit = self._rpcms_per_label(plural=True)
            if n == 1:
                unit = {"households": "household", "children": "child"}.get(
                    unit, unit.rstrip("s"))
            return (f"{so_far} — enough for {n} more {unit} "
                    f"at {money(self.env, per)} each.")
        return so_far + "."

    def _compute_rpcms_delivered(self):
        """What the distribution desk marked as handed over, from PBMS's own lines.

        Closed cycles count too: a cycle closing does not undo a handover.
        (Until 17 Dec 2026 this read the registry's shared assistance ledger,
        which is now retired.)
        """
        totals = {}
        ids = [i for i in self.ids if isinstance(i, int)]
        if ids:
            groups = self.env["g2p.refugee.distribution"].sudo().read_group(
                [("program_id", "in", ids), ("distributed", "=", True)],
                ["amount:sum"], ["program_id"])
            totals = {g["program_id"][0]: g["amount"] for g in groups}
        for rec in self:
            rec.rpcms_amount_delivered = totals.get(rec.id, 0.0)

    def _compute_rpcms_households(self):
        for rec in self:
            n = 0
            if rec.is_refugee_programme and rec.program_mnemonic:
                try:
                    n = count_programme_households(rec.program_mnemonic)
                except Exception:  # noqa: BLE001 - registry down: show 0, do not break the form
                    n = 0
            rec.rpcms_household_count = n

    def _rpcms_area_overlaps(self, code):
        """Could a partner working at `code` ever serve a household under this
        programme?

        A partner serves the households of its programmes in its own zone
        (since 8 Dec 2026), and those households must be inside the target
        area. So the two areas must share some place: one is at or below the
        other. A partner working in a zone of Bidibidi overlaps a programme
        targeting Bidibidi; one in South Western does not. A partner with no
        area, or one this PBMS does not know (Master Data not synced yet),
        cannot be shown to overlap.
        """
        self.ensure_one()
        targets = self.rpcms_target_location_ids
        if not code or not targets:
            return False
        area = self.env["g2p.refugee.location"].sudo().search([("code", "=", code)], limit=1)
        if not area:
            return False
        return (area.is_within(set(targets.mapped("code")))
                or any(t.is_within({code}) for t in targets))

    def _rpcms_serving_by_zone(self):
        """{zone code: "Name (REF), Name (REF)"} - who serves this programme's
        households, place by place.

        NOBODY ASSIGNS A HOUSEHOLD TO A PARTNER (8 Dec 2026). A household is
        served by the partner linked to its programme that works in its zone.
        Worked out here from the links and the registry, never stored on the
        household, so linking or unlinking a partner changes who serves whom at
        the next collection. Empty when the registry cannot be read: a blank
        "Served by" beats a wrong one.

        ONE PARTNER PER ZONE (10 Dec 2026, OPM), across all programmes, so
        there is one name per zone. Two linked partners in one zone can only
        be links made before the rule; both are named, followed by
        CLASH_NOTE, so nobody takes it as a shared zone.
        """
        self.ensure_one()
        linked = set(self.rpcms_partner_link_ids.agency_id.mapped("agency_mnemonic"))
        if not linked:
            return {}
        try:
            partners = registry_partners()
        except Exception as exc:  # noqa: BLE001
            _logger.warning("RPCMS partners not read for %s: %s", self.program_mnemonic, exc)
            return {}
        by_zone = {}
        for ref in sorted(linked):
            partner = partners.get(ref)
            zone = partner and partner.get("operating_zones")
            if zone and partner_area_code(partner) == zone:
                by_zone.setdefault(zone, []).append(f"{partner['name'] or ref} ({ref})")
        return {zone: ", ".join(names) + (CLASH_NOTE if len(names) > 1 else "")
                for zone, names in by_zone.items()}

    @api.depends("rpcms_amp_record_id", "rpcms_total_amount")
    def _compute_rpcms_amp_available(self):
        for rec in self:
            amp = rec.rpcms_amp_record_id
            if not amp:
                rec.rpcms_amp_available = 0.0
                continue
            # Live while the form is edited: the others' shares as saved, this
            # programme's as currently typed.
            others = amp.programme_ids.filtered(lambda p: p.id != rec._origin.id)
            rec.rpcms_amp_available = (amp.commitment_amount
                                       - sum(others.mapped("rpcms_total_amount"))
                                       - rec.rpcms_total_amount)

    def _compute_rpcms_next_step(self):
        for rec in self:
            rec.rpcms_next_step = rec._rpcms_next_step() if rec.is_refugee_programme else False

    def _rpcms_next_step(self):
        """One line on what to do next, pointing at PBMS's own screens: the
        work is done the standard way (18 Dec 2026), this only guides."""
        self.ensure_one()
        if self.program_status != "ACTIVE":
            return "Programme closed."
        missing = [label for ok, label in (
            (self.rpcms_start_date and self.rpcms_end_date, "dates"),
            (self.rpcms_benefit_type, "benefit type"),
            (self.rpcms_amp_record_id, "AMP record (Funding) — the donor commitment this "
                                       "programme draws on"),
            (self.rpcms_total_amount > 0, "amount allocated to this programme (Funding)"),
            (self.rpcms_target_location_ids, "target locations"),
            (self.rpcms_benefit_amount > 0, "the amount, in the Entitlement Rules tab")) if not ok]
        if missing:
            return f"Step 1 — complete the programme: {', '.join(missing)}."
        # A programme may take households before any partner is linked
        # (8 Dec 2026): they wait for a partner in their zone. So a missing
        # partner is only the next step while there is nothing else to do.
        if not self.rpcms_partner_link_ids and not self.rpcms_household_count:
            return "Step 5 — link a validated, compliant partner (Partners tab)."
        if not self.rpcms_household_count:
            return ("Step 6 — assign households to this programme on the registry's "
                    "Assign households screen. The linked partners serve those in "
                    "their own zones.")
        step = self._rpcms_list_step(self._rpcms_latest_list("enrollment"), "7", (
            "Enrolment Cycles → Create New Cycle for this programme, then create its list: "
            "PBMS checks the eligibility rules"), "checking eligibility")
        if step and not self._rpcms_approved_enrolment_list():
            return step
        cycle = self.disbursement_cycle_ids.sorted(lambda c: (c.disbursement_schedule_date
                                                              or fields.Date.today(), c.id))[-1:]
        if not cycle:
            return "Step 8 — Disbursement Cycles → Create New Cycle for this programme."
        step = self._rpcms_list_step(cycle._rpcms_latest_list(), "8", (
            f"open {cycle.display_name} in Disbursement Cycles and create its list: PBMS works "
            "out each household's entitlement"), "working out the entitlements")
        if step:
            return step
        done = f"Distribution is open for {cycle.display_name}."
        if self.rpcms_total_amount:
            done += (f" {money(self.env, self.rpcms_amount_remaining)} of "
                     f"{money(self.env, self.rpcms_total_amount)} left.")
        return done

    @staticmethod
    def _rpcms_list_step(lst, n, create, working):
        """The step for a PBMS list, or False once it is approved."""
        if not lst:
            return f"Step {n} — {create}."
        if lst.eligibility_process_status in ("pending", "processing"):
            return f"Step {n} — PBMS is {working}…"
        if lst.workflow_approval_status == "PENDING":
            return f"Step {n} — review the list (View), then approve it in Approvals."
        if lst.workflow_approval_status == "REJECTED":
            return f"Step {n} — the list was rejected: create a new version."
        return False

    # ------------------------------------------------------------ provisioning
    @api.constrains("rpcms_amp_record_id")
    def _check_rpcms_amp(self):
        for rec in self.filtered("rpcms_amp_record_id"):
            amp = rec.rpcms_amp_record_id
            if amp.state != "committed":
                raise ValidationError(
                    f"{amp.name} is {amp.state}. Only a committed AMP record can fund a "
                    "programme.")

    @api.constrains("rpcms_amp_record_id", "rpcms_total_amount")
    def _check_rpcms_amp_share(self):
        """The programmes drawing on one AMP record never take more than it
        commits. Read with a search, not the record's one2many, so the shares
        just written are the ones counted."""
        for amp in self.mapped("rpcms_amp_record_id"):
            progs = self.search([("rpcms_amp_record_id", "=", amp.id)])
            allocated = sum(progs.mapped("rpcms_total_amount"))
            if allocated <= amp.commitment_amount:
                continue
            mine = progs & self
            others = progs - mine
            taken = sum(others.mapped("rpcms_total_amount"))
            left = max(amp.commitment_amount - taken, 0.0)
            raise ValidationError(
                f"{amp.display_name} commits {money(self.env, amp.commitment_amount)}"
                + (f", and {', '.join(others.mapped('program_mnemonic'))} already "
                   f"take{'s' if len(others) == 1 else ''} {money(self.env, taken)}"
                   if others else "")
                + f". {', '.join(mine.mapped('program_mnemonic')) or 'This programme'} "
                f"can be allocated at most {money(self.env, left)}.")

    @api.constrains("rpcms_start_date", "rpcms_end_date", "rpcms_total_amount")
    def _check_rpcms(self):
        # The amount itself is checked on the entitlement rule (pbms_rules.py).
        for rec in self.filtered("is_refugee_programme"):
            if rec.rpcms_start_date and rec.rpcms_end_date and rec.rpcms_end_date < rec.rpcms_start_date:
                raise ValidationError("The programme ends before it starts.")
            if rec.rpcms_total_amount < 0:
                raise ValidationError("The amount allocated to the programme cannot be negative.")
            if rec.rpcms_total_amount and rec.rpcms_benefit_amount > rec.rpcms_total_amount:
                raise ValidationError(
                    f"The amount per household "
                    f"({money(self.env, rec.rpcms_benefit_amount)}) is more than the "
                    f"amount allocated to the programme "
                    f"({money(self.env, rec.rpcms_total_amount)}).")

    # The UNIQUE(rpcms_amp_record_id) index that made a record fund one
    # programme is gone (8 Dec 2026); migrations/17.0.1.0.2 drops it from
    # existing databases. The amount is now typed: nothing fills it from the
    # commitment, because the commitment is shared.

    @api.model_create_multi
    def create(self, vals_list):
        recs = super().create(vals_list)
        for rec in recs.filtered("is_refugee_programme"):
            rec._rpcms_provision()
        if recs.filtered("is_refugee_programme"):
            self.rpcms_publish_to_master_data()
        return recs

    _RPCMS_PUBLISHED_FIELDS = {"program_mnemonic", "description", "target_registry",
                               "program_status"}

    def write(self, vals):
        old_codes = {rec.id: rec.program_mnemonic for rec in self}
        res = super().write(vals)
        if "program_mnemonic" in vals:
            for rec in self.filtered("is_refugee_programme"):
                rec._rpcms_move_scope(old_codes[rec.id])
        if {"rpcms_benefit_type", "target_registry"} & set(vals):
            # Only what is still missing: never what an officer has edited.
            for rec in self.filtered("is_refugee_programme"):
                rec._rpcms_provision()
        if self._RPCMS_PUBLISHED_FIELDS & set(vals):
            self.rpcms_publish_to_master_data()
        return res

    def _rpcms_provision(self):
        """The defaults a new refugee programme starts with, created ONCE.

        Idempotent and additive: it creates what is missing and never writes
        over what exists, because from then on officers edit these in PBMS's
        own tabs, as on OpenG2P's play PBMS (18 Dec 2026). Until then this ran
        on every save and rewrote the rules from RPCMS's own fields.

          approval stages     one per cycle type, "OPM approval"
          benefit code        <code>-BEN, typed from the RPCMS benefit type
          programme benefit   that code on the programme
          entitlement rule    <code>-ENT: amount 0 (the officer sets it), one
                              amount per household, for this programme's
                              households
          eligibility         rule 1 "households assigned to this programme"
                              (locked, pbms_rules.py) and rule 2 "Household
                              size at least 5", which the officer may change
                              or remove

        The programme amount (the budget) is RPCMS's own and is not here.
        """
        self.ensure_one()
        code = self.program_mnemonic
        sudo = self.sudo().with_context(rpcms_internal=True)
        Stage = self.env["g2p.workflow.stage.definition"].sudo()
        for cycle_type, xml_id in (("ENROLMENT", "g2p_pbms.group_enrolment_approval"),
                                   ("DISBURSEMENT", "g2p_pbms.group_disbursement_approval")):
            if not Stage.search_count([("program_id", "=", self.id), ("cycle_type", "=", cycle_type)]):
                Stage.create({"program_id": self.id, "cycle_type": cycle_type, "stage_number": 1,
                              "stage_name": "OPM approval", "group_id": self.env.ref(xml_id).id})

        benefit = self.rpcms_benefit_code_id
        if not benefit and self.rpcms_benefit_type:
            Benefit = self.env["g2p.benefit.codes"].sudo()
            benefit = Benefit.search([("benefit_mnemonic", "=", f"{code}-BEN")], limit=1) or \
                Benefit.create({
                    "benefit_mnemonic": f"{code}-BEN",
                    "benefit_type": PBMS_BENEFIT_TYPE.get(self.rpcms_benefit_type, "COMMODITY"),
                    "measurement_unit": "UGX", "decimal_places": 0,
                    "benefit_description": f"{self.rpcms_benefit_type} for {code}"})
            super(G2PProgramDefinition, sudo).write({"rpcms_benefit_code_id": benefit.id})
        if benefit:
            PBC = self.env["g2p.program.benefit.codes"].sudo()
            if not PBC.search_count([("program_id", "=", self.id),
                                     ("benefit_code_id", "=", benefit.id)]):
                PBC.create({"program_id": self.id, "benefit_code_id": benefit.id,
                            "max_quantity": 0})
            if not self.entitlement_rule_ids:
                self.env["g2p.entitlement.rule.definition"].sudo().create({
                    "program_id": self.id, "benefit_code_id": benefit.id,
                    "mnemonic": f"{code}-ENT", "description": "Amount per household",
                    "target_registry": REFUGEE, "quantity": 0,
                    "pbms_domain": domain_for("enrolled_in", "=", code)})

        Rule = self.env["g2p.eligibility.rule.definition"].sudo().with_context(rpcms_internal=True)
        if not self.eligibility_rule_ids.filtered("rpcms_scope"):
            first = not self.eligibility_rule_ids
            Rule.create({"program_id": self.id, "mnemonic": f"{code}-SCOPE", "rule_number": 1,
                         "description": "Households assigned to this programme",
                         "target_registry": REFUGEE, "set_operator": "NONE",
                         "rpcms_scope": True,
                         "pbms_domain": domain_for("enrolled_in", "=", code)})
            if first:
                # Named by its condition: "Household size at least 5".
                Rule.create({"program_id": self.id, "mnemonic": f"{code}-SIZE", "rule_number": 2,
                             "target_registry": REFUGEE, "set_operator": "INTERSECT",
                             "rpcms_field": "household_size", "rpcms_operator": ">=",
                             "rpcms_value": 5})

    def _rpcms_rule_mnemonic(self, number=None):
        """PBMS wants a code on every rule; the officer is not asked for one."""
        self.ensure_one()
        number = number or max(self.eligibility_rule_ids.mapped("rule_number") or [0]) + 1
        return f"{self.program_mnemonic}-R{number}"

    def _rpcms_move_scope(self, old_code):
        """The code changed: the households assigned to the programme are now
        found under the new one. Rule 1 follows; so does the entitlement rule,
        if it still has the default domain."""
        self.ensure_one()
        code = self.program_mnemonic
        if not old_code or old_code == code:
            return
        old, new = domain_for("enrolled_in", "=", old_code), domain_for("enrolled_in", "=", code)
        self.eligibility_rule_ids.filtered("rpcms_scope").sudo().with_context(
            rpcms_internal=True).write({"pbms_domain": new})
        self.entitlement_rule_ids.filtered(lambda r: r.pbms_domain == old).sudo().write(
            {"pbms_domain": new})

    # --------------------------------------------------------------- helpers
    def _rpcms_rules_snapshot(self):
        """The programme's PBMS eligibility rules, in the order PBMS runs them."""
        self.ensure_one()
        return [{"mnemonic": r.mnemonic, "description": r.description or r.mnemonic,
                 "scope": r.rpcms_scope, "operator": r.set_operator, "domain": r.pbms_domain}
                for r in self.eligibility_rule_ids.sorted("rule_number")]

    def _rpcms_latest_list(self, stage):
        self.ensure_one()
        return self.env["g2p.beneficiary.list"].search(
            [("program_id", "=", self.id), ("list_stage", "=", stage)],
            order="id desc", limit=1)

    def _rpcms_approved_enrolment_list(self):
        self.ensure_one()
        return self.env["g2p.beneficiary.list"].search(
            [("program_id", "=", self.id), ("list_stage", "=", "enrollment"),
             ("workflow_approval_status", "=", "APPROVED")], order="id desc", limit=1)

    def _rpcms_require_ready(self):
        self.ensure_one()
        if not self.is_refugee_programme:
            raise UserError("This is not a refugee programme.")
        if self.program_status != "ACTIVE":
            raise UserError(f"{self.program_mnemonic} is {self.program_status.lower()}.")
        step = self._rpcms_next_step()
        if step.startswith("Step 1"):
            raise UserError(step)

    # --------------------------------------------------------------- buttons
    def action_rpcms_link_partner(self):
        self.ensure_one()
        self._rpcms_require_ready()
        return {"type": "ir.actions.act_window", "name": "Link a partner",
                "res_model": "g2p.refugee.link.partner.wizard", "view_mode": "form",
                "target": "new", "context": {"default_program_id": self.id}}

    # ---------------------------------------------- Master Data publication
    @api.model
    def rpcms_publish_to_master_data(self):
        """Publish active refugee programmes and their linked partners.

        The registry's household form offers these two lists as dropdowns
        (attributes RPCMS_PROGRAMME and RPCMS_PARTNER). PBMS owns both, so PBMS
        is the only writer. Rebuilt in full each time: small lists, no drift.
        """
        programmes = self.sudo().search([("is_refugee_programme", "=", True),
                                         ("program_status", "=", "ACTIVE")])
        partners = {}
        for link in programmes.rpcms_partner_link_ids:
            if link.agency_id.agency_mnemonic:
                partners[link.agency_id.agency_mnemonic] = link.agency_id.name
        with connect("RPCMS_MASTER_DATA_DSN") as conn, conn.cursor() as cur:
            for attr, label in (("RPCMS_PROGRAMME", "RPCMS programme"),
                                ("RPCMS_PARTNER", "RPCMS partner")):
                cur.execute(
                    "insert into g2p_attributes (attribute_id, attribute_code, attribute_display, "
                    "is_hierarchical) values (%s, %s, %s, false) on conflict (attribute_id) "
                    "do update set attribute_display = excluded.attribute_display",
                    (attr, attr, label))
                cur.execute("delete from g2p_attribute_values where attribute_id = %s", (attr,))
            for i, p in enumerate(programmes.sorted("program_mnemonic"), start=1):
                cur.execute(
                    "insert into g2p_attribute_values (value_id, attribute_id, value_code, "
                    "value_display, sort_order) values (%s, 'RPCMS_PROGRAMME', %s, %s, %s)",
                    (f"prg-{p.program_mnemonic}", p.program_mnemonic,
                     f"{p.program_mnemonic} — {p.description or ''}".strip(" —"), i))
            for i, (ref, name) in enumerate(sorted(partners.items(), key=lambda x: x[1]), start=1):
                cur.execute(
                    "insert into g2p_attribute_values (value_id, attribute_id, value_code, "
                    "value_display, sort_order) values (%s, 'RPCMS_PARTNER', %s, %s, %s)",
                    (f"prt-{ref}", ref, f"{name} ({ref})", i))
        _logger.info("RPCMS published %s programme(s), %s partner(s) to Master Data",
                     len(programmes), len(partners))
        return True

    @api.model
    def _cron_rpcms_sync(self):
        self.env["g2p.refugee.location"].rpcms_sync_from_master_data()
        self.rpcms_publish_to_master_data()

