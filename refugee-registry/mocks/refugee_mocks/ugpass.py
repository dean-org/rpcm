"""MOCK UGPass (NITA-U) — signing requests, biometric confirmation, e-Seals.

=====================================================================
  THIS IS A MOCK. It is not NITA-U and not UGPass.
=====================================================================

ASSUMPTION TO CONFIRM WITH NITA-U: that NGOs can onboard to UGPass as
organisations and hold e-Seals. Organisation onboarding and e-Seals are listed
UGPass services, but this has not been confirmed for NGOs. The demo shows it as
assumed, and says so on screen.

The mock signs with a real ECDSA P-256 key generated at start-up, so the
"verify QR" step actually verifies and tampering actually breaks it. The
CRYPTOGRAPHY is real; the IDENTITY and the AUTHORITY behind it are fictional.
"""

import hashlib
from datetime import datetime, timezone

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import APIRouter, FastAPI, HTTPException
from pydantic import BaseModel

from .faults import FaultState, apply_fault, make_fault_router
from .seed import UGPASS_ORGANISATIONS, UGPASS_SIGNATORIES

SYSTEM = "UGPass"
state = FaultState()

# One keypair per signatory and per organisation, generated at start-up.
_KEYS: dict[str, ec.EllipticCurvePrivateKey] = {}
# document_sha256 -> list of signatures applied to it
_SIGNATURES: dict[str, list[dict]] = {}


def _key(holder: str) -> ec.EllipticCurvePrivateKey:
    if holder not in _KEYS:
        _KEYS[holder] = ec.generate_private_key(ec.SECP256R1())
    return _KEYS[holder]


class SignRequest(BaseModel):
    document_sha256: str
    holder: str   # a signatory id or an organisation id


class SignResponse(BaseModel):
    signed: bool
    holder: str
    holder_name: str
    kind: str            # PERSONAL | ORG_SEAL
    signature_reference: str
    signature_b64: str
    public_key_pem: str
    signed_at: str
    is_mock: bool = True


def _sign(document_sha256: str, holder: str, kind: str, name: str) -> SignResponse:
    now = datetime.now(timezone.utc)
    key = _key(holder)
    signature = key.sign(bytes.fromhex(document_sha256), ec.ECDSA(hashes.SHA256()))
    pem = key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    import base64

    sig_b64 = base64.b64encode(signature).decode()
    ref = f"UGP-{kind[:3]}-{now:%Y%m%d}-{hashlib.sha256(signature).hexdigest()[:6].upper()}"
    _SIGNATURES.setdefault(document_sha256, []).append(
        {"holder": holder, "kind": kind, "signature_b64": sig_b64, "public_key_pem": pem}
    )
    return SignResponse(
        signed=True, holder=holder, holder_name=name, kind=kind,
        signature_reference=ref, signature_b64=sig_b64,
        public_key_pem=pem, signed_at=now.isoformat(),
    )


def create_app() -> FastAPI:
    router = APIRouter()

    @router.post("/sign", response_model=SignResponse)
    async def sign(req: SignRequest) -> SignResponse:
        await apply_fault(state, SYSTEM)
        if req.holder in UGPASS_SIGNATORIES:
            return _sign(req.document_sha256, req.holder, "PERSONAL",
                         UGPASS_SIGNATORIES[req.holder])
        if req.holder in UGPASS_ORGANISATIONS:
            return _sign(req.document_sha256, req.holder, "ORG_SEAL",
                         UGPASS_ORGANISATIONS[req.holder])
        raise HTTPException(404, f"MOCK UGPass: unknown holder {req.holder!r}")

    @router.get("/verify/{document_sha256}")
    async def verify(document_sha256: str):
        """Re-checks every signature against the document hash.

        Change one byte of the MoU and the hash changes, so no signature on
        record matches it and verification fails — which is exactly what the
        demo's 'Tamper: change the amount' button demonstrates.
        """
        await apply_fault(state, SYSTEM)
        import base64

        sigs = _SIGNATURES.get(document_sha256, [])
        results = []
        for s in sigs:
            pub = serialization.load_pem_public_key(s["public_key_pem"].encode())
            try:
                pub.verify(
                    base64.b64decode(s["signature_b64"]),
                    bytes.fromhex(document_sha256),
                    ec.ECDSA(hashes.SHA256()),
                )
                ok = True
            except Exception:
                ok = False
            results.append({"holder": s["holder"], "kind": s["kind"], "valid": ok})
        return {
            "document_sha256": document_sha256,
            "verified": bool(results) and all(r["valid"] for r in results),
            "signature_count": len(results),
            "signatures": results,
            "is_mock": True,
        }

    app = FastAPI(title="MOCK — UGPass (NITA-U)", description=__doc__,
                  version="0.1.0-mock")
    app.include_router(router)
    app.include_router(make_fault_router(state, SYSTEM))
    return app
