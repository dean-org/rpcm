from lxml import etree

from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestBeneficiariesTab(TransactionCase):
    """PBMS's cycle View > Beneficiaries tab is empty unless a registry addon
    places the beneficiary search there for its register. Upstream placed it
    for farmers, households and disability; this fork has only refugee
    households, and had dropped the placement with the other registers."""

    def test_the_refugee_register_has_its_beneficiary_search(self):
        arch = self.env["g2p.bgtask.summary.wizard"].get_view(
            self.env.ref("g2p_pbms.view_g2p_eligibility_summary_wizard_form").id)["arch"]
        widgets = etree.fromstring(arch).xpath("//widget[@name='g2p_beneficiaries_widget']")
        self.assertEqual([w.get("model") for w in widgets], ["g2p.register.refugee_households"])
