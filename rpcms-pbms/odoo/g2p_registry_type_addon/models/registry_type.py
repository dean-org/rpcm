from enum import Enum


class G2PTargetModelMapping:
    """RPCMS serves one register: refugee households.

    Upstream PBMS ships farmer, household and disability as well. RPCMS is a
    refugee system, so offering them in Base Registry only invited someone to
    pick a register with no data behind it. The adapters still CAN serve the
    others (see extensions/registry-adapters) - this is the list PBMS's UI
    offers, and it is deliberately one entry long.
    """

    MODEL_MAPPING = {
        "refugee_household": "g2p.register.refugee_households",
    }

    @classmethod
    def get_target_model_name(cls, key):
        return cls.MODEL_MAPPING.get(key)


class G2PRegistryType(Enum):
    REFUGEE_HOUSEHOLD = "refugee_household"

    @classmethod
    def selection(cls):
        return [(member.value, member.name.replace("_", " ").title()) for member in cls]
