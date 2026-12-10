"""The household's own reference: HH-<year>-<number>, issued by RPCMS.

WHY A GENERATED ID (8 Dec 2026)
  Until then a household was known by its head's ProGres ID, which was also
  its `functional_record_id`. Every member now has their own ProGres ID, and a
  household is a group of them: no single person's number is the household's.
  A household whose head changes keeps its reference.

  The head's ProGres ID is still on the household (`progres_id`), derived from
  the members list, because the assistance ledger and PBMS key on it.

WHY A POSTGRES SEQUENCE AND NOT THE PLATFORM'S ID GENERATOR
  The platform allocates functional IDs from an external id-generator service
  that has no id type for this register (it answers 404/IDG-003), which is
  what left records stuck with TEMP-<uuid> references. A sequence in the
  registry's own database is unique without coordination, survives restarts,
  and needs nothing configured.

  A number taken and then not used (a form abandoned before approval) is a
  gap, not a fault: references are unique, not consecutive.
"""

from datetime import date

SEQUENCE = "rpcms_household_number_seq"
PREFIX = "HH"


def format_household_id(number: int, year: int | None = None) -> str:
    return f"{PREFIX}-{year or date.today().year}-{int(number):06d}"


async def ensure_sequence(conn) -> None:
    from sqlalchemy import text

    await conn.execute(text(f"create sequence if not exists {SEQUENCE}"))


async def next_household_id() -> str:
    """A new, never-issued household reference. Commits on its own
    connection: a sequence is not transactional anyway, and the caller's
    transaction may still be rolled back."""
    from openg2p_fastapi_common.context import dbengine
    from sqlalchemy import text

    async with dbengine.get().begin() as conn:
        await ensure_sequence(conn)
        number = (await conn.execute(text(f"select nextval('{SEQUENCE}')"))).scalar_one()
    return format_household_id(number)
