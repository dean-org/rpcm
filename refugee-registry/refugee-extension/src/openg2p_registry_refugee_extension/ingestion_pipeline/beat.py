"""Schedule approval tasks for imported PMT change requests."""

from openg2p_registry_celery_beat.main import celery_app

celery_app.conf.beat_schedule["rpcms.start_imported_pmt_approvals"] = {
    "task": "rpcms.start_imported_pmt_approvals",
    "schedule": 15,
    "options": {"queue": "registry_worker_queue"},
}

__all__ = ["celery_app"]
