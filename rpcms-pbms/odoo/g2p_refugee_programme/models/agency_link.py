from odoo import api, fields, models
from odoo.exceptions import UserError

from .program import _notify

from .rpcms_db import (
    count_programme_households_at,
    partner_area_code,
    partner_blockers,
    registry_partners,
    zone_rivals,
)


class G2PAgencyProgramBenefitCodes(models.Model):
    """Step 5 gate: a partner goes on a refugee programme only if the RPCMS
    registry says it may operate - VALIDATED by OPM, compliant (a signed MoU is
    no longer required: MOU_REQUIRED in rpcms_db.py),
    permit current, and working somewhere that overlaps the programme's target
    area (3 Dec 2026). Enforced on create, so every path into PBMS is covered,
    not just the Link partner button.

    The link is what makes a partner serve households (8 Dec 2026): it serves
    every household of the programme in its own zone. Linking or unlinking
    changes who serves whom at once; no household is reassigned.

    One partner per zone, across all programmes (10 Dec 2026): a partner whose
    zone another registry partner also works in is refused (zone_rivals)."""

    _inherit = "g2p.agency.program.benefit.codes"

    rpcms_validation_status = fields.Char("OPM validation", compute="_compute_rpcms_registry")
    rpcms_mou_status = fields.Char("MoU", compute="_compute_rpcms_registry")
    rpcms_mou_signed_by = fields.Char("MoU signed by", compute="_compute_rpcms_registry")

    def _compute_rpcms_registry(self):
        try:
            partners = registry_partners() if self else {}
        except Exception:  # noqa: BLE001 - show blanks rather than break the form
            partners = {}
        for rec in self:
            p = partners.get(rec.agency_id.agency_mnemonic or "")
            rec.rpcms_validation_status = p["validation_status"] if p else False
            rec.rpcms_mou_status = p["mou_status"] if p else False
            rec.rpcms_mou_signed_by = p["mou_signed_by"] if p else False

    @api.model_create_multi
    def create(self, vals_list):
        partners = None
        for vals in vals_list:
            program = self.env["g2p.program.definition"].browse(vals.get("program_id"))
            if not program.is_refugee_programme:
                continue
            agency = self.env["g2p.agency"].browse(vals.get("agency_id"))
            if partners is None:
                partners = registry_partners()
            partner = partners.get(agency.agency_mnemonic or "")
            blockers = partner_blockers(partner)
            # Outside the target area it could never serve a household
            # under this programme (the link dialog does not offer it either).
            if partner and program.rpcms_target_location_ids \
                    and not program._rpcms_area_overlaps(partner_area_code(partner)):
                blockers.append(
                    "it works outside the programme's target area ("
                    + ", ".join(program.rpcms_target_location_ids.mapped("complete_name"))
                    + "), so it could never serve a household under it")
            # One partner per zone, across all programmes (10 Dec 2026).
            rivals = zone_rivals(agency.agency_mnemonic or "", partners)
            if rivals:
                blockers.append(
                    f"its zone ({partner_area_code(partner)}) also has "
                    f"{', '.join(rivals)} in the registry, and only one partner may "
                    f"work in a zone. Move one of them to another zone in the "
                    f"registry first")
            if blockers:
                raise UserError(f"{agency.name} ({agency.agency_mnemonic}) cannot be linked to "
                                f"{program.program_mnemonic}: {'; '.join(blockers)}.")
            if self.search_count([("program_id", "=", program.id), ("agency_id", "=", agency.id)]):
                raise UserError(f"{agency.name} is already linked to {program.program_mnemonic}.")
        recs = super().create(vals_list)
        if recs.program_id.filtered("is_refugee_programme"):
            self.env["g2p.program.definition"].rpcms_publish_to_master_data()
        return recs

    def action_rpcms_unlink(self):
        """Take this partner off this programme.

        ALLOWED WHILE IT SERVES HOUSEHOLDS (8 Dec 2026). Until then this was
        refused, because each household named its partner and unlinking would
        have left it pointing at one the programme no longer had. Nothing on a
        household names its partner any more: it is served by the partners
        linked to its programme who work in its zone, worked out on every read.
        So unlinking simply changes who serves whom, and the message says what
        changed - who still serves that zone, or that nobody does now. What a
        partner already recorded as delivered stays in the ledger under its
        name.
        """
        notes = []
        try:
            partners = registry_partners()
        except Exception:  # noqa: BLE001 - registry down: unlink, say less
            partners = {}
        for rec in self:
            programme = rec.program_id
            ref = rec.agency_id.agency_mnemonic or ""
            if not (programme.is_refugee_programme and ref and partners):
                continue
            zone = partner_area_code(partners.get(ref))
            others = [
                partners[o]["name"] or o
                for o in (programme.rpcms_partner_link_ids - rec).agency_id.mapped(
                    "agency_mnemonic")
                if o in partners and partner_area_code(partners[o]) == zone]
            try:
                there = count_programme_households_at(programme.program_mnemonic, zone)
            except Exception:  # noqa: BLE001
                there = 0
            if not there:
                continue
            households = f"{there} household{'' if there == 1 else 's'}"
            notes.append(
                f"{households} of {programme.program_mnemonic} in its zone "
                + (f"{'is' if there == 1 else 'are'} still served by {', '.join(others)}."
                   if others else
                   f"now {'has' if there == 1 else 'have'} no partner, until one "
                   f"working there is linked."))
        names = ", ".join(self.mapped("agency_id.name"))
        programmes = ", ".join(self.mapped("program_id.program_mnemonic"))
        self.unlink()
        return _notify(" ".join([f"{names} unlinked from {programmes}.", *notes]),
                       "warning" if any("no partner" in n for n in notes) else "success")

    def unlink(self):
        refugee = self.program_id.filtered("is_refugee_programme")
        res = super().unlink()
        if refugee:
            self.env["g2p.program.definition"].rpcms_publish_to_master_data()
        return res
