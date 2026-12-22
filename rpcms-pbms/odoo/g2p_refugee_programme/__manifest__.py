# ruff: noqa: B018
{
    "name": "RPCMS Refugee Programmes",
    "version": "17.0.1.0.7",
    "summary": "Refugee programmes on PBMS: targeting, rule guards, partner gate, cycles, results",
    "description": """
Refugee programmes for RPCMS (Uganda OPM), on the refugee_household register.

* AMP records: a donor commitment (donor, amount, generated reference), with
  what the programmes drawing on it have taken, assigned and had recorded as
  delivered. Several programmes may share one record, each taking a share
* Programme: dates, benefit type, the AMP record that funds it and the share of
  it allocated to this programme, and target locations; the amount per household is the entitlement rule, and the
  programme shows what is assigned and what is left of the budget
* Eligibility and entitlement rules are PBMS's own tabs (since 18 Dec 2026);
  rule 1, the households assigned to the programme, is locked and every other
  rule narrows it; one entitlement rule per programme
* Partner link gate: only partners the RPCMS registry has VALIDATED, that are
  compliant and hold a current permit, can be put on a programme (a signed MoU
  is no longer required - see MOU_REQUIRED in models/rpcms_db.py)
* Disbursement cycles: a cycle end; Awaiting approval -> Open for distribution
  (once PBMS's Approvals approve its list; it never pays) -> Closed
* Per-household eligibility results with the reason for each rule, and the
  entitlements PBMS computed per cycle
* Who receives it: the whole household (one amount, the head collects) or a
  group in it (children, adults, female / male members, the elderly, everyone):
  an amount per eligible person, multiplied by PBMS by the household's count
* Distribution: one line per person who receives a share. Not verified ->
  Verified (the person collecting - the recipient, or an adult of the household
  for a child - matched by fingerprint or face through eSignet against their
  own ProGres ID; valid for a set time) -> Distributed, with a numbered,
  printable receipt. Built on the reusable g2p_beneficiary_authentication addon

RPCMS records assistance and makes no payments: disbursement lists of refugee
programmes are never meant to be approved for disbursement.
""",
    "category": "G2P",
    "license": "LGPL-3",
    # muk_web_theme: the look of OpenG2P's play PBMS (apps bar, colours), 18 Dec 2026.
    "depends": ["g2p_pbms", "g2p_registry_type_addon", "g2p_beneficiary_authentication",
                "muk_web_theme"],
    "external_dependencies": {"python": ["psycopg2"]},
    "data": [
        "security/ir.model.access.csv",
        "data/amp_sequence.xml",
        "data/auth_provider.xml",
        "data/distribution_sequence.xml",
        "report/distribution_receipt.xml",
        "wizards/link_partner_wizard_view.xml",
        "wizards/settings_wizard_view.xml",
        "wizards/disbursement_cycle_wizard_view.xml",
        "views/amp_record_view.xml",
        "views/location_view.xml",
        "views/benefit_type_view.xml",
        "views/result_view.xml",
        "views/distribution_view.xml",
        "views/program_view.xml",
        "views/rule_view.xml",
        "views/disbursement_cycle_view.xml",
        "views/menu.xml",
        "data/cron.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "g2p_refugee_programme/static/src/css/rpcms.css",
        ],
    },
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "auto_install": False,
}
