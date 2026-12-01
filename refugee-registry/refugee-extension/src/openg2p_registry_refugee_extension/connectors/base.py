"""Connector interfaces for the six external systems RPCMS talks to.

EVERY ONE OF THESE IS A MOCK IN THE DEMO. None of them is a real integration.
They are declared as abstract interfaces so that swapping a mock for a real
connector is a configuration change plus one new class, never a rewrite of the
calling code.

    ProGres v4   authentication only — Yes/No, reference, time. Nothing else.
    URSB         Uganda Registration Services Bureau — company registration.
    NGO Bureau   operating permit and its expiry.
    UGPass       NITA-U signing requests, biometric confirmation, org e-Seals.
    AMP          Aid Management Platform — donor funding records.
    NIMES        National Integrated M&E Strategy — quarterly indicators.

Selection is by configuration: `RPCMS_<SYSTEM>_CONNECTOR=mock|http` with
`RPCMS_<SYSTEM>_BASE_URL`. The mock and the real connector implement the same
interface, so the calling service cannot tell them apart — which is the point.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass
from datetime import date, datetime


# --------------------------------------------------------------------------
# ProGres v4 — AUTHENTICATION ONLY
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class ProgresAuthResult:
    """Everything ProGres v4 is permitted to return to RPCMS. Nothing more.

    There is deliberately NO name, photograph, date of birth, sex, household
    composition, nationality, legal status, protection or case history field on
    this object. Refugees have not consented to their ProGres data being
    shared, so the integration is authentication, not eKYC. If a future field
    is added here it is a POLICY change, not a technical one.
    """

    outcome: str               # AuthOutcomeEnum: YES | NO | UNAVAILABLE
    reference: str | None      # e.g. 'PGV4-AUTH-20260305-9A61C2'
    authenticated_at: datetime | None
    is_mock: bool = True


class ProgresConnector(abc.ABC):
    """Answers exactly one question: is this person the holder of this ID, and
    is the record active?"""

    @abc.abstractmethod
    async def authenticate(
        self, progres_id: str, biometric_payload: bytes | None = None
    ) -> ProgresAuthResult:
        ...


# --------------------------------------------------------------------------
# URSB and NGO Bureau — partner compliance
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class ComplianceCheckResult:
    passed: bool
    reference: str | None
    checked_at: datetime | None
    permit_expiry: date | None = None
    detail: str | None = None
    is_mock: bool = True


class UrsbConnector(abc.ABC):
    @abc.abstractmethod
    async def verify_registration(self, ursb_registration_no: str) -> ComplianceCheckResult:
        ...


class NgoBureauConnector(abc.ABC):
    @abc.abstractmethod
    async def verify_permit(self, permit_no: str) -> ComplianceCheckResult:
        ...


# --------------------------------------------------------------------------
# UGPass (NITA-U) — signing
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class SignatureResult:
    signed: bool
    signatory: str
    signature_reference: str | None
    signed_at: datetime | None
    document_sha256: str | None = None
    is_mock: bool = True


class UgPassConnector(abc.ABC):
    """ASSUMPTION, to be confirmed with NITA-U: NGOs can onboard to UGPass as
    organisations and hold e-Seals. Organisation onboarding and e-Seals are
    listed UGPass services, but this has not been confirmed for NGOs."""

    @abc.abstractmethod
    async def request_signature(self, document_sha256: str, signatory: str) -> SignatureResult:
        ...

    @abc.abstractmethod
    async def apply_org_seal(self, document_sha256: str, organisation: str) -> SignatureResult:
        ...

    @abc.abstractmethod
    async def verify(self, document_sha256: str) -> bool:
        ...


# PBMS is NOT here. The registry no longer talks to PBMS at all: the Refugee
# PBMS service (refugee-pbms/) drives the real OpenG2P PBMS through its own
# connector, refugee_pbms_connector. PBMS in turn READS this registry's tables
# through its registry adapter. The old mock-PBMS interface (programmes, zone
# budgets, allocations) described a PBMS that does not exist and was removed.

# --------------------------------------------------------------------------
# AMP and NIMES — funding and national reporting
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class AmpRecord:
    amp_reference: str
    donor: str | None
    commitment_ugx: str | None
    disbursed_ugx: str | None
    is_mock: bool = True


class AmpConnector(abc.ABC):
    @abc.abstractmethod
    async def get_record(self, amp_reference: str) -> AmpRecord | None:
        ...

    @abc.abstractmethod
    async def report_expenditure(self, amp_reference: str, amount_ugx: str, period: str) -> str:
        """Returns a submission reference. NEVER a real submission in the demo."""


class NimesConnector(abc.ABC):
    @abc.abstractmethod
    async def submit_indicators(self, period: str, indicators: dict) -> str:
        """Returns a submission reference. NEVER a real submission in the demo.

        The 18 NDP IV Refugee Protection & Management indicators are an OPEN
        QUESTION — the demo submits an illustrative subset.
        """
