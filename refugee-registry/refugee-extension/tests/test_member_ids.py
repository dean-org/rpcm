"""Every member's own ProGres ID, and the household's own reference (8 Dec 2026).

The intake hook (register_domain/services/intake_validation.py) is what the
staff form AND the bulk import both go through, so this is where the rules are
held: each person is authenticated, a refusal saves nothing, and the household
is issued HH-<year>-<number> once per submission rather than at every save.

No database and no network: the session, ProGres and the duplicate check are
stand-ins.
"""

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

iv = pytest.importorskip(
    "openg2p_registry_refugee_extension.register_domain.services.intake_validation")
ids = pytest.importorskip(
    "openg2p_registry_refugee_extension.register_domain.services.household_ids")


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return self._rows


class _Session:
    """Answers the hook's few queries from a dict; remembers the updates."""

    def __init__(self, household_ref=None, head=None, answered=()):
        self.household_ref, self.head, self.answered = household_ref, head, list(answered)
        self.updates: list[dict] = []

    async def execute(self, statement, params=None):
        sql = str(statement)
        if sql.startswith("update"):
            self.updates.append(params)
            return _Rows([])
        if "from g2p_intake_form_refugee_households" in sql:
            return _Rows([(self.household_ref,)] if self.household_ref else [])
        if "relationship_to_head = 'HEAD'" in sql:
            return _Rows([(self.head,)] if self.head else [])
        if "last_auth_outcome" in sql:
            return _Rows(self.answered)
        raise AssertionError(sql)


class _ProGres:
    def __init__(self, no=(), down=False):
        self.no, self.down, self.asked = set(no), down, []

    async def authenticate(self, progres_id, _face):
        self.asked.append(progres_id)
        if self.down:
            raise ConnectionError("no signal")
        return SimpleNamespace(
            outcome="NO" if progres_id in self.no else "YES",
            reference=f"PGV4-{progres_id}", is_mock=True,
            authenticated_at=datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc))


@pytest.fixture
def hook(monkeypatch):
    progres = _ProGres()
    used: list[tuple] = []

    async def already_used(*args, **kw):
        used.append(args)

    issued = iter(["HH-2026-000001", "HH-2026-000002"])

    async def next_household_id():
        return next(issued)

    monkeypatch.setattr(iv, "get_connector", lambda name: progres)
    monkeypatch.setattr(iv, "_already_used", already_used)
    monkeypatch.setattr(ids, "next_household_id", next_household_id)
    service = iv.G2PRefugeeIntakeFormDataService.__new__(iv.G2PRefugeeIntakeFormDataService)
    return SimpleNamespace(service=service, progres=progres, used=used)


def _person(name, pid, rel="CHILD", **kw):
    return {"internal_record_id": f"m-{pid}", "member_name": name, "sex": "FEMALE",
            "age": 9, "relationship_to_head": rel, "individual_progres_id": pid, **kw}


# ------------------------------------------------------------- the members
def test_every_member_is_authenticated_and_keeps_only_the_answer(hook):
    payload = [_person("Deng Akot", "uga-00600001", "HEAD"),
               _person("Ayak Deng", "UGA-00600003", "SPOUSE")]
    run(hook.service._verify_members(payload, "sub-1", _Session()))
    assert hook.progres.asked == ["UGA-00600001", "UGA-00600003"]
    assert payload[0]["individual_progres_id"] == "UGA-00600001"   # normalised
    assert payload[1]["last_auth_outcome"] == "YES"
    assert payload[1]["last_auth_reference"] == "PGV4-UGA-00600003"
    assert payload[1]["last_auth_at"].tzinfo is None


def test_a_member_progres_refuses_saves_nothing_and_names_them(hook):
    hook.progres.no.add("UGA-00600003")
    payload = [_person("Deng Akot", "UGA-00600001", "HEAD"),
               _person("Ayak Deng", "UGA-00600003", "SPOUSE")]
    with pytest.raises(Exception, match="Ayak Deng's ProGres ID, UGA-00600003"):
        run(hook.service._verify_members(payload, "sub-1", _Session()))


def test_progres_unreachable_saves_nothing(hook):
    hook.progres.down = True
    with pytest.raises(Exception, match="could not be reached"):
        run(hook.service._verify_members(
            [_person("Deng Akot", "UGA-00600001", "HEAD")], "sub-1", _Session()))


def test_a_client_cannot_post_its_own_answer(hook):
    hook.progres.no.add("UGA-00600001")
    forged = _person("Deng Akot", "UGA-00600001", "HEAD", last_auth_outcome="YES")
    with pytest.raises(Exception, match="did not authenticate"):
        run(hook.service._verify_members([forged], "sub-1", _Session()))


def test_a_member_already_answered_is_not_asked_again(hook):
    """The table is saved whole at every added row."""
    session = _Session(answered=[("m-UGA-00600001", "UGA-00600001")])
    payload = [_person("Deng Akot", "UGA-00600001", "HEAD"),
               _person("Ayak Deng", "UGA-00600003", "SPOUSE")]
    run(hook.service._verify_members(payload, "sub-1", session))
    assert hook.progres.asked == ["UGA-00600003"]


def test_a_changed_id_is_asked_again(hook):
    session = _Session(answered=[("m-UGA-00600001", "UGA-00600009")])
    run(hook.service._verify_members(
        [_person("Deng Akot", "UGA-00600001", "HEAD")], "sub-1", session))
    assert hook.progres.asked == ["UGA-00600001"]


def test_each_id_is_checked_against_members_and_old_households(hook):
    run(hook.service._verify_members(
        [_person("Deng Akot", "UGA-00600001", "HEAD")], "sub-1", _Session()))
    tables = [args[0] for args in hook.used]
    assert tables == ["g2p_register_household_members", "g2p_register_refugee_households"]


def test_the_households_progres_id_is_its_heads(hook):
    session = _Session()
    payload = [_person("Ayak Deng", "UGA-00600003", "SPOUSE"),
               _person("Deng Akot", "UGA-00600001", "HEAD")]
    run(hook.service._verify_members(payload, "sub-1", session))
    assert {m["household_progres_id"] for m in payload} == {"UGA-00600001"}
    assert session.updates == [{"p": "UGA-00600001", "sid": "sub-1"}]


def test_a_member_with_no_id_is_left_to_the_domain_check(hook):
    """Which refuses them by name; the hook has nothing to ask ProGres."""
    run(hook.service._verify_members(
        [_person("Deng Akot", "", "HEAD")], "sub-1", _Session()))
    assert hook.progres.asked == []


# ----------------------------------------------------------- the household
def _household(**kw):
    return {"internal_record_id": "hh-1", **kw}


def test_a_new_household_is_issued_its_own_reference(hook):
    record = _household()
    run(hook.service._verify_households([record], None, _Session()))
    assert record["functional_record_id"] == "HH-2026-000001"


def test_the_reference_is_issued_once_per_submission(hook):
    """Each section is saved on its own; a number is not burned at each save."""
    record = _household()
    run(hook.service._verify_households(
        [record], "sub-1", _Session(household_ref="HH-2026-000042")))
    assert record["functional_record_id"] == "HH-2026-000042"


def test_a_client_cannot_type_the_households_ids(hook):
    record = _household(functional_record_id="UGA-00600001", progres_id="UGA-00600009")
    run(hook.service._verify_households([record], "sub-1", _Session(head="UGA-00600001")))
    assert record["functional_record_id"] == "HH-2026-000001"
    assert record["progres_id"] == "UGA-00600001"      # the head's, from the members


def test_the_reference_has_its_shape():
    assert ids.format_household_id(7, 2026) == "HH-2026-000007"
