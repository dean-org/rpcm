"""Functional IDs for the refugee registry.

`functional_id_generation_required` is TRUE on several registers, so when a
record is created the platform asks for a prefix/suffix. Without this service
the core's factory falls back to a default and the references are meaningless.

The prefixes follow the references used in the workflow document:

    RefugeeHousehold    the ProGres ID itself is the reference, so no prefix
                        is imposed - the household is known by UGA-00423318.
    NGOPartner          PRT-   e.g. PRT-2026-0187
    AssistanceLedger    DST-   e.g. DST-NHU-0305-00214 (distribution)
    AssistanceReferral  REF-
    SelfRelianceSurvey  SR-
    IdRenewalRequest    REQ-   e.g. REQ-BDB-2026-11842
"""

from openg2p_fastapi_common.service import BaseService
from openg2p_registry_core.interfaces import G2PIdGeneratorInterface, IdAffix
from openg2p_registry_core.models.g2p_register import G2PRegister

PREFIXES = {
    "refugeehousehold": "",
    "ngopartner": "PRT-",
    "assistanceledger": "DST-",
    "assistancereferral": "REF-",
    "selfreliancesurvey": "SR-",
    "idrenewalrequest": "REQ-",
}


class G2PIdGeneratorService(BaseService, G2PIdGeneratorInterface):
    def generate_prefix_suffix(
        self, g2p_register: G2PRegister, register_mnemonic: str
    ) -> IdAffix:
        prefix = PREFIXES.get((register_mnemonic or "").lower(), "REG-")
        return IdAffix(prefix=prefix, suffix="")
