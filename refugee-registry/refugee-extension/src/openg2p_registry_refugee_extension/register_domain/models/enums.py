"""RPCMS state machines — and the one thing that is NOT one.

WHAT BELONGS HERE AND WHAT DOES NOT (C2 in docs/DECISIONS.md)

  Belongs here: RPCMS's own lifecycle states. `ComplianceStatusEnum`,
  `MoUStatusEnum`, `SyncStatusEnum`, `AuthOutcomeEnum` and
  `RenewalRequestStatusEnum` are application state machines. The code that
  transitions them has to know every value, so they are correctly in code.

  Does NOT belong here: assistance type. The workflow document assigns
  "sector and assistance codes" to the **Master Data Service**, alongside the
  settlement and zone hierarchy. An assistance type is reference data that OPM
  maintains, not a state this code transitions — and it is two thirds of the
  national duplicate key, so every partner must read the SAME list. A Python
  enum in one service cannot be that list.

  `AssistanceLedger.assistance_type` is therefore a plain `String` validated
  against the Master Data attribute `ASSISTANCE_TYPE`, using the platform's
  own `G2PAttributeValueValidator`. `DEMO_ASSISTANCE_TYPES` below is only the
  set we SEED INTO Master Data for the demo — a fixture, not an authority.
"""

from enum import StrEnum

# --------------------------------------------------------------------------
# Master Data attribute ids. The names of the code lists RPCMS reads; the
# VALUES live in the Master Data Service, never here.
# --------------------------------------------------------------------------
MASTER_DATA_ATTRIBUTE_ASSISTANCE_TYPE = "ASSISTANCE_TYPE"
MASTER_DATA_ATTRIBUTE_SECTOR = "SECTOR"

# Seed fixture for the demo: the values loaded INTO Master Data so the stack
# has a code list to validate against. Changing this changes the demo seed, NOT
# the national vocabulary. The real list is OPM's (Q6 in docs/DECISIONS.md).
DEMO_ASSISTANCE_TYPES = (
    "CASH_FOR_FOOD",
    "FOOD_IN_KIND",
    "NFI_KIT",
    "SHELTER_SUPPORT",
    "LIVELIHOOD_INPUT",
    "EDUCATION_SUPPORT",
    "WASH_SUPPORT",
    "ELDERLY_SUPPORT",
)

DEMO_SECTORS = ("FOOD_SECURITY", "LIVELIHOODS", "WASH", "EDUCATION", "PROTECTION")


# --------------------------------------------------------------------------
# RPCMS's own state machines.
# --------------------------------------------------------------------------
class ComplianceStatusEnum(StrEnum):
    """Outcome of the URSB + NGO Bureau checks (both MOCK in the demo)."""

    NOT_CHECKED = "NOT_CHECKED"
    PENDING = "PENDING"
    COMPLIANT = "COMPLIANT"
    NON_COMPLIANT = "NON_COMPLIANT"
    EXPIRED = "EXPIRED"


class MoUStatusEnum(StrEnum):
    """Demo step 2. The budget is locked once the MoU reaches SIGNED."""

    DRAFT = "DRAFT"
    AWAITING_SIGNATURES = "AWAITING_SIGNATURES"
    SIGNED = "SIGNED"
    EXPIRED = "EXPIRED"
    TERMINATED = "TERMINATED"


class SyncStatusEnum(StrEnum):
    """Field capture is offline-capable; a record is visible to the duplicate
    check only once SYNCED. An unsynced record on another officer's device is
    invisible nationally — a known limitation, not a bug (Q8)."""

    PENDING = "PENDING"
    SYNCED = "SYNCED"
    FAILED = "FAILED"


class AuthOutcomeEnum(StrEnum):
    """ProGres v4 returns ONLY this, plus a reference and a timestamp."""

    YES = "YES"
    NO = "NO"
    UNAVAILABLE = "UNAVAILABLE"


class DetectionEnum(StrEnum):
    """How a duplicate was caught. BOTH must produce a referral.

    Under concurrency the pre-check and the database constraint WILL disagree:
    two partners can both pass the pre-check and only one insert can win. When
    the constraint wins, the loser still represents a real blocked handover.
    """

    PRECHECK = "PRECHECK"
    RACE = "RACE"


class ReferralStateEnum(StrEnum):
    """The review workflow for a blocked duplicate attempt."""

    OPEN = "OPEN"
    REVIEWED = "REVIEWED"
    DISMISSED = "DISMISSED"


class CaptureModeEnum(StrEnum):
    """How a handover was captured, as distinct from whether it has synced."""

    ONLINE = "ONLINE"
    OFFLINE = "OFFLINE"


class AdapterModeEnum(StrEnum):
    """Whether a row's external result came from a mock or the real system.

    Persisted on the row, not just returned by the connector: six months from
    now nobody can otherwise tell whether a 2026 authentication was real.
    """

    MOCK = "MOCK"
    LIVE = "LIVE"


class RenewalRequestStatusEnum(StrEnum):
    """Demo step 7. The renewal itself happens in ProGres v4, outside RPCMS,
    so the final transition is performed manually by an OPM officer."""

    FLAGGED = "FLAGGED"
    APPOINTMENT_BOOKED = "APPOINTMENT_BOOKED"
    CLOSED_RENEWED = "CLOSED_RENEWED"
    CLOSED_NOT_RENEWED = "CLOSED_NOT_RENEWED"


class ValidationStatusEnum(StrEnum):
    """OPM's decision on a partner, taken with the URSB / NGO Bureau evidence."""

    PENDING = "PENDING"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"


class SexEnum(StrEnum):
    FEMALE = "FEMALE"
    MALE = "MALE"


class RelationshipEnum(StrEnum):
    HEAD = "HEAD"
    SPOUSE = "SPOUSE"
    CHILD = "CHILD"
    PARENT = "PARENT"
    SIBLING = "SIBLING"
    OTHER_RELATIVE = "OTHER_RELATIVE"
    NON_RELATIVE = "NON_RELATIVE"
