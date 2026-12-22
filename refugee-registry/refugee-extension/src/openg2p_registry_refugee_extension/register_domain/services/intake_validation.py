"""External verification, run when an intake form section is saved.

WHY HERE AND NOT IN THE PLATFORM'S REGISTRANT AUTHENTICATION
  The platform ships `g2p_registrant_authentication_providers`, which looks
  like the natural home for ProGres. It is not. That model is strictly
  OIDC-shaped — authorization_endpoint, token_endpoint, userinfo_endpoint,
  client_secret, oauth_callback_url — and its
  `_create_pending_crs_from_userinfo` pulls PROFILE CLAIMS out of userinfo to
  build change requests. That is eKYC.

  ProGres v4 answers one question with Yes/No, a reference and a time, and
  returns no profile at all, because refugees have not consented to their
  ProGres data being shared. Driving it through an OIDC/eKYC flow would fight
  the core design rule of this system.

  So verification runs at the intake hook instead, the same place
  farmer-registry puts its own submission validation
  (`G2PFarmerIntakeFormDataService`). The override is registered ahead of the
  core service in the component registry, because `get_component()` returns
  the FIRST registered instance of the class.

WHAT IT CHECKS
  HouseholdMember   EVERY member's own ProGres ID authenticates (MOCK
                    ProGres v4), and is not registered or pending elsewhere.
                    An unknown or inactive ID is REJECTED at save: a person
                    without an ID that authenticates is not registered.
  RefugeeHousehold  is given its own reference, HH-<year>-<number>
                    (household_ids.py), and takes its head's ProGres ID from
                    the members list. Neither is typed: both are server-owned.
                    Until 8 Dec 2026 the household carried ONE ProGres ID, the
                    head's, typed on an Identity section, and that ID was also
                    its reference.
  NGOPartner        URSB registration and the NGO Bureau permit
                    (MOCK URSB, MOCK NGO Bureau). Both outcomes, their
                    references and the adapter mode are stored, and
                    compliance_status is derived. A failing check does NOT
                    block the draft: a partner that fails is a real case OPM
                    must see and record, not an input error.

  The difference is deliberate. A refugee ID that does not authenticate means
  the person cannot be served, so there is nothing to record. A partner that
  fails compliance is a record OPM wants to keep.
"""

import logging
from datetime import date, datetime, timezone

from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.services.intake_form_data_service import (
    G2PIntakeFormDataService,
)

from ...connectors.factory import get_connector, is_mock
from ..models.enums import (
    AdapterModeEnum,
    AuthOutcomeEnum,
    ComplianceStatusEnum,
    MoUStatusEnum,
    ValidationStatusEnum,
)
from .domain_services import SUBMISSION_STILL_OPEN
from .geo_derivation import GeoDerivationService

_logger = logging.getLogger("refugee-intake-validation")

REFUGEE_HOUSEHOLD = "RefugeeHousehold"
NGO_PARTNER = "NGOPartner"

# SERVER-OWNED FIELDS. The form shows them read-only or disabled, but a browser
# can still post anything, and the platform UI used to leave them editable (see
# `section-editable` in scripts/generate_register_metadata.py). Whatever the
# client sends for these is DISCARDED before the record is stored; the values
# come from the external checks, from the reviewer, or from MoU signing.
PARTNER_SERVER_OWNED = (
    # The partner reference is shown on the Organisation section (read-only)
    # since 25 Nov 2026. It is DERIVED from the URSB number below, never typed:
    # a blank posted back by that read-only box must not land on top of it.
    "functional_record_id",
    "compliance_status",
    "ursb_verified", "ursb_check_reference", "ursb_checked_at",
    "ngo_bureau_verified", "ngo_bureau_check_reference", "ngo_bureau_checked_at",
    "permit_expiry_date",
    "validation_status", "validated_by", "validated_at", "validation_note",
    "mou_status", "mou_signed_at", "mou_signed_by", "mou_sign_requested",
    "mou_document_id", "mou_document_sha256",
    "operating_region", "operating_districts", "operating_settlements", "operating_zones",
    "adapter_mode",
)
HOUSEHOLD_SERVER_OWNED = (
    "last_auth_outcome", "last_auth_reference", "last_auth_at",
    "region", "district", "settlement", "zone",
    # Since 8 Dec 2026: the reference is generated, and the ProGres ID is the
    # head's, taken from the members list. The Identity section that typed it
    # is shown on the saved record only.
    "progres_id", "functional_record_id",
)
HOUSEHOLD_MEMBER = "HouseholdMember"
MEMBER_SERVER_OWNED = (
    "last_auth_outcome", "last_auth_reference", "last_auth_at",
    "household_progres_id",
)

# Partner geo levels -> the operating-area columns they fill.
PARTNER_GEO_COLUMNS = {
    "region": "operating_region",
    "district": "operating_districts",
    "settlement": "operating_settlements",
    "zone": "operating_zones",
}


async def _already_used(register_table: str, intake_table: str, column: str,
                        value: str, label: str, submission_id,
                        ref_sql: str = "functional_record_id") -> None:
    """Refuse an identifier that is already registered, or already on another
    submission waiting for approval.

    The database enforces uniqueness anyway (functional_record_id is UNIQUE),
    but it surfaces as `SYS-ERR-001 - UNEXPECTED_ERROR` on a later click, which
    tells a data clerk nothing. Checking here names the record and the field.
    Table and column names are fixed by the callers below, never user input.
    """
    from openg2p_fastapi_common.context import dbengine
    from sqlalchemy import text

    async with dbengine.get().connect() as conn:
        live = (await conn.execute(text(
            f"select {ref_sql} from {register_table} "  # noqa: S608
            f"where {column} = :v and record_status = 'ACTIVE' limit 1"),
            {"v": value})).first()
        if live:
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1],
                message=f"{label} {value} is already registered as {live[0]}. "
                        f"Each {label} may be registered once.")
        pending = (await conn.execute(text(
            "select s.application_reference, s.draft_status "
            "from g2p_intake_form_submissions s "
            f"join {intake_table} f on f.submission_id = s.submission_id "  # noqa: S608
            f"where f.{column} = :v and s.submission_id::text <> :sid "
            f"  and {SUBMISSION_STILL_OPEN} "
            "order by s.draft_status desc limit 1"),
            {"v": value, "sid": str(submission_id or "")})).first()
        if pending:
            reference, draft_status = pending
            detail = (f"an unfinished form ({reference}). Open that one, or delete it "
                      f"and start again"
                      if draft_status == "DRAFT"
                      else f"submission {reference}, which is waiting for approval. "
                           f"Finish or reject that one first")
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1],
                message=f"{label} {value} is already on {detail}.")


def _unreachable(service: str):
    """A check that could not be made is not a check that failed. Until 17 Dec
    2026 an unreachable URSB or NGO Bureau saved the partner NON_COMPLIANT, and
    its approval then REJECTED it for good. Now nothing is saved, as for ProGres."""
    raise G2PRegistryException(
        code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1],
        message=(f"{service} could not be reached, so the partner's registration cannot "
                 "be checked. The partner has NOT been saved; try again when it is up."))


async def _free_partner_reference(ursb_no: str, submission_id) -> str:
    """PRT- and the last six digits of the URSB number, as always - unless
    another partner already has that reference (two URSB numbers can end the
    same way), then the shortest longer tail that is free, up to the whole
    number. Before 17 Dec 2026 the clash surfaced as SYS-ERR at approval.

    A REJECTED registration gives its reference up: the partner was never
    registered, and the new registration (Correct and resubmit, or typed in
    again) keeps "PRT + last six digits". Only that column of the rejected row
    is cleared. Until 22 Dec 2026 a rejected row's reference was treated as
    free but left in place, so the UNIQUE index refused the new one."""
    from openg2p_fastapi_common.context import dbengine
    from sqlalchemy import text

    digits = "".join(ch for ch in ursb_no if ch.isalnum()) or ursb_no
    candidates = [f"PRT-{digits[-n:]}" for n in range(6, len(digits) + 1)] or [f"PRT-{digits}"]
    async with dbengine.get().connect() as conn:
        for ref in candidates:
            # Every row the UNIQUE indexes see - not only the open ones.
            holders = (await conn.execute(text(
                "select 'registered', null from g2p_register_ngo_partners "
                "where functional_record_id = :r "
                "union all select case when s.approval_status = 'REJECTED' then 'rejected' "
                "else 'open' end, s.submission_id::text from g2p_intake_form_ngo_partners f "
                "join g2p_intake_form_submissions s on s.submission_id = f.submission_id "
                "where f.functional_record_id = :r and s.submission_id::text <> :sid"),
                {"r": ref, "sid": str(submission_id or "")})).all()
            if not holders:
                return ref
            if all(holder == "rejected" for holder, _ in holders):
                await conn.execute(text(
                    "update g2p_intake_form_ngo_partners f set functional_record_id = null "
                    "from g2p_intake_form_submissions s "
                    "where s.submission_id = f.submission_id and f.functional_record_id = :r "
                    "and s.approval_status = 'REJECTED'"), {"r": ref})
                await conn.commit()
                _logger.info("partner reference %s released by a rejected registration", ref)
                return ref
    return candidates[-1]  # the whole number: unique, as URSB numbers are


def _strip(record: dict, fields) -> list[str]:
    """Drop client-supplied values for server-owned fields. Returns what was dropped."""
    dropped = [f for f in fields if f in record]
    for f in dropped:
        record.pop(f, None)
    return dropped


def _derive_location(record: dict, mapping: dict[str, str] | None = None) -> None:
    """Fill the location CODE columns from the geo hierarchy the form picked."""
    if "geo_code_hierarchy_json" not in record:
        return
    flat = GeoDerivationService.flatten(record.get("geo_code_hierarchy_json"))
    for level, value in flat.items():
        if mapping is None:
            record[level] = value
        elif level in mapping:
            record[mapping[level]] = value


def _naive(dt):
    """The platform's timestamp columns are TIMESTAMP WITHOUT TIME ZONE; the
    connectors return tz-aware UTC."""
    if dt is None:
        return None
    return dt.replace(tzinfo=None) if dt.tzinfo is not None else dt


def _mode(result) -> str:
    return (AdapterModeEnum.MOCK if getattr(result, "is_mock", True)
            else AdapterModeEnum.LIVE).value


class G2PRefugeeIntakeFormDataService(G2PIntakeFormDataService):
    """Runs the external checks before the platform stores the section."""

    async def save_intake_form_submission_with_session(
        self,
        submission_id,
        section_id,
        section_payload,
        section_register_id,
        form_id,
        register_id,
        created_by,
        session,
        documents=None,
    ):
        definition = await self._get_register_definition(section_register_id, session)
        mnemonic = getattr(definition, "register_mnemonic", None)

        if mnemonic == REFUGEE_HOUSEHOLD:
            await self._verify_households(section_payload, submission_id, session)
        elif mnemonic == HOUSEHOLD_MEMBER:
            await self._verify_members(section_payload, submission_id, session)
        elif mnemonic == NGO_PARTNER:
            await self._verify_partners(section_payload, submission_id)

        return await super().save_intake_form_submission_with_session(
            submission_id, section_id, section_payload, section_register_id,
            form_id, register_id, created_by, session, documents,
        )

    # ------------------------------------------------- the household itself
    async def _verify_households(self, section_payload: list[dict], submission_id=None,
                                 session=None) -> None:
        from .household_ids import next_household_id

        saved = await self._saved_household(submission_id, session)
        for record in section_payload or []:
            if not isinstance(record, dict):
                continue
            if record.get("edit_action") in ("DELETE", "NO_CHANGE"):
                continue
            dropped = _strip(record, HOUSEHOLD_SERVER_OWNED)
            if dropped:
                _logger.info("ignored client values for server-owned %s", dropped)
            _derive_location(record)
            self._check_composition(record)

            # THE REFERENCE. Issued once per submission: each section is saved
            # on its own, so the number already on this submission is kept
            # rather than a new one burned at every save. It stops the platform
            # allocating TEMP-<uuid> from the id-generator, which has no id type
            # for this register.
            record["functional_record_id"] = (saved.get("functional_record_id")
                                              or await next_household_id())
            saved["functional_record_id"] = record["functional_record_id"]
            # The head's ProGres ID, if the members were saved first.
            if saved.get("head_progres_id"):
                record["progres_id"] = saved["head_progres_id"]

    @staticmethod
    async def _saved_household(submission_id, session) -> dict:
        """What this submission already holds: the household's reference and
        the head's ProGres ID from its members list."""
        if not submission_id or session is None:
            return {}
        from sqlalchemy import text

        row = (await session.execute(text(
            "select functional_record_id from g2p_intake_form_refugee_households "
            "where submission_id = :sid and functional_record_id is not null "
            "  and functional_record_id not like 'TEMP-%' limit 1"),
            {"sid": str(submission_id)})).first()
        head = (await session.execute(text(
            "select individual_progres_id from g2p_intake_form_household_members "
            "where submission_id = :sid and relationship_to_head = 'HEAD' "
            "  and individual_progres_id is not null limit 1"),
            {"sid": str(submission_id)})).first()
        return {"functional_record_id": row[0] if row else None,
                "head_progres_id": head[0] if head else None}

    # ------------------------------------------- ProGres, for every member
    async def _verify_members(self, section_payload: list[dict], submission_id=None,
                              session=None) -> None:
        """Each person's own ProGres ID authenticates, or the list is not saved.

        A member saved before with the same ID and a YES is not asked again:
        the section is saved whole every time a row is added, and asking
        ProGres about the whole household at each click is slow and pointless.
        The earlier answer stays on the row, because the platform only
        overwrites the columns a payload carries.
        """
        answered = await self._answered_members(submission_id, session)
        head = None
        for record in section_payload or []:
            if not isinstance(record, dict):
                continue
            if record.get("edit_action") in ("DELETE", "NO_CHANGE"):
                continue
            dropped = _strip(record, MEMBER_SERVER_OWNED)
            if dropped:
                _logger.info("ignored client values for server-owned %s", dropped)
            individual = (record.get("individual_progres_id") or "").strip().upper()
            if not individual:
                continue  # refused by the domain validation, which names the person
            record["individual_progres_id"] = individual
            if record.get("relationship_to_head") == "HEAD":
                head = individual
            if answered.get(record.get("internal_record_id")) == individual:
                continue
            name = (record.get("member_name") or "this member").strip()
            await _already_used("g2p_register_household_members",
                                "g2p_intake_form_household_members",
                                "individual_progres_id", individual,
                                "ProGres ID", submission_id,
                                ref_sql="'a member of household ' "
                                        "|| coalesce(household_progres_id, '(unknown)')")
            # A household registered before 8 Dec 2026 carries only its head's
            # ID, on the household itself.
            await _already_used("g2p_register_refugee_households",
                                "g2p_intake_form_refugee_households",
                                "progres_id", individual, "ProGres ID", submission_id)
            result = await self._authenticate(individual, f"{name}'s ProGres ID")
            record["last_auth_outcome"] = result.outcome
            record["last_auth_reference"] = result.reference
            record["last_auth_at"] = _naive(result.authenticated_at)
            _logger.info("ProGres authenticated member %s ref=%s mock=%s",
                         individual, result.reference, result.is_mock)

        # The household's ProGres ID is its head's. Written onto the
        # household's own row in this submission, if that exists yet; if the
        # location is saved later, _verify_households picks it up from here.
        if head:
            for record in section_payload or []:
                if isinstance(record, dict):
                    record["household_progres_id"] = head
            if submission_id and session is not None:
                from sqlalchemy import text

                await session.execute(text(
                    "update g2p_intake_form_refugee_households set progres_id = :p "
                    "where submission_id = :sid"), {"p": head, "sid": str(submission_id)})

    @staticmethod
    async def _answered_members(submission_id, session) -> dict:
        if not submission_id or session is None:
            return {}
        from sqlalchemy import text

        rows = (await session.execute(text(
            "select internal_record_id, individual_progres_id "
            "from g2p_intake_form_household_members "
            "where submission_id = :sid and last_auth_outcome = :yes"),
            {"sid": str(submission_id), "yes": AuthOutcomeEnum.YES.value})).all()
        return {r[0]: r[1] for r in rows}

    @staticmethod
    async def _authenticate(progres_id: str, what: str):
        try:
            result = await get_connector("progres").authenticate(progres_id, b"face")
        except Exception as exc:
            _logger.warning("ProGres unreachable for %s: %s", progres_id, exc)
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1],
                message=(
                    "UNHCR ProGres v4 could not be reached, so this refugee ID "
                    "cannot be verified. The household has NOT been saved. "
                    "ProGres authentication needs a connection — try again when "
                    "there is signal."
                ),
            ) from None
        if result.outcome != AuthOutcomeEnum.YES.value:
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1],
                message=(
                    f"ProGres v4 did not authenticate {what}, {progres_id} "
                    f"(answer: {result.outcome}). Either the ID is not known to "
                    f"ProGres or the record is no longer active. A person without "
                    f"an ID that authenticates cannot be registered; nothing has "
                    f"been saved."
                    + (" [MOCK ProGres v4]" if result.is_mock else "")
                ),
            )
        return result

    # ------------------------------------------- URSB and the NGO Bureau
    async def _verify_partners(self, section_payload: list[dict], submission_id=None) -> None:
        for record in section_payload or []:
            if not isinstance(record, dict):
                continue
            if record.get("edit_action") in ("DELETE", "NO_CHANGE"):
                continue

            dropped = _strip(record, PARTNER_SERVER_OWNED)
            if dropped:
                _logger.info("ignored client values for server-owned %s", dropped)
            _derive_location(record, PARTNER_GEO_COLUMNS)
            # A partner enters the registry un-validated with a DRAFT MoU,
            # whatever the form said. Validation is the reviewer's approval of
            # this submission, and signing a later change request (see
            # domain_services.G2PRegisterDomainServiceNGOPartner).
            record["validation_status"] = ValidationStatusEnum.PENDING.value
            record["mou_status"] = MoUStatusEnum.DRAFT.value

            ursb_no = (record.get("ursb_registration_no") or "").strip()
            permit_no = (record.get("ngo_bureau_permit_no") or "").strip()
            if not (ursb_no or permit_no):
                continue  # a section that does not carry the registration fields
            if ursb_no and not record.get("internal_record_id"):
                await _already_used("g2p_register_ngo_partners",
                                    "g2p_intake_form_ngo_partners", "ursb_registration_no",
                                    ursb_no, "URSB registration number", submission_id)

            ursb_ok = ngo_ok = None
            mode = AdapterModeEnum.MOCK.value

            if ursb_no:
                try:
                    r = await get_connector("ursb").verify_registration(ursb_no)
                    ursb_ok = r.passed
                    mode = _mode(r)
                    record["ursb_verified"] = r.passed
                    record["ursb_check_reference"] = r.reference
                    record["ursb_checked_at"] = _naive(r.checked_at)
                except Exception as exc:
                    _logger.warning("URSB unreachable for %s: %s", ursb_no, exc)
                    _unreachable("URSB")

            if permit_no:
                try:
                    r = await get_connector("ngo_bureau").verify_permit(permit_no)
                    ngo_ok = r.passed
                    mode = _mode(r)
                    record["ngo_bureau_verified"] = r.passed
                    record["ngo_bureau_check_reference"] = r.reference
                    record["ngo_bureau_checked_at"] = _naive(r.checked_at)
                    if r.permit_expiry:
                        record["permit_expiry_date"] = r.permit_expiry
                except Exception as exc:
                    _logger.warning("NGO Bureau unreachable for %s: %s", permit_no, exc)
                    _unreachable("The NGO Bureau")

            # Partner reference, derived from the URSB number, which is unique
            # and already the organisation's legal identifier. Same reason as
            # above: no dependency on an id-generator we cannot configure.
            if ursb_no:
                record.setdefault(
                    "functional_record_id",
                    await _free_partner_reference(ursb_no, submission_id),
                )

            record["compliance_status"] = self._compliance(
                ursb_ok, ngo_ok, record.get("permit_expiry_date")
            )
            record.setdefault("adapter_mode", mode)
            _logger.info(
                "partner checks ursb=%s ngo_bureau=%s -> %s",
                ursb_ok, ngo_ok, record["compliance_status"],
            )

    @staticmethod
    def _check_composition(record: dict) -> None:
        """The counts must fit inside the household size. The form cannot
        express a cross-field maximum, so it is enforced here."""
        def num(key):
            v = record.get(key)
            if v in (None, ""):
                return None
            try:
                return int(v)
            except (TypeError, ValueError):
                return None

        size = num("household_size")
        if size is None:
            return
        problems = []
        if size < 1:
            problems.append("household size must be at least 1")
        for key, label in (("number_of_children", "children"),
                           ("number_of_female_members", "female members"),
                           ("number_of_male_members", "male members")):
            n = num(key)
            if n is not None and (n < 0 or n > size):
                problems.append(f"{label} ({n}) cannot exceed the household size ({size})")
        f, m = num("number_of_female_members"), num("number_of_male_members")
        if f is not None and m is not None and f + m != size:
            problems.append(f"female ({f}) + male ({m}) members must equal the household size ({size})")
        if problems:
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1],
                message="Household composition does not add up: " + "; ".join(problems) + ".",
            )

    @staticmethod
    def _compliance(ursb_ok, ngo_ok, expiry) -> str:
        """Both checks must pass, and the permit must not have lapsed."""
        if ursb_ok is None and ngo_ok is None:
            return ComplianceStatusEnum.NOT_CHECKED.value
        if not (ursb_ok and ngo_ok):
            return ComplianceStatusEnum.NON_COMPLIANT.value
        if isinstance(expiry, str):
            try:
                expiry = date.fromisoformat(expiry)
            except ValueError:
                expiry = None
        if isinstance(expiry, datetime):
            expiry = expiry.date()
        if isinstance(expiry, date) and expiry < datetime.now(timezone.utc).date():
            return ComplianceStatusEnum.EXPIRED.value
        return ComplianceStatusEnum.COMPLIANT.value
