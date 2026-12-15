"""Every household and every partner has a full address, down to the zone.

8 Dec 2026: who serves a household follows from its zone, so a household or a
partner recorded only at a settlement, a district or a region (the "wide
area" problem) cannot be matched. The rule is held by
register_domain/services/full_address.py and asked by both domain services on
every section save, change request and submission.

No database and no Master Data: the hierarchy is given, or the lookup is a
stand-in.
"""

import asyncio
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

fa = pytest.importorskip(
    "openg2p_registry_refugee_extension.register_domain.services.full_address")
ds = pytest.importorskip(
    "openg2p_registry_refugee_extension.register_domain.services.domain_services")


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def chain(*levels):
    """chain(("region", "UG-WN", "West Nile"), ...) -> a hierarchy document."""
    return {"hierarchy": [{"level_mnemonic": lvl, "level_value_id": code,
                           "level_value_mnemonic": name} for lvl, code, name in levels]}


REGION = ("region", "UG-WN", "West Nile")
DISTRICT = ("district", "UG-WN-YUM", "Yumbe")
SETTLEMENT = ("settlement", "UG-WN-YUM-BDB", "Bidibidi")
ZONE = ("zone", "UG-WN-YUM-BDB-Z1", "Zone 1")
FULL = chain(REGION, DISTRICT, SETTLEMENT, ZONE)


# ------------------------------------------------------------- the rule
def test_a_zone_is_a_full_address():
    assert fa.is_full(FULL)
    assert fa.is_full(json.dumps(FULL))                  # as the widget stores it
    assert fa.problem("The household", ZONE[1], FULL) is None


@pytest.mark.parametrize("levels, stops", [
    ((REGION,), "the region (West Nile)"),
    ((REGION, DISTRICT), "the district (Yumbe)"),
    ((REGION, DISTRICT, SETTLEMENT), "the settlement (Bidibidi)"),
])
def test_anything_above_the_zone_is_refused_and_says_where_it_stops(levels, stops):
    message = fa.problem("The partner", levels[-1][1], chain(*levels))
    assert f"The partner's address stops at {stops}." in message
    assert "region › district › settlement › zone" in message


def test_no_address_is_refused():
    assert "has no address" in fa.problem("The household", "", None)


def test_an_unknown_code_is_not_the_same_as_master_data_being_down():
    assert "not a location Master Data knows" in fa.problem("The household", "UG-X", None)
    down = fa.problem("The household", "UG-X", None, reachable=False)
    assert "could not be checked" in down


# ------------------------------------------------ the record, as saved
def test_a_record_without_the_location_widget_is_not_this_checks_business():
    run(fa.require_full_address({"organisation_name": "Nile Hope"}, "The partner"))


def test_the_chain_the_widget_sent_is_used_when_it_ends_at_the_code():
    """No Master Data here: had it been asked, the answer would be "could not
    be checked" and this would raise."""
    run(fa.require_full_address({"geo_lowest_level_value_id": ZONE[1],
                                 "geo_code_hierarchy_json": FULL}, "The household"))


def test_a_coarse_record_is_refused_with_the_platforms_validation_error(monkeypatch):
    async def lookup(code, given=None):
        return chain(REGION, DISTRICT, SETTLEMENT), True

    monkeypatch.setattr(fa, "hierarchy_for", lookup)
    with pytest.raises(Exception) as refused:
        run(fa.require_full_address({"geo_lowest_level_value_id": SETTLEMENT[1]},
                                    "The household"))
    assert "stops at the settlement (Bidibidi)" in str(getattr(refused.value, "message",
                                                                refused.value))


def test_an_empty_location_on_the_record_is_refused():
    with pytest.raises(Exception, match="has no address"):
        run(fa.require_full_address({"geo_lowest_level_value_id": None}, "The partner"))


# ---------------------------------------- both registers ask, every save
@pytest.mark.parametrize("service, who", [
    ("G2PRegisterDomainServiceRefugeeHousehold", "The household"),
    ("G2PRegisterDomainServiceNGOPartner", "The partner"),
])
def test_both_registers_require_it(monkeypatch, service, who):
    asked = []

    async def require(record, what):
        asked.append((record.get("geo_lowest_level_value_id"), what))

    async def own_zone(record):  # one partner per zone: test_domain_services
        return None

    monkeypatch.setattr(ds, "require_full_address", require)
    monkeypatch.setattr(ds, "require_own_zone", own_zone)
    svc = getattr(ds, service)
    run(svc.validate_domain_attributes(svc.__new__(svc), [
        {"geo_lowest_level_value_id": ZONE[1]}]))
    assert asked == [(ZONE[1], who)]
