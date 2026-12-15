"""Stop module upgrades from restarting the AMP reference counter.

data/amp_sequence.xml was loaded without noupdate, so every upgrade wrote
number_next=731 back. The file now says noupdate="1", but Odoo goes by the flag
stored on the XMLID when the record was first loaded, so installs made before
this keep resetting until the stored flag is changed. Done here, before the
data files load. (Records whose counter was already reset recover by
themselves: g2p.amp.record._next_reference skips references in use.)
"""


def migrate(cr, version):
    cr.execute("""update ir_model_data set noupdate = true
                  where module = 'g2p_refugee_programme'
                    and name = 'seq_g2p_amp_record'""")
