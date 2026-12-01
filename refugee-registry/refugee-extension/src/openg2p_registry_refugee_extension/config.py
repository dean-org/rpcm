from openg2p_registry_core.config import Settings as CoreSettings
from pydantic_settings import SettingsConfigDict

from . import __version__


class Settings(CoreSettings):
    model_config = SettingsConfigDict(
        env_prefix="registry_extensions_", env_file=".env", extra="allow"
    )

    openapi_title: str = "RPCMS Registry Extension"
    openapi_description: str = """
        Refugee Partnership Coordination & Monitoring System — registry extension.

        RPCMS records assistance delivered by partners. It makes no payments.
        Refugee identity is verified against UNHCR ProGres v4 by authentication
        only (yes/no + reference + time); no ProGres profile data is stored.
        """
    openapi_version: str = __version__
