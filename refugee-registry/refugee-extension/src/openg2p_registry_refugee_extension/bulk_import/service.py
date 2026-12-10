"""Bulk household import: stage, authenticate, submit.

THREE GATES, and nothing skips one.

  1 + 2  contract.py, with no database and no network: every cell the right
         shape, every required column present and filled. A file that fails at
         file level is refused whole and NOTHING is stored.
  2b     reference checks here: is the location real AND a zone (the full
         address, down to the 4th level, since 8 Dec 2026), is any of these
         people's ProGres IDs already registered or already waiting for
         approval. One query for the whole batch, not one per row.
  3      ProGres v4, ONE HOUSEHOLD AT A TIME, in file order, and within it ONE
         PERSON AT A TIME (since 8 Dec 2026 every member has their own ID). A
         NO for the head marks the household and moves on; a NO for anyone
         else leaves that person out and the household goes ahead. It never
         aborts the batch.

WHERE THE PROGRAMME WENT
  Until 24 Nov 2026 there was a gate between 2 and 3: a programme and a partner
  chosen for the whole upload. They are gone from here. The programme is a
  coordination decision taken over the REGISTER afterwards, on its own screen
  in ../assignment/; the partners serving a household follow from its zone
  (8 Dec 2026). A household reaches the register with no programme and is
  assigned there. See contract.ASSIGNED_LATER.

Only a household that passed all three is submitted, and it is submitted
through the platform's OWN intake-form service - the same call the staff form
makes - so the import cannot bypass validation, duplicate detection or the AWE
approval queue. A bulk import is a faster way to type, not a side door.

WHY NOT THE PLATFORM'S import_file_process_worker
  It exists, and the staff UI has an Import button for it. It ingests each row
  straight into a submission with no pre-check; its per-row log stores only a
  row number and a timestamp; and its try/except wraps the whole loop, so one
  bad row fails the entire file. ProGres already runs on that path through
  G2PRefugeeIntakeFormDataService and RAISES on a NO, so a single unknown ID
  would kill a hundred-row import with nothing to show for it. The requirement
  is a staging gate in front, which is what this is.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime

from openg2p_fastapi_common.service import BaseService
from sqlalchemy import func, select, text

from ..connectors.factory import get_connector, is_mock
from ..register_domain.models.enums import AuthOutcomeEnum
from ..register_domain.services.domain_services import (
    _pbms_rows,
    _registry_rows,
)
from ..register_domain.services.full_address import EXAMPLE as ADDRESS_EXAMPLE
from ..register_domain.services.full_address import FULL_LEVEL
from ..register_domain.services.full_address import SHAPE as ADDRESS_SHAPE
from . import contract
from .fields import GEO_FIELD, fields_from_sections, for_import, group_by_field
from .models import (
    BatchState,
    G2PRpcmsImportBatch,
    G2PRpcmsImportHousehold,
    G2PRpcmsImportMapping,
    G2PRpcmsImportMember,
    HouseholdState,
)

_logger = logging.getLogger("rpcms-bulk-import")

# The form id and register the import feeds. Same ones the staff form uses.
#
# `hh_programme` is deliberately NOT here. The import fills the sections it has
# values for; the programme section is left empty and is filled later by the
# assignment screens, writing to the register directly. The form still declares
# it, and a single household typed into the staff form may still carry it.
FORM_ID = "refugee_household_intake_form"
# hh_identity is no longer on the form (8 Dec 2026): the household's ID is
# issued by RPCMS and its ProGres ID is its head's, from the members list.
HOUSEHOLD_SECTIONS = ("hh_location",)
MEMBER_SECTION = "hh_members"


def _session_maker():
    from openg2p_fastapi_common.context import get_async_session_maker

    return get_async_session_maker()


class RpcmsBulkImportService(BaseService):
    """Everything the import does. Stateless; the batch rows carry the state."""

    # ------------------------------------------------------- 1. the file
    async def form_fields(self) -> list:
        """The fields a column can be mapped onto, from the FORM's own config."""
        sections = await _registry_rows(
            "select s.section_mnemonic, s.is_list, s.section_ui_schema "
            "from g2p_register_sections s "
            "join g2p_intake_form_ui_tab_sections f on f.section_id = s.section_id "
            "join g2p_intake_form_ui_tabs t on t.tab_id = f.tab_id "
            "where t.form_id = :form_id order by f.section_order",
            {"form_id": FORM_ID})
        if not sections:
            raise LookupError(
                "The refugee household intake form is not configured, so there is "
                "nothing to map a file onto. Run ./run.sh seed.")
        return for_import(FORM_ID, fields_from_sections(
            sections, excluded=contract.ASSIGNED_LATER))

    async def template(self) -> str:
        return contract.template_csv(await self.form_fields())

    @staticmethod
    def _header_digest(headers: list) -> str:
        """Identifies 'a file shaped like this one', for reusing a mapping."""
        return hashlib.sha256("\u0000".join(headers).encode()).hexdigest()

    async def stage(self, file_name: str, content: bytes,
                    uploaded_by: str | None) -> dict:
        """Accept ANY csv: check only that it is a readable table, store it,
        and suggest how its columns match the form.

        Nothing is validated against the form yet - that cannot happen until
        the columns are matched. A file whose SHAPE is unusable is recorded as
        a REJECTED batch with the reasons and no rows: an officer should be
        able to see why an upload was refused without re-uploading it.
        """
        digest = hashlib.sha256(content).hexdigest()
        headers, rows, file_issues = contract.read_any_csv(content)

        # The id is generated HERE, not left to the column default: a column
        # default is applied at flush, so the children would be written with a
        # null parent id.
        batch_id = str(uuid.uuid4())
        batch = G2PRpcmsImportBatch(
            batch_id=batch_id, file_name=file_name, file_digest=digest,
            uploaded_by=uploaded_by, uploaded_at=datetime.now(),
            lines_total=len(rows), headers=headers or None)

        if file_issues:
            batch.state = BatchState.REJECTED
            batch.file_errors = [i.as_dict() for i in file_issues]
            async with _session_maker()() as session:
                session.add(batch)
                await session.commit()
            _logger.info("import %s REJECTED: %s problem(s) with the file itself",
                         batch_id, len(file_issues))
            return await self.summary(batch_id)

        batch.state = BatchState.UNMAPPED
        batch.raw_csv = content.decode("utf-8-sig")
        fields = await self.form_fields()

        # A mapping saved for these exact headers wins over a guess: somebody
        # has already confirmed it for this file shape.
        saved = await self._saved_mapping(self._header_digest(headers))
        batch.column_mapping = saved or contract.suggest_mapping(headers, fields)

        async with _session_maker()() as session:
            session.add(batch)
            await session.commit()
        _logger.info("import %s accepted: %s column(s), %s line(s), mapping %s",
                     batch_id, len(headers), len(rows),
                     "reused" if saved else "suggested")
        return await self.summary(batch_id)

    async def columns(self, batch_id: str) -> dict:
        """What the mapping screen needs: the file's columns, the form's fields,
        the current mapping and what is still wrong with it."""
        fields = await self.form_fields()
        async with _session_maker()() as session:
            batch = await session.get(G2PRpcmsImportBatch, batch_id)
            if batch is None:
                raise LookupError(f"No import batch {batch_id}")
            headers = list(batch.headers or [])
            mapping = dict(batch.column_mapping or {})
        sample = self._sample(batch_id, headers, batch.raw_csv)
        return {
            "batch_id": batch_id,
            "headers": headers,
            "sample": sample,
            "fields": [f.as_dict() for f in fields],
            "mapping": mapping,
            "issues": [i.as_dict() for i in
                       contract.check_mapping(mapping, headers, fields)],
            "assigned_later": list(contract.ASSIGNED_LATER),
        }

    @staticmethod
    def _sample(batch_id: str, headers: list, raw: str | None) -> list:
        """The first few rows, so an officer can SEE what a column holds while
        choosing what it is."""
        if not raw:
            return []
        _, rows, issues = contract.read_any_csv(raw.encode())
        if issues:
            return []
        return [{h: (row.get(h) or "") for h in headers} for _, row in rows[:3]]

    async def apply_columns(self, batch_id: str, mapping: dict,
                            applied_by: str | None = None,
                            remember: bool = True) -> dict:
        """Match the file's columns to the form's fields, then run the form's
        own rules over every row.

        Re-runnable: a mapping corrected after seeing the first errors replaces
        everything staged from the previous one. Nothing outside this batch is
        touched, and a record already SUBMITTED is never re-staged - by then it
        is a real submission and the file no longer owns it.
        """
        fields = await self.form_fields()
        group_by = group_by_field(FORM_ID, fields)

        async with _session_maker()() as session:
            batch = await session.get(G2PRpcmsImportBatch, batch_id)
            if batch is None:
                raise LookupError(f"No import batch {batch_id}")
            if batch.state in (BatchState.REJECTED, BatchState.DISCARDED):
                raise ValueError(f"This batch is {batch.state.lower()}; its columns "
                                 f"cannot be matched.")
            if not batch.raw_csv:
                raise ValueError("The uploaded file is no longer held for this batch, "
                                 "so its columns cannot be re-matched. Upload it again.")
            submitted = await session.scalar(select(func.count()).select_from(
                G2PRpcmsImportHousehold).where(
                    G2PRpcmsImportHousehold.batch_id == batch_id,
                    G2PRpcmsImportHousehold.state == HouseholdState.SUBMITTED))
            raw, headers = batch.raw_csv, list(batch.headers or [])
        if submitted:
            raise ValueError(f"{submitted} household(s) from this file have already "
                             f"been submitted for approval, so its columns cannot be "
                             f"matched again. Upload a new file for the rest.")

        mapping = {k: (v or None) for k, v in (mapping or {}).items()}
        problems = contract.check_mapping(mapping, headers, fields)
        if problems:
            raise ValueError(" ".join(i.message for i in problems))

        _, rows, file_issues = contract.read_any_csv(raw.encode())
        if file_issues:
            raise ValueError(" ".join(i.message for i in file_issues))

        drafts, orphan_issues = contract.group_records(rows, mapping, fields, group_by)
        await self._reference_checks(drafts, group_by)
        chains = await self._location_chains(
            sorted({d.values.get(GEO_FIELD) for d in drafts if d.values.get(GEO_FIELD)}))
        member_fields = {f.field_id for f in fields if f.is_member}
        member_columns = {mapping.get(f) for f in member_fields}

        async with _session_maker()() as session:
            # Replace whatever the previous mapping staged.
            await session.execute(text(
                "delete from g2p_rpcms_import_members where batch_id = :b"), {"b": batch_id})
            await session.execute(text(
                "delete from g2p_rpcms_import_households where batch_id = :b"), {"b": batch_id})

            batch = await session.get(G2PRpcmsImportBatch, batch_id)
            batch.column_mapping = mapping
            batch.mapped_columns_by = applied_by
            batch.mapped_columns_at = datetime.now()
            batch.lines_total = len(rows)
            batch.file_errors = ([i.as_dict() for i in orphan_issues]
                                 if orphan_issues else None)
            session.add(batch)

            for draft in drafts:
                household_id = str(uuid.uuid4())
                head = next((m for m in draft.members
                             if m.get("relationship_to_head") == "HEAD"), {})
                session.add(G2PRpcmsImportHousehold(
                    import_household_id=household_id,
                    batch_id=batch_id,
                    first_line=draft.first_line,
                    progres_id=draft.key,
                    head_progres_id=head.get(contract.INDIVIDUAL_ID) or None,
                    members_included=sum(1 for m in draft.members
                                         if not contract.skipped(m)),
                    id_expiry_date=draft.values.get("id_expiry_date") or None,
                    location_code=draft.values.get(GEO_FIELD) or None,
                    geo_hierarchy=chains.get(draft.values.get(GEO_FIELD)),
                    member_count=len(draft.members),
                    state=HouseholdState.READY if draft.valid else HouseholdState.INVALID,
                    errors=[i.as_dict() for i in draft.issues] or None,
                ))
                for member in draft.members:
                    line = member["line"]
                    bad = [i.as_dict() for i in draft.issues
                           if i.line == line and i.column in member_columns]
                    left_out = contract.skipped(member)
                    session.add(G2PRpcmsImportMember(
                        import_member_id=str(uuid.uuid4()),
                        batch_id=batch_id,
                        import_household_id=household_id,
                        line_number=line,
                        progres_id=draft.key,
                        individual_progres_id=member.get(contract.INDIVIDUAL_ID) or None,
                        included=not left_out,
                        note=left_out,
                        member_name=member.get("member_name") or None,
                        sex=member.get("sex") or None,
                        age=member.get("age") or None,
                        relationship_to_head=member.get("relationship_to_head") or None,
                        valid=not bad,
                        errors=bad or None,
                    ))
            await session.commit()

        if remember:
            await self._remember_mapping(headers, mapping, applied_by)
        _logger.info("import %s mapped: %s record(s), %s invalid, %s line(s)",
                     batch_id, len(drafts), sum(1 for d in drafts if not d.valid),
                     len(rows))
        await self._recount(batch_id)
        return await self.summary(batch_id)

    # ----------------------------------------------------- remembered mappings
    async def _saved_mapping(self, digest: str) -> dict | None:
        async with _session_maker()() as session:
            row = await session.scalar(select(G2PRpcmsImportMapping).where(
                G2PRpcmsImportMapping.form_id == FORM_ID,
                G2PRpcmsImportMapping.header_digest == digest))
            return dict(row.mapping) if row and row.mapping else None

    async def _remember_mapping(self, headers: list, mapping: dict,
                                who: str | None) -> None:
        """Keep a confirmed mapping so the next file with these exact headers
        arrives already matched. Best effort: failing to remember must never
        fail the import that just worked."""
        digest = self._header_digest(headers)
        try:
            async with _session_maker()() as session:
                row = await session.scalar(select(G2PRpcmsImportMapping).where(
                    G2PRpcmsImportMapping.form_id == FORM_ID,
                    G2PRpcmsImportMapping.header_digest == digest))
                now = datetime.now()
                if row is None:
                    row = G2PRpcmsImportMapping(
                        mapping_id=str(uuid.uuid4()), form_id=FORM_ID,
                        header_digest=digest, headers=headers, created_by=who,
                        created_at=now, name=", ".join(headers[:4])[:120])
                row.mapping = mapping
                row.last_used_at = now
                row.times_used = (row.times_used or 0) + 1
                session.add(row)
                await session.commit()
        except Exception as exc:  # noqa: BLE001
            _logger.warning("mapping not remembered: %s", exc)

    async def mappings(self, limit: int = 25) -> list[dict]:
        async with _session_maker()() as session:
            rows = (await session.scalars(
                select(G2PRpcmsImportMapping)
                .where(G2PRpcmsImportMapping.form_id == FORM_ID)
                .order_by(G2PRpcmsImportMapping.last_used_at.desc().nullslast())
                .limit(limit))).all()
            return [{"mapping_id": r.mapping_id, "name": r.name,
                     "headers": r.headers or [], "mapping": r.mapping or {},
                     "created_by": r.created_by, "times_used": r.times_used,
                     "last_used_at": r.last_used_at.isoformat() if r.last_used_at else None}
                    for r in rows]

    async def _reference_checks(self, drafts: list, group_by: str) -> None:
        """Gate 2b: check the file against the reference data, in bulk.

        These are the failures that would otherwise only surface one at a time
        at submission, after ProGres had already been troubled for an ID that
        was never going to be accepted. Everything here is ONE query for the
        whole batch.

        A reference system being down is NOT a validation failure: the
        household keeps whatever state it had and the check is simply not
        applied, so the batch can be staged offline and submitted later.
        """
        valid = [d for d in drafts if d.valid]
        if not valid:
            return
        # Every person's own ID, not only the household column: since 8 Dec
        # 2026 each member is registered under their own.
        # The household column is a label, not a person (10 Dec 2026), so it is
        # never looked up as one.
        people = {d.key: [m[contract.INDIVIDUAL_ID] for m in d.members
                          if m.get(contract.INDIVIDUAL_ID)] for d in valid}
        ids = sorted({p for found in people.values() for p in found})
        locations = sorted({d.values.get(GEO_FIELD) for d in valid
                            if d.values.get(GEO_FIELD)})

        # --- already registered, or already on a submission waiting for approval
        try:
            # A person is registered if they are a member of a household, or -
            # for a household registered before members had their own IDs -
            # if they are its head, which the household itself carries.
            registered = {r["pid"] for r in await _registry_rows(
                "select progres_id as pid from g2p_register_refugee_households "
                "where progres_id = any(:ids) and record_status = 'ACTIVE' "
                "union select individual_progres_id from g2p_register_household_members "
                "where individual_progres_id = any(:ids) and record_status = 'ACTIVE'",
                {"ids": ids})}
            pending = {r["pid"] for r in await _registry_rows(
                "select f.progres_id as pid from g2p_intake_form_refugee_households f "
                "join g2p_intake_form_submissions s on s.submission_id = f.submission_id "
                "where f.progres_id = any(:ids) "
                "  and s.approval_status in ('PENDING', 'APPROVED') "
                "union select f.individual_progres_id "
                "from g2p_intake_form_household_members f "
                "join g2p_intake_form_submissions s on s.submission_id = f.submission_id "
                "where f.individual_progres_id = any(:ids) "
                "  and s.approval_status in ('PENDING', 'APPROVED')", {"ids": ids})}
        except Exception as exc:  # noqa: BLE001
            _logger.warning("duplicate check skipped: %s", exc)
            registered = pending = set()

        # --- the location, from PBMS's mirror of the Master Data hierarchy
        # Since 8 Dec 2026 it must also be a ZONE - the full address, down to
        # the 4th level - because the partners serving a household are the
        # ones working in its zone (register_domain/services/full_address.py).
        live_locations: dict[str, dict] = {}
        pbms_down = False
        try:
            live_locations = {r["code"]: r for r in await _pbms_rows(
                "select code, level, complete_name from g2p_refugee_location "
                "where code = any($1::text[])", locations)}
        except Exception as exc:  # noqa: BLE001
            _logger.warning("PBMS reference checks skipped: %s", exc)
            pbms_down = True

        for draft in valid:
            # `draft` is bound as a default: the closure is only ever called in
            # this iteration, but a late-binding closure over a loop variable is
            # a trap waiting for the next person to move the call.
            def bad(message, column=None, draft=draft):
                draft.issues.append(contract.Issue(
                    message, line=draft.first_line, column=column))

            for person in people[draft.key]:
                if person in registered:
                    bad(f"{person} is already registered, in another household. "
                        f"A person may be registered once.", contract.INDIVIDUAL_ID)
                elif person in pending:
                    bad(f"{person} is already on a submission waiting for "
                        f"approval. Finish or reject that one first.",
                        contract.INDIVIDUAL_ID)

            if pbms_down:
                continue
            location = draft.values.get(GEO_FIELD)
            place = live_locations.get(location) if location else None
            if location and place is None:
                bad(f"'{location}' is not a location RPCMS knows. Use a Master Data "
                    f"zone code, for example {ADDRESS_EXAMPLE}.", GEO_FIELD)
            elif place and place["level"] != FULL_LEVEL:
                bad(f"'{location}' is a {place['level']} ({place['complete_name']}), "
                    f"not a full address. Give the zone code - the address down to "
                    f"the 4th level, {ADDRESS_SHAPE} - for example {ADDRESS_EXAMPLE}.",
                    GEO_FIELD)

    async def _location_chains(self, codes: list[str]) -> dict[str, dict]:
        """The full parent chain of each location, in the shape the registry's
        geo derivation expects. Resolved ONCE, at staging.

        The chain comes from PBMS's mirror of the Master Data hierarchy, which
        is the only copy this service can reach by SQL. Master Data remains the
        authority; the mirror is synced from it hourly and on install.
        """
        if not codes:
            return {}
        try:
            rows = await _pbms_rows(
                "with recursive up as ("
                "  select id, code, name, level, parent_id, code as leaf"
                "    from g2p_refugee_location where code = any($1::text[])"
                "  union all"
                "  select l.id, l.code, l.name, l.level, l.parent_id, up.leaf"
                "    from g2p_refugee_location l join up on l.id = up.parent_id) "
                "select leaf, code, level from up", codes)
        except Exception as exc:  # noqa: BLE001
            _logger.warning("location hierarchy not resolved: %s", exc)
            return {}
        # Lowest level last, so the derived columns read in hierarchy order.
        order = {"region": 0, "district": 1, "settlement": 2, "zone": 3, "village": 4}
        chains: dict[str, list] = {}
        for row in rows:
            chains.setdefault(row["leaf"], []).append(row)
        return {
            leaf: {"hierarchy": [
                {"level_mnemonic": r["level"], "level_value_id": r["code"]}
                for r in sorted(levels, key=lambda r: order.get(r["level"], 9))]}
            for leaf, levels in chains.items()
        }

    # ----------------------------------------------------- 3. ProGres, in turn
    async def authenticate(self, batch_id: str, limit: int = 0) -> dict:
        """GATE 3. One household at a time, in file order, and within it one
        ProGres call per person (see _settle for what their answers add up to).

        Sequential on purpose. ProGres v4 is an external authority answering one
        question at a time, and an officer needs to be able to watch the list
        fill in and stop it. An answer of NO marks that household and the pass
        CONTINUES - the whole point of staging is that one unknown ID does not
        cost you the other ninety-nine.

        Resumable: only households still awaiting an answer are asked, so
        calling this again after a dropped connection picks up where it
        stopped. UNAVAILABLE is kept separate from NO precisely so it can be
        retried - ProGres authentication needs a connection, and not having one
        is not a verdict on the refugee.

        NO DATABASE SESSION IS HELD ACROSS THE CALLS. This deployment's pool is
        two connections wide; holding one open for the length of a hundred-row
        pass starves the rest of the API, and the writes we then attempt fail
        waiting for a connection that we ourselves are holding.
        """
        connector = get_connector("progres")
        asked = {"YES": 0, "NO": 0, "UNAVAILABLE": 0}

        async with _session_maker()() as session:
            batch = await session.get(G2PRpcmsImportBatch, batch_id)
            if batch is None:
                raise LookupError(f"No import batch {batch_id}")
            if batch.state == BatchState.REJECTED:
                return await self.summary(batch_id)
            if not batch.mapped_columns_at:
                # Match the columns first. ProGres v4 is an external authority,
                # and asking it about rows that have not been checked - or that
                # do not exist yet, because nothing has been staged - spends its
                # goodwill for nothing.
                raise ValueError(
                    "Match this file's columns to the form's fields before "
                    "authenticating.")
            query = (select(G2PRpcmsImportHousehold.import_household_id)
                     .where(G2PRpcmsImportHousehold.batch_id == batch_id,
                            G2PRpcmsImportHousehold.state.in_(
                                HouseholdState.AWAITING_PROGRES))
                     .order_by(G2PRpcmsImportHousehold.first_line))
            if limit:
                query = query.limit(limit)
            waiting = [r[0] for r in (await session.execute(query)).all()]
            batch.state = BatchState.AUTHENTICATING
            await session.commit()

        for household_id in waiting:
            # Who in this household still needs an answer: everyone with an ID
            # who has not been answered, or was only answered "unreachable".
            # A retry after a dropped connection asks only those.
            async with _session_maker()() as session:
                people = [(m.import_member_id, m.individual_progres_id,
                           m.relationship_to_head == "HEAD")
                          for m in (await session.scalars(
                              select(G2PRpcmsImportMember)
                              .where(G2PRpcmsImportMember.import_household_id == household_id,
                                     G2PRpcmsImportMember.individual_progres_id.is_not(None),
                                     G2PRpcmsImportMember.included.is_not(False))
                              .order_by(G2PRpcmsImportMember.line_number))).all()
                          if m.progres_outcome in (None, AuthOutcomeEnum.UNAVAILABLE.value)]

            for member_id, person, _is_head in people:
                try:
                    result = await connector.authenticate(person, b"face")
                    outcome, reference, when = (
                        result.outcome, result.reference, result.authenticated_at)
                except Exception as exc:  # noqa: BLE001
                    _logger.warning("ProGres unreachable for %s: %s", person, exc)
                    outcome, reference, when = AuthOutcomeEnum.UNAVAILABLE.value, None, None
                asked[outcome if outcome in asked else "UNAVAILABLE"] += 1
                # Written one person at a time, in its own short session, so
                # the table an officer is watching fills in as it goes and a
                # crash keeps what was already answered.
                async with _session_maker()() as session:
                    member = await session.get(G2PRpcmsImportMember, member_id)
                    if member is None:
                        continue
                    member.progres_outcome = outcome
                    member.progres_reference = reference
                    member.progres_at = (when.replace(tzinfo=None)
                                         if when is not None and when.tzinfo else when)
                    if outcome == AuthOutcomeEnum.NO.value:
                        member.included = False
                        member.note = ("ProGres v4 did not authenticate this ID, so "
                                       "not registered.")
                    session.add(member)
                    await session.commit()

            async with _session_maker()() as session:
                household = await session.get(G2PRpcmsImportHousehold, household_id)
                if household is None:
                    continue
                members = (await session.scalars(select(G2PRpcmsImportMember).where(
                    G2PRpcmsImportMember.import_household_id == household_id))).all()
                self._settle(household, members)
                session.add(household)
                await session.commit()

        _logger.info("import %s ProGres pass: %s", batch_id, asked)
        await self._recount(batch_id)
        return await self.summary(batch_id)

    @staticmethod
    def _settle(household, members) -> None:
        """The household's state from its people's answers.

        The HEAD decides: a household is registered under its head, so a NO
        for the head is a NO for the household. Anyone else answered NO is
        left out (their row says so) and the household goes ahead without
        them. Anyone not answered at all - ProGres unreachable - keeps the
        whole household waiting, because registering it without them would
        drop a person for want of a connection.
        """
        people = [m for m in members if m.individual_progres_id]
        head = next((m for m in people if m.relationship_to_head == "HEAD"), None)
        household.progres_attempts = (household.progres_attempts or 0) + 1
        household.members_included = sum(1 for m in members if m.included is not False)
        if head is not None:
            household.progres_outcome = head.progres_outcome
            household.progres_reference = head.progres_reference
            household.progres_at = head.progres_at
        unanswered = [m for m in people if m.included is not False
                      and m.progres_outcome in (None, AuthOutcomeEnum.UNAVAILABLE.value)]
        if head is not None and head.progres_outcome == AuthOutcomeEnum.NO.value:
            household.state = HouseholdState.NOT_AUTHENTICATED
        elif unanswered or head is None:
            household.state = HouseholdState.PROGRES_UNAVAILABLE
            household.progres_outcome = AuthOutcomeEnum.UNAVAILABLE.value
        else:
            household.state = HouseholdState.AUTHENTICATED

    # --------------------------------------------------------- 4. submission
    @staticmethod
    async def _awe_bearer(given: str | None) -> str | None:
        """The token the AWE approval request will be started with.

        Finalizing an intake submission starts an AWE request, and AWE takes
        the CALLER's staff token: `start_intake_submission_workflow` calls
        `_require_bearer` with no fallback, unlike the change-request path
        which may use a service token. Pass nothing and finalize raises
        AWE_BEARER_TOKEN_REQUIRED - which is what a bulk import did until
        this existed.

        The HTTP routes pass the staff user's own token, which is also what
        makes the approval auditable: AWE records who asked. A run with no
        staff session (the CLI) falls back to the client-credentials token the
        platform itself uses for unattended work; that returns None when
        master-data auth is not configured, and then the platform's own error
        stands rather than being papered over.
        """
        if given and given.strip():
            return given.strip()
        try:
            from openg2p_registry_core.helpers.master_data import MasterDataClient

            client = MasterDataClient.get_component() or MasterDataClient()
            return (await client.get_staff_access_token() or "").strip() or None
        except Exception as exc:  # noqa: BLE001
            _logger.warning("no service token available for AWE: %s", exc)
            return None

    async def approval_workflow_note(self, bearer_token: str | None = None) -> str | None:
        """Whether a submission from THIS process will get an approval request.

        Returns a sentence to show the operator, or None when nothing is
        wrong. Both failures it describes are quiet ones:

        - AWE disabled in this process (no AWE_* configuration, which is the
          case in a bare script container): the platform skips the workflow
          entirely, so the submission is FINAL and PENDING with nothing to
          approve it. It LOOKS submitted. That is worse than a refusal.
        - AWE enabled but no token to be had: finalize raises
          AWE_BEARER_TOKEN_REQUIRED, which at least says so.
        """
        try:
            from openg2p_registry_core.helpers import get_awe_settings

            enabled = bool(get_awe_settings().awe_enabled)
        except Exception as exc:  # noqa: BLE001
            return (f"Could not read the AWE configuration ({exc}), so it is not "
                    f"known whether these submissions will get an approval "
                    f"request.")
        if not enabled:
            return ("AWE is not configured in this process, so submissions will "
                    "be created with NO approval request - they will sit in the "
                    "queue with nothing able to approve them. Submit from the "
                    "staff UI for a real approval.")
        if not await self._awe_bearer(bearer_token):
            return ("AWE is enabled but there is no staff token here and no "
                    "service token configured, so every household will fail "
                    "with AWE_BEARER_TOKEN_REQUIRED. Submit from the staff UI.")
        return None

    async def submit(self, batch_id: str, limit: int = 0,
                     submitted_by: str = "bulk-import",
                     bearer_token: str | None = None,
                     requester_sub: str | None = None) -> dict:
        """Create a real intake submission per authenticated household.

        Through the platform's own service, section by section, exactly as the
        staff form does - so ProGres, the duplicate check, the programme and
        location rules and the AWE approval queue all still apply. A bulk
        import is a faster way to type, not a side door.

        `bearer_token` is the staff token the AWE approval request is started
        with; see _awe_bearer. Without it, a submission cannot get an approval
        request, which is the whole point of submitting.

        One household's failure is recorded on that household and the pass
        continues. A half-built draft is deleted rather than left behind -
        which is why nothing holds a session while a submission is being
        built: each one needs several of its own, and this deployment's pool is
        two wide.
        """
        from openg2p_registry_core.services.intake_form_data_service import (
            G2PIntakeFormDataService,
        )

        intake = G2PIntakeFormDataService.get_component()
        token = await self._awe_bearer(bearer_token)
        registers = {r["register_mnemonic"]: r["register_id"] for r in await _registry_rows(
            "select register_id, register_mnemonic from g2p_register_definitions "
            "where register_mnemonic in ('RefugeeHousehold', 'HouseholdMember')", {})}
        sections = await _registry_rows(
            "select s.section_id, s.section_mnemonic, s.section_register_id "
            "from g2p_register_sections s "
            "join g2p_intake_form_ui_tab_sections f on f.section_id = s.section_id "
            "join g2p_intake_form_ui_tabs t on t.tab_id = f.tab_id "
            "where t.form_id = :form_id order by f.section_order",
            {"form_id": FORM_ID})
        by_mnemonic = {s["section_mnemonic"]: s for s in sections}
        missing = [m for m in (*HOUSEHOLD_SECTIONS, MEMBER_SECTION)
                   if m not in by_mnemonic]
        if missing or "RefugeeHousehold" not in registers:
            raise LookupError(
                "The refugee household intake form is not configured for import: "
                f"missing {', '.join(missing) or 'the RefugeeHousehold register'}. "
                "Run ./run.sh seed.")

        # Read everything the submissions need, then let the connection go.
        async with _session_maker()() as session:
            batch = await session.get(G2PRpcmsImportBatch, batch_id)
            if batch is None:
                raise LookupError(f"No import batch {batch_id}")
            query = (select(G2PRpcmsImportHousehold)
                     .where(G2PRpcmsImportHousehold.batch_id == batch_id,
                            G2PRpcmsImportHousehold.state.in_(HouseholdState.SUBMITTABLE))
                     .order_by(G2PRpcmsImportHousehold.first_line))
            if limit:
                query = query.limit(limit)
            ready = []
            for household in (await session.scalars(query)).all():
                members = (await session.scalars(
                    select(G2PRpcmsImportMember)
                    .where(G2PRpcmsImportMember.import_household_id
                           == household.import_household_id)
                    .order_by(G2PRpcmsImportMember.line_number))).all()
                ready.append((household.import_household_id, {
                    "progres_id": household.progres_id,
                    "id_expiry_date": household.id_expiry_date,
                    "location_code": household.location_code,
                    "geo_hierarchy": household.geo_hierarchy,
                # Only the people who will be registered: an ID, and ProGres
                # said YES to it. The rest are on their rows with the reason.
                }, [{"member_name": m.member_name, "sex": m.sex, "age": m.age,
                     "relationship_to_head": m.relationship_to_head,
                     "individual_progres_id": m.individual_progres_id}
                    for m in members
                    if m.included is not False and m.individual_progres_id
                    and m.progres_outcome == AuthOutcomeEnum.YES.value]))
            batch.state = BatchState.SUBMITTING
            await session.commit()

        done = failed = 0
        for household_id, values, members in ready:
            try:
                submission_id, reference = await self._submit_one(
                    intake, values, members, registers, by_mnemonic, submitted_by,
                    bearer_token=token, requester_sub=requester_sub)
            except Exception as exc:  # noqa: BLE001
                state = HouseholdState.SUBMIT_FAILED
                detail = str(getattr(exc, "message", None) or exc)[:900]
                submission_id = reference = None
                failed += 1
                _logger.warning("import %s: %s not submitted: %s",
                                batch_id, values["progres_id"], exc)
            else:
                state, detail = HouseholdState.SUBMITTED, None
                done += 1
            async with _session_maker()() as session:
                household = await session.get(G2PRpcmsImportHousehold, household_id)
                if household is None:
                    continue
                household.state = state
                household.submit_error = detail
                household.submission_id = submission_id
                household.functional_record_id = reference
                session.add(household)
                await session.commit()

        _logger.info("import %s submitted: %s ok, %s failed", batch_id, done, failed)
        await self._recount(batch_id)
        return await self.summary(batch_id)

    async def _submit_one(self, intake, values: dict, members: list[dict], registers,
                          sections, created_by, bearer_token: str | None = None,
                          requester_sub: str | None = None) -> tuple[str, str | None]:
        """One household, section by section, then finalize.

        A shared internal_record_id ties the household's sections to ONE
        intake row - without it each section save would create its own, and the
        programme/location check (which merges what is already saved) would
        never see a complete set.
        """
        from openg2p_registry_core.models.enum import ChangeRequestSourceEnum

        register_id = registers["RefugeeHousehold"]
        internal_id = str(uuid.uuid4())
        # No hh_programme. The household is registered without a partner and
        # without a programme, and both are set on the assignment screens once
        # it is in the register.
        #
        # No hh_identity either (8 Dec 2026): the household's ID is issued by
        # the intake hook, and its ProGres ID is its head's, from the members.
        # id_expiry_date is PAUSED (25 Nov 2026) and off the form, so a file
        # no longer carries it; the staging column stays for the ID renewal
        # flow.
        payloads = {
            "hh_location": {"geo_lowest_level_value_id": values["location_code"],
                            "geo_code_hierarchy_json": values["geo_hierarchy"]},
        }

        created = await intake.create_submission(
            form_id=FORM_ID, register_id=register_id,
            submission_source=ChangeRequestSourceEnum.STAFF_PORTAL.value,
            partner_id=None, section_payloads=None, created_by=created_by)
        submission_id = created.submission_id
        try:
            for mnemonic in HOUSEHOLD_SECTIONS:
                section = sections[mnemonic]
                record = {k: v for k, v in payloads[mnemonic].items() if v is not None}
                record["internal_record_id"] = internal_id
                await intake.save_intake_form_submission(
                    submission_id=submission_id,
                    section_id=section["section_id"],
                    section_payload=[record],
                    section_register_id=section["section_register_id"],
                    form_id=FORM_ID, register_id=register_id, created_by=created_by)

            member_section = sections[MEMBER_SECTION]
            await intake.save_intake_form_submission(
                submission_id=submission_id,
                section_id=member_section["section_id"],
                section_payload=[{
                    "internal_record_id": str(uuid.uuid4()),
                    "link_internal_record_id": internal_id,
                    "member_name": m["member_name"],
                    "sex": m["sex"],
                    "age": int(m["age"]) if (m["age"] or "").isdigit() else m["age"],
                    "relationship_to_head": m["relationship_to_head"],
                    "individual_progres_id": m["individual_progres_id"],
                } for m in members],
                section_register_id=member_section["section_register_id"],
                form_id=FORM_ID, register_id=register_id, created_by=created_by)

            # The AWE approval request is started HERE, and only here, which
            # is why the token has to reach this call.
            await intake.finalize_submission(
                submission_id, finalized_by=created_by,
                bearer_token=bearer_token, requester_sub=requester_sub)
        except Exception as exc:
            # Never leave a half-built draft in the approval queue.
            try:
                await intake.delete_submission(submission_id)
            except Exception as cleanup:  # noqa: BLE001
                # The cleanup failed too, which usually means the failure was
                # never about this household - an import error or a dead
                # connection breaks the delete the same way it broke the save.
                # Name the draft in the message as well as the log: an orphan
                # nobody can find is an orphan nobody removes.
                _logger.error("ORPHANED DRAFT %s could not be deleted: %s",
                              submission_id, cleanup)
                raise RuntimeError(
                    f"{exc}. A draft submission was left behind and could not "
                    f"be removed: {submission_id}. Delete it from the "
                    f"submissions list.") from exc
            raise
        return submission_id, await self._issued_reference(submission_id)

    @staticmethod
    async def _issued_reference(submission_id) -> str | None:
        """The reference the intake hook issued, HH-<year>-<number>.

        Only read back for the import's table: the submission has already
        succeeded, so failing to read it must not mark the household failed.
        """
        try:
            issued = await _registry_rows(
                "select functional_record_id from g2p_intake_form_refugee_households "
                "where submission_id = :sid and functional_record_id is not null "
                "limit 1", {"sid": str(submission_id)})
        except Exception as exc:  # noqa: BLE001
            _logger.warning("reference of %s not read back: %s", submission_id, exc)
            return None
        return issued[0]["functional_record_id"] if issued else None

    # ---------------------------------------------------------- 5. approval
    async def _approval_rows(self, batch_id: str) -> list[dict]:
        """Every submitted household of this batch, with where its approval got to.

        Read from the platform's OWN submission table, never mirrored into our
        batch row. The approval is the platform's to decide and AWE's to
        record; a copy of it here would be a second truth that drifts the first
        time a submission is approved from the Tasks queue instead.
        """
        return await _registry_rows(
            "select h.import_household_id, h.progres_id, h.first_line, "
            "       h.submission_id, s.approval_status, s.awe_request_id, "
            "       s.awe_request_status_summary "
            "from g2p_rpcms_import_households h "
            "join g2p_intake_form_submissions s "
            "  on s.submission_id::text = h.submission_id "
            "where h.batch_id = :b and h.submission_id is not null "
            "order by h.first_line", {"b": batch_id})

    async def approve(self, batch_id: str, limit: int = 0,
                      approved_by: str = "bulk-import",
                      bearer_token: str | None = None,
                      note: str | None = None) -> dict:
        """Approve this batch's submissions, without leaving the import screen.

        WHY THIS EXISTS. Every household an import submits waits in the same
        approval queue as a typed-in one, which is right: the gate is what
        makes an import a faster way to type rather than a side door. But the
        officer had just read every row's checks and ProGres answer on THIS
        screen, and then had to find the same five submissions one at a time in
        Tasks to approve what they had already reviewed. For a file of five
        that is tedious; for a file of five hundred it is not work anyone would
        do, and the households would simply never reach the register.

        So the gate stays and the walk goes. This approves through the
        platform's own approval service with the officer's own token, so AWE
        records who approved and when, every validation the Tasks screen runs
        still runs, and the result is the same record by the same route.

        One at a time, like the other passes: `limit=1` approves the next one
        and returns, so the screen can show progress and be stopped. The
        register row appears a moment later, when AWE calls the registry back.
        """
        from openg2p_registry_core.controller_services.g2p_awe_proxy_controller_service import (
            REGISTRY_INTAKE_FORM_ARTIFACT,
            G2PAweProxyControllerService,
        )
        from openg2p_registry_core.helpers.awe_status_summary import (
            parse_awe_request_status_summary,
        )
        from openg2p_registry_core.schemas.awe_proxy import (
            ListTasksForRequestPayload,
            SubmitAweTaskDecisionRequestPayload,
        )

        token = (bearer_token or "").strip()
        if not token:
            # Deliberately NOT falling back to the service token the way
            # submitting does. Submitting asks for a decision; approving IS the
            # decision, and AWE records a name against it. A machine account
            # approving on an officer's behalf would be a worse answer than
            # this refusal.
            raise PermissionError(
                "Approving needs your own staff session, because the approval "
                "is recorded against you. Approve from the import screen in "
                "the staff UI.")

        awe = G2PAweProxyControllerService.get_component()
        rows = await self._approval_rows(batch_id)
        pending = [r for r in rows if (r["approval_status"] or "PENDING") == "PENDING"]
        if limit and limit > 0:
            pending = pending[:limit]

        approved: list[dict] = []
        refused: list[dict] = []
        for row in pending:
            named = {"line": row["first_line"], "progres_id": row["progres_id"],
                     "submission_id": row["submission_id"]}
            try:
                if not row["awe_request_id"]:
                    raise RuntimeError(
                        "it has no approval request, so there is nothing to "
                        "approve - it was submitted while AWE was unconfigured")
                _status, stage = parse_awe_request_status_summary(
                    row["awe_request_status_summary"])
                tasks = await awe.list_tasks_for_request(
                    ListTasksForRequestPayload(request_id=row["awe_request_id"]),
                    bearer_token=token)
                items = (tasks or {}).get("items") or []
                task = next((t for t in items
                             if str(t.get("status") or "").lower() == "open"), None)
                if task is None:
                    raise RuntimeError(
                        "it has no open approval task - someone may have "
                        "decided it already, or it is waiting on a later stage")
                await awe.submit_task_decision(
                    SubmitAweTaskDecisionRequestPayload(
                        task_id=str(task.get("id")),
                        action="approve",
                        comment=note or "Approved from the CSV import screen",
                        artifact_id=row["submission_id"],
                        artifact_type=REGISTRY_INTAKE_FORM_ARTIFACT,
                        current_stage=int(stage or task.get("stage_order") or 1)),
                    bearer_token=token)
                approved.append(named)
            except Exception as exc:  # noqa: BLE001 - one refusal is not the batch's
                message = getattr(exc, "message", None) or str(exc)
                _logger.warning("approve %s failed: %s", row["progres_id"], message)
                refused.append({**named, "reason": message})

        _logger.info("import %s approval pass by %s: %s approved, %s refused",
                     batch_id, approved_by, len(approved), len(refused))
        out = await self.summary(batch_id)
        out["approved_now"] = approved
        out["not_approved"] = refused
        return out

    # ------------------------------------------------- what an officer reads
    async def _recount(self, batch_id: str) -> None:
        """Recompute the batch counters from the households themselves.

        Derived, never incremented: a counter that is added to drifts the first
        time a pass is interrupted, and this table exists to be believed.
        """
        rows = await _registry_rows(
            "select state, count(*) as n from g2p_rpcms_import_households "
            "where batch_id = :b group by state", {"b": batch_id})
        counts = {r["state"]: r["n"] for r in rows}
        async with _session_maker()() as session:
            batch = await session.get(G2PRpcmsImportBatch, batch_id)
            if batch is None:
                return
            batch.households_total = sum(counts.values())
            batch.households_invalid = counts.get(HouseholdState.INVALID, 0)
            batch.auth_yes = (counts.get(HouseholdState.AUTHENTICATED, 0)
                              + counts.get(HouseholdState.SUBMITTED, 0)
                              + counts.get(HouseholdState.SUBMIT_FAILED, 0))
            batch.auth_no = counts.get(HouseholdState.NOT_AUTHENTICATED, 0)
            batch.auth_unavailable = counts.get(HouseholdState.PROGRES_UNAVAILABLE, 0)
            batch.submitted = counts.get(HouseholdState.SUBMITTED, 0)
            batch.submit_failed = counts.get(HouseholdState.SUBMIT_FAILED, 0)
            if not counts:
                # Nothing staged: the file is accepted but its columns are not
                # matched yet (or the mapping produced no record at all).
                batch.state = (BatchState.UNMAPPED if batch.state == BatchState.UNMAPPED
                               else batch.state)
            elif counts.get(HouseholdState.READY, 0):
                batch.state = BatchState.STAGED          # ProGres still to run
            elif (counts.get(HouseholdState.PROGRES_UNAVAILABLE, 0)
                  or counts.get(HouseholdState.AUTHENTICATED, 0)):
                batch.state = BatchState.AUTHENTICATED   # something can still be done
            else:
                batch.state = BatchState.COMPLETED       # nothing left to do
            session.add(batch)
            await session.commit()

    async def summary(self, batch_id: str) -> dict:
        """The batch row, plus the one line that says what to do next."""
        async with _session_maker()() as session:
            batch = await session.get(G2PRpcmsImportBatch, batch_id)
            if batch is None:
                raise LookupError(f"No import batch {batch_id}")
            out = self._as_summary(batch)
        # Counted from the platform's submission table on every read, not
        # stored on the batch: the same submission may be approved from the
        # Tasks queue, and this screen must agree with that.
        counts: dict[str, int] = {}
        for row in await self._approval_rows(batch_id):
            key = (row["approval_status"] or "PENDING").upper()
            counts[key] = counts.get(key, 0) + 1
        out["awaiting_approval"] = counts.get("PENDING", 0)
        out["approved"] = counts.get("APPROVED", 0)
        out["rejected"] = counts.get("REJECTED", 0)
        out["next_step"] = self._next_step(batch, out["awaiting_progres"],
                                           out["awaiting_approval"], out["approved"])
        return out

    @staticmethod
    def _as_summary(batch) -> dict:
        waiting = (batch.households_total - batch.households_invalid
                   - batch.auth_yes - batch.auth_no - batch.auth_unavailable)
        return {
            "batch_id": batch.batch_id,
            "file_name": batch.file_name,
            "uploaded_by": batch.uploaded_by,
            "uploaded_at": batch.uploaded_at.isoformat() if batch.uploaded_at else None,
            "state": batch.state,
            "headers": batch.headers or [],
            "column_mapping": batch.column_mapping or {},
            "columns_matched": bool(batch.mapped_columns_at),
            "file_errors": batch.file_errors or [],
            "lines_total": batch.lines_total,
            "households_total": batch.households_total,
            "households_invalid": batch.households_invalid,
            "awaiting_progres": max(waiting, 0),
            "auth_yes": batch.auth_yes,
            "auth_no": batch.auth_no,
            "auth_unavailable": batch.auth_unavailable,
            "submitted": batch.submitted,
            "submit_failed": batch.submit_failed,
            "progres_is_mock": is_mock("progres"),
            "next_step": RpcmsBulkImportService._next_step(batch, max(waiting, 0)),
        }

    @staticmethod
    def _next_step(batch, waiting: int, awaiting_approval: int = 0,
                   approved: int = 0) -> str:
        if batch.state == BatchState.REJECTED:
            n = len(batch.file_errors or [])
            return (f"The file was refused: {n} problem"
                    f"{'' if n == 1 else 's'} with its columns. Fix the file and "
                    f"upload it again - nothing was stored.")
        if batch.state == BatchState.DISCARDED:
            return "Discarded."
        # These lines are shown on the import SCREEN, so they name its buttons.
        # They used to say "Run authenticate" / "Run submit" - the CLI's words -
        # which meant nothing to an officer looking at buttons.
        if batch.state == BatchState.UNMAPPED or not batch.mapped_columns_at:
            return ("Match this file's columns to the form's fields below, then "
                    "press Apply and check the file.")
        if batch.households_total == 0:
            return ("The mapping produced no record. Check that the column matched "
                    "to the household's ID really holds one.")
        if waiting:
            return (f"{waiting} household{'' if waiting == 1 else 's'} ready for "
                    f"ProGres v4. Press Authenticate with ProGres v4.")
        if batch.auth_unavailable:
            return (f"ProGres could not be reached for {batch.auth_unavailable} "
                    f"household(s). Press Authenticate with ProGres v4 again when "
                    f"there is a connection - they have no verdict, only no answer.")
        submittable = batch.auth_yes - batch.submitted
        if submittable > 0:
            if batch.submit_failed:
                # Saying "ready to register" after every one of them failed is
                # how an officer ends up running the same pass forever.
                return (f"{batch.submit_failed} household"
                        f"{'' if batch.submit_failed == 1 else 's'} could not be "
                        f"registered - each one carries the reason. Fix what it "
                        f"names and press Register for approval again.")
            return (f"{submittable} authenticated household"
                    f"{'' if submittable == 1 else 's'} ready. Press Register for "
                    f"approval.")
        if batch.submitted:
            tail = (f" {batch.submit_failed} could not be submitted."
                    if batch.submit_failed else "")
            # A submitted household is NOT in the register yet, which is why
            # the assignment screens cannot see it. Say what is left to do, and
            # name the button that does it, rather than leaving an officer to
            # find the same submissions again in the Tasks queue.
            if awaiting_approval:
                return (f"{awaiting_approval} household"
                        f"{'' if awaiting_approval == 1 else 's'} submitted and "
                        f"waiting for approval. Press Approve and register - "
                        f"they only reach the register, and the assignment "
                        f"screens, once approved." + tail)
            if approved:
                return (f"{approved} household{'' if approved == 1 else 's'} "
                        f"approved and in the register. Assign them to a partner, "
                        f"then to a programme." + tail)
            return (f"{batch.submitted} household"
                    f"{'' if batch.submitted == 1 else 's'} submitted and waiting "
                    f"for approval in the registry's queue. Once approved, assign "
                    f"them to a partner and then to a programme." + tail)
        return ("Nothing can be registered from this file: "
                f"{batch.households_invalid} failed the checks and "
                f"{batch.auth_no} were not authenticated by ProGres.")

    async def batches(self, limit: int = 25) -> list[dict]:
        async with _session_maker()() as session:
            rows = (await session.scalars(
                select(G2PRpcmsImportBatch)
                .order_by(G2PRpcmsImportBatch.uploaded_at.desc())
                .limit(limit))).all()
            out = [self._as_summary(b) for b in rows]
        # One query for the whole list: the list page must say the same next
        # step as the batch page, and that depends on the approvals.
        counted = await _registry_rows(
            "select h.batch_id, coalesce(s.approval_status, 'PENDING') as status, "
            "       count(*) as n "
            "from g2p_rpcms_import_households h "
            "join g2p_intake_form_submissions s "
            "  on s.submission_id::text = h.submission_id "
            "where h.batch_id = any(:ids) group by 1, 2",
            {"ids": [b["batch_id"] for b in out]}) if out else []
        by_batch: dict[str, dict] = {}
        for row in counted:
            by_batch.setdefault(row["batch_id"], {})[row["status"].upper()] = row["n"]
        for batch, summary in zip(rows, out, strict=True):
            counts = by_batch.get(summary["batch_id"], {})
            summary["awaiting_approval"] = counts.get("PENDING", 0)
            summary["approved"] = counts.get("APPROVED", 0)
            summary["rejected"] = counts.get("REJECTED", 0)
            summary["next_step"] = self._next_step(
                batch, summary["awaiting_progres"],
                summary["awaiting_approval"], summary["approved"])
        return out

    async def households(self, batch_id: str, state: str | None = None,
                         limit: int = 500) -> list[dict]:
        """THE TABLE. One line per entry, with its ProGres answer."""
        async with _session_maker()() as session:
            query = select(G2PRpcmsImportHousehold).where(
                G2PRpcmsImportHousehold.batch_id == batch_id)
            if state:
                query = query.where(G2PRpcmsImportHousehold.state == state.upper())
            query = query.order_by(G2PRpcmsImportHousehold.first_line).limit(limit)
            found = (await session.scalars(query)).all()
        # The place as people say it - "Kyaka II › Zone 1" - beside the code
        # the file carried. An officer reads names; the code is what they fix.
        names = await self._location_names([h.location_code for h in found])
        # Where each submitted household's approval got to, from the platform's
        # own table: a household is only in the register once this says APPROVED.
        approvals = {r["submission_id"]: (r["approval_status"] or "PENDING").upper()
                     for r in await self._approval_rows(batch_id)}
        return [{
                "line": h.first_line,
                "progres_id": h.progres_id,
                "head_progres_id": h.head_progres_id,
                "members_included": h.members_included,
                "location_code": h.location_code,
                "location_name": names.get(h.location_code or ""),
                "members": h.member_count,
                "state": h.state,
                "progres_outcome": h.progres_outcome,
                "progres_reference": h.progres_reference,
                "progres_at": h.progres_at.isoformat() if h.progres_at else None,
                "progres_attempts": h.progres_attempts,
                "submission_id": h.submission_id,
                "household_reference": h.functional_record_id,
                "approval_status": approvals.get(h.submission_id),
                "errors": h.errors or [],
                "submit_error": h.submit_error,
            } for h in found]

    async def _location_names(self, codes: list[str | None]) -> dict[str, str]:
        """code -> readable place, from PBMS's mirror of Master Data.

        Best effort: a name that cannot be read leaves the code on screen,
        which is what the screen showed before.
        """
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

    async def members(self, batch_id: str, only_invalid: bool = False,
                      limit: int = 2000) -> list[dict]:
        async with _session_maker()() as session:
            query = select(G2PRpcmsImportMember).where(
                G2PRpcmsImportMember.batch_id == batch_id)
            if only_invalid:
                query = query.where(G2PRpcmsImportMember.valid.is_(False))
            query = query.order_by(G2PRpcmsImportMember.line_number).limit(limit)
            return [{
                "line": m.line_number,
                "progres_id": m.progres_id,
                "individual_progres_id": m.individual_progres_id,
                "included": m.included is not False,
                "note": m.note,
                "progres_outcome": m.progres_outcome,
                "progres_reference": m.progres_reference,
                "member_name": m.member_name,
                "sex": m.sex,
                "age": m.age,
                "relationship_to_head": m.relationship_to_head,
                "valid": m.valid,
                "errors": m.errors or [],
            } for m in (await session.scalars(query)).all()]

    async def discard(self, batch_id: str) -> dict:
        """Throw a staged batch away. Submitted households are NOT touched:
        they are real submissions in the approval queue by then, and deleting
        the staging row must not look like undoing them."""
        async with _session_maker()() as session:
            batch = await session.get(G2PRpcmsImportBatch, batch_id)
            if batch is None:
                raise LookupError(f"No import batch {batch_id}")
            await session.execute(text(
                "delete from g2p_rpcms_import_members where batch_id = :b"),
                {"b": batch_id})
            await session.execute(text(
                "delete from g2p_rpcms_import_households where batch_id = :b "
                "and state <> :submitted"),
                {"b": batch_id, "submitted": HouseholdState.SUBMITTED})
            batch.state = BatchState.DISCARDED
            session.add(batch)
            await session.commit()
            return self._as_summary(batch)
