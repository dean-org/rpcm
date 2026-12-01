"""Link partners to a refugee programme.

WHY THIS IS A LIST AND NOT A DROPDOWN (25 Nov 2026)
  It used to offer a `Selection` whose options were computed by a model method.
  Odoo bakes a selection's options into the form view it caches in the browser,
  so the second time the dialog was opened in a session the list was whatever
  it had been the first time: a partner validated in between did not appear
  until the whole page was reloaded. That is exactly what was reported - three
  partners in the table, one in the dropdown, two after a refresh.

  Transient LINES have no such cache. They are created fresh by `default_get`
  every time the dialog opens, so what is listed is what the registry says at
  that moment. It also means several partners can be linked in one go, and
  each row can carry its own status.

WHAT THE STATUS SAYS
  `Compliant`, `Not compliant`, or `Already linked` - and nothing else. The
  reasons a partner is not compliant are the registry's business and are on the
  partner's own record; repeating them here in red made a routine screen look
  like something had gone wrong.
"""

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..models.program import _notify
from ..models.rpcms_db import partner_blockers, registry_partners


class G2PRefugeeLinkPartnerWizardLine(models.TransientModel):
    """One registry partner, as this dialog sees it right now."""

    _name = "g2p.refugee.link.partner.wizard.line"
    _description = "RPCMS partner to link"
    _order = "linkable desc, name"

    wizard_id = fields.Many2one("g2p.refugee.link.partner.wizard", required=True,
                                ondelete="cascade")
    partner_ref = fields.Char(readonly=True)
    name = fields.Char("Partner", readonly=True)
    operating_area = fields.Char("Operates in", readonly=True)
    status = fields.Selection(
        [("compliant", "Compliant"), ("not_compliant", "Not compliant"),
         ("linked", "Already linked")], readonly=True)
    linkable = fields.Boolean(readonly=True)
    selected = fields.Boolean("Link")


class G2PRefugeeLinkPartnerWizard(models.TransientModel):
    _name = "g2p.refugee.link.partner.wizard"
    _description = "RPCMS link partner to programme"

    program_id = fields.Many2one("g2p.program.definition", required=True, readonly=True)
    line_ids = fields.One2many("g2p.refugee.link.partner.wizard.line", "wizard_id",
                               string="Partners")

    @api.model
    def default_get(self, fields_list):
        """Build the list from the registry, every time this dialog opens."""
        values = super().default_get(fields_list)
        program = self.env["g2p.program.definition"].browse(
            self.env.context.get("default_program_id"))
        linked = set(program.rpcms_partner_link_ids.agency_id.mapped("agency_mnemonic"))
        partners = registry_partners()
        # Codes mean nothing on screen: resolve them against PBMS's mirror of
        # the Master Data hierarchy, which is where every other screen gets its
        # place names.
        codes = [self._area_code(p) for p in partners.values()]
        places = {
            loc.code: loc.complete_name
            for loc in self.env["g2p.refugee.location"].sudo().search(
                [("code", "in", [c for c in codes if c])])
        }
        lines = []
        for ref, partner in partners.items():
            is_linked = ref in linked
            blockers = partner_blockers(partner)
            lines.append((0, 0, {
                "partner_ref": ref,
                "name": partner["name"] or ref,
                "operating_area": places.get(self._area_code(partner))
                                  or self._area_code(partner) or "",
                "status": ("linked" if is_linked
                           else "compliant" if not blockers else "not_compliant"),
                "linkable": not is_linked and not blockers,
            }))
        values["line_ids"] = lines
        return values

    @staticmethod
    def _area_code(partner) -> str:
        """Where the partner works, at the lowest level it recorded. A partner
        may only be given households inside it, so it belongs beside the name."""
        for key in ("operating_zones", "operating_settlements",
                    "operating_districts", "operating_region"):
            if partner.get(key):
                return partner[key]
        return ""

    def action_link(self):
        self.ensure_one()
        chosen = self.line_ids.filtered(lambda row: row.selected and row.linkable)
        if not chosen:
            raise UserError(
                "Tick a partner to link. A partner that is not compliant, or is "
                "already linked, cannot be ticked.")
        program = self.program_id
        if not program.rpcms_benefit_code_id:
            raise UserError("Set the benefit type on the programme, and the amount per "
                            "household in its Cycles & entitlements tab, first.")

        partners = registry_partners()
        Agency = self.env["g2p.agency"].sudo()
        for line in chosen:
            p = partners.get(line.partner_ref)
            if not p:
                raise UserError(
                    f"{line.name} is no longer in the registry. Close this dialog and "
                    f"open it again to see the current list.")
            vals = {"name": p["name"], "agency_mnemonic": line.partner_ref,
                    "admin_name": p["contact_person"] or False,
                    "admin_email": p["contact_email"] or False}
            agency = Agency.search([("agency_mnemonic", "=", line.partner_ref)], limit=1)
            if agency:
                agency.write(vals)
            else:
                agency = Agency.create(vals)
            # The link's own create() re-checks the registry, so a partner that
            # stopped being compliant since this dialog opened is still refused.
            self.env["g2p.agency.program.benefit.codes"].create({
                "agency_id": agency.id, "program_id": program.id,
                "benefit_code_id": program.rpcms_benefit_code_id.id,
                "additional_info": f"Linked by {self.env.user.name}"})

        names = ", ".join(chosen.mapped("name"))
        return _notify(
            f"{names} linked to {program.program_mnemonic}."
            if len(chosen) == 1
            else f"{len(chosen)} partners linked to {program.program_mnemonic}: {names}.",
            "success")
