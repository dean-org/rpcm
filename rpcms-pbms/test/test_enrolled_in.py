"""A household may be enrolled in several programmes (8 Dec 2026).

Each refugee programme's scope rule is [('enrolled_in', '=', <code>)]. There is
no such column: the adapter model turns it into an EXISTS on the registry's
enrolment table, through the stock domain compiler. These check the SQL it
produces, without a database.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "extensions/registry-adapters/src"))

pytest.importorskip("sqlalchemy")
pytest.importorskip("openg2p_pbms_models")
from sqlalchemy import select  # noqa: E402
from sqlalchemy.dialects import postgresql  # noqa: E402

from openg2p_bg_task_registry_adapters.computations import _transport  # noqa: E402
from openg2p_bg_task_registry_adapters.domain import sqlalchemy_clause  # noqa: E402
from openg2p_bg_task_registry_adapters.models import (  # noqa: E402
    G2PRegisterRefugeeHousehold as H,
)


def _sql(statement):
    return str(statement.compile(dialect=postgresql.dialect(),
                                 compile_kwargs={"literal_binds": True}))


def _where(domain):
    return _sql(select(H.internal_record_id).where(sqlalchemy_clause(domain, H, None)))


def test_enrolled_in_is_an_active_enrolment_of_that_household():
    sql = _where("[('enrolled_in', '=', 'PRG-2026-001')]")
    assert "EXISTS" in sql and "g2p_rpcms_programme_enrolments" in sql
    assert ("g2p_rpcms_programme_enrolments.internal_record_id = "
            "g2p_register_refugee_households.internal_record_id") in sql
    assert "status = 'ACTIVE'" in sql
    assert "IN ('PRG-2026-001')" in sql
    assert "programme_code =" not in sql.split("EXISTS")[0]   # not the old column


def test_not_and_in_work_too():
    assert "NOT (EXISTS" in _where("['!', ('enrolled_in', '=', 'X')]")
    assert "IN ('A', 'B')" in _where("[('enrolled_in', 'in', ['A', 'B'])]")
    assert "NOT (EXISTS" in _where("[('enrolled_in', '!=', 'X')]")


def test_a_programme_scope_intersects_with_its_rules():
    rules = [("[('enrolled_in', '=', 'PRG-2026-004')]", "NONE"),
             ("[('number_of_elderly_members', '>=', 1)]", "INTERSECT")]
    sql = _sql(_transport._combine_db(H, rules, allowed=None))
    assert "INTERSECT" in sql and "number_of_elderly_members >= 1" in sql
    assert "g2p_rpcms_programme_enrolments" in sql


def test_the_scope_rule_and_the_migration_agree():
    """program.py writes enrolled_in; the 17.0.1.0.3 migration rewrites the old
    programme_code rules to it. Both must name the same field."""
    root = Path(__file__).resolve().parents[1] / "odoo/g2p_refugee_programme"
    program = (root / "models/program.py").read_text()
    assert 'domain_for("enrolled_in", "=", code)' in program
    assert 'domain_for("programme_code"' not in program
    migration = (root / "migrations/17.0.1.0.3/post-migrate.py").read_text()
    assert "'''enrolled_in'''" in migration
