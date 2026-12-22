"""Distribution (10 Dec 2026): who receives a share, who is verified, the receipt.

  Not verified -> Verified (eSignet, the COLLECTOR's own ProGres ID) ->
  Distributed (numbered receipt). One line per person who receives a share:
  the head for a programme for the whole household, else every eligible member.

The eSignet round trip itself is tested in g2p_beneficiary_authentication; here
a successful verification is simulated by a completed transaction, and the
tests check what RPCMS does with it.

The programme, cycle and PBMS list are inserted with SQL: creating them through
the ORM needs the whole programme set-up (AMP record, rules, an approved
eligibility list), which is not what these tests are about. The registry is
not reached: household members are passed in, as the registry returns them.

Run: odoo --test-enable --stop-after-init -i g2p_refugee_programme
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from ..models.rpcms_db import RECIPIENTS, default_collector, recipient_multiplier, recipients

LIST_REGISTRANTS = "odoo.addons.g2p_refugee_programme.models.beneficiary_list.list_registrants"
MEMBERS = "odoo.addons.g2p_refugee_programme.models.beneficiary_list.household_members"


def member(pid, name, age, rel="CHILD", sex="FEMALE"):
    return {"individual_progres_id": pid, "member_name": name, "age": age,
            "relationship_to_head": rel, "sex": sex}


# A household of five: two adults, a 19-year-old, two children.
FAMILY = [member("UGA-00000001", "Rachel Habimana", 43, "HEAD"),
          member("UGA-00000002", "Jean Habimana", 45, "SPOUSE", "MALE"),
          member("UGA-00000003", "Aline Habimana", 19),
          member("UGA-00000004", "Pierre Habimana", 7, sex="MALE"),
          member("UGA-00000005", "Grace Habimana", 0)]


class TestRecipients(TransactionCase):
    """Who in a household receives the aid. Pure functions, no database."""

    def test_whole_household_is_the_head_alone(self):
        self.assertEqual([m["member_name"] for m in recipients("household", FAMILY)],
                         ["Rachel Habimana"])
        self.assertIsNone(recipient_multiplier("household"))

    def test_groups(self):
        names = {g: [m["member_name"].split()[0] for m in recipients(g, FAMILY)]
                 for g in RECIPIENTS}
        self.assertEqual(names["children"], ["Pierre", "Grace"])
        self.assertEqual(names["adults"], ["Rachel", "Jean", "Aline"])
        self.assertEqual(names["female"], ["Rachel", "Aline", "Grace"])
        self.assertEqual(names["male"], ["Jean", "Pierre"])
        self.assertEqual(names["elderly"], [])
        self.assertEqual(len(names["everyone"]), 5)

    def test_each_group_is_multiplied_by_the_matching_household_count(self):
        """PBMS multiplies by the registry's count; the lines must agree with it."""
        counts = {"number_of_children": 2, "number_of_adult_members": 3,
                  "number_of_female_members": 3, "number_of_male_members": 2,
                  "number_of_elderly_members": 0, "household_size": 5}
        for group in RECIPIENTS:
            field = recipient_multiplier(group)
            if field:
                self.assertEqual(counts[field], len(recipients(group, FAMILY)), group)

    def test_a_minors_share_is_collected_by_the_head(self):
        self.assertEqual(default_collector(FAMILY)["member_name"], "Rachel Habimana")
        # A child-headed household: the oldest adult instead.
        orphans = [member("UGA-1", "Head", 16, "HEAD"), member("UGA-2", "Aunt", 30, "OTHER")]
        self.assertEqual(default_collector(orphans)["member_name"], "Aunt")
        self.assertIsNone(default_collector([member("UGA-1", "Head", 16, "HEAD")]))


@tagged("post_install", "-at_install")
class TestDistribution(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cr = cls.env.cr
        cr.execute("""insert into g2p_program_definition (program_mnemonic, target_registry,
                      program_status, enrollment_frequency, disbursement_frequency,
                      beneficiary_list, rpcms_recipient, create_date, write_date)
                      values ('PRG-T-DIST', 'refugee_household', 'ACTIVE', 'Monthly',
                              'Monthly', 'latest_always', 'household', now(), now())
                      returning id""")
        cls.program = cls.env["g2p.program.definition"].browse(cr.fetchone()[0])
        cr.execute("""insert into g2p_disbursement_cycle (program_id, disbursement_schedule_date,
                      rpcms_state, rpcms_name, create_date, write_date)
                      values (%s, current_date, 'active', 'T-2026-12', now(), now())
                      returning id""", (cls.program.id,))
        cls.cycle = cls.env["g2p.disbursement.cycle"].browse(cr.fetchone()[0])
        cls.provider = cls.env["g2p.beneficiary.auth.provider"].create({
            "name": "Test", "kind": "oidc", "issuer": "http://idp.test", "sequence": -100,
            "validity_minutes": 30})
        cls.officer = cls.env["res.users"].create({
            "name": "Officer", "login": "officer-t-dist",
            "groups_id": [(6, 0, [cls.env.ref("base.group_user").id,
                                  cls.env.ref("g2p_pbms.group_disbursement_operation").id])]})

    def set_recipient(self, recipient):
        # SQL: writing it through the ORM also republishes the programme to
        # Master Data, which is not here.
        self.env.cr.execute("update g2p_program_definition set rpcms_recipient = %s "
                            "where id = %s", (recipient, self.program.id))
        self.program.invalidate_recordset()

    def entitlement(self, recipient="household", amount=300000, ref="HH-2026-000001",
                    members=FAMILY):
        self.set_recipient(recipient)
        ent = self.env["g2p.refugee.entitlement"].create({
            "cycle_id": self.cycle.id, "household_ref": ref,
            "internal_record_id": f"IR-{ref}", "amount": amount})
        ent._rpcms_build_distribution(members)
        return ent

    def lines(self, ent):
        return ent.distribution_ids.with_user(self.officer)

    def verify(self, line, as_id=None, minutes_ago=0):
        subject = as_id or line.collector_id.progres_id
        tx = self.env["g2p.beneficiary.auth.transaction"].sudo().create({
            "provider_id": self.provider.id, "res_model": line._name, "res_id": line.id,
            "expected_subject": subject, "state": "success",
            "authenticated_subject": subject, "reference": f"BIMS-AUTH-{subject}",
            "completed_at": fields.Datetime.now() - timedelta(minutes=minutes_ago)})
        line.sudo()._beneficiary_auth_succeeded(tx)
        line.invalidate_recordset()
        return tx

    def distribute(self, line):
        """Verify, then mark distributed - but not the PDF: rendering needs
        wkhtmltopdf, so the receipt action is checked without running it."""
        self.verify(line)
        with patch.object(type(line), "_rpcms_receipt_action", lambda s: {"receipt": s.ids}):
            return line.action_rpcms_mark_distributed()

    # ------------------------------------------------------- who gets a line
    def test_whole_household_one_line_for_the_head(self):
        ent = self.entitlement("household")
        line = self.lines(ent)
        self.assertEqual(len(line), 1)
        self.assertEqual(line.recipient_name, "Rachel Habimana")
        self.assertEqual(line.collector_id.progres_id, "UGA-00000001")
        self.assertEqual(line.amount, 300000)
        self.assertEqual(line.status, "not_verified")
        self.assertEqual(len(ent.member_ids), 5)

    def test_children_one_line_each_collected_by_the_head(self):
        ent = self.entitlement("children", amount=100000)
        lines = self.lines(ent)
        self.assertEqual(sorted(lines.mapped("recipient_name")),
                         ["Grace Habimana", "Pierre Habimana"])
        self.assertEqual(set(lines.mapped("amount")), {50000})
        self.assertEqual(set(lines.mapped("collector_id.progres_id")), {"UGA-00000001"})
        self.assertTrue(all(lines.mapped("recipient_is_minor")))
        # The person at the scanner is the adult collecting, not the child.
        self.assertEqual(lines[0]._beneficiary_auth_subject(), "UGA-00000001")

    def test_children_once_per_household_one_line_for_the_head(self):
        """Once per household (22 Dec 2026): the household's one amount, whole,
        collected by the head - not split between the children."""
        self.env.cr.execute("update g2p_program_definition set rpcms_given = 'once' "
                            "where id = %s", (self.program.id,))
        self.program.invalidate_recordset()
        line = self.lines(self.entitlement("children", amount=150000))
        self.assertEqual(len(line), 1)
        self.assertEqual(line.recipient_name, "Rachel Habimana")
        self.assertEqual(line.amount, 150000)

    def test_adults_collect_their_own_share(self):
        lines = self.lines(self.entitlement("adults", amount=90000))
        self.assertEqual(len(lines), 3)
        for line in lines:
            self.assertEqual(line.collector_id, line.recipient_id)
            self.assertEqual(line._beneficiary_auth_subject(), line.recipient_progres_id)

    def test_nobody_to_receive_it(self):
        ent = self.entitlement("elderly", amount=0)
        self.assertFalse(ent.distribution_ids)
        self.assertEqual(ent.distribution_status, "no_recipient")

    # ------------------------------------------------------- the collector
    def test_another_adult_may_collect_for_a_child(self):
        line = self.lines(self.entitlement("children"))[0]
        father = line.entitlement_id.member_ids.filtered(lambda m: m.name == "Jean Habimana")
        line.collector_id = father
        self.assertEqual(line._beneficiary_auth_subject(), "UGA-00000002")

    def test_a_child_cannot_collect(self):
        line = self.lines(self.entitlement("children"))[0]
        child = line.entitlement_id.member_ids.filtered(lambda m: m.age == 7)
        with self.assertRaisesRegex(ValidationError, "minor"):
            line.collector_id = child

    def test_an_adult_cannot_send_someone_else(self):
        line = self.lines(self.entitlement("adults")).filtered(
            lambda li: li.recipient_name == "Jean Habimana")
        with self.assertRaisesRegex(ValidationError, "collects their own share"):
            line.sudo().collector_id = line.entitlement_id.member_ids.filtered("is_head")

    def test_changing_the_collector_drops_the_verification(self):
        line = self.lines(self.entitlement("children"))[0]
        self.verify(line)
        self.assertEqual(line.status, "verified")
        line.collector_id = line.entitlement_id.member_ids.filtered(
            lambda m: m.name == "Jean Habimana")
        self.assertEqual(line.status, "not_verified")

    def test_no_adult_no_verification(self):
        ent = self.entitlement("children", members=[member("UGA-9", "Lone child", 15, "HEAD")])
        line = self.lines(ent)
        self.assertFalse(line.collector_id)
        with self.assertRaisesRegex(UserError, "choose the adult"):
            line.action_rpcms_verify()

    # ------------------------------------------------------- distribution
    def test_verified_then_distributed_with_a_receipt(self):
        ent = self.entitlement("children", amount=100000)
        line = self.lines(ent)[0]
        self.verify(line)
        self.assertEqual(line.status, "verified")
        act = self.distribute(line)
        self.assertEqual(act, {"receipt": line.ids})
        self.assertEqual(line.status, "distributed")
        self.assertTrue(line.receipt_number.startswith("RCPT-"))
        self.assertEqual(line.distributed_by_id, self.officer)
        self.assertEqual(line.distributed_auth_reference, "BIMS-AUTH-UGA-00000001")
        self.assertTrue(line.beneficiary_auth_transaction_id.used)
        # The household: one of two shares handed over.
        self.assertEqual(ent.distribution_status, "partly")
        self.assertEqual(ent.distribution_progress, "1 of 2")
        self.assertEqual(self.cycle.rpcms_distributed_count, 1)
        self.assertEqual(self.cycle.rpcms_distributed_total, 50000)
        self.assertEqual(self.cycle.rpcms_share_count, 2)

    def test_the_receipt_names_the_child_and_who_collected(self):
        line = self.lines(self.entitlement("children", amount=100000))[0]
        self.distribute(line)
        r = line._rpcms_receipt_values()
        self.assertEqual(r["number"], line.receipt_number)
        self.assertIn(line.recipient_progres_id, r["recipient"])
        self.assertEqual(r["collected_by"], "Rachel Habimana (UGA-00000001)")
        self.assertEqual(r["verification"], "BIMS-AUTH-UGA-00000001")
        self.assertFalse(r["copy"])

    def test_an_adult_receipt_has_no_collected_by_and_reprints_say_copy(self):
        line = self.lines(self.entitlement("household"))
        self.distribute(line)
        self.assertEqual(line._rpcms_receipt_values()["collected_by"], "")
        with patch.object(type(line), "_rpcms_receipt_action", lambda s: {}):
            line.action_rpcms_print_receipt()
        self.assertEqual(line.receipt_prints, 2)
        self.assertTrue(line._rpcms_receipt_values()["copy"])

    def test_receipt_numbers_are_unique(self):
        a, b = self.lines(self.entitlement("children"))
        self.distribute(a)
        self.distribute(b)
        self.assertNotEqual(a.receipt_number, b.receipt_number)

    def test_an_old_verification_has_expired(self):
        line = self.lines(self.entitlement())
        self.verify(line, minutes_ago=31)
        self.assertEqual(line.status, "expired")
        with self.assertRaisesRegex(UserError, "Verify .* first"):
            line.action_rpcms_mark_distributed()

    def test_a_hand_over_cannot_be_written_directly(self):
        """Not through the API either: only Mark distributed records one."""
        line = self.lines(self.entitlement("household"))
        for vals in ({"distributed": True}, {"receipt_number": "RCPT-FAKE"},
                     {"amount": 1}, {"collector_id": line.collector_id.id,
                                     "distributed": True}):
            with self.assertRaises(AccessError):
                line.write(vals)
        self.assertFalse(line.distributed)
        self.assertEqual(line.amount, 300000)

    def test_no_distribution_without_verification(self):
        with self.assertRaisesRegex(UserError, "Verify .* first"):
            self.lines(self.entitlement()).action_rpcms_mark_distributed()

    def test_one_distribution_only(self):
        line = self.lines(self.entitlement())
        self.distribute(line)
        with self.assertRaisesRegex(UserError, "already distributed"):
            line.action_rpcms_mark_distributed()
        with self.assertRaisesRegex(UserError, "already distributed"):
            line.action_rpcms_verify()
        with self.assertRaisesRegex(UserError, "history"):
            line.sudo().collector_id = False

    def test_only_in_a_cycle_open_for_distribution(self):
        line = self.lines(self.entitlement())
        self.cycle.rpcms_closed = True
        self.assertEqual(self.cycle.rpcms_state, "closed")
        with self.assertRaisesRegex(UserError, "not open for distribution"):
            line.action_rpcms_verify()

    def test_not_a_superseded_entitlement(self):
        ent = self.entitlement()
        ent.state = "superseded"
        line = self.lines(ent)
        self.assertEqual(line.status, "superseded")
        with self.assertRaisesRegex(UserError, "superseded"):
            line.action_rpcms_verify()

    def test_only_distribution_officers(self):
        clerk = self.env["res.users"].create({
            "name": "Clerk", "login": "clerk-t-dist",
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id,
                                  self.env.ref("g2p_pbms.group_program_viewer").id])]})
        line = self.entitlement().distribution_ids
        with self.assertRaisesRegex(UserError, "distribution officers"):
            line.with_user(clerk).action_rpcms_verify()

    def test_verify_goes_to_the_provider_and_comes_back_to_the_line(self):
        line = self.lines(self.entitlement("children"))[0]
        with patch.object(type(self.provider), "_endpoints", lambda s: {
                "authorization": "http://idp.test/authorize", "token": "t",
                "userinfo": "u", "jwks": "j"}):
            act = line.action_rpcms_verify()
        self.assertEqual(act["type"], "ir.actions.act_url")
        self.assertTrue(act["url"].startswith("http://idp.test/authorize?"))
        tx = self.env["g2p.beneficiary.auth.transaction"].sudo().search(
            [("res_model", "=", line._name), ("res_id", "=", line.id)], limit=1)
        self.assertEqual(tx.expected_subject, "UGA-00000001", "the adult collecting")
        self.assertIn(f"id={line.id}&model=g2p.refugee.distribution", tx.return_url)

    def test_who_receives_it_is_locked_once_aid_was_distributed(self):
        # Who receives it is the entitlement rule's multiplier (18 Dec 2026).
        # setUpClass inserts the programme with SQL, which leaves the stored
        # flag empty; every real refugee programme has it.
        self.env.cr.execute("update g2p_program_definition set is_refugee_programme = true "
                            "where id = %s", (self.program.id,))
        self.program.invalidate_recordset()
        rule = self.env["g2p.entitlement.rule.definition"].create({
            "program_id": self.program.id, "mnemonic": "PRG-T-DIST-ENT",
            "target_registry": "refugee_household", "quantity": 300000,
            "pbms_domain": "[('enrolled_in', '=', 'PRG-T-DIST')]"})
        self.distribute(self.lines(self.entitlement("household")))
        with self.assertRaisesRegex(ValidationError, "already distributed aid"):
            rule.write({"multiplier": "number_of_children"})

    # ------------------------------------------------------ (re)assignment
    def _list(self):
        self.env.cr.execute("""insert into g2p_beneficiary_list (beneficiary_list_id,
                               program_id, disbursement_cycle_id, number_of_registrants,
                               create_date, write_date)
                               values ('T-LIST', %s, %s, 1, now(), now()) returning id""",
                            (self.program.id, self.cycle.id))
        lst = self.env["g2p.beneficiary.list"].browse(self.env.cr.fetchone()[0])
        Result = self.env["g2p.refugee.eligibility.result"]
        for ref in ("HH-A", "HH-B"):
            Result.create({"program_id": self.program.id, "household_ref": ref,
                           "internal_record_id": f"IR-{ref}", "eligible": True})
        return lst

    def collect(self, lst, amounts, members=None):
        computed = {f"IR-{ref}": {"amount": a, "complete": True} for ref, a in amounts.items()}
        with patch(LIST_REGISTRANTS, return_value=computed), \
                patch(MEMBERS, return_value=members or {rid: FAMILY for rid in computed}):
            self.assertTrue(lst._rpcms_collect_entitlements())
        Ent = self.env["g2p.refugee.entitlement"]
        return {e.household_ref: e for e in Ent.search([("cycle_id", "=", self.cycle.id)])}

    def test_assignment_builds_the_lines(self):
        self.set_recipient("children")
        ents = self.collect(self._list(), {"HH-A": 200000, "HH-B": 200000})
        self.assertEqual(ents["HH-A"].line_count, 2)
        self.assertEqual(set(ents["HH-A"].distribution_ids.mapped("amount")), {100000})

    def test_refresh_keeps_a_fresh_verification(self):
        lst = self._list()
        ents = self.collect(lst, {"HH-A": 300000, "HH-B": 300000})
        line = ents["HH-A"].distribution_ids
        self.verify(line)
        self.collect(lst, {"HH-A": 300000, "HH-B": 300000})
        self.assertTrue(line.exists(), "an unchanged refresh keeps the line")
        self.assertEqual(line.status, "verified")

    def test_reassignment_never_touches_a_household_that_received_aid(self):
        lst = self._list()
        # Two different families: one person is never served in two households.
        families = {"IR-HH-A": FAMILY, "IR-HH-B": self._household_b(with_pierre=False)}
        ents = self.collect(lst, {"HH-A": 300000, "HH-B": 300000}, families)
        a = ents["HH-A"]
        self.distribute(a.distribution_ids.with_user(self.officer))
        # The new run lists only B, at a new amount: A is not in it at all.
        ents = self.collect(lst, {"HH-B": 250000}, families)
        self.assertEqual(a.state, "assigned", "a distributed entitlement is never superseded")
        self.assertEqual(a.amount, 300000)
        self.assertEqual(a.distribution_status, "distributed")
        self.assertEqual(ents["HH-B"].amount, 250000)
        self.assertEqual(ents["HH-B"].distribution_ids.amount, 250000)

    # ------------------------------------------- what the programme delivered
    # Since 17 Dec 2026 "Recorded as delivered" is what the distribution desk
    # marked distributed, not the registry's (retired) assistance ledger.
    def _other_programme_with_one_distributed_line(self, amount):
        cr = self.env.cr
        cr.execute("""insert into g2p_program_definition (program_mnemonic, target_registry,
                      program_status, enrollment_frequency, disbursement_frequency,
                      beneficiary_list, rpcms_recipient, create_date, write_date)
                      values ('PRG-T-OTHER', 'refugee_household', 'ACTIVE', 'Monthly',
                              'Monthly', 'latest_always', 'household', now(), now())
                      returning id""")
        other = self.env["g2p.program.definition"].browse(cr.fetchone()[0])
        cr.execute("""insert into g2p_disbursement_cycle (program_id, disbursement_schedule_date,
                      rpcms_state, rpcms_name, create_date, write_date)
                      values (%s, current_date, 'active', 'T-OTHER-2026-12', now(), now())
                      returning id""", (other.id,))
        cycle = self.env["g2p.disbursement.cycle"].browse(cr.fetchone()[0])
        ent = self.env["g2p.refugee.entitlement"].create({
            "cycle_id": cycle.id, "household_ref": "HH-2026-000099",
            "internal_record_id": "IR-HH-2026-000099", "amount": amount})
        ent._rpcms_build_distribution(FAMILY)
        self.distribute(self.lines(ent))
        return other

    def test_delivered_is_what_was_marked_distributed(self):
        ent = self.entitlement("children", amount=100000)
        first, second = self.lines(ent)
        self.distribute(first)
        self.program.invalidate_recordset()
        self.assertEqual(self.program.rpcms_amount_delivered, 50000,
                         "only the share handed over counts, not the one still waiting")

    def test_delivered_counts_closed_cycles_and_only_this_programme(self):
        ent = self.entitlement()
        self.distribute(self.lines(ent))
        self.cycle.sudo().rpcms_state = "closed"
        other = self._other_programme_with_one_distributed_line(amount=50000)
        (self.program | other).invalidate_recordset()
        self.assertEqual(self.program.rpcms_amount_delivered, 300000)
        self.assertEqual(other.rpcms_amount_delivered, 50000)

    # ---------------------------------------- one share per person per cycle
    # A person who moved household mid-cycle must not be served twice.
    PIERRE = "UGA-00000004"

    def _household_b(self, with_pierre=True):
        b = [member("UGA-00000101", "Esther Mugisha", 38, "HEAD"),
             member("UGA-00000102", "Noel Mugisha", 5, sex="MALE")]
        return b + [m for m in FAMILY if m["individual_progres_id"] == self.PIERRE] \
            if with_pierre else b

    def _lines_of(self, pid):
        return self.env["g2p.refugee.distribution"].search(
            [("cycle_id", "=", self.cycle.id), ("recipient_progres_id", "=", pid)])

    def test_a_person_already_served_this_cycle_gets_no_second_share(self):
        a = self.entitlement("children", amount=100000, ref="HH-A")
        self.distribute(self.lines(a).filtered(lambda l: l.recipient_progres_id == self.PIERRE))
        b = self.entitlement("children", amount=100000, ref="HH-B", members=self._household_b())
        self.assertEqual(self.lines(b).mapped("recipient_progres_id"), ["UGA-00000102"])
        self.assertEqual(self.lines(b).amount, 50000, "the per-person share never grows")
        self.assertIn(self.PIERRE, b.rpcms_elsewhere_note)
        self.assertIn("HH-A", b.rpcms_elsewhere_note)

    def test_a_move_before_any_handover_is_not_blocked(self):
        a = self.entitlement("children", amount=100000, ref="HH-A")
        family_without = [m for m in FAMILY if m["individual_progres_id"] != self.PIERRE]
        a._rpcms_build_distribution(family_without)
        b = self.entitlement("children", amount=100000, ref="HH-B", members=self._household_b())
        self.assertEqual(self._lines_of(self.PIERRE).entitlement_id, b)
        self.assertFalse(b.rpcms_elsewhere_note)

    def test_order_of_rebuilding_does_not_matter(self):
        a = self.entitlement("children", amount=100000, ref="HH-A")
        b = self.entitlement("children", amount=100000, ref="HH-B", members=self._household_b())
        a._rpcms_build_distribution([m for m in FAMILY if m["individual_progres_id"] != self.PIERRE])
        self.assertEqual(self._lines_of(self.PIERRE).entitlement_id, b)
        self.assertFalse(b.rpcms_elsewhere_note)

    def test_mark_distributed_refuses_a_second_handover_to_one_person(self):
        a = self.entitlement("children", amount=100000, ref="HH-A")
        b = self.entitlement("children", amount=100000, ref="HH-B", members=self._household_b())
        in_a, in_b = (self.lines(e).filtered(lambda l: l.recipient_progres_id == self.PIERRE)
                      for e in (a, b))
        self.distribute(in_a)
        with self.assertRaisesRegex(UserError, "HH-A"):
            self.distribute(in_b)
        self.assertFalse(in_b.distributed)
