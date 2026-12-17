import json
import logging
import uuid

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .currency import money
from .rpcms_db import (
    BENEFIT_TYPES,
    PBMS_BENEFIT_TYPE,
    RECIPIENT_CHOICES,
    RECIPIENTS,
    RULE_SUGGESTS,
    recipient_multiplier,
    connect,
    count_programme_households,
    domain_for,
    partner_area_code,
    programme_delivered,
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
    warning toast permanent: each Run eligibility / Assign entitlements /
    Refresh left a panel on screen for the rest of the session and they stacked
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
    # PBMS only knows the second: it becomes the entitlement rule's quantity and
    # the programme benefit code's max_quantity. The first is RPCMS's own budget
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
        help="What partners have recorded in the registry's shared assistance ledger as "
             "handed over to this programme's households. RPCMS records assistance and "
             "makes no payments.")
    rpcms_benefit_amount = fields.Float(
        "Amount", digits=(16, 0),
        help="What one eligible household - or, for a programme for a group of "
             "people, one eligible PERSON - is entitled to in a cycle. This is the "
             "quantity PBMS puts on the programme's entitlement rule. Set it in "
             "the Cycles & entitlements tab.")
    # WHO RECEIVES IT (10 Dec 2026). The whole household (one amount, the head
    # collects) or a group of people in it (an amount per eligible person, each
    # person a distribution line of their own). See RECIPIENTS in rpcms_db.
    rpcms_recipient = fields.Selection(
        # Not required in the database: an empty value means the whole
        # household, which is what every programme did before 10 Dec 2026.
        RECIPIENT_CHOICES, string="Who receives it", default="household",
        help="Whole household: one amount per household, collected by the head "
             "(e.g. cash for food, shelter support). A group: the amount is per "
             "eligible person, PBMS multiplies it by how many the household has, and "
             "each person is authenticated and receives their share separately. A "
             "child's share is collected by an adult of the household, who is the "
             "one authenticated.")
    rpcms_amount_basis = fields.Char("Amount is", compute="_compute_rpcms_amount_basis")
    rpcms_target_location_ids = fields.Many2many(
        "g2p.refugee.location", relation="g2p_refugee_program_location_rel",
        column1="program_id", column2="location_id", string="Target locations",
        help="Households must be registered inside one of these places.")
    rpcms_benefit_code_id = fields.Many2one("g2p.benefit.codes", readonly=True)
    rpcms_entitlement_rule_id = fields.Many2one(
        "g2p.entitlement.rule.definition", string="PBMS entitlement rule",
        compute="_compute_rpcms_entitlement_rule",
        help="The PBMS rule the amount per household is written to. PBMS applies "
             "it to every household on the approved eligibility list.")

    rpcms_rule_ids = fields.One2many("g2p.refugee.eligibility.rule", "program_id",
                                     string="Eligibility rules")
    rpcms_rules_changed = fields.Boolean(
        "Rules changed since the last run", readonly=True,
        help="Run eligibility again to apply them.")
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
    # silently froze the editable one in the Cycles & entitlements tab.
    rpcms_benefit_amount_shown = fields.Float(
        "Amount", digits=(16, 0), compute="_compute_rpcms_budget",
        help="What one eligible household - or one eligible person, for a programme "
             "for a group - is entitled to. Set it with the entitlement rule, in the "
             "Cycles & entitlements tab.")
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

    @api.depends("rpcms_recipient")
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
        return unit[1] if plural else f"per eligible {unit[0]} (each receives their own share)"

    @api.onchange("rpcms_rule_ids")
    def _onchange_rpcms_suggest_recipient(self):
        """A rule on a group's count suggests the programme is for that group
        (children >= 1 -> Children). Only a suggestion, and only while the
        programme is still for the whole household: the officer decides."""
        for rec in self:
            if (rec.rpcms_recipient or "household") != "household":
                continue
            groups = {RULE_SUGGESTS.get(r.field) for r in rec.rpcms_rule_ids if r.enabled}
            groups.discard(None)
            if len(groups) == 1:
                rec.rpcms_recipient = groups.pop()

    @api.constrains("rpcms_recipient")
    def _check_rpcms_recipient_locked(self):
        """What was handed out was handed out to someone: once anything has
        been distributed, who receives the aid can no longer change."""
        Line = self.env["g2p.refugee.distribution"].sudo()
        for rec in self:
            if Line.search_count([("program_id", "=", rec.id), ("distributed", "=", True)]):
                raise ValidationError(
                    f"{rec.program_mnemonic} has already distributed aid, so who receives it "
                    f"can no longer change. Create a new programme instead.")

    @api.depends("program_mnemonic", "is_refugee_programme")
    def _compute_rpcms_entitlement_rule(self):
        Ent = self.env["g2p.entitlement.rule.definition"].sudo()
        for rec in self:
            rule = False
            if rec.is_refugee_programme and rec.program_mnemonic and rec.id:
                rule = Ent.search([("program_id", "=", rec.id),
                                   ("mnemonic", "=", f"{rec.program_mnemonic}-ENT")], limit=1)
            rec.rpcms_entitlement_rule_id = rule

    @api.depends("rpcms_total_amount", "rpcms_benefit_amount",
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
        """What the registry's shared ledger says partners actually handed over.

        The ledger carries no programme code — it is the national record of
        assistance, not a programme's own book — so a row is attributed through
        the household it was recorded against, its assistance type and its
        date. A household may be in several programmes, but never two of one
        benefit type whose dates overlap, which is what keeps that safe.
        """
        for rec in self:
            total = 0.0
            if rec.is_refugee_programme and rec.program_mnemonic:
                try:
                    total = programme_delivered(
                        rec.program_mnemonic, rec.rpcms_benefit_type,
                        rec.rpcms_start_date, rec.rpcms_end_date)
                except Exception:  # noqa: BLE001 - registry down: show 0, do not break the form
                    total = 0.0
            rec.rpcms_amount_delivered = total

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
        self.ensure_one()
        if self.program_status != "ACTIVE":
            return "Programme closed."
        missing = [label for ok, label in (
            (self.rpcms_start_date and self.rpcms_end_date, "dates"),
            (self.rpcms_benefit_type, "benefit type"),
            (self.rpcms_amp_record_id, "AMP record (Funding) — the donor commitment this "
                                       "programme draws on"),
            (self.rpcms_total_amount > 0, "amount allocated to this programme (Funding)"),
            (self.rpcms_benefit_amount > 0, "amount per household (Cycles & entitlements tab)"),
            (self.rpcms_target_location_ids, "target locations")) if not ok]
        if missing:
            return f"Step 1 — complete the programme: {', '.join(missing)}."
        # A programme may take households before any partner is linked
        # (8 Dec 2026): they wait for a partner in their zone. So a missing
        # partner is only the next step while there is nothing else to do.
        if not self.rpcms_partner_link_ids and not self.rpcms_household_count:
            return "Step 5 — link a validated, compliant partner (Link partner)."
        if not self.rpcms_household_count:
            return ("Step 6 — assign households to this programme on the registry's "
                    "Assign households screen. The linked partners serve those in "
                    "their own zones.")
        pending = self._rpcms_latest_list("enrollment")
        if pending and pending.eligibility_process_status in ("pending", "processing"):
            return "Step 7 — PBMS is evaluating eligibility… press Refresh results."
        if not self.rpcms_result_ids:
            return "Step 7 — Run eligibility."
        if self.rpcms_rules_changed:
            return "Step 7 — the rules changed: Run eligibility again."
        approved = self._rpcms_approved_enrolment_list()
        if not approved or (pending and pending.workflow_approval_status == "PENDING"):
            return "Step 7 — review the results, then Approve eligibility."
        cycles = self.disbursement_cycle_ids
        if not cycles:
            return "Step 8 — create a cycle (Cycles & entitlements tab)."
        if not cycles.filtered(lambda c: c.rpcms_state == "active") and not cycles.rpcms_entitlement_ids:
            return "Step 8 — activate the draft cycle."
        if not cycles.rpcms_entitlement_ids:
            return "Step 9 — assign entitlements in the active cycle."
        done = "Entitlements assigned."
        if self.rpcms_total_amount:
            done += (f" {money(self.env, self.rpcms_amount_remaining)} of "
                     f"{money(self.env, self.rpcms_total_amount)} left.")
        return done + " Re-run eligibility after new registrations."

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

    @api.constrains("rpcms_start_date", "rpcms_end_date", "rpcms_benefit_amount",
                    "rpcms_total_amount")
    def _check_rpcms(self):
        for rec in self.filtered("is_refugee_programme"):
            if rec.rpcms_start_date and rec.rpcms_end_date and rec.rpcms_end_date < rec.rpcms_start_date:
                raise ValidationError("The programme ends before it starts.")
            if rec.rpcms_benefit_amount < 0:
                raise ValidationError("The amount per household cannot be negative.")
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

    _RPCMS_PROVISION_FIELDS = {"rpcms_benefit_type", "rpcms_benefit_amount", "program_mnemonic",
                               "description", "target_registry", "rpcms_recipient"}

    def write(self, vals):
        res = super().write(vals)
        if self._RPCMS_PROVISION_FIELDS & set(vals):
            for rec in self.filtered("is_refugee_programme"):
                rec._rpcms_provision()
        if (self._RPCMS_PROVISION_FIELDS | {"program_status"}) & set(vals):
            self.rpcms_publish_to_master_data()
        return res

    def _rpcms_provision(self):
        """Everything a refugee programme needs around it in PBMS. Idempotent.

          approval stage   one per cycle type, "OPM approval"
          benefit code     <code>-BEN, typed from the RPCMS benefit type
          programme code   max quantity = amount per household
          entitlement rule <code>-ENT, quantity = amount per household, scoped
                           to the programme

        The programme amount (the budget) is RPCMS's own: PBMS has no field for
        it and nothing here publishes it.
          eligibility      default rule household size > 4, compiled with the scope
        """
        self.ensure_one()
        code = self.program_mnemonic
        Stage = self.env["g2p.workflow.stage.definition"].sudo()
        for cycle_type, xml_id in (("ENROLMENT", "g2p_pbms.group_enrolment_approval"),
                                   ("DISBURSEMENT", "g2p_pbms.group_disbursement_approval")):
            if not Stage.search_count([("program_id", "=", self.id), ("cycle_type", "=", cycle_type)]):
                Stage.create({"program_id": self.id, "cycle_type": cycle_type, "stage_number": 1,
                              "stage_name": "OPM approval", "group_id": self.env.ref(xml_id).id})

        if self.rpcms_benefit_type and self.rpcms_benefit_amount:
            Benefit = self.env["g2p.benefit.codes"].sudo()
            vals = {"benefit_mnemonic": f"{code}-BEN",
                    "benefit_type": PBMS_BENEFIT_TYPE.get(self.rpcms_benefit_type, "COMMODITY"),
                    "measurement_unit": "UGX", "decimal_places": 0,
                    "benefit_description": f"{self.rpcms_benefit_type} for {code}"}
            benefit = self.rpcms_benefit_code_id or Benefit.search(
                [("benefit_mnemonic", "=", vals["benefit_mnemonic"])], limit=1)
            if benefit:
                benefit.write(vals)
            else:
                benefit = Benefit.create(vals)
            if self.rpcms_benefit_code_id != benefit:
                super(G2PProgramDefinition, self).write({"rpcms_benefit_code_id": benefit.id})

            PBC = self.env["g2p.program.benefit.codes"].sudo()
            pbc = PBC.search([("program_id", "=", self.id), ("benefit_code_id", "=", benefit.id)], limit=1)
            if pbc:
                pbc.write({"max_quantity": self.rpcms_benefit_amount})
            else:
                PBC.create({"program_id": self.id, "benefit_code_id": benefit.id,
                            "max_quantity": self.rpcms_benefit_amount})

            Ent = self.env["g2p.entitlement.rule.definition"].sudo()
            # For a group, PBMS multiplies the amount by the household's count
            # of that group (its own entitlement-rule multiplier).
            multiplier = recipient_multiplier(self.rpcms_recipient)
            per = ("per household" if not multiplier else
                   f"per eligible person ({RECIPIENTS[self.rpcms_recipient][0]})")
            ent_vals = {"program_id": self.id, "benefit_code_id": benefit.id,
                        "mnemonic": f"{code}-ENT",
                        "description": f"{self.rpcms_benefit_type} {per}",
                        "multiplier": multiplier or False,
                        "target_registry": REFUGEE, "quantity": self.rpcms_benefit_amount,
                        "decimal_places": 0,
                        "pbms_domain": domain_for("enrolled_in", "=", code)}
            ent = Ent.search([("mnemonic", "=", ent_vals["mnemonic"])], limit=1)
            if ent:
                ent.write(ent_vals)
            else:
                Ent.create(ent_vals)

        if not self.rpcms_rule_ids:
            self.env["g2p.refugee.eligibility.rule"].create(
                {"program_id": self.id, "field": "household_size", "operator": ">", "value": 4,
                 "note": "Default rule: 5 or more members"})
        else:
            self._rpcms_sync_rules()

    def _rpcms_sync_rules(self):
        """Compile the RPCMS rules into PBMS eligibility rules."""
        for rec in self.filtered("is_refugee_programme"):
            code = rec.program_mnemonic
            Rule = self.env["g2p.eligibility.rule.definition"].sudo()
            Rule.search([("program_id", "=", rec.id)]).unlink()
            Rule.create({"program_id": rec.id, "mnemonic": f"{code}-SCOPE", "rule_number": 1,
                         "description": "Households enrolled in this programme",
                         "target_registry": REFUGEE, "set_operator": "NONE",
                         "pbms_domain": domain_for("enrolled_in", "=", code)})
            for n, r in enumerate(rec.rpcms_rule_ids.filtered("enabled"), start=2):
                Rule.create({"program_id": rec.id, "mnemonic": f"{code}-R{n}", "rule_number": n,
                             "description": r.rule_text, "target_registry": REFUGEE,
                             "set_operator": "INTERSECT",
                             "pbms_domain": domain_for(r.field, r.operator, r.value)})

    def _rpcms_rules_changed(self):
        self._rpcms_sync_rules()
        if self.rpcms_result_ids:
            super(G2PProgramDefinition, self.filtered("rpcms_result_ids")).write(
                {"rpcms_rules_changed": True})

    # --------------------------------------------------------------- helpers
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

    def action_rpcms_run_eligibility(self):
        """Step 7: PBMS evaluates the rules against the registry.

        A PBMS enrolment cycle locks once its list is approved, so each run
        opens a new enrolment cycle (PBMS's own rule).
        """
        self.ensure_one()
        self._rpcms_require_ready()
        if not self.rpcms_household_count:
            raise UserError("No households are enrolled in this programme yet (step 6).")
        enabled = self.rpcms_rule_ids.filtered("enabled")
        if not enabled:
            raise UserError("Enable at least one eligibility rule first.")
        latest = self._rpcms_latest_list("enrollment")
        if latest and latest.eligibility_process_status in ("pending", "processing"):
            raise UserError("An eligibility run is already in progress.")
        if latest and latest.workflow_approval_status == "PENDING":
            # The previous result was never approved: a new run supersedes it.
            latest.action_reject_stage(reason="Superseded by a new eligibility run")
        self._rpcms_sync_rules()
        today = fields.Date.context_today(self)
        end = max(self.rpcms_end_date or today, today)
        cycle = self.env["g2p.enrollment.cycle"].create({
            "program_id": self.id, "enrollment_start_date": today, "enrollment_end_date": end,
            "disbursement_start_date": today, "disbursement_end_date": end})
        self.env["g2p.beneficiary.list"].create({
            "enrollment_cycle_id": cycle.id, "beneficiary_list_id": str(uuid.uuid4()),
            "rpcms_rules_snapshot": json.dumps(enabled.as_dict())})
        super(G2PProgramDefinition, self).write({"rpcms_rules_changed": False})
        return _notify("Sent to PBMS: the celery worker is evaluating the rules against the "
                       "registry. Press Refresh results in a few seconds.")

    def action_rpcms_refresh_results(self):
        self.ensure_one()
        latest = self._rpcms_latest_list("enrollment")
        if not latest:
            raise UserError("Eligibility has not been run yet.")
        if latest.eligibility_process_status != "complete":
            return _notify(f"PBMS is still evaluating ({latest.eligibility_process_status}).",
                           "warning")
        latest._rpcms_collect()
        return _notify(f"{self.rpcms_eligible_count} of {self.rpcms_result_count} "
                       "households eligible.", "success")

    def action_rpcms_approve_eligibility(self):
        """Approve the latest eligibility list, so cycles can pay out to it."""
        self.ensure_one()
        latest = self._rpcms_latest_list("enrollment")
        if not latest or latest.eligibility_process_status != "complete":
            raise UserError("Run eligibility and wait for the result first.")
        if latest.workflow_approval_status != "PENDING":
            raise UserError(f"The latest list is already {latest.workflow_approval_status.lower()}.")
        latest._rpcms_collect()
        latest.action_approve_stage(reason="Approved from the RPCMS programme page")
        return _notify(f"Eligibility approved: {self.rpcms_eligible_count} households "
                       "can receive entitlements.", "success")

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

