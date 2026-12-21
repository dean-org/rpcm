"""A refugee programme is set up once, then edited the PBMS way (18 Dec 2026).

Officers edit eligibility and entitlement rules in PBMS's own tabs, as on
OpenG2P's play PBMS. So RPCMS creates sensible defaults when a programme is
created and never writes over them afterwards. The amount per household and
who receives it live in ONE place, PBMS's entitlement rule: the programme only
reads them (two copies once disagreed and PBMS used the stale one).

Two guards stay, because they protect people rather than style:
  * rule 1 keeps every list to the households assigned to the programme;
  * who receives the aid cannot change once aid was handed out.
"""
from unittest.mock import patch

from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged

PROGRAM = "odoo.addons.g2p_refugee_programme.models.program.G2PProgramDefinition"


@tagged("post_install", "-at_install")
class TestDefaultsOnce(TransactionCase):
    def setUp(self):
        super().setUp()
        # Master Data (the registry's dropdowns) is not here.
        patcher = patch(f"{PROGRAM}.rpcms_publish_to_master_data", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.program = self.env["g2p.program.definition"].create({
            "program_mnemonic": "PRG-T-DEF", "description": "Defaults test",
            "target_registry": "refugee_household", "program_status": "ACTIVE",
            "rpcms_benefit_type": "CASH_FOR_FOOD"})

    def ent_rule(self):
        return self.program.entitlement_rule_ids

    def scope(self):
        return self.program.eligibility_rule_ids.filtered("rpcms_scope")

    # ------------------------------------------------------------ defaults
    def test_a_new_programme_gets_its_defaults(self):
        p = self.program
        self.assertEqual(set(p.workflow_stage_ids.mapped("cycle_type")),
                         {"ENROLMENT", "DISBURSEMENT"})
        self.assertEqual(p.program_benefit_code_ids.benefit_code_id.benefit_mnemonic,
                         "PRG-T-DEF-BEN")
        self.assertEqual(len(self.ent_rule()), 1)
        self.assertEqual(len(self.scope()), 1)
        self.assertEqual(self.scope().rule_number, 1)
        self.assertIn("PRG-T-DEF", self.scope().pbms_domain)
        self.assertEqual(len(p.eligibility_rule_ids), 2, "the scope and one default rule")

    def test_editing_the_programme_never_overwrites_the_officers_rules(self):
        self.ent_rule().write({"quantity": 150000})
        extra = self.env["g2p.eligibility.rule.definition"].create({
            "program_id": self.program.id, "mnemonic": "PRG-T-DEF-KIDS", "rule_number": 3,
            "target_registry": "refugee_household", "set_operator": "INTERSECT",
            "pbms_domain": "[('number_of_children', '>=', 1)]"})
        self.program.write({"description": "Renamed", "rpcms_benefit_type": "NFI_KIT"})
        self.assertEqual(self.ent_rule().quantity, 150000)
        self.assertTrue(extra.exists())
        self.assertEqual(len(self.program.eligibility_rule_ids), 3)

    # ------------------------------------------------- one place for the amount
    def test_the_amount_is_the_entitlement_rule(self):
        self.ent_rule().write({"quantity": 200000})
        self.assertEqual(self.program.rpcms_benefit_amount, 200000)

    def test_who_receives_it_follows_the_rule_multiplier(self):
        self.assertEqual(self.program.rpcms_recipient, "household")
        self.ent_rule().write({"multiplier": "number_of_children"})
        self.assertEqual(self.program.rpcms_recipient, "children")
        self.ent_rule().write({"multiplier": False})
        self.assertEqual(self.program.rpcms_recipient, "household")

    def test_a_multiplier_rpcms_cannot_hand_out_is_refused(self):
        with self.assertRaises(ValidationError):
            self.ent_rule().write({"multiplier": "household_size_score"})

    def test_a_refugee_programme_has_one_entitlement_rule(self):
        with self.assertRaises(ValidationError):
            self.env["g2p.entitlement.rule.definition"].create({
                "program_id": self.program.id, "mnemonic": "PRG-T-DEF-ENT2",
                "target_registry": "refugee_household", "quantity": 1,
                "pbms_domain": "[]"})

    # ------------------------------------------------------- rule 1, the scope
    def test_the_scope_rule_cannot_be_removed(self):
        with self.assertRaises(UserError):
            self.scope().unlink()

    def test_the_scope_rule_cannot_be_rewritten(self):
        with self.assertRaises(UserError):
            self.scope().write({"pbms_domain": "[]"})

    def test_no_rule_can_add_households_from_outside(self):
        with self.assertRaises(ValidationError):
            self.env["g2p.eligibility.rule.definition"].create({
                "program_id": self.program.id, "mnemonic": "PRG-T-DEF-ALL", "rule_number": 3,
                "target_registry": "refugee_household", "set_operator": "UNION",
                "pbms_domain": "[('household_size', '>', 0)]"})

    def test_changing_the_code_moves_the_scope(self):
        self.program.write({"program_mnemonic": "PRG-T-DEF2"})
        self.assertIn("PRG-T-DEF2", self.scope().pbms_domain)
        self.assertIn("PRG-T-DEF2", self.ent_rule().pbms_domain)
