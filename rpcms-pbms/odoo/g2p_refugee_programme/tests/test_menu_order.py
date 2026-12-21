"""The PBMS top menu follows the work (18 Dec 2026): a disbursement cycle's
list is approved first, then the desk hands the aid out, so Distribution sits
right after Disbursement Cycles. Each menu has its own sequence: ties fell
back to creation order and put Distribution before Disbursement Cycles."""
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestMenuOrder(TransactionCase):
    def test_distribution_comes_after_disbursement_cycles(self):
        root = self.env.ref("g2p_pbms.menu_g2p_root")
        names = self.env["ir.ui.menu"].with_context(**{"ir.ui.menu.full_list": True}).search([("parent_id", "=", root.id)]).mapped("name")
        self.assertEqual(
            [n for n in names if n in ("Approvals", "Programs", "AMP", "Enrolment Cycles",
                                       "Disbursement Cycles", "Distribution", "Master Data")],
            ["Approvals", "Programs", "AMP", "Enrolment Cycles", "Disbursement Cycles",
             "Distribution", "Master Data"])
