"""Integration test: the real connector classes against the running mocks.

Requires `docker compose -f dev/compose/docker-compose.mocks.yaml up -d`.
Skipped automatically when the mocks are not reachable.

This is the test that proves the connector seam: the same classes that would
talk to ProGres, URSB, the NGO Bureau, UGPass, AMP and NIMES are exercised over
real HTTP, with real serialisation, real timeouts and real error handling.
"""

import hashlib
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from openg2p_registry_refugee_extension.connectors.http import (  # noqa: E402
    HttpNgoBureauConnector,
    HttpProgresConnector,
    HttpUgPassConnector,
    HttpUrsbConnector,
)

# The four external systems this registry talks to. AMP and NIMES are
# reporting-side and belong with the programme service, not here.
HOSTS = {
    "progres": "http://localhost:18101",
    "ursb": "http://localhost:18102",
    "ngo_bureau": "http://localhost:18103",
    "ugpass": "http://localhost:18104",
}


def _up(url: str) -> bool:
    try:
        return httpx.get(f"{url}/__mock__/whoami", timeout=3).status_code == 200
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not all(_up(u) for u in HOSTS.values()),
    reason="the mocks are not running (./run.sh)",
)


@pytest.mark.asyncio
async def test_progres_returns_yes_and_nothing_else():
    result = await HttpProgresConnector(HOSTS["progres"]).authenticate("UGA-00423318")
    assert result.outcome == "YES"
    assert result.reference.startswith("PGV4-AUTH-")
    assert result.authenticated_at is not None
    # The contract: no personal data on the result object, at all.
    forbidden = {"name", "photo", "date_of_birth", "sex", "nationality",
                 "household_size", "legal_status"}
    assert forbidden.isdisjoint(vars(result))


@pytest.mark.asyncio
async def test_progres_inactive_record_is_no():
    result = await HttpProgresConnector(HOSTS["progres"]).authenticate("UGA-00402277")
    assert result.outcome == "NO"


@pytest.mark.asyncio
async def test_progres_unavailable_is_never_a_silent_yes():
    """An unreachable ProGres must yield UNAVAILABLE, not YES."""
    result = await HttpProgresConnector("http://127.0.0.1:1", timeout=1.0).authenticate(
        "UGA-00423318"
    )
    assert result.outcome == "UNAVAILABLE"
    assert result.reference is None


@pytest.mark.asyncio
async def test_ursb_pass_and_fail():
    c = HttpUrsbConnector(HOSTS["ursb"])
    assert (await c.verify_registration("80020003318742")).passed is True
    assert (await c.verify_registration("80020009988001")).passed is False


@pytest.mark.asyncio
async def test_ngo_bureau_permit_expiry_is_returned():
    c = HttpNgoBureauConnector(HOSTS["ngo_bureau"])
    ok = await c.verify_permit("NGO/PMT/2025/4418")
    assert ok.passed is True
    assert ok.permit_expiry.isoformat() == "2027-12-31"
    expired = await c.verify_permit("NGO/PMT/2022/0907")
    assert expired.passed is False


@pytest.mark.asyncio
async def test_ugpass_signs_verifies_and_detects_tampering():
    c = HttpUgPassConnector(HOSTS["ugpass"])
    real = hashlib.sha256(b"MoU test document - UGX 1,200,000,000").hexdigest()
    tampered = hashlib.sha256(b"MoU test document - UGX 9,900,000,000").hexdigest()

    sig = await c.request_signature(real, "opm.commissioner")
    assert sig.signed is True
    seal = await c.apply_org_seal(real, "OPM-DOR")
    assert seal.signed is True

    assert await c.verify(real) is True
    assert await c.verify(tampered) is False



