from enum import Enum


class G2PRegistryType(Enum):
    FARMER = "farmer"
    HOUSEHOLD = "household"
    DISABILITY = "disability"
    # RPCMS: refugee households. Distinct from HOUSEHOLD, which is the generic
    # social-registry household. A refugee household is keyed on a ProGres ID
    # and carries settlement/zone, not dwelling and utilities.
    REFUGEE_HOUSEHOLD = "refugee_household"
