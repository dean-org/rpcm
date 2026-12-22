"""HTTP surface for "Correct and resubmit" on a rejected partner registration.

One route. The staff UI's own Next route handler under
/api/rpcms-partner-correction passes the method, the body and the status
through unchanged, like the import's and the assignment's.

PERMISSION: `intakeSubmission:edit`, the same as the import - starting a
correction is making a submission for someone else to approve, and nothing
more.

400 for something the officer must know (not rejected, already corrected and
approved), 404 when the form is not configured, 503 when a check service
could not be reached and so the draft was not kept.
"""

import logging

from fastapi import Request
from fastapi.responses import JSONResponse
from iam_core.user_auth.decorators import require_permissions
from openg2p_fastapi_common.controller import BaseController
from openg2p_registry_core.helpers.auth_token import (
    preferred_username_from_request,
)

from .service import CorrectionError, RpcmsPartnerCorrectionService

_logger = logging.getLogger("rpcms-partner-correction")

WRITE = {"intakeSubmission:edit"}


def _who(request: Request) -> str:
    try:
        return preferred_username_from_request(request) or "staff"
    except Exception:  # noqa: BLE001
        return "staff"


class RpcmsPartnerCorrectionController(BaseController):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.tags += ["/rpcms-partner-correction"]
        self.router.prefix = "/rpcms-partner-correction"
        self.service = RpcmsPartnerCorrectionService.get_component()
        self.router.add_api_route(
            "/{submission_id}", self.correct, methods=["POST"])

    @require_permissions(WRITE)
    async def correct(self, request: Request, submission_id: str):
        """Open a correction draft for this rejected partner registration -
        a new one with what the partner typed copied over, or the one already
        open. The rejected submission is not changed."""
        try:
            return await self.service.correct(submission_id, created_by=_who(request))
        except CorrectionError as exc:
            return JSONResponse(status_code=400, content={"error": str(exc)})
        except LookupError as exc:
            return JSONResponse(status_code=404, content={"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            message = str(getattr(exc, "message", None) or exc)
            _logger.warning("correction of %s failed: %s", submission_id, message)
            return JSONResponse(status_code=503, content={
                "error": f"The correction could not be started: {message}"})
