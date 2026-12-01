"""MOCK URSB and MOCK NGO Bureau — partner compliance checks.

=====================================================================
  BOTH ARE MOCKS. Neither is the real Uganda Registration Services
  Bureau nor the real NGO Bureau. They talk to nothing.
=====================================================================
"""

import hashlib
from datetime import datetime, timezone

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from .faults import FaultState, apply_fault, make_fault_router
from .seed import NGO_PERMITS, PARTNER_CATALOGUE, URSB_REGISTRATIONS

ursb_state = FaultState()
ngo_state = FaultState()


class CheckResponse(BaseModel):
    passed: bool
    reference: str
    checked_at: str
    detail: str
    permit_expiry: str | None = None
    is_mock: bool = True


def _ref(prefix: str, key: str, now: datetime) -> str:
    digest = hashlib.sha256(f"{key}{now.isoformat()}".encode()).hexdigest()
    return f"{prefix}-{now:%Y%m%d}-{digest[:6].upper()}"


# --------------------------------------------------------------------------
def create_ursb_app() -> FastAPI:
    router = APIRouter()

    @router.get("/registrations/{registration_no}", response_model=CheckResponse)
    async def verify(registration_no: str) -> CheckResponse:
        await apply_fault(ursb_state, "URSB")
        now = datetime.now(timezone.utc)
        rec = URSB_REGISTRATIONS.get(registration_no)
        if rec is None:
            detail, passed = "No such registration number at URSB.", False
        elif rec["status"] != "ACTIVE":
            detail, passed = f"Registration status is {rec['status']}.", False
        else:
            detail, passed = f"{rec['name']} is actively registered.", True
        return CheckResponse(
            passed=passed,
            reference=_ref("URSB", registration_no, now),
            checked_at=now.isoformat(),
            detail=detail,
        )

    @router.get("/__mock__/known-partners")
    async def known_partners():
        """Which registration numbers this mock recognises, and what each answers.

        The real URSB would never expose this - it is here so a demo operator
        knows what to type. Anything not listed fails the check.
        """
        return {"count": len(PARTNER_CATALOGUE), "partners": PARTNER_CATALOGUE,
                "unknown_registration_fails": True, "is_mock": True}

    app = FastAPI(title="MOCK — Uganda Registration Services Bureau (URSB)",
                  description=__doc__, version="0.1.0-mock")
    app.include_router(router)
    app.include_router(make_fault_router(ursb_state, "URSB"))
    return app


# --------------------------------------------------------------------------
def create_ngo_bureau_app() -> FastAPI:
    router = APIRouter()

    @router.get("/permits/{permit_no:path}", response_model=CheckResponse)
    async def verify(permit_no: str) -> CheckResponse:
        await apply_fault(ngo_state, "NGO Bureau")
        now = datetime.now(timezone.utc)
        rec = NGO_PERMITS.get(permit_no)
        if rec is None:
            return CheckResponse(
                passed=False,
                reference=_ref("NGOB", permit_no, now),
                checked_at=now.isoformat(),
                detail="No such operating permit at the NGO Bureau.",
            )
        passed = rec["status"] == "VALID"
        return CheckResponse(
            passed=passed,
            reference=_ref("NGOB", permit_no, now),
            checked_at=now.isoformat(),
            detail=f"{rec['organisation']}: permit {rec['status']}.",
            permit_expiry=rec["expiry"],
        )

    @router.get("/__mock__/known-partners")
    async def known_partners():
        """Which permits this mock recognises, and what each answers.

        The real NGO Bureau would never expose this - it is here so a demo
        operator knows what to type. Anything not listed fails the check.
        """
        return {"count": len(PARTNER_CATALOGUE), "partners": PARTNER_CATALOGUE,
                "unknown_permit_fails": True, "is_mock": True}

    app = FastAPI(title="MOCK — Uganda NGO Bureau",
                  description=__doc__, version="0.1.0-mock")
    app.include_router(router)
    app.include_router(make_fault_router(ngo_state, "NGO Bureau"))
    return app
