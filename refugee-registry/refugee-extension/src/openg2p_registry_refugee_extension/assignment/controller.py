"""HTTP surface for the assignment screen.

Since 8 Dec 2026 a household may be ENROLLED in several programmes (never two
of the same benefit type whose dates overlap) and WITHDRAWN from one with a
reason. The partners serving it follow from its zone; the partner-assignment
route and the per-partner programme list are gone.

Mounted by the extension's Initializer, beside the import's own routes, so both
appear in the staff API's OpenAPI document at /docs.

PERMISSION. Reading asks for `register:view`; writing asks for that AND
`changeRequest:create`. There is no `register:edit` in the platform - the right
to change a register record IS the right to raise a change request against it,
so that is the one to ask for. The middleware requires every listed permission
(`issubset`), so a route asking for two means both.

Not the import's `intakeSubmission:edit`: that is the right to make a
submission for someone else to approve. Assignment writes straight to the
register, which is a different thing to be allowed to do.

Plain JSON in and out, like the import controller, for the same reason: the
staff UI's own Next route handler under /api/rpcms-assign passes the method,
the body and the status through unchanged.

Status codes carry the meaning: 400 for something the officer must correct
(a programme that has ended, or has no target area), 503 when PBMS could not
be asked at all. Those are different answers and the screen says different
things about them.
"""

import logging

from fastapi import Query, Request
from fastapi.responses import JSONResponse
from iam_core.user_auth.decorators import require_permissions
from openg2p_fastapi_common.controller import BaseController
from openg2p_registry_core.helpers.auth_token import (
    preferred_username_from_request,
)
from pydantic import BaseModel

from .service import PAGE, AssignmentError, RpcmsAssignmentService

_logger = logging.getLogger("rpcms-assignment")

READ = {"register:view"}
# Changing a register record. Both, because the middleware requires all of them.
WRITE = {"register:view", "changeRequest:create"}


class ProgrammeAssignment(BaseModel):
    """Which households to enrol in which programme. The ids are the
    register's own internal_record_ids, as the list returned them. No partner:
    who serves each household follows from its zone."""

    programme_code: str
    household_ids: list[str]


class ProgrammeWithdrawal(BaseModel):
    """Which households leave which programme, and why. The reason is kept."""

    programme_code: str
    household_ids: list[str]
    reason: str


def _who(request: Request) -> str:
    try:
        return preferred_username_from_request(request) or "staff"
    except Exception:  # noqa: BLE001
        return "staff"


class RpcmsAssignmentController(BaseController):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.tags += ["/rpcms-assignment"]
        self.router.prefix = "/rpcms-assignment"
        self.service = RpcmsAssignmentService.get_component()

        route = self.router.add_api_route
        route("/overview", self.overview, methods=["GET"])
        route("/partners", self.partners, methods=["GET"])
        route("/locations", self.locations, methods=["GET"])
        route("/households", self.households, methods=["GET"])
        route("/programmes", self.programmes, methods=["GET"])
        route("/history", self.history, methods=["GET"])
        route("/assign-programme", self.assign_programme, methods=["POST"])
        route("/withdraw-programme", self.withdraw_programme, methods=["POST"])

    # ------------------------------------------------------------------ read
    @require_permissions(READ)
    async def overview(self, request: Request):
        """How much is left to do: registered, without a programme, and how
        many addresses stop short of the zone. The numbers the screen opens on."""
        return await self._or_error(self.service.overview())

    @require_permissions(READ)
    async def partners(self, request: Request):
        """Every registered partner: where it works, whether its address is
        full, and the reason it may not operate, if any."""
        return await self._or_error(self.service.partners())

    @require_permissions(READ)
    async def locations(self, request: Request):
        """The geo hierarchy, flat, for the location filter."""
        return await self._or_error(self.service.locations())

    @require_permissions(READ)
    async def households(
        self, request: Request,
        programme: str | None = Query(
            None, description="'none' (in no programme), 'any', or a programme "
                              "code (enrolled in it)"),
        location_code: str | None = Query(None),
        search: str | None = Query(None),
        min_age: int | None = Query(None, ge=0, le=120),
        max_age: int | None = Query(None, ge=0, le=120),
        for_programme: str | None = Query(
            None, description="the programme about to be enrolled in: only "
                              "households inside its target area and not yet in "
                              "it; the rest are counted"),
        limit: int = Query(PAGE, ge=1, le=1000),
        offset: int = Query(0, ge=0),
    ):
        """The pool the screen enrols from, filtered, each household with the
        programmes it is in, the partners serving it (or none yet), and - with
        `for_programme` - why enrolling it would give the same benefit twice.

        `location_code` matches a household at that place or inside it.
        """
        return await self._or_error(self.service.households(
            programme_state=programme, location_code=location_code,
            search=search, min_age=min_age, max_age=max_age,
            for_programme=for_programme, limit=limit, offset=offset))

    @require_permissions(READ)
    async def programmes(self, request: Request):
        """The active refugee programmes, each with its target area and the
        partners PBMS has linked to it. The screen offers only these."""
        return await self._or_error(self.service.programmes())

    @require_permissions(READ)
    async def history(self, request: Request,
                      internal_record_id: str | None = Query(None),
                      limit: int = Query(50, ge=1, le=500)):
        """What was enrolled and withdrawn, by whom and why. Most recent first."""
        return await self._or_error(self.service.history(internal_record_id, limit))

    # ----------------------------------------------------------------- write
    @require_permissions(WRITE)
    async def assign_programme(self, request: Request, choice: ProgrammeAssignment):
        """Enrol the selected households in this programme.

        Partly refused is a normal outcome, not an error: the reply says how
        many were enrolled, how many no partner serves yet, and names every
        household that was not, with its own reason - including "already
        receives cash for food under PRG-…".
        """
        return await self._or_error(self.service.assign_programme(
            choice.programme_code, choice.household_ids, assigned_by=_who(request)))

    @require_permissions(WRITE)
    async def withdraw_programme(self, request: Request, choice: ProgrammeWithdrawal):
        """End the selected households' enrolment in this programme, with a
        reason. They stay in their other programmes."""
        return await self._or_error(self.service.withdraw_programme(
            choice.programme_code, choice.household_ids, choice.reason,
            withdrawn_by=_who(request)))

    # ------------------------------------------------------------- plumbing
    @staticmethod
    async def _or_error(awaitable):
        try:
            return await awaitable
        except AssignmentError as exc:
            return JSONResponse(status_code=400, content={"error": str(exc)})
        except LookupError as exc:
            return JSONResponse(status_code=404, content={"error": str(exc)})
        except ValueError as exc:
            return JSONResponse(status_code=400, content={"error": str(exc)})
        except ConnectionError as exc:
            return JSONResponse(status_code=503, content={"error": str(exc)})
