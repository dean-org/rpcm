from odoo import api, fields, models
from odoo.exceptions import UserError

from .program import _notify

from .rpcms_db import (
    count_partner_programme_households,
    partner_area_code,
    partner_blockers,
    registry_partners,
)


class G2PAgencyProgramBenefitCodes(models.Model):
    """Step 5 gate: a partner goes on a refugee programme only if the RPCMS
    registry says it may operate - VALIDATED by OPM, compliant (a signed MoU is
    no longer required: MOU_REQUIRED in rpcms_db.py),
    permit current, and working somewhere that overlaps the programme's target
    area (3 Dec 2026). Enforced on create, so every path into PBMS is covered,
    not just the Link partner button."""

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
            # Outside the target area it could never be given a household
            # under this programme (the link dialog does not offer it either).
            if partner and program.rpcms_target_location_ids \
                    and not program._rpcms_area_overlaps(partner_area_code(partner)):
                blockers.append(
                    "it works outside the programme's target area ("
                    + ", ".join(program.rpcms_target_location_ids.mapped("complete_name"))
                    + "), so it could never be given a household under it")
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

        REFUSED WHILE IT STILL SERVES HOUSEHOLDS under the programme. Those
        households carry the pair on their own register row; removing the link
        underneath them would leave the registry pointing at a partner the
        programme no longer has, and the next eligibility run would quietly
        disagree with the screen. Reassign them first - the assignment screens
        are where that decision belongs.
        """
        for rec in self:
            programme = rec.program_id
            ref = rec.agency_id.agency_mnemonic or ""
            if programme.is_refugee_programme and ref:
                try:
                    serving = count_partner_programme_households(
                        programme.program_mnemonic, ref)
                except Exception:  # noqa: BLE001 - registry down: do not guess
                    raise UserError(
                        "The RPCMS registry cannot be reached, so it is not known "
                        "whether this partner still serves households under this "
                        "programme. Try again when the registry is up.") from None
                if serving:
                    raise UserError(
                        f"{rec.agency_id.name} still serves {serving} household"
                        f"{'' if serving == 1 else 's'} under "
                        f"{programme.program_mnemonic}. Move them to another partner "
                        f"on the registry's Assign households screens first; "
                        f"unlinking now would leave those households pointing at a "
                        f"partner this programme no longer has.")
        names = ", ".join(self.mapped("agency_id.name"))
        programmes = ", ".join(self.mapped("program_id.program_mnemonic"))
        self.unlink()
        return _notify(f"{names} unlinked from {programmes}.", "success")

    def unlink(self):
        refugee = self.program_id.filtered("is_refugee_programme")
        res = super().unlink()
        if refugee:
            self.env["g2p.program.definition"].rpcms_publish_to_master_data()
        return res
