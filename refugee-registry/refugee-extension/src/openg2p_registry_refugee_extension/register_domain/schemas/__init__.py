"""Domain schemas, resolved BY NAME by the platform.

For each register mnemonic the core looks up, in this module:

    G2PRegisterSchema{Mnemonic}
    G2PRegisterHistorySchema{Mnemonic}
    G2PIntakeFormSchema{Mnemonic}

If this module is missing or a name does not resolve, saving an intake form
fails with SYS-ERR-001. The names must match `register_mnemonic` in
meta_data/register-metadata/g2p_register_definitions.sql exactly.
"""

from .assistance import (
    G2PIntakeFormSchemaAssistanceLedger,
    G2PIntakeFormSchemaAssistanceReferral,
    G2PRegisterHistorySchemaAssistanceLedger,
    G2PRegisterHistorySchemaAssistanceReferral,
    G2PRegisterSchemaAssistanceLedger,
    G2PRegisterSchemaAssistanceReferral,
)
from .household_member import (
    G2PIntakeFormSchemaHouseholdMember,
    G2PRegisterHistorySchemaHouseholdMember,
    G2PRegisterSchemaHouseholdMember,
)
from .ngo_partner import (
    G2PIntakeFormSchemaNGOPartner,
    G2PRegisterHistorySchemaNGOPartner,
    G2PRegisterSchemaNGOPartner,
)
from .refugee_household import (
    G2PIntakeFormSchemaRefugeeHousehold,
    G2PRegisterHistorySchemaRefugeeHousehold,
    G2PRegisterSchemaRefugeeHousehold,
)
from .survey_and_renewal import (
    G2PIntakeFormSchemaIdRenewalRequest,
    G2PIntakeFormSchemaSelfRelianceSurvey,
    G2PRegisterHistorySchemaIdRenewalRequest,
    G2PRegisterHistorySchemaSelfRelianceSurvey,
    G2PRegisterSchemaIdRenewalRequest,
    G2PRegisterSchemaSelfRelianceSurvey,
)

__all__ = [
    "G2PRegisterSchemaNGOPartner",
    "G2PRegisterHistorySchemaNGOPartner",
    "G2PIntakeFormSchemaNGOPartner",
    "G2PRegisterSchemaRefugeeHousehold",
    "G2PRegisterHistorySchemaRefugeeHousehold",
    "G2PIntakeFormSchemaRefugeeHousehold",
    "G2PRegisterSchemaAssistanceLedger",
    "G2PRegisterHistorySchemaAssistanceLedger",
    "G2PIntakeFormSchemaAssistanceLedger",
    "G2PRegisterSchemaAssistanceReferral",
    "G2PRegisterHistorySchemaAssistanceReferral",
    "G2PIntakeFormSchemaAssistanceReferral",
    "G2PRegisterSchemaSelfRelianceSurvey",
    "G2PRegisterHistorySchemaSelfRelianceSurvey",
    "G2PIntakeFormSchemaSelfRelianceSurvey",
    "G2PRegisterSchemaIdRenewalRequest",
    "G2PRegisterHistorySchemaIdRenewalRequest",
    "G2PIntakeFormSchemaIdRenewalRequest",
    "G2PRegisterSchemaHouseholdMember",
    "G2PRegisterHistorySchemaHouseholdMember",
    "G2PIntakeFormSchemaHouseholdMember",
]
