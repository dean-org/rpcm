"""Several programmes drawing on one AMP record, each taking a share (8 Dec 2026).

Run: odoo --test-enable --stop-after-init -u g2p_refugee_programme
"""

from odoo.exceptions import ValidationError
from odoo.tests import Form, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestAmpShares(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.amp = cls.env["g2p.amp.record"].create(
            {"donor_name": "Test Shared Fund", "commitment_amount": 10_000_000})
        cls.p1, cls.p2 = cls._programme("PRG-T-SH1"), cls._programme("PRG-T-SH2")

    @classmethod
    def _programme(cls, code):
        # SQL, as in the other tests: creating one through the ORM provisions it
        # in PBMS and publishes it to Master Data, which is not under test here.
        cls.env.cr.execute("""insert into g2p_program_definition (program_mnemonic,
                              target_registry, is_refugee_programme, program_status,
                              enrollment_frequency, disbursement_frequency,
                              beneficiary_list, create_date, write_date)
                              values (%s, 'refugee_household', true, 'ACTIVE', 'Monthly',
                                      'Monthly', 'latest_always', now(), now())
                              returning id""", (code,))
        return cls.env["g2p.program.definition"].browse(cls.env.cr.fetchone()[0])

    def test_two_programmes_share_one_record(self):
        self.p1.write({"rpcms_amp_record_id": self.amp.id, "rpcms_total_amount": 3_000_000})
        self.p2.write({"rpcms_amp_record_id": self.amp.id, "rpcms_total_amount": 5_000_000})
        self.assertEqual(self.amp.programme_count, 2)
        self.assertEqual(self.amp.amount_allocated, 8_000_000)
        self.assertEqual(self.amp.amount_available, 2_000_000)
        self.assertTrue(self.amp.is_available)
        self.assertIn("PRG-T-SH1, PRG-T-SH2", self.amp.usage_note)

    def test_together_they_never_take_more_than_the_commitment(self):
        self.p1.write({"rpcms_amp_record_id": self.amp.id, "rpcms_total_amount": 7_000_000})
        with self.assertRaisesRegex(ValidationError, "PRG-T-SH2 can be allocated at most"):
            self.p2.write({"rpcms_amp_record_id": self.amp.id,
                           "rpcms_total_amount": 4_000_000})

    def test_a_record_with_nothing_left_is_not_offered(self):
        self.p1.write({"rpcms_amp_record_id": self.amp.id,
                       "rpcms_total_amount": 10_000_000})
        self.assertEqual(self.amp.amount_available, 0)
        self.assertFalse(self.amp.is_available)
        offered = self.env["g2p.amp.record"].search([("is_available", "=", True)])
        self.assertNotIn(self.amp, offered)

    def test_the_commitment_cannot_drop_below_what_is_allocated(self):
        self.p1.write({"rpcms_amp_record_id": self.amp.id, "rpcms_total_amount": 6_000_000})
        with self.assertRaisesRegex(ValidationError, "already allocated to PRG-T-SH1"):
            self.amp.commitment_amount = 5_000_000
        self.amp.commitment_amount = 6_000_000  # exactly what is allocated: fine

    def test_the_amount_is_typed_not_copied_from_the_commitment(self):
        self.p1.write({"rpcms_amp_record_id": self.amp.id})
        self.assertEqual(self.p1.rpcms_total_amount, 0)
        self.assertIn("amount allocated to this programme", self.p1.rpcms_next_step)

    def test_the_programme_shows_what_is_left_after_its_own_share(self):
        self.p1.write({"rpcms_amp_record_id": self.amp.id, "rpcms_total_amount": 4_000_000})
        self.p2.write({"rpcms_amp_record_id": self.amp.id, "rpcms_total_amount": 1_000_000})
        self.assertEqual(self.p2.rpcms_amp_available, 5_000_000)
        # Live while typing: the others as saved, this one as typed.
        # Opened as the pencil opens it: PBMS keeps the form read-only otherwise.
        form = Form(self.p2.with_context(program_form_edit=True),
                    view="g2p_pbms.view_g2p_programs_config_form")
        form.rpcms_total_amount = 2_500_000
        self.assertEqual(form.rpcms_amp_available, 3_500_000)

    def test_a_funding_record_cannot_be_closed(self):
        self.p1.write({"rpcms_amp_record_id": self.amp.id, "rpcms_total_amount": 1_000_000})
        with self.assertRaisesRegex(ValidationError, "PRG-T-SH1"):
            self.amp.action_close()
