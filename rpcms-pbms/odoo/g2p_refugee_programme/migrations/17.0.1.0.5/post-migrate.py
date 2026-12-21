"""Officers now edit PBMS's own rules, as on OpenG2P's play PBMS (18 Dec 2026).

RPCMS compiled each refugee programme's rule 1 as <code>-SCOPE: "households
assigned to this programme". It is now locked (models/pbms_rules.py), so mark
the existing ones. Nothing else changes: the rules RPCMS compiled stay as they
are and are edited in the Eligibility Rules tab from now on.

Any later rule saved with NONE would be read as UNION by the registry adapter
and let in households from outside the programme; RPCMS never wrote one, but
make sure.
"""

from odoo import SUPERUSER_ID, api

from odoo.addons.g2p_refugee_programme.hooks import rpcms_default_pbms_settings


def migrate(cr, version):
    # PBMS's View screen, now part of the officer's flow, needs these two.
    rpcms_default_pbms_settings(api.Environment(cr, SUPERUSER_ID, {}))
    cr.execute("""
        update g2p_eligibility_rule_definition r set rpcms_scope = true
          from g2p_program_definition p
         where r.program_id = p.id and p.target_registry = 'refugee_household'
           and r.mnemonic = p.program_mnemonic || '-SCOPE'""")
    cr.execute("""
        update g2p_eligibility_rule_definition r set set_operator = 'INTERSECT'
          from g2p_program_definition p
         where r.program_id = p.id and p.target_registry = 'refugee_household'
           and not coalesce(r.rpcms_scope, false)
           and r.set_operator not in ('INTERSECT', 'EXCEPT')""")

    # A cycle's distribution status now follows its list: Awaiting approval
    # (draft) until OPM approves it in Approvals, then Open for distribution
    # (active), until Close cycle (closed). Keep closed cycles closed; every
    # other cycle takes the status its lists give it. Lists made before today
    # were never approved (refugee lists could not be), so those cycles now
    # wait for OPM's approval before the desk can hand out again.
    cr.execute("update g2p_disbursement_cycle set rpcms_closed = (rpcms_state = 'closed')")
    cr.execute("""
        update g2p_disbursement_cycle c set rpcms_state =
          case when c.rpcms_closed then 'closed'
               when exists (select 1 from g2p_beneficiary_list b
                             where b.disbursement_cycle_id = c.id
                               and b.workflow_approval_status = 'APPROVED') then 'active'
               else 'draft' end""")
