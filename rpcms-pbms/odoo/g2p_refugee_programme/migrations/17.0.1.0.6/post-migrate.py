"""17.0.1.0.6: eligibility rules in plain words (18 Dec 2026).

Rules made before this read back their condition (household field, comparison,
value) from PBMS's domain and take a plain name, "Household size at least 5".
Rule 1 and any rule with more than one condition keep what they have.
"""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    n = env["g2p.eligibility.rule.definition"].rpcms_backfill_conditions()
    _logger.info("RPCMS: %s eligibility rule(s) given a plain condition", n)
