"""The platform resolves our classes BY NAME. These assert the contract.

The registry core does, for each register mnemonic:

    importlib.import_module("openg2p_registry_extensions.register_domain.models")
    getattr(module, f"G2PRegister{mnemonic}")
    getattr(module, f"G2PRegisterHistory{mnemonic}")
    getattr(module, f"G2PIntakeForm{mnemonic}")

    importlib.import_module("openg2p_registry_extensions.register_domain.schemas")
    getattr(module, f"G2PRegisterSchema{mnemonic}")
    ...

A missing module or a misspelled class is NOT a startup error. It surfaces only
when a user saves an intake form, as `SYS-ERR-001 UNEXPECTED_ERROR`, with the
real cause buried in the server log. That is how
`No module named '...register_domain.schemas'` went unnoticed: the registers
listed fine, the forms rendered, and only submission failed.

These tests read the mnemonics straight out of the seed SQL, so adding a
register without its classes fails here instead of in front of a user.
"""

import pathlib
import re
import sys

import pytest

SRC = pathlib.Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))

PKG = "openg2p_registry_refugee_extension"
DEFS = (SRC / PKG / "meta_data" / "register-metadata" /
        "g2p_register_definitions.sql")


def mnemonics() -> list[str]:
    """The register mnemonics implemented by the RPCMS domain extension."""
    sql = DEFS.read_text()
    # rows look like: ('<uuid>','Mnemonic','Subject','Description',...
    rows = re.split(r"^\('[0-9a-f-]{36}','([A-Za-z]+)'", sql, flags=re.M)
    found = [mnemonic for mnemonic, row in zip(rows[1::2], rows[2::2])
             if ",'CORE_TABLE'," not in row]
    assert found, "no register mnemonics found in g2p_register_definitions.sql"
    return found


def test_the_seed_declares_the_registers_we_expect():
    assert set(mnemonics()) == {
        "RefugeeHousehold", "NGOPartner", "SelfRelianceSurvey", "IdRenewalRequest",
        "HouseholdMember",
    }
    assert "'FALSE','CORE_TABLE'" in DEFS.read_text()


RETIRED = ("AssistanceLedger", "AssistanceReferral")


def test_the_ledger_is_retired_from_the_screens():
    """Retired 17 Dec 2026: one partner serves a zone, and PBMS checks one
    share per person per cycle itself. The ORM models and tables stay (dormant,
    see test_registers.py); the registers leave the screens and the duplicate
    pre-check service is gone."""
    import importlib.util

    sql = DEFS.read_text()
    for mnemonic in RETIRED:
        assert not re.search(rf"^\('[0-9a-f-]{{36}}','{mnemonic}'", sql, flags=re.M), mnemonic
    assert ("DELETE FROM g2p_register_definitions WHERE register_mnemonic IN "
            "('AssistanceReferral', 'AssistanceLedger');") in sql
    assert importlib.util.find_spec(
        f"{PKG}.register_domain.services.duplicate_check") is None


@pytest.mark.parametrize("mnemonic", mnemonics())
@pytest.mark.parametrize("prefix", ["G2PRegister", "G2PRegisterHistory", "G2PIntakeForm"])
def test_model_class_resolves(mnemonic, prefix):
    """What the core does to find our SQLAlchemy models."""
    import importlib

    module = importlib.import_module(f"{PKG}.register_domain.models")
    name = f"{prefix}{mnemonic}"
    assert getattr(module, name, None) is not None, (
        f"{name} is missing from register_domain.models; the platform resolves "
        f"it by name and will fail at submission time, not at startup"
    )


@pytest.mark.parametrize("mnemonic", mnemonics())
@pytest.mark.parametrize(
    "prefix", ["G2PRegisterSchema", "G2PRegisterHistorySchema", "G2PIntakeFormSchema"]
)
def test_schema_class_resolves(mnemonic, prefix):
    """What the core does to find our Pydantic schemas.

    This is the test that would have caught SYS-ERR-001.
    """
    import importlib

    module = importlib.import_module(f"{PKG}.register_domain.schemas")
    name = f"{prefix}{mnemonic}"
    assert getattr(module, name, None) is not None, (
        f"{name} is missing from register_domain.schemas; saving an intake form "
        f"for {mnemonic} will fail with SYS-ERR-001"
    )


def test_schemas_module_is_importable_at_all():
    """The specific failure seen: the directory existed but was not a package
    with any content, so the import raised ModuleNotFoundError."""
    import importlib

    mod = importlib.import_module(f"{PKG}.register_domain.schemas")
    assert getattr(mod, "__all__", None), "schemas/__init__.py exports nothing"


def test_every_schema_field_exists_on_its_model():
    """A schema field with no column silently drops data on save."""
    import importlib

    models = importlib.import_module(f"{PKG}.register_domain.models")
    schemas = importlib.import_module(f"{PKG}.register_domain.schemas")
    problems = []
    for m in mnemonics():
        model = getattr(models, f"G2PRegister{m}")
        schema = getattr(schemas, f"G2PRegisterSchema{m}")
        columns = set(model.__table__.c.keys())
        for field in getattr(schema, "model_fields", {}):
            if field not in columns:
                problems.append(f"{m}.{field}")
    assert not problems, f"schema fields with no matching column: {problems}"


def test_no_register_asks_the_external_id_generator():
    """The id-generator service has only `individual` and `household` id types
    configured and answers 404/IDG-003 for ours, which leaves every approved
    record with a TEMP-<uuid> reference. This registry assigns its own
    functional IDs, so the flag must stay FALSE."""
    sql = DEFS.read_text()
    assert "'TRUE','REGISTER'" not in sql and "'TRUE','TABLE'" not in sql, (
        "a register has functional_id_generation_required=TRUE; approved "
        "records will be stuck with TEMP- references"
    )


def test_approval_policies_exist_for_both_intake_forms():
    """A finalised submission with no policy mapping never leaves PENDING."""
    awe = SRC / PKG / "awe_meta_data" / "10_approval_policy.sql"
    mapping = (SRC / PKG / "meta_data" / "awe-integration" /
               "g2p_registry_awe_policy_configurations.sql")
    assert awe.is_file(), "no approval policies are seeded"
    assert mapping.is_file(), "no register -> policy mapping is seeded"
    for key in ("registry.intake_form.refugeehousehold",
                "registry.intake_form.ngopartner"):
        assert key in awe.read_text(), f"{key} policy missing"
        assert key in mapping.read_text(), f"{key} not mapped to a register"
