#!/usr/bin/env python3
"""Remove the RPCMS demo data, so the demo can be run again from nothing.

    ./run.sh reset-demo            show what would be removed, change nothing
    ./run.sh reset-demo --yes      remove it
    ./run.sh reset-demo --orphans  remove ONLY the approval requests whose
                                   record no longer exists, and nothing else

REMOVED
  registry   every partner, household, member, ledger entry, referral, survey
             and renewal request, with their history and intake-form rows;
             every intake submission and change request; their documents,
             verifications and deduplication results; the AWE request log;
             every CSV import batch, with its staged households, members and
             remembered column mappings; the assignment trail (who was put
             with which partner and programme); the score, completion and export
             queues; the incoming/outgoing data-exchange rows. Household
             numbering starts again: the next household is HH-<year>-000001
  AWE        the approval requests those submissions raised (not the policies)
  PBMS       every refugee programme and everything under it - eligibility
             rules, enrolment and disbursement cycles, beneficiary lists,
             results, entitlements, benefit codes, approval stages - the
             partner agencies (PRT-*), and every AMP record (with its
             reference counter put back to where a fresh system starts).
             Programmes on other registers are left alone
  bg-task    the rows PBMS's worker wrote for those lists
  ODK        every survey submission in ODK Central, moved to Central's trash
             (run.sh runs that step on the host: `setup_odk.py submissions`,
             since this container cannot reach Central)

A full reset ends with a SWEEP: every table in the registry database that is
not on the KEPT list below is counted, and anything still holding rows is
printed as a warning. A reset that misses a table is then visible straight
away instead of surfacing as "old data" on a screen three demos later.

KEPT, so the system still works afterwards
  the registers and their forms (definitions, sections, schemas, tabs)
  the data-exchange templates and their files (the ODK survey mapping)
  the AWE approval policies
  Master Data: locations and the code lists
  Keycloak users, including admin / admin
  PBMS's copy of the locations

STALE APPROVAL TASKS
  Tasks on :3000 is the approval workflow's queue, not a view of the registry
  (the page calls /api/awe/my-tasks). Delete a submission straight from the
  database and its approval request stays behind, so the reviewer's queue shows
  tasks for records that are gone and clicking one fails. `--orphans` removes
  exactly those and leaves every live record untouched - worth running before a
  demo if the queue looks longer than it should.

After a reset:  ./run.sh demo-seed   to load the demo data again,
                or just start at step 1 and do everything by hand.
"""

import asyncio
import json
import os
import sys
import urllib.request

import asyncpg

ODOO = os.environ.get("PBMS_ODOO_URL", "http://refugee-pbms-odoo:8069").rstrip("/")
ODOO_DB, ODOO_USER, ODOO_PW = (os.environ.get("PBMS_ODOO_DB", "pbms"),
                               os.environ.get("PBMS_ODOO_USER", "admin"),
                               os.environ.get("PBMS_ODOO_PASSWORD", "admin"))
REGISTRY_DSN = os.environ.get(
    "RESET_REGISTRY_DSN", "postgresql://registry_user:functest123@postgres:5432/refugee_registry")
AWE_DSN = os.environ.get(
    "RESET_AWE_DSN", "postgresql://postgres:functest123@postgres:5432/awe")
BGTASK_DSN = os.environ.get(
    "RESET_BGTASK_DSN", "postgresql://pbms_user:pbmspass@refugee-pbms-postgres:5432/pbms_bgtask")

# The counter behind household IDs, HH-<year>-<number>
# (register_domain/services/household_ids.py, SEQUENCE). Named here, not
# imported: this script needs nothing but asyncpg.
HOUSEHOLD_SEQUENCE = "rpcms_household_number_seq"
HOUSEHOLD_TABLES = ("g2p_register_refugee_households", "g2p_intake_form_refugee_households")

# The seven RPCMS registers, in each of their three table shapes.
REGISTERS = ("ngo_partners", "refugee_households", "household_members",
             "assistance_ledger", "assistance_referrals",
             "self_reliance_surveys", "id_renewal_requests")
PREFIXES = ("g2p_register_", "g2p_register_history_", "g2p_intake_form_")

# RPCMS's own CSV import tables. These are NOT register tables, so they
# survived every reset before 24 Nov 2026 - which is why the import screen
# still listed batches uploaded days earlier on a "reset" system. The
# remembered column mappings go too: a mapping is something a previous demo
# taught the system, so a fresh system must not already know it.
RPCMS_IMPORT = (
    "g2p_rpcms_import_members",
    "g2p_rpcms_import_households",
    "g2p_rpcms_import_batches",
    "g2p_rpcms_import_mappings",
    # The assignment trail: who put which household with which partner. The
    # households themselves are gone with the register tables, so a trail
    # about them is noise at best and a demo full of yesterday's decisions at
    # worst.
    "g2p_rpcms_assignments",
    # Which programmes each household is in (8 Dec 2026). Same reasoning: the
    # households are gone, and an enrolment left behind would be picked up by
    # PBMS's `enrolled_in` scope if an internal id were ever reused.
    "g2p_rpcms_programme_enrolments",
    # Which rejected partner registration each correction draft corrects
    # (22 Dec 2026). Both submissions go with the intake tables.
    "g2p_rpcms_partner_corrections",
)

# Platform tables that hold RPCMS rows. Emptied whole: this registry serves
# only the refugee domain, so there is nothing else in them.
SHARED = (
    "g2p_intake_form_submissions",
    "g2p_register_change_request_payloads",
    "g2p_register_change_requests",
    "g2p_change_request_documents",
    "g2p_intake_section_documents",
    "g2p_register_section_documents",
    "g2p_register_document_history",
    "g2p_registry_documents",
    "g2p_register_verifications",
    "deduplication_change_request_results",
    "deduplication_register_results",
    "dedup_results_intake_forms_vs_intake_forms",
    "dedup_results_intake_forms_vs_register",
    "g2p_registrant_authentications",
    "g2p_functional_id_generation_queue",
    "g2p_register_export_data_queue",
    "g2p_completion_score_computation_queue",
    "g2p_score_compute_queue",
    "g2p_register_scores",
    "g2p_register_score_history",
    "g2p_register_section_completion_score",
    "import_file_process_log",
    "import_file_process_queue",
    "incoming_raw_data_payloads",
    "incoming_raw_data",
    "incoming_classified_data",
    "incoming_enriched_transformed_data",
    "outgoing_raw_data_payloads",
    "outgoing_transformed_data_payloads",
    "outgoing_raw_data",
    "subscription_activity_logs",
    "awe_req_events",
)

# Rows a reset KEEPS inside a table it otherwise empties: {table: condition}.
# g2p_registry_documents holds the households' uploads AND the data-exchange
# templates' files; the templates' settings (incoming_templates,
# outgoing_templates) are kept, so their files must be too. Until 21 Dec 2026
# the reset removed them and every ODK survey then failed with "Template
# document not found".
KEEP_ROWS = {
    "g2p_registry_documents":
        "document_id in (select template_document_id from incoming_templates "
        "union select template_document_id from outgoing_templates)",
}


def _removable(name):
    keep = KEEP_ROWS.get(name)
    return f" where not ({keep})" if keep else ""


def delete_sql(name):
    """Empty `name`, except the rows KEEP_ROWS keeps."""
    return f'delete from "{name}"' + _removable(name)


def count_sql(name):
    """How many rows of `name` a reset would remove."""
    return f'select count(*) from "{name}"' + _removable(name)


# The sweep's allow-list: the tables that are MEANT to still hold rows after a
# reset. Everything else in the registry database must come out empty.
#   definitions   the registers, their forms, sections, schemas and UI tabs
#   config        registry settings, data policies, VC / import / AWE config,
#                 authentication providers, themes, languages
#   data exchange the model and template definitions (not the data rows)
#   scoring       the score definitions (not the computed scores)
KEPT_TABLES = frozenset((
    "g2p_register_definitions", "g2p_register_sections", "g2p_register_schemas",
    "g2p_register_ui_tabs", "g2p_register_ui_tab_sections",
    "g2p_intake_form_definitions", "g2p_intake_form_ui_tabs",
    "g2p_intake_form_ui_tab_sections",
    "g2p_registry_configuration", "g2p_registry_data_policies",
    "g2p_registry_vc_configurations", "g2p_registry_import_file_configurations",
    "g2p_registry_awe_policy_configurations",
    "g2p_registrant_authentication_providers",
    "g2p_register_score_definitions", "g2p_register_score_contributing_attributes",
    "registry_languages", "registry_themes", "registry_theme_values",
    "data_models", "g2p_input_mechanisms",
    "incoming_templates", "incoming_model_key_paths",
    "incoming_model_semantic_patterns", "incoming_model_register_semantic_patterns",
    "outgoing_templates", "outgoing_topics",
    "alembic_version",
))
# AWE: the requests, never the policies (approval_policy / stage / approver_rule).
#
# ORDER MATTERS, and the foreign keys form a CYCLE:
#     approval_task.decision_id -> approval_decision
#     approval_decision.task_id -> approval_task
# so no delete order alone can work. approval_task.decision_id is nullable, so
# the cycle is broken by clearing it first (AWE_BREAK_CYCLE), and everything
# else then deletes child before parent:
#     webhook_delivery -> approval_event -> approval_request
#     approval_decision -> approval_request, approval_task
#     approval_task     -> approval_request, approval_stage
AWE_BREAK_CYCLE = 'update "approval_task" set decision_id = null where decision_id is not null'
AWE_TABLES = ("webhook_delivery", "approval_event", "approval_decision",
              "approval_task", "idempotency_key", "audit_action",
              "approval_request")

_uid = None


def odoo(model, method, *args, **kw):
    global _uid
    if _uid is None:
        _uid = rpc("common", "login", ODOO_DB, ODOO_USER, ODOO_PW)
    return rpc("object", "execute_kw", ODOO_DB, _uid, ODOO_PW, model, method, list(args), kw)


def rpc(service, method, *args):
    body = json.dumps({"jsonrpc": "2.0", "method": "call", "id": 1,
                       "params": {"service": service, "method": method, "args": list(args)}})
    req = urllib.request.Request(f"{ODOO}/jsonrpc", body.encode(),
                                 {"content-type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=300))
    if r.get("error"):
        data = r["error"].get("data") or {}
        raise SystemExit("PBMS refused: " + (data.get("message") or str(r["error"])))
    return r.get("result")


async def tables_with_rows(conn, names):
    """(table, rows) for the tables that exist, rows first."""
    out = []
    for name in names:
        exists = await conn.fetchval("select to_regclass($1)", f"public.{name}")
        if exists:
            out.append((name, await conn.fetchval(count_sql(name))))
    return out


def registry_tables():
    return [p + r for r in REGISTERS for p in PREFIXES]


def registry_data_tables():
    """Every registry table a reset empties, in a safe delete order.

    The registry database declares no foreign keys, so order is for reading,
    not for correctness: register rows, then the platform tables around them,
    then RPCMS's import staging.
    """
    return registry_tables() + list(SHARED) + list(RPCMS_IMPORT)


async def leftovers(conn):
    """(table, rows) for every table outside KEPT_TABLES that still has rows.

    Read from information_schema, not from a list, so a table added by a
    platform upgrade or by a new RPCMS feature is swept in automatically.
    """
    names = [r["table_name"] for r in await conn.fetch(
        "select table_name from information_schema.tables "
        "where table_schema = 'public' and table_type = 'BASE TABLE' "
        "order by table_name")]
    out = []
    for name in names:
        if name in KEPT_TABLES:
            continue
        rows = await conn.fetchval(count_sql(name))
        if rows:
            out.append((name, rows))
    return out


async def sweep():
    """Report anything the reset left behind. Changes nothing."""
    conn = await asyncpg.connect(REGISTRY_DSN, timeout=10)
    try:
        left = await leftovers(conn)
    finally:
        await conn.close()
    if not left:
        print("  sweep: the registry database is clean - every table outside the "
              "KEPT list is empty")
        return
    print("\n  ** SWEEP FOUND LEFTOVERS ** these tables still hold rows:")
    for name, rows in left:
        print(f"    {rows:>6}  {name}")
    print("  Either add them to this script's wipe list, or to KEPT_TABLES if "
          "they are meant to stay.")


async def orphan_requests():
    """Approval requests whose submission or change request no longer exists."""
    reg = await asyncpg.connect(REGISTRY_DSN, timeout=10)
    try:
        live = {str(r["id"]) for r in await reg.fetch(
            "select submission_id::text as id from g2p_intake_form_submissions "
            "union all select change_request_id::text from g2p_register_change_requests")}
    finally:
        await reg.close()
    awe = await asyncpg.connect(AWE_DSN, timeout=10)
    try:
        rows = await awe.fetch(
            "select id, artifact_type, artifact_id, status from approval_request")
    finally:
        await awe.close()
    return [dict(r) for r in rows if str(r["artifact_id"]) not in live]


async def wipe_orphans(orphans):
    """Remove these requests and everything hanging off them.

    Same foreign-key cycle as the full wipe, so the link is broken first.
    webhook_delivery hangs off the EVENT, not the request.
    """
    ids = [str(o["id"]) for o in orphans]
    awe = await asyncpg.connect(AWE_DSN, timeout=10)
    try:
        total = 0
        await awe.execute(
            'update "approval_task" set decision_id = null '
            "where request_id::text = any($1::text[])", ids)
        steps = (
            ('delete from "webhook_delivery" where event_id::text in '
             '(select id::text from "approval_event" '
             ' where request_id::text = any($1::text[]))'),
            'delete from "approval_event" where request_id::text = any($1::text[])',
            'delete from "approval_decision" where request_id::text = any($1::text[])',
            'delete from "approval_task" where request_id::text = any($1::text[])',
            'delete from "approval_request" where id::text = any($1::text[])',
        )
        for sql in steps:
            status = await awe.execute(sql, ids)
            total += int(status.rsplit(" ", 1)[-1] or 0)
        print(f"  approval workflow: {total} row(s) removed for "
              f"{len(ids)} request(s) with no record")
    finally:
        await awe.close()


async def plan():
    """What is there now, per system."""
    reg = await asyncpg.connect(REGISTRY_DSN, timeout=10)
    try:
        registry = await tables_with_rows(reg, registry_data_tables())
        next_number = await next_household_number(reg)
    finally:
        await reg.close()

    awe = await asyncpg.connect(AWE_DSN, timeout=10)
    try:
        awe_rows = await tables_with_rows(awe, AWE_TABLES)
    finally:
        await awe.close()

    programmes = odoo("g2p.program.definition", "search_read",
                      [["target_registry", "=", "refugee_household"]],
                      fields=["program_mnemonic", "program_status"])
    ids = [p["id"] for p in programmes]
    pbms = {
        "programmes": [f"{p['program_mnemonic']} ({p['program_status'].lower()})"
                       for p in programmes],
        "enrolment cycles": odoo("g2p.enrollment.cycle", "search_count", [["program_id", "in", ids]]),
        "disbursement cycles": odoo("g2p.disbursement.cycle", "search_count", [["program_id", "in", ids]]),
        "beneficiary lists": odoo("g2p.beneficiary.list", "search_count", [["program_id", "in", ids]]),
        "eligibility results": odoo("g2p.refugee.eligibility.result", "search_count", [["program_id", "in", ids]]),
        "entitlements": odoo("g2p.refugee.entitlement", "search_count", [["program_id", "in", ids]]),
        "partner agencies": odoo("g2p.agency", "search_count", [["agency_mnemonic", "like", "PRT-"]]),
        "AMP records": odoo("g2p.amp.record", "search_count", []),
    }
    return registry, awe_rows, pbms, ids, next_number


async def wipe_sql(dsn, tables, label, before=None):
    conn = await asyncpg.connect(dsn, timeout=10)
    try:
        total = 0
        if before:
            await conn.execute(before)
        for name in tables:
            if not await conn.fetchval("select to_regclass($1)", f"public.{name}"):
                continue
            status = await conn.execute(delete_sql(name))
            total += int(status.rsplit(" ", 1)[-1] or 0)
        print(f"  {label}: {total} row(s) removed")
    finally:
        await conn.close()


async def next_household_number(conn):
    """The number the next household would get, or None (no sequence yet)."""
    if not await conn.fetchval("select to_regclass($1)", f"public.{HOUSEHOLD_SEQUENCE}"):
        return None
    last, called = await conn.fetchrow(
        f"select last_value, is_called from {HOUSEHOLD_SEQUENCE}")
    return last + 1 if called else last


async def highest_household_number(conn):
    """The highest HH-<year>-<number> still on a household (0 if none)."""
    high = 0
    for name in HOUSEHOLD_TABLES:
        if await conn.fetchval("select to_regclass($1)", f"public.{name}"):
            n = await conn.fetchval(
                f"select max(substring(functional_record_id from '^HH-[0-9]{{4}}-([0-9]+)$')::bigint) "
                f'from "{name}"')
            high = max(high, n or 0)
    return high


async def reset_household_numbers():
    """Start household IDs again from HH-<year>-000001.

    A reset removes every household, so the counter goes back to the start, as
    PBMS's AMP counter does. Never below a number still in use: if a household
    survived, numbering continues after the highest one (IDs stay unique).
    """
    conn = await asyncpg.connect(REGISTRY_DSN, timeout=10)
    try:
        if await next_household_number(conn) is None:
            return
        high = await highest_household_number(conn)
        if high:
            await conn.execute("select setval($1::text::regclass, $2::bigint, true)", HOUSEHOLD_SEQUENCE, high)
        else:
            await conn.execute("select setval($1::text::regclass, 1, false)", HOUSEHOLD_SEQUENCE)
        print(f"  household numbering: the next household is "
              f"HH-<year>-{high + 1:06d}")
    finally:
        await conn.close()


def wipe_pbms(programme_ids):
    """Unlink in dependency order; Odoo refuses out-of-order deletes."""
    lists = odoo("g2p.beneficiary.list", "search_read", [["program_id", "in", programme_ids]],
                 fields=["beneficiary_list_id"]) if programme_ids else []
    order = [
        ("g2p.refugee.entitlement", [["program_id", "in", programme_ids]]),
        ("g2p.refugee.eligibility.result", [["program_id", "in", programme_ids]]),
        ("g2p.refugee.eligibility.rule", [["program_id", "in", programme_ids]]),
        ("g2p.agency.program.benefit.codes", [["program_id", "in", programme_ids]]),
        ("g2p.beneficiary.list", [["program_id", "in", programme_ids]]),
        ("g2p.disbursement.cycle", [["program_id", "in", programme_ids]]),
        ("g2p.enrollment.cycle", [["program_id", "in", programme_ids]]),
        ("g2p.eligibility.rule.definition", [["program_id", "in", programme_ids]]),
        ("g2p.entitlement.rule.definition", [["program_id", "in", programme_ids]]),
        ("g2p.program.benefit.codes", [["program_id", "in", programme_ids]]),
        ("g2p.workflow.stage.definition", [["program_id", "in", programme_ids]]),
    ]
    removed = 0
    for model, domain in order:
        if not programme_ids:
            break
        ids = odoo(model, "search", domain)
        if ids:
            # Rule 1 of a refugee programme is locked against officers (18 Dec
            # 2026); a reset removes it as RPCMS itself does.
            ctx = {"context": {"rpcms_internal": True}} \
                if model == "g2p.eligibility.rule.definition" else {}
            odoo(model, "unlink", ids, **ctx)
            removed += len(ids)
    if programme_ids:
        odoo("g2p.program.definition", "unlink", programme_ids)
        removed += len(programme_ids)
    # AMP records only after the programmes: one funding a programme refuses to
    # be deleted, which is the point of the link.
    for model, domain in (("g2p.benefit.codes", [["benefit_mnemonic", "like", "-BEN"]]),
                          ("g2p.agency", [["agency_mnemonic", "like", "PRT-"]]),
                          ("g2p.amp.record", [])):
        ids = odoo(model, "search", domain)
        if ids:
            odoo(model, "unlink", ids)
            removed += len(ids)
    # A fresh system issues the references a fresh system is meant to issue.
    # Without this the counter keeps climbing across resets and the demo's
    # first AMP record no longer matches the deck.
    seq = odoo("ir.sequence", "search", [["code", "=", "g2p.amp.record"]])
    if seq:
        odoo("ir.sequence", "write", seq, {"number_next_actual": 731})
    print(f"  PBMS: {removed} record(s) removed")
    return [x["beneficiary_list_id"] for x in lists]


async def wipe_bgtask(list_ids):
    conn = await asyncpg.connect(BGTASK_DSN, timeout=10)
    try:
        total = 0
        for name in ("beneficiary_list_details", "beneficiary_list_summary_household",
                     "beneficiary_list_summary_farmer", "beneficiary_list_summary_disability",
                     "beneficiary_list_summary"):
            if not await conn.fetchval("select to_regclass($1)", f"public.{name}"):
                continue
            status = await conn.execute(
                f'delete from "{name}" where beneficiary_list_id = any($1::text[])', list_ids)
            total += int(status.rsplit(" ", 1)[-1] or 0)
        print(f"  PBMS background tasks: {total} row(s) removed")
    finally:
        await conn.close()


KNOWN_FLAGS = {"--yes", "--orphans"}
# A typo must never fall through to the destructive default: `--orphan`
# (singular) once ran a FULL reset instead of the targeted one it asked for.
ALIASES = {"--orphan": "--orphans", "--orphaned": "--orphans",
           "-y": "--yes", "--force": "--yes"}


def parse_flags(argv):
    flags = set()
    for raw in argv:
        flag = ALIASES.get(raw, raw)
        if flag not in KNOWN_FLAGS:
            sys.exit(
                f"\nreset-demo: I do not know the option '{raw}', so I have changed "
                f"nothing.\n\n"
                f"  ./run.sh reset-demo                     what a full reset would remove\n"
                f"  ./run.sh reset-demo --yes               remove the demo data\n"
                f"  ./run.sh reset-demo --orphans           what stale approval tasks exist\n"
                f"  ./run.sh reset-demo --orphans --yes     remove only those\n")
        flags.add(flag)
    return flags


async def main():
    flags = parse_flags(sys.argv[1:])
    go = "--yes" in flags
    if "--orphans" in flags:
        orphans = await orphan_requests()
        if not orphans:
            print("\nNo stale approval tasks: every request still has its record.\n")
            return
        print(f"\n{len(orphans)} approval request(s) whose record no longer exists:")
        for o in orphans:
            print(f"  {o['status']:<10} {o['artifact_type']:<24} {o['artifact_id']}")
        print("\nEverything else - registers, programmes, live submissions - is untouched.")
        if not go:
            print("\nThis was a DRY RUN - nothing was changed.")
            print("To remove them:  ./run.sh reset-demo --orphans --yes\n")
            return
        print("\nRemoving:")
        await wipe_orphans(orphans)
        print("\nDone. The Tasks queue now shows only live work.\n")
        return


    registry, awe_rows, pbms, programme_ids, next_number = await plan()

    print("\nRegistry (refugee_registry)")
    with_rows = [(t, n) for t, n in registry if n]
    print("  nothing to remove" if not with_rows else
          "\n".join(f"  {n:>6}  {t}" for t, n in sorted(with_rows, key=lambda x: -x[1])))
    if next_number and next_number > 1:
        print(f"  household numbering: next would be HH-<year>-{next_number:06d}; "
              "starts again at HH-<year>-000001")
    print("\nApproval workflow (awe)")
    with_rows = [(t, n) for t, n in awe_rows if n]
    print("  nothing to remove" if not with_rows else
          "\n".join(f"  {n:>6}  {t}" for t, n in with_rows))
    print("\nPBMS")
    print(f"  programmes: {', '.join(pbms.pop('programmes')) or 'none'}")
    for k, v in pbms.items():
        print(f"  {v:>6}  {k}")

    print("\nKEPT: the registers and their forms, the approval policies, Master Data "
          "(locations and code lists), Keycloak logins, PBMS's copy of the locations, "
          "the ODK survey mapping.")

    if not go:
        print("\nThis was a DRY RUN - nothing was changed.")
        print("To remove all of the above:  ./run.sh reset-demo --yes\n")
        return

    print("\nRemoving:")
    list_ids = wipe_pbms(programme_ids)
    await wipe_bgtask(list_ids)
    await wipe_sql(REGISTRY_DSN, registry_data_tables(), "registry")
    await reset_household_numbers()
    await wipe_sql(AWE_DSN, AWE_TABLES, "approval workflow", before=AWE_BREAK_CYCLE)
    odoo("g2p.program.definition", "rpcms_publish_to_master_data")
    print("  Master Data: programme and partner lists rebuilt (now empty)")
    await sweep()
    print("\nDone. Load the demo data with  ./run.sh demo-seed , or start at step 1.\n")


if __name__ == "__main__":
    asyncio.run(main())
