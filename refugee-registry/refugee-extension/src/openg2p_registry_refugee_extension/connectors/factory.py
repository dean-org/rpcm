"""Connector selection, from configuration only.

    REFUGEE_<SYSTEM>_CONNECTOR   mock | http   (both use HTTP; see http.py)
    REFUGEE_<SYSTEM>_BASE_URL    where to reach it

A missing base URL is a hard error rather than a silent fallback: a demo that
quietly stops calling ProGres and keeps approving handovers would be worse than
one that fails loudly.
"""

import os

from .http import (
    HttpAmpConnector,
    HttpNgoBureauConnector,
    HttpNimesConnector,
    HttpProgresConnector,
    HttpUgPassConnector,
    HttpUrsbConnector,
)

_IMPLS = {
    "progres": HttpProgresConnector,
    "ursb": HttpUrsbConnector,
    "ngo_bureau": HttpNgoBureauConnector,
    "ugpass": HttpUgPassConnector,
    "amp": HttpAmpConnector,
    "nimes": HttpNimesConnector,
}

_DEFAULT_URLS = {
    "progres": "http://refugee-mock-progres:8000",
    "ursb": "http://refugee-mock-ursb:8000",
    "ngo_bureau": "http://refugee-mock-ngo-bureau:8000",
    "ugpass": "http://refugee-mock-ugpass:8000",
    "amp": "http://refugee-mock-amp:8000",
    "nimes": "http://refugee-mock-nimes:8000",
}


def get_connector(system: str):
    if system not in _IMPLS:
        raise ValueError(f"unknown external system {system!r}")
    env = system.upper()
    base_url = os.environ.get(f"REFUGEE_{env}_BASE_URL") or _DEFAULT_URLS[system]
    if not base_url:
        raise RuntimeError(
            f"REFUGEE_{env}_BASE_URL is not set and no default exists. Refusing to "
            f"run with {system} silently disabled."
        )
    return _IMPLS[system](base_url)


def is_mock(system: str) -> bool:
    """True when this system is configured as a MOCK. Drives the UI badge."""
    return os.environ.get(f"REFUGEE_{system.upper()}_CONNECTOR", "mock").lower() == "mock"
