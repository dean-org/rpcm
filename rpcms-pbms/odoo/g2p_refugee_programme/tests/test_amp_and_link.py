"""AMP records as the programme's Funding dropdown shows them, and the Link a
partner dialog.

Run: odoo --test-enable --stop-after-init -u g2p_refugee_programme
"""

from unittest.mock import patch

from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import Form, TransactionCase, tagged

from odoo.addons.g2p_refugee_programme.models.program import CLASH_NOTE
from odoo.addons.g2p_refugee_programme.models.rpcms_db import zone_rivals

REGISTRY_PARTNERS = ("odoo.addons.g2p_refugee_programme.wizards.link_partner_wizard"
                     ".registry_partners")
LINK_REGISTRY_PARTNERS = ("odoo.addons.g2p_refugee_programme.models.agency_link"
                          ".registry_partners")
LEVEL_COLUMN = {"region": "operating_region", "district": "operating_districts",
                "settlement": "operating_settlements", "zone": "operating_zones"}


def _partner(ref, name, area=None, level=None, validation="VALIDATED"):
    p = {"ref": ref, "name": name, "compliance_status": "COMPLIANT",
         "validation_status": validation, "mou_status": "DRAFT",
         "mou_signed_by": None, "mou_signed_at": None, "permit_expiry_date": None,
         "contact_person": None, "contact_email": None,
         **{col: None for col in LEVEL_COLUMN.values()}}
    if area:
        p[LEVEL_COLUMN[level]] = area
    return p


@tagged("post_install", "-at_install")
class TestAmpAndLink(TransactionCase):
    # ------------------------------------------------------------------ AMP
    def test_the_funding_dropdown_names_the_donor(self):
        amp = self.env["g2p.amp.record"].create(
            {"donor_name": "Test Resilience Fund", "commitment_amount": 1000})
        self.assertTrue(amp.name.startswith("AMP-"))
        self.assertEqual(amp.display_name, f"Test Resilience Fund · {amp.name}")
        # Either half finds it, as typed in the dropdown.
        for typed in ("Resilience", amp.name):
            found = [r[0] for r in self.env["g2p.amp.record"].name_search(typed)]
            self.assertIn(amp.id, found, typed)

    def test_an_unsaved_record_has_no_reference_yet(self):
        new = self.env["g2p.amp.record"].new({"donor_name": "Test Fund"})
        self.assertEqual(new.display_name, "Test Fund")

    def test_a_reset_counter_skips_references_already_used(self):
        """Until 3 Dec 2026 an upgrade restarted the counter at 731."""
        Amp = self.env["g2p.amp.record"]
        first = Amp.create({"donor_name": "Test Fund A", "commitment_amount": 10})
        seq = self.env.ref("g2p_refugee_programme.seq_g2p_amp_record")
        seq.number_next = int(first.name.rsplit("-", 1)[1])  # back to `first`
        second = Amp.create({"donor_name": "Test Fund B", "commitment_amount": 10})
        self.assertNotEqual(second.name, first.name)

    def test_an_upgrade_leaves_the_counter_alone(self):
        imd = self.env["ir.model.data"].search(
            [("module", "=", "g2p_refugee_programme"), ("name", "=", "seq_g2p_amp_record")])
        self.assertTrue(imd.noupdate)

    def test_funding_is_not_shown_on_a_new_record(self):
        arch = etree.fromstring(self.env.ref(
            "g2p_refugee_programme.view_rpcms_amp_form").arch_db)
        for path in ("//field[@name='amount_allocated']",
                     "//field[@name='amount_available']",
                     "//group[@string='Where this money has gone']",
                     "//page[@name='amp_programme']"):
            node = arch.xpath(path)[0]
            self.assertEqual(node.get("invisible"), "not id", path)

    def test_the_funding_dropdown_cannot_create_a_record(self):
        arch = etree.fromstring(self.env.ref(
            "g2p_refugee_programme.view_rpcms_program_form").arch_db)
        node = arch.xpath("//field[@name='rpcms_amp_record_id']")[0]
        self.assertIn("'no_create': True", node.get("options") or "")

    # ------------------------------------------------------- link a partner
    def test_the_link_toggle_does_not_save_its_row_alone(self):
        """Odoo 17's boolean_toggle saves its record when clicked. In this
        dialog the record is an unsaved line, which then reached the server
        without its wizard_id: "a mandatory field is not set ... Wizard"."""
        arch = etree.fromstring(self.env.ref(
            "g2p_refugee_programme.view_rpcms_link_partner_wizard").arch_db)
        toggle = arch.xpath("//field[@name='selected']")[0]
        self.assertEqual(toggle.get("widget"), "boolean_toggle")
        self.assertIn("'autosave': false", toggle.get("options") or "")

    # The places: region T-WN > district T-YUM > settlement T-BDB > zones
    # T-Z1, T-Z2; and another region, T-SW. The programme targets T-BDB.
    def _setup_programme(self):
        Loc = self.env["g2p.refugee.location"]
        def loc(code, name, level, parent=None):
            return Loc.create({"code": code, "name": name, "level": level,
                               "parent_id": parent.id if parent else False})
        wn = loc("T-WN", "Test West Nile", "region")
        yum = loc("T-YUM", "Test Yumbe", "district", wn)
        bdb = loc("T-BDB", "Test Bidibidi", "settlement", yum)
        loc("T-Z1", "Test Zone 1", "zone", bdb)
        loc("T-SW", "Test South Western", "region")
        self.env.cr.execute("""insert into g2p_program_definition (program_mnemonic,
                               target_registry, is_refugee_programme, program_status,
                               enrollment_frequency, disbursement_frequency,
                               beneficiary_list, create_date, write_date)
                               values ('PRG-T-LINK', 'refugee_household', true, 'ACTIVE',
                                       'Monthly', 'Monthly', 'latest_always', now(), now())
                               returning id""")
        program = self.env["g2p.program.definition"].browse(self.env.cr.fetchone()[0])
        program.rpcms_target_location_ids = bdb
        return program

    PARTNERS = {
        "P-WN": _partner("P-WN", "Whole Region Partner", "T-WN", "region"),
        "P-Z1": _partner("P-Z1", "Zone Partner", "T-Z1", "zone"),
        "P-BDB": _partner("P-BDB", "Settlement Partner", "T-BDB", "settlement",
                          validation="PENDING"),
        "P-SW": _partner("P-SW", "Elsewhere Partner", "T-SW", "region"),
        "P-NONE": _partner("P-NONE", "Nowhere Partner"),
    }

    def _open(self, program):
        Wizard = self.env["g2p.refugee.link.partner.wizard"].with_context(
            default_program_id=program.id)
        with patch(REGISTRY_PARTNERS, return_value=self.PARTNERS):
            return Form(Wizard)

    @staticmethod
    def _rows(form):
        rows = {}
        for i in range(len(form.line_ids)):
            with form.line_ids.edit(i) as line:
                rows[line.partner_ref] = line.status
        return rows

    def _link_without_checks(self, program, ref, name):
        """A link made before the area rule existed: inserted directly, since
        create() now refuses it."""
        agency = self.env["g2p.agency"].create({"name": name, "agency_mnemonic": ref})
        code = (self.env["g2p.benefit.codes"].search(
            [("benefit_mnemonic", "=", "T-LINK-BEN")], limit=1)
            or self.env["g2p.benefit.codes"].create(
                {"benefit_mnemonic": "T-LINK-BEN", "benefit_type": "CASH_PHYSICAL"}))
        self.env.cr.execute("""insert into g2p_agency_program_benefit_codes
                               (agency_id, program_id, benefit_code_id, create_date,
                                write_date) values (%s, %s, %s, now(), now())""",
                            (agency.id, program.id, code.id))
        program.invalidate_recordset()
        return agency

    def test_overlap_is_either_area_inside_the_other(self):
        program = self._setup_programme()
        self.assertTrue(program._rpcms_area_overlaps("T-BDB"))   # the same place
        self.assertTrue(program._rpcms_area_overlaps("T-WN"))    # the target is inside it
        self.assertTrue(program._rpcms_area_overlaps("T-Z1"))    # it is inside the target
        self.assertFalse(program._rpcms_area_overlaps("T-SW"))   # elsewhere
        self.assertFalse(program._rpcms_area_overlaps(""))       # no area recorded
        self.assertFalse(program._rpcms_area_overlaps("T-NOT-SYNCED"))

    def test_the_dialog_lists_only_partners_that_can_serve_the_target_area(self):
        form = self._open(self._setup_programme())
        self.assertEqual(set(self._rows(form)), {"P-WN", "P-Z1", "P-BDB"})
        self.assertIn("2 partners not listed (Elsewhere Partner, Nowhere Partner)",
                      form.hidden_note)
        self.assertIn("Test Bidibidi", form.target_area)

    def test_an_already_linked_partner_is_listed_wherever_it_works(self):
        program = self._setup_programme()
        self._link_without_checks(program, "P-SW", "Elsewhere Partner")
        form = self._open(program)
        self.assertEqual(self._rows(form).get("P-SW"), "linked")
        self.assertIn("1 partner not listed (Nowhere Partner)", form.hidden_note)

    def test_ticked_rows_are_saved_with_the_dialog(self):
        form = self._open(self._setup_programme())
        for i in range(len(form.line_ids)):
            with form.line_ids.edit(i) as line:
                if line.partner_ref == "P-Z1":
                    line.selected = True
        wizard = form.save()
        chosen = wizard.line_ids.filtered("selected")
        self.assertEqual(chosen.mapped("partner_ref"), ["P-Z1"])
        self.assertEqual(chosen.wizard_id, wizard)
        # What action_link reads must survive the save: the client drops
        # read-only fields unless the view says force_save.
        self.assertTrue(chosen.linkable)
        self.assertEqual(chosen.name, "Zone Partner")
        self.assertEqual(
            wizard.line_ids.filtered(lambda r: r.partner_ref == "P-BDB").status,
            "not_compliant")

    def test_linking_refuses_a_partner_outside_the_target_area(self):
        """Every path in, not only the dialog."""
        program = self._setup_programme()
        agency = self.env["g2p.agency"].create({"name": "Elsewhere Partner",
                                                "agency_mnemonic": "P-SW"})
        code = self.env["g2p.benefit.codes"].create(
            {"benefit_mnemonic": "T-LINK-BEN", "benefit_type": "CASH_PHYSICAL"})
        with patch(LINK_REGISTRY_PARTNERS, return_value=self.PARTNERS), \
                self.assertRaisesRegex(UserError, "outside the programme's target area"):
            self.env["g2p.agency.program.benefit.codes"].create({
                "agency_id": agency.id, "program_id": program.id,
                "benefit_code_id": code.id})

    # ------------------------------------- who serves whom (8 Dec 2026)
    # Nobody assigns a household to a partner any more: it is served by every
    # partner linked to its programme that works in its zone.
    PROGRAM_REGISTRY_PARTNERS = ("odoo.addons.g2p_refugee_programme.models.program"
                                 ".registry_partners")
    COUNT_AT = ("odoo.addons.g2p_refugee_programme.models.agency_link"
                ".count_programme_households_at")

    def test_a_household_is_served_by_the_linked_partner_in_its_zone(self):
        program = self._setup_programme()
        self._link_without_checks(program, "P-Z1", "Zone Partner")
        self._link_without_checks(program, "P-WN", "Whole Region Partner")
        partners = {**self.PARTNERS,
                    "P-Z2": _partner("P-Z2", "Unlinked Zone Partner", "T-Z2", "zone")}
        with patch(self.PROGRAM_REGISTRY_PARTNERS, return_value=partners):
            serving = program._rpcms_serving_by_zone()
        # A partner recorded only at a region serves no zone; an unlinked one
        # serves nothing.
        self.assertEqual(serving, {"T-Z1": "Zone Partner (P-Z1)"})

    def test_two_partners_linked_in_one_zone_are_flagged_not_shared(self):
        """One partner per zone (10 Dec 2026). Two linked in one zone can only
        be links made before the rule: Served by names both AND says it is
        wrong, rather than passing it off as a shared zone."""
        program = self._setup_programme()
        self._link_without_checks(program, "P-Z1", "Zone Partner")
        self._link_without_checks(program, "P-Z1B", "Second Zone Partner")
        partners = {**self.PARTNERS,
                    "P-Z1B": _partner("P-Z1B", "Second Zone Partner", "T-Z1", "zone")}
        with patch(self.PROGRAM_REGISTRY_PARTNERS, return_value=partners):
            serving = program._rpcms_serving_by_zone()
        self.assertEqual(serving, {
            "T-Z1": "Zone Partner (P-Z1), Second Zone Partner (P-Z1B)" + CLASH_NOTE})

    # ------------------------------ one partner per zone (10 Dec 2026)
    def test_linking_refuses_a_partner_whose_zone_another_partner_works_in(self):
        """Across ALL programmes: the rival need not be linked anywhere."""
        program = self._setup_programme()
        agency = self.env["g2p.agency"].create({"name": "Zone Partner",
                                                "agency_mnemonic": "P-Z1"})
        code = self.env["g2p.benefit.codes"].create(
            {"benefit_mnemonic": "T-LINK-BEN", "benefit_type": "CASH_PHYSICAL"})
        partners = {**self.PARTNERS,
                    "P-Z1B": _partner("P-Z1B", "Second Zone Partner", "T-Z1", "zone")}
        with patch(LINK_REGISTRY_PARTNERS, return_value=partners), \
                self.assertRaisesRegex(UserError, r"also has Second Zone Partner \(P-Z1B\)"):
            self.env["g2p.agency.program.benefit.codes"].create({
                "agency_id": agency.id, "program_id": program.id,
                "benefit_code_id": code.id})

    def test_a_rejected_partner_holds_no_zone(self):
        rejected = _partner("P-Z1R", "Rejected Partner", "T-Z1", "zone",
                            validation="REJECTED")
        self.assertEqual(zone_rivals("P-Z1", {**self.PARTNERS, "P-Z1R": rejected}), [])
        self.assertEqual(zone_rivals("P-Z1", self.PARTNERS), [])
        self.assertEqual(zone_rivals("P-NONE", self.PARTNERS), [])

    def test_the_dialog_marks_a_partner_whose_zone_is_not_its_own(self):
        program = self._setup_programme()
        partners = {**self.PARTNERS,
                    "P-Z1B": _partner("P-Z1B", "Second Zone Partner", "T-Z1", "zone")}
        Wizard = self.env["g2p.refugee.link.partner.wizard"].with_context(
            default_program_id=program.id)
        with patch(REGISTRY_PARTNERS, return_value=partners):
            wizard = Form(Wizard).save()
        rows = {r.partner_ref: r for r in wizard.line_ids}
        for ref in ("P-Z1", "P-Z1B"):
            self.assertEqual(rows[ref].status, "zone_clash")
            self.assertFalse(rows[ref].linkable)
        self.assertEqual(rows["P-WN"].status, "compliant")

    def test_a_programme_with_no_partner_serves_nobody_yet(self):
        program = self._setup_programme()
        with patch(self.PROGRAM_REGISTRY_PARTNERS, return_value=self.PARTNERS):
            self.assertEqual(program._rpcms_serving_by_zone(), {})

    def test_unlinking_a_partner_that_serves_households_is_allowed(self):
        """Refused until 8 Dec 2026, when households named their partner. Now
        it changes who serves the zone, and says so."""
        program = self._setup_programme()
        self._link_without_checks(program, "P-Z1", "Zone Partner")
        link = program.rpcms_partner_link_ids
        with patch(LINK_REGISTRY_PARTNERS, return_value=self.PARTNERS), \
                patch(self.COUNT_AT, return_value=3), \
                patch.object(type(self.env["g2p.program.definition"]),
                             "rpcms_publish_to_master_data", return_value=True):
            result = link.action_rpcms_unlink()
        self.assertFalse(link.exists())
        message = result["params"]["message"]
        self.assertIn("3 households of PRG-T-LINK in its zone now have no partner", message)
