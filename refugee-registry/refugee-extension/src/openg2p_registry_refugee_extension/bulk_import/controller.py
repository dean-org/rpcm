"""HTTP surface for the bulk household import.

Mounted by the extension's Initializer onto whichever API process loads it, so
it appears in the staff API's own OpenAPI document at /docs alongside the
platform's endpoints. Every route needs the same permission the platform's own
import endpoint needs, `intakeSubmission:edit`: importing households is making
submissions, and nothing here is readable by someone who could not make one.

Plain JSON in and out rather than the platform's G2PRequest/G2PResponse
envelope. The staff UI's import screens reach these through their own Next
route handlers under /api/rpcms-import, which pass the method, the body and the
status through unchanged instead of going via proxyToBackend - that helper
forces POST and unwraps the envelope, which a GET of a table and a text/csv
download cannot survive. The screens are the only consumer, so the envelope
would be ceremony on both sides.

Status codes carry the meaning, because the screens show the message as it
comes: 404 no such batch, 409 a step out of order (authenticating before the
columns are matched), 503 PBMS could not be asked.

The programme and the partner are NOT chosen here any more. They are assigned
over the register afterwards - see ../assignment/controller.py.
"""

import logging

from fastapi import Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from iam_core.user_auth.decorators import require_permissions
from openg2p_fastapi_common.controller import BaseController
from openg2p_registry_core.helpers.auth_token import (
    bearer_from_request,
    preferred_username_from_request,
    requester_sub_from_request,
)
from pydantic import BaseModel

from .service import RpcmsBulkImportService

_logger = logging.getLogger("rpcms-bulk-import")

MAX_UPLOAD_BYTES = 8 * 1024 * 1024   # a household CSV is small; refuse a surprise


class ColumnMapping(BaseModel):
    """Which of the file's columns fills which of the form's fields.

    {field_id: column name or null}. A field left null is simply not filled;
    the form's own rules then decide whether that is allowed.
    """

    mapping: dict[str, str | None]
    remember: bool = True


def _who(request: Request) -> str:
    """Whoever is logged in. The platform's own helper reads it from the token
    the auth middleware already validated, which is the same name the staff
    form records."""
    try:
        return preferred_username_from_request(request) or "staff"
    except Exception:  # noqa: BLE001
        return "staff"


class RpcmsHouseholdImportController(BaseController):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.tags += ["/rpcms-household-import"]
        self.router.prefix = "/rpcms-household-import"
        self.service = RpcmsBulkImportService.get_component()

        route = self.router.add_api_route
        route("/template", self.template, methods=["GET"])
        route("/fields", self.fields, methods=["GET"])
        route("/mappings", self.mappings, methods=["GET"])
        route("/upload", self.upload, methods=["POST"])
        route("/batches", self.batches, methods=["GET"])
        route("/batches/{batch_id}", self.batch, methods=["GET"])
        route("/batches/{batch_id}/households", self.households, methods=["GET"])
        route("/batches/{batch_id}/lines", self.lines, methods=["GET"])
        route("/batches/{batch_id}/columns", self.columns, methods=["GET"])
        route("/batches/{batch_id}/columns", self.apply_columns, methods=["POST"])
        route("/batches/{batch_id}/authenticate", self.authenticate, methods=["POST"])
        route("/batches/{batch_id}/submit", self.submit, methods=["POST"])
        route("/batches/{batch_id}/approve", self.approve, methods=["POST"])
        route("/batches/{batch_id}", self.discard, methods=["DELETE"])

    # ------------------------------------------------------------------ read
    @require_permissions({"intakeSubmission:edit"})
    async def template(self, request: Request):
        """A starter CSV, built from the FORM's own fields so it cannot go out
        of date. Only a convenience: any CSV can be mapped instead."""
        return Response(
            content=await self.service.template(), media_type="text/csv",
            headers={"Content-Disposition":
                     'attachment; filename="refugee_household_import_template.csv"'})

    @require_permissions({"intakeSubmission:edit"})
    async def fields(self, request: Request):
        """The fields a column can be mapped onto, read from the form."""
        return await self._or_error(self._fields())

    async def _fields(self):
        return [f.as_dict() for f in await self.service.form_fields()]

    @require_permissions({"intakeSubmission:edit"})
    async def mappings(self, request: Request):
        """Mappings confirmed before, offered again for a file shaped the same."""
        return await self._or_error(self.service.mappings())

    @require_permissions({"intakeSubmission:edit"})
    async def columns(self, request: Request, batch_id: str):
        """What the matching screen needs: the file's columns and a sample of
        their values, the form's fields, and the mapping so far."""
        return await self._or_error(self.service.columns(batch_id))

    @require_permissions({"intakeSubmission:edit"})
    async def apply_columns(self, request: Request, batch_id: str,
                            choice: ColumnMapping):
        """Match the columns and run the form's rules over every row. Re-runnable
        until something has been submitted."""
        return await self._or_error(self.service.apply_columns(
            batch_id, choice.mapping, applied_by=_who(request),
            remember=choice.remember))

    @require_permissions({"intakeSubmission:edit"})
    async def batches(self, request: Request, limit: int = Query(25, ge=1, le=200)):
        return await self.service.batches(limit)

    @require_permissions({"intakeSubmission:edit"})
    async def batch(self, request: Request, batch_id: str):
        return await self._or_error(self.service.summary(batch_id))

    @require_permissions({"intakeSubmission:edit"})
    async def households(self, request: Request, batch_id: str,
                         state: str | None = Query(None),
                         limit: int = Query(500, ge=1, le=5000)):
        """One row per entry: what was imported, and what ProGres said."""
        return await self._or_error(self.service.households(batch_id, state, limit))

    @require_permissions({"intakeSubmission:edit"})
    async def lines(self, request: Request, batch_id: str,
                    only_invalid: bool = Query(False),
                    limit: int = Query(2000, ge=1, le=20000)):
        """One row per line of the file, with the cell-level problems."""
        return await self._or_error(self.service.members(batch_id, only_invalid, limit))

    # ----------------------------------------------------------------- write
    @require_permissions({"intakeSubmission:edit"})
    async def upload(self, request: Request, file: UploadFile):
        """Accept the file. Only its SHAPE is judged here - any CSV is allowed,
        because the columns are matched to the form in the next step."""
        content = await file.read()
        if not content:
            return JSONResponse(status_code=400, content={
                "error": "The uploaded file is empty."})
        if len(content) > MAX_UPLOAD_BYTES:
            return JSONResponse(status_code=413, content={
                "error": f"That file is {len(content) // 1024} KB. The limit is "
                         f"{MAX_UPLOAD_BYTES // 1024} KB - split it."})
        summary = await self.service.stage(
            file_name=file.filename or "upload.csv", content=content,
            uploaded_by=_who(request))
        return JSONResponse(
            status_code=200 if summary["state"] != "REJECTED" else 422,
            content=summary)

    @require_permissions({"intakeSubmission:edit"})
    async def authenticate(self, request: Request, batch_id: str,
                           limit: int = Query(0, ge=0, le=5000)):
        """GATE 3. ProGres v4, one household at a time, in file order.

        `limit` stops after that many households, so a long batch can be walked
        through in front of an audience, or resumed after a dropped line.
        """
        return await self._or_error(self.service.authenticate(batch_id, limit))

    @require_permissions({"intakeSubmission:edit"})
    async def submit(self, request: Request, batch_id: str,
                     limit: int = Query(0, ge=0, le=5000)):
        """Register the authenticated households, as real submissions waiting
        for approval. Nothing here bypasses the approval queue.

        The caller's own bearer token goes with it: finalizing a submission
        starts its AWE approval request, and AWE takes the STAFF token - there
        is no service-token fallback on that path. Without it every household
        fails with AWE_BEARER_TOKEN_REQUIRED. It also means AWE records who
        actually asked, which is what makes a bulk import auditable.
        """
        return await self._or_error(self.service.submit(
            batch_id, limit, submitted_by=_who(request),
            bearer_token=bearer_from_request(request),
            requester_sub=requester_sub_from_request(request)))

    @require_permissions({"intakeSubmission:edit"})
    async def approve(self, request: Request, batch_id: str,
                      limit: int = Query(0, ge=0, le=5000)):
        """Approve this batch's submissions from the import screen.

        The gate is not skipped - this IS the gate, decided here instead of in
        the Tasks queue, by the officer who has just read every row's checks on
        this screen. The decision goes through the platform's own approval
        service with the caller's own token, so AWE records who approved, and a
        caller AWE does not accept as an approver is refused by AWE exactly as
        it would be in Tasks.
        """
        return await self._or_error(self.service.approve(
            batch_id, limit, approved_by=_who(request),
            bearer_token=bearer_from_request(request)))

    @require_permissions({"intakeSubmission:edit"})
    async def discard(self, request: Request, batch_id: str):
        """Throw away a staged batch. Households already submitted stay: by
        then they are real submissions, and this must not look like undo."""
        return await self._or_error(self.service.discard(batch_id))

    # ------------------------------------------------------------------ plumbing
    @staticmethod
    async def _or_error(awaitable):
        """One message, one status, said the way the screen will show it.

        A step attempted out of order is a 409 and not a 500: the officer did
        nothing wrong, they just have one thing left to do first.
        """
        try:
            return await awaitable
        except LookupError as exc:
            return JSONResponse(status_code=404, content={"error": str(exc)})
        except ValueError as exc:
            return JSONResponse(status_code=409, content={"error": str(exc)})
        except PermissionError as exc:
            return JSONResponse(status_code=403, content={"error": str(exc)})
        except ConnectionError as exc:
            return JSONResponse(status_code=503, content={"error": str(exc)})
