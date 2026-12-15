#!/usr/bin/env python3
"""Generate the RPCMS register UI metadata SQL.

A register declared in g2p_register_definitions has a TABLE but no form. The
platform builds its screens from four more tables:

    g2p_register_sections        field groups + the widget layout (section_ui_schema)
    g2p_register_ui_tabs/_sections   how a saved record is laid out
    g2p_intake_form_definitions      the form you type into
    g2p_intake_form_ui_tabs/_sections   that form's layout
    g2p_register_schemas         search-result columns and filters

Writing those JSON blobs by hand is error-prone, so they are generated here and
the SQL is committed. Re-run after changing a field list:

    python3 scripts/generate_register_metadata.py
"""

import json
import os
import pathlib
import re

OUT = pathlib.Path(__file__).resolve().parents[1] / (
    "refugee-extension/src/openg2p_registry_refugee_extension/"
    "meta_data/register-metadata"
)

NGO = "c2a1b3d5-6e47-4f82-8b19-3d8f6e2a4b01"
HH = "b1f0a2c4-5d36-4e71-9a08-2c7e5d1f3a90"
MEMBER = "0a7c9e21-3b4d-4f60-8e15-2d6b8f9a1c47"
SCORE = "c0000000-0000-4000-8000-000000000001"


def w(widget, wid, label, register, *, required=False, options=None,
      attribute_id=None, readonly=False, rules=None, helptext=None,
      validation=None, placeholder=None):
    d = {
        "widget": widget,
        "widget-type": "input",
        "widget-id": wid,
        "widget-label": label,
        "widget-data-path": f"{register}.{wid}",
    }
    if required:
        d["widget-required"] = True
    if readonly:
        d["widget-readonly"] = True
    if options is not None:
        d["widget-data-source"] = {
            "type": "static",
            "options": [{"value": v, "label": l} for v, l in options],
        }
    if rules:
        # Conditional enable/disable/show/require, evaluated by the platform's
        # widget engine (ui-widgets utils/conditions.ts). condition.field is the
        # other widget's widget-id.
        d["widget-data-options"] = {"actions": [
            {"action": a, "condition": {"field": f, "operator": op, "value": v}}
            for a, f, op, v in rules
        ]}
    if helptext:
        d["widget-data-helptext"] = helptext
    if placeholder:
        d["widget-data-placeholder"] = placeholder
    if validation:
        # Checked in the browser as the field is left (ui-widgets
        # utils/validation.ts). The server re-checks what matters; see
        # register_domain/services.
        d["widget-data-validation"] = validation
    if attribute_id is not None:
        # Values come from the Master Data Service, not from this codebase (C2).
        d["widget-data-source"] = {
            "type": "api", "method": "POST", "service": "attributes",
            "endpoint": "values", "params": {"attribute_id": attribute_id},
            "labelKey": "value_display", "valueKey": "value_code",
        }
    return d


# THE FULL ADDRESS (8 Dec 2026). Households and partners are recorded down to
# the zone, the 4th level, because the partners serving a household are the
# ones working in its zone. `widget-required` is what makes the widget keep
# back a value until every level is picked; the server checks it again
# (register_domain/services/full_address.py).
FULL_ADDRESS_HELP = ("The full address, down to the zone: region › district › "
                     "settlement › zone. In a file, the zone's code, e.g. "
                     "UG-WN-YUM-BDB-Z1.")


def geo(register, label="Location", *, required=False, helptext=None):
    """Cascading location dropdowns, fed by the Master Data geo hierarchy.

    The platform's own geo-hierarchy widget: it reads the levels from
    Master Data (region > district > settlement > zone), shows NAMES, and
    stores the lowest level's CODE plus the full chain. The extension
    flattens that chain into the region/district/settlement/zone code columns
    at save time (services/intake_validation.py).
    """
    d = {
        "widget": "geo-hierarchy",
        "widget-type": "input",
        "widget-id": "location",
        "widget-label": label,
        "widget-data-path": {
            "value": f"{register}.geo_lowest_level_value_id",
            "hierarchy": f"{register}.geo_code_hierarchy_json",
        },
        "widget-data-source": {
            "type": "api", "service": "master-data", "method": "POST",
            "levelsEndpoint": "get-all-g2p-geo-levels",
            "valuesEndpoint": "geo-level-values",
        },
    }
    if required:
        d["widget-required"] = True
    if helptext:
        d["widget-data-helptext"] = helptext
    return d


# WHY "section-editable" IS LEFT OUT
#   Two platform checks pull in opposite directions:
#   * the UI (ui-widgets makePanelsEditable) makes EVERY widget editable when a
#     section says "section-editable": true, ignoring each widget's
#     "widget-readonly" - which is why the compliance status, the URSB / NGO
#     Bureau evidence and the permit expiry could be typed into;
#   * the server (G2PChangeRequestSectionPayloadService) refuses every change
#     request on a section that says "section-editable": false ("section is not
#     editable") - so no record could be edited at all.
#   With the key ABSENT neither fires: the UI honours widget-readonly per field
#   and the server accepts edits to the editable ones.
def members_table():
    """The household's members, one row each, saved into the HouseholdMember
    child register - the platform's own list-section pattern (the reference
    extension's household programmes use the same)."""
    def col(widget, key, label, **extra):
        d = {"widget": widget, "column-key": key, "widget-type": "input",
             "widget-label": label, "widget-data-path": key}
        d.update(extra)
        return d
    return {
        "widget": "table", "widget-id": "household_members_table", "widget-type": "table",
        "widget-label": "Household members", "widget-data-path": f"{MEMBER}.records",
        "widget-data-columns": [
            col("text", "member_name", "Name", **{"widget-required": True}),
            # EACH PERSON'S OWN PROGRES ID (8 Dec 2026). Authenticated with
            # ProGres v4 as the list is saved; a person without one cannot be
            # registered. The household's own ID is the HEAD's, taken from here.
            col("text", "individual_progres_id", "ID", **{
                "widget-required": True, "widget-data-validation": PROGRES_ID,
                "widget-data-placeholder": "UGA-________"}),
            col("select", "sex", "Sex", **{"widget-required": True, "widget-data-source": {
                "type": "static", "options": [{"value": "FEMALE", "label": "Female"},
                                              {"value": "MALE", "label": "Male"}]}}),
            col("number", "age", "Age", **{"widget-required": True}),
            col("select", "relationship_to_head", "Relationship to head",
                **{"widget-required": True, "widget-data-source": {"type": "static", "options": [
                    {"value": v, "label": l} for v, l in RELATIONSHIPS]}}),
        ],
        "widget-data-add-label": "Add member",
        "widget-data-operations": {"add": True, "edit": True, "remove": True},
    }


RELATIONSHIPS = [("HEAD", "Head of household"), ("SPOUSE", "Spouse"), ("CHILD", "Child"),
                 ("PARENT", "Parent"), ("SIBLING", "Sibling"),
                 ("OTHER_RELATIVE", "Other relative"), ("NON_RELATIVE", "Not related")]


def section(sid, title, *columns):
    """One vertical panel per column, side by side.

    ALIGNMENT. The section grid gives every vertical panel an equal share of
    the width (ui-widgets SectionStyles: flex-basis 25%, grow 1), and inside a
    panel a widget is laid out as label | input. So a section with ONE panel
    puts every input at about half the section width, while the geo-hierarchy
    widget - which builds its own two-column grid - puts its inputs at a
    quarter and three quarters. That is why Programme and Partner used to sit
    far to the right of Region and Settlement.

    Two columns here means two panels, so a plain field lines up with the geo
    widget's columns. Fields that need the full width (the geo widget, the
    members table) get a section to themselves.
    """
    return {
        "section-id": sid,
        "section-title": title,
        "panels": [{
            "panel-id": f"{sid}_outer",
            "panel-orientation": "horizontal",
            "panels": [
                {"panel-id": f"{sid}_col{i}", "panel-orientation": "vertical",
                 "widgets": list(column)}
                for i, column in enumerate(columns, start=1)
            ],
        }],
    }


# THE CURRENCY, in one place. RPCMS is built for Uganda, but nothing about it
# is Ugandan: the same build run for another country must not label that
# country's money UGX. Set RPCMS_CURRENCY_CODE before regenerating and
# re-seeding; PBMS has the same setting as the ir.config_parameter
# `rpcms.currency_code` (rpcms-pbms/.../models/currency.py), and the two should
# agree.
CURRENCY = os.environ.get("RPCMS_CURRENCY_CODE", "UGX").strip() or "UGX"


# --------------------------------------------------------------- validators
# Checked as the field is left. Each message says what IS allowed, because
# "Invalid format" tells a data clerk nothing.
PERSON_NAME = {
    "pattern": r"^[A-Za-z][A-Za-z .'-]{1,59}$", "minLength": 2, "maxLength": 60,
    "patternMessage": "Letters only - no digits. Spaces, hyphens and apostrophes "
                      "are allowed, for example O'Brien or Abdul-Rahman.",
}
ORG_NAME = {
    "pattern": r"^[A-Za-z0-9][A-Za-z0-9 .,'&()/-]{2,99}$", "minLength": 3, "maxLength": 100,
    "patternMessage": "Letters, digits and . , ' & ( ) / - only.",
}
EMAIL = {
    "pattern": r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$", "maxLength": 120,
    "patternMessage": "Enter an email address, for example name@example.org.",
}
URSB_NO = {
    "pattern": r"^\d{14}$", "minLength": 14, "maxLength": 14,
    "patternMessage": "The URSB registration number is 14 digits, for example 80020004412900.",
}
PERMIT_NO = {
    "pattern": r"^NGO/PMT/\d{4}/\d{4}$", "maxLength": 20,
    "patternMessage": "The permit number looks like NGO/PMT/2024/2210.",
}
PROGRES_ID = {
    "pattern": r"^UGA-\d{8}$", "minLength": 12, "maxLength": 12,
    "patternMessage": "A ProGres ID looks like UGA-00600001: UGA- and eight digits.",
}
MOU_REF = {
    "pattern": r"^[A-Za-z0-9][A-Za-z0-9 ./-]{2,49}$", "maxLength": 50,
    "patternMessage": "Letters, digits and . / - only, for example OPM/DoR/PRT-412900/2026.",
}
AGE = {"min": 0, "max": 120, "patternMessage": "An age in whole years, 0 to 120."}
MONEY = {"min": 0, "max": 1000000000000,
         "patternMessage": f"An amount in {CURRENCY}, no separators."}
COUNT = {"min": 0, "max": 50}


# A read-only boolean shown through a SELECT, so the record reads "Yes" / "No".
# The platform's boolean widget prints the raw value ("True") in view mode,
# while a read-only select looks its value up in these options by
# String(value) (ui-widgets SelectWidget), so true becomes "Yes". Only ever
# used read-only: the value is set by the server, never picked.
YES_NO = [("true", "Yes"), ("false", "No")]


VALIDATION = [("PENDING", "Pending validation"), ("VALIDATED", "Validated"),
              ("REJECTED", "Rejected")]
COMPLIANCE = [("NOT_CHECKED", "Not checked"), ("PENDING", "Pending"),
              ("COMPLIANT", "Compliant"), ("NON_COMPLIANT", "Not compliant"),
              ("EXPIRED", "Expired")]
MOU = [("DRAFT", "Draft"), ("AWAITING_SIGNATURES", "Awaiting signatures"),
       ("SIGNED", "Signed"), ("EXPIRED", "Expired"), ("TERMINATED", "Terminated")]

# A section tagged VIEW_ONLY appears on the SAVED RECORD but not on the intake
# form. Use it for values the system fills in: on the form they can only ever be
# empty boxes, and the platform renders no prose beside them to explain why.
# (widget-data-helptext is in the platform's schema but NO widget draws it -
# checked in ui-widgets - so the form has nowhere to say "counted for you".)
VIEW_ONLY = "view_only"
RECORD_ONLY = "record_only"

SECTIONS = [
    # ------------------------------- NGO Partner (steps 2 to 4) -------------
    (NGO, "ngo_partner_organisation_section", NGO, "ngo_organisation",
     "Who the partner is and who to contact.",
     section("ngo_partner_organisation_section", "Organisation",
             [w("text", "organisation_name", "Organisation name", NGO, required=True,
                validation=ORG_NAME, placeholder="Kiryandongo Community Aid"),
              w("text", "country_director", "Country director", NGO,
                validation=PERSON_NAME, placeholder="Esther Nabirye"),
              w("select", "sectors", "Sector", NGO, attribute_id="SECTOR",
                helptext="What the partner works on. From Master Data.")],
             [w("text", "functional_record_id", "Partner reference", NGO, readonly=True,
                helptext="PRT- and the last six URSB digits. Issued when the partner "
                         "is registered."),
              w("text", "contact_person", "Contact person", NGO,
                validation=PERSON_NAME, placeholder="Ruth Akello"),
              w("text", "contact_email", "Contact email", NGO,
                validation=EMAIL, placeholder="ruth@example.org")])),
    (NGO, "ngo_partner_registration_section", NGO, "ngo_registration",
     "Statutory registration, checked against URSB and the NGO Bureau as this "
     "section is saved.",
     section("ngo_partner_registration_section", "Registration & Permit",
             # Left: what the operator types, and what it adds up to.
             [w("text", "ursb_registration_no", "URSB registration number", NGO,
                required=True, validation=URSB_NO, placeholder="80020004412900"),
              w("text", "ngo_bureau_permit_no", "NGO Bureau permit number", NGO,
                required=True, validation=PERMIT_NO, placeholder="NGO/PMT/2024/2210"),
              # Comes back from the NGO Bureau check; shown read-only.
              w("date", "permit_expiry_date", "Permit expires", NGO, readonly=True),
              # DERIVED from the two checks at save time - never picked by hand,
              # or a partner could mark itself compliant.
              w("select", "compliance_status", "Compliance", NGO,
                options=COMPLIANCE, readonly=True,
                helptext="Both checks must pass and the permit must be current."),
              w("select", "validation_status", "OPM validation", NGO,
                options=VALIDATION, readonly=True,
                helptext="Set when OPM approves this registration.")],
             # Right: THE EVIDENCE. Without it on screen a check that passed and
             # a check that never ran look identical - which is exactly how the
             # verification appeared to be "not working".
             [w("select", "ursb_verified", "URSB check passed", NGO, options=YES_NO,
                readonly=True),
              w("text", "ursb_check_reference", "URSB reference", NGO, readonly=True),
              w("select", "ngo_bureau_verified", "NGO Bureau check passed", NGO,
                options=YES_NO, readonly=True),
              w("text", "ngo_bureau_check_reference", "NGO Bureau reference", NGO,
                readonly=True)])),
    (NGO, "ngo_partner_operating_area_section", NGO, "ngo_operating_area",
     "The zone the partner works in, chosen from the Master Data hierarchy "
     "down to the 4th level. It serves the households of its programmes there.",
     section("ngo_partner_operating_area_section", "Operating Area",
             [geo(NGO, "Operating area", required=True,
                  helptext=FULL_ADDRESS_HELP)])),
    # --------------------------- Refugee Household (step 6) -----------------
    # SHOWN ON THE RECORD, NOT ON THE FORM (8 Dec 2026). Nothing here is
    # typed any more: the household's ID is issued by RPCMS (HH-<year>-<n>), and
    # its ProGres ID is the head's, taken from the members list, where every
    # person's own ID is entered and authenticated. Until then this section was
    # where the head's ID was typed, and that ID was also the household's
    # reference.
    (HH, "refugee_household_identity_section", HH, "hh_identity",
     "The household's ID is issued by RPCMS. Each member's ProGres ID is an "
     "IDENTIFIER ONLY, authenticated when the members are saved; no ProGres "
     "profile data is stored.",
     section("refugee_household_identity_section", "Identity",
             [w("text", "functional_record_id", "Household ID", HH, readonly=True,
                helptext="Issued by RPCMS when the household is registered."),
              w("text", "progres_id", "Head's ID", HH, readonly=True,
                helptext="The head of household's ProGres ID, from the members list."),
              # PAUSED 25 Nov 2026 (client): the ID expiry date is not part of
              # the flow for now - not on the form, the record, the list or the
              # CSV. It returns with the ID renewal flow, which needs it. The
              # column, the model field and the import's handling all stay; only
              # the widget is left out. Restore by uncommenting this line.
              # w("date", "id_expiry_date", "Refugee ID expires", HH),
              ],
             [w("select", "last_auth_outcome", "ProGres authentication", HH,
                options=[("YES", "Authenticated"), ("NO", "Not authenticated"),
                         ("UNAVAILABLE", "ProGres unavailable")], readonly=True,
                helptext="The head's. Each member's own answer is on their row."),
              w("text", "last_auth_reference", "ProGres reference", HH, readonly=True)]),
     False, VIEW_ONLY),
    # SHOWN ON THE RECORD, NOT ON THE FORM (25 Nov 2026). The programme is
    # decided on the Assign households screen, which checks the programme's
    # target area for every household. A second, editable path here skipped
    # that screen, so the section is VIEW_ONLY and both fields read-only.
    # Since 8 Dec 2026 no partner is chosen at all: the partners serving a
    # household are the ones linked to its programme who work in its zone,
    # worked out on that screen. "Registered by" only records who registered
    # it, for a household that has one.
    (HH, "refugee_household_programme_section", HH, "hh_programme",
     "The programmes the household is enrolled in - it may be in several, "
     "never two of the same benefit type at once - set on the Assign "
     "households screen. The partners serving it follow from its zone.",
     section("refugee_household_programme_section", "Programme",
             [w("text", "programmes", "Programmes", HH, readonly=True)],
             [w("select", "registered_by_partner", "Registered by", HH,
                attribute_id="RPCMS_PARTNER", readonly=True)]),
     False, VIEW_ONLY),
    (HH, "refugee_household_location_section", HH, "hh_location",
     "Where the household lives, down to the zone. Must be inside the target "
     "area of whichever programme the household is later assigned to.",
     section("refugee_household_location_section", "Location",
             [geo(HH, "Settlement location", required=True,
                  helptext=FULL_ADDRESS_HELP)])),
    (HH, "refugee_household_members_section", MEMBER, "hh_members",
     "The people in the household, listed by the registering partner. Never "
     "copied from ProGres v4. FICTIONAL DATA ONLY until consent is settled.",
     section("refugee_household_members_section", "Household Members",
             [members_table()]),
     True),
    # VIEW_ONLY. recompute_composition counts these from the members list when
    # the household is ingested, so during intake there is nothing to show: the
    # section rendered as four labels above four empty boxes and read as broken.
    # The saved household record still carries it, filled in.
    (HH, "refugee_household_composition_section", HH, "hh_composition",
     "Counted from the members list when the household is approved. Shown on "
     "the saved record only - the counts do not exist while the form is open.",
     section("refugee_household_composition_section", "Household Composition",
             [w("number", "household_size", "Household size", HH, readonly=True,
                helptext="Counted from the members list."),
              w("number", "number_of_children", "Children (under 18)", HH, readonly=True)],
             [w("number", "number_of_female_members", "Female members", HH, readonly=True),
              w("number", "number_of_male_members", "Male members", HH, readonly=True),
              w("number", "number_of_elderly_members", "Members aged 60+", HH,
                readonly=True)]),
     False, VIEW_ONLY),
    (HH, "refugee_household_pmt_section", HH, "hh_pmt",
     "Latest approved household survey answers used for PMT.",
     section("refugee_household_pmt_section", "PMT Survey Inputs",
             [w("date", "pmt_surveyed_on", "Survey date", HH, required=True),
              w("select", "main_food_source", "Main food source", HH, required=True,
                options=[("ASSISTANCE_ONLY", "Assistance only"),
                         ("OWN_PRODUCTION_PLUS_ASSISTANCE", "Own production plus assistance"),
                         ("MARKET_INCOME", "Market purchases from income")]),
              w("select", "has_income_source", "Has an income source", HH,
                options=YES_NO, required=True)],
             [w("number", "children_in_school", "Children in school", HH, required=True,
                validation={"min": 0, "max": 20, "integer": True}),
              w("select", "savings_group_member", "Savings-group member", HH,
                options=YES_NO, required=True)]),
     False, RECORD_ONLY),
    (HH, "refugee_household_scores_section", SCORE, "hh_scores",
     "Latest Registry computation scores for the household.",
     {
         **section("refugee_household_scores_section", "Computation Scores", [{
             "widget": "scores-display",
             "widget-type": "group",
             "widget-id": "record-scores",
             "widget-label": "Computation Scores",
             "widget-readonly": True,
             "widget-data-path": f"{SCORE}.records",
         }]),
         "section-editable": False,
         "section-hide-edit-button": True,
     },
     True, VIEW_ONLY),
]

# PAUSED - kept in full, emitted nowhere.
#
# The MoU is out of the flow (25 Nov 2026, client decision): RPCMS cannot hold a
# signed MoU, so the section is neither on the partner form nor on the record,
# and the partner gate no longer asks for one (MOU_REQUIRED in
# register_domain/services/domain_services.py and in PBMS's rpcms_db.py). The
# columns, the demo signing and every check remain. To bring it back, move this
# entry into SECTIONS above the household sections, drop it from
# RETIRED_SECTIONS, set both MOU_REQUIRED switches to True and re-seed.
PAUSED_SECTIONS = [
    (NGO, "ngo_partner_mou_section", NGO, "ngo_mou",
     "Memorandum of Understanding. Signing is what clears the partner to be "
     "linked to a programme in PBMS.",
     section("ngo_partner_mou_section", "Memorandum of Understanding",
             [w("select", "mou_status", "MoU status", NGO, options=MOU, readonly=True,
                helptext="Set by signing, never by hand."),
              w("text", "mou_reference", "MoU reference", NGO, validation=MOU_REF,
                rules=[("disable", "mou_status", "equals", "SIGNED")],
                placeholder="OPM/DoR/PRT-412900/2026"),
              # Step 4. Tick it and save: that raises a change request, and
              # approving it stamps the MoU SIGNED with the time and the signer
              # (domain_services.G2PRegisterDomainServiceNGOPartner). Offered
              # only to a VALIDATED partner whose MoU is not yet signed.
              w("boolean", "mou_sign_requested", "Sign MoU (demo)", NGO,
                helptext="Demo signing - no UGPass call. Save, then approve the change.",
                rules=[("show", "validation_status", "equals", "VALIDATED"),
                       ("disable", "mou_status", "equals", "SIGNED")])],
             [w("date", "mou_valid_from", "Valid from", NGO,
                rules=[("disable", "mou_status", "equals", "SIGNED"),
                       ("require", "mou_reference", "notEmpty", None)]),
              w("date", "mou_valid_to", "Valid to", NGO,
                rules=[("disable", "mou_status", "equals", "SIGNED"),
                       ("require", "mou_reference", "notEmpty", None)]),
              w("number", "mou_budget_ugx", f"Budget ({CURRENCY})", NGO, validation=MONEY,
                rules=[("disable", "mou_status", "equals", "SIGNED")]),
              w("text", "mou_signed_by", "Signed by", NGO, readonly=True)])),

]

# Sections that existed in an earlier version and must disappear from the forms.
# Removed explicitly: the seed is an upsert, so a dropped section would linger.
RETIRED_SECTIONS = [sid for _, sid, *_ in PAUSED_SECTIONS]

SEARCH = {
    # The list already shows the record's name and its reference (the
    # platform's own two columns), so these are only what they do not say.
    # The partner's reference IS its record reference; for a household, both
    # the name and the reference ARE the ID - listing them again put the same
    # UGA-... in four columns of every row.
    NGO: ([("organisation_name", "Organisation", 1),
           ("compliance_status", "Compliance", 2),
           ("validation_status", "Validation", 3),
           ("permit_expiry_date", "Permit expiry", 4),
           ("ursb_registration_no", "URSB no.", 5)],
          [("organisation_name", "Organisation", "text", 1),
           ("compliance_status", "Compliance", "text", 2),
           ("validation_status", "Validation", "text", 3)]),
    HH: ([("household_size", "Size", 1),
          ("settlement", "Settlement", 2),
          ("zone", "Zone", 3),
          ("programmes", "Programmes", 4),
          ("registered_by_partner", "Partner", 5)],
         [("progres_id", "Head's ID", "text", 1),
          ("settlement", "Settlement", "text", 2),
          ("zone", "Zone", "text", 3),
          ("programmes", "Programmes", "text", 4),
          ("registered_by_partner", "Partner", "text", 5)]),
}

# tab_label is a TRANSLATION KEY. The platform validates it against
# ^[a-z][a-z0-9_]*$ (G2PRegisterUITab.validate_tab_label) and the record view's
# Edit fails with SYS-ERR-001 when it is not - "Partner Details" did exactly
# that. Untranslated keys are shown as-is.
TABS = [(NGO, "ngo_partner_main_tab", "partner_details"),
        (HH, "refugee_household_main_tab", "household_details")]

FORMS = [(NGO, "refugee_ngo_partner_intake", "ngo_partner_intake",
          "Register a partner"),
         (HH, "refugee_household_intake_form", "refugee_household_intake",
          "Register a refugee household")]


# ---------------------------------------------------------------------------
# UI TRANSLATIONS
#
# The staff UI renders most labels as `t.has(key) ? t(key) : key`, so an
# untranslated key is shown raw: a register list headed `functional_record_id`,
# a tab called `partner_details`, a status of `NON_COMPLIANT`. The platform
# bundles English for its own terms (ui/staff-ui/sample-locale/en/core.json)
# but knows nothing about ours, and the registry had NO language row at all.
#
# These go into registry_languages.domain_translation, which the UI merges over
# the core file (features/configuration/registry/utils/language.helpers.ts).
# Add a field to a register and add its label here, or it will appear raw.
# ---------------------------------------------------------------------------
TRANSLATIONS = {
    # --- registers, forms, tabs, sections ---------------------------------
    # The register list page titles itself from the URL segment.
    "ngopartner": "Partners",
    "refugeehousehold": "Refugee Households",
    "householdmember": "Household Members",
    "assistanceledger": "Assistance Ledger",
    "assistancereferral": "Assistance Referrals",
    "RefugeeHousehold": "Refugee Household",
    "NGOPartner": "Partner",
    "HouseholdMember": "Household Member",
    "AssistanceLedger": "Assistance Ledger",
    "AssistanceReferral": "Assistance Referral",
    "SelfRelianceSurvey": "Self-Reliance Survey",
    "IdRenewalRequest": "ID Renewal Request",
    "ngo_partner_intake": "Register a partner",
    "refugee_household_intake": "Register a refugee household",
    "partner_details": "Partner Details",
    "household_details": "Household Details",
    "ngo_organisation": "Organisation",
    "ngo_registration": "Registration & Permit",
    "ngo_operating_area": "Operating Area",
    "ngo_mou": "Memorandum of Understanding",
    "hh_identity": "Identity",
    "hh_programme": "Programme",
    "hh_location": "Location",
    "hh_members": "Household Members",
    "hh_composition": "Household Composition",

    # --- identity and audit ------------------------------------------------
    "functional_record_id": "Reference",
    "internal_record_id": "Internal ID",
    "link_internal_record_id": "Belongs to",
    "record_name": "Name",
    "record_status": "Status",
    "record_status_reason": "Status reason",
    "created_by": "Created by",
    "created_at": "Created",
    "last_approved_at": "Last approved",
    "last_approved_by": "Last approved by",

    # --- NGO partner --------------------------------------------------------
    "organisation_name": "Organisation name",
    "country_director": "Country director",
    "contact_person": "Contact person",
    "contact_email": "Contact email",
    "sectors": "Sector",
    "ursb_registration_no": "URSB registration number",
    "ursb_verified": "URSB check passed",
    "ursb_check_reference": "URSB reference",
    "ursb_checked_at": "URSB checked",
    "ngo_bureau_permit_no": "NGO Bureau permit number",
    "ngo_bureau_verified": "NGO Bureau check passed",
    "ngo_bureau_check_reference": "NGO Bureau reference",
    "ngo_bureau_checked_at": "NGO Bureau checked",
    "permit_expiry_date": "Permit expires",
    "compliance_status": "Compliance",
    "validation_status": "OPM validation",
    "validated_by": "Validated by",
    "validated_at": "Validated",
    "validation_note": "Validation note",
    "mou_status": "MoU status",
    "mou_reference": "MoU reference",
    "mou_sign_requested": "Sign MoU (demo)",
    "mou_signed_by": "MoU signed by",
    "mou_signed_at": "MoU signed",
    "mou_valid_from": "MoU valid from",
    "mou_valid_to": "MoU valid to",
    "mou_budget_ugx": f"Budget ({CURRENCY})",
    "operating_region": "Region",
    "operating_districts": "District",
    "operating_settlements": "Settlement",
    "operating_zones": "Zone",

    # --- refugee household ---------------------------------------------------
    # The LABEL is just "ID" - the field is the household's identifier and
    # "ProGres" is UNHCR's jargon. The helptext under it still says where the
    # ID comes from, and the format message still names ProGres, because those
    # explain rather than label.
    #
    # Since 8 Dec 2026 a household has two: its own ID, issued by RPCMS
    # (functional_record_id, labelled on its widget), and its head's ProGres ID.
    # Each member's own is "individual_progres_id", labelled "ID" on the table.
    "progres_id": "Head's ID",
    "individual_progres_id": "ID",
    "id_expiry_date": "Refugee ID expires",
    "household_size": "Household size",
    "number_of_children": "Children (under 18)",
    "number_of_female_members": "Female members",
    "number_of_male_members": "Male members",
    "number_of_elderly_members": "Members aged 60+",
    "programmes": "Programmes",
    "programme_code": "Programme",
    "registered_by_partner": "Registered by",
    "last_auth_outcome": "ProGres authentication",
    "last_auth_reference": "ProGres reference",
    "last_auth_at": "Authenticated",
    "region": "Region",
    "district": "District",
    "settlement": "Settlement",
    "zone": "Zone",
    "village": "Village",

    # --- household member -----------------------------------------------------
    "member_name": "Name",
    "sex": "Sex",
    "age": "Age",
    "relationship_to_head": "Relationship to head",
    "household_progres_id": "Household",

    # --- assistance ledger and referral ---------------------------------------
    "assistance_type": "Assistance type",
    "cycle_code": "Cycle",
    "value_ugx": f"Value ({CURRENCY})",
    "value_ugx_avoided": f"Value avoided ({CURRENCY})",
    "handover_at": "Handed over",
    "officer_name": "Officer",
    "distribution_point": "Distribution point",
    "partner_functional_id": "Partner",
    "project_reference": "Project",
    "progres_auth_reference": "ProGres reference",
    "capture_mode": "Captured",
    "sync_status": "Sync status",
    "captured_offline_at": "Captured offline",
    "synced_at": "Synced",
    "client_event_uuid": "Client event",
    "detection": "Detected by",
    "detected_at": "Detected",
    "state": "State",
    "notes": "Notes",
    "reviewed_by": "Reviewed by",
    "reviewed_at": "Reviewed",

    # A boolean field renders its value through the same lookup.
    "True": "Yes",
    "False": "No",
    "true": "Yes",
    "false": "No",

    # --- statuses, shown as badges and filters --------------------------------
    "COMPLIANT": "Compliant",
    "NON_COMPLIANT": "Not compliant",
    "NOT_CHECKED": "Not checked",
    "EXPIRED": "Expired",
    "VALIDATED": "Validated",
    "REJECTED": "Rejected",
    "DRAFT": "Draft",
    "SIGNED": "Signed",
    "AWAITING_SIGNATURES": "Awaiting signatures",
    "TERMINATED": "Terminated",
    "YES": "Authenticated",
    "NO": "Not authenticated",
    "UNAVAILABLE": "ProGres unavailable",
    "FEMALE": "Female",
    "MALE": "Male",
    "HEAD": "Head of household",
    "SPOUSE": "Spouse",
    "CHILD": "Child",
    "PARENT": "Parent",
    "SIBLING": "Sibling",
    "OTHER_RELATIVE": "Other relative",
    "NON_RELATIVE": "Not related",
    "SYNCED": "Synced",
    "ONLINE": "Online",
    "OFFLINE": "Offline",
    "PRECHECK": "Pre-check",
    "RACE": "Database constraint",
    "OPEN": "Open",
    "REVIEWED": "Reviewed",
    "DISMISSED": "Dismissed",
}


def location_labels():
    """code -> readable place, read from seed/master_data.sql.

    The derived columns hold CODES on purpose, so a renamed settlement cannot
    split one place into two. A list column headed `UG-WN-ADJ-PAG-BA` is
    unreadable though, so every code gets a label here. A zone carries its
    settlement with it, because "Block A" on its own says nothing.
    """
    seed = pathlib.Path(__file__).resolve().parents[1] / "seed" / "master_data.sql"
    if not seed.is_file():
        return {}
    rows = re.findall(
        r"\('([A-Z0-9-]+)',\s*'lvl-(\w+)',\s*'([^']+)',\s*(?:'([A-Z0-9-]+)'|NULL)\)",
        seed.read_text())
    name = {code: label for code, _level, label, _parent in rows}
    parent = {code: p for code, _level, _label, p in rows}
    out = {}
    for code, level, label, _p in rows:
        if level == "zone" and parent.get(code) in name:
            out[code] = f"{name[parent[code]]} \u203a {label}"
        else:
            out[code] = label
    return out


def q(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def header(name, why):
    return (f"-- {name}\n--\n-- {why}\n"
            "-- GENERATED by scripts/generate_register_metadata.py - edit that, not this.\n"
            "-- All demo data is fictional.\n\n")


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    # --- sections ---
    rows = []
    for reg, sid, sreg, mnem, desc, schema, *flags in SECTIONS:
        is_list = bool(flags and flags[0])
        rows.append("(" + ",".join([
            q(reg), q(sid), q(sreg), q(sreg == SCORE), q(mnem), q(desc), q(False), "0",
            q(is_list), "10", q(json.dumps(schema)), q(False), q(False), q(False), q(False)]) + ")")
    retired = ",".join(q(x) for x in RETIRED_SECTIONS)
    (OUT / "g2p_register_sections.sql").write_text(
        header("RPCMS register sections", "Field groups and the widget layout for each register.")
        + (f'DELETE FROM "public"."g2p_register_ui_tab_sections" WHERE "section_id" IN ({retired});\n'
           f'DELETE FROM "public"."g2p_intake_form_ui_tab_sections" WHERE "section_id" IN ({retired});\n'
           f'DELETE FROM "public"."g2p_register_sections" WHERE "section_id" IN ({retired});\n\n'
           if RETIRED_SECTIONS else "")
        + 'INSERT INTO "public"."g2p_register_sections" ("register_id","section_id",'
          '"section_register_id","is_core_section","section_mnemonic","section_description",'
          '"documents_required","no_of_verifications_required","is_list","section_weightage",'
          '"section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal",'
          '"cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES\n'
        + ",\n".join(rows)
        + '\nON CONFLICT ("section_id") DO UPDATE SET '
          '"section_ui_schema"=EXCLUDED."section_ui_schema",'
          '"section_description"=EXCLUDED."section_description",'
          '"section_mnemonic"=EXCLUDED."section_mnemonic",'
          '"section_register_id"=EXCLUDED."section_register_id",'
          '"is_core_section"=EXCLUDED."is_core_section",'
          '"is_list"=EXCLUDED."is_list";\n')

    # --- search / filter schemas ---
    rows = []
    for reg, (res, filt) in SEARCH.items():
        r = [{"field_name": f, "display_label": l, "order": o} for f, l, o in res]
        f = [{"field_name": f, "display_label": l, "filter_type": t, "order": o,
              "allowed_operators": ["eq", "contains"]} for f, l, t, o in filt]
        rows.append("(" + ",".join([q(reg), "NULL", q(json.dumps(r)), q(json.dumps(f))]) + ")")
    (OUT / "g2p_register_schemas.sql").write_text(
        header("RPCMS register schemas", "Columns shown in search results, and the filters offered.")
        + 'INSERT INTO "public"."g2p_register_schemas" ("register_id","deduplicate_schema",'
          '"search_result_schema","filter_schema") VALUES\n' + ",\n".join(rows)
        + '\nON CONFLICT ("register_id") DO UPDATE SET '
          '"search_result_schema"=EXCLUDED."search_result_schema",'
          '"filter_schema"=EXCLUDED."filter_schema";\n')

    # --- record view tabs ---
    trows = [f"({q(t)},{q(r)},{q(l)},1,TRUE)" for r, t, l in TABS]
    (OUT / "g2p_register_ui_tabs.sql").write_text(
        header("RPCMS register UI tabs", "How a saved record is laid out.")
        + 'INSERT INTO "public"."g2p_register_ui_tabs" ("tab_id","register_id","tab_label",'
          '"tab_order","is_active") VALUES\n' + ",\n".join(trows)
        + '\nON CONFLICT ("tab_id") DO UPDATE SET "tab_label"=EXCLUDED."tab_label";\n')

    srows, order = [], {}
    for reg, sid, *_ in SECTIONS:
        tab = next(t for r, t, _ in TABS if r == reg)
        order[tab] = order.get(tab, 0) + 1
        srows.append(f"({q(sid + '_tabsec')},{q(reg)},{q(tab)},{q(sid)},{order[tab]})")
    (OUT / "g2p_register_ui_tab_sections.sql").write_text(
        header("RPCMS register UI tab sections", "Which sections appear on which tab, in what order.")
        + 'INSERT INTO "public"."g2p_register_ui_tab_sections" ("tab_section_id","register_id",'
          '"tab_id","section_id","section_order") VALUES\n' + ",\n".join(srows)
        + '\nON CONFLICT ("tab_section_id") DO UPDATE SET "section_order"=EXCLUDED."section_order";\n')

    # --- intake forms ---
    frows = [f"({q(fid)},{q(reg)},{q(mnem)},{q(desc)},0,FALSE)" for reg, fid, mnem, desc in FORMS]
    (OUT / "g2p_intake_form_definitions.sql").write_text(
        header("RPCMS intake form definitions", "THE FORM YOU TYPE INTO. Without this a register cannot be filled in.")
        + 'INSERT INTO "public"."g2p_intake_form_definitions" ("form_id","register_id",'
          '"form_mnemonic","form_description","number_of_verifications",'
          '"used_only_in_ingestion_pipeline") VALUES\n' + ",\n".join(frows)
        + '\nON CONFLICT ("form_id") DO UPDATE SET "form_description"=EXCLUDED."form_description";\n')

    ftabs = [f"({q(fid + '_tab')},{q(fid)},{q(desc)},1)" for reg, fid, mnem, desc in FORMS]
    (OUT / "g2p_intake_form_ui_tabs.sql").write_text(
        header("RPCMS intake form UI tabs", "The intake form's own tab layout.")
        + 'INSERT INTO "public"."g2p_intake_form_ui_tabs" ("tab_id","form_id","tab_label",'
          '"tab_order") VALUES\n' + ",\n".join(ftabs)
        + '\nON CONFLICT ("tab_id") DO UPDATE SET "tab_label"=EXCLUDED."tab_label";\n')

    # Delete record-only sections from forms because the seed upserts rows.
    record_only = {
        sid for _, sid, *rest in SECTIONS if VIEW_ONLY in rest or RECORD_ONLY in rest
    }
    fsec, forder = [], {}
    for reg, sid, *rest in SECTIONS:
        if sid in record_only:
            continue
        fid = next(f for r, f, _, _ in FORMS if r == reg)
        tab = fid + "_tab"
        forder[tab] = forder.get(tab, 0) + 1
        fsec.append(f"({q(sid + '_formsec')},{q(tab)},{q(sid)},{forder[tab]})")
    (OUT / "g2p_intake_form_ui_tab_sections.sql").write_text(
        header("RPCMS intake form UI tab sections", "Which sections appear on the intake form.")
        + (f'DELETE FROM "public"."g2p_intake_form_ui_tab_sections" WHERE "section_id" IN '
           f'({",".join(q(s) for s in sorted(record_only))});\n\n' if record_only else "")
        + 'INSERT INTO "public"."g2p_intake_form_ui_tab_sections" ("tab_section_id","tab_id",'
          '"section_id","section_order") VALUES\n' + ",\n".join(fsec)
        + '\nON CONFLICT ("tab_section_id") DO UPDATE SET "section_order"=EXCLUDED."section_order";\n')

    # --- UI translations ---
    (OUT / "g2p_registry_languages.sql").write_text(
        header("RPCMS UI translations",
               "English labels for every RPCMS key the staff UI would otherwise show raw.")
        + 'INSERT INTO "public"."registry_languages" ("language_id","language_code",'
          '"language_label","is_default","core_translation","domain_translation") VALUES\n'
        + "(" + ",".join([
            q("rpcms-en"), q("en"), q("English"), q(True), q(json.dumps({})),
            q(json.dumps({**location_labels(), **TRANSLATIONS}, sort_keys=True))]) + ")"
        + '\nON CONFLICT ("language_code") DO UPDATE SET '
          '"domain_translation"=EXCLUDED."domain_translation",'
          '"language_label"=EXCLUDED."language_label",'
          '"is_default"=EXCLUDED."is_default";\n')

    for p in sorted(OUT.glob("*.sql")):
        print(f"  {p.name:46s} {len(p.read_text().splitlines()):4d} lines")


if __name__ == "__main__":
    main()
