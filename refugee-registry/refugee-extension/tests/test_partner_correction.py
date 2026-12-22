"""Correct and resubmit a rejected partner registration (22 Dec 2026).

A partner registration rejected for a wrong URSB or NGO Bureau number stays in
the submissions list as REJECTED and never reaches the register. AWE has only
approve, reject and abstain - no "send back" - so the way forward is a NEW
draft with everything the partner typed copied over, which the officer fixes
and submits. The rejected submission is left exactly as it was.

What is tested here holds no database: which fields are copied (never the
server-owned ones), which submissions may be corrected, when an open
correction is reused instead of starting another, and that a half-built draft
is deleted. The queries run live - see docs/kt/05-registry-traces.md.
"""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

pc = pytest.importorskip(
    "openg2p_registry_refugee_extension.partner_correction.service")
validation = pytest.importorskip(
    "openg2p_registry_refugee_extension.register_domain.services.intake_validation")

FORM = "refugee_ngo_partner_intake"

REJECTED = {"submission_id": "old-1", "form_id": FORM, "register_id": "reg-p",
            "draft_status": "FINAL", "approval_status": "REJECTED",
            "application_reference": "APP-OLD"}

PARTNER_ROW = {
    "organisation_name": "Hope Relief Uganda",
    "country_director": "A. Director",
    "sectors": "FOOD,WASH",
    "contact_person": "B. Contact",
    "contact_email": "contact@example.org",
    "ursb_registration_no": "80020001234",
    "ngo_bureau_permit_no": "INDR/0001",
    "geo_lowest_level_value_id": "UG-Z-001",
    "geo_code_hierarchy_json": {"hierarchy": [{"code": "UG-R"}]},
    # Server-owned: never copied.
    "functional_record_id": "PRT-001234",
    "compliance_status": "NON_COMPLIANT",
    "ursb_verified": False,
    "ursb_check_reference": "URSB-X",
    "ngo_bureau_verified": False,
    "permit_expiry_date": "2027-01-01",
    "validation_status": "PENDING",
    "mou_status": "DRAFT",
    "operating_zones": "UG-Z-001",
    # Platform columns: never copied either.
    "submission_id": "old-1",
    "internal_record_id": "rec-old",
    "application_reference": "APP-OLD",
}


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


# --------------------------------------------------------- what is copied
def test_copies_what_the_partner_typed_section_by_section():
    records = pc.correction_records(PARTNER_ROW, "rec-new")
    assert records["ngo_partner_organisation_section"] == {
        "organisation_name": "Hope Relief Uganda",
        "country_director": "A. Director",
        "sectors": "FOOD,WASH",
        "contact_person": "B. Contact",
        "contact_email": "contact@example.org",
        "internal_record_id": "rec-new",
    }
    assert records["ngo_partner_registration_section"] == {
        "ursb_registration_no": "80020001234",
        "ngo_bureau_permit_no": "INDR/0001",
        "internal_record_id": "rec-new",
    }
    assert records["ngo_partner_operating_area_section"] == {
        "geo_lowest_level_value_id": "UG-Z-001",
        "geo_code_hierarchy_json": {"hierarchy": [{"code": "UG-R"}]},
        "internal_record_id": "rec-new",
    }


def test_never_copies_a_server_owned_field():
    """The checks, the reference and the MoU are worked out again on the new
    draft. A copied NON_COMPLIANT or PRT- reference would be the old answer
    presented as the new one."""
    records = pc.correction_records(PARTNER_ROW, "rec-new")
    copied = {k for r in records.values() for k in r}
    assert not copied & set(validation.PARTNER_SERVER_OWNED)
    assert "submission_id" not in copied
    assert "application_reference" not in copied


def test_a_blank_field_is_left_out_and_an_empty_section_is_skipped():
    row = {"organisation_name": "Only a name", "contact_email": None}
    records = pc.correction_records(row, "rec-new")
    assert records == {"ngo_partner_organisation_section": {
        "organisation_name": "Only a name", "internal_record_id": "rec-new"}}


def test_no_copied_field_is_server_owned_by_construction():
    for fields in pc.SECTION_FIELDS.values():
        assert not set(fields) & set(validation.PARTNER_SERVER_OWNED)


# ------------------------------------------------- which may be corrected
def test_a_rejected_partner_registration_may_be_corrected():
    assert pc.refusal(REJECTED) is None


@pytest.mark.parametrize("change, words", [
    ({"approval_status": "PENDING"}, "rejected"),
    ({"approval_status": "APPROVED"}, "rejected"),
    ({"draft_status": "DRAFT"}, "rejected"),
    ({"form_id": "refugee_household_intake"}, "partner"),
])
def test_anything_else_is_refused_with_a_reason(change, words):
    assert words in pc.refusal({**REJECTED, **change}).lower()


def test_a_missing_submission_is_refused():
    assert "no submission" in pc.refusal(None).lower()


# ------------------------------------------------- one correction at a time
def test_an_open_correction_is_reused():
    links = [{"new_submission_id": "n1", "approval_status": "REJECTED",
              "draft_status": "FINAL", "application_reference": "A1"},
             {"new_submission_id": "n2", "approval_status": "PENDING",
              "draft_status": "DRAFT", "application_reference": "A2"}]
    assert pc.open_correction(links)["new_submission_id"] == "n2"


def test_a_rejected_or_deleted_correction_does_not_block_another():
    links = [{"new_submission_id": "n1", "approval_status": "REJECTED",
              "draft_status": "FINAL", "application_reference": "A1"}]
    assert pc.open_correction(links) is None
    assert pc.open_correction([]) is None


def test_an_approved_correction_ends_it():
    links = [{"new_submission_id": "n1", "approval_status": "APPROVED",
              "draft_status": "FINAL", "application_reference": "A1"}]
    with pytest.raises(pc.CorrectionError, match="A1"):
        pc.open_correction(links)


# ----------------------------------------------------------- the service
class FakeIntake:
    def __init__(self, fail_on=None):
        self.fail_on = fail_on
        self.saved, self.deleted, self.finalized = [], [], []

    async def create_submission(self, **kw):
        self.created = kw
        return SimpleNamespace(submission_id="new-1")

    async def save_intake_form_submission(self, **kw):
        if kw["section_id"] == self.fail_on:
            raise RuntimeError("URSB could not be reached")
        self.saved.append(kw)

    async def finalize_submission(self, *a, **kw):
        self.finalized.append(a)

    async def delete_submission(self, sid):
        self.deleted.append(sid)


SECTIONS_SQL = (Path(__file__).resolve().parent.parent / "src" /
                "openg2p_registry_refugee_extension" / "meta_data" / "register-metadata" /
                "g2p_register_sections.sql")


def _seeded_sections():
    """The partner register's section rows, as the seed writes them:
    (register_id, section_id, section_register_id, is_core, section_mnemonic, ...).
    The id is ngo_partner_organisation_section; the mnemonic is ngo_organisation
    - mixing those two up is what broke Correct and resubmit live on 22 Dec 2026."""
    import re
    return [
        {"section_id": sid, "section_mnemonic": mnemonic, "section_register_id": "reg-p"}
        for sid, mnemonic in re.findall(
            r"^\('c2a1b3d5-6e47-4f82-8b19-3d8f6e2a4b01','([^']+)','[^']+',[A-Z]+,'([^']+)'",
            SECTIONS_SQL.read_text(), re.M)
    ]


SECTIONS = _seeded_sections()


def test_section_fields_name_the_seeded_section_ids():
    by_id = {s["section_id"]: s["section_mnemonic"] for s in SECTIONS}
    assert set(pc.SECTION_FIELDS) <= set(by_id), (
        f"SECTION_FIELDS keys must be section ids; the seed has {sorted(by_id)}")


def _service(intake, links=(), submission=REJECTED, row=PARTNER_ROW):
    svc = pc.RpcmsPartnerCorrectionService.__new__(pc.RpcmsPartnerCorrectionService)
    svc.recorded = []

    async def _submission(sid):
        return submission

    async def _partner_row(sid):
        return row

    async def _corrections(sid):
        return list(links)

    async def _sections():
        return SECTIONS

    async def _reference(sid):
        return "APP-NEW"

    async def _record(rejected, new, by):
        svc.recorded.append((rejected, new, by))

    svc._submission = _submission
    svc._partner_row = _partner_row
    svc._corrections = _corrections
    svc._sections = _sections
    svc._reference = _reference
    svc._record = _record
    svc._intake = lambda: intake
    return svc


def test_correct_builds_a_draft_and_records_the_link():
    intake = FakeIntake()
    svc = _service(intake)
    result = _run(svc.correct("old-1", created_by="grace"))

    assert result == {"submission_id": "new-1", "application_reference": "APP-NEW",
                      "reused": False, "corrects": "APP-OLD"}
    assert intake.created["form_id"] == FORM
    assert intake.created["register_id"] == "reg-p"
    assert intake.created["created_by"] == "grace"
    assert [s["section_id"] for s in intake.saved] == list(pc.SECTION_FIELDS)
    # One partner: every section carries the same new internal_record_id, and
    # never the old one.
    ids = {s["section_payload"][0]["internal_record_id"] for s in intake.saved}
    assert len(ids) == 1 and "rec-old" not in ids
    # Left as a draft for the officer to fix: never finalized here.
    assert intake.finalized == []
    assert svc.recorded == [("old-1", "new-1", "grace")]


def test_correct_reuses_an_open_correction_and_builds_nothing():
    intake = FakeIntake()
    svc = _service(intake, links=[{"new_submission_id": "n2",
                                   "approval_status": "PENDING",
                                   "draft_status": "DRAFT",
                                   "application_reference": "A2"}])
    result = _run(svc.correct("old-1", created_by="grace"))
    assert result == {"submission_id": "n2", "application_reference": "A2",
                      "reused": True, "corrects": "APP-OLD"}
    assert intake.saved == [] and svc.recorded == []


def test_correct_refuses_a_submission_that_is_not_rejected():
    svc = _service(FakeIntake(), submission={**REJECTED, "approval_status": "PENDING"})
    with pytest.raises(pc.CorrectionError):
        _run(svc.correct("old-1", created_by="grace"))


def test_a_failed_section_save_deletes_the_draft_and_says_why():
    intake = FakeIntake(fail_on="ngo_partner_registration_section")
    svc = _service(intake)
    with pytest.raises(RuntimeError, match="URSB could not be reached"):
        _run(svc.correct("old-1", created_by="grace"))
    assert intake.deleted == ["new-1"]
    assert svc.recorded == []


def test_a_form_without_the_sections_is_a_lookup_error():
    svc = _service(FakeIntake())

    async def none():
        return []

    svc._sections = none
    with pytest.raises(LookupError):
        _run(svc.correct("old-1", created_by="grace"))
