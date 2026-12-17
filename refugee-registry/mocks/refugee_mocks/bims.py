"""MOCK UNHCR BIMS — biometric matching behind eSignet.

=====================================================================
  THIS IS A MOCK. It is not UNHCR, not BIMS, and talks to nothing.
=====================================================================

WHERE IT SITS

    PBMS  --OIDC-->  eSignet 1.8.0  --mock plugin-->  THIS  (identity system)
                        ^                               |  certificate for
    browser: eSignet's login page  <--SBI 0.9.5-->  MOCK scanner (MOSIP MockMDS,
                                                    127.0.0.1:4501, mocks/mock-mds)

eSignet does not match biometrics itself. It hands the capture to an
"authenticator plugin", which asks an identity system. We run eSignet's own,
unmodified mock plugin (esignet-mock-plugin 1.4.0) and point it here instead of
at MOSIP's mock-identity-system: this service speaks the same REST contract
(/v1/mock-identity-system/...). To use the real thing, swap the plugin or the
URL - nothing in eSignet or PBMS changes. That is the plugin seam.

THE SCANNER ENCRYPTS FOR US, AS A REAL ONE DOES
  MOSIP's MockMDS behaves like a certified scanner: each Auth capture is
  encrypted under the IDENTITY SYSTEM's certificate (AES-256-GCM with a fresh
  key, that key RSA-OAEP-encrypted), and signed with the device's own key.
  MockMDS downloads that certificate before every capture, the way a real
  device service does from MOSIP's ID Authentication:
      POST /v1/authmanager/authenticate/clientidsecretkey   (log in)
      GET  /idauthentication/v1/internal/getCertificate     (the certificate)
  Both are here, because this service holds the private key. So eSignet and
  the browser only ever carry ciphertext; only BIMS can read a capture.

WHAT IT CHECKS, PER CAPTURE
  1. the device signature (RS256, certificate in the token's x5c header);
  2. purpose Auth, and encrypted for OUR certificate (thumbprint);
  3. decrypts it - an ISO 19794 finger, face or iris record;
  4. matches it against the record enrolled for the ID that was typed.

MATCHING, AND WHY IT IS EXACT
  Every enrolment is SYNTHETIC: refugee_mocks/biometric_samples.py draws each
  fictional person's finger, face and iris from their ProGres ID. MockMDS's
  image is built from the same code, and MockMDS sends a profile's file as it
  is, so a genuine capture equals the enrolment byte for byte and anyone else's
  does not. (A real matcher scores two different captures of one finger; a
  mock scanner has no second capture to offer.) MOSIP's own mock identity
  system accepts ANY biometric (`authStatus = true; //TODO`); this one does not.

WHAT IT RETURNS - THE SAME POLICY AS THE ProGres MOCK
  A match result and a reference. The user info it gives eSignet holds the
  token subject, the ProGres ID (only if the refugee consented on the eSignet
  page) and the match reference. No name, photo, date of birth or any other
  profile data, because RPCMS is authentication, not eKYC. Whether a record is
  active is read from data/progres_individuals.json, so BIMS and ProGres can
  never disagree.

WHO IS AT THE SCANNER
  Not decided here. There is nobody in front of a mock scanner, so the scanner
  asks: ./run.sh scanner runs MockMDS in a terminal, and at every capture that
  terminal asks for the ProGres ID of the person at the scanner (RPCMS patch 3,
  mocks/mock-mds/README.md). This service only sees the capture it is sent.

NOT DONE, ON PURPOSE
  * The device certificate is not checked against a device registry or a
    root CA (MockMDS's keys are MOSIP's published test keys anyway).
  * The key pair is made at start-up and kept in memory: a restart between a
    capture and its match fails that one attempt, which is simply retried.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.x509.oid import NameOID
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse

from .biometric_samples import FILES, iso_record
from .faults import FaultState, apply_fault, make_fault_router
from .seed import PROGRES_HOUSEHOLDS

SYSTEM = "BIMS"
state = FaultState()
router = APIRouter()

# The token subject eSignet puts in `sub`. "pairwise" (the default, and what a
# real identity system does) gives each relying party a different opaque value;
# "individual_id" makes `sub` the ProGres ID itself.
PSUT_MODE = os.environ.get("BIMS_PSUT_MODE", "pairwise")
KYC_TOKEN_TTL = timedelta(minutes=int(os.environ.get("BIMS_KYC_TOKEN_TTL_MIN", "10")))
# The credentials MockMDS logs in with (mocks/mock-mds/application.properties).
MDS_CLIENT_ID = os.environ.get("MOCK_MDS_CLIENT_ID", "rpcms-mock-mds")
MDS_SECRET = os.environ.get("MOCK_MDS_SECRET", "mock-not-a-secret")

# One enrolment per fictional ProGres individual, as in UNHCR's systems.
ENROLLED = frozenset(PROGRES_HOUSEHOLDS)


# --------------------------------------------- BIMS's encryption certificate
def _make_certificate():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "MOCK UNHCR BIMS - NOT REAL"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "RPCMS demo mocks")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=365))
            .sign(key, hashes.SHA256()))
    return key, cert


KEY, CERT = _make_certificate()
CERT_PEM = CERT.public_bytes(serialization.Encoding.PEM).decode()
# How MockMDS names the certificate it encrypted for: SHA-256 of the DER, hex.
CERT_THUMBPRINT = hashlib.sha256(CERT.public_bytes(serialization.Encoding.DER)).hexdigest().upper()

# Tokens handed to MockMDS at log-in. In memory, like everything here.
_mds_tokens: set[str] = set()
# kycToken -> what kyc-exchange needs. A restart forgets pending logins, which
# simply fail and are retried.
_tokens: dict[str, dict] = {}
_lock = threading.Lock()
# The last decisions, newest first, for the demo operator (GET /__mock__/log).
_log: list[dict] = []


class CaptureRefused(Exception):
    """A capture BIMS will not even try to match (signature, purpose, key)."""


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


def _device_payload(token: str) -> dict:
    """The capture token's payload, once the device's RS256 signature checks out."""
    try:
        head_b, body_b, sig_b = token.split(".")
        head = json.loads(_b64any(head_b))
        device = x509.load_der_x509_certificate(base64.b64decode(head["x5c"][0]))
    except Exception as exc:
        raise CaptureRefused(f"no device certificate ({type(exc).__name__})") from exc
    if head.get("alg") != "RS256":
        raise CaptureRefused(f"device signature {head.get('alg')}, not RS256")
    try:
        device.public_key().verify(_b64any(sig_b), f"{head_b}.{body_b}".encode(),
                                   padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature as exc:
        raise CaptureRefused("device signature does not verify") from exc
    return json.loads(_b64any(body_b))


def _xor(a: str, b: str) -> bytes:
    """MockMDS's IV and AAD source: the two strings, right-aligned, XORed."""
    x, y = a.encode(), b.encode()
    n = max(len(x), len(y))
    return bytes(p ^ q for p, q in zip(x.rjust(n, b"\0"), y.rjust(n, b"\0")))


def decrypt(item: dict, payload: dict) -> bytes:
    """The ISO record inside one capture, as MockMDS (and a real SBI) encrypts it."""
    if (item.get("thumbprint") or "").upper() != CERT_THUMBPRINT:
        raise CaptureRefused("encrypted for another certificate")
    try:
        key = KEY.decrypt(_b64any(item["sessionKey"]),
                          padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),
                                       algorithm=hashes.SHA256(), label=None))
        mix = _xor(payload["timestamp"], payload["transactionId"])
        return AESGCM(key).decrypt(mix[-12:], _b64any(payload["bioValue"]), mix[-16:])
    except (InvalidTag, ValueError, KeyError) as exc:
        raise CaptureRefused(f"does not decrypt ({type(exc).__name__})") from exc


def captures(biometrics: str) -> list[dict]:
    """The modality and ISO record of each capture in an eSignet BIO challenge.

    The challenge is what eSignet's login page sends: base64 of the JSON list
    the scanner returned (each item's `error` removed), each item's `data` a
    device-signed token whose `bioValue` is encrypted for BIMS.
    """
    out = []
    for item in json.loads(_b64any(biometrics)):
        payload = _device_payload(item["data"])
        if payload.get("purpose") != "Auth":
            raise CaptureRefused(f"purpose {payload.get('purpose')!r}, not Auth")
        out.append({"type": payload.get("bioType"), "record": decrypt(item, payload),
                    "transaction": payload.get("transactionId")})
    return out


def match(individual_id: str, biometrics: str) -> tuple[bool, str]:
    """(matched, why). `why` is for the mock's own log only."""
    if individual_id not in ENROLLED:
        return False, "not enrolled"
    try:
        caps = captures(biometrics)
    except CaptureRefused as exc:
        return False, f"capture refused: {exc}"
    except Exception as exc:  # malformed challenge
        return False, f"unreadable capture ({type(exc).__name__})"
    if not any(c["type"] in FILES
               and hmac.compare_digest(c["record"], iso_record(individual_id, c["type"]))
               for c in caps):
        return False, "no match"
    if not PROGRES_HOUSEHOLDS[individual_id]["active"]:
        return False, "matched, but the ProGres record is not active"
    return True, "match"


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


# ------------------------------------------- what MockMDS calls, per capture
@router.post("/v1/authmanager/authenticate/clientidsecretkey")
async def mds_login(request: Request):
    req = ((await request.json()) or {}).get("request") or {}
    if req.get("clientId") != MDS_CLIENT_ID or req.get("secretKey") != MDS_SECRET:
        return JSONResponse(_wrap(errors=[{"errorCode": "KER-ATH-401",
                                           "message": "Authentication failed"}]), status_code=401)
    token = secrets.token_urlsafe(24)
    with _lock:
        _mds_tokens.add(token)
        while len(_mds_tokens) > 200:
            _mds_tokens.pop()
    return JSONResponse(_wrap(response={"status": "Success", "message": "Clientid and Token combination had been validated successfully"}),
                        headers={"authorization": token})


@router.get("/idauthentication/v1/internal/getCertificate")
async def mds_certificate(request: Request):
    if request.cookies.get("Authorization") not in _mds_tokens:
        return JSONResponse(_wrap(errors=[{"errorCode": "KER-ATH-401",
                                           "message": "Invalid token"}]), status_code=401)
    return _wrap(response={"certificate": CERT_PEM, "certSignRequest": None,
                           "issuedAt": CERT.not_valid_before_utc.isoformat(),
                           "expiryAt": CERT.not_valid_after_utc.isoformat(),
                           "timestamp": _now().isoformat()})


# ------------------------------------------------- what eSignet's plugin calls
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
    ok, why = match(individual_id, body["biometrics"])
    _record({"at": now.isoformat(), "individual_id": individual_id,
             "result": "YES" if ok else "NO", "why": why})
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
    return {"decisions": _log, "is_mock": True}


@router.get("/__mock__/enrolments")
async def enrolments():
    return {"count": len(ENROLLED), "is_mock": True, "modalities": sorted(FILES),
            "enrolled": [{"progres_id": k, "progres_active": PROGRES_HOUSEHOLDS[k]["active"]}
                         for k in sorted(ENROLLED)]}


def create_app() -> FastAPI:
    app = FastAPI(title="MOCK — UNHCR BIMS (biometric matching behind eSignet)",
                  description=__doc__, version="0.3.0-mock")
    app.include_router(router)
    app.include_router(make_fault_router(state, SYSTEM))

    @app.exception_handler(ValueError)
    async def bad_json(_request, exc):
        return JSONResponse(_wrap(errors=[{"errorCode": "invalid_request",
                                           "message": str(exc)}]), status_code=400)

    return app
