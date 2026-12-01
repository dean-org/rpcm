#!/usr/bin/env python3
"""Assigning registered households - a partner first, then a programme.

    ./run.sh assign overview                    how much is left to do
    ./run.sh assign partners                    the partners, and who may work
    ./run.sh assign locations [text]            the geo hierarchy, filtered
    ./run.sh assign pool      [--at CODE] [--find TEXT]
                                                households with no partner yet
    ./run.sh assign to-partner PRT-... ID...    assign those households
    ./run.sh assign to-partner PRT-... --all [--at CODE]
                                                assign everything the filter shows
    ./run.sh assign programmes PRT-...          what that partner may register under
    ./run.sh assign held      PRT-... [--at CODE] [--aged MIN MAX] [--any]
                                                its households, programme or not
    ./run.sh assign to-programme PRT-... CODE ID...
    ./run.sh assign to-programme PRT-... CODE --all [--at CODE] [--aged MIN MAX]
    ./run.sh assign history   [ID]              what was assigned, and by whom

ID is the household's ProGres ID as the tables print it, or its internal
record id. `--all` means everything the SAME filters would show, which is why
the filter options are repeated on the write commands: an officer and this
script must be able to mean exactly the same set.

Runs inside the registry image and drives the same service the HTTP endpoints
under /rpcms-assignment drive, so what you see here is what the screens do.

NOTHING HERE PAYS ANYBODY. Assigning records which partner serves a household
and which programme it is registered under. Eligibility, entitlements and
disbursement stay in PBMS.
"""

import argparse
import asyncio
import importlib
import logging
import os
import sys

# The alias the platform resolves extension code by, set before anything else
# imports the extension. See scripts/bulk_import.py for why loading a submodule
# under both names redeclares every ORM table.
sys.modules.setdefault(
    "openg2p_registry_extensions",
    importlib.import_module("openg2p_registry_refugee_extension"))

from openg2p_fastapi_common.context import async_session_maker, dbengine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

DSN = os.environ.get(
    "REGISTRY_DB_DSN",
    "postgresql+asyncpg://registry_user:functest123@postgres:5432/refugee_registry")

PAGE = 500


def _wire() -> None:
    logging.disable(logging.INFO)
    engine = create_async_engine(DSN)
    dbengine.set(engine)
    async_session_maker.set(async_sessionmaker(engine, expire_on_commit=False))


def _table(rows: list[dict], columns: list[tuple[str, str, int]]) -> str:
    out = []
    head = "  ".join(title.ljust(width) for _, title, width in columns)
    out += [head, "-" * len(head)]
    for row in rows:
        out.append("  ".join(
            ("-" if row.get(key) in (None, "", []) else str(row.get(key)))[:width]
            .ljust(width) for key, _, width in columns))
    return "\n".join(out)


def _show_households(page: dict) -> None:
    rows = page["households"]
    print()
    print(_table(rows, [
        ("progres_id", "id", 14), ("location_name", "location", 34),
        ("household_size", "ppl", 4), ("partner_ref", "partner", 14),
        ("programme_code", "programme", 16), ("registered_at", "registered", 10)]))
    print(f"\n  {len(rows)} shown, {page['total']} matching the filter")


def _ids(page: dict, wanted: list[str]) -> list[str]:
    """Take ProGres IDs or internal ids and return internal ids.

    Named individually, so a typo is an error rather than a household quietly
    left out of a run the officer believes was complete.
    """
    by_progres = {(h["progres_id"] or "").upper(): h["internal_record_id"]
                  for h in page["households"]}
    known = {h["internal_record_id"] for h in page["households"]}
    out, missing = [], []
    for item in wanted:
        if item in known:
            out.append(item)
        elif item.upper() in by_progres:
            out.append(by_progres[item.upper()])
        else:
            missing.append(item)
    if missing:
        raise SystemExit(
            f"Not in the list the filter shows: {', '.join(missing)}.\n"
            f"Run the matching read command first and copy an id from it.")
    return out


def _show_result(result: dict) -> None:
    print(f"\n  {result['assigned']} assigned to {result['value']}"
          + (f" ({result['reassigned']} moved from something else)"
             if result["reassigned"] else ""))
    for row in result["not_assigned"]:
        print(f"  ! {row['progres_id'] or row['internal_record_id']}: {row['reason']}")
    counts = result["overview"]
    print(f"\n  {counts['without_partner']} household(s) still have no partner, "
          f"{counts['without_programme']} have a partner but no programme, "
          f"{counts['assigned']} are fully assigned.")


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="run.sh assign", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("overview")
    sub.add_parser("partners")
    places = sub.add_parser("locations"); places.add_argument("text", nargs="?")

    def filters(p, ages=False):
        p.add_argument("--at", dest="location", metavar="CODE")
        p.add_argument("--find", dest="search", metavar="TEXT")
        if ages:
            p.add_argument("--aged", nargs=2, type=int, metavar=("MIN", "MAX"))
        return p

    filters(sub.add_parser("pool"))
    to_partner = filters(sub.add_parser("to-partner"))
    to_partner.add_argument("partner")
    to_partner.add_argument("households", nargs="*")
    to_partner.add_argument("--all", action="store_true")

    programmes = sub.add_parser("programmes"); programmes.add_argument("partner")
    held = filters(sub.add_parser("held"), ages=True)
    held.add_argument("partner")
    held.add_argument("--any", action="store_true",
                      help="include households that already have a programme")

    to_programme = filters(sub.add_parser("to-programme"), ages=True)
    to_programme.add_argument("partner")
    to_programme.add_argument("programme")
    to_programme.add_argument("households", nargs="*")
    to_programme.add_argument("--all", action="store_true")

    trail = sub.add_parser("history"); trail.add_argument("household", nargs="?")
    args = parser.parse_args(argv)

    from openg2p_registry_extensions.assignment import (
        AssignmentError,
        RpcmsAssignmentService,
    )

    _wire()
    service = RpcmsAssignmentService()
    ages = getattr(args, "aged", None) or (None, None)

    try:
        if args.command == "overview":
            counts = await service.overview()
            print(f"\n  {counts['total']} registered household(s)")
            print(f"  {counts['without_partner']} with no partner yet")
            print(f"  {counts['without_programme']} with a partner, no programme")
            print(f"  {counts['assigned']} fully assigned")
            return 0

        if args.command == "partners":
            rows = await service.partners()
            if not rows:
                print("No partner is registered yet.")
                return 1
            print()
            print(_table([{**r, "blockers": "; ".join(r["blockers"]) or "may operate"}
                          for r in rows], [
                ("partner_ref", "reference", 14), ("name", "partner", 30),
                ("location_name", "works at", 30), ("households", "hh", 5),
                ("blockers", "standing", 46)]))
            return 0

        if args.command == "locations":
            rows = await service.locations()
            if args.text:
                needle = args.text.lower()
                rows = [r for r in rows if needle in r["complete_name"].lower()]
            print()
            print(_table(rows, [("code", "code", 18), ("level", "level", 11),
                                ("complete_name", "place", 50)]))
            return 0

        if args.command == "pool":
            _show_households(await service.households(
                unassigned_partner=True, location_code=args.location,
                search=args.search, limit=PAGE))
            return 0

        if args.command == "to-partner":
            page = await service.households(
                unassigned_partner=True, location_code=args.location,
                search=args.search, limit=PAGE)
            if args.all:
                ids = [h["internal_record_id"] for h in page["households"]]
            else:
                if not args.households:
                    raise SystemExit(
                        "Name the households, or pass --all to assign everything "
                        "this filter shows. Nothing was assigned.")
                ids = _ids(page, args.households)
            _show_result(await service.assign_partner(args.partner, ids, "cli"))
            return 0

        if args.command == "programmes":
            rows = await service.programmes_for_partner(args.partner)
            if not rows:
                print(f"PBMS has linked {args.partner} to no active refugee "
                      f"programme, so it can register nothing yet.")
                return 1
            for row in rows:
                print(f"\n{row['code']}  {row['name']}")
                print("  target area: "
                      + (", ".join(row["target_areas"]) or "NONE SET IN PBMS"))
            return 0

        if args.command == "held":
            _show_households(await service.households(
                partner_ref=args.partner,
                programme_state="any" if args.any else "none",
                location_code=args.location, search=args.search,
                min_age=ages[0], max_age=ages[1], limit=PAGE))
            return 0

        if args.command == "to-programme":
            page = await service.households(
                partner_ref=args.partner, programme_state="none",
                location_code=args.location, search=args.search,
                min_age=ages[0], max_age=ages[1], limit=PAGE)
            if args.all:
                ids = [h["internal_record_id"] for h in page["households"]]
            else:
                if not args.households:
                    raise SystemExit(
                        "Name the households, or pass --all to register everything "
                        "this filter shows. Nothing was assigned.")
                ids = _ids(page, args.households)
            _show_result(await service.assign_programme(
                args.programme, args.partner, ids, "cli"))
            return 0

        if args.command == "history":
            rows = await service.history(args.household)
            if not rows:
                print("Nothing has been assigned yet.")
                return 0
            print()
            print(_table(rows, [
                ("assigned_at", "when", 19), ("kind", "what", 9),
                ("progres_id", "household", 14), ("previous_value", "was", 16),
                ("new_value", "now", 16), ("assigned_by", "by", 10)]))
            return 0

    except AssignmentError as exc:
        print(exc, file=sys.stderr)
        return 1
    except ConnectionError as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
