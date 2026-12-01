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
    assert len(free) >= 10, "keep spare IDs for registering households live"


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
    assert programme["partners"], (
        f"{programme['code']} has no partner, so nothing can be registered under it")


def test_each_demo_programme_has_its_own_donor():
    """One AMP record funds one programme. Two programmes seeded with the same
    donor would still get a record each, but a demo that reads as though one
    commitment paid for both teaches the wrong model."""
    donors = [p["donor"] for p in DEMO_PROGRAMMES]
    assert len(set(donors)) == len(donors), f"two demo programmes share a donor: {donors}"


def test_one_demo_programme_is_served_by_two_partners():
    """The assignment screens exist to split a pool of households between
    partners. A demo in which every programme had exactly one would never show
    that, so one of them deliberately has two."""
    assert any(len(p["partners"]) > 1 for p in DEMO_PROGRAMMES)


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


# ------------------------------------- partners work inside their own area
# 25 Nov 2026: a partner may only be given households inside its operating area
# (assignment/service.py `_partner_area`). The seed had West Nile Relief
# Partners registered for Adjumani while serving Bidibidi households in Yumbe -
# data the rule itself refuses. These keep the demo inside the rule.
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


def _inside(code, area, parents):
    while code:
        if code == area:
            return True
        code = parents.get(code)
    return False


def _area(ref):
    return next(p["_demo_profile"]["operating_area_code"] for p in PARTNERS
                if p.get("partner_ref") == ref)


def test_every_seeded_household_is_inside_its_partners_area():
    parents = _parents()
    households = _seed_literal("HOUSEHOLDS")
    for spec in DEMO_PROGRAMMES:
        partner = spec["partners"][0]            # the partner that registers them
        for progres_id, place, _members in households.get(spec["code"], []):
            assert _inside(place, _area(partner), parents), (
                f"{progres_id} at {place} is outside {partner}'s operating area "
                f"{_area(partner)} - assignment would refuse it")


def test_every_unassigned_demo_household_can_go_to_some_ready_partner():
    """The pool exists to be split between partners. A household no ready
    partner may take would sit in it for ever, and the demo would look broken."""
    parents = _parents()
    ready = [p["partner_ref"] for p in PARTNERS if p.get("_demo_seed") == "READY"]
    for progres_id, place, _members in _seed_literal("UNASSIGNED"):
        assert any(_inside(place, _area(ref), parents) for ref in ready), (
            f"{progres_id} at {place} is inside no ready partner's area {ready}")
