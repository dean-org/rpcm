import logging
import os

_logger = logging.getLogger(__name__)

STAFF_API_URL = "http://refugee-pbms-staff-api:8000"


def rpcms_default_pbms_settings(env, environ=None):
    """Fill in the two PBMS settings its View screen needs, if they are empty.

    PBMS's Enrolment / Disbursement Cycles > View (Statistics, Beneficiaries)
    asks PBMS's staff API for the list, at g2p_pbms.staff_portal_api_url, with
    g2p_pbms.keymanager_sign_application_id as the sender. Nothing set either,
    so the screen raised an error as soon as a list existed. The address can be
    given as RPCMS_PBMS_STAFF_API_URL; a value already set (PBMS Settings) is
    never overwritten.
    """
    environ = os.environ if environ is None else environ
    params = env["ir.config_parameter"].sudo()
    if not params.get_param("g2p_pbms.staff_portal_api_url"):
        url = (environ.get("RPCMS_PBMS_STAFF_API_URL") or STAFF_API_URL).rstrip("/")
        params.set_param("g2p_pbms.staff_portal_api_url", url)
    if not params.get_param("g2p_pbms.keymanager_sign_application_id"):
        params.set_param("g2p_pbms.keymanager_sign_application_id", "rpcms-pbms")


def post_init_hook(env):
    """Pull the locations from Master Data and publish the programme lists.

    Best effort: if Master Data is unreachable at install time the module still
    installs, and the hourly cron (or the Sync button) catches up.
    """
    rpcms_default_pbms_settings(env)
    try:
        env["g2p.refugee.location"].rpcms_sync_from_master_data()
        env["g2p.program.definition"].rpcms_publish_to_master_data()
    except Exception as exc:  # noqa: BLE001
        _logger.warning("RPCMS post-install sync skipped: %s", exc)
