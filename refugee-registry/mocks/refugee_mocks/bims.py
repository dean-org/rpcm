"""MOCK UNHCR BIMS — biometric matching behind eSignet.

=====================================================================
  THIS IS A MOCK. It is not UNHCR, not BIMS, and talks to nothing.
=====================================================================

WHERE IT SITS

    PBMS  --OIDC-->  eSignet 1.8.0  --mock plugin-->  THIS  (identity system)
                        ^
    browser: eSignet's login page  <--SBI-->  mock scanner (sbi.py, :4501)

eSignet does not match biometrics itself. It hands the capture to an
"authenticator plugin", which asks an identity system. We run eSignet's own,
unmodified mock plugin (esignet-mock-plugin 1.4.0) and point it here instead of
at MOSIP's mock-identity-system: this service speaks the same REST contract
(/v1/mock-identity-system/...). To use the real thing, swap the plugin or the
URL - nothing in eSignet or PBMS changes. That is the plugin seam.

WHAT IT DOES THAT MOSIP'S MOCK DOES NOT
  MOSIP's mock-identity-system accepts ANY biometric (`authStatus = true;
  //TODO`). This one actually compares: it decodes the capture, takes the
  template, and scores it against the template enrolled for the ID that was
  typed. A different person, an unenrolled person or an inactive ProGres
  record fails.

WHAT IT RETURNS - THE SAME POLICY AS THE ProGres MOCK
  A match result and a reference. The user info it gives eSignet holds the
  token subject, the ProGres ID (only if the refugee consented on the eSignet
  page) and the match reference. No name, photo, date of birth or any other
  profile data, because RPCMS is authentication, not eKYC.

  The enrolments are FICTIONAL (data/bims_biometrics.json, written by
  scripts/make_mock_biometrics.py). Whether a record is active is read from
  data/progres_individuals.json, so BIMS and ProGres can never disagree.

NOT DONE, ON PURPOSE (a real system must)
  * The capture is not encrypted. A real SBI encrypts each biometric with a
    session key under the identity system's certificate; the mock scanner
    sends it in the clear and this mock reads it in the clear.
  * The device's signatures are not checked.
"""

import base64
import hashlib
import json
import os
import secrets
import threading
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse

from .faults import FaultState, apply_fault, make_fault_router
from .seed import PROGRES_HOUSEHOLDS, _load

SYSTEM = "BIMS"
state = FaultState()
router = APIRouter()

# Fraction of template bytes that must agree. The mock scanner flips about 4%
# of the bytes of a genuine capture, so a real match scores ~0.96 and a
# stranger ~0.004.
THRESHOLD = float(os.environ.get("BIMS_MATCH_THRESHOLD", "0.9"))
# The token subject eSignet puts in `sub`. "pairwise" (the default, and what a
# real identity system does) gives each relying party a different opaque value;
# "individual_id" makes `sub` the ProGres ID itself.
PSUT_MODE = os.environ.get("BIMS_PSUT_MODE", "pairwise")
KYC_TOKEN_TTL = timedelta(minutes=int(os.environ.get("BIMS_KYC_TOKEN_TTL_MIN", "10")))

_FILE = _load("bims_biometrics.json") or {"enrolments": []}
ENROLMENTS = {
    e["progres_id"]: {"Finger": base64.b64decode(e["finger"]),
                      "Face": base64.b64decode(e["face"])}
    for e in _FILE["enrolments"]
}

# kycToken -> what kyc-exchange needs. In memory: a restart forgets pending
# logins, which simply fail and are retried.
_tokens: dict[str, dict] = {}
_lock = threading.Lock()
# The last decisions, newest first, for the demo operator (GET /__mock__/log).
_log: list[dict] = []


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _wrap(response=None, errors=None) -> dict:
    """mock-identity-system's ResponseWrapper."""
    return {"responseTime": _now().strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "response": response, "errors": errors or []}


def _b64any(text: str) -> bytes:
    text = text.strip()
    return base64.urlsafe_b64decode(text.replace("+", "-").replace("/", "_")
                                    + "=" * (-len(text) % 4))


def _jwt_payload(token: str) -> dict:
    return json.loads(_b64any(token.split(".")[1]))


def score(captured: bytes, enrolled: bytes) -> float:
    if not captured or len(captured) != len(enrolled):
        return 0.0
    return sum(a == b for a, b in zip(captured, enrolled)) / len(enrolled)


def captures(biometrics: str) -> list[dict]:
    """The modality and template of each capture in an eSignet BIO challenge.

    The challenge is what eSignet's login page sends: base64 of the JSON list
    the SBI device returned, each item's `data` a JWT whose payload carries
    `bioType` and `bioValue`.
    """
    out = []
    for item in json.loads(_b64any(biometrics)):
        payload = _jwt_payload(item["data"])
        out.append({"type": payload.get("bioType"),
                    "template": _b64any(payload.get("bioValue") or ""),
                    "transaction": payload.get("transactionId")})
    return out


def match(individual_id: str, biometrics: str) -> tuple[bool, float, str]:
    """(matched, best score, why). `why` is for the mock's own log only."""
    record = PROGRES_HOUSEHOLDS.get(individual_id)
    enrolled = ENROLMENTS.get(individual_id)
    if not enrolled:
        return False, 0.0, "not enrolled"
    try:
        caps = captures(biometrics)
    except Exception as exc:  # malformed capture
        return False, 0.0, f"unreadable capture ({type(exc).__name__})"
    best = max((score(c["template"], enrolled.get(c["type"], b"")) for c in caps),
               default=0.0)
    if best < THRESHOLD:
        return False, best, "no match"
    if not (record and record["active"]):
        return False, best, "matched, but the ProGres record is not active"
    return True, best, "match"


def _psut(individual_id: str, relying_party: str) -> str:
    if PSUT_MODE == "individual_id":
        return individual_id
    digest = hashlib.sha3_256(f"{individual_id}{relying_party}".encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _reference(individual_id: str, now: datetime) -> str:
    digest = hashlib.sha256(f"{individual_id}{now.isoformat()}".encode()).hexdigest()
    return f"BIMS-AUTH-{now:%Y%m%d}-{digest[:6].upper()}"


def _record(entry: dict) -> None:
    _log.insert(0, entry)
    del _log[50:]


@router.post("/v1/mock-identity-system/v2/kyc-auth/{relying_party}/{client_id}")
@router.post("/v1/mock-identity-system/kyc-auth/{relying_party}/{client_id}")
async def kyc_auth(relying_party: str, client_id: str, request: Request):
    await apply_fault(state, SYSTEM)
    body = await request.json()
    individual_id = (body.get("individualId") or "").strip()
    now = _now()
    if not body.get("biometrics"):
        # BIMS matches biometrics and nothing else: no OTP, PIN or password.
        _record({"at": now.isoformat(), "individual_id": individual_id,
                 "result": "refused", "why": "no biometric in the request"})
        return _wrap(errors=[{"errorCode": "auth_factor_not_supported",
                              "message": "BIMS authenticates biometrics only"}])
    ok, best, why = match(individual_id, body["biometrics"])
    _record({"at": now.isoformat(), "individual_id": individual_id,
             "result": "YES" if ok else "NO", "score": round(best, 3), "why": why})
    if not ok:
        # Never say why to the caller: like ProGres, BIMS does not tell the
        # relying party whether the person is unknown, inactive or someone else.
        return _wrap(response={"authStatus": False, "kycToken": None,
                               "partnerSpecificUserToken": None},
                     errors=[{"errorCode": "auth_failed",
                              "message": "Biometric authentication failed"}])
    kyc_token = secrets.token_urlsafe(32)
    psut = _psut(individual_id, relying_party)
    with _lock:
        for k in [k for k, v in _tokens.items() if v["expires"] < now]:
            del _tokens[k]
        _tokens[kyc_token] = {"individual_id": individual_id, "psut": psut,
                              "reference": _reference(individual_id, now),
                              "expires": now + KYC_TOKEN_TTL}
    return _wrap(response={"authStatus": True, "kycToken": kyc_token,
                           "partnerSpecificUserToken": psut, "claimMetadata": {}})


@router.post("/v1/mock-identity-system/kyc-exchange/{relying_party}/{client_id}")
@router.post("/v1/mock-identity-system/v2/kyc-exchange/{relying_party}/{client_id}")
@router.post("/v1/mock-identity-system/v3/kyc-exchange/{relying_party}/{client_id}")
async def kyc_exchange(relying_party: str, client_id: str, request: Request):
    await apply_fault(state, SYSTEM)
    body = await request.json()
    with _lock:
        tok = _tokens.pop(body.get("kycToken") or "", None)
    if not tok or tok["expires"] < _now() or tok["individual_id"] != body.get("individualId"):
        return _wrap(errors=[{"errorCode": "invalid_transaction",
                              "message": "Unknown or expired KYC token"}])
    accepted = set(body.get("acceptedClaims") or [])
    if body.get("acceptedClaimDetail"):
        accepted |= set(body["acceptedClaimDetail"])
    kyc = {"sub": tok["psut"], "auth_reference": tok["reference"]}
    if "individual_id" in accepted:
        kyc["individual_id"] = tok["individual_id"]
    # Plain JSON, base64-encoded: eSignet 1.8 signs it with its own key, so the
    # relying party checks the user info against eSignet's published keys.
    return _wrap(response={"kyc": base64.b64encode(json.dumps(kyc).encode()).decode()})


@router.post("/v1/mock-identity-system/send-otp/{relying_party}/{client_id}")
async def send_otp(relying_party: str, client_id: str):
    return _wrap(errors=[{"errorCode": "send_otp_failed",
                          "message": "BIMS authenticates biometrics only"}])


@router.get("/v1/mock-identity-system/keys.json")
async def keys():
    # No signing keys of our own: eSignet signs the user info (see above).
    return _wrap(response={"allCertificates": []})


@router.get("/__mock__/log")
async def log():
    """The last 50 match decisions, with the reason a real BIMS never returns."""
    return {"threshold": THRESHOLD, "decisions": _log, "is_mock": True}


@router.get("/__mock__/enrolments")
async def enrolments():
    return {"count": len(ENROLMENTS), "is_mock": True,
            "enrolled": [{"progres_id": k,
                          "progres_active": bool(PROGRES_HOUSEHOLDS.get(k, {}).get("active"))}
                         for k in ENROLMENTS]}


def create_app() -> FastAPI:
    app = FastAPI(title="MOCK — UNHCR BIMS (biometric matching behind eSignet)",
                  description=__doc__, version="0.1.0-mock")
    app.include_router(router)
    app.include_router(make_fault_router(state, SYSTEM))

    @app.exception_handler(ValueError)
    async def bad_json(_request, exc):
        return JSONResponse(_wrap(errors=[{"errorCode": "invalid_request",
                                           "message": str(exc)}]), status_code=400)

    return app
