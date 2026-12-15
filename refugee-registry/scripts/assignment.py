#!/usr/bin/env python3
"""Enrolling registered households in programmes. The partners follow.

    ./run.sh assign overview                    how much is left to do
    ./run.sh assign partners                    the partners: where, and who may work
    ./run.sh assign locations [text]            the geo hierarchy, filtered
    ./run.sh assign programmes                  programmes: benefit, dates, area, partners
    ./run.sh assign pool [--for CODE] [--at CODE] [--find TEXT] [--aged MIN MAX] [--none]
                                                households (not yet in CODE), what they
                                                are in, who would serve, any clash
    ./run.sh assign enrolled CODE [--at ...]    the households in a programme
    ./run.sh assign to-programme CODE ID...
    ./run.sh assign to-programme CODE --all [--at CODE] [--find TEXT] [--aged MIN MAX] [--none]
    ./run.sh assign withdraw CODE ID... --reason TEXT
    ./run.sh assign withdraw CODE --all [--at ...] --reason TEXT
    ./run.sh assign history   [ID]              what was enrolled and withdrawn, and by whom

Since 8 Dec 2026 a household may be in SEVERAL programmes - never two of the
same benefit type whose dates overlap; that one is refused by name. There is
no partner to choose: a household is served by the partners PBMS has linked to
the programme who work in its ZONE, worked out on every read.

ID is the household's HH- reference or ProGres ID as the tables print it, or
its internal record id. `--all` means everything the SAME filters would show (inside the
programme's target area), which is why the filter options are repeated on the
write command: an officer and this script must be able to mean exactly the
same set.

Runs inside the registry image and drives the same service the HTTP endpoints
under /rpcms-assignment drive, so what you see here is what the screen does.

NOTHING HERE PAYS ANYBODY. Enrolling records which programmes a household is
in. Eligibility, entitlements and disbursement stay in PBMS.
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


def _served(row: dict) -> str:
    if not row.get("address_complete"):
        return f"address stops at {row.get('address_stops_at')}"
    if not row.get("served_under"):
        return ""
    names = [p["name"] for p in row.get("serving_partners") or []]
    if not names:
        return "no partner yet"
    return ("shared: " if len(names) > 1 else "") + ", ".join(names)


def _show_households(page: dict) -> None:
    rows = [{**r, "served": _served(r), "in": ", ".join(r["programmes"]),
             "ref": r["household_ref"] or r["progres_id"]} for r in page["households"]]
    print()
    print(_table(rows, [
        ("ref", "household", 15), ("location_name", "location", 30),
        ("household_size", "ppl", 4), ("in", "programmes", 26),
        ("served", "served by", 36)]))
    for r in rows:
        if r.get("clash"):
            print(f"  ! {r['ref']}: {r['clash']}")
    print(f"\n  {len(rows)} shown, {page['total']} matching the filter")
    if page.get("already_enrolled"):
        print(f"  {page['already_enrolled']} more match but are already in "
              f"{page['programme']['code']}, so are not listed")
    if page.get("outside_target_area"):
        print(f"  {page['outside_target_area']} more match but lie outside "
              f"{page['programme']['code']}'s target area, so are not listed")
    if page.get("serving_error"):
        print(f"  ! who serves them could not be worked out: {page['serving_error']}")


def _ids(page: dict, wanted: list[str]) -> list[str]:
    """Take ProGres IDs or internal ids and return internal ids.

    Named individually, so a typo is an error rather than a household quietly
    left out of a run the officer believes was complete.
    """
    by_progres = {(h[key] or "").upper(): h["internal_record_id"]
                  for h in page["households"] for key in ("progres_id", "household_ref")}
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
    if result.get("action") == "WITHDRAW":
        print(f"\n  {result['withdrawn']} withdrawn from {result['value']}")
        for row in result["not_withdrawn"]:
            print(f"  ! {row['progres_id'] or row['internal_record_id']}: {row['reason']}")
        return
    print(f"\n  {result['assigned']} enrolled in {result['value']}"
          + (f" ({result['in_other_programmes']} also in another programme)"
             if result["in_other_programmes"] else ""))
    if result.get("without_partner"):
        print(f"  {result['without_partner']} of them: no partner serves their "
              f"location yet")
    for row in result["not_assigned"]:
        print(f"  ! {row['progres_id'] or row['internal_record_id']}: {row['reason']}")
    counts = result["overview"]
    print(f"\n  {counts['without_programme']} household(s) are in no programme, "
          f"{counts['assigned']} in at least one ({counts['enrolments']} enrolments); "
          f"{counts['address_incomplete']} address(es) stop short of the zone.")


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="run.sh assign", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("overview")
    sub.add_parser("partners")
    places = sub.add_parser("locations"); places.add_argument("text", nargs="?")

    sub.add_parser("programmes")

    def filters(p):
        p.add_argument("--at", dest="location", metavar="CODE")
        p.add_argument("--find", dest="search", metavar="TEXT")
        p.add_argument("--aged", nargs=2, type=int, metavar=("MIN", "MAX"))
        return p

    pool = filters(sub.add_parser("pool"))
    pool.add_argument("--for", dest="programme", metavar="CODE",
                      help="only households inside its target area and not yet in it")
    pool.add_argument("--none", action="store_true",
                      help="only households in no programme at all")

    enrolled = filters(sub.add_parser("enrolled"))
    enrolled.add_argument("programme")

    to_programme = filters(sub.add_parser("to-programme"))
    to_programme.add_argument("programme")
    to_programme.add_argument("households", nargs="*")
    to_programme.add_argument("--all", action="store_true")
    to_programme.add_argument("--none", action="store_true",
                              help="with --all: only households in no programme")

    leave = filters(sub.add_parser("withdraw"))
    leave.add_argument("programme")
    leave.add_argument("households", nargs="*")
    leave.add_argument("--all", action="store_true")
    leave.add_argument("--reason", required=True)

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
            print(f"  {counts['without_programme']} in no programme yet")
            print(f"  {counts['assigned']} in at least one programme "
                  f"({counts['enrolments']} enrolments in all)")
            print(f"  {counts['address_incomplete']} whose address stops short of the zone")
            return 0

        if args.command == "partners":
            rows = await service.partners()
            if not rows:
                print("No partner is registered yet.")
                return 1
            print()
            print(_table([{**r,
                           "where": (r["location_name"] or "-")
                           + ("" if r["full_address"] else "  (NOT A ZONE)"),
                           "blockers": "; ".join(r["blockers"]) or "may operate"}
                          for r in rows], [
                ("partner_ref", "reference", 14), ("name", "partner", 30),
                ("where", "works in", 44), ("blockers", "standing", 40)]))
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

        if args.command == "programmes":
            rows = await service.programmes()
            if not rows:
                print("PBMS has no active refugee programme.")
                return 1
            for row in rows:
                print(f"\n{row['code']}  {row['name']}")
                print(f"  benefit:     {row['benefit_label']}, "
                      f"{row['starts'] or '…'} to {row['ends'] or '…'}")
                print("  target area: "
                      + (", ".join(row["target_areas"]) or "NONE SET IN PBMS"))
                print("  partners:    "
                      + (", ".join(row["partners"]) or "none linked yet"))
            return 0

        if args.command == "pool":
            _show_households(await service.households(
                programme_state="none" if args.none else "any",
                for_programme=args.programme, location_code=args.location,
                search=args.search, min_age=ages[0], max_age=ages[1], limit=PAGE))
            return 0

        if args.command == "enrolled":
            _show_households(await service.households(
                programme_state=args.programme.upper(), location_code=args.location,
                search=args.search, min_age=ages[0], max_age=ages[1], limit=PAGE))
            return 0

        if args.command in ("to-programme", "withdraw"):
            leaving = args.command == "withdraw"
            page = await service.households(
                programme_state=(args.programme.upper() if leaving
                                 else "none" if args.none else "any"),
                for_programme=None if leaving else args.programme,
                location_code=args.location, search=args.search,
                min_age=ages[0], max_age=ages[1], limit=PAGE)
            if args.all:
                ids = [h["internal_record_id"] for h in page["households"]]
            else:
                if not args.households:
                    raise SystemExit(
                        "Name the households, or pass --all for everything this "
                        "filter shows. Nothing was changed.")
                ids = _ids(page, args.households)
            if leaving:
                _show_result(await service.withdraw_programme(
                    args.programme, ids, args.reason, "cli"))
            else:
                _show_result(await service.assign_programme(args.programme, ids, "cli"))
            return 0

        if args.command == "history":
            rows = await service.history(args.household)
            if not rows:
                print("Nothing has been enrolled yet.")
                return 0
            print()
            print(_table(rows, [
                ("assigned_at", "when", 19), ("action", "what", 9),
                ("progres_id", "household", 14), ("previous_value", "left", 14),
                ("new_value", "joined", 14), ("assigned_by", "by", 10),
                ("note", "why", 30)]))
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
