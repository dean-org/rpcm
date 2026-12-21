"""The programme form is PBMS's own, as on OpenG2P's play PBMS (18 Dec 2026).

Officers work the standard way: eligibility in Enrolment Cycles, entitlements
in Disbursement Cycles, approvals in Approvals. So the form shows PBMS's own
tabs, and the RPCMS buttons that did those steps from here are gone. What
RPCMS adds (funding, the refugee details, partners, results) stays, as extras.
"""
from lxml import etree

from odoo.tests.common import TransactionCase


class TestProgrammeForm(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.editor = cls.env["res.users"].create({
            "name": "Programme editor", "login": "editor-t-form",
            "groups_id": [(6, 0, [cls.env.ref("base.group_user").id,
                                  cls.env.ref("g2p_pbms.group_program_administration").id])]})

    def arch(self):
        view = self.env.ref("g2p_pbms.view_g2p_programs_config_form")
        return etree.fromstring(self.env["g2p.program.definition"].with_user(self.editor)
                                .get_view(view_id=view.id, view_type="form")["arch"])

    def page_of(self, form, field):
        pages = form.xpath(f"//notebook/page[.//field[@name='{field}']]")
        self.assertEqual(len(pages), 1, field)
        return pages[0]

    def test_the_shortcut_buttons_are_gone(self):
        buttons = {b.get("name") for b in self.arch().iter("button")}
        for gone in ("action_rpcms_run_eligibility", "action_rpcms_refresh_results",
                     "action_rpcms_approve_eligibility", "action_rpcms_activate",
                     "action_rpcms_assign", "action_rpcms_refresh", "action_rpcms_close"):
            self.assertNotIn(gone, buttons)

    def test_pbms_own_tabs_show_for_refugee_programmes(self):
        form = self.arch()
        # Not program_benefit_code_ids: RPCMS makes the one benefit code
        # itself, so that tab is hidden (test_plain_rules).
        for field in ("eligibility_rule_ids", "entitlement_rule_ids",
                      "enrollment_workflow_stage_ids", "disbursement_workflow_stage_ids"):
            self.assertNotIn("is_refugee_programme", self.page_of(form, field).get("invisible") or "",
                             field)

    def test_our_own_rule_and_cycle_tabs_are_gone(self):
        form = self.arch()
        self.assertFalse(form.xpath("//field[@name='rpcms_rule_ids']"), "rule builder")
        self.assertFalse(form.xpath("//page[@name='rpcms_cycles']"), "Cycles & entitlements")

    def test_partners_and_results_stay_as_extras(self):
        form = self.arch()
        partners = self.page_of(form, "rpcms_partner_link_ids")
        self.assertTrue(partners.xpath(".//button[@name='action_rpcms_link_partner']"),
                        "Link partner moved into the Partners tab")
        self.page_of(form, "rpcms_result_ids")

    def test_the_labels_are_pbms_own(self):
        form = self.arch()
        code = form.xpath("//field[@name='program_mnemonic']")[0]
        self.assertNotEqual(code.get("string"), "Programme code")
        self.assertTrue(code.get("placeholder"), "our example stays")
