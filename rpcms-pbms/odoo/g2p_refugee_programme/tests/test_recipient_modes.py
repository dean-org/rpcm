"""Who receives it, and HOW it is given (22 Dec 2026).

A programme for a group of people - children, adults, the elderly... - gives
its amount either

  each   to each of them: a household with three children gets three times
         the amount, one line per child (PBMS multiplies by the count), or
  once   once per household that has at least one of them: one amount, one
         line, collected by the head (no multiplier; the entitlement rule's
         filter adds "count > 0", so a household without any gets nothing).

Nothing new is stored: the choice is read back from PBMS's own multiplier and
filter, so rules written before this read as "each".

Until today the programme benefit code capped every entitlement at the amount
per household, so "each child" was cut back to one amount and then split
between the children (PRG-026-003 on the running stack). The cap is gone.
"""
import ast
from unittest.mock import patch

from lxml import etree

from odoo.tests import TransactionCase, tagged

from ..models.rpcms_db import line_group, recipient_count_field

PROGRAM = "odoo.addons.g2p_refugee_programme.models.program.G2PProgramDefinition"


def leaves(domain):
    return [tuple(leaf) for leaf in ast.literal_eval(domain)]


class TestRecipientHelpers(TransactionCase):
    """Who gets a line, and what PBMS counts. Pure functions."""

    def test_each_child_is_counted_and_gets_a_line(self):
        self.assertEqual(recipient_count_field("children", "each"), "number_of_children")
        self.assertEqual(line_group("children", "each"), "children")

    def test_once_per_household_counts_nobody_and_the_head_collects(self):
        self.assertIsNone(recipient_count_field("children", "once"))
        self.assertEqual(line_group("children", "once"), "household")

    def test_the_whole_household_is_unchanged(self):
        self.assertIsNone(recipient_count_field("household", "each"))
        self.assertEqual(line_group("household", "once"), "household")


@tagged("post_install", "-at_install")
class TestRecipientModes(TransactionCase):
    def setUp(self):
        super().setUp()
        patcher = patch(f"{PROGRAM}.rpcms_publish_to_master_data", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.program = self.env["g2p.program.definition"].create({
            "program_mnemonic": "PRG-T-MODES", "description": "Recipient modes test",
            "target_registry": "refugee_household", "program_status": "ACTIVE",
            "rpcms_benefit_type": "EDUCATION_SUPPORT"})
        self.rule = self.program.entitlement_rule_ids

    def test_a_rule_written_before_reads_as_each(self):
        self.rule.write({"multiplier": "number_of_children"})
        self.assertEqual((self.rule.rpcms_recipient, self.rule.rpcms_given),
                         ("children", "each"))

    def test_each_child_multiplies_by_the_number_of_children(self):
        self.rule.write({"rpcms_recipient": "children", "rpcms_given": "each"})
        self.assertEqual(self.rule.multiplier, "number_of_children")
        self.assertEqual(leaves(self.rule.pbms_domain),
                         [("enrolled_in", "=", "PRG-T-MODES")])

    def test_once_per_household_gives_one_amount_to_households_with_children(self):
        self.rule.write({"rpcms_recipient": "children", "rpcms_given": "once"})
        self.assertFalse(self.rule.multiplier)
        self.assertEqual(leaves(self.rule.pbms_domain),
                         [("enrolled_in", "=", "PRG-T-MODES"),
                          ("number_of_children", ">", 0)])
        self.assertEqual((self.rule.rpcms_recipient, self.rule.rpcms_given),
                         ("children", "once"))

    def test_changing_back_removes_the_filter(self):
        self.rule.write({"rpcms_recipient": "children", "rpcms_given": "once"})
        self.rule.write({"rpcms_given": "each"})
        self.assertEqual(self.rule.multiplier, "number_of_children")
        self.assertEqual(leaves(self.rule.pbms_domain), [("enrolled_in", "=", "PRG-T-MODES")])
        self.rule.write({"rpcms_recipient": "household"})
        self.assertFalse(self.rule.multiplier)
        self.assertEqual(leaves(self.rule.pbms_domain), [("enrolled_in", "=", "PRG-T-MODES")])

    def test_the_programme_shows_both(self):
        self.rule.write({"rpcms_recipient": "children", "rpcms_given": "once"})
        self.assertEqual((self.program.rpcms_recipient, self.program.rpcms_given),
                         ("children", "once"))
        self.assertIn("at least one child", self.program.rpcms_amount_basis)
        self.rule.write({"rpcms_given": "each"})
        self.assertEqual(self.program.rpcms_given, "each")
        self.assertIn("per eligible child", self.program.rpcms_amount_basis)

    def test_the_amount_is_never_capped(self):
        codes = self.program.program_benefit_code_ids
        self.assertTrue(codes)
        self.assertEqual(set(codes.mapped("max_quantity")), {0})

    def test_a_cap_set_before_is_removed(self):
        """Programmes made before 22 Dec 2026 on another branch carry the
        amount per household as a cap; the migration removes it."""
        codes = self.program.program_benefit_code_ids
        self.env.cr.execute("update g2p_program_benefit_codes set max_quantity = 150000 "
                            "where id in %s", (tuple(codes.ids),))
        codes.invalidate_recordset()
        self.env["g2p.program.definition"].rpcms_uncap_benefit_codes()
        self.assertEqual(set(codes.mapped("max_quantity")), {0})

    def test_caps_on_several_programmes_are_removed_in_one_call(self):
        """The live upgrade on 22 Dec 2026 failed with "Expected singleton:
        g2p.benefit.codes(45, 46, 47)": PBMS's write() on a programme benefit
        code reads benefit_code_id from self, so it takes one record at a time."""
        other = self.env["g2p.program.definition"].create({
            "program_mnemonic": "PRG-T-MODES-2", "description": "Second programme",
            "target_registry": "refugee_household", "program_status": "ACTIVE",
            "rpcms_benefit_type": "CASH_FOR_FOOD"})
        codes = (self.program | other).program_benefit_code_ids
        self.assertGreater(len(codes.benefit_code_id), 1)
        self.env.cr.execute("update g2p_program_benefit_codes set max_quantity = 150000 "
                            "where id in %s", (tuple(codes.ids),))
        codes.invalidate_recordset()
        self.assertGreaterEqual(
            self.env["g2p.program.definition"].rpcms_uncap_benefit_codes(), 2)
        self.assertEqual(set(codes.mapped("max_quantity")), {0})

    def test_the_entitlement_form_asks_how_it_is_given(self):
        arch = etree.fromstring(self.env["g2p.entitlement.rule.definition"].get_view(
            view_type="form")["arch"])
        field = arch.xpath("//field[@name='rpcms_given']")
        self.assertTrue(field)
        self.assertIn("household", field[0].get("invisible") or "")
