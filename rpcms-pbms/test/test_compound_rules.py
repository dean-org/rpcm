"""Three or more eligibility rules must chain.

Upstream pbms-connectors built `stmt.intersect(part)` on a CompoundSelect after
the first set operator, which SQLAlchemy does not support, so any programme
with 3+ rules failed in the celery worker. See _transport._selectable.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "extensions/registry-adapters/src"))

sqlalchemy = pytest.importorskip("sqlalchemy")
from sqlalchemy import Column, Integer, String  # noqa: E402
from sqlalchemy.dialects import postgresql  # noqa: E402
from sqlalchemy.orm import declarative_base  # noqa: E402

transport = pytest.importorskip("openg2p_bg_task_registry_adapters.computations._transport")

Base = declarative_base()


class Row(Base):
    __tablename__ = "t"
    internal_record_id = Column(String, primary_key=True)
    household_size = Column(Integer)
    number_of_children = Column(Integer)
    programme_code = Column(String)


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_rules_chain_for_any_count(n):
    rules = [("[('programme_code', '=', 'P')]", "NONE"),
             ("[('household_size', '>', 4)]", "INTERSECT"),
             ("[('number_of_children', '>=', 4)]", "INTERSECT"),
             ("[('household_size', '>', 9)]", "UNION")][:n]
    stmt = transport._combine_db(Row, rules, allowed=None)
    sql = str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert sql.count("SELECT") >= n
    if n >= 3:
        assert "INTERSECT" in sql
