"""The NGO intake form fixes: read-only fields really are read-only, MoU fields
lock once SIGNED, location is a cascading Master Data dropdown, and whatever a
client posts for a server-owned field is ignored."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT.parent / "scripts"))

from openg2p_registry_refugee_extension.register_domain.services import (  # noqa: E402
    domain_services,
    intake_validation as iv,
)

import generate_register_metadata as gen  # noqa: E402


def _section(sid):
    # PAUSED sections are looked up too: they are kept in full so they can come
    # back, and their rules must still be right when they do.
    return next(t[5] for t in [*gen.SECTIONS, *gen.PAUSED_SECTIONS] if t[1] == sid)


def _widgets(schema):
    for panel in schema["panels"]:
        for inner in panel["panels"]:
            yield from inner["widgets"]


def test_section_editable_is_left_out():
    """true: the UI ignores widget-readonly (the Registration & Permit bug).
    false: the server refuses every change request ("section is not editable").
    Absent: read-only fields stay read-only AND records can be edited."""
    for t in gen.SECTIONS:
        if t[2] == gen.SCORE:
            assert t[5]["section-editable"] is False
            continue
        assert "section-editable" not in t[5], t[5]["section-id"]


@pytest.mark.parametrize("wid", [
    "permit_expiry_date", "compliance_status", "ursb_verified", "ursb_check_reference",
    "ngo_bureau_verified", "ngo_bureau_check_reference", "validation_status",
])
def test_registration_evidence_is_readonly(wid):
    w = {x["widget-id"]: x for x in _widgets(_section("ngo_partner_registration_section"))}
    assert w[wid].get("widget-readonly") is True


def test_registration_numbers_stay_editable_and_required():
    w = {x["widget-id"]: x for x in _widgets(_section("ngo_partner_registration_section"))}
    for wid in ("ursb_registration_no", "ngo_bureau_permit_no"):
        assert not w[wid].get("widget-readonly")
        assert w[wid].get("widget-required") is True


def test_mou_status_is_set_only_by_signing_and_fields_lock_when_signed():
    w = {x["widget-id"]: x for x in _widgets(_section("ngo_partner_mou_section"))}
    assert w["mou_status"]["widget-readonly"] is True
    for wid in ("mou_reference", "mou_valid_from", "mou_valid_to", "mou_budget_ugx"):
        actions = w[wid]["widget-data-options"]["actions"]
        assert {"action": "disable",
                "condition": {"field": "mou_status", "operator": "equals", "value": "SIGNED"}} in actions


@pytest.mark.parametrize("sid", ["ngo_partner_operating_area_section",
                                 "refugee_household_location_section"])
def test_location_is_the_cascading_master_data_widget(sid):
    geo = [x for x in _widgets(_section(sid)) if x["widget"] == "geo-hierarchy"]
    assert len(geo) == 1
    src = geo[0]["widget-data-source"]
    assert src["service"] == "master-data"
    assert src["levelsEndpoint"] == "get-all-g2p-geo-levels"
    assert src["valuesEndpoint"] == "geo-level-values"
    assert geo[0]["widget-data-path"]["value"].endswith(".geo_lowest_level_value_id")
    assert geo[0]["widget-data-path"]["hierarchy"].endswith(".geo_code_hierarchy_json")


def test_generated_sql_matches_the_generator():
    """The committed SQL is regenerated, not hand-edited."""
    sql = (ROOT / "src/openg2p_registry_refugee_extension/meta_data/register-metadata/"
           "g2p_register_sections.sql").read_text()
    assert sql.count('"section-editable": false') == 1
    assert '"widget": "scores-display"' in sql
    assert '"widget": "geo-hierarchy"' in sql


def test_server_owned_partner_fields_are_stripped():
    rec = {"organisation_name": "X", "compliance_status": "COMPLIANT",
           "validation_status": "VALIDATED", "mou_status": "SIGNED", "mou_signed_by": "me",
           "ursb_verified": True, "permit_expiry_date": "2099-01-01"}
    dropped = iv._strip(rec, iv.PARTNER_SERVER_OWNED)
    assert set(dropped) == {"compliance_status", "validation_status", "mou_status",
                            "mou_signed_by", "ursb_verified", "permit_expiry_date"}
    assert rec == {"organisation_name": "X"}


def test_partner_location_codes_are_derived_from_the_picked_hierarchy():
    rec = {"geo_code_hierarchy_json": json.dumps({"hierarchy": [
        {"level_mnemonic": "region", "level_value_id": "UG-WN"},
        {"level_mnemonic": "district", "level_value_id": "UG-WN-ADJ"}]})}
    iv._derive_location(rec, iv.PARTNER_GEO_COLUMNS)
    assert rec["operating_region"] == "UG-WN"
    assert rec["operating_districts"] == "UG-WN-ADJ"
    assert rec["operating_settlements"] is None


@pytest.mark.parametrize("record, ok", [
    ({"household_size": 5, "number_of_children": 3, "number_of_female_members": 2,
      "number_of_male_members": 3}, True),
    ({"household_size": 5}, True),
    ({"household_size": 3, "number_of_children": 7}, False),
    ({"household_size": 5, "number_of_female_members": 2, "number_of_male_members": 2}, False),
    ({"household_size": 0}, False),
])
def test_household_composition_must_add_up(record, ok):
    check = iv.G2PRefugeeIntakeFormDataService._check_composition
    if ok:
        check(dict(record))
    else:
        with pytest.raises(Exception, match="does not add up"):
            check(dict(record))


def test_register_tab_labels_are_valid_translation_keys():
    """G2PRegisterUITab.validate_tab_label: ^[a-z][a-z0-9_]*$, else SYS-ERR-001 on Edit."""
    import re

    for _register, _tab_id, label in gen.TABS:
        assert re.fullmatch(r"[a-z][a-z0-9_]*", label), label


def test_every_section_lays_out_in_columns_that_line_up():
    """A section with ONE panel puts its inputs at mid-width while the geo
    widget puts its own at a quarter and three quarters - which is why
    Programme used to sit far right of Region. Every section is now either two
    equal columns, or one column holding a widget that needs the full width."""
    full_width = {"geo-hierarchy", "table", "scores-display"}
    for t in gen.SECTIONS:
        panels = t[5]["panels"][0]["panels"]
        widgets = list(_widgets(t[5]))
        if len(panels) == 1:
            assert any(x["widget"] in full_width for x in widgets), \
                f"{t[5]['section-id']}: one column but nothing needing full width"
        else:
            assert len(panels) == 2, f"{t[5]['section-id']}: {len(panels)} columns"
            assert not any(x["widget"] in full_width for x in widgets), \
                f"{t[5]['section-id']}: a full-width widget inside a column"


def test_person_name_fields_reject_digits():
    """The browser check and the server check must agree."""
    import re as _re

    from openg2p_registry_refugee_extension.register_domain.services import (
        domain_services as ds,
    )

    ui = _re.compile(gen.PERSON_NAME["pattern"])
    for good in ("Akot Garang", "O'Brien Lado", "Abdul-Rahman Musa", "Mary Poni"):
        assert ui.match(good) and ds.NAME_RE.match(good), good
    for bad in ("Deng 2", "D3ng", "A", "", "123"):
        assert not ui.match(bad) and not ds.NAME_RE.match(bad), bad


def test_household_form_has_programme_partner_and_members():
    prog = {x["widget-id"]: x for x in _widgets(_section("refugee_household_programme_section"))}
    # Several programmes, listed (8 Dec 2026); the enrolments table is the authority.
    assert prog["programmes"]["widget"] == "text"
    assert "programme_code" not in prog
    assert prog["registered_by_partner"]["widget-data-source"]["params"]["attribute_id"] == "RPCMS_PARTNER"
    members = next(t for t in gen.SECTIONS if t[1] == "refugee_household_members_section")
    assert members[2] == gen.MEMBER and members[6] is True          # child register, list section
    table = list(_widgets(members[5]))[0]
    assert table["widget"] == "table"
    assert {c["column-key"] for c in table["widget-data-columns"]} == {
        "member_name", "individual_progres_id", "sex", "age", "relationship_to_head"}


def test_composition_is_calculated_not_typed():
    assert {"number_of_elderly_members", "number_of_adult_members"} <= {
        x["widget-id"] for x in _widgets(_section("refugee_household_composition_section"))}
    for wid, w in {x["widget-id"]: x for x in
                   _widgets(_section("refugee_household_composition_section"))}.items():
        assert w.get("widget-readonly") is True, wid


def test_the_mou_is_paused_not_deleted():
    """25 Nov 2026: RPCMS cannot hold a signed MoU, so the section is out of
    the flow. It must be gone from every form and record - and still be in the
    code, intact, for when it returns."""
    live = {t[1] for t in gen.SECTIONS}
    assert "ngo_partner_mou_section" not in live
    assert "ngo_partner_mou_section" in {t[1] for t in gen.PAUSED_SECTIONS}
    # retired, so the seed DELETES it from the forms and the record tabs
    assert "ngo_partner_mou_section" in gen.RETIRED_SECTIONS
    sql = (ROOT / "src/openg2p_registry_refugee_extension/meta_data/register-metadata"
           / "g2p_register_sections.sql").read_text()
    assert "DELETE FROM \"public\".\"g2p_register_ui_tab_sections\"" in sql
    assert "'ngo_partner_mou_section'" in sql.split("INSERT", 1)[0]
    assert "mou_sign_requested" not in sql.split("INSERT", 1)[1]


def test_the_id_expiry_date_is_on_no_form_and_in_no_list():
    """25 Nov 2026: paused with the ID renewal flow. The column stays."""
    for t in gen.SECTIONS:
        assert "id_expiry_date" not in json.dumps(t[5]), t[1]
    for results, filters in gen.SEARCH.values():
        assert "id_expiry_date" not in [r[0] for r in results]
        assert "id_expiry_date" not in [f[0] for f in filters]


def test_the_household_programme_is_shown_on_the_record_but_set_nowhere_on_it():
    """The Assign households screen is the one place a programme is set. The
    record still says which programmes a household is in, read-only."""
    assert "refugee_household_programme_section" in _view_only()
    for wid in ("programmes", "registered_by_partner"):
        assert _widget("refugee_household_programme_section", wid)["widget-readonly"] is True


def test_the_partner_reference_is_shown_and_never_typed():
    w = _widget("ngo_partner_organisation_section", "functional_record_id")
    assert w["widget-readonly"] is True
    assert "functional_record_id" in iv.PARTNER_SERVER_OWNED
    assert "functional_record_id" in domain_services.PARTNER_CR_SERVER_OWNED


def test_the_id_label_is_just_id():
    """The stakeholders asked for "ID", not "ProGres ID". Since 8 Dec 2026 the
    ID is each PERSON's, a column of the members table, and is required."""
    members = next(t for t in gen.SECTIONS if t[1] == "refugee_household_members_section")
    table = list(_widgets(members[5]))[0]
    column = next(c for c in table["widget-data-columns"]
                  if c["column-key"] == "individual_progres_id")
    assert column["widget-label"] == "ID"
    assert column["widget-required"] is True
    assert column["widget-data-validation"] == gen.PROGRES_ID


def test_the_households_ids_are_shown_not_typed():
    """The household's own ID is issued by RPCMS and its ProGres ID is its
    head's: the Identity section is on the saved record only, all read-only."""
    assert "refugee_household_identity_section" in _view_only()
    identity = {x["widget-id"]: x for x in
                _widgets(_section("refugee_household_identity_section"))}
    assert identity["functional_record_id"]["widget-label"] == "Household ID"
    assert all(w.get("widget-readonly") is True for w in identity.values())
    for field in ("progres_id", "functional_record_id"):
        assert field in iv.HOUSEHOLD_SERVER_OWNED


def test_check_results_read_yes_or_no():
    """A boolean widget prints "True" on the record; a read-only select with
    these options prints "Yes"."""
    for wid in ("ursb_verified", "ngo_bureau_verified"):
        w = _widget("ngo_partner_registration_section", wid)
        assert w["widget"] == "select" and w["widget-readonly"] is True
        assert {o["value"]: o["label"] for o in w["widget-data-source"]["options"]} == {
            "true": "Yes", "false": "No"}


def _widget(sid, wid):
    return next(x for x in _widgets(_section(sid)) if x["widget-id"] == wid)


def test_sign_mou_is_offered_only_to_a_validated_unsigned_partner():
    w = {x["widget-id"]: x for x in _widgets(_section("ngo_partner_mou_section"))}
    actions = w["mou_sign_requested"]["widget-data-options"]["actions"]
    assert {"action": "show", "condition": {"field": "validation_status", "operator": "equals",
                                            "value": "VALIDATED"}} in actions
    assert {"action": "disable", "condition": {"field": "mou_status", "operator": "equals",
                                               "value": "SIGNED"}} in actions
    assert "mou_sign_requested" in iv.PARTNER_SERVER_OWNED   # cannot sign at registration


# --- sections the system fills in are shown, not typed ----------------------
MD = ROOT / "src/openg2p_registry_refugee_extension/meta_data/register-metadata"


def _view_only():
    return [t[1] for t in gen.SECTIONS if gen.VIEW_ONLY in t[6:]]


def test_household_composition_is_view_only():
    """Composition is counted from the members list when the household is
    ingested, so on the intake form it could only ever be four empty boxes -
    which is exactly how it looked, and read as broken."""
    assert "refugee_household_composition_section" in _view_only()


def test_a_view_only_section_is_on_the_record_but_not_the_form():
    form = (MD / "g2p_intake_form_ui_tab_sections.sql").read_text()
    record = (MD / "g2p_register_ui_tab_sections.sql").read_text()
    for sid in _view_only():
        assert f"'{sid}'" in record, f"{sid} vanished from the saved record too"
        assert f"'{sid}_formsec'" not in form, f"{sid} is still on the intake form"


def test_a_view_only_section_is_deleted_from_the_form_not_just_left_out():
    """The seed is an upsert: a row written by an earlier version would linger
    on every database that ran it, and the section would stay on the form."""
    form = (MD / "g2p_intake_form_ui_tab_sections.sql").read_text()
    for sid in _view_only():
        assert f'DELETE FROM "public"."g2p_intake_form_ui_tab_sections"' in form
        assert f"'{sid}'" in form.split("INSERT INTO")[0]


def test_nothing_a_user_must_type_is_hidden_from_the_form():
    """A view-only section is only safe when every field in it is read-only."""
    for sid in _view_only():
        for widget in _widgets(_section(sid)):
            assert widget.get("widget-readonly") is True, (
                f"{sid}.{widget['widget-id']} is editable but is not on the intake form")


def test_the_currency_in_form_labels_comes_from_the_environment(monkeypatch):
    """No label may hard-code UGX.

    RPCMS is built for Uganda, but nothing about the system is Ugandan: the
    same build run for another country would otherwise label that country's
    money UGX, which is worse than showing no currency at all. The registry
    bakes the code into its labels when this metadata is generated, so it is
    set with RPCMS_CURRENCY_CODE and the register is re-seeded.

    PBMS has the same setting live, at Master Data > RPCMS Settings (the
    system parameter rpcms.currency_code). The two must be kept in step - that
    is the one way to get this wrong, so the screen there says so too.
    """
    import importlib

    monkeypatch.setenv("RPCMS_CURRENCY_CODE", "KES")
    importlib.reload(gen)
    try:
        # Every label a human reads: the form widgets, and the translation
        # table the list columns and the CSV header matcher both draw on.
        labels = [x["widget-label"]
                  for t in [*gen.SECTIONS, *gen.PAUSED_SECTIONS]
                  for x in _widgets(t[5])]
        labels += [v for v in gen.TRANSLATIONS.values() if isinstance(v, str)]
        assert any("KES" in lab for lab in labels), \
            "nothing picked the currency up - is CURRENCY still used in the labels?"
        assert not any("UGX" in lab for lab in labels), \
            [lab for lab in labels if "UGX" in lab]
    finally:
        monkeypatch.delenv("RPCMS_CURRENCY_CODE")
        importlib.reload(gen)

    # ...and back to the default, so an unset environment still reads as Uganda.
    assert any("UGX" in x["widget-label"]
               for t in [*gen.SECTIONS, *gen.PAUSED_SECTIONS]
               for x in _widgets(t[5]))
