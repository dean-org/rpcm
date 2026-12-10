"""Enrolling registered households in programmes; the partners follow.

Since 8 Dec 2026 a household may be in several programmes - never two of the
same benefit type whose dates overlap - and is withdrawn from one with a
reason. OPM chooses only the programme. A household is served by
every partner PBMS has linked to that programme that works in the household's
ZONE - worked out on every read, never stored - and both are recorded down to
the zone, so that is an exact match.

What is tested here is the part that holds no database: who serves whom,
which households a filter reaches, which decisions are refused outright and
which households are skipped with their own reason. The queries themselves are
exercised live - see docs/kt/05-registry-traces.md Trace G.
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


def _chain(*codes, levels=("region", "district", "settlement", "zone")):
    return {"hierarchy": [{"level_mnemonic": level, "level_value_id": code,
                           "level_value_mnemonic": code.rsplit("-", 1)[-1]}
                          for code, level in zip(codes, levels, strict=False)]}


Z1 = ("UG-WN", "UG-WN-YUM", "UG-WN-YUM-BDB", "UG-WN-YUM-BDB-Z1")
Z2 = ("UG-WN", "UG-WN-YUM", "UG-WN-YUM-BDB", "UG-WN-YUM-BDB-Z2")


def _household(*codes, **kw):
    return SimpleNamespace(
        geo_lowest_level_value_id=codes[-1] if codes else None,
        geo_code_hierarchy_json=_chain(*codes) if codes else None,
        zone=None, **kw)


# ------------------------------------------------- registering with nobody
def test_a_household_may_be_registered_with_no_programme():
    """The whole import does this: a household is real before anybody has
    decided its programme."""
    assert not ds._programme_of({"programme_code": None})
    assert not ds._programme_of({"programme_code": "  "})
    assert not ds._programme_of({})


def test_a_programme_with_no_partner_is_a_whole_decision():
    """Until 8 Dec 2026 a programme without a partner was half a decision and
    refused. The partner is no longer chosen, so the programme alone is it."""
    assert ds._programme_of({"programme_code": "PRG-2026-001",
                             "registered_by_partner": None}) == "PRG-2026-001"


def test_the_approval_gate_skips_a_household_with_no_programme(monkeypatch):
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
    assert called == [], "a household with no programme was sent to the programme check"


def test_the_programme_check_no_longer_asks_for_a_partner(monkeypatch):
    """An active programme and a location inside its target area are enough."""
    svc = ds.G2PRegisterDomainServiceRefugeeHousehold

    async def pbms(sql, *args):
        if "from g2p_program_definition" in sql:
            return [{"id": 7, "program_status": "ACTIVE",
                     "rpcms_start_date": None, "rpcms_end_date": None}]
        assert "g2p_agency" not in sql, "the partner link was still asked for"
        return [{"one": 1}]                        # inside the target area

    monkeypatch.setattr(ds, "_pbms_rows", pbms)
    _run(svc.check_programme(svc.__new__(svc), {
        "programme_code": "PRG-2026-001",
        "geo_lowest_level_value_id": "UG-WN-YUM-BDB-Z1"}))


# ------------------------------------------------------- who serves whom
PARTNERS = {
    "PRT-A": {"name": "Aid A", "zone": "UG-WN-YUM-BDB-Z1", "blockers": []},
    "PRT-B": {"name": "Aid B", "zone": "UG-WN-YUM-BDB-Z1", "blockers": []},
    "PRT-C": {"name": "Aid C", "zone": "UG-WN-YUM-BDB-Z2", "blockers": []},
    "PRT-OLD": {"name": "Old Aid", "zone": None, "blockers": []},
}


def test_two_linked_partners_in_one_zone_share_it():
    served = assignment.serving("UG-WN-YUM-BDB-Z1", {"PRT-A", "PRT-B", "PRT-C"}, PARTNERS)
    assert [p["partner_ref"] for p in served] == ["PRT-A", "PRT-B"]


def test_only_partners_linked_to_the_programme_serve():
    served = assignment.serving("UG-WN-YUM-BDB-Z1", {"PRT-A"}, PARTNERS)
    assert [p["partner_ref"] for p in served] == ["PRT-A"]


def test_no_partner_in_the_zone_is_nobody_yet():
    assert assignment.serving("UG-WN-YUM-BDB-Z3", {"PRT-A", "PRT-B"}, PARTNERS) == []
    assert assignment.serving(None, {"PRT-A"}, PARTNERS) == []


def test_a_partner_recorded_above_the_zone_serves_nobody():
    """The wide-area problem: 'West Nile' does not say which zone."""
    assert assignment.zone_of({"geo_lowest_level_value_id": "UG-WN",
                               "geo_code_hierarchy_json": _chain("UG-WN")}) is None


def test_the_zone_is_read_from_the_chain_or_the_cached_column():
    assert assignment.zone_of(_household(*Z1)) == "UG-WN-YUM-BDB-Z1"
    # a JSON string, as a raw SQL read returns it
    import json
    assert assignment.zone_of({"geo_lowest_level_value_id": Z1[-1],
                               "geo_code_hierarchy_json": json.dumps(_chain(*Z1))}) == Z1[-1]
    # no JSON, but the derived column agrees
    assert assignment.zone_of({"geo_lowest_level_value_id": Z1[-1],
                               "geo_code_hierarchy_json": None, "zone": Z1[-1]}) == Z1[-1]
    assert assignment.zone_of({"geo_lowest_level_value_id": None}) is None


def test_an_incomplete_address_says_where_it_stops():
    assert assignment.stops_at(_household(*Z1[:3])) == "the settlement (BDB)"
    assert assignment.stops_at(_household()) == "nothing: no address is recorded"


# -------------------------------------------------------- location filter
def test_the_location_filter_looks_down_only(monkeypatch):
    """Every household has a zone now; there is no coarse household to find by
    looking upwards."""
    async def pbms(_sql, code):
        return [{"code": code}]

    monkeypatch.setattr(assignment, "_pbms_rows", pbms)
    sql, params = _run(_svc()._location_filter("UG-WN-YUM-BDB"))
    assert params == {"place": ["UG-WN-YUM-BDB"]}
    assert "geo_lowest_level_value_id = any(:place)" in sql
    assert "e ->> 'level_value_id' = any(:place)" in sql


def test_no_location_filter_is_no_clause_at_all():
    assert _run(_svc()._location_filter(None)) == ("", {})
    assert _run(_svc()._location_filter("")) == ("", {})


def test_a_location_pbms_does_not_know_is_refused_rather_than_ignored(monkeypatch):
    """Silently returning everything for an unknown filter would show an
    officer the wrong pool and let them assign from it."""
    async def pbms(_sql, _code):
        return []

    monkeypatch.setattr(assignment, "_pbms_rows", pbms)
    with pytest.raises(AssignmentError) as refused:
        _run(_svc()._location_filter("NOWHERE"))
    assert "not a location PBMS knows" in str(refused.value)


def test_a_household_is_inside_an_area_at_it_or_below_it_and_not_above():
    inside = Service._inside
    assert inside(_household(*Z1), {"UG-WN-YUM-BDB"})                     # below it
    assert inside(_household(*Z1), {"UG-WN-YUM-BDB-Z1"})                  # at it
    assert not inside(_household(*Z2), {"UG-WN-YUM-BDB-Z1"})              # beside it
    assert not inside(_household("UG-WN"), {"UG-WN-YUM-BDB"})             # above it


# ------------------------------------------------------ refusals up front
def test_assigning_to_no_programme_is_refused():
    with pytest.raises(AssignmentError):
        _run(_svc().assign_programme("", ["h1"]))


def test_assigning_nothing_is_refused():
    """An empty selection is a mis-click, not an instruction."""
    with pytest.raises(AssignmentError) as refused:
        _run(_svc().assign_programme("PRG-2026-001", []))
    assert "No household was selected" in str(refused.value)


def _programmes(monkeypatch, *, targets=("UG-WN-YUM-BDB",), partners=("PRT-A",)):
    async def programmes(_self):
        return [{"code": "PRG-2026-001", "name": "Bidibidi", "starts": None,
                 "ends": None, "target_area_codes": list(targets),
                 "target_areas": ["West Nile › Yumbe › Bidibidi"] if targets else [],
                 "partners": list(partners)}]

    monkeypatch.setattr(Service, "programmes", programmes)


def test_a_programme_pbms_does_not_offer_is_refused(monkeypatch):
    _programmes(monkeypatch)
    with pytest.raises(AssignmentError) as refused:
        _run(_svc().assign_programme("PRG-NOPE", ["h1"]))
    assert "not an active refugee programme" in str(refused.value)
    assert "PRG-2026-001" in str(refused.value)


def test_a_programme_with_no_target_area_takes_nobody(monkeypatch):
    _programmes(monkeypatch, targets=())
    with pytest.raises(AssignmentError) as refused:
        _run(_svc().assign_programme("PRG-2026-001", ["h1"]))
    assert "no target area" in str(refused.value)


# ------------------------------------------ the same benefit, never twice
TERMS = {
    "PRG-FOOD-26": {"benefit_type": "CASH_FOR_FOOD", "benefit_label": "cash for food",
                    "starts": "2026-01-01", "ends": "2026-12-31"},
    "PRG-FOOD-26B": {"benefit_type": "CASH_FOR_FOOD", "benefit_label": "cash for food",
                     "starts": "2026-06-01", "ends": "2027-05-31"},
    "PRG-FOOD-27": {"benefit_type": "CASH_FOR_FOOD", "benefit_label": "cash for food",
                    "starts": "2027-01-01", "ends": "2027-12-31"},
    "PRG-SCHOOL": {"benefit_type": "EDUCATION_SUPPORT", "benefit_label": "education support",
                   "starts": "2026-01-01", "ends": "2026-12-31"},
    "PRG-PENSION": {"benefit_type": "ELDERLY_SUPPORT", "benefit_label": "elderly support",
                    "starts": None, "ends": None},
    "PRG-FOOD-OPEN": {"benefit_type": "CASH_FOR_FOOD", "benefit_label": "cash for food",
                      "starts": "2025-01-01", "ends": None},
}


@pytest.mark.parametrize("a, b, expected", [
    (("2026-01-01", "2026-12-31"), ("2026-06-01", "2027-05-31"), True),
    (("2026-01-01", "2026-12-31"), ("2027-01-01", "2027-12-31"), False),
    (("2026-01-01", "2026-12-31"), ("2026-12-31", "2027-12-31"), True),   # one shared day
    (("2025-01-01", None), ("2027-01-01", "2027-12-31"), True),           # open end
    ((None, None), ("2026-01-01", "2026-01-31"), True),
])
def test_two_programmes_overlap_when_they_share_a_day(a, b, expected):
    assert assignment.overlaps(*a, *b) is expected
    assert assignment.overlaps(*b, *a) is expected


def test_different_benefits_at_once_are_allowed():
    """The example the rule is for: cash for food, school support for the
    children and a pension for the grandmother, all in the same year."""
    assert assignment.benefit_clash("PRG-SCHOOL", TERMS, ["PRG-FOOD-26"]) is None
    assert assignment.benefit_clash("PRG-PENSION", TERMS,
                                    ["PRG-FOOD-26", "PRG-SCHOOL"]) is None


def test_the_same_benefit_in_overlapping_programmes_is_refused():
    why = assignment.benefit_clash("PRG-FOOD-26B", TERMS, ["PRG-SCHOOL", "PRG-FOOD-26"])
    assert why.startswith("already receives cash for food under PRG-FOOD-26 ")
    assert "2026-01-01 to 2026-12-31" in why and "cannot be given twice" in why


def test_the_same_benefit_next_year_is_allowed():
    assert assignment.benefit_clash("PRG-FOOD-27", TERMS, ["PRG-FOOD-26"]) is None


def test_a_programme_with_no_end_overlaps_everything_after_it_starts():
    assert assignment.benefit_clash("PRG-FOOD-27", TERMS, ["PRG-FOOD-OPEN"])


# ------------------------------------------- household by household
class _Session:
    """Stands in for the database. `scalars` answers in the order the service
    asks; `execute` answers the enrolments the households already hold."""

    def __init__(self, *answers, held=()):
        self.answers, self.held, self.added = list(answers), list(held), []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def scalars(self, _query):
        rows = self.answers.pop(0)
        return SimpleNamespace(all=lambda: rows)

    async def execute(self, _query):
        return SimpleNamespace(all=lambda: self.held)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        pass


def _quiet(monkeypatch, session):
    monkeypatch.setattr(assignment, "_session_maker", lambda: lambda: session)

    async def names(_self, codes):
        return {}

    async def overview(_self):
        return {"total": 0}

    monkeypatch.setattr(Service, "_location_names", names)
    monkeypatch.setattr(Service, "overview", overview)


PROGRAMME = {"code": "PRG-FOOD-26", "target_area_codes": ["UG-WN-YUM-BDB"],
             "target_areas": ["West Nile › Yumbe › Bidibidi"],
             "partners": ["PRT-A", "PRT-B"]}


def _enrol(monkeypatch, rows, held=(), programme=PROGRAMME):
    session = _Session(rows, held=held)
    _quiet(monkeypatch, session)
    result = _run(_svc()._enrol([r.internal_record_id for r in rows],
                                programme=programme, terms=TERMS,
                                partners=PARTNERS, assigned_by="t"))
    return result, session


def _hh(rid, *codes, status="ACTIVE", registered_by=None, programmes=None):
    return _household(*codes, internal_record_id=rid, progres_id=f"UGA-{rid}",
                      programme_code=None, programmes=programmes,
                      record_status=status, registered_by_partner=registered_by)


def _added(session, kind):
    return {a.internal_record_id: a for a in session.added if isinstance(a, kind)}


def test_each_household_is_checked_for_itself(monkeypatch):
    result, _session = _enrol(monkeypatch, [
        _hh("1", *Z1),                                    # served by A and B
        _hh("2", *Z2),                                    # nobody in Zone 2
        _hh("3", *Z1[:3]),                                # stops at Bidibidi
        _hh("4", "UG-SW", "UG-SW-ISI", "UG-SW-ISI-NKV", "UG-SW-ISI-NKV-BASE"),
        _hh("5", *Z1),                                    # already in it
        _hh("6", *Z1, status="WITHDRAWN"),
        _hh("7", *Z1),                                    # cash for food twice
        _hh("8", *Z2),                                    # school support: fine
    ], held=[("5", "PRG-FOOD-26"), ("7", "PRG-FOOD-26B"), ("8", "PRG-SCHOOL")])
    assert result["assigned"] == 3
    assert result["without_partner"] == 2
    assert result["in_other_programmes"] == 1
    served = {d["internal_record_id"]: d["serving_partners"] for d in result["details"]}
    assert served == {"1": ["Aid A", "Aid B"], "2": [], "8": []}
    reasons = {r["internal_record_id"]: r["reason"] for r in result["not_assigned"]}
    assert "stops at the settlement" in reasons["3"]
    assert "outside PRG-FOOD-26's target area" in reasons["4"]
    assert reasons["5"] == "already enrolled in PRG-FOOD-26"
    assert reasons["6"] == "record is withdrawn"
    assert reasons["7"].startswith("already receives cash for food under PRG-FOOD-26B")


def test_a_household_in_another_programme_keeps_it(monkeypatch):
    school = _hh("8", *Z1, programmes="PRG-SCHOOL")
    _result, session = _enrol(monkeypatch, [school], held=[("8", "PRG-SCHOOL")])
    enrolments = _added(session, assignment.G2PRpcmsProgrammeEnrolment)
    assert enrolments["8"].programme_code == "PRG-FOOD-26"
    assert enrolments["8"].status == "ACTIVE"
    assert school.programmes == "PRG-FOOD-26, PRG-SCHOOL"   # the record's copy
    assert school.programme_code is None                      # the old column: untouched


def test_the_trail_records_who_served_at_the_time(monkeypatch):
    _result, session = _enrol(monkeypatch, [_hh("1", *Z1), _hh("2", *Z2)])
    log = _added(session, assignment.G2PRpcmsAssignment)
    assert log["1"].partner_ref == "PRT-A, PRT-B"
    assert log["2"].partner_ref is None
    assert log["1"].kind == "PROGRAMME" and log["1"].new_value == "PRG-FOOD-26"
    assert log["1"].previous_value is None


def test_no_partner_is_ever_written_onto_a_household(monkeypatch):
    first = _hh("1", *Z1, registered_by="PRT-OLD")
    _enrol(monkeypatch, [first])
    assert first.registered_by_partner == "PRT-OLD"      # who registered it, untouched


def test_enrolling_checks_the_benefit_against_pbms_and_says_so_when_down(monkeypatch):
    _programmes(monkeypatch)

    async def down(*_args):
        raise ConnectionError("no route")

    monkeypatch.setattr(assignment, "_pbms_rows", down)
    with pytest.raises(AssignmentError) as refused:
        _run(_svc().assign_programme("PRG-2026-001", ["h1"]))
    assert "same benefit twice cannot be checked" in str(refused.value)


# ---------------------------------------------------------------- withdraw
def _enrolment(rid, code="PRG-FOOD-26"):
    return SimpleNamespace(internal_record_id=rid, progres_id=f"UGA-{rid}",
                           programme_code=code, status="ACTIVE", withdrawn_by=None,
                           withdrawn_at=None, withdrawn_reason=None)


@pytest.mark.parametrize("reason", ["", "  ", "no"])
def test_a_withdrawal_needs_a_reason(reason):
    with pytest.raises(AssignmentError) as refused:
        _run(_svc().withdraw_programme("PRG-FOOD-26", ["1"], reason))
    assert "Say why" in str(refused.value)


def test_withdrawing_ends_one_enrolment_and_keeps_the_others(monkeypatch):
    first, second = _hh("1", *Z1), _hh("2", *Z1)
    enrolment = _enrolment("1")
    session = _Session([enrolment], [first, second],
                       held=[("1", "PRG-FOOD-26"), ("1", "PRG-SCHOOL")])
    _quiet(monkeypatch, session)
    result = _run(_svc().withdraw_programme("prg-food-26", ["1", "2"],
                                            "Moved out of the settlement", "grace"))
    assert result["withdrawn"] == 1
    assert result["not_withdrawn"] == [{"internal_record_id": "2", "progres_id": "UGA-2",
                                        "reason": "not enrolled in PRG-FOOD-26"}]
    assert enrolment.status == "WITHDRAWN"                     # ended, not deleted
    assert enrolment.withdrawn_reason == "Moved out of the settlement"
    assert enrolment.withdrawn_by == "grace"
    assert first.programmes == "PRG-SCHOOL"
    log = _added(session, assignment.G2PRpcmsAssignment)["1"]
    assert (log.previous_value, log.new_value) == ("PRG-FOOD-26", None)
    assert log.note == "Moved out of the settlement"


# ----------------------------------------------------------- what is shown
def test_a_place_falls_back_to_the_derived_columns_lowest_level_first():
    """The location CODE resolved against PBMS is the authority. When it
    resolves to nothing, a name beats an empty cell."""
    assert Service._derived_place(
        {"zone": "Zone 3", "settlement": "Bidibidi", "district": "Yumbe",
         "region": "West Nile"}) == "Zone 3 / Bidibidi / Yumbe / West Nile"
    assert Service._derived_place({"zone": None, "settlement": None,
                                   "district": None, "region": None}) is None


def test_the_pool_for_a_programme_counts_what_it_left_out_and_why(monkeypatch):
    _programmes(monkeypatch)
    queries = []

    async def rows(sql, params):
        queries.append((sql, dict(params)))
        if "count(*)" in sql:
            # 9 match the filters; 1 is already in the programme; 3 more lie
            # outside its target area.
            if ":target" in sql:
                return [{"n": 5}]
            return [{"n": 8 if ":wanted" in sql else 9}]
        return []

    monkeypatch.setattr(assignment, "_registry_rows", rows)
    page = _run(_svc().households(programme_state="any", for_programme="prg-2026-001"))
    assert page["total"] == 5
    assert page["already_enrolled"] == 1               # said, not silently dropped
    assert page["outside_target_area"] == 3
    assert page["programme"]["code"] == "PRG-2026-001"
    counted = [p for sql, p in queries if "count(*)" in sql and ":target" in sql]
    assert counted and counted[0]["target"] == ["UG-WN-YUM-BDB"]
    assert counted[0]["wanted"] == "PRG-2026-001"


def test_no_programme_means_no_active_enrolment(monkeypatch):
    seen = []

    async def rows(sql, params):
        seen.append(sql)
        return [{"n": 0}] if "count(*)" in sql else []

    monkeypatch.setattr(assignment, "_registry_rows", rows)
    _run(_svc().households(programme_state="none"))
    assert "not exists (select 1 from g2p_rpcms_programme_enrolments" in seen[0]
    assert "e.status = 'ACTIVE'" in seen[0]


def test_each_listed_household_carries_its_programmes_who_serves_and_any_clash(
        monkeypatch):
    _programmes(monkeypatch, partners=("PRT-A", "PRT-B"))

    async def rows(sql, _params):
        if "count(*)" in sql:
            return [{"n": 2}]
        if "g2p_rpcms_programme_enrolments where" in sql:
            return [{"internal_record_id": "1", "programme_code": "PRG-SCHOOL"},
                    {"internal_record_id": "3", "programme_code": "PRG-FOOD-26B"}]
        base = {"functional_record_id": None, "household_size": 3,
                "number_of_children": 1, "number_of_elderly_members": 0,
                "created_at": None, "registered_by_partner": None,
                "region": None, "district": None, "settlement": None, "zone": None}
        return [{**base, "internal_record_id": "1", "progres_id": "UGA-1",
                 "geo_lowest_level_value_id": Z1[-1], "geo_code_hierarchy_json": _chain(*Z1)},
                {**base, "internal_record_id": "3", "progres_id": "UGA-3",
                 "geo_lowest_level_value_id": Z1[2],
                 "geo_code_hierarchy_json": _chain(*Z1[:3])}]

    async def partners(_self):
        return PARTNERS

    async def names(_self, _codes):
        return {}

    async def terms(_self):
        return {**TERMS, "PRG-2026-001": TERMS["PRG-FOOD-26"]}

    monkeypatch.setattr(assignment, "_registry_rows", rows)
    monkeypatch.setattr(Service, "_partners_by_ref", partners)
    monkeypatch.setattr(Service, "_location_names", names)
    monkeypatch.setattr(Service, "_programme_terms", terms)
    page = _run(_svc().households(for_programme="PRG-2026-001"))
    first, other = page["households"]
    assert [p["name"] for p in first["serving_partners"]] == ["Aid A", "Aid B"]
    assert first["served_under"] == "PRG-2026-001" and first["address_complete"]
    assert first["programmes"] == ["PRG-SCHOOL"] and first["clash"] is None
    assert other["programmes"] == ["PRG-FOOD-26B"]
    assert other["clash"].startswith("already receives cash for food under PRG-FOOD-26B")
    assert not other["address_complete"]
    assert other["address_stops_at"] == "the settlement (BDB)"
    assert other["serving_partners"] == []
