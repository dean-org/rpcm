"""17.0.1.0.7: each person, or once per household (22 Dec 2026).

A refugee programme's entitlement is no longer capped. The programme benefit
code's max_quantity held the amount per household, so PBMS cut "each child"
back to one amount, which distribution then split between the children.
How a group's amount is given is read from PBMS's own fields, so nothing else
needs filling in: existing rules read as "to each of them".
"""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    n = env["g2p.program.definition"].rpcms_uncap_benefit_codes()
    _logger.info("RPCMS: cap removed from %s refugee programme benefit code(s)", n)
