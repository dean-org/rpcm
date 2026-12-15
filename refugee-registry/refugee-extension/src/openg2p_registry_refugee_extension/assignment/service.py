"""Enrolling registered households in programmes. The partners follow.

WHY THIS IS NOT PART OF THE IMPORT
  A CSV says who the people are and where they live. It cannot say which
  programmes they are in, because that is a coordination decision taken by OPM
  after the file is in - often for part of a file at a time, and often for
  households that arrived through the staff form rather than through any file
  at all. So the import ends at ProGres and submission, and the programmes are
  decided here, over the REGISTER.

SEVERAL PROGRAMMES, NEVER THE SAME BENEFIT TWICE (8 Dec 2026)
  A household may be in any number of programmes - cash for food, education
  support for its children, an elderly pension - each an ENROLMENT row
  (g2p_rpcms_programme_enrolments), and PBMS scopes each programme's
  eligibility through them. What it may not have is the same benefit twice: an
  enrolment is refused when the household is already in another programme of
  the SAME BENEFIT TYPE whose dates OVERLAP. Two cash-for-food programmes in
  2026: refused. Cash for food in 2026 and again in 2027: allowed. Cash for
  food and education support at once: allowed. A programme with no start or no
  end is open on that side.

  Leaving a programme is a WITHDRAWAL, with a reason: the enrolment is ended,
  never deleted, and the trail says who, when and why.

WHO SERVES A HOUSEHOLD (8 Dec 2026)
  Not chosen. Under each programme it is the partner that

    * PBMS has linked to that programme, and
    * works in the household's zone.

  Both the household and the partner are recorded down to the zone (4th level:
  region › district › settlement › zone, see
  register_domain/services/full_address.py), so this is an exact match.
  ONE PARTNER PER ZONE, across all programmes (10 Dec 2026, OPM): the
  registry refuses a second partner in a taken zone, so there is at most one.
  Two can only be partners recorded before the rule; the screen then flags a
  clash instead of passing it off as a shared zone.

  It is WORKED OUT, NOT STORED. Link a partner in PBMS, or remove a link, and
  the households it serves change with it.

  A programme may take a household no partner serves yet: the screen says "no
  partner serves this location yet". Being inside the programme's TARGET AREA
  is still required, household by household.

  `registered_by_partner` on the household now only records who registered it.

LOCATION FILTERING
  Looks DOWN: a filter at Bidibidi shows every household in its zones. Every
  household now has a zone, so there is no need to look upwards for households
  recorded coarsely; one registered before the rule, with only a settlement or
  a district, is shown with "address incomplete" and is not assigned until its
  zone is recorded.

NOTHING HERE PAYS ANYBODY. Enrolling a household in a programme records the
coordination decision. Entitlements, cycles and disbursement stay in PBMS, and
RPCMS still never approves a payment.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime

from openg2p_fastapi_common.service import BaseService
from sqlalchemy import select

from ..register_domain.services.domain_services import (
    _pbms_rows,
    _registry_rows,
    partner_blockers,
)
from ..register_domain.services.full_address import SHAPE, is_full, lowest
from .models import (
    AssignmentKind,
    EnrolmentStatus,
    G2PRpcmsAssignment,
    G2PRpcmsProgrammeEnrolment,
)

_logger = logging.getLogger("rpcms-assignment")

# The register the screen works over.
HOUSEHOLDS = "g2p_register_refugee_households"
MEMBERS = "g2p_register_household_members"
PARTNERS = "g2p_register_ngo_partners"
ENROLMENTS = "g2p_rpcms_programme_enrolments"

# "the household is in at least one programme" / "in this one", as SQL.
_IN_ANY = (f"exists (select 1 from {ENROLMENTS} e where e.internal_record_id = "
           f"h.internal_record_id and e.status = 'ACTIVE')")
_IN_ONE = (f"exists (select 1 from {ENROLMENTS} e where e.internal_record_id = "
           f"h.internal_record_id and e.status = 'ACTIVE' and e.programme_code = :{{p}})")

# One screenful. A thousand-household file is paged, never rendered whole.
PAGE = 200
MAX_PAGE = 1000

NO_PARTNER = "No partner serves this location yet"


def _session_maker():
    from openg2p_fastapi_common.context import get_async_session_maker

    return get_async_session_maker()


class AssignmentError(Exception):
    """Refused for a reason the officer can act on. Carries its own words."""


def _benefit_label(code: str | None) -> str:
    """CASH_FOR_FOOD -> 'cash for food'. Words for a refusal, not a lookup."""
    return (code or "an unnamed benefit").replace("_", " ").lower()


def _get(record, key):
    return record.get(key) if isinstance(record, dict) else getattr(record, key, None)


def zone_of(record) -> str | None:
    """The zone a household or partner is recorded at, or None when its
    address stops short of one. Works on a register row or a dict of one."""
    code = _get(record, "geo_lowest_level_value_id")
    if not code:
        return None
    if is_full(_get(record, "geo_code_hierarchy_json")):
        return code
    # The derived cache column, for a row whose JSON did not resolve.
    for column in ("zone", "operating_zones"):
        if _get(record, column) and _get(record, column) == code:
            return code
    return None


def stops_at(record) -> str:
    """Where an incomplete address stops, in words: 'the settlement (Bidibidi)'."""
    level = lowest(_get(record, "geo_code_hierarchy_json"))
    kind = (level.get("level_mnemonic") or "").lower()
    name = level.get("level_value_mnemonic") or _get(record, "geo_lowest_level_value_id")
    if not name:
        return "nothing: no address is recorded"
    return f"the {kind} ({name})" if kind else str(name)


def serving(zone: str | None, linked: set[str], partners: dict[str, dict]) -> list[dict]:
    """The partner serving a household in `zone`, under a programme whose
    linked partners are `linked`. Linked AND working in that very zone.

    A list, because partners recorded before the one-partner-per-zone rule
    (10 Dec 2026) may still be two; the screen flags that as a clash."""
    if not zone:
        return []
    return [{"partner_ref": ref, "name": p["name"], "blockers": p["blockers"]}
            for ref, p in sorted(partners.items(), key=lambda item: item[1]["name"])
            if ref in linked and p["zone"] == zone]


def _as_date(value) -> date | None:
    if value is None or isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    return date.fromisoformat(str(value)[:10])


def overlaps(a_start, a_end, b_start, b_end) -> bool:
    """Do two date ranges share a day? A missing end is open on that side."""
    a_start, a_end, b_start, b_end = map(_as_date, (a_start, a_end, b_start, b_end))
    return ((a_start or date.min) <= (b_end or date.max)
            and (b_start or date.min) <= (a_end or date.max))


def _period(terms: dict) -> str:
    starts, ends = terms.get("starts"), terms.get("ends")
    if starts and ends:
        return f"{starts} to {ends}"
    if starts:
        return f"from {starts}, no end"
    if ends:
        return f"until {ends}"
    return "no dates"


def benefit_clash(code: str, terms: dict[str, dict], held: list[str]) -> str | None:
    """Why enrolling in `code` would give the same benefit twice, or None.

    `terms` is every refugee programme's benefit type and dates; `held` the
    programmes the household is already in. The same benefit type with
    overlapping dates is refused (8 Dec 2026).
    """
    mine = terms.get(code)
    if not mine or not mine.get("benefit_type"):
        return None
    for other in sorted(held):
        theirs = terms.get(other)
        if other == code or not theirs:
            continue
        if (theirs.get("benefit_type") == mine["benefit_type"]
                and overlaps(mine["starts"], mine["ends"], theirs["starts"], theirs["ends"])):
            return (f"already receives {mine['benefit_label']} under {other} "
                    f"({_period(theirs)}), which overlaps {code} ({_period(mine)}). "
                    f"The same benefit cannot be given twice")
    return None


class RpcmsAssignmentService(BaseService):
    """Everything the assignment screen needs. Stateless."""

    # =================================================== reference data
    async def _partner_rows(self) -> list[dict]:
        return await _registry_rows(
            f"select p.internal_record_id, p.functional_record_id, p.organisation_name, "
            f"       p.validation_status, p.mou_status, p.compliance_status, "
            f"       p.permit_expiry_date, p.geo_lowest_level_value_id, "
            f"       p.geo_code_hierarchy_json, "
            f"       p.operating_region, p.operating_districts, "
            f"       p.operating_settlements, p.operating_zones "
            f"from {PARTNERS} p where p.record_status = 'ACTIVE' "
            f"  and p.functional_record_id is not null "
            f"order by p.organisation_name", {})

    async def _partners_by_ref(self) -> dict[str, dict]:
        """ref -> {name, zone, blockers}. `zone` is None for a partner whose
        address stops short of one: it serves nobody until it is recorded."""
        return {row["functional_record_id"]: {
            "name": row["organisation_name"] or row["functional_record_id"],
            "zone": zone_of(row),
            "blockers": partner_blockers(row),
        } for row in await self._partner_rows()}

    async def partners(self) -> list[dict]:
        """Every registered partner: where it works, and whether it may.

        A blocked partner is RETURNED, not hidden. "Nile Hope is not in the
        list" sends an officer hunting; "Nile Hope: not validated" sends them
        to the person who can validate it.
        """
        rows = await self._partner_rows()
        names = await self._location_names(
            [r["geo_lowest_level_value_id"] for r in rows])
        out = []
        for row in rows:
            code = row["geo_lowest_level_value_id"]
            out.append({
                "partner_ref": row["functional_record_id"],
                "name": row["organisation_name"] or row["functional_record_id"],
                "location_code": code,
                "location_name": names.get(code) or self._operating_text(row),
                "full_address": zone_of(row) is not None,
                "blockers": partner_blockers(row),
            })
        return out

    @staticmethod
    def _operating_text(row: dict) -> str | None:
        """Where a partner says it works, when its location code resolves to
        nothing. The derived columns, lowest level first."""
        for key in ("operating_zones", "operating_settlements",
                    "operating_districts", "operating_region"):
            if row.get(key):
                return row[key]
        return None

    async def locations(self) -> list[dict]:
        """The geo hierarchy, flat, for the filter.

        From PBMS's mirror of Master Data - the same copy the import resolves
        chains against, so a filter can never offer a place the rest of the
        system does not know.
        """
        rows = await _pbms_rows(
            "select l.code, l.name, l.level, l.complete_name, p.code as parent_code "
            "from g2p_refugee_location l "
            "left join g2p_refugee_location p on p.id = l.parent_id "
            "order by l.complete_name")
        return [{"code": r["code"], "name": r["name"], "level": r["level"],
                 "complete_name": r["complete_name"], "parent_code": r["parent_code"]}
                for r in rows]

    async def _location_names(self, codes: list[str | None]) -> dict[str, str]:
        wanted = sorted({c for c in codes if c})
        if not wanted:
            return {}
        try:
            rows = await _pbms_rows(
                "select code, complete_name from g2p_refugee_location "
                "where code = any($1::text[])", wanted)
        except Exception as exc:  # noqa: BLE001
            _logger.warning("location names not resolved: %s", exc)
            return {}
        return {r["code"]: r["complete_name"] for r in rows}

    async def _location_filter(self, code: str | None) -> tuple[str, dict]:
        """SQL and parameters for "at this place or inside it". Empty when
        nothing is being filtered on."""
        if not code:
            return "", {}
        known = await _pbms_rows(
            "select code from g2p_refugee_location where code = $1", code)
        if not known:
            raise AssignmentError(
                f"'{code}' is not a location PBMS knows, so nothing can be "
                f"filtered by it.")
        return self._inside_sql("place"), {"place": [code]}

    @staticmethod
    def _inside_sql(param: str) -> str:
        """SQL for "the household is at one of these places, or below one"."""
        return (f" and (h.geo_lowest_level_value_id = any(:{param}) "
                f"      or exists (select 1 from jsonb_array_elements(case "
                f"           when jsonb_typeof(h.geo_code_hierarchy_json -> 'hierarchy') = 'array' "
                f"           then h.geo_code_hierarchy_json -> 'hierarchy' "
                f"           else '[]'::jsonb end) e "
                f"         where e ->> 'level_value_id' = any(:{param}))) ")

    @staticmethod
    def _inside(household, codes: set) -> bool:
        """Is this household at, or below, one of these places?"""
        document = _get(household, "geo_code_hierarchy_json") or {}
        if isinstance(document, str):
            try:
                document = json.loads(document)
            except ValueError:
                document = {}
        levels = document.get("hierarchy") if isinstance(document, dict) else None
        chain = {level.get("level_value_id") for level in (levels or [])
                 if isinstance(level, dict)}
        if _get(household, "geo_lowest_level_value_id"):
            chain.add(_get(household, "geo_lowest_level_value_id"))
        return bool(chain & codes)

    # =================================================== the programmes
    async def programmes(self) -> list[dict]:
        """Every refugee programme that takes households now, with its target
        area and the partners PBMS has linked to it.

        PBMS owns the programme, the target area and the links, so a screen
        built from this cannot offer what assignment would then refuse. A
        programme with no target area is returned with an empty one and said
        so: nobody can be registered under it until PBMS is finished.
        """
        try:
            rows = await _pbms_rows(
                "select p.id, p.program_mnemonic, p.description, "
                "       p.rpcms_start_date, p.rpcms_end_date, p.rpcms_benefit_type "
                "from g2p_program_definition p "
                "where p.is_refugee_programme "
                "  and p.target_registry = 'refugee_household' "
                "  and p.program_status = 'ACTIVE' "
                "order by p.program_mnemonic")
            areas = await _pbms_rows(
                "select r.program_id, l.code, l.complete_name "
                "from g2p_refugee_program_location_rel r "
                "join g2p_refugee_location l on l.id = r.location_id "
                "order by l.complete_name")
            links = await _pbms_rows(
                "select l.program_id, a.agency_mnemonic "
                "from g2p_agency_program_benefit_codes l "
                "join g2p_agency a on a.id = l.agency_id "
                "where a.agency_mnemonic is not null")
        except Exception as exc:
            raise AssignmentError(
                "PBMS could not be reached, so the programmes cannot be listed. "
                "The programme, its target area and its partners are PBMS's to "
                "answer, never typed here - try again when PBMS is up.") from exc

        targets: dict[int, list] = {}
        for row in areas:
            targets.setdefault(row["program_id"], []).append(row)
        linked: dict[int, list] = {}
        for row in links:
            linked.setdefault(row["program_id"], []).append(row["agency_mnemonic"])
        today = datetime.now().date()
        out = []
        for row in rows:
            if row["rpcms_end_date"] and row["rpcms_end_date"] < today:
                continue  # ended: takes no new households
            area = targets.get(row["id"], [])
            out.append({
                "code": row["program_mnemonic"],
                "name": row["description"] or row["program_mnemonic"],
                "starts": (row["rpcms_start_date"].isoformat()
                           if row["rpcms_start_date"] else None),
                "ends": (row["rpcms_end_date"].isoformat()
                         if row["rpcms_end_date"] else None),
                "benefit_type": row["rpcms_benefit_type"],
                "benefit_label": _benefit_label(row["rpcms_benefit_type"]),
                "target_area_codes": [a["code"] for a in area],
                "target_areas": [a["complete_name"] for a in area],
                "partners": sorted(set(linked.get(row["id"], []))),
            })
        return out

    async def _programme(self, code: str) -> dict:
        """The programme, checked: active, and with a target area. One place,
        so the screen and the write cannot disagree."""
        options = {p["code"]: p for p in await self.programmes()}
        programme = options.get(code)
        if programme is None:
            raise AssignmentError(
                f"{code} is not an active refugee programme in PBMS, or it has "
                f"ended. Active now: {', '.join(sorted(options)) or 'none'}.")
        if not programme["target_area_codes"]:
            raise AssignmentError(
                f"{code} has no target area in PBMS, so no household can be "
                f"registered under it. Set its target area in PBMS first.")
        return programme

    async def _programme_terms(self) -> dict[str, dict]:
        """Benefit type and dates of EVERY refugee programme, running or not:
        a household's other enrolments may be in one that is no longer
        active, and its dates still decide whether two of them overlap."""
        try:
            rows = await _pbms_rows(
                "select program_mnemonic, description, rpcms_benefit_type, "
                "       rpcms_start_date, rpcms_end_date "
                "from g2p_program_definition "
                "where is_refugee_programme and target_registry = 'refugee_household'")
        except Exception as exc:
            raise AssignmentError(
                "PBMS could not be reached, so whether this would give a household "
                "the same benefit twice cannot be checked. Nothing was enrolled - "
                "try again when PBMS is up.") from exc
        return {r["program_mnemonic"]: {
            "benefit_type": r["rpcms_benefit_type"],
            "benefit_label": _benefit_label(r["rpcms_benefit_type"]),
            "starts": r["rpcms_start_date"].isoformat() if r["rpcms_start_date"] else None,
            "ends": r["rpcms_end_date"].isoformat() if r["rpcms_end_date"] else None,
        } for r in rows}

    async def _enrolled(self, ids: list[str]) -> dict[str, list[str]]:
        """internal_record_id -> the programmes it is in now, sorted."""
        if not ids:
            return {}
        rows = await _registry_rows(
            f"select internal_record_id, programme_code from {ENROLMENTS} "
            f"where status = 'ACTIVE' and internal_record_id = any(:ids) "
            f"order by programme_code", {"ids": list(ids)})
        out: dict[str, list[str]] = {}
        for r in rows:
            out.setdefault(r["internal_record_id"], []).append(r["programme_code"])
        return out

    # =================================================== the household pool
    async def overview(self) -> dict:
        """The numbers the screen opens on."""
        rows = await _registry_rows(
            f"select count(*) as total, "
            f"  count(*) filter (where not {_IN_ANY}) as no_programme, "
            f"  count(*) filter (where {_IN_ANY}) as done, "
            f"  count(*) filter (where h.zone is null "
            f"     or h.geo_lowest_level_value_id is distinct from h.zone) as incomplete, "
            f"  (select count(*) from {ENROLMENTS} e join {HOUSEHOLDS} x "
            f"     on x.internal_record_id = e.internal_record_id "
            f"    and x.record_status = 'ACTIVE' "
            f"   where e.status = 'ACTIVE') as enrolments "
            f"from {HOUSEHOLDS} h where h.record_status = 'ACTIVE'", {})
        row = rows[0] if rows else {}
        return {"total": int(row.get("total") or 0),
                "without_programme": int(row.get("no_programme") or 0),
                "assigned": int(row.get("done") or 0),
                "enrolments": int(row.get("enrolments") or 0),
                "address_incomplete": int(row.get("incomplete") or 0)}

    async def households(self, *, programme_state: str | None = None,
                         location_code: str | None = None,
                         search: str | None = None,
                         min_age: int | None = None, max_age: int | None = None,
                         for_programme: str | None = None,
                         limit: int = PAGE, offset: int = 0) -> dict:
        """The household list the screen reads, with the filters it offers.

        `programme_state` is 'none' (in no programme yet), 'any' (whatever it
        is in) or a programme code (only households enrolled in that one).

        `for_programme` is the programme about to be enrolled in. Households
        already in it are left out (counted in `already_enrolled`); so are
        households outside its target area (counted in `outside_target_area`),
        so the screen can say how many were left out and why. Each household
        then carries `clash`: why enrolling it would give the same benefit
        twice, or null - so the officer sees it before pressing the button.

        Each household carries `programmes` (all it is in), and the partners
        serving it under `served_under`: `for_programme`, else the programme
        being listed, else none.
        """
        where = ["h.record_status = 'ACTIVE'"]
        params: dict = {}
        state = (programme_state or "").strip()
        if state == "none":
            where.append(f"not {_IN_ANY}")
        elif state and state != "any":
            where.append(_IN_ONE.format(p="programme"))
            params["programme"] = state.upper()
        if search:
            where.append("(h.progres_id ilike :q or h.functional_record_id ilike :q)")
            params["q"] = f"%{search.strip()}%"

        geo_sql, geo_params = await self._location_filter(location_code)
        params.update(geo_params)

        # Age is a property of the PEOPLE, not of the household, so it is asked
        # as "has a member in this range" - which is what "a programme for
        # households with an elderly member" actually means.
        age_sql = ""
        if min_age is not None or max_age is not None:
            bounds = []
            if min_age is not None:
                bounds.append("m.age >= :min_age")
                params["min_age"] = int(min_age)
            if max_age is not None:
                bounds.append("m.age <= :max_age")
                params["max_age"] = int(max_age)
            age_sql = (f" and exists (select 1 from {MEMBERS} m "
                       f"  where m.link_internal_record_id = h.internal_record_id "
                       f"    and m.record_status = 'ACTIVE' and "
                       + " and ".join(bounds) + ")")

        clause = " where " + " and ".join(where) + geo_sql + age_sql

        async def count(sql_clause: str) -> int:
            rows = await _registry_rows(
                f"select count(*) as n from {HOUSEHOLDS} h" + sql_clause, params)
            return int(rows[0]["n"] or 0)

        programmes: dict[str, dict] = {}
        target = None
        outside = already = 0
        wanted = (for_programme or "").strip().upper()
        if wanted:
            target = await self._programme(wanted)
            programmes[wanted] = target
            params["wanted"] = wanted
            before = await count(clause)
            clause += " and not " + _IN_ONE.format(p="wanted")
            not_in = await count(clause)
            already = before - not_in
            clause += self._inside_sql("target")
            params["target"] = list(target["target_area_codes"])
        total = await count(clause)
        if wanted:
            outside = not_in - total

        params["limit"] = max(1, min(int(limit or PAGE), MAX_PAGE))
        params["offset"] = max(0, int(offset or 0))
        rows = await _registry_rows(
            f"select h.internal_record_id, h.functional_record_id, h.progres_id, "
            f"       h.household_size, h.number_of_children, "
            f"       h.number_of_elderly_members, h.created_at, "
            f"       h.geo_lowest_level_value_id, h.geo_code_hierarchy_json, "
            f"       h.registered_by_partner, "
            f"       h.region, h.district, h.settlement, h.zone "
            f"from {HOUSEHOLDS} h" + clause
            + " order by h.created_at desc, h.progres_id limit :limit offset :offset",
            params)
        names = await self._location_names(
            [r["geo_lowest_level_value_id"] for r in rows])
        enrolled = await self._enrolled([r["internal_record_id"] for r in rows])

        under = wanted or (state.upper() if state and state not in ("none", "any") else "")
        # Who serves each one: worked out now, never stored (see the docstring).
        serving_error = None
        partners: dict[str, dict] = {}
        terms: dict[str, dict] = {}
        if under and rows:
            try:
                if under not in programmes:
                    programmes.update({p["code"]: p for p in await self.programmes()})
                partners = await self._partners_by_ref()
                if wanted:
                    terms = await self._programme_terms()
            except AssignmentError as exc:
                serving_error = str(exc)
        programme = programmes.get(under) if under else None

        out = []
        for r in rows:
            zone = zone_of(r)
            held = enrolled.get(r["internal_record_id"], [])
            out.append({
                "internal_record_id": r["internal_record_id"],
                "household_ref": r["functional_record_id"],
                "progres_id": r["progres_id"] or r["functional_record_id"],
                "household_size": r["household_size"],
                "number_of_children": r["number_of_children"],
                "number_of_elderly_members": r["number_of_elderly_members"],
                "registered_at": (r["created_at"].isoformat()
                                  if r["created_at"] else None),
                "location_code": r["geo_lowest_level_value_id"],
                "location_name": (names.get(r["geo_lowest_level_value_id"])
                                  or self._derived_place(r)),
                "address_complete": zone is not None,
                "address_stops_at": None if zone else stops_at(r),
                "registered_by": r["registered_by_partner"],
                "programmes": held,
                "clash": benefit_clash(wanted, terms, held) if wanted and terms else None,
                "served_under": under or None,
                "serving_partners": (serving(zone, set(programme["partners"]), partners)
                                     if programme and not serving_error else []),
            })
        return {
            "total": total,
            "shown": len(rows),
            "programme": target,
            "outside_target_area": outside,
            "already_enrolled": already,
            "serving_error": serving_error,
            "households": out,
        }

    @staticmethod
    def _derived_place(row: dict) -> str | None:
        """The flattened location columns, lowest level first. Only a fallback:
        the code resolved against PBMS is the authority."""
        parts = [row.get(k) for k in ("zone", "settlement", "district", "region")]
        named = [p for p in parts if p]
        return " / ".join(named) if named else None

    # =================================================== enrol
    async def assign_programme(self, programme_code: str, household_ids: list[str],
                               assigned_by: str | None = None) -> dict:
        """Enrol these households in this programme.

        Everything that does not depend on the household - the programme is
        active and has a target area - is checked once, before anything is
        written. What IS per household - a full address, inside the target
        area, not already in it, not the same benefit twice - is checked per
        household and skipped with its own reason. No partner is needed: a
        household nobody serves yet is enrolled and said to be waiting for one.
        """
        code = (programme_code or "").strip().upper()
        if not code:
            raise AssignmentError("Choose the programme before enrolling.")
        ids = [i for i in dict.fromkeys(household_ids or []) if i]
        if not ids:
            raise AssignmentError("No household was selected.")

        programme = await self._programme(code)
        terms = await self._programme_terms()
        partners = await self._partners_by_ref()
        return await self._enrol(ids, programme=programme, terms=terms,
                                 partners=partners, assigned_by=assigned_by)

    async def _enrol(self, ids: list[str], *, programme: dict, terms: dict[str, dict],
                     partners: dict[str, dict], assigned_by: str | None) -> dict:
        """Write one enrolment per household that passes, and log each.

        Nothing on the household is corrected: an enrolment is OPM recording a
        decision ABOUT it, so it does not go through the change-request and
        approval machinery that exists to protect the household's own data.
        Only the read-only `programmes` copy on the record is refreshed.
        """
        from ..register_domain.models import G2PRegisterRefugeeHousehold

        code = programme["code"]
        targets = set(programme["target_area_codes"])
        linked = set(programme["partners"])
        area = ", ".join(programme["target_areas"])
        assigned: list[dict] = []
        skipped: list[dict] = []
        now = datetime.now()

        async with _session_maker()() as session:
            rows = (await session.scalars(
                select(G2PRegisterRefugeeHousehold).where(
                    G2PRegisterRefugeeHousehold.internal_record_id.in_(ids)))).all()
            found = {r.internal_record_id: r for r in rows}
            names = await self._location_names(
                [r.geo_lowest_level_value_id for r in rows])
            held = await self._held(session, ids)

            for internal_id in ids:
                household = found.get(internal_id)

                def skip(reason, household=household, internal_id=internal_id):
                    skipped.append({"internal_record_id": internal_id,
                                    "progres_id": household.progres_id if household else None,
                                    "reason": reason})

                if household is None:
                    skip("no longer in the register")
                    continue
                if household.record_status != "ACTIVE":
                    skip(f"record is {(household.record_status or '').lower()}")
                    continue
                zone = zone_of(household)
                if zone is None:
                    skip(f"its address stops at {stops_at(household)}. Record the "
                         f"full address ({SHAPE}) with a change request first")
                    continue
                if not self._inside(household, targets):
                    skip(f"outside {code}'s target area ({area})")
                    continue
                mine = held.get(internal_id, [])
                if code in mine:
                    skip(f"already enrolled in {code}")
                    continue
                clash = benefit_clash(code, terms, mine)
                if clash:
                    skip(clash)
                    continue

                serves = serving(zone, linked, partners)
                session.add(G2PRpcmsProgrammeEnrolment(
                    internal_record_id=internal_id, progres_id=household.progres_id,
                    programme_code=code, status=EnrolmentStatus.ACTIVE,
                    enrolled_by=assigned_by, enrolled_at=now))
                held[internal_id] = sorted([*mine, code])
                household.programmes = ", ".join(held[internal_id])
                session.add(household)
                session.add(G2PRpcmsAssignment(
                    internal_record_id=internal_id,
                    progres_id=household.progres_id,
                    kind=AssignmentKind.PROGRAMME, previous_value=None,
                    new_value=code,
                    # Who served it AT THE TIME, for the trail. Not a decision:
                    # it follows from the zone and is worked out again on read.
                    partner_ref=", ".join(p["partner_ref"] for p in serves) or None,
                    location_code=household.geo_lowest_level_value_id,
                    location_name=names.get(household.geo_lowest_level_value_id),
                    assigned_by=assigned_by, assigned_at=now))
                assigned.append({"internal_record_id": internal_id,
                                 "progres_id": household.progres_id,
                                 "also_in": mine,
                                 "serving_partners": [p["name"] for p in serves]})
            await session.commit()

        without = sum(1 for a in assigned if not a["serving_partners"])
        _logger.info("enrolment programme=%s by %s: %s enrolled (%s with no partner "
                     "yet), %s skipped", code, assigned_by, len(assigned), without,
                     len(skipped))
        return {"kind": AssignmentKind.PROGRAMME, "action": "ENROL", "value": code,
                "assigned": len(assigned), "skipped": len(skipped),
                "in_other_programmes": sum(1 for a in assigned if a["also_in"]),
                "without_partner": without,
                "details": assigned, "not_assigned": skipped,
                "overview": await self.overview()}

    @staticmethod
    async def _held(session, ids: list[str]) -> dict[str, list[str]]:
        """The programmes each household is in, read in the writing session."""
        rows = (await session.execute(
            select(G2PRpcmsProgrammeEnrolment.internal_record_id,
                   G2PRpcmsProgrammeEnrolment.programme_code).where(
                G2PRpcmsProgrammeEnrolment.internal_record_id.in_(ids),
                G2PRpcmsProgrammeEnrolment.status == EnrolmentStatus.ACTIVE))).all()
        out: dict[str, list[str]] = {}
        for internal_id, code in rows:
            out.setdefault(internal_id, []).append(code)
        return {k: sorted(v) for k, v in out.items()}

    # =================================================== withdraw
    async def withdraw_programme(self, programme_code: str, household_ids: list[str],
                                 reason: str, withdrawn_by: str | None = None) -> dict:
        """End these households' enrolment in this programme.

        The enrolment is kept, marked WITHDRAWN with who, when and why; the
        household stays in its other programmes. The programme need not be
        running: a household can be taken out of an ended one too. PBMS stops
        counting it from the next eligibility run.
        """
        from ..register_domain.models import G2PRegisterRefugeeHousehold

        code = (programme_code or "").strip().upper()
        if not code:
            raise AssignmentError("Choose the programme to withdraw from.")
        why = (reason or "").strip()
        if len(why) < 3:
            raise AssignmentError(
                "Say why the households are withdrawn. The reason is kept with "
                "the enrolment and shown in the trail.")
        ids = [i for i in dict.fromkeys(household_ids or []) if i]
        if not ids:
            raise AssignmentError("No household was selected.")

        withdrawn: list[dict] = []
        skipped: list[dict] = []
        now = datetime.now()
        async with _session_maker()() as session:
            enrolments = {e.internal_record_id: e for e in (await session.scalars(
                select(G2PRpcmsProgrammeEnrolment).where(
                    G2PRpcmsProgrammeEnrolment.internal_record_id.in_(ids),
                    G2PRpcmsProgrammeEnrolment.programme_code == code,
                    G2PRpcmsProgrammeEnrolment.status == EnrolmentStatus.ACTIVE))).all()}
            households = {h.internal_record_id: h for h in (await session.scalars(
                select(G2PRegisterRefugeeHousehold).where(
                    G2PRegisterRefugeeHousehold.internal_record_id.in_(ids)))).all()}
            held = await self._held(session, ids)

            for internal_id in ids:
                household = households.get(internal_id)
                enrolment = enrolments.get(internal_id)
                if enrolment is None:
                    skipped.append({"internal_record_id": internal_id,
                                    "progres_id": household.progres_id if household else None,
                                    "reason": f"not enrolled in {code}"})
                    continue
                enrolment.status = EnrolmentStatus.WITHDRAWN
                enrolment.withdrawn_by = withdrawn_by
                enrolment.withdrawn_at = now
                enrolment.withdrawn_reason = why
                session.add(enrolment)
                left = [c for c in held.get(internal_id, []) if c != code]
                if household is not None:
                    household.programmes = ", ".join(left) or None
                    session.add(household)
                session.add(G2PRpcmsAssignment(
                    internal_record_id=internal_id,
                    progres_id=enrolment.progres_id,
                    kind=AssignmentKind.PROGRAMME, previous_value=code, new_value=None,
                    location_code=household.geo_lowest_level_value_id if household else None,
                    assigned_by=withdrawn_by, assigned_at=now, note=why))
                withdrawn.append({"internal_record_id": internal_id,
                                  "progres_id": enrolment.progres_id,
                                  "still_in": left})
            await session.commit()

        _logger.info("withdrawal programme=%s by %s: %s withdrawn, %s skipped (%s)",
                     code, withdrawn_by, len(withdrawn), len(skipped), why)
        return {"kind": AssignmentKind.PROGRAMME, "action": "WITHDRAW", "value": code,
                "withdrawn": len(withdrawn), "skipped": len(skipped),
                "details": withdrawn, "not_withdrawn": skipped,
                "overview": await self.overview()}

    # =================================================== the trail
    async def history(self, internal_record_id: str | None = None,
                      limit: int = 50) -> list[dict]:
        """What was enrolled and withdrawn, most recent first."""
        async with _session_maker()() as session:
            query = select(G2PRpcmsAssignment).order_by(
                G2PRpcmsAssignment.assigned_at.desc())
            if internal_record_id:
                query = query.where(
                    G2PRpcmsAssignment.internal_record_id == internal_record_id)
            rows = (await session.scalars(
                query.limit(max(1, min(int(limit or 50), 500))))).all()
        return [{
            "assignment_id": r.assignment_id,
            "internal_record_id": r.internal_record_id,
            "progres_id": r.progres_id,
            "kind": r.kind,
            "action": ("WITHDRAW" if r.kind == AssignmentKind.PROGRAMME and r.previous_value
                       and not r.new_value else "ENROL" if r.kind == AssignmentKind.PROGRAMME
                       else r.kind),
            "previous_value": r.previous_value,
            "new_value": r.new_value,
            "partner_ref": r.partner_ref,
            "location_name": r.location_name,
            "assigned_by": r.assigned_by,
            "assigned_at": r.assigned_at.isoformat() if r.assigned_at else None,
            "note": r.note,
        } for r in rows]
