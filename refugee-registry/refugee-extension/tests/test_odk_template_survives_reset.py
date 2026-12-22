"""The ODK mapping template must survive `reset-demo` (21 Dec 2026).

The registry turns each ODK survey into a change request with a template it
keeps as an uploaded document: a row in g2p_registry_documents, pointed at by
incoming_templates. reset-demo emptied g2p_registry_documents (household
documents live there too) but kept incoming_templates, so the setting pointed
at nothing and every ODK survey failed with "Template document not found".
`./run.sh odk` did not repair it: it only checked that the setting existed.

The SQL is run against SQLite here, so these tests check what it does, not
how it is spelled.
"""

import importlib.util
import sqlite3
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
SEED = Path(__file__).resolve().parents[2] / "seed" / "odk_pmt.sql"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except ImportError as exc:                      # asyncpg only in the image
        pytest.skip(f"{name} needs {exc.name}")
    return module


def _db():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table data_models (data_model_id text, data_model_mnemonic text);
        create table g2p_register_definitions (register_id text, register_mnemonic text);
        create table incoming_templates (data_model_id text, register_id text,
                                         template_document_id text);
        create table outgoing_templates (data_model_id text, register_id text,
                                         template_document_id text);
        create table g2p_registry_documents (document_id text);
        insert into data_models values ('dm', 'ODK_PMT_UPDATE');
        insert into g2p_register_definitions values ('reg', 'RefugeeHousehold');
        insert into incoming_templates values ('dm', 'reg', 'odk-template');
        insert into outgoing_templates values ('dm', 'reg', 'outgoing-template');
        insert into g2p_registry_documents values
            ('odk-template'), ('outgoing-template'), ('household-photo'), ('consent-form');
    """)
    return db


def _documents(db):
    return sorted(r[0] for r in db.execute("select document_id from g2p_registry_documents"))


def test_reset_keeps_the_documents_the_templates_point_to():
    reset = _load("reset_demo")
    db = _db()
    db.execute(reset.delete_sql("g2p_registry_documents"))
    assert _documents(db) == ["odk-template", "outgoing-template"]


def test_reset_counts_only_the_documents_it_removes():
    """The dry run and the closing sweep must not report the kept templates
    as left behind."""
    reset = _load("reset_demo")
    db = _db()
    assert db.execute(reset.count_sql("g2p_registry_documents")).fetchone()[0] == 2
    db.execute(reset.delete_sql("g2p_registry_documents"))
    assert db.execute(reset.count_sql("g2p_registry_documents")).fetchone()[0] == 0


def test_reset_still_empties_every_other_table_whole():
    reset = _load("reset_demo")
    assert reset.delete_sql("g2p_register_change_requests") == \
        'delete from "g2p_register_change_requests"'
    assert reset.count_sql("g2p_register_change_requests") == \
        'select count(*) from "g2p_register_change_requests"'


def test_setup_odk_sees_a_template_whose_document_was_removed_as_missing():
    setup = _load("setup_odk")
    db = _db()
    db.execute("delete from g2p_registry_documents where document_id = 'odk-template'")
    assert db.execute(setup.TEMPLATE_QUERY).fetchall() == []


def test_setup_odk_keeps_a_template_whose_document_is_there():
    setup = _load("setup_odk")
    db = _db()
    assert db.execute(setup.TEMPLATE_QUERY).fetchall() == [("odk-template",)]


def test_seed_points_an_existing_template_setting_at_the_new_upload():
    """After a re-upload the setting row already exists; DO NOTHING would
    leave it pointing at the removed document."""
    sql = SEED.read_text()
    start = sql.index("INSERT INTO incoming_templates")
    statement = sql[start:sql.index(";", start)]
    assert "DO UPDATE SET template_document_id = EXCLUDED.template_document_id" in statement
    assert "WHERE :'template_document_id' <> ''" in statement
