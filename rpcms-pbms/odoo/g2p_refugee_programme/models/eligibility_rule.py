from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .rpcms_db import RULE_FIELDS, RULE_OPERATORS, rule_text


class G2PRefugeeEligibilityRule(models.Model):
    """One eligibility rule, the way a programme officer states it.

    PBMS's own rule (g2p.eligibility.rule.definition) is a raw domain string
    with no on/off switch. These are compiled into it whenever they change:
    rule 1 is always the programme scope, each ENABLED rule follows as
    INTERSECT. A disabled rule is simply not sent.
    """

    _name = "g2p.refugee.eligibility.rule"
    _description = "RPCMS eligibility rule"
    _order = "program_id, sequence, id"

    program_id = fields.Many2one("g2p.program.definition", required=True, ondelete="cascade")
    sequence = fields.Integer(default=10)
    field = fields.Selection(RULE_FIELDS, string="Household field", required=True,
                             default="household_size")
    operator = fields.Selection(RULE_OPERATORS, string="Comparison", required=True, default=">")
    value = fields.Integer(required=True, default=4)
    enabled = fields.Boolean(default=True)
    note = fields.Char()
    rule_text = fields.Char(string="Rule", compute="_compute_rule_text")

    @api.depends("field", "operator", "value")
    def _compute_rule_text(self):
        for rec in self:
            rec.rule_text = rule_text(rec.field, rec.operator, rec.value)

    @api.constrains("value")
    def _check_value(self):
        for rec in self:
            if rec.value < 0:
                raise ValidationError("A count cannot be negative.")

    def as_dict(self):
        return [{"field": r.field, "operator": r.operator, "value": r.value} for r in self]

    @api.model_create_multi
    def create(self, vals_list):
        recs = super().create(vals_list)
        recs.program_id._rpcms_rules_changed()
        return recs

    def write(self, vals):
        res = super().write(vals)
        self.program_id._rpcms_rules_changed()
        return res

    def unlink(self):
        programs = self.program_id
        res = super().unlink()
        programs._rpcms_rules_changed()
        return res
