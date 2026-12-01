"""Assigning registered households: first to a partner, then to a programme.

WHY THIS IS NOT PART OF THE IMPORT
  A CSV says who the people are and where they live. It cannot say which NGO
  will serve them or under which programme, because that is a coordination
  decision taken by OPM after the file is in - often for part of a file at a
  time, and often for households that arrived through the staff form rather
  than through any file at all. Putting those two choices on the upload forced
  one partner and one programme onto a whole file, which is exactly the thing
  this coordination system exists to stop.

  So the import now ends at ProGres and submission, and the two decisions are
  taken here, over the REGISTER, on screens of their own. The pool a screen
  works over is "every registered household that does not have one yet",
  whatever brought it in.

TWO DECISIONS, IN ORDER
  1. partner    which NGO serves the household. Nothing but the registry's own
                rules apply: the partner must exist, be validated by OPM, have
                a signed MoU, be compliant and hold an unexpired permit.
  2. programme  which PBMS programme it is registered under. Only a programme
                the chosen partner is LINKED to in PBMS, and only for a
                household inside that programme's target area. These are the
                same checks domain_services.check_programme makes - asked here,
                in bulk, before anything is written, instead of one household
                at a time at submission.

  The order matters: the programme list for a household is the list of
  programmes ITS partner serves, so the partner has to be known first.

LOCATION FILTERING, AND WHY IT LOOKS IN BOTH DIRECTIONS
  A household may be recorded at any level of the hierarchy. One CSV gives a
  village, the next gives only the region. A partner works at one place. So
  filtering by a location L must return a household that is

    * at or BELOW L  - L appears in the household's own location chain, and
    * at or ABOVE L  - the household's location is one of L's ancestors, i.e.
                       the household is recorded coarsely and L is inside it.

  Only the first is obvious, and only having the second makes the screen
  usable: with a thousand households recorded at "South Western", a zone
  filter that looked downwards alone would return nothing at all.

NOTHING HERE PAYS ANYBODY. Assigning a household to a programme records the
coordination decision. Entitlements, cycles and disbursement stay in PBMS, and
RPCMS still never approves a payment.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime

from openg2p_fastapi_common.service import BaseService
from sqlalchemy import select

from ..register_domain.services.domain_services import (
    _pbms_rows,
    _registry_rows,
    partner_blockers,
)
from .models import AssignmentKind, G2PRpcmsAssignment

_logger = logging.getLogger("rpcms-assignment")

# The register the two screens work over.
HOUSEHOLDS = "g2p_register_refugee_households"
MEMBERS = "g2p_register_household_members"
PARTNERS = "g2p_register_ngo_partners"

# One screenful. A thousand-household file is paged, never rendered whole.
PAGE = 200
MAX_PAGE = 1000


def _session_maker():
    from openg2p_fastapi_common.context import get_async_session_maker

    return get_async_session_maker()


class AssignmentError(Exception):
    """Refused for a reason the officer can act on. Carries its own words."""


class RpcmsAssignmentService(BaseService):
    """Everything the two assignment screens need. Stateless."""

    # =================================================== reference data
    async def partners(self) -> list[dict]:
        """Every registered partner, with the reason it may not be used.

        A blocked partner is RETURNED, not hidden. "Nile Hope is not in the
        list" sends an officer hunting; "Nile Hope: MoU not signed" sends them
        to the person who can sign it.
        """
        rows = await _registry_rows(
            f"select p.internal_record_id, p.functional_record_id, p.organisation_name, "
            f"       p.validation_status, p.mou_status, p.compliance_status, "
            f"       p.permit_expiry_date, p.geo_lowest_level_value_id, "
            f"       p.operating_region, p.operating_districts, "
            f"       p.operating_settlements, p.operating_zones, "
            f"       (select count(*) from {HOUSEHOLDS} h "
            f"         where h.registered_by_partner = p.functional_record_id "
            f"           and h.record_status = 'ACTIVE') as households "
            f"from {PARTNERS} p where p.record_status = 'ACTIVE' "
            f"order by p.organisation_name", {})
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
                "households": int(row["households"] or 0),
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

    async def _chain_up(self, code: str) -> list[str]:
        """`code` and every ancestor above it, nearest first.

        This is the half of the location filter that looks UPWARDS: a household
        recorded at one of these is recorded coarsely, and the place asked for
        is inside it.
        """
        rows = await _pbms_rows(
            "with recursive up as ("
            "  select id, code, parent_id from g2p_refugee_location where code = $1"
            "  union all"
            "  select l.id, l.code, l.parent_id from g2p_refugee_location l "
            "  join up on l.id = up.parent_id) "
            "select code from up", code)
        return [r["code"] for r in rows]

    async def _location_filter(self, code: str | None) -> tuple[str, dict]:
        """SQL and parameters for "in, or covering, this place". See the module
        docstring. Empty when nothing is being filtered on."""
        if not code:
            return "", {}
        chain = await self._chain_up(code)
        if not chain:
            raise AssignmentError(
                f"'{code}' is not a location PBMS knows, so nothing can be "
                f"filtered by it.")
        return (" and (h.geo_lowest_level_value_id = any(:chain) "
                "      or h.geo_code_hierarchy_json -> 'hierarchy' "
                "         @> cast(:leaf as jsonb)) "), {
            "chain": chain,
            "leaf": json.dumps([{"level_value_id": code}]),
        }

    # =================================================== where a partner works
    async def _partner_area(self, ref: str) -> tuple[str, str, str]:
        """(code, readable name, organisation) of where this partner operates.

        A partner may only be given households INSIDE its operating area: at
        that place or anywhere below it. Not above it - a household recorded
        only as "West Nile" might be anywhere in West Nile, so it is not known
        to be inside a partner that works in Bidibidi. This is the rule the
        programme's target area already applies, and the two use the same
        test (`_inside`).

        Added 25 Nov 2026 after a household in Western region could be given
        to a partner registered in South Western: the screen only pre-filled
        the location filter with the partner's area, and nothing behind it
        checked.
        """
        rows = await _registry_rows(
            f"select organisation_name, geo_lowest_level_value_id from {PARTNERS} "
            f"where functional_record_id = :ref and record_status = 'ACTIVE'",
            {"ref": ref})
        if not rows:
            raise AssignmentError(f"{ref} is not a registered partner.")
        org = rows[0]["organisation_name"] or ref
        code = rows[0]["geo_lowest_level_value_id"]
        if not code:
            raise AssignmentError(
                f"{org} has no operating area recorded, so it cannot be given "
                f"households - there is nowhere they could be inside. Record its "
                f"operating area on the partner record first.")
        name = (await self._location_names([code])).get(code) or code
        return code, name, org

    @staticmethod
    def _inside_sql(param: str) -> str:
        """SQL for "the household is at this place or below it"."""
        return (f" and (h.geo_lowest_level_value_id = :{param} "
                f"      or h.geo_code_hierarchy_json -> 'hierarchy' "
                f"         @> cast(:{param}_leaf as jsonb)) ")

    @staticmethod
    def _inside(household, codes: set) -> bool:
        """Is this household at, or below, one of these places?"""
        chain = {level.get("level_value_id") for level in
                 ((household.geo_code_hierarchy_json or {}).get("hierarchy") or [])}
        if household.geo_lowest_level_value_id:
            chain.add(household.geo_lowest_level_value_id)
        return bool(chain & codes)

    # =================================================== the household pool
    async def overview(self) -> dict:
        """The three numbers the screens open on."""
        rows = await _registry_rows(
            f"select count(*) as total, "
            f"  count(*) filter (where registered_by_partner is null) as no_partner, "
            f"  count(*) filter (where registered_by_partner is not null "
            f"                     and programme_code is null) as no_programme, "
            f"  count(*) filter (where registered_by_partner is not null "
            f"                     and programme_code is not null) as done "
            f"from {HOUSEHOLDS} where record_status = 'ACTIVE'", {})
        row = rows[0] if rows else {}
        return {"total": int(row.get("total") or 0),
                "without_partner": int(row.get("no_partner") or 0),
                "without_programme": int(row.get("no_programme") or 0),
                "assigned": int(row.get("done") or 0)}

    async def households(self, *, partner_ref: str | None = None,
                         unassigned_partner: bool = False,
                         programme_state: str | None = None,
                         location_code: str | None = None,
                         search: str | None = None,
                         min_age: int | None = None, max_age: int | None = None,
                         serving_partner: str | None = None,
                         limit: int = PAGE, offset: int = 0) -> dict:
        """The household list both screens read, with the filters they offer.

        `programme_state` is 'none' (no programme yet), 'any' (whatever it has)
        or a programme code (only households already under that one). The
        default on both screens is the work still to do.

        `serving_partner` keeps only households that partner may take - inside
        its operating area - and counts the rest in `outside_partner_area`, so
        the screen can say how many were left out and why rather than letting
        them disappear without a word.
        """
        where = ["h.record_status = 'ACTIVE'"]
        params: dict = {}
        if unassigned_partner:
            where.append("h.registered_by_partner is null")
        if partner_ref:
            where.append("h.registered_by_partner = :partner")
            params["partner"] = partner_ref
        if programme_state == "none":
            where.append("h.programme_code is null")
        elif programme_state and programme_state != "any":
            where.append("h.programme_code = :programme")
            params["programme"] = programme_state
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
        outside = 0
        area = None
        if serving_partner:
            code, name, org = await self._partner_area(serving_partner.strip().upper())
            area = {"code": code, "name": name, "partner": org}
            before = (await _registry_rows(
                f"select count(*) as n from {HOUSEHOLDS} h" + clause, params))[0]["n"]
            clause += self._inside_sql("area")
            params["area"] = code
            params["area_leaf"] = json.dumps([{"level_value_id": code}])
        total = (await _registry_rows(
            f"select count(*) as n from {HOUSEHOLDS} h" + clause, params))[0]["n"]
        if serving_partner:
            outside = int(before or 0) - int(total or 0)

        params["limit"] = max(1, min(int(limit or PAGE), MAX_PAGE))
        params["offset"] = max(0, int(offset or 0))
        rows = await _registry_rows(
            f"select h.internal_record_id, h.functional_record_id, h.progres_id, "
            f"       h.household_size, h.number_of_children, h.created_at, "
            f"       h.geo_lowest_level_value_id, h.registered_by_partner, "
            f"       h.programme_code, h.region, h.district, h.settlement, h.zone "
            f"from {HOUSEHOLDS} h" + clause
            + " order by h.created_at desc, h.progres_id limit :limit offset :offset",
            params)
        names = await self._location_names(
            [r["geo_lowest_level_value_id"] for r in rows])
        return {
            "total": int(total or 0),
            "shown": len(rows),
            "partner_area": area,
            "outside_partner_area": outside,
            "households": [{
                "internal_record_id": r["internal_record_id"],
                "progres_id": r["progres_id"] or r["functional_record_id"],
                "household_size": r["household_size"],
                "number_of_children": r["number_of_children"],
                "registered_at": (r["created_at"].isoformat()
                                  if r["created_at"] else None),
                "location_code": r["geo_lowest_level_value_id"],
                "location_name": (names.get(r["geo_lowest_level_value_id"])
                                  or self._derived_place(r)),
                "partner_ref": r["registered_by_partner"],
                "programme_code": r["programme_code"],
            } for r in rows],
        }

    @staticmethod
    def _derived_place(row: dict) -> str | None:
        """The flattened location columns, lowest level first. Only a fallback:
        the code resolved against PBMS is the authority."""
        parts = [row.get(k) for k in ("zone", "settlement", "district", "region")]
        named = [p for p in parts if p]
        return " / ".join(named) if named else None

    # =================================================== 1. the partner
    async def assign_partner(self, partner_ref: str, household_ids: list[str],
                             assigned_by: str | None = None) -> dict:
        """Put these households with this partner.

        The partner is checked ONCE for the whole run - whether it may operate
        is a fact about the partner, not about any household. Each household is
        then checked for itself and skipped with its own reason, so one
        withdrawn record never costs the other two hundred and forty-nine.
        """
        ref = (partner_ref or "").strip().upper()
        if not ref:
            raise AssignmentError("Choose the partner to assign these households to.")
        ids = [i for i in (household_ids or []) if i]
        if not ids:
            raise AssignmentError("No household was selected.")

        rows = await _registry_rows(
            f"select organisation_name, validation_status, mou_status, "
            f"       compliance_status, permit_expiry_date from {PARTNERS} "
            f"where functional_record_id = :ref and record_status = 'ACTIVE'",
            {"ref": ref})
        if not rows:
            raise AssignmentError(f"{ref} is not a registered partner.")
        blockers = partner_blockers(rows[0])
        if blockers:
            raise AssignmentError(
                f"{rows[0]['organisation_name'] or ref} may not operate: "
                f"{'; '.join(blockers)}. Nothing was assigned.")

        area_code, area_name, org = await self._partner_area(ref)
        return await self._write(
            ids, kind=AssignmentKind.PARTNER, column="registered_by_partner",
            value=ref, assigned_by=assigned_by,
            areas=[({area_code}, f"outside {org}'s operating area ({area_name})")])

    # =================================================== 2. the programme
    async def programmes_for_partner(self, partner_ref: str) -> list[dict]:
        """The programmes this partner may register households under.

        PBMS owns both the programme and the link, so a screen built from this
        cannot offer a pair that assignment would then refuse. A programme with
        no target area is returned with an empty one and said so: it is a
        programme nobody can be registered under until PBMS is finished.
        """
        ref = (partner_ref or "").strip().upper()
        if not ref:
            return []
        try:
            rows = await _pbms_rows(
                "select distinct p.id, p.program_mnemonic, p.description, "
                "       p.rpcms_start_date, p.rpcms_end_date "
                "from g2p_agency_program_benefit_codes l "
                "join g2p_program_definition p on p.id = l.program_id "
                "join g2p_agency a on a.id = l.agency_id "
                "where a.agency_mnemonic = $1 and p.is_refugee_programme "
                "  and p.target_registry = 'refugee_household' "
                "  and p.program_status = 'ACTIVE' "
                "order by p.program_mnemonic", ref)
            areas = await _pbms_rows(
                "select r.program_id, l.code, l.complete_name "
                "from g2p_refugee_program_location_rel r "
                "join g2p_refugee_location l on l.id = r.location_id "
                "order by l.complete_name")
        except Exception as exc:
            raise AssignmentError(
                "PBMS could not be reached, so the programmes this partner "
                "serves cannot be listed. The programme and the link are "
                "PBMS's to answer, never typed here - try again when PBMS is "
                "up.") from exc

        by_programme: dict[int, list] = {}
        for row in areas:
            by_programme.setdefault(row["program_id"], []).append(row)
        today = datetime.now().date()
        out = []
        for row in rows:
            if row["rpcms_end_date"] and row["rpcms_end_date"] < today:
                continue  # ended: takes no new households
            targets = by_programme.get(row["id"], [])
            out.append({
                "code": row["program_mnemonic"],
                "name": row["description"] or row["program_mnemonic"],
                "starts": (row["rpcms_start_date"].isoformat()
                           if row["rpcms_start_date"] else None),
                "ends": (row["rpcms_end_date"].isoformat()
                         if row["rpcms_end_date"] else None),
                "target_area_codes": [a["code"] for a in targets],
                "target_areas": [a["complete_name"] for a in targets],
            })
        return out

    async def _target_area(self, code: str, partner_ref: str) -> tuple[set, list]:
        """The programme's target area, after checking the partner is linked to
        it. One place, so the screen and the write cannot disagree."""
        options = {p["code"]: p for p in await self.programmes_for_partner(partner_ref)}
        programme = options.get(code)
        if programme is None:
            known = ", ".join(sorted(options)) or "none"
            raise AssignmentError(
                f"{partner_ref} is not linked to {code} in PBMS, or {code} is "
                f"not an active refugee programme. Only a partner linked to the "
                f"programme can register households under it. Linked to "
                f"{partner_ref}: {known}.")
        if not programme["target_area_codes"]:
            raise AssignmentError(
                f"{code} has no target area in PBMS, so no household can be "
                f"registered under it. Set its target area in PBMS first.")
        return set(programme["target_area_codes"]), programme["target_areas"]

    async def assign_programme(self, programme_code: str, partner_ref: str,
                               household_ids: list[str],
                               assigned_by: str | None = None) -> dict:
        """Register these households under this programme.

        Everything that does not depend on the household - the programme is
        active, the partner is linked to it, the partner may operate - is
        checked once, before anything is written. What IS per household, the
        target area, is checked per household and skipped with its own reason.
        """
        code = (programme_code or "").strip().upper()
        ref = (partner_ref or "").strip().upper()
        if not code or not ref:
            raise AssignmentError(
                "Choose the partner and the programme before assigning.")
        ids = [i for i in (household_ids or []) if i]
        if not ids:
            raise AssignmentError("No household was selected.")

        standing = await _registry_rows(
            f"select organisation_name, validation_status, mou_status, "
            f"       compliance_status, permit_expiry_date from {PARTNERS} "
            f"where functional_record_id = :ref and record_status = 'ACTIVE'",
            {"ref": ref})
        if not standing:
            raise AssignmentError(f"{ref} is not a registered partner.")
        blockers = partner_blockers(standing[0])
        if blockers:
            raise AssignmentError(
                f"{standing[0]['organisation_name'] or ref} may not operate: "
                f"{'; '.join(blockers)}. Nothing was assigned.")

        target_codes, target_names = await self._target_area(code, ref)
        # BOTH places must hold: inside the programme's target area, and inside
        # the area of the partner who will serve the household. The second is
        # already true of anything assigned since 25 Nov 2026; it is checked
        # again because a household assigned before then may not be.
        area_code, area_name, org = await self._partner_area(ref)
        return await self._write(
            ids, kind=AssignmentKind.PROGRAMME, column="programme_code",
            value=code, assigned_by=assigned_by, partner_ref=ref,
            areas=[(target_codes, f"outside {code}'s target area "
                                  f"({', '.join(target_names)})"),
                   ({area_code}, f"outside {org}'s operating area ({area_name})")])

    # =================================================== the write
    async def _write(self, ids: list[str], *, kind: str, column: str, value: str,
                     assigned_by: str | None, partner_ref: str | None = None,
                     areas: list[tuple[set, str]] | None = None) -> dict:
        """Set one column on each household, and log what changed.

        The register row is updated in place. That is deliberate and it is the
        pattern this extension already uses for values the registry derives
        rather than a reviewer types (see recompute_composition). An assignment
        is not a correction of what the household told us; it is OPM recording
        a decision about it, so it does not go through the change-request and
        approval machinery that exists to protect the household's own data.
        """
        from ..register_domain.models import G2PRegisterRefugeeHousehold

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

            for internal_id in ids:
                household = found.get(internal_id)
                if household is None:
                    skipped.append({"internal_record_id": internal_id,
                                    "progres_id": None,
                                    "reason": "no longer in the register"})
                    continue
                if household.record_status != "ACTIVE":
                    skipped.append({"internal_record_id": internal_id,
                                    "progres_id": household.progres_id,
                                    "reason": f"record is "
                                              f"{(household.record_status or '').lower()}"})
                    continue

                # Each place the household must be inside: checked per
                # household, so one outside it is named and skipped while the
                # rest still go through.
                outside = next((reason for codes, reason in (areas or [])
                                if not self._inside(household, codes)), None)
                if outside:
                    skipped.append({"internal_record_id": internal_id,
                                    "progres_id": household.progres_id,
                                    "reason": outside})
                    continue

                previous = getattr(household, column)
                if previous == value:
                    skipped.append({"internal_record_id": internal_id,
                                    "progres_id": household.progres_id,
                                    "reason": "already assigned to this one"})
                    continue

                setattr(household, column, value)
                session.add(household)
                session.add(G2PRpcmsAssignment(
                    internal_record_id=internal_id,
                    progres_id=household.progres_id,
                    kind=kind, previous_value=previous, new_value=value,
                    partner_ref=partner_ref or (
                        value if kind == AssignmentKind.PARTNER
                        else household.registered_by_partner),
                    location_code=household.geo_lowest_level_value_id,
                    location_name=names.get(household.geo_lowest_level_value_id),
                    assigned_by=assigned_by, assigned_at=now))
                assigned.append({"internal_record_id": internal_id,
                                 "progres_id": household.progres_id,
                                 "was": previous})
            await session.commit()

        _logger.info("assignment %s=%s by %s: %s assigned, %s skipped",
                     column, value, assigned_by, len(assigned), len(skipped))
        return {"kind": kind, "value": value, "assigned": len(assigned),
                "skipped": len(skipped), "reassigned": sum(
                    1 for a in assigned if a["was"]),
                "details": assigned, "not_assigned": skipped,
                "overview": await self.overview()}

    # =================================================== the trail
    async def history(self, internal_record_id: str | None = None,
                      limit: int = 50) -> list[dict]:
        """What was assigned, most recent first."""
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
            "previous_value": r.previous_value,
            "new_value": r.new_value,
            "partner_ref": r.partner_ref,
            "location_name": r.location_name,
            "assigned_by": r.assigned_by,
            "assigned_at": r.assigned_at.isoformat() if r.assigned_at else None,
        } for r in rows]
