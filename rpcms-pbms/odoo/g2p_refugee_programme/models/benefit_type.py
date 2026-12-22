from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .rpcms_db import (
    benefit_code_for,
    md_benefit_types,
    md_delete_benefit_type,
    md_save_benefit_type,
)


class G2PRefugeeBenefitType(models.Model):
    """A benefit type, as PBMS › Master Data › Benefit types lists it (22 Dec 2026).

    Master Data's ASSISTANCE_TYPE list is the authority: the programme's
    Benefit type dropdown and the registry's "never the same benefit twice"
    check read it there. This is a COPY to edit it with, refreshed each time
    the screen opens; every change is written to Master Data first, so if
    Master Data cannot be reached nothing is saved here either.
    """

    _name = "g2p.refugee.benefit.type"
    _description = "Benefit type (Master Data)"
    _order = "sequence, name"

    name = fields.Char(required=True)
    code = fields.Char(
        help="Made from the name and fixed once the type exists: programmes store it.")
    sequence = fields.Integer("Order", default=10)

    _sql_constraints = [("code_unique", "unique(code)",
                         "A benefit type with that code already exists.")]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals["code"] = benefit_code_for(vals.get("code") or vals.get("name"))
            if not vals["code"]:
                raise ValidationError(_("Give the benefit type a name."))
            if self.search_count([("code", "=", vals["code"])]):
                raise ValidationError(_("%s already exists.", vals["code"]))
            if not self.env.context.get("rpcms_from_master_data"):
                md_save_benefit_type(vals["code"], vals["name"], vals.get("sequence") or 10)
        return super().create(vals_list)

    def write(self, vals):
        if "code" in vals and any(rec.code != vals["code"] for rec in self):
            raise UserError(_("A benefit type's code cannot change: programmes store it. "
                              "Rename it instead, or add a new type."))
        res = super().write(vals)
        if not self.env.context.get("rpcms_from_master_data") and {"name", "sequence"} & set(vals):
            for rec in self:
                md_save_benefit_type(rec.code, rec.name, rec.sequence)
        return res

    def unlink(self):
        Program = self.env["g2p.program.definition"].sudo().with_context(active_test=False)
        for rec in self:
            used = Program.search([("rpcms_benefit_type", "=", rec.code)])
            if used:
                raise UserError(_("%(type)s is the benefit type of %(progs)s, so it cannot be "
                                  "deleted. Rename it instead.", type=rec.name,
                                  progs=", ".join(used.mapped("program_mnemonic"))))
        if not self.env.context.get("rpcms_from_master_data"):
            for rec in self:
                md_delete_benefit_type(rec.code)
        return super().unlink()

    @api.model
    def rpcms_sync_from_master_data(self):
        """Make this list Master Data's: add, rename, drop."""
        quiet = self.with_context(rpcms_from_master_data=True)
        data = {d["code"]: d for d in md_benefit_types()}
        existing = {r.code: r for r in quiet.search([])}
        for code, d in data.items():
            vals = {"name": d["name"], "sequence": d["sequence"]}
            if code in existing:
                existing[code].write(vals)
            else:
                quiet.create(dict(vals, code=code))
        super(G2PRefugeeBenefitType, quiet.browse(
            [r.id for c, r in existing.items() if c not in data])).unlink()
        return True

    @api.model
    def action_rpcms_open(self):
        self.rpcms_sync_from_master_data()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "g2p_refugee_programme.action_rpcms_benefit_types")
        return action
