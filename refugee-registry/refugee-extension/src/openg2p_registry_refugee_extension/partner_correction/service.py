"""Correct and resubmit a rejected partner registration (22 Dec 2026).

WHY A NEW DRAFT
  AWE 1.2.2 offers a reviewer approve, reject and abstain - there is no "send
  back for correction". A partner registration rejected because its URSB or
  NGO Bureau number was wrong therefore stays in the submissions list as
  REJECTED, never reaches the register, and until now the only way forward was
  to type the whole partner in again.

  `correct()` starts a NEW draft submission on the same partner form with what
  the partner typed copied over - organisation, contacts, the two registration
  numbers, the operating area - and leaves it as a DRAFT for the officer to fix
  and submit in the ordinary way. The rejected submission is left exactly as
  it was, reviewer's remarks included.

WHAT IS NOT COPIED
  Nothing the server works out: the partner reference, the URSB and NGO Bureau
  answers, compliance, validation and the MoU (intake_validation's
  PARTNER_SERVER_OWNED). Those are worked out again when the draft's sections
  are saved - here, and again whenever the officer saves a fix - so the old
  NON_COMPLIANT can never be presented as the new answer. Attachments are not
  copied either.

ONE CORRECTION AT A TIME
  While a correction is still open (a draft, or submitted and waiting for
  approval) asking again opens THAT one rather than starting a second. A
  correction that was itself rejected, or a draft the officer deleted, does
  not block another. A correction that was approved ends it: the partner is in
  the register, and the reply names the submission that put it there.

THE CHECKS STILL RUN
  The sections are saved through the platform's intake service, so the same
  URSB and NGO Bureau checks run as on the form. A number that still fails is
  saved and marked non-compliant, exactly as on the form; a check service that
  cannot be reached stops the save, the half-built draft is deleted, and the
  officer is told why.
"""

from __future__ import annotations

import logging
import uuid

from openg2p_fastapi_common.service import BaseService

from ..register_domain.services.domain_services import _registry_rows
from ..register_domain.services.intake_validation import PARTNER_SERVER_OWNED

_logger = logging.getLogger("rpcms-partner-correction")

FORM_ID = "refugee_ngo_partner_intake"

# What the partner typed, by the section of the form it is typed on, keyed by
# SECTION ID (scripts/generate_register_metadata.py). Not the mnemonic: the
# organisation section's id is ngo_partner_organisation_section, its mnemonic
# ngo_organisation - keying by mnemonic found no sections (22 Dec 2026).
SECTION_FIELDS: dict[str, tuple[str, ...]] = {
    "ngo_partner_organisation_section": (
        "organisation_name", "country_director", "sectors",
        "contact_person", "contact_email"),
    "ngo_partner_registration_section": (
        "ursb_registration_no", "ngo_bureau_permit_no"),
    "ngo_partner_operating_area_section": (
        "geo_lowest_level_value_id", "geo_code_hierarchy_json"),
}

# Belt and braces: a field added to SECTION_FIELDS that the server owns would
# carry the OLD answer onto the new draft. Refuse to start at all.
if {f for fs in SECTION_FIELDS.values() for f in fs} & set(PARTNER_SERVER_OWNED):
    raise RuntimeError("partner_correction: SECTION_FIELDS names a server-owned field")


class CorrectionError(Exception):
    """Refused for a reason the officer can act on. Carries its own words."""


def correction_records(row: dict, internal_record_id: str) -> dict[str, dict]:
    """The rejected partner row as one record per section, for the new draft.

    Only SECTION_FIELDS, only those with a value, all under ONE new
    internal_record_id - without a shared id each section save would start
    an intake row of its own. A section with nothing to copy is left out.
    """
    records = {}
    for section, fields in SECTION_FIELDS.items():
        record = {f: row[f] for f in fields if row.get(f) not in (None, "")}
        if record:
            record["internal_record_id"] = internal_record_id
            records[section] = record
    return records


def refusal(submission: dict | None) -> str | None:
    """Why this submission cannot be corrected, or None if it can."""
    if not submission:
        return "There is no submission with that id."
    if submission.get("form_id") != FORM_ID:
        return "Only a partner registration can be corrected and resubmitted."
    if (submission.get("draft_status") != "FINAL"
            or submission.get("approval_status") != "REJECTED"):
        return ("Only a rejected submission can be corrected and resubmitted; "
                "this one is not rejected.")
    return None


def open_correction(links: list[dict]) -> dict | None:
    """The correction still open for a rejected submission, if any.

    Open means still waiting: a draft, or submitted and pending approval
    (a draft's approval_status is PENDING too). Raises when a correction was
    approved - the partner is in the register through it."""
    for link in links:
        if link.get("approval_status") == "APPROVED":
            raise CorrectionError(
                "This registration was already corrected, and the correction "
                f"{link.get('application_reference') or link['new_submission_id']} "
                "was approved.")
    for link in links:
        if link.get("approval_status") == "PENDING":
            return link
    return None


class RpcmsPartnerCorrectionService(BaseService):
    """Stateless. The submissions and the link rows carry the state."""

    async def correct(self, submission_id: str, created_by: str) -> dict:
        """Open a correction draft for a rejected partner registration.

        Returns the draft's submission id and reference, whether it was an
        existing one (`reused`), and the reference of the rejected submission
        it corrects."""
        submission = await self._submission(submission_id)
        reason = refusal(submission)
        if reason:
            raise CorrectionError(reason)
        corrects = submission.get("application_reference")

        existing = open_correction(await self._corrections(submission_id))
        if existing:
            return {"submission_id": existing["new_submission_id"],
                    "application_reference": existing.get("application_reference"),
                    "reused": True, "corrects": corrects}

        sections = {s["section_id"]: s for s in await self._sections()}
        missing = [m for m in SECTION_FIELDS if m not in sections]
        if missing:
            raise LookupError(
                "The partner registration form is not configured: missing "
                f"{', '.join(missing)}. Run ./run.sh seed.")

        records = correction_records(await self._partner_row(submission_id) or {},
                                     str(uuid.uuid4()))
        new_id = await self._build_draft(submission, sections, records, created_by)
        await self._record(submission_id, new_id, created_by)
        _logger.info("partner correction %s started for rejected %s by %s",
                     new_id, submission_id, created_by)
        return {"submission_id": new_id,
                "application_reference": await self._reference(new_id),
                "reused": False, "corrects": corrects}

    async def _build_draft(self, submission: dict, sections: dict, records: dict,
                           created_by: str) -> str:
        """A DRAFT with the copied sections saved. Never finalized here: the
        officer fixes it and submits it. Deleted again if any save fails."""
        from openg2p_registry_core.models.enum import ChangeRequestSourceEnum

        intake = self._intake()
        register_id = submission["register_id"]
        created = await intake.create_submission(
            form_id=FORM_ID, register_id=register_id,
            submission_source=ChangeRequestSourceEnum.STAFF_PORTAL.value,
            partner_id=None, section_payloads=None, created_by=created_by)
        new_id = str(created.submission_id)
        try:
            for mnemonic in SECTION_FIELDS:
                if mnemonic not in records:
                    continue
                section = sections[mnemonic]
                await intake.save_intake_form_submission(
                    submission_id=new_id,
                    section_id=section["section_id"],
                    section_payload=[records[mnemonic]],
                    section_register_id=section["section_register_id"],
                    form_id=FORM_ID, register_id=register_id, created_by=created_by)
        except Exception as exc:
            try:
                await intake.delete_submission(new_id)
            except Exception as cleanup:  # noqa: BLE001
                _logger.error("ORPHANED DRAFT %s could not be deleted: %s",
                              new_id, cleanup)
                raise RuntimeError(
                    f"{getattr(exc, 'message', None) or exc}. A draft was left "
                    f"behind and could not be removed: {new_id}. Delete it from "
                    f"the submissions list.") from exc
            raise
        return new_id

    # ------------------------------------------------------------- the data
    @staticmethod
    def _intake():
        from openg2p_registry_core.services.intake_form_data_service import (
            G2PIntakeFormDataService,
        )

        return G2PIntakeFormDataService.get_component()

    @staticmethod
    async def _submission(submission_id: str) -> dict | None:
        rows = await _registry_rows(
            "select submission_id::text as submission_id, application_reference, "
            "       form_id, register_id, draft_status, approval_status "
            "from g2p_intake_form_submissions where submission_id::text = :sid",
            {"sid": str(submission_id)})
        return rows[0] if rows else None

    @staticmethod
    async def _partner_row(submission_id: str) -> dict | None:
        fields = ", ".join(f for fs in SECTION_FIELDS.values() for f in fs)
        rows = await _registry_rows(
            f"select {fields} from g2p_intake_form_ngo_partners "
            "where submission_id::text = :sid", {"sid": str(submission_id)})
        return rows[0] if rows else None

    @staticmethod
    async def _corrections(submission_id: str) -> list[dict]:
        """The corrections started for it whose draft still exists, newest first."""
        return await _registry_rows(
            "select c.new_submission_id, s.application_reference, "
            "       s.draft_status, s.approval_status "
            "from g2p_rpcms_partner_corrections c "
            "join g2p_intake_form_submissions s "
            "  on s.submission_id::text = c.new_submission_id "
            "where c.rejected_submission_id = :sid order by c.created_at desc",
            {"sid": str(submission_id)})

    @staticmethod
    async def _sections() -> list[dict]:
        return await _registry_rows(
            "select s.section_id, s.section_mnemonic, s.section_register_id "
            "from g2p_register_sections s "
            "join g2p_intake_form_ui_tab_sections f on f.section_id = s.section_id "
            "join g2p_intake_form_ui_tabs t on t.tab_id = f.tab_id "
            "where t.form_id = :form_id order by f.section_order",
            {"form_id": FORM_ID})

    @staticmethod
    async def _reference(submission_id: str) -> str | None:
        rows = await _registry_rows(
            "select application_reference from g2p_intake_form_submissions "
            "where submission_id::text = :sid", {"sid": str(submission_id)})
        return rows[0]["application_reference"] if rows else None

    @staticmethod
    async def _record(rejected_id: str, new_id: str, created_by: str) -> None:
        from openg2p_fastapi_common.context import get_async_session_maker

        from .models import G2PRpcmsPartnerCorrection

        async with get_async_session_maker()() as session:
            session.add(G2PRpcmsPartnerCorrection(
                rejected_submission_id=str(rejected_id), new_submission_id=str(new_id),
                created_by=created_by))
            await session.commit()
