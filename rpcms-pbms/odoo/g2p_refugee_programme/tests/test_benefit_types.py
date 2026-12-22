"""Benefit types an officer can add (22 Dec 2026).

A programme's benefit type is a value of Master Data's ASSISTANCE_TYPE list,
which the programme's dropdown and the registry's "never the same benefit
twice" check both read. PBMS › Master Data › Benefit types lists it and writes
every change straight through to Master Data; the code is made from the name
and fixed once made, because programmes store the code.

FakeMasterData stands in for Master Data's database: the three functions in
rpcms_db that read and write it are patched to use a dict.
"""
from unittest.mock import patch

from lxml import etree

from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from ..models.rpcms_db import benefit_code_for

MODEL = "odoo.addons.g2p_refugee_programme.models.benefit_type"
PROGRAM = "odoo.addons.g2p_refugee_programme.models.program.G2PProgramDefinition"


class FakeMasterData:
    def __init__(self):
        self.values = {"CASH_FOR_FOOD": ("Cash for Food", 1),
                       "SHELTER_SUPPORT": ("Shelter Support", 2)}
        self.down = False

    def _check(self):
        if self.down:
            raise UserError("Cannot reach Master Data (RPCMS_MASTER_DATA_DSN): down")

    def read(self):
        self._check()
        return [{"code": c, "name": n, "sequence": s}
                for c, (n, s) in sorted(self.values.items(), key=lambda x: x[1][1])]

    def save(self, code, name, sequence):
        self._check()
        self.values[code] = (name, sequence)

    def delete(self, code):
        self._check()
        self.values.pop(code, None)


@tagged("post_install", "-at_install")
class TestBenefitTypes(TransactionCase):
    def setUp(self):
        super().setUp()
        self.md = FakeMasterData()
        for name, fake in (("md_benefit_types", self.md.read),
                           ("md_save_benefit_type", self.md.save),
                           ("md_delete_benefit_type", self.md.delete)):
            patcher = patch(f"{MODEL}.{name}", side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch(f"{PROGRAM}.rpcms_publish_to_master_data", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.Type = self.env["g2p.refugee.benefit.type"]
        self.Type.rpcms_sync_from_master_data()

    def test_the_code_is_made_from_the_name(self):
        self.assertEqual(benefit_code_for("Education Support"), "EDUCATION_SUPPORT")
        self.assertEqual(benefit_code_for("  Cash + voucher (2027) "), "CASH_VOUCHER_2027")

    def test_the_list_is_master_datas(self):
        self.assertEqual(sorted(self.Type.search([]).mapped("code")),
                         ["CASH_FOR_FOOD", "SHELTER_SUPPORT"])

    def test_a_new_type_is_saved_in_master_data(self):
        new = self.Type.create({"name": "Education Support"})
        self.assertEqual(new.code, "EDUCATION_SUPPORT")
        self.assertEqual(self.md.values["EDUCATION_SUPPORT"][0], "Education Support")

    def test_a_rename_keeps_the_code(self):
        food = self.Type.search([("code", "=", "CASH_FOR_FOOD")])
        food.write({"name": "Cash for food (monthly)"})
        self.assertEqual(self.md.values["CASH_FOR_FOOD"][0], "Cash for food (monthly)")
        with self.assertRaises(UserError):
            food.write({"code": "OTHER"})

    def test_the_same_code_twice_is_refused(self):
        with self.assertRaises(ValidationError):
            self.Type.create({"name": "Cash for food"})

    def test_a_type_no_programme_uses_can_be_deleted(self):
        self.Type.search([("code", "=", "SHELTER_SUPPORT")]).unlink()
        self.assertNotIn("SHELTER_SUPPORT", self.md.values)

    def test_a_type_a_programme_uses_cannot_be_deleted(self):
        # The dropdown falls back to its seeded list here (no Master Data).
        self.env["g2p.program.definition"].create({
            "program_mnemonic": "PRG-T-BTYPE", "description": "Uses shelter",
            "target_registry": "refugee_household", "program_status": "ACTIVE",
            "rpcms_benefit_type": "SHELTER_SUPPORT"})
        with self.assertRaises(UserError):
            self.Type.search([("code", "=", "SHELTER_SUPPORT")]).unlink()
        self.assertIn("SHELTER_SUPPORT", self.md.values)

    def test_nothing_is_saved_when_master_data_is_down(self):
        self.md.down = True
        with self.assertRaises(UserError):
            self.Type.create({"name": "Livelihood Input"})
        self.assertFalse(self.Type.search([("code", "=", "LIVELIHOOD_INPUT")]))

    def test_it_is_under_master_data(self):
        menu = self.env.ref("g2p_refugee_programme.menu_rpcms_benefit_types")
        self.assertEqual(menu.parent_id, self.env.ref("g2p_pbms.menu_g2p_master_data"))
        arch = etree.fromstring(self.Type.get_view(view_type="tree")["arch"])
        self.assertEqual(arch.get("editable"), "bottom")
        code = arch.xpath("//field[@name='code']")[0]
        self.assertIn("id", code.get("readonly") or "")
