#!/usr/bin/env python3
"""RPCMS bulk household import, from the command line.

    ./run.sh import template  [> households.csv]   a starter file (optional)
    ./run.sh import fields                         what a column can be mapped to
    ./run.sh import upload    anyfile.csv          accept ANY csv; suggest a mapping
    ./run.sh import columns   <batch>              show the suggested mapping
    ./run.sh import columns   <batch> f=col ...    apply a mapping, then validate
    ./run.sh import list                           every batch
    ./run.sh import show      <batch>              the table, entry by entry
    ./run.sh import lines     <batch> [--bad]      the file, line by line
    ./run.sh import auth      <batch> [--limit N]  gate 3: ProGres, one by one
    ./run.sh import submit    <batch> [--limit N]  register the authenticated
    ./run.sh import approve   <batch> [--limit N]  approve them (staff UI only)
    ./run.sh import discard   <batch>              throw the staging rows away

A file may have ANY columns. They are matched to the intake form's own fields
(`columns`), and only then is anything validated. The programme and the
registering partner are never in the file, and are no longer part of the import
at all: they are assigned over the register afterwards - see
`./run.sh assign` and ../refugee-extension/.../assignment/service.py.

Runs inside the registry image, where the extension and the mocked ProGres
connector live. It drives exactly the same service the HTTP endpoints under
/rpcms-household-import drive, so what you see here is what the API does.

NOTHING HERE REGISTERS A HOUSEHOLD WITHOUT APPROVAL. `submit` creates intake
submissions through the platform's own service; they wait in the registry's
approval queue like any other, and ONLY AN APPROVED SUBMISSION is in the
register - which is why the assignment screens cannot see one until then.

`approve` exists for completeness and will refuse here: an approval is recorded
against a person, and a CLI has no staff session to be recorded. Approve from
the import screen in the staff UI, which is the same decision by the same
route.
"""

import argparse
import asyncio
import importlib
import logging
import os
import pathlib
import sys

# ------------------------------------------------------------- the extension
# Import the extension under the name the PLATFORM uses, and ONLY that name.
# The staff API's main.py does this before any other import, and the alias is
# not cosmetic: platform code imports `openg2p_registry_extensions` by name, so
# without it the intake service cannot be reached at all.
#
# It also has to happen HERE, before anything else in this file imports the
# extension. The alias and the real name are two keys for one package, so a
# submodule imported through both is loaded TWICE - and the second load
# re-declares every ORM table ("Table g2p_register_assistance_ledger is
# already defined for this MetaData instance"). That surfaced as every
# household failing to submit, for a reason that named neither imports nor
# names.
sys.modules.setdefault(
    "openg2p_registry_extensions",
    importlib.import_module("openg2p_registry_refugee_extension"))

from openg2p_fastapi_common.context import async_session_maker, dbengine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

DSN = os.environ.get(
    "REGISTRY_DB_DSN",
    "postgresql+asyncpg://registry_user:functest123@postgres:5432/refugee_registry")


def _wire(components: bool = False) -> None:
    """Give the script the platform context that a script does not have.

    `components` additionally runs the extension's own Initializer, which is
    what populates the component registry. `submit` needs it: it reaches the
    platform's intake service through get_component(), and in a bare script
    that returns None - which looked like a missing attribute on NoneType
    rather than a missing registry.

    ORDER MATTERS. The Initializer sets up a database connection of its own
    from the `registry_extensions_` config prefix, which nothing sets here, so
    our engine is installed AFTER it and wins. That is the same order the real
    process ends up in, where the staff API's own init_db runs last.
    """
    if components:
        # The initializer logs a line per registered component, which is noise
        # in a CLI. Quiet only while it runs.
        logging.disable(logging.INFO)
        try:
            from openg2p_registry_extensions.app import Initializer

            Initializer().initialize()
        finally:
            logging.disable(logging.NOTSET)

    engine = create_async_engine(DSN)
    dbengine.set(engine)
    async_session_maker.set(async_sessionmaker(engine, expire_on_commit=False))


def _table(rows: list[dict], columns: list[tuple[str, str, int]]) -> str:
    out = []
    head = "  ".join(title.ljust(width) for _, title, width in columns)
    out.append(head)
    out.append("-" * len(head))
    for row in rows:
        cells = []
        for key, _, width in columns:
            value = row.get(key)
            text = "-" if value in (None, "", []) else str(value)
            cells.append(text[:width].ljust(width))
        out.append("  ".join(cells))
    return "\n".join(out)


def _show_summary(summary: dict) -> None:
    print(f"\nbatch {summary['batch_id']}   {summary['file_name']}   "
          f"{summary['state']}")
    print(f"  uploaded by {summary['uploaded_by']} at {summary['uploaded_at']}")
    if summary.get("headers"):
        matched = sum(1 for v in (summary.get("column_mapping") or {}).values() if v)
        print(f"  {len(summary['headers'])} column(s) in the file, {matched} matched"
              + ("" if summary.get("columns_matched") else " - NOT applied yet"))
    print(f"  {summary['lines_total']} line(s) -> "
          f"{summary['households_total']} household(s): "
          f"{summary['households_invalid']} failed the checks, "
          f"{summary['awaiting_progres']} awaiting ProGres, "
          f"{summary['auth_yes']} authenticated, {summary['auth_no']} refused, "
          f"{summary['auth_unavailable']} no answer, "
          f"{summary['submitted']} submitted, {summary['submit_failed']} not submitted")
    if summary.get("submitted"):
        print(f"  approval: {summary.get('awaiting_approval', 0)} waiting, "
              f"{summary.get('approved', 0)} approved and in the register, "
              f"{summary.get('rejected', 0)} rejected")
    for refused in summary.get("not_approved") or []:
        print(f"  ! {refused['progres_id']}: {refused['reason']}")
    if summary.get("progres_is_mock"):
        print("  [MOCK ProGres v4]")
    for problem in summary.get("file_errors") or []:
        where = f"line {problem['line']} " if problem.get("line") else ""
        print(f"  ! {where}{problem['message']}")
    print(f"  NEXT: {summary['next_step']}")


HOUSEHOLD_COLUMNS = [
    # progres_id is the file's household column; the household's own ID is
    # issued at registration ("registered as", HH-<year>-<n>).
    ("line", "line", 4), ("progres_id", "household", 13),
    ("head_progres_id", "head", 13),
    ("location_code", "location", 18), ("members", "ppl", 3),
    ("members_included", "in", 3),
    ("state", "state", 20), ("progres_outcome", "progres", 8),
    ("household_reference", "registered as", 13),
]


def _show_households(rows: list[dict]) -> None:
    print()
    print(_table(rows, HOUSEHOLD_COLUMNS))
    for row in rows:
        for problem in row.get("errors") or []:
            print(f"  ! line {problem['line']} [{problem.get('column') or '-'}] "
                  f"{problem['message']}")
        if row.get("submit_error"):
            print(f"  ! line {row['line']} not submitted: {row['submit_error']}")


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="run.sh import", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("template")
    sub.add_parser("fields")
    cols = sub.add_parser("columns")
    cols.add_argument("batch")
    cols.add_argument("pairs", nargs="*", metavar="field=column")
    upload = sub.add_parser("upload"); upload.add_argument("file")
    sub.add_parser("list")
    for name in ("show", "discard"):
        p = sub.add_parser(name); p.add_argument("batch")
    lines = sub.add_parser("lines")
    lines.add_argument("batch"); lines.add_argument("--bad", action="store_true")
    for name in ("auth", "submit", "approve"):
        p = sub.add_parser(name)
        p.add_argument("batch"); p.add_argument("--limit", type=int, default=0)
    args = parser.parse_args(argv)

    from openg2p_registry_extensions.bulk_import import RpcmsBulkImportService

    # Only `submit` needs the full component registry; everything else stays
    # quick and quiet without it.
    _wire(components=args.command in ("submit", "approve"))
    service = RpcmsBulkImportService()

    if args.command == "upload":
        path = pathlib.Path(args.file)
        if not path.is_file():
            print(f"No such file: {args.file}", file=sys.stderr)
            return 2
        summary = await service.stage(path.name, path.read_bytes(), "cli")
        _show_summary(summary)
        if summary["state"] == "REJECTED":
            return 1
        _show_columns(await service.columns(summary["batch_id"]))
        return 0

    if args.command == "template":
        # Built from the form now, so it needs the database.
        sys.stdout.write(await service.template())
        return 0

    if args.command == "fields":
        print(f"\n{'field':<22}{'label':<24}{'required':<9}{'kind':<8}part of")
        print("-" * 78)
        for f in await service.form_fields():
            where = "each member" if f.is_member else "the household"
            print(f"{f.field_id:<22}{f.label[:23]:<24}"
                  f"{'yes' if f.required else '':<9}{f.kind:<8}{where}")
        return 0

    if args.command == "columns":
        try:
            view = await service.columns(args.batch)
        except LookupError as exc:
            print(exc, file=sys.stderr)
            return 2
        if not args.pairs:
            _show_columns(view)
            return 0
        mapping = dict(view["mapping"])
        for pair in args.pairs:
            if "=" not in pair:
                print(f"Expected field=column, got {pair!r}", file=sys.stderr)
                return 2
            field_id, column = pair.split("=", 1)
            mapping[field_id.strip()] = column.strip() or None
        try:
            _show_summary(await service.apply_columns(args.batch, mapping, "cli"))
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 1
        _show_households(await service.households(args.batch))
        return 0

    if args.command == "list":
        batches = await service.batches()
        if not batches:
            print("No import batches yet. Start with: ./run.sh import template")
            return 0
        print(_table(batches, [
            ("batch_id", "batch", 36), ("file_name", "file", 24),
            ("state", "state", 15), ("households_total", "entries", 7),
            ("auth_yes", "yes", 4), ("auth_no", "no", 4),
            ("submitted", "sent", 4)]))
        return 0

    try:
        if args.command == "show":
            _show_summary(await service.summary(args.batch))
            _show_households(await service.households(args.batch))
        elif args.command == "lines":
            rows = await service.members(args.batch, only_invalid=args.bad)
            print()
            print(_table(rows, [
                ("line", "line", 4), ("progres_id", "household", 13),
                ("individual_progres_id", "progres id", 13),
                ("member_name", "name", 22), ("sex", "sex", 6),
                ("age", "age", 3), ("relationship_to_head", "relationship", 14),
                ("progres_outcome", "progres", 8),
                ("valid", "ok", 5), ("included", "in", 5)]))
            for row in rows:
                for problem in row.get("errors") or []:
                    print(f"  ! line {row['line']} [{problem.get('column') or '-'}] "
                          f"{problem['message']}")
                if row.get("note"):
                    print(f"  - line {row['line']} left out: {row['note']}")
        elif args.command == "auth":
            _show_summary(await service.authenticate(args.batch, args.limit))
            _show_households(await service.households(args.batch))
        elif args.command == "submit":
            # A CLI has no staff session, and a submission finalized without
            # AWE looks submitted while having nothing to approve it. Say so
            # before doing it, not after.
            note = await service.approval_workflow_note()
            if note:
                print(f"\n  ! {note}")
            _show_summary(await service.submit(args.batch, args.limit, "cli"))
            _show_households(await service.households(args.batch))
        elif args.command == "approve":
            _show_summary(await service.approve(args.batch, args.limit, "cli"))
            _show_households(await service.households(args.batch))
        elif args.command == "discard":
            _show_summary(await service.discard(args.batch))
    except LookupError as exc:
        print(exc, file=sys.stderr)
        return 2
    except PermissionError as exc:
        # `approve` from a CLI: there is no staff session to record a decision
        # against. The message says where to do it instead.
        print(exc, file=sys.stderr)
        return 2
    except ValueError as exc:
        # A step out of order, or a programme that does not check out. The
        # message says what to do; it is not a stack trace's business.
        print(exc, file=sys.stderr)
        return 1
    except ConnectionError as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0


def _show_columns(view: dict) -> None:
    """The matching screen, on a terminal."""
    sample = view.get("sample") or []
    print(f"\n  the file's columns ({len(view['headers'])})")
    for header in view["headers"]:
        values = ", ".join(str(row.get(header, ""))[:18] for row in sample)
        print(f"    {header:<24} e.g. {values}")

    used = {v: k for k, v in (view["mapping"] or {}).items() if v}
    print(f"\n  {'form field':<22}{'required':<9}<- column from the file")
    print("  " + "-" * 70)
    for field in view["fields"]:
        column = (view["mapping"] or {}).get(field["field_id"])
        mark = "" if column else ("   *** nothing matched ***" if field["required"] else "")
        print(f"  {field['field_id']:<22}{'yes' if field['required'] else '':<9}"
              f"{column or '-':<26}{mark}")
    spare = [h for h in view["headers"] if h not in used]
    if spare:
        print(f"\n  not used: {', '.join(spare)}")
    for item in view.get("assigned_later") or []:
        print(f"  {item}: assigned after registration, never from the file")
    for issue in view.get("issues") or []:
        print(f"  ! {issue['message']}")
    print("\n  apply with:  ./run.sh import columns <batch> field=column ...")

if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
