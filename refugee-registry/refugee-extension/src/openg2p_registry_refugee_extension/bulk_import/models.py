"""Staging tables for the bulk household import.

NOT registers. These are operational tables: a CSV lands here, is checked here,
is authenticated against ProGres v4 here, and only then becomes real intake-form
submissions through the platform's own service. Nothing here is a system of
record - discard a batch and the registry is untouched.

Three tables, because the import has three things to show an officer:

  batch      one upload: who, when, how many, and where it has got to
  household  one entry: the thing ProGres authenticates, one ID at a time
  member     one CSV line: the people, and which cell was wrong

A household is the unit of submission; a member is the unit of the file and,
since 8 Dec 2026, of authentication: every person's own ProGres ID is asked
about. One CSV line per person, grouped by the household column - a temporary
label such as HH-1 (or, as before 10 Dec 2026, one member's ProGres ID),
repeated on each of the household's lines.
"""

import uuid
from datetime import datetime

from openg2p_fastapi_common.models import BaseORMModel
from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column


class BatchState:
    """Where an upload has got to. Counters carry the detail."""

    REJECTED = "REJECTED"            # the file itself was unusable; no rows kept
    UNMAPPED = "UNMAPPED"            # file accepted; its columns are not matched yet
    STAGED = "STAGED"                # rows stored and checked, ProGres still to run
    AUTHENTICATING = "AUTHENTICATING"
    AUTHENTICATED = "AUTHENTICATED"  # every valid household has a ProGres answer
    SUBMITTING = "SUBMITTING"
    COMPLETED = "COMPLETED"          # nothing left that could be submitted
    DISCARDED = "DISCARDED"


class HouseholdState:
    """One entry's progress through the two gates, then submission."""

    INVALID = "INVALID"                # failed a pre-check; never sent anywhere
    READY = "READY"                    # passed the pre-checks, not yet authenticated
    AUTHENTICATED = "AUTHENTICATED"    # ProGres said YES
    NOT_AUTHENTICATED = "NOT_AUTHENTICATED"  # ProGres said NO
    PROGRES_UNAVAILABLE = "PROGRES_UNAVAILABLE"  # no answer; retryable
    SUBMITTED = "SUBMITTED"
    SUBMIT_FAILED = "SUBMIT_FAILED"

    # What the ProGres pass may still change, and what submission may still change.
    AWAITING_PROGRES = (READY, PROGRES_UNAVAILABLE)
    SUBMITTABLE = (AUTHENTICATED, SUBMIT_FAILED)


class G2PRpcmsImportBatch(BaseORMModel):
    __tablename__ = "g2p_rpcms_import_batches"

    batch_id: Mapped[str] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4()))
    file_name: Mapped[str] = mapped_column(String, nullable=False)
    file_digest: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    uploaded_by: Mapped[str | None] = mapped_column(String, nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.now, index=True)
    state: Mapped[str] = mapped_column(
        String, nullable=False, default=BatchState.STAGED, index=True)

    # Set only when state is REJECTED: what was wrong with the file as a whole.
    file_errors: Mapped[list | None] = mapped_column(JSONB, nullable=True)

    # THE FILE AS IT ARRIVED, and how its columns are matched to the form.
    #
    # The upload is kept verbatim so the mapping can be changed and re-applied
    # without asking the partner for the file again: a column matched to the
    # wrong field is a thing an officer notices AFTER seeing the first errors.
    # Re-applying re-parses this text, so nothing is lost by correcting it.
    # (A production deployment with large files would put this in MinIO beside
    # the other documents and keep only the key here.)
    raw_csv: Mapped[str | None] = mapped_column(Text, nullable=True)
    headers: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    column_mapping: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    mapped_columns_by: Mapped[str | None] = mapped_column(String, nullable=True)
    mapped_columns_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # The programme and the registering partner used to be chosen here, for a
    # whole upload. They are not the import's business any more: a household is
    # submitted without them and assigned afterwards, over the register, on the
    # assignment screens. The columns are gone from the model; an existing
    # database keeps them, empty and unread, because create_migrate never drops
    # a column and dropping one by hand would be the only destructive step in
    # an otherwise additive migration.

    lines_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    households_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    households_invalid: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    auth_yes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    auth_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    auth_unavailable: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    submitted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    submit_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class G2PRpcmsImportHousehold(BaseORMModel):
    __tablename__ = "g2p_rpcms_import_households"

    import_household_id: Mapped[str] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4()))
    batch_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    first_line: Mapped[int] = mapped_column(Integer, nullable=False)

    # THE HOUSEHOLD COLUMN as the file wrote it (normalised: contract.group_key):
    # since 10 Dec 2026 a temporary label of the officer's own - HH-1, HH-2 -
    # and before that the ProGres ID of one member, which still works. Unique
    # within a batch, because it is what the lines were grouped on. It is NOT
    # the household's ID (RPCMS issues that: functional_record_id below, once
    # submitted) and not a person (head_progres_id is the head's). The column
    # keeps its old name: create_migrate never renames a column.
    progres_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    head_progres_id: Mapped[str | None] = mapped_column(String, nullable=True)
    # People in the household who will be registered: those with a ProGres ID
    # that has not been refused. member_count counts every line.
    members_included: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    id_expiry_date: Mapped[str | None] = mapped_column(String, nullable=True)
    location_code: Mapped[str | None] = mapped_column(String, nullable=True)
    member_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # The location's full chain, resolved once at staging so that submitting a
    # batch needs nothing from PBMS. Shape: G2PGeoHierarchyService's.
    geo_hierarchy: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    state: Mapped[str] = mapped_column(
        String, nullable=False, default=HouseholdState.READY, index=True)
    errors: Mapped[list | None] = mapped_column(JSONB, nullable=True)

    # ONLY what ProGres v4 is permitted to return: an answer, a reference, a time.
    # The HEAD's answer; each person's own is on their member row.
    progres_outcome: Mapped[str | None] = mapped_column(String, nullable=True)
    progres_reference: Mapped[str | None] = mapped_column(String, nullable=True)
    progres_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    progres_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    submission_id: Mapped[str | None] = mapped_column(String, nullable=True)
    functional_record_id: Mapped[str | None] = mapped_column(String, nullable=True)
    submit_error: Mapped[str | None] = mapped_column(String, nullable=True)

    __table_args__ = (
        Index("ux_rpcms_import_household_batch_progres", "batch_id", "progres_id",
              unique=True),
    )


class G2PRpcmsImportMember(BaseORMModel):
    __tablename__ = "g2p_rpcms_import_members"

    import_member_id: Mapped[str] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4()))
    batch_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    import_household_id: Mapped[str | None] = mapped_column(
        String, nullable=True, index=True)
    # The line number in the uploaded file, header counted as line 1, so that an
    # error message points at something the officer can actually find.
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)

    # The household column (see G2PRpcmsImportHousehold.progres_id).
    progres_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    # This person's own ProGres ID. Empty means they are left out.
    individual_progres_id: Mapped[str | None] = mapped_column(String, nullable=True)
    member_name: Mapped[str | None] = mapped_column(String, nullable=True)
    sex: Mapped[str | None] = mapped_column(String, nullable=True)
    age: Mapped[str | None] = mapped_column(String, nullable=True)
    relationship_to_head: Mapped[str | None] = mapped_column(String, nullable=True)

    valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    errors: Mapped[list | None] = mapped_column(JSONB, nullable=True)

    # LEFT OUT, and why: no ProGres ID in the file, or ProGres did not
    # authenticate the one given. The rest of the household goes ahead.
    # Nullable so a table that predates the column reads as "included".
    included: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=True)
    note: Mapped[str | None] = mapped_column(String, nullable=True)
    # This person's ProGres answer: Yes/No, a reference, a time. Nothing else.
    progres_outcome: Mapped[str | None] = mapped_column(String, nullable=True)
    progres_reference: Mapped[str | None] = mapped_column(String, nullable=True)
    progres_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("ux_rpcms_import_member_batch_line", "batch_id", "line_number",
              unique=True),
    )


class G2PRpcmsImportMapping(BaseORMModel):
    """A column mapping worth keeping, so the next file like it is one click.

    Keyed on a DIGEST OF THE HEADERS rather than on a partner: at upload time
    nobody has said which partner the file is for (the programme and partner
    are chosen later), but the header row is already there and it is what
    actually identifies "a file like this one". A partner that exports the
    same spreadsheet every month hits the same digest every month.
    """

    __tablename__ = "g2p_rpcms_import_mappings"

    mapping_id: Mapped[str] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4()))
    form_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    header_digest: Mapped[str] = mapped_column(String, nullable=False, index=True)
    name: Mapped[str | None] = mapped_column(String, nullable=True)
    headers: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    mapping: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.now)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    times_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (
        Index("ux_rpcms_import_mapping_form_headers", "form_id", "header_digest",
              unique=True),
    )
