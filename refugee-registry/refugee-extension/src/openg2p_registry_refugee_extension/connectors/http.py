"""HTTP connector implementations.

ONE implementation serves both the mocks and the real systems. The mock and the
real endpoint are selected by configuration, not by code:

    RPCMS_PROGRES_CONNECTOR=mock|http
    RPCMS_PROGRES_BASE_URL=http://refugee-mock-progres:8000

Pointing the base URL at a real ProGres gateway and flipping the connector is
the whole migration path. The calling services never learn which one answered,
except through `is_mock` on the result, which exists so the UI can keep showing
the "MOCK" badge honestly.

Why there is no separate "mock connector" class: a fake client that returns
canned objects in-process would NOT exercise serialisation, timeouts, retries
or error handling, so it would prove nothing about the real integration. The
mocks are real HTTP services for exactly that reason.
"""

from __future__ import annotations

from datetime import date, datetime

import httpx

from .base import (
    AmpConnector,
    AmpRecord,
    ComplianceCheckResult,
    NgoBureauConnector,
    NimesConnector,
    ProgresAuthResult,
    ProgresConnector,
    SignatureResult,
    UgPassConnector,
    UrsbConnector,
)

DEFAULT_TIMEOUT = 10.0


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _d(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


class _HttpBase:
    def __init__(self, base_url: str, timeout: float = DEFAULT_TIMEOUT):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def _get(self, path: str) -> dict:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            r = await client.get(f"{self.base_url}{path}")
            r.raise_for_status()
            return r.json()

    async def _post(self, path: str, payload: dict) -> dict:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            r = await client.post(f"{self.base_url}{path}", json=payload)
            r.raise_for_status()
            return r.json()


class HttpProgresConnector(_HttpBase, ProgresConnector):
    async def authenticate(
        self, progres_id: str, biometric_payload: bytes | None = None
    ) -> ProgresAuthResult:
        try:
            data = await self._post(
                "/v4/authenticate",
                {"progres_id": progres_id, "biometric": "captured" if biometric_payload else None},
            )
        except (httpx.HTTPError, httpx.TimeoutException):
            # ProGres authentication NEEDS a connection. If it is unreachable
            # the honest answer is UNAVAILABLE — never a silent YES, and never
            # a cached previous answer.
            return ProgresAuthResult(outcome="UNAVAILABLE", reference=None,
                                     authenticated_at=None, is_mock=True)
        return ProgresAuthResult(
            outcome=data["outcome"],
            reference=data.get("reference"),
            authenticated_at=_dt(data.get("authenticated_at")),
            is_mock=data.get("is_mock", True),
        )


class HttpUrsbConnector(_HttpBase, UrsbConnector):
    async def verify_registration(self, ursb_registration_no: str) -> ComplianceCheckResult:
        data = await self._get(f"/registrations/{ursb_registration_no}")
        return ComplianceCheckResult(
            passed=data["passed"], reference=data.get("reference"),
            checked_at=_dt(data.get("checked_at")), detail=data.get("detail"),
            is_mock=data.get("is_mock", True),
        )


class HttpNgoBureauConnector(_HttpBase, NgoBureauConnector):
    async def verify_permit(self, permit_no: str) -> ComplianceCheckResult:
        data = await self._get(f"/permits/{permit_no}")
        return ComplianceCheckResult(
            passed=data["passed"], reference=data.get("reference"),
            checked_at=_dt(data.get("checked_at")),
            permit_expiry=_d(data.get("permit_expiry")),
            detail=data.get("detail"), is_mock=data.get("is_mock", True),
        )


class HttpUgPassConnector(_HttpBase, UgPassConnector):
    async def request_signature(self, document_sha256: str, signatory: str) -> SignatureResult:
        data = await self._post("/sign", {"document_sha256": document_sha256, "holder": signatory})
        return SignatureResult(
            signed=data["signed"], signatory=data.get("holder_name", signatory),
            signature_reference=data.get("signature_reference"),
            signed_at=_dt(data.get("signed_at")), document_sha256=document_sha256,
            is_mock=data.get("is_mock", True),
        )

    async def apply_org_seal(self, document_sha256: str, organisation: str) -> SignatureResult:
        return await self.request_signature(document_sha256, organisation)

    async def verify(self, document_sha256: str) -> bool:
        data = await self._get(f"/verify/{document_sha256}")
        return bool(data.get("verified"))


class HttpAmpConnector(_HttpBase, AmpConnector):
    async def get_record(self, amp_reference: str) -> AmpRecord | None:
        try:
            data = await self._get(f"/records/{amp_reference}")
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None
            raise
        return AmpRecord(
            amp_reference=data["amp_reference"], donor=data.get("donor"),
            commitment_ugx=data.get("commitment_ugx"),
            disbursed_ugx=data.get("disbursed_ugx"),
            is_mock=data.get("is_mock", True),
        )

    async def report_expenditure(self, amp_reference: str, amount_ugx: str, period: str) -> str:
        data = await self._post("/expenditure", {"amp_reference": amp_reference,
                                                 "amount_ugx": amount_ugx, "period": period})
        return data["submission_reference"]


class HttpNimesConnector(_HttpBase, NimesConnector):
    async def submit_indicators(self, period: str, indicators: dict) -> str:
        data = await self._post("/indicators", {"period": period, "indicators": indicators})
        return data["submission_reference"]
