"""Assigning registered households to a partner, then to a programme.

What is tested here is the part that holds no database: which households a
filter is supposed to reach, which decisions are refused outright, and the
rule that lets a household be registered without either. The queries
themselves are exercised live - see docs/kt/05-registry-traces.md Trace G.
"""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

assignment = pytest.importorskip(
    "openg2p_registry_refugee_extension.assignment.service")
ds = pytest.importorskip(
    "openg2p_registry_refugee_extension.register_domain.services.domain_services")

AssignmentError = assignment.AssignmentError
Service = assignment.RpcmsAssignmentService


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _svc():
    return Service.__new__(Service)


# ------------------------------------------------- registering with nobody
def test_a_household_may_be_registered_with_no_programme_and_no_partner():
    """The whole import now does this: a household is real before anybody has
    decided who serves it."""
    assert ds._unassigned({"programme_code": None, "registered_by_partner": None})
    assert ds._unassigned({"programme_code": "", "registered_by_partner": "  "})
    assert ds._unassigned({})


def test_half_a_decision_is_not_an_unassigned_household():
    """A programme with no partner, or a partner with no programme, is a
    half-made decision. check_programme then says which half is missing - it
    must NOT be waved through as 'to be assigned later'."""
    assert not ds._unassigned({"programme_code": "RP-CFF-BDB-26"})
    assert not ds._unassigned({"registered_by_partner": "PRT-2026-0187"})


def test_the_approval_gate_skips_an_unassigned_household(monkeypatch):
    """validate_intake_submission must not refuse a submission for not having
    decided something nobody decides at that point."""
    svc = ds.G2PRegisterDomainServiceRefugeeHousehold
    called = []

    async def spy(self, record):
        called.append(record)

    monkeypatch.setattr(svc, "check_programme", spy)

    class _Session:
        async def scalars(self, _query):
            return SimpleNamespace(all=lambda: [SimpleNamespace(
                programme_code=None, registered_by_partner=None,
                geo_lowest_level_value_id="UG-SW-NAK-Z1")])

    _run(svc.validate_intake_submission(
        svc.__new__(svc), SimpleNamespace(submission_id="s1"), _Session()))
    assert called == [], "an unassigned household was sent to the programme check"


# -------------------------------------------------------- location filter
def test_the_location_filter_looks_up_as_well_as_down(monkeypatch):
    """A household recorded only as "South Western" belongs to every zone
    inside it. A filter that looked downwards alone would return nothing for a
    file that gave no zone - which is most of them."""
    svc = _svc()

    async def chain(_self, code):
        assert code == "UG-SW-NAK-Z1"
        return ["UG-SW-NAK-Z1", "UG-SW-NAK", "UG-SW", "UG"]

    monkeypatch.setattr(Service, "_chain_up", chain)
    sql, params = _run(svc._location_filter("UG-SW-NAK-Z1"))

    # Upwards: the household's own location is the zone or any ancestor of it.
    assert "geo_lowest_level_value_id = any(:chain)" in sql
    assert params["chain"] == ["UG-SW-NAK-Z1", "UG-SW-NAK", "UG-SW", "UG"]
    # Downwards: the zone appears somewhere in the household's own chain.
    assert "geo_code_hierarchy_json -> 'hierarchy'" in sql
    assert '"level_value_id": "UG-SW-NAK-Z1"' in params["leaf"]


def test_no_location_filter_is_no_clause_at_all():
    assert _run(_svc()._location_filter(None)) == ("", {})
    assert _run(_svc()._location_filter("")) == ("", {})


def test_a_location_pbms_does_not_know_is_refused_rather_than_ignored(monkeypatch):
    """Silently returning everything for an unknown filter would show an
    officer the wrong pool and let them assign from it."""
    async def chain(_self, _code):
        return []

    monkeypatch.setattr(Service, "_chain_up", chain)
    with pytest.raises(AssignmentError) as refused:
        _run(_svc()._location_filter("NOWHERE"))
    assert "not a location PBMS knows" in str(refused.value)


# ------------------------------------------------------ refusals up front
def test_assigning_to_no_partner_is_refused():
    with pytest.raises(AssignmentError):
        _run(_svc().assign_partner("", ["h1"]))


def test_assigning_nothing_is_refused():
    """An empty selection is a mis-click, not an instruction."""
    with pytest.raises(AssignmentError) as refused:
        _run(_svc().assign_partner("PRT-2026-0187", []))
    assert "No household was selected" in str(refused.value)


def test_a_programme_needs_the_partner_it_was_offered_under():
    """The screen offers a programme BECAUSE that partner is linked to it. The
    check made before writing is that same pair, so both must be sent."""
    with pytest.raises(AssignmentError):
        _run(_svc().assign_programme("RP-CFF-BDB-26", "", ["h1"]))
    with pytest.raises(AssignmentError):
        _run(_svc().assign_programme("", "PRT-2026-0187", ["h1"]))


def test_a_blocked_partner_stops_the_whole_run(monkeypatch):
    """Whether a partner may operate is a fact about the PARTNER. Assigning
    half the households before noticing would be worse than refusing all."""
    async def rows(_sql, _params):
        return [{"organisation_name": "Nile Hope Uganda",
                 "validation_status": "PENDING", "mou_status": "DRAFT",
                 "compliance_status": None, "permit_expiry_date": None}]

    monkeypatch.setattr(assignment, "_registry_rows", rows)
    with pytest.raises(AssignmentError) as refused:
        _run(_svc().assign_partner("PRT-2026-0187", ["h1", "h2"]))
    message = str(refused.value)
    assert "may not operate" in message
    assert "not validated by OPM" in message
    assert "Nothing was assigned" in message


def test_a_partner_that_is_not_registered_is_named_as_such(monkeypatch):
    async def rows(_sql, _params):
        return []

    monkeypatch.setattr(assignment, "_registry_rows", rows)
    with pytest.raises(AssignmentError) as refused:
        _run(_svc().assign_partner("PRT-NOPE", ["h1"]))
    assert "not a registered partner" in str(refused.value)


# ----------------------------------------------------------- what is shown
def test_a_place_falls_back_to_the_derived_columns_lowest_level_first():
    """The location CODE resolved against PBMS is the authority. When it
    resolves to nothing, a name beats an empty cell."""
    assert Service._derived_place(
        {"zone": "Zone 3", "settlement": "Bidibidi", "district": "Yumbe",
         "region": "West Nile"}) == "Zone 3 / Bidibidi / Yumbe / West Nile"
    assert Service._derived_place(
        {"zone": None, "settlement": None, "district": "Yumbe",
         "region": None}) == "Yumbe"
    assert Service._derived_place({"zone": None, "settlement": None,
                                   "district": None, "region": None}) is None


def test_where_a_partner_works_falls_back_the_same_way():
    assert Service._operating_text(
        {"operating_zones": "Zone 3", "operating_region": "West Nile"}) == "Zone 3"
    assert Service._operating_text(
        {"operating_zones": None, "operating_settlements": None,
         "operating_districts": None, "operating_region": "West Nile"}) == "West Nile"
    assert Service._operating_text({}) is None


# ------------------------------------- a partner takes only its own area
# 25 Nov 2026: a household in Western region could be given to a partner
# registered in South Western - the screen pre-filled the partner's area as a
# filter, and nothing behind it checked. These hold the rule on the server.
def _household(leaf, *chain):
    return SimpleNamespace(
        geo_lowest_level_value_id=leaf,
        geo_code_hierarchy_json={"hierarchy": [{"level_value_id": c} for c in chain]})


def test_a_household_is_inside_an_area_at_it_or_below_it_and_not_above():
    area = {"UG-SW"}
    inside = Service._inside
    assert inside(_household("UG-SW", "UG-SW"), area)                         # at it
    assert inside(_household("UG-SW-KYE-KYK-Z1",
                             "UG-SW", "UG-SW-KYE", "UG-SW-KYE-KYK", "UG-SW-KYE-KYK-Z1"),
                  area)                                                        # below it
    assert not inside(_household("UG-WE-KAS", "UG-WE", "UG-WE-KAS"), area)    # elsewhere
    # Recorded only as the region ABOVE a settlement-level partner: it might be
    # anywhere in that region, so it is not known to be inside the partner.
    assert not inside(_household("UG-WN", "UG-WN"), {"UG-WN-YUM-BDB"})


def _partner_standing(monkeypatch, *, area="UG-SW", org="Ankole Aid"):
    async def rows(sql, _params):
        if "geo_lowest_level_value_id" in sql:
            return [{"organisation_name": org, "geo_lowest_level_value_id": area}]
        return [{"organisation_name": org, "validation_status": "VALIDATED",
                 "mou_status": "DRAFT", "compliance_status": "COMPLIANT",
                 "permit_expiry_date": None}]

    async def names(_self, codes):
        return {c: "South Western" for c in codes if c}

    monkeypatch.setattr(assignment, "_registry_rows", rows)
    monkeypatch.setattr(Service, "_location_names", names)


def test_assigning_to_a_partner_checks_every_household_against_its_area(monkeypatch):
    _partner_standing(monkeypatch)
    seen = {}

    async def write(_self, ids, **kwargs):
        seen.update(kwargs, ids=ids)
        return {"assigned": 0}

    monkeypatch.setattr(Service, "_write", write)
    _run(_svc().assign_partner("PRT-123456", ["h1", "h2"]))
    (codes, reason), = seen["areas"]
    assert codes == {"UG-SW"}
    assert "outside Ankole Aid's operating area (South Western)" == reason


def test_a_partner_with_no_operating_area_is_given_nothing(monkeypatch):
    _partner_standing(monkeypatch, area=None)
    with pytest.raises(AssignmentError) as refused:
        _run(_svc().assign_partner("PRT-123456", ["h1"]))
    assert "no operating area recorded" in str(refused.value)


def test_a_programme_also_requires_the_partners_own_area(monkeypatch):
    """A household assigned before the rule existed may lie outside its
    partner's area; registering it under a programme checks that again."""
    _partner_standing(monkeypatch)
    seen = {}

    async def target(_self, code, ref):
        return {"UG-SW-KYE"}, ["South Western › Kyegegwa"]

    async def write(_self, ids, **kwargs):
        seen.update(kwargs)
        return {"assigned": 0}

    monkeypatch.setattr(Service, "_target_area", target)
    monkeypatch.setattr(Service, "_write", write)
    _run(_svc().assign_programme("PRG-2026-010", "PRT-123456", ["h1"]))
    reasons = [reason for _codes, reason in seen["areas"]]
    assert any("target area" in r for r in reasons)
    assert any("Ankole Aid's operating area" in r for r in reasons)


def test_the_pool_for_a_partner_holds_only_what_it_may_take(monkeypatch):
    _partner_standing(monkeypatch)
    queries = []

    async def rows(sql, params):
        queries.append((sql, dict(params)))
        if "geo_lowest_level_value_id from" in sql and "organisation_name" in sql:
            return [{"organisation_name": "Ankole Aid", "geo_lowest_level_value_id": "UG-SW"}]
        if "count(*)" in sql:
            return [{"n": 7 if ":area" not in sql else 5}]
        return []

    monkeypatch.setattr(assignment, "_registry_rows", rows)
    page = _run(_svc().households(unassigned_partner=True, serving_partner="PRT-123456"))
    assert page["total"] == 5
    assert page["outside_partner_area"] == 2          # said, not silently dropped
    assert page["partner_area"]["name"] == "South Western"
    counted = [sql for sql, _ in queries if "count(*)" in sql and ":area" in sql]
    assert counted and "@> cast(:area_leaf as jsonb)" in counted[0]
