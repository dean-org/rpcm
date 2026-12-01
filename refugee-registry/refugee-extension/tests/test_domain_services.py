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


def _m(name="Akot Garang", rel="CHILD", sex="FEMALE", age=5):
    return {"member_name": name, "sex": sex, "age": age, "relationship_to_head": rel}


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


def test_programme_and_location_are_checked_together():
    """They live in separate sections, so neither payload carries the whole
    picture. The intake hook merges them; without that the target-area check
    silently never ran."""
    import inspect

    from openg2p_registry_refugee_extension.register_domain.services import (
        intake_validation as iv,
    )

    source = inspect.getsource(iv.G2PRefugeeIntakeFormDataService._check_programme_and_location)
    for key in ("programme_code", "registered_by_partner", "geo_lowest_level_value_id"):
        assert key in source, key
    assert "check_programme" in source
    # and again before approval, for a submission whose sections were each
    # saved while still incomplete
    assert hasattr(ds.G2PRegisterDomainServiceRefugeeHousehold, "validate_intake_submission")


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


def test_composition_is_counted_from_the_members_list():
    """What the Household Composition section shows on a saved record. It is
    NOT on the intake form: nothing has been counted while the form is open."""
    household = _rec(progres_id="UGA-00423318", household_size=None,
                     number_of_children=None, number_of_female_members=None,
                     number_of_male_members=None)
    members = [_rec(sex="MALE", age=25, household_progres_id=None),
               _rec(sex="FEMALE", age=23, household_progres_id=None),
               _rec(sex="FEMALE", age=12, household_progres_id=None)]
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
        _rec(sex="MALE", age=25, household_progres_id=None),
        _rec(sex="FEMALE", age=23, household_progres_id=None),
        _rec(sex="FEMALE", age=12, household_progres_id=None)])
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
