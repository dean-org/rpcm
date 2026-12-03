"""Distribution: Not authenticated -> Authenticated -> Collected.

The eSignet round trip itself is tested in g2p_beneficiary_authentication; here
a successful authentication is simulated by a completed transaction, and the
tests check what RPCMS does with it.

The programme, cycle and PBMS list are inserted with SQL: creating them through
the ORM needs the whole programme set-up (AMP record, rules, an approved
eligibility list), which is not what these tests are about.

Run: odoo --test-enable --stop-after-init -i g2p_refugee_programme
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

LIST_REGISTRANTS = "odoo.addons.g2p_refugee_programme.models.beneficiary_list.list_registrants"


@tagged("post_install", "-at_install")
class TestDistribution(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cr = cls.env.cr
        cr.execute("""insert into g2p_program_definition (program_mnemonic, target_registry,
                      program_status, enrollment_frequency, disbursement_frequency,
                      beneficiary_list, create_date, write_date)
                      values ('PRG-T-DIST', 'refugee_household', 'ACTIVE', 'Monthly',
                              'Monthly', 'latest_always', now(), now()) returning id""")
        cls.program = cls.env["g2p.program.definition"].browse(cr.fetchone()[0])
        cr.execute("""insert into g2p_disbursement_cycle (program_id, disbursement_schedule_date,
                      rpcms_state, rpcms_name, create_date, write_date)
                      values (%s, current_date, 'active', 'T-2026-12', now(), now())
                      returning id""", (cls.program.id,))
        cls.cycle = cls.env["g2p.disbursement.cycle"].browse(cr.fetchone()[0])
        cls.provider = cls.env["g2p.beneficiary.auth.provider"].create({
            "name": "Test", "kind": "oidc", "issuer": "http://idp.test", "sequence": -100,
            "validity_minutes": 30})
        Ent = cls.env["g2p.refugee.entitlement"]
        a = Ent.create({"cycle_id": cls.cycle.id, "household_ref": "UGA-A",
                        "internal_record_id": "IR-A", "amount": 100000})
        b = Ent.create({"cycle_id": cls.cycle.id, "household_ref": "UGA-B",
                        "internal_record_id": "IR-B", "amount": 100000})
        # Everything below is done as a distribution officer, not as superuser.
        cls.officer = cls.env["res.users"].create({
            "name": "Officer", "login": "officer-t-dist",
            "groups_id": [(6, 0, [cls.env.ref("base.group_user").id,
                                  cls.env.ref("g2p_pbms.group_disbursement_operation").id])]})
        cls.a, cls.b = a.with_user(cls.officer), b.with_user(cls.officer)

    def authenticate(self, ent, minutes_ago=0):
        tx = self.env["g2p.beneficiary.auth.transaction"].sudo().create({
            "provider_id": self.provider.id, "res_model": ent._name, "res_id": ent.id,
            "expected_subject": ent.household_ref, "state": "success",
            "authenticated_subject": ent.household_ref, "reference": f"REF-{ent.household_ref}",
            "completed_at": fields.Datetime.now() - timedelta(minutes=minutes_ago)})
        ent.sudo()._beneficiary_auth_succeeded(tx)
        ent.invalidate_recordset()
        return tx

    # -------------------------------------------------------------- statuses
    def test_a_new_entitlement_is_not_authenticated(self):
        self.assertEqual(self.a.distribution_status, "not_authenticated")
        self.assertEqual(self.a.display_name, "UGA-A · T-2026-12")

    def test_the_subject_is_the_households_progres_id(self):
        self.assertEqual(self.a._beneficiary_auth_subject(), "UGA-A")

    def test_authenticated_then_collected(self):
        self.authenticate(self.a)
        self.assertEqual(self.a.distribution_status, "authenticated")
        self.a.action_rpcms_record_handover()
        self.assertEqual(self.a.distribution_status, "collected")
        self.assertEqual(self.a.collected_auth_reference, "REF-UGA-A")
        self.assertEqual(self.a.collected_by_id, self.officer)
        self.assertTrue(self.a.beneficiary_auth_transaction_id.used)
        self.assertEqual(self.cycle.rpcms_collected_count, 1)
        self.assertEqual(self.cycle.rpcms_collected_total, 100000)

    def test_an_old_authentication_has_expired(self):
        self.authenticate(self.a, minutes_ago=31)
        self.assertEqual(self.a.distribution_status, "expired")
        with self.assertRaisesRegex(UserError, "Authenticate UGA-A first"):
            self.a.action_rpcms_record_handover()

    # ---------------------------------------------------------------- guards
    def test_no_handover_without_authentication(self):
        with self.assertRaisesRegex(UserError, "Authenticate UGA-B first"):
            self.b.action_rpcms_record_handover()

    def test_one_handover_only(self):
        self.authenticate(self.a)
        self.a.action_rpcms_record_handover()
        with self.assertRaisesRegex(UserError, "already collected"):
            self.a.action_rpcms_record_handover()
        with self.assertRaisesRegex(UserError, "already collected"):
            self.a.action_rpcms_authenticate()

    def test_only_in_an_active_cycle(self):
        self.cycle.rpcms_state = "closed"
        with self.assertRaisesRegex(UserError, "active cycle"):
            self.a.action_rpcms_authenticate()

    def test_not_a_superseded_entitlement(self):
        self.b.sudo().state = "superseded"
        self.assertEqual(self.b.distribution_status, "superseded")
        with self.assertRaisesRegex(UserError, "superseded"):
            self.b.action_rpcms_authenticate()

    def test_only_distribution_officers(self):
        clerk = self.env["res.users"].create({
            "name": "Clerk", "login": "clerk-t-dist",
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id,
                                  self.env.ref("g2p_pbms.group_program_viewer").id])]})
        with self.assertRaisesRegex(UserError, "distribution officers"):
            self.a.with_user(clerk).action_rpcms_authenticate()

    def test_authenticate_goes_to_the_provider_and_comes_back_to_the_cycle(self):
        with patch.object(type(self.provider), "_endpoints", lambda s: {
                "authorization": "http://idp.test/authorize", "token": "t",
                "userinfo": "u", "jwks": "j"}):
            act = self.a.action_rpcms_authenticate()
        self.assertEqual(act["type"], "ir.actions.act_url")
        self.assertTrue(act["url"].startswith("http://idp.test/authorize?"))
        tx = self.env["g2p.beneficiary.auth.transaction"].sudo().search(
            [("res_model", "=", self.a._name), ("res_id", "=", self.a.id)], limit=1)
        self.assertEqual(tx.expected_subject, "UGA-A")
        self.assertIn(f"id={self.cycle.id}&model=g2p.disbursement.cycle", tx.return_url)

    # ------------------------------------------------------ re-assignment
    def test_reassignment_never_touches_a_collected_entitlement(self):
        self.authenticate(self.a)
        self.a.action_rpcms_record_handover()
        self.env.cr.execute("""insert into g2p_beneficiary_list (beneficiary_list_id,
                               program_id, disbursement_cycle_id, number_of_registrants,
                               create_date, write_date)
                               values ('T-LIST', %s, %s, 1, now(), now()) returning id""",
                            (self.program.id, self.cycle.id))
        lst = self.env["g2p.beneficiary.list"].browse(self.env.cr.fetchone()[0])
        Result = self.env["g2p.refugee.eligibility.result"]
        for ref, rid in (("UGA-A", "IR-A"), ("UGA-B", "IR-B")):
            Result.create({"program_id": self.program.id, "household_ref": ref,
                           "internal_record_id": rid, "eligible": True})
        # The new run lists only B, at a new amount: A is not in it at all.
        with patch(LIST_REGISTRANTS, return_value={"IR-B": {"amount": 250000.0,
                                                            "complete": True}}):
            self.assertTrue(lst._rpcms_collect_entitlements())
        self.assertEqual(self.a.state, "assigned", "a collected entitlement is never superseded")
        self.assertEqual(self.a.amount, 100000)
        self.assertEqual(self.a.distribution_status, "collected")
        self.assertEqual(self.b.amount, 250000)
