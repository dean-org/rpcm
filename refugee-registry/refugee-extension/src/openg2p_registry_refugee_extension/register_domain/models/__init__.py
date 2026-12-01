"""RPCMS registers.

Declared in dependency order: RefugeeHousehold and NGOPartner are the two
top-level REGISTERs; AssistanceLedger references both; SelfRelianceSurvey and
IdRenewalRequest are child TABLEs of RefugeeHousehold.

HouseholdMember — added at the client's request (management demo, Nov 2026).
  It was previously a deliberate omission on consent grounds: a member register
  holds per-person refugee data. It is captured by the partner, never copied
  from ProGres v4, and must hold FICTIONAL data only until OPM and UNHCR settle
  consent. See household_member.py.
"""

from .assistance_ledger import (
    G2PIntakeFormAssistanceLedger,
    G2PRegisterAssistanceLedger,
    G2PRegisterHistoryAssistanceLedger,
)
from .assistance_referral import (
    G2PIntakeFormAssistanceReferral,
    G2PRegisterAssistanceReferral,
    G2PRegisterHistoryAssistanceReferral,
)
from .enums import (
    DEMO_ASSISTANCE_TYPES,
    DEMO_SECTORS,
    MASTER_DATA_ATTRIBUTE_ASSISTANCE_TYPE,
    MASTER_DATA_ATTRIBUTE_SECTOR,
    AdapterModeEnum,
    AuthOutcomeEnum,
    CaptureModeEnum,
    ComplianceStatusEnum,
    DetectionEnum,
    ReferralStateEnum,
    RelationshipEnum,
    SexEnum,
    ValidationStatusEnum,
    MoUStatusEnum,
    RenewalRequestStatusEnum,
    SyncStatusEnum,
)
from .household_member import (
    G2PIntakeFormHouseholdMember,
    G2PRegisterHistoryHouseholdMember,
    G2PRegisterHouseholdMember,
)
from .id_renewal_request import (
    G2PIntakeFormIdRenewalRequest,
    G2PRegisterHistoryIdRenewalRequest,
    G2PRegisterIdRenewalRequest,
)
from .ngo_partner import (
    G2PIntakeFormNGOPartner,
    G2PRegisterHistoryNGOPartner,
    G2PRegisterNGOPartner,
)
from .refugee_household import (
    G2PIntakeFormRefugeeHousehold,
    G2PRegisterHistoryRefugeeHousehold,
    G2PRegisterRefugeeHousehold,
)
from .self_reliance_survey import (
    G2PIntakeFormSelfRelianceSurvey,
    G2PRegisterHistorySelfRelianceSurvey,
    G2PRegisterSelfRelianceSurvey,
)

__all__ = [
    "DEMO_ASSISTANCE_TYPES",
    "DEMO_SECTORS",
    "MASTER_DATA_ATTRIBUTE_ASSISTANCE_TYPE",
    "MASTER_DATA_ATTRIBUTE_SECTOR",
    "AuthOutcomeEnum",
    "ComplianceStatusEnum",
    "MoUStatusEnum",
    "RenewalRequestStatusEnum",
    "SyncStatusEnum",
    "G2PRegisterRefugeeHousehold",
    "G2PRegisterHistoryRefugeeHousehold",
    "G2PIntakeFormRefugeeHousehold",
    "G2PRegisterNGOPartner",
    "G2PRegisterHistoryNGOPartner",
    "G2PIntakeFormNGOPartner",
    "G2PRegisterAssistanceLedger",
    "G2PRegisterAssistanceReferral",
    "G2PRegisterHistoryAssistanceReferral",
    "G2PIntakeFormAssistanceReferral",
    "AdapterModeEnum",
    "CaptureModeEnum",
    "DetectionEnum",
    "ReferralStateEnum",
    "G2PRegisterHistoryAssistanceLedger",
    "G2PIntakeFormAssistanceLedger",
    "G2PRegisterSelfRelianceSurvey",
    "G2PRegisterHistorySelfRelianceSurvey",
    "G2PIntakeFormSelfRelianceSurvey",
    "G2PRegisterHouseholdMember",
    "G2PRegisterHistoryHouseholdMember",
    "G2PIntakeFormHouseholdMember",
    "RelationshipEnum",
    "SexEnum",
    "ValidationStatusEnum",
    "G2PRegisterIdRenewalRequest",
    "G2PRegisterHistoryIdRenewalRequest",
    "G2PIntakeFormIdRenewalRequest",
]
