"""A household may now be enrolled in several programmes (8 Dec 2026).

Every refugee programme scoped its eligibility and its entitlement rule with
[('programme_code', '=', <mnemonic>)] - one column on the household, one
programme. The registry now keeps enrolments in their own table, and the
adapter exposes them as `enrolled_in`. Rewrite those domains in place, so an
existing programme evaluates its enrolled households without being edited.

Only the RPCMS-generated rules are touched: their mnemonics are <code>-SCOPE
and <code>-ENT. The registry enrols each household in the programme its old
column named when it next starts, so nobody drops out of a programme.
"""


def migrate(cr, version):
    for table in ("g2p_eligibility_rule_definition", "g2p_entitlement_rule_definition"):
        cr.execute(
            f"update {table} set pbms_domain = replace(pbms_domain, "
            f"'''programme_code''', '''enrolled_in''') "
            f"where pbms_domain like '%%''programme_code''%%' "
            f"and (mnemonic like '%%-SCOPE' or mnemonic like '%%-ENT')")
