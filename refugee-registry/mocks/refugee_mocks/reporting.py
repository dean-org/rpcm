"""MOCK AMP and MOCK NIMES — funding link and national reporting.

=====================================================================
  BOTH ARE MOCKS. Nothing is ever submitted anywhere. Every call to
  report_expenditure / submit_indicators is recorded in memory and
  returns a fabricated reference.
=====================================================================
"""

import hashlib
from datetime import datetime, timezone

from fastapi import APIRouter, FastAPI, HTTPException
from pydantic import BaseModel

from .faults import FaultState, apply_fault, make_fault_router
from .seed import AMP_RECORDS

amp_state = FaultState()
nimes_state = FaultState()

_AMP_SUBMISSIONS: list[dict] = []
_NIMES_SUBMISSIONS: list[dict] = []


def _ref(prefix: str, payload: str, now: datetime) -> str:
    digest = hashlib.sha256(f"{payload}{now.isoformat()}".encode()).hexdigest()
    return f"{prefix}-{now:%Y%m%d}-{digest[:6].upper()}"


class ExpenditureRequest(BaseModel):
    amp_reference: str
    amount_ugx: str
    period: str


class IndicatorRequest(BaseModel):
    period: str
    indicators: dict


def create_amp_app() -> FastAPI:
    router = APIRouter()

    @router.get("/records/{amp_reference}")
    async def get_record(amp_reference: str):
        await apply_fault(amp_state, "AMP")
        rec = AMP_RECORDS.get(amp_reference)
        if rec is None:
            raise HTTPException(404, f"MOCK AMP: no record {amp_reference!r}")
        return {"amp_reference": amp_reference, **rec, "is_mock": True}

    @router.post("/expenditure")
    async def report_expenditure(req: ExpenditureRequest):
        """NOT a real submission. Recorded in memory only."""
        await apply_fault(amp_state, "AMP")
        now = datetime.now(timezone.utc)
        ref = _ref("AMP-SUB", req.amp_reference, now)
        _AMP_SUBMISSIONS.append({"reference": ref, "at": now.isoformat(),
                                 **req.model_dump()})
        return {"submission_reference": ref, "accepted": True,
                "warning": "MOCK — nothing was sent to AMP.", "is_mock": True}

    @router.get("/submissions")
    async def submissions():
        return {"count": len(_AMP_SUBMISSIONS), "submissions": _AMP_SUBMISSIONS,
                "is_mock": True}

    app = FastAPI(title="MOCK — Aid Management Platform (AMP)",
                  description=__doc__, version="0.1.0-mock")
    app.include_router(router)
    app.include_router(make_fault_router(amp_state, "AMP"))
    return app


def create_nimes_app() -> FastAPI:
    router = APIRouter()

    @router.post("/indicators")
    async def submit(req: IndicatorRequest):
        """NOT a real submission.

        The 18 NDP IV Refugee Protection & Management indicators are an OPEN
        QUESTION — the demo submits an illustrative subset and this mock
        accepts whatever it is given.
        """
        await apply_fault(nimes_state, "NIMES")
        now = datetime.now(timezone.utc)
        ref = _ref("NIMES-SUB", req.period, now)
        _NIMES_SUBMISSIONS.append({"reference": ref, "at": now.isoformat(),
                                   **req.model_dump()})
        return {"submission_reference": ref, "accepted": True,
                "indicator_count": len(req.indicators),
                "warning": "MOCK — nothing was sent to NIMES.", "is_mock": True}

    @router.get("/submissions")
    async def submissions():
        return {"count": len(_NIMES_SUBMISSIONS),
                "submissions": _NIMES_SUBMISSIONS, "is_mock": True}

    app = FastAPI(title="MOCK — NIMES (National Integrated M&E Strategy)",
                  description=__doc__, version="0.1.0-mock")
    app.include_router(router)
    app.include_router(make_fault_router(nimes_state, "NIMES"))
    return app
