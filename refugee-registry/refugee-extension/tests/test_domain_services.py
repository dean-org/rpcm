"""Register domain services: the platform's hooks into each RPCMS register."""

import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

ds = pytest.importorskip(
    "openg2p_registry_refugee_extension.register_domain.services.domain_services")
from test_platform_contract import mnemonics  # noqa: E402


@pytest.mark.parametrize("mnemonic", mnemonics())
def test_every_register_has_a_domain_service(mnemonic):
    """Approving a change request REQUIRES one (G2PRegisterChangeRequestService.
    _get_required_domain_service). Without it every edit on :3000 fails."""
    import importlib

    module = importlib.import_module(
        "openg2p_registry_refugee_extension.register_domain.services")
    cls = getattr(module, f"G2PRegisterDomainService{mnemonic}", None)
    assert cls is not None
    svc = cls.__new__(cls)
    assert isinstance(svc.construct_record_name({"functional_record_id": "X"}), str)
    assert isinstance(svc.construct_search_text({"functional_record_id": "X"}), str)


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


_IDS = iter(range(600100, 700000))


def _m(name="Akot Garang", rel="CHILD", sex="FEMALE", age=5, pid=None):
    """One member. Each gets their own ProGres ID unless one is given."""
    pid = f"UGA-00{next(_IDS)}" if pid is None else pid
    return {"member_name": name, "sex": sex, "age": age, "relationship_to_head": rel,
            "individual_progres_id": pid}


@pytest.mark.parametrize("members, error", [
    ([_m("Akot Garang", "HEAD", age=30), _m("Deng Akot")], None),
    # two people in one household really can share a name
    ([_m("Akot Garang", "HEAD", age=34), _m("Akot Garang", age=7)], None),
    ([_m("O'Brien Lado", "HEAD", age=30)], None),
    ([_m("Abdul-Rahman Musa", "HEAD", age=30)], None),
    ([_m(rel="HEAD"), _m()], "listed twice"),
    ([_m("Deng Akot"), _m("Ayak Akot")], "Exactly one"),
    ([_m("Deng Akot", "HEAD"), _m("Ayak Akot", "HEAD")], "Exactly one"),
    ([_m("", "HEAD")], "no name"),
    ([_m("Deng 2 Akot", "HEAD")], "does not look like a name"),
    ([_m("D3ng", "HEAD")], "does not look like a name"),
    ([_m("A", "HEAD")], "does not look like a name"),
    ([_m("Deng Akot", "HEAD", sex="X")], "sex"),
    ([_m("Deng Akot", "HEAD", age=200)], "between 0 and 120"),
    ([_m("Deng Akot", "BOSS")], "related"),
    # Every person has their own ProGres ID (8 Dec 2026).
    ([_m("Deng Akot", "HEAD", pid="")], "has no ProGres ID"),
    ([_m("Deng Akot", "HEAD", pid="12345")], "is not one"),
    ([_m("Deng Akot", "HEAD", pid="UGA-00600001"), _m("Ayak Akot", pid="uga-00600001")],
     "have the same ProGres ID"),
])
def test_household_members(members, error):
    svc = ds.G2PRegisterDomainServiceHouseholdMember.__new__(
        ds.G2PRegisterDomainServiceHouseholdMember)
    if error is None:
        run(svc.validate_domain_attributes(members))
    else:
        with pytest.raises(Exception, match=error):
            run(svc.validate_domain_attributes(members))


def _partner(**kw):
    base = dict(functional_record_id="PRT-1", compliance_status="COMPLIANT",
                last_approved_by="Reviewer", last_approved_at=None, mou_status=None)
    base.update(kw)
    return SimpleNamespace(**base)


class _Session:
    def add(self, _):
        pass


def test_approved_compliant_partner_is_validated():
    svc = ds.G2PRegisterDomainServiceNGOPartner.__new__(ds.G2PRegisterDomainServiceNGOPartner)
    row = _partner()
    run(svc.post_ingest("reg", row, _Session()))
    assert row.validation_status == "VALIDATED"
    assert row.validated_by == "Reviewer"
    assert row.mou_status == "DRAFT"


def test_approved_non_compliant_partner_is_rejected_with_the_reason():
    svc = ds.G2PRegisterDomainServiceNGOPartner.__new__(ds.G2PRegisterDomainServiceNGOPartner)
    row = _partner(compliance_status="NON_COMPLIANT")
    run(svc.post_ingest("reg", row, _Session()))
    assert row.validation_status == "REJECTED"
    assert "NON_COMPLIANT" in row.validation_note


def test_partner_blockers():
    ok = {"validation_status": "VALIDATED", "mou_status": "SIGNED",
          "compliance_status": "COMPLIANT", "permit_expiry_date": date.today() + timedelta(days=9)}
    assert ds.partner_blockers(ok) == []
    expired = {**ok, "permit_expiry_date": date.today() - timedelta(days=1)}
    assert ds.partner_blockers(expired) == ["NGO Bureau permit expired"]
    assert any("not validated" in b for b in ds.partner_blockers({**ok, "validation_status": None}))
    assert ds.partner_blockers(None) == ["not in the registry"]


def test_an_unsigned_mou_no_longer_blocks_a_partner(monkeypatch):
    """25 Nov 2026: the MoU is out of the flow. The check is kept behind
    MOU_REQUIRED, so it must still work when switched back on."""
    ok = {"validation_status": "VALIDATED", "mou_status": "DRAFT",
          "compliance_status": "COMPLIANT", "permit_expiry_date": date.today() + timedelta(days=9)}
    assert ds.MOU_REQUIRED is False
    assert ds.partner_blockers(ok) == []
    monkeypatch.setattr(ds, "MOU_REQUIRED", True)
    assert any("MoU not signed" in b for b in ds.partner_blockers(ok))


def test_change_requests_cannot_set_server_owned_partner_fields():
    for field in ("validation_status", "mou_status", "mou_signed_by", "compliance_status"):
        assert field in ds.PARTNER_CR_SERVER_OWNED
    assert "mou_sign_requested" not in ds.PARTNER_CR_SERVER_OWNED   # the way to sign


def test_retired_household_columns_are_gone_and_dropped_at_startup():
    """programme_code, village and id_expiry_date were dropped on 11 Dec 2026:
    no model declares them, and startup drops them from an older database."""
    from openg2p_registry_refugee_extension import app
    from openg2p_registry_refugee_extension.bulk_import.models import (
        G2PRpcmsImportBatch,
        G2PRpcmsImportHousehold,
    )
    from openg2p_registry_refugee_extension.register_domain.models import (
        G2PIntakeFormRefugeeHousehold,
        G2PRegisterHistoryRefugeeHousehold,
        G2PRegisterRefugeeHousehold,
    )

    for model in (G2PRegisterRefugeeHousehold, G2PRegisterHistoryRefugeeHousehold,
                  G2PIntakeFormRefugeeHousehold, G2PRpcmsImportBatch,
                  G2PRpcmsImportHousehold):
        table = model.__table__
        retired = app.RETIRED_COLUMNS[table.name]
        assert not set(retired) & set(table.columns.keys()), table.name
    # who registered a household is kept
    assert "registered_by_partner" in G2PRegisterRefugeeHousehold.__table__.columns


# --- household composition is counted, never typed --------------------------
class _CountedRows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _CompositionSession:
    """Just enough session for recompute_composition: get, scalars, add."""

    def __init__(self, household, members):
        self.household, self.members, self.added = household, members, []

    async def get(self, _cls, _pk):
        return self.household

    async def scalars(self, _stmt):
        return _CountedRows(self.members)

    def add(self, obj):
        self.added.append(obj)


def _rec(**kw):
    return SimpleNamespace(**kw)


def _member(sex, age, rel="CHILD", pid=None, outcome=None):
    return _rec(sex=sex, age=age, relationship_to_head=rel, individual_progres_id=pid,
                household_progres_id=None, last_auth_outcome=outcome,
                last_auth_reference=f"ref-{pid}" if outcome else None,
                last_auth_at=None)


def test_composition_is_counted_from_the_members_list():
    """What the Household Composition section shows on a saved record. It is
    NOT on the intake form: nothing has been counted while the form is open."""
    household = _rec(progres_id="UGA-00423318", household_size=None,
                     number_of_children=None, number_of_female_members=None,
                     number_of_male_members=None)
    members = [_member("MALE", 25, "HEAD", "UGA-00423318"),
               _member("FEMALE", 23, "SPOUSE", "UGA-00423319"),
               _member("FEMALE", 12, "CHILD", "UGA-00423320")]
    session = _CompositionSession(household, members)

    run(ds.recompute_composition("hh-1", session))

    assert household.household_size == 3
    assert household.number_of_children == 1
    assert household.number_of_female_members == 2
    assert household.number_of_male_members == 1
    assert session.added == [household]
    # Every member carries the household's ProGres ID, for the ledger's
    # duplicate check.
    assert all(m.household_progres_id == "UGA-00423318" for m in members)


def test_members_aged_60_or_over_are_counted_for_an_elderly_programme():
    """8 Dec 2026: what a pension or elderly-support rule reads."""
    household = _rec(progres_id="UGA-1", household_size=None, number_of_children=None,
                     number_of_female_members=None, number_of_male_members=None,
                     number_of_elderly_members=None)
    members = [_member("FEMALE", 72, "HEAD", "UGA-1"),
               _member("MALE", 60, "SPOUSE", "UGA-2"),       # 60 counts
               _member("MALE", 59, "SIBLING", "UGA-3"),
               _member("FEMALE", 9, "CHILD", "UGA-4")]
    run(ds.recompute_composition("hh-e", _CompositionSession(household, members)))
    assert household.number_of_elderly_members == 2
    assert household.number_of_children == 1


def test_members_aged_18_or_over_are_counted_for_a_programme_for_adults():
    """10 Dec 2026: a programme for adults gives an amount per adult, and
    PBMS multiplies by this count. 18 counts as an adult; 17 does not."""
    household = _rec(progres_id="UGA-1", household_size=None, number_of_children=None,
                     number_of_female_members=None, number_of_male_members=None,
                     number_of_elderly_members=None, number_of_adult_members=None)
    members = [_member("FEMALE", 40, "HEAD", "UGA-1"),
               _member("MALE", 18, "CHILD", "UGA-2"),
               _member("MALE", 17, "CHILD", "UGA-3"),
               _member("FEMALE", 0, "CHILD", "UGA-4")]
    run(ds.recompute_composition("hh-a", _CompositionSession(household, members)))
    assert household.number_of_adult_members == 2
    assert household.number_of_children == 2
    assert household.number_of_adult_members + household.number_of_children == \
        household.household_size


def test_the_households_progres_id_is_its_heads_own():
    """Since 8 Dec 2026 nobody types the household's ProGres ID: it is the
    head's, from the members list, and so is its ProGres answer."""
    household = _rec(progres_id=None, household_size=None, number_of_children=None,
                     number_of_female_members=None, number_of_male_members=None,
                     last_auth_outcome=None, last_auth_reference=None,
                     last_auth_at=None)
    members = [_member("FEMALE", 30, "SPOUSE", "UGA-00600003", "YES"),
               _member("MALE", 33, "HEAD", "UGA-00600001", "YES")]
    run(ds.recompute_composition("hh-3", _CompositionSession(household, members)))
    assert household.progres_id == "UGA-00600001"
    assert (household.last_auth_outcome, household.last_auth_reference) == (
        "YES", "ref-UGA-00600001")
    assert all(m.household_progres_id == "UGA-00600001" for m in members)


def test_a_household_from_before_member_ids_keeps_its_progres_id():
    household = _rec(progres_id="UGA-00500001", household_size=None,
                     number_of_children=None, number_of_female_members=None,
                     number_of_male_members=None)
    members = [_member("MALE", 40, "HEAD"), _member("FEMALE", 9)]
    run(ds.recompute_composition("hh-4", _CompositionSession(household, members)))
    assert household.progres_id == "UGA-00500001"
    assert household.household_size == 2


def test_composition_entered_through_the_api_survives_a_household_with_no_members():
    """Bulk ingest may post counts with no member rows. _check_composition
    validates those; recompute must not blank them."""
    household = _rec(progres_id="UGA-00600001", household_size=4,
                     number_of_children=2, number_of_female_members=2,
                     number_of_male_members=2)
    session = _CompositionSession(household, [])

    run(ds.recompute_composition("hh-2", session))

    assert household.household_size == 4
    assert session.added == []


def test_a_missing_household_is_not_an_error():
    session = _CompositionSession(None, [])
    run(ds.recompute_composition("gone", session))
    assert session.added == []


def _counted(svc_cls, register_row):
    """Run a domain service's post_ingest over a three-person household."""
    household = _rec(progres_id="UGA-00423318", household_size=None,
                     number_of_children=None, number_of_female_members=None,
                     number_of_male_members=None)
    session = _CompositionSession(household, [
        _member("MALE", 25, "HEAD"), _member("FEMALE", 23, "SPOUSE"),
        _member("FEMALE", 12)])
    svc = svc_cls.__new__(svc_cls)
    run(svc.post_ingest("reg", register_row, session))
    return household


def test_ingesting_the_household_fills_the_composition_section():
    """The wiring, not just the arithmetic: this is what puts numbers in the
    Household Composition section of a SAVED record."""
    household = _counted(ds.G2PRegisterDomainServiceRefugeeHousehold,
                         _rec(internal_record_id="hh-1"))
    assert (household.household_size, household.number_of_children) == (3, 1)


def test_ingesting_a_member_recounts_the_household_it_belongs_to():
    """Members may be written after the household, so the count is redone."""
    household = _counted(ds.G2PRegisterDomainServiceHouseholdMember,
                         _rec(link_internal_record_id="hh-1"))
    assert household.household_size == 3


def test_a_member_with_no_household_is_skipped():
    svc = ds.G2PRegisterDomainServiceHouseholdMember.__new__(
        ds.G2PRegisterDomainServiceHouseholdMember)
    session = _CompositionSession(None, [])
    run(svc.post_ingest("reg", _rec(link_internal_record_id=None), session))
    assert session.added == []


# --------------------------- one partner per zone, across all programmes
# 10 Dec 2026, OPM: only one partner may ever work in a zone, whatever the
# benefit, so which partner serves a household is never in question.
_Z1 = "UG-WN-YUM-BDB-Z1"
_HOLDER = {"internal_record_id": "rec-412900", "functional_record_id": "PRT-412900",
           "organisation_name": "West Nile Relief Partners"}


def _holders(monkeypatch, rows):
    asked = []

    async def fake(sql, params):
        asked.append((sql, params))
        return [r for r in rows]
    monkeypatch.setattr(ds, "_registry_rows", fake)
    return asked


def _at(zone, **extra):
    hierarchy = {"hierarchy": [{"level_mnemonic": "zone", "level_value_id": zone,
                                "level_value_mnemonic": "Zone 1"}]}
    return {"geo_lowest_level_value_id": zone, "geo_code_hierarchy_json": hierarchy,
            **extra}


def test_a_second_partner_is_refused_a_taken_zone(monkeypatch):
    asked = _holders(monkeypatch, [_HOLDER])
    with pytest.raises(ds.G2PRegistryException) as err:
        run(ds.require_own_zone(_at(_Z1)))
    message = err.value.message
    assert "West Nile Relief Partners (PRT-412900) already works in Zone 1" in message
    assert "Only one partner may work in a zone" in message
    sql, params = asked[0]
    assert params == {"zone": _Z1}
    # A REJECTED partner may never operate, so it holds no zone.
    assert "<> 'REJECTED'" in sql and "record_status = 'ACTIVE'" in sql


def test_a_partner_keeping_its_own_zone_is_not_its_own_rival(monkeypatch):
    """An edit (change request) that leaves the zone alone must pass."""
    _holders(monkeypatch, [_HOLDER])
    run(ds.require_own_zone(_at(_Z1, internal_record_id="rec-412900")))
    run(ds.require_own_zone(_at(_Z1, functional_record_id="PRT-412900")))


def test_a_free_zone_and_a_section_without_an_address_pass(monkeypatch):
    asked = _holders(monkeypatch, [])
    run(ds.require_own_zone(_at("UG-WN-YUM-BDB-Z4")))
    run(ds.require_own_zone({"organisation_name": "No address in this section"}))
    assert len(asked) == 1  # the section without an address asked nothing


def test_the_partner_form_checks_the_zone_after_the_address(monkeypatch):
    """Wired into every section save and change request of a partner."""
    _holders(monkeypatch, [_HOLDER])

    async def full(record, what):
        return None
    monkeypatch.setattr(ds, "require_full_address", full)
    svc = ds.G2PRegisterDomainServiceNGOPartner.__new__(
        ds.G2PRegisterDomainServiceNGOPartner)
    with pytest.raises(ds.G2PRegistryException, match="already works in"):
        run(svc.validate_domain_attributes([_at(_Z1)]))
