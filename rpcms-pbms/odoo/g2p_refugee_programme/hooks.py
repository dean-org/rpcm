import logging

_logger = logging.getLogger(__name__)


def post_init_hook(env):
    """Pull the locations from Master Data and publish the programme lists.

    Best effort: if Master Data is unreachable at install time the module still
    installs, and the hourly cron (or the Sync button) catches up.
    """
    try:
        env["g2p.refugee.location"].rpcms_sync_from_master_data()
        env["g2p.program.definition"].rpcms_publish_to_master_data()
    except Exception as exc:  # noqa: BLE001
        _logger.warning("RPCMS post-install sync skipped: %s", exc)
