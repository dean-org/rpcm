# ruff: noqa: B018
{
    "name": "RPCMS Refugee Programmes",
    "version": "17.0.1.0.0",
    "summary": "Refugee programmes on PBMS: targeting, rule builder, partner gate, cycles, results",
    "description": """
Refugee programmes for RPCMS (Uganda OPM), on the refugee_household register.

* AMP records: a donor commitment (donor, amount, generated reference), with
  what the programme drawing on it has assigned and what partners have recorded
  as delivered against it. One AMP record funds one programme
* Programme: dates, benefit type, the AMP record that funds it (which sets the
  programme amount) and target locations; the amount per household is the entitlement rule, and the
  programme shows what is assigned and what is left of the budget
* Eligibility rule builder (field / comparison / value, enable / disable),
  compiled into PBMS eligibility rules, always scoped to the programme
* Partner link gate: only partners the RPCMS registry has VALIDATED, that are
  compliant and hold a current permit, can be put on a programme (a signed MoU
  is no longer required - see MOU_REQUIRED in models/rpcms_db.py)
* Disbursement cycles: Draft -> Active -> Closed
* Per-household eligibility results with the reason for each rule, and the
  entitlements PBMS computed per cycle
* Distribution: each entitlement is Not authenticated -> Authenticated (the
  refugee's fingerprint or face, through eSignet, matched against the
  household's ProGres ID; valid for a set time) -> Collected (handover
  recorded with who, when and the authentication reference). Built on the
  reusable g2p_beneficiary_authentication addon

RPCMS records assistance and makes no payments: disbursement lists of refugee
programmes are never meant to be approved for disbursement.
""",
    "category": "G2P",
    "license": "LGPL-3",
    "depends": ["g2p_pbms", "g2p_registry_type_addon", "g2p_beneficiary_authentication"],
    "external_dependencies": {"python": ["psycopg2"]},
    "data": [
        "security/ir.model.access.csv",
        "data/amp_sequence.xml",
        "data/auth_provider.xml",
        "wizards/link_partner_wizard_view.xml",
        "wizards/settings_wizard_view.xml",
        "views/amp_record_view.xml",
        "views/location_view.xml",
        "views/result_view.xml",
        "views/program_view.xml",
        "views/disbursement_cycle_view.xml",
        "views/menu.xml",
        "data/cron.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "auto_install": False,
}
