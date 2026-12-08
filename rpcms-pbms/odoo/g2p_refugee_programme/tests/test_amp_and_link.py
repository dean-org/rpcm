"""AMP records as the programme's Funding dropdown shows them, and the Link a
partner dialog.

Run: odoo --test-enable --stop-after-init -u g2p_refugee_programme
"""

from unittest.mock import patch

from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import Form, TransactionCase, tagged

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
        for path in ("//field[@name='programme_id']",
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
        code = self.env["g2p.benefit.codes"].create(
            {"benefit_mnemonic": "T-LINK-BEN", "benefit_type": "CASH_PHYSICAL"})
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
