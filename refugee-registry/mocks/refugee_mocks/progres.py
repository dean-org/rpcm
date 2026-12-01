"""MOCK UNHCR ProGres v4 — AUTHENTICATION ONLY.

=====================================================================
  THIS IS A MOCK. It is not UNHCR, not ProGres, and talks to nothing.
=====================================================================

The response shape is the whole point of this mock: it returns a yes/no, a
transaction reference and a timestamp, AND NOTHING ELSE. No name, photograph,
date of birth, sex, household composition, nationality, legal status,
protection or case history — because refugees have not consented to their
ProGres data being shared, so the integration is authentication, not eKYC.

If a real connector ever starts returning more than this, that is a POLICY
breach, not a feature. The contract is deliberately this narrow.
"""

import hashlib
from datetime import datetime, timezone

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from .faults import FaultState, apply_fault, make_fault_router
from .seed import PROGRES_CATALOGUE, PROGRES_HOUSEHOLDS

SYSTEM = "ProGres v4"
state = FaultState()
router = APIRouter()


class AuthRequest(BaseModel):
    progres_id: str
    # A real call carries a biometric capture (face or fingerprint, as
    # supported by ProGres v4). The mock accepts and ignores it: it never
    # stores or returns anything derived from it.
    biometric: str | None = None


class AuthResponse(BaseModel):
    """EVERYTHING ProGres is permitted to return. Do not add fields."""

    outcome: str              # YES | NO
    reference: str
    authenticated_at: str
    is_mock: bool = True


def _reference(progres_id: str, now: datetime) -> str:
    digest = hashlib.sha256(f"{progres_id}{now.isoformat()}".encode()).hexdigest()
    return f"PGV4-AUTH-{now:%Y%m%d}-{digest[:6].upper()}"


@router.post("/v4/authenticate", response_model=AuthResponse)
async def authenticate(req: AuthRequest) -> AuthResponse:
    await apply_fault(state, SYSTEM)
    now = datetime.now(timezone.utc)
    record = PROGRES_HOUSEHOLDS.get(req.progres_id)
    # Unknown ID or inactive record -> NO. Never an explanation: ProGres does
    # not tell RPCMS *why*, because that would leak case information.
    outcome = "YES" if record and record["active"] else "NO"
    return AuthResponse(
        outcome=outcome,
        reference=_reference(req.progres_id, now),
        authenticated_at=now.isoformat(),
    )


@router.get("/__mock__/known-ids")
async def known_ids():
    """Which ProGres IDs this mock recognises, and what each is for.

    The real ProGres v4 would never expose this - it is here so a demo operator
    knows what to type. Anything not listed authenticates as NO.
    """
    return {"count": len(PROGRES_CATALOGUE), "individuals": PROGRES_CATALOGUE,
            "unknown_ids_authenticate_as": "NO", "is_mock": True}


def create_app() -> FastAPI:
    app = FastAPI(
        title="MOCK — UNHCR ProGres v4 (authentication only)",
        description=__doc__,
        version="0.1.0-mock",
    )
    app.include_router(router)
    app.include_router(make_fault_router(state, SYSTEM))
    return app
