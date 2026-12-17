"""Entrypoint. One image, seven services, selected by MOCK_SERVICE.

    MOCK_SERVICE=progres|ursb|ngo-bureau|ugpass|amp|nimes|bims

The MOCK biometric scanner is not here: it is MOSIP's MockMDS (Java), in its
own image built from mock-mds/.

Each runs on its own container and port so a connector points at exactly one
system, exactly as it would in production.
"""

import os

from fastapi import FastAPI

from .bims import create_app as create_bims_app
from .compliance import create_ngo_bureau_app, create_ursb_app
from .progres import create_app as create_progres_app
from .reporting import create_amp_app, create_nimes_app
from .ugpass import create_app as create_ugpass_app

FACTORIES = {
    "progres": create_progres_app,
    "ursb": create_ursb_app,
    "ngo-bureau": create_ngo_bureau_app,
    "ugpass": create_ugpass_app,
    "amp": create_amp_app,
    "nimes": create_nimes_app,
    # Behind eSignet (docker-compose.esignet.yaml), not called by the registry.
    "bims": create_bims_app,
}


def build() -> FastAPI:
    service = os.environ.get("MOCK_SERVICE", "progres")
    if service not in FACTORIES:
        raise SystemExit(
            f"MOCK_SERVICE={service!r} is not one of {sorted(FACTORIES)}"
        )
    app = FACTORIES[service]()

    @app.get("/__mock__/whoami")
    async def whoami():
        return {
            "service": service,
            "is_mock": True,
            "warning": "This is a MOCK. It is not the real system and talks to nothing.",
        }

    return app


app = build()
