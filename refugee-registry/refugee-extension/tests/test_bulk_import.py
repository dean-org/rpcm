"""The bulk import: a shape check, a column mapping, then the FORM's own rules.

These tests touch no database and no network. That is the point of the design:
a file can be judged before a row is stored and before ProGres is troubled, so
the judging has to be pure.

The group that matters most is the first: it holds the import against the
intake form's own metadata. There is no column list to drift any more - the
fields come FROM the form - so what is tested is that the derivation keeps
giving the import everything the form needs, and keeps refusing what the server
owns.
"""

import csv
import io
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT.parent / "scripts"))

contract = pytest.importorskip("openg2p_registry_refugee_extension.bulk_import.contract")
fields_mod = pytest.importorskip("openg2p_registry_refugee_extension.bulk_import.fields")

import generate_register_metadata as gen

ImportField = fields_mod.ImportField


# ====================================================== the form is the schema
def _form_sections():
    """The household intake form's sections, as the generator writes them."""
    out = []
    for tup in gen.SECTIONS:
        register, _sid, _sec_register, mnemonic, _desc, schema, *flags = tup
        if register != gen.HH or gen.VIEW_ONLY in flags:
            continue                    # view-only sections are not on the form
        out.append({"section_mnemonic": mnemonic,
                    "is_list": bool(flags and flags[0] is True),
                    "section_ui_schema": schema})
    return out


FORM_ID = "refugee_household_intake_form"


def _fields():
    """The fields as the import offers them: the form's, plus the household
    column a file needs and the form does not (fields.IMPORT_ONLY)."""
    return fields_mod.for_import(FORM_ID, fields_mod.fields_from_sections(
        _form_sections(), excluded=contract.ASSIGNED_LATER))


def test_every_field_the_form_requires_is_mappable_or_assigned_later():
    """The import must be able to fill everything the form will not submit
    without - except the two fields nobody fills at registration time."""
    mappable = {f.field_id for f in _fields()}
    for section in _form_sections():
        for widget in fields_mod._widgets(section["section_ui_schema"]):
            if widget.get("widget") == "table":
                for column in widget.get("widget-data-columns") or []:
                    if column.get("widget-required"):
                        assert column["column-key"] in mappable
                continue
            if not widget.get("widget-required") or widget.get("widget-readonly"):
                continue
            field_id = (fields_mod.GEO_FIELD if widget["widget"] == "geo-hierarchy"
                        else widget.get("widget-id"))
            if field_id is None:
                # A members-table COLUMN, which the walk also yields on its own.
                # Those are covered by the widget-data-columns branch above.
                continue
            assert field_id in mappable or field_id in contract.ASSIGNED_LATER, (
                f"{field_id} is required by the form but the import can neither "
                f"map a column to it nor leave it to be assigned later")


def test_the_import_cannot_set_a_server_owned_field():
    """ProGres outcomes, references and derived location codes are the
    server's. A mappable field for one would let a partner assert its own
    authentication - exactly what the intake hook exists to prevent."""
    from openg2p_registry_refugee_extension.register_domain.services import (
        intake_validation as iv,
    )

    mappable = {f.field_id for f in _fields()}
    assert not mappable & set(iv.HOUSEHOLD_SERVER_OWNED)


def test_readonly_widgets_are_never_mappable():
    """Read over EVERY household section, the record-only ones included: since
    8 Dec 2026 the form itself has no read-only widget left, so a form-only
    check would prove nothing."""
    every = [{"section_mnemonic": t[3], "is_list": bool(t[6:] and t[6] is True),
              "section_ui_schema": t[5]} for t in gen.SECTIONS if t[0] == gen.HH]
    readonly = {w.get("widget-id") for s in every
                for w in fields_mod._widgets(s["section_ui_schema"])
                if w.get("widget-readonly")} - {None}
    assert readonly, "no readonly widget at all; this test proves nothing"
    mappable = {f.field_id for f in fields_mod.fields_from_sections(every)}
    assert not readonly & mappable


def test_the_programme_and_partner_are_never_mappable():
    """They are not part of registering a household at all: they are assigned
    over the register afterwards, on the assignment screens."""
    assert not {f.field_id for f in _fields()} & set(contract.ASSIGNED_LATER)


def test_the_members_table_becomes_per_member_fields():
    members = {f.field_id for f in _fields() if f.is_member}
    assert {"member_name", "sex", "age", "relationship_to_head"} <= members
    assert not {f.field_id for f in _fields() if not f.is_member} & members


def test_the_geo_widget_becomes_one_location_column():
    geo = [f for f in _fields() if f.kind == "geo"]
    assert [f.field_id for f in geo] == [fields_mod.GEO_FIELD]


def test_the_vocabularies_come_from_the_form():
    by_id = {f.field_id: f for f in _fields()}
    from openg2p_registry_refugee_extension.register_domain.services import (
        domain_services as ds,
    )
    assert by_id["sex"].options == tuple(ds.SEXES)
    assert by_id["relationship_to_head"].options == tuple(ds.RELATIONSHIPS)


def test_the_id_rule_and_its_message_come_from_the_form():
    by_id = {f.field_id: f for f in _fields()}
    # Each person's own ID is a column of the form's members table...
    spec = by_id["individual_progres_id"]
    assert spec.is_member
    assert spec.pattern == gen.PROGRES_ID["pattern"]
    assert spec.pattern_message == gen.PROGRES_ID["patternMessage"]
    # ...while the household column, which only a file has, is a LABEL of the
    # officer's own since 10 Dec 2026: HH-1, HH-2, or still a member's ID.
    key = by_id["household_key"]
    assert not key.is_member and key.required
    assert key.pattern != gen.PROGRES_ID["pattern"]
    for good in ("HH-1", "hh-27", "FAMILY 12", "UGA-00600001"):
        assert re.match(key.pattern, good), good
    for bad in ("-HH", "HH#1", "HH,1", "HH  1"):
        assert not re.match(key.pattern, bad), bad


def test_the_grouping_field_is_the_household_column():
    group_by = fields_mod.group_by_field(FORM_ID, _fields())
    assert group_by == "household_key"
    assert group_by in {f.field_id for f in _fields()}


def test_the_household_no_longer_carries_a_typed_id():
    """Since 8 Dec 2026 the household's ID is issued by RPCMS and its ProGres
    ID is its head's, from the members. Neither is a column of the file."""
    ids = {f.field_id for f in _fields()}
    assert "progres_id" not in ids
    assert "functional_record_id" not in ids


def test_a_members_id_must_be_matched_but_may_be_empty():
    spec = {f.field_id: f for f in _fields()}["individual_progres_id"]
    assert spec.required and spec.skippable


# ================================================== stage 1: is it a CSV at all
HEADERS = "ref,pid,zone,expiry,name,sex,age,rel"


def _csv(*lines: str) -> bytes:
    return ("\n".join((HEADERS, *lines)) + "\n").encode()


def _row(ref="UGA-00600001", pid=None, zone="UG-SW-KYE-KYK-Z1", expiry="2027-03-31",
         name="Deng Akot", sex="MALE", age="41", rel="HEAD") -> str:
    """One person. `ref` is the household column; `pid` their own ProGres ID,
    which defaults to the household column (the head's own, as most files
    will have it)."""
    pid = ref if pid is None else pid
    return f"{ref},{pid},{zone},{expiry},{name},{sex},{age},{rel}"


MAPPING = {"household_key": "ref", "individual_progres_id": "pid",
           "location_code": "zone", "id_expiry_date": "expiry",
           "member_name": "name", "sex": "sex", "age": "age",
           "relationship_to_head": "rel"}


def test_any_columns_are_accepted():
    """The whole point: a partner's own spreadsheet needs no RPCMS names."""
    headers, rows, issues = contract.read_any_csv(
        b"Household Ref,Full Name\nUGA-00600001,Deng Akot\n")
    assert issues == []
    assert headers == ["Household Ref", "Full Name"]
    assert rows[0][0] == 2


@pytest.mark.parametrize("content, expected", [
    (b"", "empty"),
    (b"\n\n", "empty"),
    (b"a,b\n", "no data rows"),
    (b"a,a\nx,y\n", "appears more than once"),
    (b"a,,b\nx,y,z\n", "no name in the header row"),
])
def test_a_file_whose_shape_is_unusable_is_refused_whole(content, expected):
    _, rows, issues = contract.read_any_csv(content)
    assert rows == []
    assert any(expected in i.message for i in issues), [i.message for i in issues]


def test_a_file_that_is_not_text_is_refused_kindly():
    _, rows, issues = contract.read_any_csv(b"\xff\xfe\x00\x01binary")
    assert rows == []
    assert "not UTF-8" in issues[0].message


def test_a_blank_line_in_the_middle_does_not_shift_the_line_numbers():
    content = (HEADERS + "\n" + _row() + "\n\n"
               + _row(ref="UGA-00600002", name="Okello Lado") + "\n").encode()
    _, rows, issues = contract.read_any_csv(content)
    assert issues == []
    assert [line for line, _ in rows] == [2, 4]


# ===================================================== stage 2: the mapping
def test_a_mapping_is_suggested_from_names_and_labels():
    specs = _fields()
    suggestion = contract.suggest_mapping(
        ["individual_progres_id", "Settlement location", "AGE", "relationship-to-head"],
        specs)
    assert suggestion["individual_progres_id"] == "individual_progres_id"  # by name
    assert suggestion["location_code"] == "Settlement location"   # by label
    assert suggestion["age"] == "AGE"                        # case-insensitive
    assert suggestion["relationship_to_head"] == "relationship-to-head"
    assert suggestion["member_name"] is None                 # nothing matched: not guessed


@pytest.mark.parametrize("headers", [
    # Headers as partners' own systems export them. The first set is the one
    # the 25 Nov 2026 UI audit used: the old matcher found only "Age" in it.
    # The household column was added to each on 8 Dec 2026.
    ["Household ID", "ProGres No", "Expiry", "Location", "Full name", "Gender", "Age",
     "Relation"],
    ["HH ID", "UNHCR ID", "Zone", "Name of member", "M/F", "Age (years)",
     "Relationship with head"],
    ["Family No", "Refugee No.", "Settlement", "Beneficiary name", "Sex", "Years",
     "Role"],
])
def test_a_partners_own_headers_are_matched_without_help(headers):
    suggestion = contract.suggest_mapping(headers, _fields())
    assert all(suggestion.values()), suggestion
    assert len(set(suggestion.values())) == len(suggestion)   # one column, one field


def test_an_unrelated_column_is_left_alone():
    """A wrong suggestion is worse than none: the officer would have to spot it."""
    suggestion = contract.suggest_mapping(["Phone", "Remarks", "Date of visit"], _fields())
    assert set(suggestion.values()) == {None}


def test_one_column_is_never_suggested_for_two_fields():
    specs = _fields()
    suggestion = contract.suggest_mapping(["id"], specs)
    assert sum(1 for v in suggestion.values() if v == "id") <= 1


def test_a_mapping_missing_a_required_field_is_refused():
    specs = _fields()
    mapping = dict(MAPPING, member_name=None)
    messages = " ".join(i.message for i in
                        contract.check_mapping(mapping, HEADERS.split(","), specs))
    assert "Name" in messages and "required" in messages


def test_one_column_may_not_fill_two_fields():
    specs = _fields()
    mapping = dict(MAPPING, age="name")
    messages = " ".join(i.message for i in
                        contract.check_mapping(mapping, HEADERS.split(","), specs))
    assert "mapped to two fields" in messages


def test_a_column_that_is_not_in_the_file_is_refused():
    specs = _fields()
    mapping = dict(MAPPING, age="nope")
    messages = " ".join(i.message for i in
                        contract.check_mapping(mapping, HEADERS.split(","), specs))
    assert "not in the file" in messages


# ================================================ stage 3: the form's own rules
def _issues(content: bytes, mapping=None):
    specs = _fields()
    _, rows, file_issues = contract.read_any_csv(content)
    if file_issues:
        return file_issues, []
    drafts, orphans = contract.group_records(rows, mapping or MAPPING, specs,
                                             "household_key")
    return [i for d in drafts for i in d.issues] + orphans, drafts


def _messages(content: bytes, mapping=None) -> str:
    return " | ".join(i.message for i in _issues(content, mapping)[0])


def test_a_good_file_raises_nothing():
    issues, drafts = _issues(_csv(_row()))
    assert issues == []
    assert [d.key for d in drafts] == ["UGA-00600001"]


@pytest.mark.parametrize("cell, expected", [
    ({"ref": "UGA-6"}, "UGA- and eight digits"),       # the form's own message
    ({"sex": "M"}, "is not one of the values"),
    ({"age": "abc"}, "not a whole number"),
    ({"age": "200"}, "not possible"),
    ({"name": "Deng 2 Akot"}, "does not look like a name"),
    ({"rel": "BOSS"}, "is not one of the values"),
    # ({"expiry": "31/03/2027"}, "not a date"),  - the ID expiry date is paused
    # (25 Nov 2026) and the household form has no other date field. Restore
    # this case with the field.
    ({"name": ""}, "is empty, and the form requires it"),
])
def test_a_bad_cell_is_named_with_its_own_column(cell, expected):
    issues, _ = _issues(_csv(_row(**cell)))
    assert any(expected in i.message for i in issues), [i.message for i in issues]
    # The column named is the FILE's, which is what the officer has to fix.
    assert all(i.column in HEADERS.split(",") for i in issues if i.column)


def test_codes_are_case_insensitive_but_names_are_not_mangled():
    issues, drafts = _issues(_csv(_row(sex="male", rel="head")))
    assert issues == []
    assert drafts[0].members[0]["sex"] == "MALE"
    assert drafts[0].members[0]["member_name"] == "Deng Akot"


def test_an_optional_field_may_be_empty():
    issues, _ = _issues(_csv(_row(expiry="")))
    assert issues == []


def test_the_id_expiry_date_is_not_part_of_the_import():
    """Paused with the ID renewal flow (25 Nov 2026). The import reads its
    fields from the form, so taking the widget off the form takes it off the
    mapping screen and the template too - nothing else has to remember."""
    specs = _fields()
    assert "id_expiry_date" not in [f.field_id for f in specs]
    assert "id_expiry_date" not in contract.template_csv(specs).splitlines()[0]
    # a file that still carries the column is not refused; it is just not read
    issues, drafts = _issues(_csv(_row(expiry="2027-03-31")))
    assert issues == []
    assert "id_expiry_date" not in drafts[0].values


# ===================================================== grouping into records
def _family(ref="UGA-00600001", spouse="UGA-00600003", **overrides):
    return (_row(ref=ref),
            _row(ref=ref, pid=spouse, name="Ayak Deng", sex="FEMALE", age="38",
                 rel="SPOUSE", **overrides))


def test_lines_sharing_a_key_are_one_record():
    issues, drafts = _issues(_csv(*_family()))
    assert issues == []
    assert len(drafts) == 1
    assert len(drafts[0].members) == 2
    assert drafts[0].first_line == 2


def test_a_record_may_not_disagree_with_itself():
    messages = _messages(_csv(*_family(zone="UG-SW-KYE-KYK-Z9")))
    assert "UG-SW-KYE-KYK-Z1' on line 2 but 'UG-SW-KYE-KYK-Z9" in messages


def test_a_record_needs_exactly_one_head():
    two = _csv(_row(), _row(pid="UGA-00600003", name="Ayak Deng", sex="FEMALE",
                            age="38"))
    assert "2 lines are marked HEAD (2, 3)" in _messages(two)
    assert "None of its lines is marked HEAD" in _messages(_csv(_row(rel="SPOUSE")))


def test_the_same_person_twice_is_refused():
    assert "is listed twice" in _messages(_csv(_row(), _row()))


def test_a_line_with_no_key_belongs_to_no_record():
    issues, drafts = _issues(_csv(_row(ref="", pid="UGA-00600001")))
    assert drafts == []
    assert any("is empty, and the form requires it" in i.message for i in issues)


# ============================== every person's own ID, and the household column
def test_the_household_column_may_name_any_member():
    """Not only the head: any one person's ID, the same on each line."""
    issues, drafts = _issues(_csv(*(
        _row(ref="UGA-00600003", pid="UGA-00600001"),
        _row(ref="UGA-00600003", pid="UGA-00600003", name="Ayak Deng", sex="FEMALE",
             age="38", rel="SPOUSE"))))
    assert issues == []
    assert [d.key for d in drafts] == ["UGA-00600003"]
    assert [m["individual_progres_id"] for m in drafts[0].members] == [
        "UGA-00600001", "UGA-00600003"]


def test_the_household_column_may_be_a_label_of_the_officers_own():
    """10 Dec 2026: HH-1, HH-2 - nobody's ID - and each household still gets
    its own people and its own lines."""
    issues, drafts = _issues(_csv(
        _row(ref="HH-1", pid="UGA-00600001"),
        _row(ref="HH-1", pid="UGA-00600003", name="Ayak Deng", sex="FEMALE",
             age="38", rel="SPOUSE"),
        _row(ref="HH-2", pid="UGA-00600002", name="Okello Lado", age="33")))
    assert issues == []
    assert [d.key for d in drafts] == ["HH-1", "HH-2"]
    assert [len(d.members) for d in drafts] == [2, 1]


def test_a_label_that_names_nobody_is_not_an_error_any_more():
    """Until 10 Dec 2026 the column had to be one of the household's own IDs."""
    messages = _messages(_csv(_row(ref="UGA-00600009", pid="UGA-00600001")))
    assert "no one in that household" not in messages
    assert messages == ""


def test_the_label_is_matched_without_regard_to_case_or_spacing():
    """Typed by hand: hh-1 and HH-1 are one household, not two."""
    issues, drafts = _issues(_csv(
        _row(ref="hh-1", pid="UGA-00600001"),
        _row(ref="HH-1", pid="UGA-00600003", name="Ayak Deng", sex="FEMALE",
             age="38", rel="SPOUSE")))
    assert issues == []
    assert [d.key for d in drafts] == ["HH-1"]
    assert len(drafts[0].members) == 2


def test_a_label_with_odd_characters_is_refused_in_words():
    messages = _messages(_csv(_row(ref="HH#1", pid="UGA-00600001")))
    assert "for example HH-1, HH-2" in messages


def test_the_template_shows_labels_not_ids_in_the_household_column():
    rows = list(csv.reader(io.StringIO(contract.template_csv(_fields()))))
    column = rows[0].index("household_key")
    assert [r[column] for r in rows[1:]] == ["HH-1", "HH-1", "HH-1", "HH-2"]


def test_a_person_without_an_id_is_left_out_not_refused():
    """The household goes ahead; that person is not registered, and says why."""
    issues, drafts = _issues(_csv(*_family(spouse="")))
    assert issues == []
    head, spouse = drafts[0].members
    assert contract.skipped(head) is None
    assert "No ProGres ID" in contract.skipped(spouse)


def test_a_household_whose_head_has_no_id_is_refused():
    lines = (_row(ref="UGA-00600003", pid=""),
             _row(ref="UGA-00600003", pid="UGA-00600003", name="Ayak Deng",
                  sex="FEMALE", age="38", rel="SPOUSE"))
    messages = _messages(_csv(*lines))
    assert "The head of household UGA-00600003, Deng Akot, has no ProGres ID" in messages


def test_one_id_twice_in_a_household_is_refused():
    messages = _messages(_csv(*_family(spouse="UGA-00600001")))
    assert "UGA-00600001 is on line 2 and line 3" in messages


def test_one_person_in_two_households_is_refused():
    lines = (*_family(),
             _row(ref="UGA-00600002", pid="UGA-00600002", name="Okello Lado"),
             _row(ref="UGA-00600002", pid="UGA-00600003", name="Ayak Deng",
                  sex="FEMALE", age="38", rel="SPOUSE"))
    issues, drafts = _issues(_csv(*lines))
    assert all(not d.valid for d in drafts)
    assert "UGA-00600003 appears in more than one household" in issues[0].message


def test_a_bad_individual_id_is_named_with_its_own_column():
    issues, _ = _issues(_csv(*_family(spouse="UGA-3")))
    bad = [i for i in issues if "UGA- and eight digits" in i.message]
    assert bad and bad[0].column == "pid"


# ============================================================== the template
def test_the_template_is_built_from_the_form():
    specs = _fields()
    header = contract.template_csv(specs).splitlines()[0].split(",")
    assert header == [f.field_id for f in specs]


def test_the_template_maps_onto_itself_exactly():
    """A file whose headers are the field names needs no thought from anyone."""
    specs = _fields()
    headers, rows, issues = contract.read_any_csv(contract.template_csv(specs).encode())
    assert issues == []
    suggestion = contract.suggest_mapping(headers, specs)
    assert contract.check_mapping(suggestion, headers, specs) == []
    drafts, orphans = contract.group_records(rows, suggestion, specs, "household_key")
    assert orphans == []
    assert [i.message for d in drafts for i in d.issues] == []
    assert [len(d.members) for d in drafts] == [3, 1]


# ================================ what the batch says to do next, and the token
# `_as_summary` and `_next_step` are static and read only the batch row, so the
# wording an officer is steered by can be tested without a database.
import asyncio

service_module = pytest.importorskip(
    "openg2p_registry_refugee_extension.bulk_import.service")
from openg2p_registry_refugee_extension.bulk_import.models import BatchState


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _batch(**kw):
    import types
    base = {
        "batch_id": "b1", "file_name": "partner.csv", "uploaded_by": "staff",
        "uploaded_at": None, "state": BatchState.STAGED, "headers": ["a", "b"],
        "column_mapping": {"progres_id": "a"}, "mapped_columns_at": "2026-11-24",
        "file_errors": None, "lines_total": 4,
        "households_total": 2, "households_invalid": 0, "auth_yes": 0, "auth_no": 0,
        "auth_unavailable": 0, "submitted": 0, "submit_failed": 0}
    base.update(kw)
    return types.SimpleNamespace(**base)


def _next_step(awaiting_approval: int = 0, approved: int = 0, **kw) -> str:
    batch = _batch(**kw)
    waiting = (batch.households_total - batch.households_invalid - batch.auth_yes
               - batch.auth_no - batch.auth_unavailable)
    return service_module.RpcmsBulkImportService._next_step(
        batch, max(waiting, 0), awaiting_approval, approved)


def test_an_unmatched_file_is_sent_to_the_mapping_first():
    step = _next_step(state=BatchState.UNMAPPED, mapped_columns_at=None,
                      households_total=0)
    assert "Match this file's columns" in step


def test_a_matched_file_goes_straight_to_progres():
    """No programme step in between any more: matched columns, then ProGres."""
    step = _next_step()
    assert "ready for ProGres v4" in step
    assert "programme" not in step.lower()


def test_the_import_never_asks_for_a_programme_again():
    """The whole point of the change: an upload is never asked to choose one."""
    for kw in ({}, {"households_invalid": 1}, {"auth_yes": 2, "submitted": 2,
                                               "households_total": 2}):
        assert "Choose the programme" not in _next_step(**kw)


def test_a_submitted_batch_points_at_the_assignment_screens():
    step = _next_step(households_total=2, auth_yes=2, submitted=2)
    assert "waiting for approval" in step
    assert "assign them to a partner" in step


# ------------------------------------------- the approval gate, on this screen
# A submitted household is NOT in the register until it is approved, which is
# why the assignment screens could show nothing after an import. The step now
# names the button that does it, on the screen the officer is already on.
def test_a_submitted_batch_is_sent_to_approval_not_to_assignment():
    step = _next_step(households_total=5, auth_yes=5, submitted=5,
                      awaiting_approval=5)
    assert "Approve and register" in step
    assert "5 households submitted" in step
    # It must not send an officer to the assignment screens yet: there is
    # nothing there to find.
    assert "assign them to a partner" not in step


def test_one_household_waiting_is_said_in_the_singular():
    step = _next_step(households_total=1, auth_yes=1, submitted=1,
                      awaiting_approval=1)
    assert "1 household submitted" in step


def test_only_once_approved_does_it_point_at_the_assignment_screens():
    step = _next_step(households_total=5, auth_yes=5, submitted=5,
                      awaiting_approval=0, approved=5)
    assert "approved and in the register" in step
    assert "Assign them to a partner" in step


def test_a_partly_approved_batch_still_asks_for_the_rest():
    step = _next_step(households_total=5, auth_yes=5, submitted=5,
                      awaiting_approval=2, approved=3)
    assert "2 households submitted and waiting for approval" in step
    assert "Approve and register" in step


def test_a_failed_submission_is_fixed_before_approving():
    """One household that could not be submitted keeps the batch on the submit
    step. Approval is not offered while something is still unsent: approving
    four of five would read as finishing the file."""
    step = _next_step(households_total=5, auth_yes=5, submitted=4,
                      submit_failed=1, awaiting_approval=4)
    assert "could not be registered" in step
    assert "Approve and register" not in step


def test_a_batch_with_nothing_left_to_do_says_what_went_wrong():
    step = _next_step(households_invalid=2)
    assert "failed the checks" in step


def test_no_answer_from_progres_is_never_reported_as_a_refusal():
    step = _next_step(auth_unavailable=2, households_total=2)
    assert "no verdict, only no answer" in step


def test_the_summary_carries_the_mapping_so_a_screen_can_show_it():
    summary = service_module.RpcmsBulkImportService._as_summary(_batch())
    assert summary["columns_matched"] is True
    assert summary["column_mapping"] == {"progres_id": "a"}
    assert summary["awaiting_progres"] == 2
    # The programme is no longer the import's business, so it is not reported.
    assert "programme_code" not in summary


# Finalizing a submission starts its AWE approval request, and AWE takes the
# CALLER's staff token with no service-token fallback on that path. A bulk
# import that does not carry the token through gets AWE_BEARER_TOKEN_REQUIRED
# on every household - and if AWE happens to be disabled in that process,
# something worse: a submission that looks submitted with nothing able to
# approve it. These hold the token to its route.
class _Created:
    def __init__(self, submission_id):
        self.submission_id = submission_id


class _RecordingIntake:
    """Stands in for the platform's intake service and remembers the calls."""

    def __init__(self):
        self.finalized: list[dict] = []
        self.sections: list[str] = []
        self.payloads: dict[str, list] = {}
        self.deleted: list[str] = []

    async def create_submission(self, **kw):
        return _Created("sub-1")

    async def save_intake_form_submission(self, **kw):
        self.sections.append(kw["section_id"])
        self.payloads[kw["section_id"]] = kw["section_payload"]

    async def finalize_submission(self, submission_id, **kw):
        self.finalized.append({"submission_id": submission_id, **kw})

    async def delete_submission(self, submission_id):
        self.deleted.append(submission_id)


def _submit_one_with(**kw):
    service = service_module.RpcmsBulkImportService.__new__(
        service_module.RpcmsBulkImportService)
    intake = _RecordingIntake()
    # No programme and no partner: the import does not carry them any more.
    values = {"progres_id": "UGA-00600006", "id_expiry_date": None,
              "location_code": "UG-SW-KYE-KYK-Z1", "geo_hierarchy": None}
    members = [{"member_name": "Deng Akot", "sex": "MALE", "age": "41",
                "relationship_to_head": "HEAD", "individual_progres_id": "UGA-00600006"}]
    sections = {m: {"section_id": f"sec-{m}", "section_register_id": "reg-hh"}
                for m in (*service_module.HOUSEHOLD_SECTIONS,
                          service_module.MEMBER_SECTION)}
    async def no_reference(_sid):
        return None   # read from the database in real life

    service._issued_reference = no_reference
    _run(service._submit_one(
        intake, values, members, {"RefugeeHousehold": "reg-hh"}, sections,
        "staff", **kw))
    return intake


def test_the_staff_token_reaches_finalize_submission():
    """THE bug this test exists for: without it, AWE_BEARER_TOKEN_REQUIRED."""
    intake = _submit_one_with(bearer_token="tok-123", requester_sub="user-9")
    assert len(intake.finalized) == 1
    assert intake.finalized[0]["bearer_token"] == "tok-123"
    assert intake.finalized[0]["requester_sub"] == "user-9"
    assert intake.deleted == []


def test_every_section_is_saved_before_finalizing():
    intake = _submit_one_with(bearer_token="tok-123")
    assert len(intake.sections) == len(service_module.HOUSEHOLD_SECTIONS) + 1
    assert intake.finalized


def test_the_programme_section_is_never_submitted():
    """A household goes into the register with no partner and no programme.
    Saving an empty programme section would be a half-made decision; saving a
    filled one would mean the import had chosen, which is the whole thing this
    change removed."""
    assert "hh_programme" not in service_module.HOUSEHOLD_SECTIONS
    intake = _submit_one_with(bearer_token="tok-123")
    assert "sec-hh_programme" not in intake.sections
    assert set(intake.sections) == {"sec-hh_location", "sec-hh_members"}


def test_no_household_id_is_typed_in_and_each_member_carries_their_own():
    """Since 8 Dec 2026: the household's ID is issued by the intake hook, and
    each member's own ProGres ID goes in with them."""
    intake = _submit_one_with(bearer_token="tok-123")
    assert "sec-hh_identity" not in intake.sections
    (household,) = intake.payloads["sec-hh_location"]
    assert "progres_id" not in household and "functional_record_id" not in household
    (member,) = intake.payloads["sec-hh_members"]
    assert member["individual_progres_id"] == "UGA-00600006"


# ------------------------------------------- what the people's answers add up to
def _settled(*people):
    import types
    household = types.SimpleNamespace(progres_attempts=0, members_included=0,
                                      progres_outcome=None, progres_reference=None,
                                      progres_at=None, state=None)
    members = [types.SimpleNamespace(individual_progres_id=pid,
                                     relationship_to_head=rel,
                                     progres_outcome=outcome,
                                     progres_reference=f"ref-{pid}", progres_at=None,
                                     included=(outcome != "NO" and pid is not None))
               for pid, rel, outcome in people]
    service_module.RpcmsBulkImportService._settle(household, members)
    return household


def test_everyone_authenticated_is_an_authenticated_household():
    h = _settled(("UGA-1", "HEAD", "YES"), ("UGA-2", "CHILD", "YES"))
    assert h.state == "AUTHENTICATED"
    assert (h.progres_outcome, h.progres_reference) == ("YES", "ref-UGA-1")
    assert h.members_included == 2


def test_a_member_refused_by_progres_is_left_out_and_the_household_goes_ahead():
    h = _settled(("UGA-1", "HEAD", "YES"), ("UGA-2", "CHILD", "NO"))
    assert h.state == "AUTHENTICATED"
    assert h.members_included == 1


def test_a_head_refused_by_progres_refuses_the_household():
    h = _settled(("UGA-1", "HEAD", "NO"), ("UGA-2", "CHILD", "YES"))
    assert h.state == "NOT_AUTHENTICATED"


def test_anyone_unanswered_keeps_the_household_waiting():
    """Registering it without them would drop a person for want of a signal."""
    h = _settled(("UGA-1", "HEAD", "YES"), ("UGA-2", "CHILD", "UNAVAILABLE"))
    assert h.state == "PROGRES_UNAVAILABLE"


def test_a_person_with_no_id_is_never_asked_and_never_waited_for():
    h = _settled(("UGA-1", "HEAD", "YES"), (None, "CHILD", None))
    assert h.state == "AUTHENTICATED"
    assert h.members_included == 1


def test_a_given_token_is_never_replaced():
    """_awe_bearer must prefer the caller's own token: AWE records who asked,
    so quietly substituting a service token would misattribute an approval."""
    service = service_module.RpcmsBulkImportService.__new__(
        service_module.RpcmsBulkImportService)
    assert _run(service._awe_bearer("  tok-abc  ")) == "tok-abc"


# ------------------------------------------- the address must be a zone
# 8 Dec 2026: the partners serving a household are the ones working in its
# zone, so a file line must give the full address, down to the 4th level.
# Checked when the file is read, so the upload screen shows it at once.
def _reference_check(monkeypatch, location):
    import asyncio

    svc = pytest.importorskip("openg2p_registry_refugee_extension.bulk_import.service")
    known = {
        "UG-WN-YUM-BDB-Z1": {"code": "UG-WN-YUM-BDB-Z1", "level": "zone",
                             "complete_name": "West Nile › Yumbe › Bidibidi › Zone 1"},
        "UG-WN-YUM-BDB": {"code": "UG-WN-YUM-BDB", "level": "settlement",
                          "complete_name": "West Nile › Yumbe › Bidibidi"},
    }

    async def registry(_sql, _params):
        return []

    async def pbms(_sql, codes):
        return [known[c] for c in codes if c in known]

    monkeypatch.setattr(svc, "_registry_rows", registry)
    monkeypatch.setattr(svc, "_pbms_rows", pbms)
    draft = contract.RecordDraft(
        key="UGA-00600001", first_line=2, values={"location_code": location},
        members=[{"line": 2, "individual_progres_id": "UGA-00600001"}])
    service = svc.RpcmsBulkImportService.__new__(svc.RpcmsBulkImportService)
    asyncio.new_event_loop().run_until_complete(
        service._reference_checks([draft], "household_key"))
    return [i.message for i in draft.issues]


def test_a_zone_code_is_a_full_address(monkeypatch):
    assert _reference_check(monkeypatch, "UG-WN-YUM-BDB-Z1") == []


def test_a_settlement_code_is_refused_and_says_what_to_give(monkeypatch):
    (message,) = _reference_check(monkeypatch, "UG-WN-YUM-BDB")
    assert "is a settlement (West Nile › Yumbe › Bidibidi), not a full address" in message
    assert "region › district › settlement › zone" in message


def test_an_unknown_code_is_refused(monkeypatch):
    (message,) = _reference_check(monkeypatch, "UG-NOWHERE")
    assert "not a location RPCMS knows" in message


def test_an_empty_address_is_refused_with_what_to_give():
    """The location widget is required, and its help text is the instruction."""
    spec = next(f for f in _fields() if f.field_id == "location_code")
    issues = contract.check_values({"location_code": ""}, 4, {"location_code": "zone"}, [spec])
    assert len(issues) == 1
    assert "the form requires it" in issues[0].message
    assert "down to the zone" in issues[0].message
