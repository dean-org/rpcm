"""Guards on PBMS's own rules for refugee programmes (18 Dec 2026).

Officers edit eligibility and entitlement rules in PBMS's own tabs, as on
OpenG2P's play PBMS. RPCMS adds only what protects people:

  Eligibility, rule 1 (`rpcms_scope`): "households assigned to this programme".
    It cannot be removed or rewritten, and every other rule must narrow it
    (INTERSECT or EXCEPT), never add to it. Our registry adapter treats a later
    NONE as UNION (computations/_transport.py), so NONE is refused too; a new
    rule starts as INTERSECT so nobody meets that error by default.

  Entitlement: ONE rule per refugee programme. It is the only place the amount
    and who receives it live (the programme reads them). Its multiplier must be
    a group RPCMS can hand out to person by person (RECIPIENTS), and it cannot
    change once aid was handed out: what was given was given to someone.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .currency import money
from .rpcms_db import (
    GIVEN_CHOICES,
    RECIPIENT_CHOICES,
    RECIPIENTS,
    entitlement_terms,
    read_entitlement_terms,
    RULE_FIELDS,
    RULE_OPERATORS,
    domain_for,
    parse_condition,
    rule_sql,
    rule_text,
)

NARROWING = ("INTERSECT", "EXCEPT")
SCOPE_LOCKED = {"pbms_domain", "set_operator", "rule_number", "program_id", "rpcms_scope"}
REFUGEE = "refugee_household"
# How an officer states an eligibility rule (18 Dec 2026), as main's rule
# builder did. PBMS's domain and the rule's name are written from these.
CONDITION = ("rpcms_field", "rpcms_operator", "rpcms_value")
EFFECTS = [("INTERSECT", "Must match"), ("EXCEPT", "Leave out")]
DEFAULT_CONDITION = ("household_size", ">=", 5)


def _programme(env, vals):
    return env["g2p.program.definition"].browse(
        vals.get("program_id") or env.context.get("default_program_id"))


class G2PEligibilityRuleDefinition(models.Model):
    _inherit = "g2p.eligibility.rule.definition"

    rpcms_scope = fields.Boolean(
        "Programme scope", readonly=True, copy=False,
        help="Rule 1 of a refugee programme: only the households assigned to it on the "
             "registry. RPCMS keeps it; it cannot be removed or changed.")
    # Labelled as the officer reads it; PBMS calls it Description.
    description = fields.Char(string="Rule")
    rpcms_is_refugee = fields.Boolean(related="program_id.is_refugee_programme")
    # The rule as an officer states it. Stored, and kept in step with PBMS's
    # domain both ways: set these and the domain and the name are written; a
    # domain written directly (the seed, older rules) is read back into them.
    rpcms_field = fields.Selection(RULE_FIELDS, string="Household field")
    rpcms_operator = fields.Selection(RULE_OPERATORS, string="Comparison")
    rpcms_value = fields.Integer("Value")
    rpcms_effect = fields.Selection(
        EFFECTS, string="Effect", compute="_compute_rpcms_effect",
        inverse="_inverse_rpcms_effect",
        help="Must match: only households that meet this rule stay eligible. "
             "Leave out: households that meet it are taken off.")
    rpcms_sql_query = fields.Text(
        "SQL query", compute="_compute_rpcms_sql_query",
        help="What the registry is asked for this rule, written from the rule.")

    @api.depends("set_operator")
    def _compute_rpcms_effect(self):
        for rule in self:
            rule.rpcms_effect = rule.set_operator if rule.set_operator in NARROWING else False

    def _inverse_rpcms_effect(self):
        for rule in self.filtered("rpcms_effect"):
            if rule.set_operator != rule.rpcms_effect:
                rule.set_operator = rule.rpcms_effect

    @api.depends("pbms_domain")
    def _compute_rpcms_sql_query(self):
        for rule in self:
            rule.rpcms_sql_query = rule_sql(rule.pbms_domain) or False

    @api.onchange(*CONDITION)
    def _onchange_rpcms_condition(self):
        """As the officer types: the name and the query follow."""
        for rule in self:
            if rule.rpcms_field and rule.rpcms_operator:
                cond = (rule.rpcms_field, rule.rpcms_operator, rule.rpcms_value)
                rule.pbms_domain = domain_for(*cond)
                rule.description = rule_text(*cond)

    def _rpcms_sync_condition(self, vals):
        """Make `vals` say one thing: the officer's condition wins over a
        domain sent with it; a domain sent alone is read back. `self` is the
        rule being written (one, or none on create)."""
        if any(k in vals for k in CONDITION):
            cond = tuple(vals[k] if k in vals else self[k] for k in CONDITION)
            if cond[0] and cond[1]:
                vals["pbms_domain"] = domain_for(*cond)
                vals["description"] = rule_text(*cond)
        elif "pbms_domain" in vals:
            vals.update(dict(zip(CONDITION, parse_condition(vals["pbms_domain"])
                                 or (False, False, 0))))
        return vals

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        program = _programme(self.env, res)
        if program.exists() and program.is_refugee_programme:
            if "set_operator" in fields_list:
                res["set_operator"] = "INTERSECT"
            # The officer is asked for the condition only; PBMS's own required
            # fields are filled for them.
            res.setdefault("target_registry", REFUGEE)
            if not res.get("mnemonic") and "mnemonic" in fields_list:
                res["mnemonic"] = program._rpcms_rule_mnemonic(res.get("rule_number"))
            if "rpcms_field" in fields_list and not res.get("rpcms_field"):
                res.update(dict(zip(CONDITION, DEFAULT_CONDITION)))
                res["pbms_domain"] = domain_for(*DEFAULT_CONDITION)
                res["description"] = rule_text(*DEFAULT_CONDITION)
        return res

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self.browse()._rpcms_sync_condition(vals)
            program = _programme(self.env, vals)
            if not vals.get("mnemonic") and program.is_refugee_programme:
                vals["mnemonic"] = program._rpcms_rule_mnemonic(vals.get("rule_number"))
        return super().create(vals_list)

    @api.model
    def rpcms_backfill_conditions(self):
        """Rules from before 18 Dec 2026: read their condition back from the
        domain and give them a plain name. Rule 1 and rules with more than one
        condition keep what they have."""
        rules = self.search([("program_id.is_refugee_programme", "=", True),
                             ("rpcms_scope", "=", False), ("rpcms_field", "=", False)])
        for rule in rules:
            cond = parse_condition(rule.pbms_domain)
            if cond:
                rule.write(dict(zip(CONDITION, cond)))
        return len(rules)

    @api.constrains("set_operator", "rule_number", "program_id", "rpcms_scope")
    def _check_rpcms_narrows_the_scope(self):
        for rule in self.filtered(lambda r: r.program_id.is_refugee_programme and not r.rpcms_scope):
            if rule.set_operator not in NARROWING:
                raise ValidationError(_(
                    "%(rule)s: in a refugee programme every rule after rule 1 narrows the "
                    "households assigned to the programme. Use INTERSECT (must also match) or "
                    "EXCEPT (leave out); %(op)s would let in households from outside it.",
                    rule=rule.mnemonic, op=rule.set_operator))
            if rule.rule_number <= 1:
                raise ValidationError(_(
                    "%(rule)s: rule 1 is the programme's own households. Number this rule 2 "
                    "or higher.", rule=rule.mnemonic))

    def write(self, vals):
        if any(k in vals for k in CONDITION) and len(self) > 1:
            for rule in self:  # each keeps the parts of its own condition not written
                rule.write(dict(vals))
            return True
        vals = self._rpcms_sync_condition(dict(vals))
        if SCOPE_LOCKED & set(vals) and not self.env.context.get("rpcms_internal") \
                and self.filtered("rpcms_scope"):
            raise UserError(_("Rule 1 keeps this programme to the households assigned to it on "
                              "the registry. It cannot be changed."))
        return super().write(vals)

    def unlink(self):
        if not self.env.context.get("rpcms_internal") and self.filtered("rpcms_scope"):
            raise UserError(_("Rule 1 keeps this programme to the households assigned to it on "
                              "the registry. It cannot be removed."))
        return super().unlink()


class G2PEntitlementRuleDefinition(models.Model):
    _inherit = "g2p.entitlement.rule.definition"

    rpcms_is_refugee = fields.Boolean(related="program_id.is_refugee_programme")
    # Who receives it, said in words (18 Dec 2026). PBMS's multiplier is the
    # household count it multiplies the amount by; it is set from this, so a
    # household with two children gets twice the amount, worked out by PBMS.
    rpcms_recipient = fields.Selection(
        RECIPIENT_CHOICES, string="Who receives it", compute="_compute_rpcms_share",
        inverse="_inverse_rpcms_share",
        help="The whole household (one amount, the head collects), or a group of people "
             "in it.")
    # How a group's amount is given (22 Dec 2026): to each of them, or once per
    # household that has any. Read back from PBMS's multiplier and filter, like
    # who receives it, so nothing new is stored (rpcms_db.entitlement_terms).
    rpcms_given = fields.Selection(
        GIVEN_CHOICES, string="How it is given", compute="_compute_rpcms_share",
        inverse="_inverse_rpcms_share",
        help="To each of them: the amount is per person, PBMS multiplies it by how many "
             "the household has, and each person receives their own share. Once per "
             "household: one amount for a household that has at least one of them, "
             "collected by the head; a household with none gets nothing.")

    @api.depends("multiplier", "pbms_domain")
    def _compute_rpcms_share(self):
        for rule in self:
            rule.rpcms_recipient, rule.rpcms_given = read_entitlement_terms(
                rule.multiplier or None, rule.pbms_domain)

    def _inverse_rpcms_share(self):
        for rule in self:
            code = rule.program_id.program_mnemonic
            multiplier, domain = entitlement_terms(
                code, rule.rpcms_recipient or "household", rule.rpcms_given or "each",
                rule.pbms_domain)
            vals = {}
            if (rule.multiplier or False) != multiplier:
                vals["multiplier"] = multiplier
            if rule.pbms_domain != domain:
                vals["pbms_domain"] = domain
            if vals:
                rule.write(vals)

    @api.model
    def default_get(self, fields_list):
        """A refugee programme's rule needs only the amount and who receives
        it: PBMS's other required fields are the programme's own."""
        res = super().default_get(fields_list)
        program = _programme(self.env, res)
        if program.exists() and program.is_refugee_programme:
            code = program.program_mnemonic
            for field, value in (
                    ("mnemonic", f"{code}-ENT"), ("description", "Amount per household"),
                    ("target_registry", REFUGEE),
                    ("benefit_code_id", program.rpcms_benefit_code_id.id),
                    ("pbms_domain", domain_for("enrolled_in", "=", code))):
                if field in fields_list and not res.get(field):
                    res[field] = value
        return res

    @api.constrains("program_id")
    def _check_rpcms_one_rule(self):
        for rule in self.filtered("program_id.is_refugee_programme"):
            if len(rule.program_id.entitlement_rule_ids) > 1:
                raise ValidationError(_(
                    "%(prog)s already has an entitlement rule. A refugee programme has one: "
                    "change its amount or multiplier instead.",
                    prog=rule.program_id.program_mnemonic))

    @api.constrains("multiplier", "program_id")
    def _check_rpcms_multiplier(self):
        allowed = {v[1] for v in RECIPIENTS.values() if v[1]}
        for rule in self.filtered("program_id.is_refugee_programme"):
            if rule.multiplier and rule.multiplier not in allowed:
                groups = ", ".join(f"{v[0]} ({v[1]})" for v in RECIPIENTS.values() if v[1])
                raise ValidationError(_(
                    "%(field)s cannot be used as the multiplier of a refugee programme: each "
                    "person counted receives a share and is checked at the desk, so it must "
                    "be a group of people. Leave it empty for one amount per household, or "
                    "use one of: %(groups)s.", field=rule.multiplier, groups=groups))

    @api.constrains("quantity", "program_id")
    def _check_rpcms_quantity(self):
        for rule in self.filtered("program_id.is_refugee_programme"):
            total = rule.program_id.rpcms_total_amount
            if rule.quantity < 0:
                raise ValidationError(_("The amount cannot be negative."))
            if total and rule.quantity > total:
                raise ValidationError(_(
                    "The amount (%(amount)s) is more than the amount allocated to the "
                    "programme (%(total)s).", amount=money(self.env, rule.quantity),
                    total=money(self.env, total)))

    def write(self, vals):
        """Who receives it, and how, cannot change once aid was handed out:
        the lines already distributed were made for the old answer."""
        watched = {"multiplier", "pbms_domain", "rpcms_recipient", "rpcms_given"}
        refugee = self.filtered("program_id.is_refugee_programme") if watched & set(vals) \
            else self.browse()
        before = {r.id: (r.rpcms_recipient, r.rpcms_given) for r in refugee}
        res = super().write(vals)
        Line = self.env["g2p.refugee.distribution"].sudo()
        for rule in refugee:
            rule.invalidate_recordset(["rpcms_recipient", "rpcms_given"])
            if (rule.rpcms_recipient, rule.rpcms_given) != before[rule.id] and \
                    Line.search_count([("program_id", "=", rule.program_id.id),
                                       ("distributed", "=", True)]):
                raise ValidationError(_(
                    "%(prog)s has already distributed aid, so who receives it can no "
                    "longer change. Create a new programme instead.",
                    prog=rule.program_id.program_mnemonic))
        return res
