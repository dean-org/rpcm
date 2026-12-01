"""HTTP surface for the two assignment screens.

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
(a partner that may not operate, a programme the partner is not linked to),
503 when PBMS could not be asked at all. Those are different answers and the
screen says different things about them.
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


class PartnerAssignment(BaseModel):
    """Which households go to which partner. The ids are the register's own
    internal_record_ids, as the list screen returned them."""

    partner_ref: str
    household_ids: list[str]


class ProgrammeAssignment(BaseModel):
    """Which households are registered under which programme.

    `partner_ref` is not redundant: the programme is only offered because that
    partner is linked to it, and the check made before writing is exactly that
    pair. Sending it makes the screen's claim and the server's check the same
    claim.
    """

    partner_ref: str
    programme_code: str
    household_ids: list[str]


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
        route("/partners/{partner_ref}/programmes", self.programmes, methods=["GET"])
        route("/history", self.history, methods=["GET"])
        route("/assign-partner", self.assign_partner, methods=["POST"])
        route("/assign-programme", self.assign_programme, methods=["POST"])

    # ------------------------------------------------------------------ read
    @require_permissions(READ)
    async def overview(self, request: Request):
        """How much is left to do: registered, without a partner, without a
        programme. The number both screens open on."""
        return await self._or_error(self.service.overview())

    @require_permissions(READ)
    async def partners(self, request: Request):
        """Every registered partner, with the reason it may not be used and
        how many households it already has."""
        return await self._or_error(self.service.partners())

    @require_permissions(READ)
    async def locations(self, request: Request):
        """The geo hierarchy, flat, for the location filter."""
        return await self._or_error(self.service.locations())

    @require_permissions(READ)
    async def households(
        self, request: Request,
        partner_ref: str | None = Query(None),
        unassigned: bool = Query(False),
        programme: str | None = Query(
            None, description="'none', 'any', or a programme code"),
        location_code: str | None = Query(None),
        search: str | None = Query(None),
        min_age: int | None = Query(None, ge=0, le=120),
        max_age: int | None = Query(None, ge=0, le=120),
        serving_partner: str | None = Query(
            None, description="only households inside this partner's operating area"),
        limit: int = Query(PAGE, ge=1, le=1000),
        offset: int = Query(0, ge=0),
    ):
        """The pool a screen assigns from, filtered.

        `location_code` matches a household at, below OR above that place -
        a household recorded only as "South Western" belongs to every zone
        inside it, and a screen that hid it would be hiding the work.
        """
        return await self._or_error(self.service.households(
            partner_ref=partner_ref, unassigned_partner=unassigned,
            programme_state=programme, location_code=location_code,
            search=search, min_age=min_age, max_age=max_age,
            serving_partner=serving_partner, limit=limit, offset=offset))

    @require_permissions(READ)
    async def programmes(self, request: Request, partner_ref: str):
        """The programmes this partner is linked to in PBMS, with their target
        areas. The screen offers only these."""
        return await self._or_error(self.service.programmes_for_partner(partner_ref))

    @require_permissions(READ)
    async def history(self, request: Request,
                      internal_record_id: str | None = Query(None),
                      limit: int = Query(50, ge=1, le=500)):
        """What was assigned, and by whom. Most recent first."""
        return await self._or_error(self.service.history(internal_record_id, limit))

    # ----------------------------------------------------------------- write
    @require_permissions(WRITE)
    async def assign_partner(self, request: Request, choice: PartnerAssignment):
        """Put the selected households with this partner.

        Partly refused is a normal outcome, not an error: the reply says how
        many were assigned and names every household that was not, with its
        own reason.
        """
        return await self._or_error(self.service.assign_partner(
            choice.partner_ref, choice.household_ids, assigned_by=_who(request)))

    @require_permissions(WRITE)
    async def assign_programme(self, request: Request, choice: ProgrammeAssignment):
        """Register the selected households under this programme."""
        return await self._or_error(self.service.assign_programme(
            choice.programme_code, choice.partner_ref, choice.household_ids,
            assigned_by=_who(request)))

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
