"""Several programmes may now draw on one AMP record, each taking a share.

1. Drop the UNIQUE(rpcms_amp_record_id) index that made a record fund exactly
   one programme. Odoo adds an SQL constraint it finds in the code, but does not
   drop one that has left it, so an existing database would keep refusing a
   second programme on a record.
2. Recompute `is_available` on every AMP record. It used to mean "no programme
   draws on it" and now means "money left to allocate"; Odoo computes the new
   stored fields when it adds their columns but leaves an existing column's
   values alone.

Existing programmes keep their amount: each took the whole commitment, which
is still a valid share (the only one) of its record.
"""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    cr.execute("alter table g2p_program_definition "
               "drop constraint if exists g2p_program_definition_rpcms_amp_record_unique")
    cr.execute("delete from ir_model_constraint "
               "where name = 'g2p_program_definition_rpcms_amp_record_unique'")
    env = api.Environment(cr, SUPERUSER_ID, {})
    amps = env["g2p.amp.record"].with_context(active_test=False).search([])
    env.add_to_compute(amps._fields["is_available"], amps)
    env.flush_all()
