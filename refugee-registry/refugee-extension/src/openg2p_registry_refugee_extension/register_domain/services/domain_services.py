"""Register domain services — the platform's hooks into each RPCMS register.

The platform resolves `G2PRegisterDomainService{Mnemonic}` from this package BY
NAME (G2PRegisterDomainFactory). Without one, approving a change request on that
register fails ("No domain service found for register mnemonic ..."), which is
why every RPCMS register has one here, even if it only builds record names.

Hooks used, and when the platform calls them:

  validate_domain_attributes  every section save (intake form and change request);
                              an error is shown to the user and nothing is saved
  post_ingest                 after an approved intake submission is written to
                              the register (celery ingest worker)
  pre_approve / post_approve  around applying an approved change request

What they enforce:

  NGOPartner        step 3: an approved partner is VALIDATED only if its URSB and
                    NGO Bureau checks passed, otherwise REJECTED with the reason.
                    step 4: "Sign MoU (demo)" is allowed only for a VALIDATED
                    partner, and stamps status, time and signer on approval.
                    Client-supplied values for server-owned fields are dropped.
                    Its address must be full: down to the zone, and that zone
                    must be its own - ONE PARTNER PER ZONE, across all
                    programmes (10 Dec 2026, OPM; zone_holders below).
  RefugeeHousehold  a full address, down to the zone (full_address.py). A
                    household moved by a change request must stay inside the
                    target area of every programme it is enrolled in. No
                    partner is chosen for a household: who serves it follows
                    from its zone (assignment/service.py, 8 Dec 2026).
  HouseholdMember   exactly one head; every member has their own ProGres ID,
                    once; sex, age, relationship valid. Household size and
                    composition are recomputed from the members, and the
                    household's ProGres ID is its head's.

PBMS is read directly (REFUGEE_PBMS_DB_DSN), the same way PBMS reads this
registry. Read-only.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import date, datetime

from openg2p_fastapi_common.context import dbengine
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.services import G2PRegisterDomainService
from sqlalchemy import select, text
from sqlalchemy.orm.attributes import flag_modified

from .full_address import lowest, require_full_address

_logger = logging.getLogger("refugee-domain-services")

PBMS_DSN_ENV = "REFUGEE_PBMS_DB_DSN"
_PBMS_DSN_DEFAULT = "postgresql://pbms_user:pbmspass@refugee-pbms-postgres:5432/pbms"

# Mirrors PERSON_NAME in scripts/generate_register_metadata.py, which checks
# the same thing in the browser. The server is what actually decides.
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'-]{1,59}$")

# "Elderly" for the household's count of older members, which an elderly-support
# or pension programme's eligibility rule reads (number_of_elderly_members).
ELDERLY_AGE = 60
# Mirrors PROGRES_ID in scripts/generate_register_metadata.py.
PROGRES_ID_RE = re.compile(r"^UGA-\d{8}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
SEXES = ("FEMALE", "MALE")
RELATIONSHIPS = ("HEAD", "SPOUSE", "CHILD", "PARENT", "SIBLING", "OTHER_RELATIVE", "NON_RELATIVE")

# Fields a change request may never set directly; see intake_validation.py for
# the same list at intake time. mou_sign_requested is the one way to sign.
PARTNER_CR_SERVER_OWNED = (
    # Shown read-only on the Organisation section since 25 Nov 2026; derived
    # from the URSB number at intake and never changed afterwards.
    "functional_record_id",
    "compliance_status", "ursb_verified", "ursb_check_reference", "ursb_checked_at",
    "ngo_bureau_verified", "ngo_bureau_check_reference", "ngo_bureau_checked_at",
    "permit_expiry_date", "validation_status", "validated_by", "validated_at",
    "validation_note", "mou_status", "mou_signed_at", "mou_signed_by",
    "mou_document_id", "mou_document_sha256",
    # The operating area is a cache of the address (geo_lowest_level_value_id),
    # re-derived on approval below. PBMS and the one-partner-per-zone rule read
    # operating_zones, so a typed value would put a partner somewhere it is not.
    "operating_region", "operating_districts", "operating_settlements", "operating_zones",
    "adapter_mode",
)
# Same rule for a household (intake_validation.HOUSEHOLD_SERVER_OWNED): its
# reference is generated, its ProGres ID and answer are its head's, and the
# region...zone columns are a cache of the address.
HOUSEHOLD_CR_SERVER_OWNED = (
    "functional_record_id", "progres_id",
    "last_auth_outcome", "last_auth_reference", "last_auth_at",
    "region", "district", "settlement", "zone",
)
# And a member: the ProGres answer is the server's, the household's ID its head's.
MEMBER_CR_SERVER_OWNED = (
    "last_auth_outcome", "last_auth_reference", "last_auth_at", "household_progres_id",
)
PARTNER_GEO_COLUMNS = {"region": "operating_region", "district": "operating_districts",
                       "settlement": "operating_settlements", "zone": "operating_zones"}

# A submission still holds the identifiers on it while it waits for approval,
# and after approval until the register has them. Once ingested its intake rows
# stay behind but no longer hold anything: the register does. (Until 17 Dec 2026
# every APPROVED submission held its IDs for ever, so a person removed from one
# household by a change request could never be registered again.)
SUBMISSION_STILL_OPEN = (
    "(s.approval_status = 'PENDING' or (s.approval_status = 'APPROVED' and "
    "coalesce(s.register_ingest_process_status, '') not in ('PROCESSED', 'COMPLETED')))"
)


def _fail(message: str):
    raise G2PRegistryException(
        code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1], message=message)


def _now():
    return datetime.utcnow()


def _join(values) -> str:
    return " ".join(str(v).strip() for v in values if v not in (None, "") and str(v).strip())


async def _registry_rows(sql: str, params: dict) -> list[dict]:
    async with dbengine.get().connect() as conn:
        result = await conn.execute(text(sql), params)
        return [dict(r._mapping) for r in result.all()]


async def _pbms_rows(sql: str, *args) -> list[dict]:
    import asyncpg

    try:
        conn = await asyncpg.connect(os.environ.get(PBMS_DSN_ENV) or _PBMS_DSN_DEFAULT,
                                     timeout=5)
    except Exception as exc:  # noqa: BLE001
        _logger.warning("PBMS not reachable: %s", exc)
        _fail("PBMS cannot be reached, so the programme cannot be checked. Nothing was "
              "saved; try again when PBMS is up.")
    try:
        return [dict(r) for r in await conn.fetch(sql, *args)]
    finally:
        await conn.close()


# THE MoU IS OUT OF THE FLOW (25 Nov 2026, client decision). RPCMS cannot hold
# a signed MoU, so a partner no longer has to have one to operate: OPM
# validation, compliance and a current permit are the whole gate. Nothing about
# the MoU is deleted - the columns, the demo signing (step 4 in
# G2PRegisterDomainServiceNGOPartner) and this check all remain, and the form
# section is only paused (scripts/generate_register_metadata.py). Set this back
# to True to require a signed MoU again; PBMS has the same switch in
# rpcms-pbms/odoo/g2p_refugee_programme/models/rpcms_db.py, and the two must
# agree or a partner PBMS links could not register a single household.
MOU_REQUIRED = False


def partner_blockers(p: dict | None) -> list[str]:
    """Why a partner may not operate. Same rule PBMS applies at linking."""
    if not p:
        return ["not in the registry"]
    out = []
    if (p.get("validation_status") or "PENDING") != "VALIDATED":
        out.append(f"not validated by OPM ({(p.get('validation_status') or 'PENDING').lower()})")
    if MOU_REQUIRED and (p.get("mou_status") or "DRAFT") != "SIGNED":
        out.append(f"MoU not signed ({(p.get('mou_status') or 'DRAFT').lower()})")
    if p.get("compliance_status") != "COMPLIANT":
        out.append(f"compliance {(p.get('compliance_status') or 'not checked').lower()}")
    expiry = p.get("permit_expiry_date")
    if isinstance(expiry, date) and expiry < date.today():
        out.append("NGO Bureau permit expired")
    return out


async def zone_holders(zone: str) -> list[dict]:
    """The partners already working in `zone`.

    ONE PARTNER PER ZONE, ACROSS ALL PROGRAMMES (10 Dec 2026, OPM). Only one
    partner may ever work in a zone, whatever the benefit, so which partner
    serves a household is never in question. Every ACTIVE partner in the
    register holds its zone, except a REJECTED one: it may never operate.
    PBMS applies the same rule when linking (rpcms_db.zone_rivals).
    """
    return await _registry_rows(
        "select internal_record_id, functional_record_id, organisation_name "
        "from g2p_register_ngo_partners where record_status = 'ACTIVE' "
        "and coalesce(validation_status, 'PENDING') <> 'REJECTED' "
        "and :zone in (geo_lowest_level_value_id, operating_zones) "
        "order by organisation_name", {"zone": zone})


async def require_own_zone(record: dict) -> None:
    """Refuse a partner whose zone another partner already works in.

    On registration (every section save, and again before approval) and on a
    change request. The partner's own row is not a rival: an edit that keeps
    its zone passes. Only when the record carries the address at all, and
    after require_full_address, so `geo_lowest_level_value_id` is a zone.
    """
    if not isinstance(record, dict):
        return
    zone = (record.get("geo_lowest_level_value_id") or "").strip()
    if not zone:
        return
    me = {record.get("internal_record_id"), record.get("functional_record_id")} - {None, ""}
    rivals = [r for r in await zone_holders(zone)
              if r["internal_record_id"] not in me and r["functional_record_id"] not in me]
    if not rivals:
        return
    place = lowest(record.get("geo_code_hierarchy_json")).get("level_value_mnemonic") or zone
    names = ", ".join(f"{r['organisation_name']} ({r['functional_record_id']})"
                      for r in rivals)
    _fail(f"{names} already {'works' if len(rivals) == 1 else 'work'} in {place}. Only "
          f"one partner may work in a zone. Choose another zone, or move "
          f"{'that partner' if len(rivals) == 1 else 'them'} out of it first.")


class _RpcmsDomainService(G2PRegisterDomainService):
    """Record names and search text from a few fields; no extra validation."""

    name_keys: tuple[str, ...] = ("functional_record_id",)
    search_keys: tuple[str, ...] = ("functional_record_id",)

    def construct_record_name(self, payload: dict, extra: list[str] = None) -> str:
        return _join([*(extra or []), *(payload.get(k) for k in self.name_keys)])

    def construct_search_text(self, payload: dict, extra: list[str] = None) -> str:
        return _join([*(extra or []), *(payload.get(k) for k in self.search_keys)])

    async def validate_domain_attributes(self, records: list[dict]):
        return None

    async def _payload(self, change_request, session):
        from openg2p_registry_core.models import G2PRegisterChangeRequestPayload

        return (await session.execute(select(G2PRegisterChangeRequestPayload).where(
            G2PRegisterChangeRequestPayload.change_request_id == change_request.change_request_id
        ))).scalar()

    async def _drop_server_owned(self, change_request, session, fields) -> list[dict]:
        """Drop client values for server-owned fields from an approved change
        before it is applied. Returns the payload items that will be applied."""
        payload = await self._payload(change_request, session)
        if not payload or not payload.change_payload:
            return []
        applied, changed = [], False
        for item in payload.change_payload:
            if not isinstance(item, dict) or item.get("edit_action") in ("DELETE", "NO_CHANGE"):
                continue
            applied.append(item)
            for key in fields:
                if key in item:
                    item.pop(key)
                    changed = True
        if changed:
            _logger.info("change %s: dropped server-owned fields",
                         change_request.change_request_id)
        flag_modified(payload, "change_payload")
        session.add(payload)
        return applied


def rederive_location(row, mapping: dict[str, str] | None = None) -> None:
    """Refresh a row's cached location columns from its address after a change
    request. Intake fills them (intake_validation._derive_location); without
    this a household or partner that MOVED kept its old region...zone."""
    from .geo_derivation import GeoDerivationService

    hierarchy = getattr(row, "geo_code_hierarchy_json", None)
    if not hierarchy:
        return
    for level, value in GeoDerivationService.flatten(hierarchy).items():
        column = mapping.get(level) if mapping is not None else level
        if column and hasattr(row, column):
            setattr(row, column, value)


# =============================================================== NGO partner
class G2PRegisterDomainServiceNGOPartner(_RpcmsDomainService):
    name_keys = ("organisation_name",)
    search_keys = ("functional_record_id", "organisation_name", "ursb_registration_no",
                   "ngo_bureau_permit_no")

    async def validate_domain_attributes(self, records: list[dict]):
        for record in records or []:
            if not isinstance(record, dict):
                continue
            await require_full_address(record, "The partner")
            await require_own_zone(record)
            for field, label in (("country_director", "country director"),
                                 ("contact_person", "contact person")):
                value = (record.get(field) or "").strip()
                if value and not NAME_RE.match(value):
                    _fail(f"'{value}' does not look like a person's name. The {label} "
                          "takes letters only - no digits. Spaces, hyphens and "
                          "apostrophes are allowed.")
            email = (record.get("contact_email") or "").strip()
            if email and not EMAIL_RE.match(email):
                _fail(f"'{email}' is not an email address. It should look like "
                      "name@example.org.")
            name = (record.get("organisation_name") or "").strip()
            if name and len(name) < 3:
                _fail("The organisation name is too short.")

        for record in records or []:
            if not isinstance(record, dict) or not record.get("mou_sign_requested"):
                continue
            rid = record.get("internal_record_id")
            current = None
            if rid:
                rows = await _registry_rows(
                    "select organisation_name, validation_status, mou_status "
                    "from g2p_register_ngo_partners where internal_record_id = :rid",
                    {"rid": rid})
                current = rows[0] if rows else None
            if not current:
                _fail("An MoU can be signed only after the partner is registered and "
                      "validated by OPM.")
            if (current["validation_status"] or "PENDING") != "VALIDATED":
                _fail(f"{current['organisation_name']} is not validated by OPM "
                      f"({(current['validation_status'] or 'PENDING').lower()}): only a "
                      "validated partner can sign an MoU.")
            if current["mou_status"] == "SIGNED":
                _fail(f"The MoU with {current['organisation_name']} is already signed.")

    async def post_ingest(self, register_id: str, register_row, session):
        """Step 3. The intake submission was APPROVED by an OPM reviewer.

        The reviewer saw the URSB / NGO Bureau evidence on the submission. An
        approved partner whose checks passed is VALIDATED. One whose checks
        failed is recorded REJECTED with the reason: the checks, not the click,
        decide whether a partner may operate. (A submission the reviewer
        rejects never reaches the register at all.)
        """
        row = register_row
        row.validated_by = row.last_approved_by
        row.validated_at = row.last_approved_at or _now()
        if row.compliance_status == "COMPLIANT":
            row.validation_status = "VALIDATED"
            row.validation_note = "Approved by OPM with the URSB and NGO Bureau checks passed."
        else:
            row.validation_status = "REJECTED"
            row.validation_note = (
                f"Approved into the register, but the URSB / NGO Bureau checks say "
                f"{row.compliance_status}: OPM validation is not granted.")
        row.mou_status = row.mou_status or "DRAFT"
        session.add(row)
        _logger.info("partner %s ingested -> %s", row.functional_record_id, row.validation_status)

    async def pre_approve(self, change_request, session):
        """Drop server-owned fields from the change before it is applied."""
        await self._drop_server_owned(change_request, session, PARTNER_CR_SERVER_OWNED)

    async def post_approve(self, change_request, session):
        """Step 4 (demo signing): stamp the MoU SIGNED when the change asked for it."""
        from ..models import G2PRegisterNGOPartner

        row = await session.get(G2PRegisterNGOPartner, change_request.internal_record_id)
        if row is None:
            return
        # A partner that moved works in its new zone, for PBMS too.
        rederive_location(row, PARTNER_GEO_COLUMNS)
        session.add(row)
        if not row.mou_sign_requested:
            return
        row.mou_sign_requested = False
        if row.validation_status == "VALIDATED" and row.mou_status != "SIGNED":
            today = date.today()
            row.mou_status = "SIGNED"
            row.mou_signed_at = _now()
            row.mou_signed_by = change_request.approved_by or change_request.created_by
            row.mou_reference = row.mou_reference or f"OPM/DoR/{row.functional_record_id}/{today.year}"
            row.mou_valid_from = row.mou_valid_from or today
            row.mou_valid_to = row.mou_valid_to or today.replace(year=today.year + 1)
            _logger.info("MoU signed for %s by %s", row.functional_record_id, row.mou_signed_by)
        session.add(row)


# ========================================================= refugee household
class G2PRegisterDomainServiceRefugeeHousehold(_RpcmsDomainService):
    # Named by the head's ProGres ID; its reference is HH-<year>-<number>.
    name_keys = ("progres_id",)
    search_keys = ("functional_record_id", "progres_id", "programmes", "zone")

    async def validate_domain_attributes(self, records: list[dict]):
        # A household is registered WITHOUT a programme: it is enrolled
        # afterwards, on the Assign households screen (../../assignment/
        # service.py), which runs check_programme. No partner is chosen here
        # either: who serves a household follows from its zone, which is why
        # the address must be full.
        for record in records or []:
            if not isinstance(record, dict):
                continue
            await require_full_address(record, "The household")
            await self.check_enrolments_still_fit(record)

    async def check_enrolments_still_fit(self, record: dict) -> None:
        """A household that MOVES must stay inside the target area of every
        programme it is enrolled in (8 Dec 2026: there may be several).

        Only for a record of a household already in the register (a change
        request), and only for programmes still running: an enrolment in an
        ended programme does not hold a household where it was.
        """
        internal_id = record.get("internal_record_id")
        location = record.get("geo_lowest_level_value_id")
        if not internal_id or not location:
            return
        enrolled = await _registry_rows(
            "select programme_code from g2p_rpcms_programme_enrolments "
            "where internal_record_id = :id and status = 'ACTIVE' "
            "order by programme_code", {"id": internal_id})
        for row in enrolled:
            await self.check_programme({"programme_code": row["programme_code"],
                                        "geo_lowest_level_value_id": location},
                                       running_only=True)

    async def check_programme(self, record: dict, running_only: bool = False) -> None:
        """Under an active programme, inside the programme's target area.

        Until 8 Dec 2026 this also asked for the partner registering the
        household, linked to the programme. A partner is no longer chosen for
        a household: the partners linked to the programme who work in its zone
        serve it, and a programme may take a household before any does.
        """
        code = (record.get("programme_code") or "").strip()
        if not code:
            _fail("Choose the programme the household is registered under.")

        programmes = await _pbms_rows(
            "select id, program_status, rpcms_start_date, rpcms_end_date "
            "from g2p_program_definition where program_mnemonic = $1 "
            "and target_registry = 'refugee_household'", code)
        if not programmes:
            if running_only:
                return
            _fail(f"{code} is not a refugee programme in PBMS.")
        prog = programmes[0]
        today = date.today()
        ended = prog["rpcms_end_date"] and prog["rpcms_end_date"] < today
        if running_only and (prog["program_status"] != "ACTIVE" or ended):
            return  # an enrolment in a finished programme holds nobody in place
        if prog["program_status"] != "ACTIVE":
            _fail(f"{code} is {prog['program_status'].lower()} and takes no new households.")
        if ended:
            _fail(f"{code} ended on {prog['rpcms_end_date']}.")

        location = record.get("geo_lowest_level_value_id")
        if location:
            inside = await _pbms_rows(
                "with recursive up as ("
                "  select id, code, parent_id from g2p_refugee_location where code = $1"
                "  union all select l.id, l.code, l.parent_id from g2p_refugee_location l"
                "  join up on l.id = up.parent_id) "
                "select 1 from up join g2p_refugee_program_location_rel r "
                "on r.location_id = up.id where r.program_id = $2 limit 1",
                location, prog["id"])
            if not inside:
                areas = await _pbms_rows(
                    "select l.complete_name from g2p_refugee_location l "
                    "join g2p_refugee_program_location_rel r on r.location_id = l.id "
                    "where r.program_id = $1 order by l.complete_name", prog["id"])
                where = ", ".join(a["complete_name"] for a in areas) or "nowhere yet"
                if running_only:
                    _fail(f"The household is enrolled in {code}, and that location "
                          f"is outside its target area ({where}). Withdraw it from "
                          f"{code} on the Assign households screen first, or keep "
                          f"it inside.")
                _fail(f"That location is outside {code}'s target area. "
                      f"{code} covers: {where}.")

    async def post_ingest(self, register_id: str, register_row, session):
        await recompute_composition(register_row.internal_record_id, session)

    async def pre_approve(self, change_request, session):
        """A change request may not type the reference, the head's ProGres ID
        or answer, or the cached region...zone (intake strips the same)."""
        await self._drop_server_owned(change_request, session, HOUSEHOLD_CR_SERVER_OWNED)

    async def post_approve(self, change_request, session):
        """A household that moved is recorded in its new region...zone."""
        from ..models import G2PRegisterRefugeeHousehold

        row = await session.get(G2PRegisterRefugeeHousehold, change_request.internal_record_id)
        if row is not None:
            rederive_location(row)
            session.add(row)


# =========================================================== household member
class G2PRegisterDomainServiceHouseholdMember(_RpcmsDomainService):
    name_keys = ("member_name",)
    search_keys = ("household_progres_id", "individual_progres_id", "member_name")

    async def validate_domain_attributes(self, records: list[dict]):
        members = [r for r in records or [] if isinstance(r, dict)]
        if not members:
            return
        heads = 0
        seen: dict[tuple, str] = {}
        ids: dict[str, str] = {}
        for i, m in enumerate(members, start=1):
            name = (m.get("member_name") or "").strip()
            if not name:
                _fail(f"Member {i} has no name.")
            # EVERY MEMBER HAS THEIR OWN PROGRES ID (8 Dec 2026). A person
            # without one is not registered: there is nothing to authenticate
            # them by, and RPCMS records assistance per authenticated person.
            individual = (m.get("individual_progres_id") or "").strip().upper()
            if not individual:
                _fail(f"{name} has no ProGres ID. Every member needs their own; a "
                      "person without one cannot be registered. Remove them from "
                      "the list, or enter their ID.")
            if not PROGRES_ID_RE.match(individual):
                _fail(f"{name}'s ProGres ID '{individual}' is not one. A ProGres ID "
                      "looks like UGA-00600001: UGA- and eight digits.")
            if individual in ids:
                _fail(f"{ids[individual]} and {name} have the same ProGres ID, "
                      f"{individual}. Each person has their own.")
            ids[individual] = name
            if not NAME_RE.match(name):
                _fail(f"'{name}' does not look like a name. Letters only - no digits. "
                      "Spaces, hyphens and apostrophes are allowed, for example "
                      "O'Brien or Abdul-Rahman.")
            if (m.get("sex") or "") not in SEXES:
                _fail(f"Choose the sex of {name}.")
            try:
                age = int(m.get("age"))
            except (TypeError, ValueError):
                _fail(f"Give the age of {name} in whole years.")
            if not 0 <= age <= 120:
                _fail(f"{name}'s age must be between 0 and 120.")
            rel = m.get("relationship_to_head") or ""
            if rel not in RELATIONSHIPS:
                _fail(f"Choose how {name} is related to the head of household.")
            heads += rel == "HEAD"

            # THE SAME PERSON TWICE. Two people in one household really can
            # share a name - a child named after a parent - so the name alone
            # is not enough to call it a duplicate. The same name AND the same
            # age AND the same sex is a row entered twice.
            key = (" ".join(name.lower().split()), age, m.get("sex"))
            if key in seen:
                _fail(f"{name} is listed twice: member {seen[key]} and member {i} have the "
                      f"same name, age and sex. Remove one, or correct the details if "
                      f"these are two different people.")
            seen[key] = str(i)
        if heads != 1:
            _fail("Exactly one member must be the head of household."
                  + (" None is marked as the head." if heads == 0
                     else f" {heads} members are marked as the head."))

    async def post_ingest(self, register_id: str, register_row, session):
        if register_row.link_internal_record_id:
            await recompute_composition(register_row.link_internal_record_id, session)

    # ---------------------------------------------- the members list changes
    # Intake authenticates every member with ProGres and refuses a person
    # already registered (intake_validation._verify_members); post_ingest
    # counts the household. Until 17 Dec 2026 a CHANGE REQUEST to the members
    # list did neither: a member added or re-identified was never asked of
    # ProGres or checked against other households, and the household kept the
    # size and counts PBMS multiplies entitlements by - so a programme paid per
    # child could split three children's amount between two.

    async def pre_approve(self, change_request, session):
        """Each new or re-identified member authenticates with ProGres and is
        not registered anywhere else, or the change is not applied."""
        from ..models import G2PRegisterHouseholdMember
        from .intake_validation import G2PRefugeeIntakeFormDataService, _naive

        payload = await self._payload(change_request, session)
        items = [i for i in (payload.change_payload or []) if isinstance(i, dict)] \
            if payload else []
        leaving = {i.get("internal_record_id") for i in items
                   if i.get("edit_action") == "DELETE" and i.get("internal_record_id")}
        household = change_request.internal_record_id
        answers: dict[str, tuple] = {}
        for item in await self._drop_server_owned(change_request, session,
                                                  MEMBER_CR_SERVER_OWNED):
            individual = (item.get("individual_progres_id") or "").strip().upper()
            if not individual:
                continue  # validate_domain_attributes names the person
            item["individual_progres_id"] = individual
            rid = item.get("internal_record_id")
            current = await session.get(G2PRegisterHouseholdMember, rid) if rid else None
            if current is not None and (current.individual_progres_id or "").upper() == individual:
                continue  # the same person, already authenticated
            name = (item.get("member_name") or (current.member_name if current else "")
                    or "this member").strip()
            await self._refuse_if_registered(individual, name, household,
                                             leaving | ({rid} if rid else set()), session)
            result = await G2PRefugeeIntakeFormDataService._authenticate(
                individual, f"{name}'s ProGres ID")
            # Stamped on the row in post_approve: the payload is JSON, and the
            # platform does not turn a string back into a timestamp on UPDATE.
            answers[individual] = (result.outcome, result.reference,
                                   _naive(result.authenticated_at))
            _logger.info("change %s: ProGres authenticated member %s ref=%s",
                         change_request.change_request_id, individual, result.reference)
        change_request._rpcms_progres_answers = answers

    @staticmethod
    async def _refuse_if_registered(individual: str, name: str, household: str | None,
                                    leaving: set, session) -> None:
        """The person is not a member of another household, the head of a
        household registered before members had IDs, or on a submission that
        is still open. A row this same change removes does not count."""
        leaving_rows = [str(r) for r in leaving] or [""]
        member = (await session.execute(text(
            "select coalesce(household_progres_id, '(unknown)') from "
            "g2p_register_household_members where individual_progres_id = :v "
            "and record_status = 'ACTIVE' "
            "and internal_record_id::text <> all(cast(:leaving as text[])) limit 1"),
            {"v": individual, "leaving": leaving_rows})).first()
        head = (await session.execute(text(
            "select functional_record_id from g2p_register_refugee_households "
            "where progres_id = :v and record_status = 'ACTIVE' "
            "and internal_record_id::text <> :hh limit 1"),
            {"v": individual, "hh": str(household or "")})).first()
        if member or head:
            where = f"a member of household {member[0]}" if member else head[0]
            _fail(f"{name}'s ProGres ID {individual} is already registered as {where}. "
                  "Each person may be registered once: remove them from that household "
                  "first. Nothing was changed.")
        pending = (await session.execute(text(
            "select s.application_reference from g2p_intake_form_submissions s "
            "join g2p_intake_form_household_members f on f.submission_id = s.submission_id "
            f"where f.individual_progres_id = :v and {SUBMISSION_STILL_OPEN} "
            "union all select s.application_reference from g2p_intake_form_submissions s "
            "join g2p_intake_form_refugee_households f on f.submission_id = s.submission_id "
            f"where f.progres_id = :v and {SUBMISSION_STILL_OPEN} limit 1"),
            {"v": individual})).first()
        if pending:
            _fail(f"{name}'s ProGres ID {individual} is on submission {pending[0]}, which "
                  "is not in the register yet. Finish or reject that one first. Nothing "
                  "was changed.")

    async def post_approve(self, change_request, session):
        """Stamp the ProGres answers, then count the household again from the
        members it now has."""
        from ..models import G2PRegisterHouseholdMember

        payload = await self._payload(change_request, session)
        items = [i for i in (payload.change_payload or []) if isinstance(i, dict)] \
            if payload else []
        household = change_request.internal_record_id or next(
            (i["link_internal_record_id"] for i in items if i.get("link_internal_record_id")),
            None)
        if not household:
            return
        await session.flush()  # the added, changed and removed rows
        members = (await session.scalars(select(G2PRegisterHouseholdMember).where(
            G2PRegisterHouseholdMember.link_internal_record_id == household,
            G2PRegisterHouseholdMember.record_status == "ACTIVE"))).all()
        if not members and any(i.get("edit_action") == "DELETE" for i in items):
            _fail("This change removes every member, the head too. A household keeps its "
                  "head; withdraw the household instead. Nothing was changed.")
        answers = getattr(change_request, "_rpcms_progres_answers", None) or {}
        for m in members:
            answer = answers.get((m.individual_progres_id or "").upper())
            if answer:
                m.last_auth_outcome, m.last_auth_reference, m.last_auth_at = answer
                session.add(m)
        await recompute_composition(household, session)


async def recompute_composition(household_internal_id: str, session) -> None:
    """Household size and composition come from the members listed.

    Runs after the household and after each member is ingested, so it is right
    whichever order the platform writes them in. With no members (a household
    registered before members existed) the entered counts are left alone.
    Only members in the register are counted, and a person without a ProGres
    ID never gets there.
    """
    from ..models import G2PRegisterHouseholdMember, G2PRegisterRefugeeHousehold

    household = await session.get(G2PRegisterRefugeeHousehold, household_internal_id)
    if household is None:
        return
    members = (await session.scalars(select(G2PRegisterHouseholdMember).where(
        G2PRegisterHouseholdMember.link_internal_record_id == household_internal_id,
        G2PRegisterHouseholdMember.record_status == "ACTIVE"))).all()
    if not members:
        return
    household.household_size = len(members)
    household.number_of_children = sum(1 for m in members if (m.age or 0) < 18)
    household.number_of_female_members = sum(1 for m in members if m.sex == "FEMALE")
    household.number_of_male_members = sum(1 for m in members if m.sex == "MALE")
    household.number_of_elderly_members = sum(
        1 for m in members if (m.age or 0) >= ELDERLY_AGE)
    household.number_of_adult_members = sum(1 for m in members if (m.age or 0) >= 18)
    # The household's ProGres ID is its head's own (since 8 Dec 2026). A
    # household registered before members had IDs keeps the one it was given.
    head = next((m for m in members
                 if m.relationship_to_head == "HEAD" and m.individual_progres_id), None)
    if head is not None:
        household.progres_id = head.individual_progres_id
        # The household's ProGres answer is its head's, as it always was.
        if head.last_auth_outcome:
            household.last_auth_outcome = head.last_auth_outcome
            household.last_auth_reference = head.last_auth_reference
            household.last_auth_at = head.last_auth_at
    for m in members:
        m.household_progres_id = household.progres_id
    session.add(household)


# ====================================================== the remaining registers
class G2PRegisterDomainServiceAssistanceLedger(_RpcmsDomainService):
    name_keys = ("household_progres_id", "assistance_type", "cycle_code")
    search_keys = ("functional_record_id", "household_progres_id", "assistance_type", "cycle_code")


class G2PRegisterDomainServiceAssistanceReferral(_RpcmsDomainService):
    name_keys = ("household_progres_id",)
    search_keys = ("functional_record_id", "household_progres_id")


class G2PRegisterDomainServiceSelfRelianceSurvey(_RpcmsDomainService):
    name_keys = ("household_progres_id", "survey_round")
    search_keys = ("household_progres_id", "survey_round")


class G2PRegisterDomainServiceIdRenewalRequest(_RpcmsDomainService):
    name_keys = ("household_progres_id",)
    search_keys = ("household_progres_id",)
