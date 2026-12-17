"""Two cycles of one programme can never cover the same days.

A household is entitled once per cycle; two cycles of one programme over the
same days would entitle it twice for the same period. Cycles of other
programmes do not count here (a household may be in several programmes).

A cycle without an end date covers its start day only.

The programme is inserted with SQL (see test_distribution); cycles go through
the ORM so the constraint runs, with only the "approved eligibility list"
check patched.

Run: odoo --test-enable --stop-after-init -i g2p_refugee_programme
"""
from contextlib import contextmanager
from datetime import date
from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase


class TestCycleOverlap(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.program = cls._programme("PRG-T-OVERLAP")
        cls.other = cls._programme("PRG-T-OVERLAP-2")

    @classmethod
    def _programme(cls, code):
        cls.env.cr.execute("""insert into g2p_program_definition (program_mnemonic,
                              target_registry, program_status, enrollment_frequency,
                              disbursement_frequency, beneficiary_list, rpcms_recipient,
                              is_refugee_programme, create_date, write_date)
                              values (%s, 'refugee_household', 'ACTIVE', 'Monthly', 'Monthly',
                                      'latest_always', 'household', true, now(), now())
                              returning id""", (code,))
        return cls.env["g2p.program.definition"].browse(cls.env.cr.fetchone()[0])

    def cycle(self, name, start, end=None, program=None):
        Programme = type(self.env["g2p.program.definition"])
        with patch.object(Programme, "_rpcms_approved_enrolment_list", return_value=True):
            return self.env["g2p.disbursement.cycle"].create({
                "program_id": (program or self.program).id, "rpcms_name": name,
                "disbursement_schedule_date": start, "rpcms_end_date": end})

    @contextmanager
    def refused(self, text):
        # assertRaises (unlike assertRaisesRegex) rolls the refused write back
        # to a savepoint, so later steps see only what was allowed.
        with self.assertRaises(ValidationError) as cm:
            yield
        self.assertIn(text, str(cm.exception))

    def test_an_overlapping_cycle_is_refused(self):
        self.cycle("2026-12", date(2026, 12, 1), date(2026, 12, 31))
        with self.refused("overlaps 2026-12"):
            self.cycle("2026-12b", date(2026, 12, 15), date(2027, 1, 14))

    def test_back_to_back_cycles_are_allowed(self):
        self.cycle("2026-12", date(2026, 12, 1), date(2026, 12, 31))
        self.cycle("2027-01", date(2027, 1, 1), date(2027, 1, 31))

    def test_a_closed_cycle_still_counts(self):
        dec = self.cycle("2026-12", date(2026, 12, 1), date(2026, 12, 31))
        dec.rpcms_state = "closed"
        with self.refused("overlaps 2026-12"):
            self.cycle("2026-12b", date(2026, 12, 31), date(2027, 1, 30))

    def test_a_cycle_without_an_end_covers_its_start_day(self):
        self.cycle("one-day", date(2026, 12, 10))
        with self.refused("overlaps one-day"):
            self.cycle("2026-12", date(2026, 12, 1), date(2026, 12, 31))
        self.cycle("2026-12-after", date(2026, 12, 11), date(2026, 12, 31))

    def test_moving_a_cycle_into_another_is_refused(self):
        self.cycle("2026-12", date(2026, 12, 1), date(2026, 12, 31))
        jan = self.cycle("2027-01", date(2027, 1, 1), date(2027, 1, 31))
        with self.refused("overlaps 2026-12"):
            jan.disbursement_schedule_date = date(2026, 12, 20)

    def test_other_programmes_do_not_count(self):
        self.cycle("2026-12", date(2026, 12, 1), date(2026, 12, 31))
        self.cycle("2026-12", date(2026, 12, 1), date(2026, 12, 31), program=self.other)
