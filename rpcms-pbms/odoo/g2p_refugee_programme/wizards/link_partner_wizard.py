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

ONLY PARTNERS THAT CAN SERVE THE PROGRAMME'S AREA (3 Dec 2026)
  A partner is listed only if its operating area overlaps the programme's
  target area - one is at or below the other (program._rpcms_area_overlaps).
  Any other partner could be linked but never serve a household: a partner
  serves the programme's households in its own zone (8 Dec 2026), and a
  programme takes only households inside its target area. Partners left out are named in a note at
  the top rather than disappearing without a word. Already-linked partners are
  always listed. The link's own create() makes the same check.

WHAT THE STATUS SAYS
  `Compliant`, `Not compliant`, `Already linked`, or `Zone not its own` - and
  nothing else. The reasons a partner is not compliant are the registry's
  business and are on the partner's own record; repeating them here in red made
  a routine screen look like something had gone wrong.

ONE PARTNER PER ZONE, ACROSS ALL PROGRAMMES (10 Dec 2026, OPM)
  `Zone not its own`: another registry partner works in the same zone. The
  registry no longer lets that happen, so it is a partner recorded before the
  rule, and neither may be linked until one is moved (rpcms_db.zone_rivals).
  The link's own create() refuses it too.
"""

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..models.program import _notify
from ..models.rpcms_db import (
    partner_area_code,
    partner_blockers,
    registry_partners,
    zone_rivals,
)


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
         ("linked", "Already linked"), ("zone_clash", "Zone not its own")],
        readonly=True)
    linkable = fields.Boolean(readonly=True)
    selected = fields.Boolean("Link")


class G2PRefugeeLinkPartnerWizard(models.TransientModel):
    _name = "g2p.refugee.link.partner.wizard"
    _description = "RPCMS link partner to programme"

    program_id = fields.Many2one("g2p.program.definition", required=True, readonly=True)
    line_ids = fields.One2many("g2p.refugee.link.partner.wizard.line", "wizard_id",
                               string="Partners")
    target_area = fields.Char(readonly=True)
    hidden_note = fields.Char(readonly=True)

    @api.model
    def default_get(self, fields_list):
        """Build the list from the registry, every time this dialog opens.

        Only when the rows are asked for. Saving the dialog asks again for the
        defaults of the fields it did not send (the read-only notes); building
        the rows there queried the registry a second time for nothing.
        """
        values = super().default_get(fields_list)
        if "line_ids" not in fields_list:
            return values
        program = self.env["g2p.program.definition"].browse(
            self.env.context.get("default_program_id"))
        linked = set(program.rpcms_partner_link_ids.agency_id.mapped("agency_mnemonic"))
        partners = registry_partners()
        # Codes mean nothing on screen: resolve them against PBMS's mirror of
        # the Master Data hierarchy, which is where every other screen gets its
        # place names.
        codes = [partner_area_code(p) for p in partners.values()]
        places = {
            loc.code: loc.complete_name
            for loc in self.env["g2p.refugee.location"].sudo().search(
                [("code", "in", [c for c in codes if c])])
        }
        lines, hidden = [], []
        for ref, partner in partners.items():
            is_linked = ref in linked
            area = partner_area_code(partner)
            name = partner["name"] or ref
            if not is_linked and not program._rpcms_area_overlaps(area):
                hidden.append(name)
                continue
            blockers = partner_blockers(partner)
            clash = zone_rivals(ref, partners)
            lines.append((0, 0, {
                "partner_ref": ref,
                "name": name,
                "operating_area": places.get(area) or area or "",
                "status": ("linked" if is_linked
                           else "not_compliant" if blockers
                           else "zone_clash" if clash else "compliant"),
                "linkable": not is_linked and not blockers and not clash,
            }))
        values["line_ids"] = lines
        values["target_area"] = ", ".join(
            program.rpcms_target_location_ids.mapped("complete_name"))
        values["hidden_note"] = self._hidden_note(hidden)
        return values

    @staticmethod
    def _hidden_note(names, shown=5):
        """Who is not listed, so a missing partner is not a mystery."""
        if not names:
            return False
        names = sorted(names)
        listed = ", ".join(names[:shown])
        if len(names) > shown:
            listed += f" and {len(names) - shown} more"
        many = len(names) > 1
        return (f"{len(names)} partner{'s' if many else ''} not listed ({listed}): "
                f"{'they work' if many else 'it works'} outside this target area, "
                f"or {'have' if many else 'has'} no operating area recorded, so "
                f"{'they' if many else 'it'} could never serve households under this "
                f"programme.")

    def action_link(self):
        self.ensure_one()
        chosen = self.line_ids.filtered(lambda row: row.selected and row.linkable)
        if not chosen:
            raise UserError(
                "Tick a partner to link. A partner that is not compliant, is "
                "already linked, or shares its zone with another partner cannot "
                "be ticked.")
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
