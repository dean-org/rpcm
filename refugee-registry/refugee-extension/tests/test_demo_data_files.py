"""The two demo data files are the source of truth for the mocks.

They also tell a demo operator what to type, so a file that disagrees with
what the mocks answer is worse than no file at all.
"""

import json
import re
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT.parent / "mocks" / "data"
sys.path.insert(0, str(ROOT / "src"))

from openg2p_registry_refugee_extension.register_domain.services.intake_validation import (  # noqa: E402
    G2PRefugeeIntakeFormDataService as Intake,
)

PARTNERS = json.loads((DATA / "ngo_partners.json").read_text())["partners"]
INDIVIDUALS = json.loads((DATA / "progres_individuals.json").read_text())["individuals"]


@pytest.mark.parametrize("partner", PARTNERS, ids=lambda p: p["partner_ref"])
def test_partner_entry_is_complete(partner):
    assert re.fullmatch(r"\d{14}", partner["ursb_registration_no"])
    assert partner["ngo_bureau_permit_no"].startswith("NGO/PMT/")
    assert partner["ursb_status"] in ("ACTIVE", "DISSOLVED")
    assert partner["ngo_bureau_status"] in ("VALID", "EXPIRED")
    date.fromisoformat(partner["permit_expiry"])
    profile = partner["_demo_profile"]
    assert {"country_director", "contact_person", "contact_email",
            "operating_area_code", "sector_code"} <= set(profile)


@pytest.mark.parametrize("partner", PARTNERS, ids=lambda p: p["partner_ref"])
def test_partner_ref_is_prt_plus_the_last_six_ursb_digits(partner):
    """intake_validation assigns the reference this way; the file must agree,
    or the demo seed and the registry would disagree about who a partner is."""
    assert partner["partner_ref"] == f"PRT-{partner['ursb_registration_no'][-6:]}"


@pytest.mark.parametrize("partner", PARTNERS, ids=lambda p: p["partner_ref"])
def test_stated_outcome_matches_the_derived_compliance(partner):
    """`_outcome` is what the operator reads; _compliance() is what the code
    does. They must say the same thing."""
    derived = Intake._compliance(
        partner["ursb_status"] == "ACTIVE",
        partner["ngo_bureau_status"] == "VALID",
        date.fromisoformat(partner["permit_expiry"]),
    )
    assert partner["_outcome"].startswith(derived), partner["_outcome"]


def test_partner_numbers_are_unique():
    for key in ("ursb_registration_no", "ngo_bureau_permit_no", "partner_ref", "name"):
        values = [p[key] for p in PARTNERS]
        assert len(values) == len(set(values)), key


def test_demo_seed_flags_are_known_and_cover_the_three_demo_states():
    seeded = {p["partner_ref"]: p["_demo_seed"] for p in PARTNERS if "_demo_seed" in p}
    assert set(seeded.values()) <= {"READY", "PENDING"}
    assert "READY" in seeded.values(), "one partner must be ready to register households"
    compliant = [p for p in PARTNERS if "_demo_seed" in p and p["_outcome"].startswith("COMPLIANT")]
    failing = [p for p in PARTNERS if "_demo_seed" in p and p["_outcome"].startswith("NON_COMPLIANT")]
    assert compliant and failing, "the demo needs a partner to validate and one to reject"
    assert any("_demo_seed" not in p and p["_outcome"].startswith("COMPLIANT") for p in PARTNERS), \
        "keep a passing partner free, to register one live"


def test_progres_ids_are_well_formed_and_unique():
    ids = [i["progres_id"] for i in INDIVIDUALS]
    assert len(ids) == len(set(ids))
    for i in INDIVIDUALS:
        assert re.fullmatch(r"UGA-\d{8}", i["progres_id"])
        assert isinstance(i["active"], bool)
        date.fromisoformat(i["id_expiry"])


def test_progres_has_an_inactive_id_and_free_spares():
    assert any(not i["active"] for i in INDIVIDUALS), "needed to show a refused household"
    free = [i for i in INDIVIDUALS if i["progres_id"].startswith("UGA-0060") and i["active"]]
    # Every member needs their own ID since 8 Dec 2026, so a live household of
    # four takes four spares.
    assert len(free) >= 40, "keep spare IDs for registering households live"


def _demo_people():
    """(household head's ID, person's ID, relationship) for every seeded person."""
    out = []
    for name in ("HOUSEHOLDS", "UNASSIGNED"):
        literal = _seed_literal(name)
        rows = ([r for rows in literal.values() for r in rows]
                if isinstance(literal, dict) else literal)
        for head_id, _place, spec in rows:
            for part in spec.split("|"):
                _n, _sex, _age, rel, pid = part.split(":")
                out.append((head_id, pid, rel))
    return out


def test_every_demo_member_has_their_own_id_known_to_the_mock():
    """The seed authenticates each person, as the intake hook does: a member
    the mock does not know would be left out of their household silently."""
    known = {i["progres_id"] for i in INDIVIDUALS if i["active"]}
    people = _demo_people()
    assert people
    ids = [pid for _h, pid, _r in people]
    assert len(ids) == len(set(ids)), "one person in two demo households"
    for head_id, pid, rel in people:
        assert pid in known, f"{pid} ({head_id}) is not an active mock ProGres ID"
        assert (pid == head_id) == (rel == "HEAD"), (
            f"{head_id}: the head's own ID is the household's, and only the head's")


# --------------------------------------------------------------- reset-demo
sys.path.insert(0, str(ROOT.parent / "scripts"))


def _reset_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "reset_demo", ROOT.parent / "scripts" / "reset_demo.py")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except ImportError as exc:                      # asyncpg only in the image
        pytest.skip(f"reset_demo needs {exc.name}")
    return module


def test_reset_covers_every_register_table():
    """A register whose table is missing from reset_demo.REGISTERS would
    survive a reset and quietly poison the next demo. Checked against the
    models' real __tablename__, not a guessed name."""
    import importlib

    reset = _reset_module()
    covered = set(reset.registry_tables())
    models = importlib.import_module(
        "openg2p_registry_refugee_extension.register_domain.models")
    missing = sorted(
        cls.__tablename__
        for name in dir(models)
        if (cls := getattr(models, name, None)) is not None
        and hasattr(cls, "__tablename__")
        and cls.__tablename__ not in covered
    )
    assert not missing, f"reset_demo would leave these tables behind: {missing}"


def test_reset_covers_the_assignment_tables():
    """The enrolments (8 Dec 2026) and the trail are RPCMS's own tables, not
    registers, so the register check above does not see them. Left behind,
    an enrolment would outlive its household."""
    from openg2p_registry_refugee_extension import assignment

    reset = _reset_module()
    missing = sorted(
        cls.__tablename__
        for cls in (assignment.G2PRpcmsProgrammeEnrolment,
                    assignment.G2PRpcmsAssignment)
        if cls.__tablename__ not in reset.RPCMS_IMPORT)
    assert not missing, f"reset_demo would leave these tables behind: {missing}"


def test_reset_covers_the_partner_correction_links():
    """Which rejected partner registration each correction draft corrects
    (22 Dec 2026). The submissions on both ends are gone with the intake
    tables, so a link left behind would point at nothing."""
    from openg2p_registry_refugee_extension import partner_correction

    reset = _reset_module()
    table = partner_correction.G2PRpcmsPartnerCorrection.__tablename__
    assert table in reset.RPCMS_IMPORT


def test_reset_restarts_the_household_numbering_the_intake_hook_uses():
    """After a reset the next household is HH-<year>-000001 again (17 Dec
    2026: it carried on from the last number). reset_demo names the sequence
    itself, so it must be the one household_ids issues numbers from, and it
    must look at the tables that hold the IDs."""
    from openg2p_registry_refugee_extension.register_domain.models import (
        G2PIntakeFormRefugeeHousehold, G2PRegisterRefugeeHousehold)
    from openg2p_registry_refugee_extension.register_domain.services import household_ids

    reset = _reset_module()
    assert reset.HOUSEHOLD_SEQUENCE == household_ids.SEQUENCE
    assert set(reset.HOUSEHOLD_TABLES) == {G2PRegisterRefugeeHousehold.__tablename__,
                                           G2PIntakeFormRefugeeHousehold.__tablename__}
    assert household_ids.format_household_id(1, 2026) == "HH-2026-000001"


def test_reset_keeps_the_metadata_and_the_policies():
    """A reset must leave a working system: the forms and the approval
    policies are what make the next demo possible."""
    reset = _reset_module()
    all_tables = set(reset.registry_tables()) | set(reset.SHARED)
    for kept in ("g2p_register_definitions", "g2p_register_sections", "g2p_register_schemas",
                 "g2p_register_ui_tabs", "g2p_intake_form_definitions",
                 "g2p_registry_awe_policy_configurations"):
        assert kept not in all_tables, kept
    for kept in ("approval_policy", "approval_stage", "approver_rule"):
        assert kept not in reset.AWE_TABLES, kept


# The foreign keys AWE really has, read from the running database with:
#   select tc.table_name, kcu.column_name, ccu.table_name
#     from information_schema.table_constraints tc ...
# approval_task.decision_id <-> approval_decision.task_id is a CYCLE, which is
# why reset_demo clears the nullable side before deleting anything.
AWE_FOREIGN_KEYS = [
    ("approval_decision", "approval_request"),
    ("approval_decision", "approval_task"),
    ("approval_event", "approval_request"),
    ("approval_task", "approval_decision"),
    ("approval_task", "approval_request"),
    ("approval_task", "approval_stage"),
    ("webhook_delivery", "approval_event"),
]


def test_awe_delete_order_satisfies_the_foreign_keys():
    """The first --yes run failed on ForeignKeyViolationError: decisions were
    deleted while tasks still referenced them. A child must be deleted before
    the parent it points at."""
    reset = _reset_module()
    order = list(reset.AWE_TABLES)
    # the cycle is broken up front, so that one edge does not constrain order
    assert "approval_task" in reset.AWE_BREAK_CYCLE
    assert "decision_id = null" in reset.AWE_BREAK_CYCLE
    ignored = {("approval_task", "approval_decision")}

    position = {name: i for i, name in enumerate(order)}
    for child, parent in AWE_FOREIGN_KEYS:
        if (child, parent) in ignored or parent not in position:
            continue   # a parent we deliberately keep, such as approval_stage
        assert child in position, f"{child} is never deleted"
        assert position[child] < position[parent], (
            f"{child} references {parent} but is deleted after it")


def test_an_unknown_option_changes_nothing():
    """`--orphan` (singular) once fell through to the full destructive reset."""
    reset = _reset_module()
    for typo in ("--orphan", "--orphans", "-y", "--force"):
        assert typo in reset.ALIASES or typo in reset.KNOWN_FLAGS, typo
    for bad in ("--orphnas", "--all", "-x", "yes"):
        with pytest.raises(SystemExit) as exc:
            reset.parse_flags([bad])
        assert "changed nothing" in str(exc.value)
    assert reset.parse_flags(["--orphan", "--yes"]) == {"--orphans", "--yes"}


# --------------------------------------------------------------------------
# The demo programmes carry TWO amounts and they mean different things:
#   "amount" is what one household gets (the PBMS entitlement rule)
#   "total"  is the programme's whole budget, which the remaining amount and
#            the over-commitment warning are measured against.
# The addon refuses a programme whose per-household amount exceeds its total,
# so a seed that broke that rule would fail halfway through, after creating
# partners and households.
# --------------------------------------------------------------------------
def _demo_programmes():
    """Read PROGRAMMES out of demo_seed.py without importing it."""
    import ast

    source = (ROOT.parent / "scripts" / "demo_seed.py").read_text()
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, "id", None) == "PROGRAMMES" for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("PROGRAMMES not found in scripts/demo_seed.py")


DEMO_PROGRAMMES = _demo_programmes()


def test_the_demo_seeds_more_than_one_programme():
    assert len(DEMO_PROGRAMMES) >= 2


@pytest.mark.parametrize("programme", DEMO_PROGRAMMES, ids=lambda p: p["code"])
def test_demo_programme_entry_is_complete(programme):
    assert {"code", "description", "start", "end", "benefit_type", "amount", "total",
            "targets", "partners", "complete", "donor"} <= set(programme)
    assert programme["donor"], (
        f"{programme['code']} has no donor, so no AMP record can be created for it - and a "
        "programme without an AMP record cannot get past step 1")
    assert re.fullmatch(r"PRG-\d{4}-\d{3}", programme["code"])
    assert date.fromisoformat(programme["start"]) < date.fromisoformat(programme["end"])
    assert programme["targets"], "a programme with no target area accepts no household"
    # No partner is allowed (8 Dec 2026): households are registered under the
    # programme and wait for a partner working in their zone.
    assert isinstance(programme["partners"], list)


def test_each_demo_programme_has_its_own_donor():
    """Since 8 Dec 2026 one AMP record may fund several programmes, each with
    its own share. The demo still names a different donor per programme, so the
    AMP screen shows two commitments and the seed never has to work out which
    programme's share an existing record was meant for."""
    donors = [p["donor"] for p in DEMO_PROGRAMMES]
    assert len(set(donors)) == len(donors), f"two demo programmes share a donor: {donors}"


def test_one_demo_programme_has_two_partners_and_one_has_none():
    """Since 8 Dec 2026 a household is served by the partner linked to its
    programme in its zone. The demo shows both ends: a programme with two
    partners, each in its own zone, and a programme no partner serves yet."""
    assert any(len(p["partners"]) > 1 for p in DEMO_PROGRAMMES)
    assert any(not p["partners"] for p in DEMO_PROGRAMMES)


@pytest.mark.parametrize("programme", DEMO_PROGRAMMES, ids=lambda p: p["code"])
def test_demo_programme_budget_holds_at_least_one_household(programme):
    per_household, total = programme["amount"], programme["total"]
    assert per_household > 0, "every household must be entitled to something"
    assert total > 0, "without a programme amount there is nothing to track"
    assert per_household <= total, (
        f"{programme['code']}: one household would get UGX {per_household:,} out of a "
        f"programme amount of UGX {total:,} - the addon rejects this on write")


@pytest.mark.parametrize("programme", DEMO_PROGRAMMES, ids=lambda p: p["code"])
def test_demo_programme_budget_is_worth_demonstrating(programme):
    """The point of the budget is to show an amount LEFT after a cycle runs."""
    assert programme["total"] >= programme["amount"] * 2, (
        f"{programme['code']}: the programme amount only covers "
        f"{programme['total'] // programme['amount']} household(s), so the demo "
        "would show nothing remaining")


# ------------------------------------- a full address, down to the zone
# 8 Dec 2026: every partner and every household is recorded down to the zone,
# and a household is served by the partners linked to its programme who work
# in that zone (assignment/service.py). These keep the demo inside the rule.
def _seed_literal(name):
    import ast

    source = (ROOT.parent / "scripts" / "demo_seed.py").read_text()
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in scripts/demo_seed.py")


def _parents():
    """code -> parent code, from the Master Data seed the demo runs on."""
    seed = (ROOT.parent / "seed" / "master_data.sql").read_text()
    rows = re.findall(
        r"\('([A-Z0-9-]+)',\s*'lvl-\w+',\s*'[^']+',\s*(?:'([A-Z0-9-]+)'|NULL)\)", seed)
    return {code: parent or None for code, parent in rows}


def _levels():
    """code -> level, from the Master Data seed the demo runs on."""
    seed = (ROOT.parent / "seed" / "master_data.sql").read_text()
    return dict(re.findall(r"\('([A-Z0-9-]+)',\s*'lvl-(\w+)'", seed))


def _inside(code, area, parents):
    while code:
        if code == area:
            return True
        code = parents.get(code)
    return False


def _area(ref):
    return next(p["_demo_profile"]["operating_area_code"] for p in PARTNERS
                if p.get("partner_ref") == ref)


@pytest.mark.parametrize("partner", PARTNERS, ids=lambda p: p["partner_ref"])
def test_every_demo_partner_works_in_a_zone(partner):
    """Including the ones registered live: the operator types what this says."""
    code = partner["_demo_profile"]["operating_area_code"]
    assert _levels().get(code) == "zone", f"{partner['partner_ref']} works at {code}"
    assert partner["_demo_profile"]["operating_area"].count(">") == 3


def test_every_demo_household_has_a_full_address():
    levels = _levels()
    seeded = [h for spec in _seed_literal("HOUSEHOLDS").values() for h in spec]
    for progres_id, place, _members in seeded + _seed_literal("UNASSIGNED"):
        assert levels.get(place) == "zone", f"{progres_id} is recorded at {place}"


def test_every_demo_household_is_inside_its_programmes_target_area():
    parents = _parents()
    households = _seed_literal("HOUSEHOLDS")
    for spec in DEMO_PROGRAMMES:
        for progres_id, place, _members in households.get(spec["code"], []):
            assert any(_inside(place, t, parents) for t in spec["targets"]), (
                f"{progres_id} at {place} is outside {spec['code']}'s target area")


def test_every_linked_demo_partner_works_inside_the_target_area():
    """PBMS refuses to link one that does not (agency_link.create)."""
    parents = _parents()
    for spec in DEMO_PROGRAMMES:
        for ref in spec["partners"]:
            assert any(_inside(_area(ref), t, parents) for t in spec["targets"]), (
                f"{ref} at {_area(ref)} is outside {spec['code']}'s target area")


def test_no_two_demo_partners_work_in_one_zone():
    """One partner per zone, across all programmes (10 Dec 2026). Including the
    partners an operator registers live: the registry would refuse the second."""
    zones = {}
    for partner in PARTNERS:
        zones.setdefault(partner["_demo_profile"]["operating_area_code"], []).append(
            partner["partner_ref"])
    assert {z: refs for z, refs in zones.items() if len(refs) > 1} == {}


def test_the_partner_that_left_the_shared_zone_is_moved_by_the_seed():
    """Before 10 Dec 2026 PRT-812045 shared Bidibidi Zone 1 with PRT-412900. A
    re-seed moves it where the file now puts it; it must not move it back into
    a zone another partner holds."""
    moved = _seed_literal("LEFT_SHARED_ZONE")
    for ref, old_zone in moved.items():
        assert _area(ref) != old_zone
        assert old_zone in {_area(p["partner_ref"]) for p in PARTNERS if p["partner_ref"] != ref}


def test_the_demo_shows_served_households_and_a_zone_nobody_serves():
    """Each household is served by its zone's partner, or by nobody yet. Both
    are what the Assign households screen has to show, and no seeded household
    is served by two."""
    households = _seed_literal("HOUSEHOLDS")
    served = served_by_none = False
    for spec in DEMO_PROGRAMMES:
        zones = [_area(ref) for ref in spec["partners"]]
        for _pid, place, _members in households.get(spec["code"], []):
            serving = zones.count(place)
            assert serving <= 1, f"{_pid} at {place} would have two partners"
            served |= serving == 1
            served_by_none |= serving == 0
    assert served and served_by_none


def test_both_partners_of_the_elderly_programme_serve_someone():
    """PRT-812045 moved to Zone 5, where a PRG-2026-004 household lives, so the
    elderly programme still shows a partner serving a household."""
    parents = _parents()
    zone5 = _area("PRT-812045")
    also = _seed_literal("ALSO_ENROLLED")["PRG-2026-004"]
    places = {pid: place for pid, place, _m in _seed_literal("HOUSEHOLDS")["PRG-2026-001"]}
    assert any(places.get(pid) == zone5 for pid in also)
    assert _inside(zone5, "UG-WN-YUM-BDB", parents)


def test_every_unassigned_demo_household_fits_some_demo_programme():
    """The pool exists to be assigned. A household inside no programme's target
    area would sit in it for ever, and the demo would look broken."""
    parents = _parents()
    for progres_id, place, _members in _seed_literal("UNASSIGNED"):
        assert any(_inside(place, t, parents)
                   for spec in DEMO_PROGRAMMES for t in spec["targets"]), (
            f"{progres_id} at {place} is inside no demo programme's target area")


# ------------------------------- several programmes, never one benefit twice
# 8 Dec 2026: a household may be in several programmes, but never two of the
# same benefit type whose dates overlap (assignment/service.py benefit_clash).
def _programme(code):
    return next(p for p in DEMO_PROGRAMMES if p["code"] == code)


def _enrolments():
    """head ProGres ID -> the programmes the seed puts it in."""
    out = {}
    for code, rows in _seed_literal("HOUSEHOLDS").items():
        for head, _place, _members in rows:
            out.setdefault(head, []).append(code)
    for code, heads in _seed_literal("ALSO_ENROLLED").items():
        for head in heads:
            out.setdefault(head, []).append(code)
    return out


def _overlap(a, b):
    return a["start"] <= b["end"] and b["start"] <= a["end"]


def test_the_seed_never_gives_a_household_the_same_benefit_twice():
    for head, codes in _enrolments().items():
        for i, first in enumerate(codes):
            for second in codes[i + 1:]:
                a, b = _programme(first), _programme(second)
                assert not (a["benefit_type"] == b["benefit_type"] and _overlap(a, b)), (
                    f"{head} would get {a['benefit_type']} under {first} and {second}")


def test_the_demo_has_households_in_several_programmes():
    assert any(len(codes) >= 2 for codes in _enrolments().values())


def test_the_demo_has_a_programme_that_would_give_the_same_benefit_twice():
    """So the refusal can be shown live: an empty programme of PRG-2026-001's
    benefit type, whose dates overlap it, and which covers its households."""
    first = _programme("PRG-2026-001")
    parents = _parents()
    rivals = [p for p in DEMO_PROGRAMMES if p["code"] != first["code"]
              and p["benefit_type"] == first["benefit_type"] and _overlap(p, first)]
    assert rivals
    head, place, _ = _seed_literal("HOUSEHOLDS")["PRG-2026-001"][0]
    assert any(_inside(place, t, parents) for p in rivals for t in p["targets"]), head


def test_households_also_enrolled_pass_that_programmes_rule():
    """School support takes households with a child; the elderly pension,
    households with a member aged 60+. The seed must not contradict itself."""
    people = {head: members for rows in _seed_literal("HOUSEHOLDS").values()
              for head, _place, members in rows}
    places = {head: place for rows in _seed_literal("HOUSEHOLDS").values()
              for head, place, _m in rows}
    parents = _parents()
    for code, heads in _seed_literal("ALSO_ENROLLED").items():
        spec = _programme(code)
        for head in heads:
            ages = [int(p.split(":")[2]) for p in people[head].split("|")]
            counts = {"number_of_children": sum(a < 18 for a in ages),
                      "number_of_elderly_members": sum(a >= 60 for a in ages)}
            for field, op, value, _note in spec.get("rules", []):
                assert op == ">=" and counts[field] >= value, (head, code, field)
            assert any(_inside(places[head], t, parents) for t in spec["targets"])


def test_demo_rule_fields_are_ones_pbms_offers():
    pbms = (ROOT.parent.parent / "rpcms-pbms" / "odoo" / "g2p_refugee_programme"
            / "models" / "rpcms_db.py")
    if not pbms.exists():
        pytest.skip("PBMS addon not mounted here")
    offered = set(re.findall(r'\("(\w+)", "[^"]+"\)', pbms.read_text().split(
        "RULE_FIELDS = [", 1)[1].split("]", 1)[0]))
    for spec in DEMO_PROGRAMMES:
        for field, *_ in spec.get("rules", []):
            assert field in offered, (spec["code"], field)


def test_reset_removes_the_locked_programme_rule_as_rpcms(monkeypatch):
    """Since 18 Dec 2026 PBMS refuses to delete a refugee programme's rule 1
    (the households assigned to it) unless RPCMS itself does it, with the
    context flag rpcms_internal. The reset deletes the rules before the
    programme, so it must pass that flag, or it stops half-way."""
    reset = _reset_module()
    calls = []

    def fake_odoo(model, method, *args, **kw):
        calls.append((model, method, kw))
        if method == "search_read":
            return [{"id": 7, "beneficiary_list_id": "L-7"}]
        return [7] if method == "search" else True

    monkeypatch.setattr(reset, "odoo", fake_odoo)
    reset.wipe_pbms([1])
    unlinks = [kw for model, method, kw in calls
               if model == "g2p.eligibility.rule.definition" and method == "unlink"]
    assert unlinks, "the reset no longer deletes the eligibility rules"
    assert all(kw.get("context", {}).get("rpcms_internal") for kw in unlinks)


def _seed_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "demo_seed", ROOT.parent / "scripts" / "demo_seed.py")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except ImportError as exc:                      # some imports only in the image
        pytest.skip(f"demo_seed needs {exc.name}")
    return module


def test_seed_states_rules_as_an_officer_does(monkeypatch):
    """Since 18 Dec 2026 an eligibility rule is a household field, a comparison
    and a number; PBMS writes the domain and the rule's plain name from them.
    The seed creates its rules that way, so the demo shows what an officer
    would type, named "Number of children (under 18) at least 1"."""
    seed = _seed_module()
    calls = []

    def fake_odoo(model, method, *args, **kw):
        calls.append((model, method, args))
        return [] if method == "search" else 1

    monkeypatch.setattr(seed, "odoo", fake_odoo)
    monkeypatch.setattr(seed, "say", lambda *a, **k: None)
    seed.seed_eligibility_rules(9, "PRG-T", [("number_of_children", ">=", 1, "Has a child")])
    created = [args[0] for model, method, args in calls
               if model == "g2p.eligibility.rule.definition" and method == "create"]
    assert created == [{
        "program_id": 9, "mnemonic": "PRG-T-R2", "rule_number": 2,
        "target_registry": "refugee_household", "set_operator": "INTERSECT",
        "rpcms_field": "number_of_children", "rpcms_operator": ">=", "rpcms_value": 1}]
