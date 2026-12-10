# ruff: noqa: B018
{
    "name": "RPCMS Refugee Programmes",
    "version": "17.0.1.0.3",
    "summary": "Refugee programmes on PBMS: targeting, rule builder, partner gate, cycles, results",
    "description": """
Refugee programmes for RPCMS (Uganda OPM), on the refugee_household register.

* AMP records: a donor commitment (donor, amount, generated reference), with
  what the programmes drawing on it have taken, assigned and had recorded as
  delivered. Several programmes may share one record, each taking a share
* Programme: dates, benefit type, the AMP record that funds it and the share of
  it allocated to this programme, and target locations; the amount per household is the entitlement rule, and the
  programme shows what is assigned and what is left of the budget
* Eligibility rule builder (field / comparison / value, enable / disable),
  compiled into PBMS eligibility rules, always scoped to the programme
* Partner link gate: only partners the RPCMS registry has VALIDATED, that are
  compliant and hold a current permit, can be put on a programme (a signed MoU
  is no longer required - see MOU_REQUIRED in models/rpcms_db.py)
* Disbursement cycles: Draft -> Active -> Closed
* Per-household eligibility results with the reason for each rule, and the
  entitlements PBMS computed per cycle

RPCMS records assistance and makes no payments: disbursement lists of refugee
programmes are never meant to be approved for disbursement.
""",
    "category": "G2P",
    "license": "LGPL-3",
    "depends": ["g2p_pbms", "g2p_registry_type_addon"],
    "external_dependencies": {"python": ["psycopg2"]},
    "data": [
        "security/ir.model.access.csv",
        "data/amp_sequence.xml",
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
