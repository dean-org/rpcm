"""The entitlement opens in a form made for the distribution desk.

Without one, Odoo generated a form with every field stacked and the whole
Distribution-screen table squeezed into the dialog: IDs were cut off and
Verify / Mark distributed sat off the right edge (18 Dec 2026).

Run: odoo --test-enable --stop-after-init -i g2p_refugee_programme
"""
from lxml import etree

from odoo.tests.common import TransactionCase


class TestEntitlementForm(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The view as the desk sees it: Verify and Mark distributed are shown
        # only to distribution staff.
        cls.officer = cls.env["res.users"].create({
            "name": "Desk officer", "login": "officer-t-form",
            "groups_id": [(6, 0, [cls.env.ref("base.group_user").id,
                                  cls.env.ref("g2p_pbms.group_disbursement_operation").id])]})

    def arch(self):
        return etree.fromstring(self.env["g2p.refugee.entitlement"].with_user(self.officer)
                                .get_view(view_type="form")["arch"])

    def test_the_entitlement_has_its_own_wide_form(self):
        form = self.arch()
        self.assertIn("o_rpcms_entitlement_form", form.get("class", ""))

    def test_internal_fields_are_not_shown(self):
        shown = {f.get("name") for f in self.arch().iter("field")
                 if f.get("invisible") not in ("1", "True")}
        for internal in ("internal_record_id", "list_id", "rpcms_currency"):
            self.assertNotIn(internal, shown)

    def test_the_shares_table_fits(self):
        shares = self.arch().xpath("//field[@name='distribution_ids']/tree")
        self.assertEqual(len(shares), 1, "the shares get a table of their own")
        columns = {f.get("name") for f in shares[0].iter("field")
                   if f.get("column_invisible") not in ("1", "True")}
        buttons = {b.get("name") for b in shares[0].iter("button")}
        self.assertIn("recipient_label", columns)
        self.assertNotIn("household_ref", columns, "the same on every row")
        self.assertNotIn("recipient_progres_id", columns, "it is in recipient_label")
        self.assertLessEqual(len(columns), 6)
        self.assertTrue({"action_rpcms_verify", "action_rpcms_mark_distributed",
                         "action_rpcms_print_receipt"} <= buttons)

    def test_the_recipient_label_carries_the_id(self):
        Line = self.env["g2p.refugee.distribution"]
        line = Line.new({"recipient_id": self.env["g2p.refugee.household.member"].new(
            {"name": "Rachel Habimana", "progres_id": "UGA-00700099"}).id})
        self.assertEqual(line.recipient_label, "Rachel Habimana · UGA-00700099")
