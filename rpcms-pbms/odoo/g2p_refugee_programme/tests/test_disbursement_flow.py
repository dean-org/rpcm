"""Disbursement the PBMS way, as on OpenG2P's play PBMS (18 Dec 2026).

Disbursement Cycles -> Create New Cycle -> a list (PBMS works out each
household's entitlement) -> OPM approves it in Approvals -> the Distribution
desk opens. RPCMS adds three things:

  * a cycle has an END date, so two cycles of a programme never overlap;
  * approving a refugee list NEVER pays: PBMS turns an approved disbursement
    list into a payment envelope only when its envelope status is "pending",
    and a refugee list's never is;
  * a cycle can be closed, after which nothing more is handed out in it.

The cycle's distribution status follows its list: Awaiting approval until the
list is approved, then Open for distribution, until it is closed.
"""
from datetime import date, timedelta
from unittest.mock import patch

from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

MOD = "odoo.addons.g2p_refugee_programme.models"


@tagged("post_install", "-at_install")
class TestDisbursementFlow(TransactionCase):
    def setUp(self):
        super().setUp()
        patcher = patch(f"{MOD}.program.G2PProgramDefinition.rpcms_publish_to_master_data",
                        return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        today = date.today()
        self.program = self.env["g2p.program.definition"].create({
            "program_mnemonic": "PRG-T-DSB", "description": "Disbursement test",
            "target_registry": "refugee_household", "program_status": "ACTIVE",
            "rpcms_benefit_type": "CASH_FOR_FOOD",
            "rpcms_start_date": today - timedelta(days=30),
            "rpcms_end_date": today + timedelta(days=365)})
        enrol = self.env["g2p.enrollment.cycle"].create({"program_id": self.program.id})
        enrolment_list = self.env["g2p.beneficiary.list"].create({
            "enrollment_cycle_id": enrol.id, "beneficiary_list_id": "T-DSB-ENROL"})
        enrolment_list.action_approve_stage(reason="test")
        self.cycle = self.new_cycle(today, today + timedelta(days=29))

    def new_cycle(self, start, end):
        # Opened as PBMS's Create New Cycle opens it: the programme in context
        # gives the wizard its cycle name and number.
        wizard = self.env["g2p.disbursement.cycle.create.wizard"].with_context(
            default_program_id=self.program.id).create({
            "program_id": self.program.id, "disbursement_schedule_date": start,
            "rpcms_end_date": end})
        wizard.action_confirm()
        return self.env["g2p.disbursement.cycle"].search(
            [("program_id", "=", self.program.id)], order="id desc", limit=1)

    def new_list(self, ref="T-DSB-LIST"):
        return self.env["g2p.beneficiary.list"].create({
            "disbursement_cycle_id": self.cycle.id, "beneficiary_list_id": ref})

    def test_the_new_cycle_has_its_end_date(self):
        self.assertEqual(self.cycle.rpcms_end_date, date.today() + timedelta(days=29))

    def test_the_cycle_wizard_asks_for_the_end_date(self):
        arch = etree.fromstring(self.env["g2p.disbursement.cycle.create.wizard"]
                                .get_view(view_type="form")["arch"])
        self.assertTrue(arch.xpath("//field[@name='rpcms_end_date']"))

    def test_a_new_cycle_awaits_approval(self):
        self.assertEqual(self.cycle.rpcms_state, "draft")
        self.assertEqual(dict(self.cycle._fields["rpcms_state"].selection)["draft"],
                         "Awaiting approval")

    def test_its_list_is_made_without_activating_anything(self):
        self.assertTrue(self.new_list())

    def test_approving_opens_distribution_and_never_pays(self):
        lst = self.new_list()
        lst.action_approve_stage(reason="OPM approved")
        self.assertEqual(lst.workflow_approval_status, "APPROVED")
        self.assertEqual(lst.envelope_creation_status, "not_applicable")
        self.assertEqual(self.cycle.rpcms_state, "active")

    def test_no_path_can_queue_a_payment(self):
        lst = self.new_list()
        lst.write({"envelope_creation_status": "pending"})
        self.assertEqual(lst.envelope_creation_status, "not_applicable")

    def test_a_closed_cycle_takes_no_new_list(self):
        lst = self.new_list()
        # As PBMS's worker and RPCMS's collector leave a finished list.
        lst.write({"eligibility_process_status": "complete", "rpcms_collected": True})
        lst.action_approve_stage(reason="OPM approved")
        self.cycle.action_rpcms_close()
        self.assertEqual(self.cycle.rpcms_state, "closed")
        with self.assertRaises(UserError):
            self.new_list("T-DSB-LIST-2")

    def test_the_cycle_form_has_no_activate_or_assign(self):
        arch = etree.fromstring(self.env["g2p.disbursement.cycle"]
                                .get_view(view_type="form")["arch"])
        buttons = {b.get("name") for b in arch.iter("button")}
        self.assertFalse({"action_rpcms_activate", "action_rpcms_assign",
                          "action_rpcms_refresh"} & buttons)
        self.assertTrue({"action_rpcms_close", "action_rpcms_open_distribution"} <= buttons)
