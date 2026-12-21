from odoo import fields, models


class DisbursementCycleCreateWizard(models.TransientModel):
    """PBMS's Create New Cycle, plus the cycle's END for a refugee programme.

    Two cycles of one programme must never cover the same days (a household is
    entitled once per cycle), and that needs to know where each one ends.
    """

    _inherit = "g2p.disbursement.cycle.create.wizard"

    is_refugee_programme = fields.Boolean(related="program_id.is_refugee_programme")
    rpcms_end_date = fields.Date(
        "Cycle end", help="The last day of this cycle. Cycles of one programme cannot "
                          "overlap: a household is entitled once per cycle.")

    def action_confirm(self):
        self.ensure_one()
        me = self.with_context(rpcms_cycle_end=self.rpcms_end_date)
        return super(DisbursementCycleCreateWizard, me).action_confirm()
