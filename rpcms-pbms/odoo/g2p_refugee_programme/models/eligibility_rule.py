from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .rpcms_db import RULE_FIELDS, RULE_OPERATORS, rule_text


class G2PRefugeeEligibilityRule(models.Model):
    """RETIRED 18 Dec 2026: officers now edit PBMS's own eligibility rules in
    the programme's Eligibility Rules tab, as on OpenG2P's play PBMS.

    These were RPCMS's simplified rules, compiled into PBMS rules whenever they
    changed. The compiled PBMS rules stay and are now edited directly. The
    model stays, with no screen and no hooks, only so Odoo keeps its table and
    the rows already in it (removing a model drops its table on upgrade).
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
