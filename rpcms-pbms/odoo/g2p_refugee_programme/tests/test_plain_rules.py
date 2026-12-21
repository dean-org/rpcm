"""Rules an officer can read (18 Dec 2026).

The rules stay PBMS's own (g2p.eligibility.rule.definition and
g2p.entitlement.rule.definition), so enrolment cycles, lists and the household
results work as before. What changes is how an officer states them, the way
main's rule builder did:

  eligibility   Household field, comparison, value, and whether a household
                must match it or is left out. The rule's name is written from
                that ("Household size at least 5"), PBMS's domain is compiled
                from it, and the SQL the registry runs is shown, as play does.
  entitlement   An amount and who receives it (the whole household, or each
                child, adult...). PBMS's multiplier is set from that.
  benefit code  RPCMS makes the programme's one benefit code itself (every
                amount is money from the donor's AMP record), so the tab that
                asks for one is hidden on refugee programmes.
"""
from unittest.mock import patch

from lxml import etree

from odoo.tests import TransactionCase, tagged

from ..models.rpcms_db import parse_condition, rule_sql

PROGRAM = "odoo.addons.g2p_refugee_programme.models.program.G2PProgramDefinition"
TABLE = '"g2p_register_refugee_households"'


@tagged("post_install", "-at_install")
class TestPlainRules(TransactionCase):
    def setUp(self):
        super().setUp()
        patcher = patch(f"{PROGRAM}.rpcms_publish_to_master_data", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.program = self.env["g2p.program.definition"].create({
            "program_mnemonic": "PRG-T-PLAIN", "description": "Plain rules test",
            "target_registry": "refugee_household", "program_status": "ACTIVE",
            "rpcms_benefit_type": "CASH_FOR_FOOD"})
        self.Rule = self.env["g2p.eligibility.rule.definition"].with_context(
            default_program_id=self.program.id)

    def new_rule(self, **vals):
        return self.Rule.create(dict({"target_registry": "refugee_household"}, **vals))

    # ------------------------------------------------------------ the helpers
    def test_a_simple_domain_reads_back_as_a_condition(self):
        self.assertEqual(parse_condition("[('household_size', '>=', 5)]"),
                         ("household_size", ">=", 5))
        self.assertIsNone(parse_condition("[('enrolled_in', '=', 'PRG-1')]"), "not a count")
        self.assertIsNone(parse_condition("[('household_size', '>', 4), "
                                          "('number_of_children', '>=', 1)]"), "two conditions")
        self.assertIsNone(parse_condition("not a domain"))

    def test_the_sql_is_the_query_the_registry_runs(self):
        self.assertEqual(
            rule_sql("[('household_size', '>=', 5)]"),
            f'SELECT {TABLE}.internal_record_id FROM {TABLE} '
            f'WHERE ({TABLE}."household_size" >= 5)')
        scope = rule_sql("[('enrolled_in', '=', 'PRG-1')]")
        self.assertIn("g2p_rpcms_programme_enrolments", scope)
        self.assertIn("'PRG-1'", scope)
        self.assertIn("'ACTIVE'", scope)

    # ---------------------------------------------------------- eligibility
    def test_an_officer_states_a_rule_in_plain_words(self):
        rule = self.new_rule(rpcms_field="number_of_children", rpcms_operator=">=",
                             rpcms_value=1)
        self.assertEqual(rule.pbms_domain, "[('number_of_children', '>=', 1)]")
        self.assertEqual(rule.description, "Number of children (under 18) at least 1")
        self.assertEqual(rule.set_operator, "INTERSECT", "must match, by default")
        self.assertTrue(rule.mnemonic, "PBMS needs one; the officer is not asked")
        self.assertIn('"number_of_children" >= 1', rule.rpcms_sql_query)

    def test_leave_out_is_except(self):
        rule = self.new_rule(rpcms_field="household_size", rpcms_operator=">",
                             rpcms_value=10, rpcms_effect="EXCEPT")
        self.assertEqual(rule.set_operator, "EXCEPT")
        rule.rpcms_effect = "INTERSECT"
        self.assertEqual(rule.set_operator, "INTERSECT")

    def test_changing_the_condition_rewrites_the_rule(self):
        rule = self.new_rule(rpcms_field="household_size", rpcms_operator=">=", rpcms_value=5)
        rule.write({"rpcms_value": 7})
        self.assertEqual(rule.pbms_domain, "[('household_size', '>=', 7)]")
        self.assertEqual(rule.description, "Household size at least 7")

    def test_a_rule_written_as_a_domain_shows_its_condition(self):
        rule = self.new_rule(mnemonic="PRG-T-PLAIN-OLD", rule_number=5,
                             set_operator="INTERSECT",
                             pbms_domain="[('number_of_female_members', '>', 0)]")
        self.assertEqual((rule.rpcms_field, rule.rpcms_operator, rule.rpcms_value),
                         ("number_of_female_members", ">", 0))

    def test_the_form_updates_as_the_officer_types(self):
        form_rule = self.Rule.new({"target_registry": "refugee_household",
                                   "program_id": self.program.id,
                                   "rpcms_field": "household_size", "rpcms_operator": "<",
                                   "rpcms_value": 3})
        form_rule._onchange_rpcms_condition()
        self.assertEqual(form_rule.pbms_domain, "[('household_size', '<', 3)]")
        self.assertEqual(form_rule.description, "Household size less than 3")

    def test_the_default_rule_reads_plainly(self):
        default = self.program.eligibility_rule_ids.filtered(lambda r: not r.rpcms_scope)
        self.assertEqual(default.description, "Household size at least 5")
        self.assertEqual(default.pbms_domain, "[('household_size', '>=', 5)]")

    def test_rule_1_shows_its_query_too(self):
        scope = self.program.eligibility_rule_ids.filtered("rpcms_scope")
        self.assertIn("'PRG-T-PLAIN'", scope.rpcms_sql_query)

    def test_old_rules_get_their_conditions_and_plain_names(self):
        """What the migration runs on databases from before this change."""
        rule = self.new_rule(mnemonic="PRG-T-PLAIN-R3", rule_number=3,
                             set_operator="INTERSECT", description="Has a child",
                             pbms_domain="[('number_of_children', '>=', 1)]")
        self.env.cr.execute("update g2p_eligibility_rule_definition set rpcms_field = null "
                            "where id = %s", (rule.id,))
        rule.invalidate_recordset()
        self.Rule.rpcms_backfill_conditions()
        self.assertEqual(rule.rpcms_field, "number_of_children")
        self.assertEqual(rule.description, "Number of children (under 18) at least 1")

    # ---------------------------------------------------------- entitlement
    def test_who_receives_it_sets_the_multiplier(self):
        ent = self.program.entitlement_rule_ids
        self.assertEqual(ent.rpcms_recipient, "household")
        ent.rpcms_recipient = "children"
        self.assertEqual(ent.multiplier, "number_of_children")
        ent.rpcms_recipient = "household"
        self.assertFalse(ent.multiplier)

    def test_a_new_entitlement_rule_needs_only_the_amount(self):
        self.program.entitlement_rule_ids.unlink()
        Ent = self.env["g2p.entitlement.rule.definition"].with_context(
            default_program_id=self.program.id)
        defaults = Ent.default_get(["mnemonic", "benefit_code_id", "target_registry",
                                    "pbms_domain", "description"])
        self.assertEqual(defaults["benefit_code_id"], self.program.rpcms_benefit_code_id.id)
        self.assertEqual(defaults["target_registry"], "refugee_household")
        self.assertIn("PRG-T-PLAIN", defaults["pbms_domain"])
        self.assertTrue(defaults["mnemonic"])

    # ----------------------------------------------------------------- views
    def arch(self, model, xml_id=None, view_type="form"):
        view = self.env.ref(xml_id) if xml_id else False
        return etree.fromstring(self.env[model].get_view(
            view_id=view and view.id, view_type=view_type)["arch"])

    def test_the_benefit_codes_tab_is_hidden_on_refugee_programmes(self):
        form = self.arch("g2p.program.definition", "g2p_pbms.view_g2p_programs_config_form")
        page = form.xpath("//notebook/page[.//field[@name='program_benefit_code_ids']]")[0]
        self.assertIn("is_refugee_programme", page.get("invisible") or "")

    def test_the_rule_form_asks_in_plain_words(self):
        form = self.arch("g2p.eligibility.rule.definition")
        names = {f.get("name") for f in form.iter("field")}
        self.assertTrue({"rpcms_field", "rpcms_operator", "rpcms_value", "rpcms_effect",
                         "rpcms_sql_query"} <= names)

    def test_the_entitlement_form_asks_who_receives_it(self):
        form = self.arch("g2p.entitlement.rule.definition")
        self.assertTrue(form.xpath("//field[@name='rpcms_recipient']"))
