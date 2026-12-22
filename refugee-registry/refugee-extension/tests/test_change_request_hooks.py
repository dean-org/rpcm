"""What an approved CHANGE REQUEST does, beyond the platform applying it (17 Dec 2026).

Intake authenticates members, counts the household and derives the location
cache; until this date a change request to the same records did none of it:

  * a member added or re-identified was never asked of ProGres, nor checked
    against other households;
  * the household kept its old size and counts, which PBMS multiplies
    entitlements by, while distribution splits them over the members it has;
  * a household or partner that moved kept its old region...zone, and a
    partner's stale operating_zones held a zone it had left.

And at intake: an unreachable URSB / NGO Bureau saved a partner that approval
then REJECTED for good; two URSB numbers ending alike clashed on PRT-<last 6>;
an approved, ingested submission held its IDs for ever.

No database and no network: the session, ProGres and the queries are stand-ins.
"""

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

ds = pytest.importorskip(
    "openg2p_registry_refugee_extension.register_domain.services.domain_services")
iv = pytest.importorskip(
    "openg2p_registry_refugee_extension.register_domain.services.intake_validation")


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


HH = "hh-1"
HEAD, SPOUSE, CHILD, NEWBORN = "UGA-00423318", "UGA-00423319", "UGA-00423320", "UGA-00423321"
ZONE_HIERARCHY = {"hierarchy": [
    {"level_mnemonic": "region", "level_value_id": "UG-WN"},
    {"level_mnemonic": "district", "level_value_id": "UG-WN-YUM"},
    {"level_mnemonic": "settlement", "level_value_id": "UG-WN-YUM-BDB"},
    {"level_mnemonic": "zone", "level_value_id": "UG-WN-YUM-BDB-Z2"},
]}


def _row(rid, pid, age, sex="FEMALE", rel="CHILD", name="Akot Garang"):
    return SimpleNamespace(
        internal_record_id=rid, individual_progres_id=pid, age=age, sex=sex,
        relationship_to_head=rel, member_name=name, link_internal_record_id=HH,
        record_status="ACTIVE", household_progres_id=HEAD, last_auth_outcome="YES",
        last_auth_reference=f"ref-{pid}", last_auth_at=None)


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return self._rows


class _Session:
    """get / scalars / execute / flush / add, over one household and its rows.
    `registered_elsewhere` answers the cross-household query."""

    def __init__(self, household, members, registered_elsewhere=None, pending=None):
        self.household, self.members = household, list(members)
        self.registered_elsewhere, self.pending = registered_elsewhere, pending
        self.sql, self.flushed, self.added = [], 0, []

    async def get(self, cls, pk):
        if "RefugeeHousehold" in cls.__name__:
            return self.household
        return next((m for m in self.members if m.internal_record_id == pk), None)

    async def scalars(self, _stmt):
        return _Result([m for m in self.members if m.record_status == "ACTIVE"])

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        self.sql.append((sql, params))
        if "g2p_intake_form_submissions" in sql:
            return _Result([self.pending] if self.pending else [])
        if "g2p_register_household_members" in sql:
            return _Result([self.registered_elsewhere] if self.registered_elsewhere else [])
        return _Result([])

    async def flush(self):
        self.flushed += 1

    def add(self, obj):
        self.added.append(obj)


def _household():
    return SimpleNamespace(internal_record_id=HH, progres_id=HEAD, household_size=3,
                           number_of_children=1, number_of_female_members=2,
                           number_of_male_members=1, number_of_elderly_members=0,
                           number_of_adult_members=2, last_auth_outcome="YES",
                           last_auth_reference="ref", last_auth_at=None,
                           geo_code_hierarchy_json=None, region=None, district=None,
                           settlement=None, zone=None)


def _family():
    return [_row("m-head", HEAD, 30, "MALE", "HEAD", "Deng Garang"),
            _row("m-spouse", SPOUSE, 28, "FEMALE", "SPOUSE", "Ayen Deng"),
            _row("m-child", CHILD, 6)]


@pytest.fixture
def member_cr(monkeypatch):
    """A HouseholdMember change request, with ProGres answering YES unless told."""
    asked = []
    answer = {"outcome": "YES"}

    async def authenticate(progres_id, what):
        asked.append(progres_id)
        if answer["outcome"] != "YES":
            raise ds.G2PRegistryException(code="x", message=f"ProGres v4 did not authenticate {what}")
        return SimpleNamespace(outcome="YES", reference=f"PRG-{progres_id}",
                               authenticated_at=datetime(2026, 12, 17, 9, tzinfo=timezone.utc),
                               is_mock=True)
    monkeypatch.setattr(iv.G2PRefugeeIntakeFormDataService, "_authenticate",
                        staticmethod(authenticate))
    monkeypatch.setattr(ds, "flag_modified", lambda *a: None)
    svc = ds.G2PRegisterDomainServiceHouseholdMember.__new__(
        ds.G2PRegisterDomainServiceHouseholdMember)

    def make(items):
        payload = SimpleNamespace(change_payload=items)

        async def _payload(_cr, _session):
            return payload
        svc._payload = _payload
        return SimpleNamespace(change_request_id="cr-1", internal_record_id=HH), payload
    return SimpleNamespace(svc=svc, make=make, asked=asked, answer=answer)


def _approve(member_cr, session, items):
    cr, payload = member_cr.make(items)
    run(member_cr.svc.pre_approve(cr, session))
    # what the platform's approve_table does in between, for the rows here
    for item in payload.change_payload:
        if item.get("edit_action") == "ADD":
            session.members.append(_row(item["internal_record_id"],
                                        item["individual_progres_id"], item["age"],
                                        item["sex"], item["relationship_to_head"],
                                        item["member_name"]))
            session.members[-1].last_auth_outcome = None
        elif item.get("edit_action") == "DELETE":
            session.members = [m for m in session.members
                               if m.internal_record_id != item["internal_record_id"]]
    run(member_cr.svc.post_approve(cr, session))
    return payload


def _newborn(**kw):
    return {"edit_action": "ADD", "internal_record_id": "m-new", "link_internal_record_id": HH,
            "member_name": "Nyandeng Deng", "individual_progres_id": NEWBORN.lower(),
            "age": 0, "sex": "FEMALE", "relationship_to_head": "CHILD", **kw}


# ------------------------------------------------------------ members (F1, F2)
def test_a_member_added_by_change_request_is_authenticated_and_counted(member_cr):
    household = _household()
    session = _Session(household, _family())
    _approve(member_cr, session, [_newborn()])

    assert member_cr.asked == [NEWBORN]                 # only the new person
    added = session.members[-1]
    assert (added.last_auth_outcome, added.last_auth_reference) == ("YES", f"PRG-{NEWBORN}")
    assert added.last_auth_at == datetime(2026, 12, 17, 9)   # naive, as the column is
    # The counts PBMS multiplies entitlements by now match the list.
    assert (household.household_size, household.number_of_children) == (4, 2)
    assert session.flushed >= 1


def test_removing_a_member_recounts_the_household(member_cr):
    household = _household()
    session = _Session(household, _family())
    _approve(member_cr, session, [{"edit_action": "DELETE", "internal_record_id": "m-child"}])
    assert member_cr.asked == []
    assert (household.household_size, household.number_of_children) == (2, 0)


def test_an_unchanged_member_is_not_asked_again_and_cannot_post_an_answer(member_cr):
    session = _Session(_household(), _family())
    items = [{"edit_action": "UPDATE", "internal_record_id": "m-child",
              "individual_progres_id": CHILD, "member_name": "Akot Garang", "age": 7,
              "last_auth_outcome": "YES", "household_progres_id": "UGA-99999999"}]
    payload = _approve(member_cr, session, items)
    assert member_cr.asked == []
    assert "last_auth_outcome" not in payload.change_payload[0]
    assert "household_progres_id" not in payload.change_payload[0]


def test_a_changed_id_is_authenticated_again(member_cr):
    session = _Session(_household(), _family())
    items = [{"edit_action": "UPDATE", "internal_record_id": "m-child",
              "individual_progres_id": NEWBORN, "member_name": "Akot Garang"}]
    cr, _ = member_cr.make(items)
    run(member_cr.svc.pre_approve(cr, session))
    assert member_cr.asked == [NEWBORN]


def test_a_person_registered_in_another_household_is_refused(member_cr):
    session = _Session(_household(), _family(), registered_elsewhere=("UGA-00500001",))
    cr, _ = member_cr.make([_newborn()])
    with pytest.raises(ds.G2PRegistryException, match="already registered as a member "
                                                      "of household UGA-00500001"):
        run(member_cr.svc.pre_approve(cr, session))
    assert member_cr.asked == []
    sql, params = next(s for s in session.sql if "g2p_register_household_members" in s[0])
    assert params["v"] == NEWBORN and "m-new" in params["leaving"]   # not itself


def test_a_person_on_an_open_submission_is_refused(member_cr):
    session = _Session(_household(), _family(), pending=("APP-2026-0042",))
    cr, _ = member_cr.make([_newborn()])
    with pytest.raises(ds.G2PRegistryException, match="APP-2026-0042"):
        run(member_cr.svc.pre_approve(cr, session))
    sql = next(s for s, _ in session.sql if "g2p_intake_form_submissions" in s)
    assert ds.SUBMISSION_STILL_OPEN in sql


def test_progres_refusing_a_new_member_applies_nothing(member_cr):
    member_cr.answer["outcome"] = "NO"
    session = _Session(_household(), _family())
    cr, _ = member_cr.make([_newborn()])
    with pytest.raises(ds.G2PRegistryException, match="did not authenticate"):
        run(member_cr.svc.pre_approve(cr, session))


def test_a_change_removing_every_member_is_refused(member_cr):
    session = _Session(_household(), _family())
    with pytest.raises(ds.G2PRegistryException, match="removes every member"):
        _approve(member_cr, session, [{"edit_action": "DELETE", "internal_record_id": r}
                                      for r in ("m-head", "m-spouse", "m-child")])


# ------------------------------------------------- households and partners (F6)
def _hooked(cls, monkeypatch, items, row):
    monkeypatch.setattr(ds, "flag_modified", lambda *a: None)
    svc = cls.__new__(cls)
    payload = SimpleNamespace(change_payload=items)

    async def _payload(_cr, _session):
        return payload
    svc._payload = _payload

    class S:
        added = []

        async def get(self, _cls, _pk):
            return row

        def add(self, obj):
            self.added.append(obj)
    cr = SimpleNamespace(change_request_id="cr-2", internal_record_id="rec-1",
                         approved_by="opm", created_by="opm")
    run(svc.pre_approve(cr, S()))
    run(svc.post_approve(cr, S()))
    return payload


def test_a_household_that_moves_is_recorded_in_its_new_zone(monkeypatch):
    row = _household()
    row.geo_code_hierarchy_json = ZONE_HIERARCHY     # what the platform applied
    row.zone = "UG-WN-YUM-BDB-Z1"                    # the cache from intake
    payload = _hooked(ds.G2PRegisterDomainServiceRefugeeHousehold, monkeypatch,
                      [{"edit_action": "UPDATE", "progres_id": "UGA-00000001",
                        "zone": "anything", "last_auth_outcome": "YES"}], row)
    assert row.zone == "UG-WN-YUM-BDB-Z2" and row.settlement == "UG-WN-YUM-BDB"
    assert payload.change_payload[0] == {"edit_action": "UPDATE"}


def test_a_partner_that_moves_works_in_its_new_zone(monkeypatch):
    row = SimpleNamespace(geo_code_hierarchy_json=ZONE_HIERARCHY, mou_sign_requested=False,
                          operating_region=None, operating_districts=None,
                          operating_settlements=None, operating_zones="UG-WN-YUM-BDB-Z1")
    payload = _hooked(ds.G2PRegisterDomainServiceNGOPartner, monkeypatch,
                      [{"edit_action": "UPDATE", "operating_zones": "UG-WN-YUM-BDB-Z9"}], row)
    assert row.operating_zones == "UG-WN-YUM-BDB-Z2"
    assert row.operating_settlements == "UG-WN-YUM-BDB"
    assert payload.change_payload[0] == {"edit_action": "UPDATE"}


def test_a_row_without_an_address_hierarchy_keeps_its_cache():
    row = SimpleNamespace(geo_code_hierarchy_json=None, zone="UG-WN-YUM-BDB-Z1")
    ds.rederive_location(row)
    assert row.zone == "UG-WN-YUM-BDB-Z1"


# --------------------------------------------------------- intake (F3, F4, F7)
def test_an_unreachable_check_saves_no_partner(monkeypatch):
    class Down:
        async def verify_registration(self, _no):
            raise ConnectionError("down")
    monkeypatch.setattr(iv, "get_connector", lambda name: Down())
    svc = iv.G2PRefugeeIntakeFormDataService.__new__(iv.G2PRefugeeIntakeFormDataService)
    with pytest.raises(iv.G2PRegistryException, match="URSB could not be reached"):
        run(svc._verify_partners([{"ursb_registration_no": "80020003318742",
                                   "internal_record_id": "p-1"}]))


class _Conn:
    """Who holds each partner reference: {ref: [holder, ...]}, a holder being
    'registered', 'rejected' or 'open'. A plain set means 'registered'."""

    def __init__(self, taken):
        if isinstance(taken, set):
            taken = {ref: ["registered"] for ref in taken}
        self.taken, self.asked, self.committed = taken, [], False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def execute(self, stmt, params):
        self.asked.append((str(stmt), params))
        if str(stmt).lstrip().lower().startswith("update"):
            self.taken.pop(params["r"], None)
            return _Result([])
        return _Result([(h, "x") for h in self.taken.get(params["r"], [])])

    async def commit(self):
        self.committed = True

    def updates(self):
        return [(sql, p) for sql, p in self.asked if sql.lstrip().lower().startswith("update")]


def _engine(monkeypatch, taken):
    import openg2p_fastapi_common.context as context

    conn = _Conn(taken)
    monkeypatch.setattr(context, "dbengine",
                        SimpleNamespace(get=lambda: SimpleNamespace(connect=lambda: conn)))
    return conn


def test_the_partner_reference_is_the_last_six_digits_when_free(monkeypatch):
    _engine(monkeypatch, set())
    assert run(iv._free_partner_reference("80020003318742", "s-1")) == "PRT-318742"


def test_a_partner_reference_already_taken_grows_until_it_is_free(monkeypatch):
    conn = _engine(monkeypatch, {"PRT-318742"})
    assert run(iv._free_partner_reference("80020009318742", "s-1")) == "PRT-9318742"
    assert conn.asked[0][1]["sid"] == "s-1"         # its own earlier saves don't count
    assert conn.updates() == []


def test_a_reference_held_only_by_a_rejected_registration_is_taken_over(monkeypatch):
    # Palabek, 22 Dec 2026: Correct and resubmit failed on the UNIQUE index
    # because the rejected registration still held PRT-644899. A rejected
    # partner was never registered, so its reference is released - only that
    # column - and the new registration keeps "PRT + last six digits".
    conn = _engine(monkeypatch, {"PRT-644899": ["rejected"]})
    assert run(iv._free_partner_reference("80020006644899", "new-1")) == "PRT-644899"
    [(sql, params)] = conn.updates()
    assert "functional_record_id = null" in sql.lower() and "'REJECTED'" in sql
    assert params["r"] == "PRT-644899"
    assert conn.committed


def test_a_reference_held_by_an_open_registration_is_not_taken_over(monkeypatch):
    for holders in (["open"], ["rejected", "open"], ["rejected", "registered"]):
        conn = _engine(monkeypatch, {"PRT-644899": list(holders)})
        assert run(iv._free_partner_reference("80020006644899", "new-1")) == "PRT-6644899"
        assert conn.updates() == [], holders


def test_an_ingested_submission_no_longer_holds_its_ids():
    rule = ds.SUBMISSION_STILL_OPEN
    assert "s.approval_status = 'PENDING'" in rule
    assert "register_ingest_process_status" in rule and "'PROCESSED'" in rule
    for path in ("register_domain/services/intake_validation.py", "bulk_import/service.py"):
        source = (ROOT / "src/openg2p_registry_refugee_extension" / path).read_text()
        assert "approval_status in ('PENDING', 'APPROVED')" not in source, path
        assert "SUBMISSION_STILL_OPEN" in source, path
