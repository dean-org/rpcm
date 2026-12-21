"""Household results explain PBMS's own rules (18 Dec 2026).

Eligibility is now run the standard way (Enrolment Cycles -> a list), as on
OpenG2P's play PBMS, and the rules are PBMS's own domains. The cron still reads
each finished list back; the Household results tab says, per household, which
rule it passed or failed. PBMS decides; this explains.
"""
import json
from unittest.mock import patch

from odoo.tests import TransactionCase, tagged

from ..models.rpcms_db import domain_holds, explain_rule

MOD = "odoo.addons.g2p_refugee_programme.models"


class TestDomainHolds(TransactionCase):
    def test_a_comparison(self):
        rule = "[('household_size', '>', 4)]"
        self.assertIs(domain_holds(rule, {"household_size": 6}), True)
        self.assertIs(domain_holds(rule, {"household_size": 3}), False)

    def test_an_unknown_field_is_unknown_not_false(self):
        self.assertIsNone(domain_holds("[('household_size', '>', 4)]", {}))

    def test_and_or_not(self):
        either = "['|', ('number_of_children', '>=', 1), ('number_of_elderly_members', '>=', 1)]"
        self.assertIs(domain_holds(either, {"number_of_children": 0,
                                            "number_of_elderly_members": 1}), True)
        both = "[('number_of_children', '>=', 1), ('household_size', '<', 8)]"
        self.assertIs(domain_holds(both, {"number_of_children": 2, "household_size": 9}), False)
        self.assertIs(domain_holds("['!', ('household_size', '>', 4)]", {"household_size": 3}),
                      True)

    def test_in_a_list(self):
        rule = "[('location_code', 'in', ['Z1', 'Z2'])]"
        self.assertIs(domain_holds(rule, {"location_code": "Z2"}), True)
        self.assertIs(domain_holds(rule, {"location_code": "Z3"}), False)

    def test_the_explanation_shows_the_value(self):
        why = explain_rule({"description": "5 or more members",
                            "domain": "[('household_size', '>', 4)]"}, {"household_size": 3})
        self.assertFalse(why["passed"])
        self.assertEqual(why["text"], "5 or more members")
        self.assertEqual(why["actual"], "Household size is 3")


@tagged("post_install", "-at_install")
class TestHouseholdResults(TransactionCase):
    def setUp(self):
        super().setUp()
        patcher = patch(f"{MOD}.program.G2PProgramDefinition.rpcms_publish_to_master_data",
                        return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.program = self.env["g2p.program.definition"].create({
            "program_mnemonic": "PRG-T-RES", "description": "Results test",
            "target_registry": "refugee_household", "program_status": "ACTIVE",
            "rpcms_benefit_type": "CASH_FOR_FOOD"})
        cycle = self.env["g2p.enrollment.cycle"].create({"program_id": self.program.id})
        self.list = self.env["g2p.beneficiary.list"].create({
            "enrollment_cycle_id": cycle.id, "beneficiary_list_id": "T-RES-LIST"})

    def test_a_new_list_keeps_the_rules_it_ran_with(self):
        rules = json.loads(self.list.rpcms_rules_snapshot)
        self.assertEqual([r["scope"] for r in rules], [True, False])
        self.assertEqual(rules[1]["domain"], "[('household_size', '>=', 5)]")

    def test_the_results_explain_each_household(self):
        households = [
            {"internal_record_id": "IR-1", "functional_record_id": "HH-T-1", "household_size": 6,
             "number_of_children": 2, "location_code": "Z1", "registered_by_partner": None},
            {"internal_record_id": "IR-2", "functional_record_id": "HH-T-2", "household_size": 3,
             "number_of_children": 1, "location_code": "Z1", "registered_by_partner": None},
        ]
        self.list.write({"eligibility_process_status": "complete"})
        with patch(f"{MOD}.beneficiary_list.programme_households", return_value=households), \
                patch(f"{MOD}.beneficiary_list.list_registrants",
                      return_value={"IR-1": {"amount": 0, "complete": True}}):
            self.assertTrue(self.list._rpcms_collect())
        res = {r.household_ref: r for r in self.program.rpcms_result_ids}
        self.assertTrue(res["HH-T-1"].eligible)
        self.assertFalse(res["HH-T-2"].eligible)
        # In the officer's words (18 Dec 2026): the rule's plain name, and
        # the household's own figure under the field's label.
        self.assertIn("✗ Household size at least 5 (Household size is 3)",
                      res["HH-T-2"].explanation)
        self.assertIn("✓ Households assigned to this programme", res["HH-T-2"].explanation)
        self.assertFalse(res["HH-T-2"].mismatch, "PBMS and the explanation agree")
