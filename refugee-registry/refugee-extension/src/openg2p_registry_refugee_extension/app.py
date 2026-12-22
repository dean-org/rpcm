# ruff: noqa: E402
"""RPCMS registry extension initializer.

Mirrors farmer-extension/app.py: the platform base image supplies the runtime,
and this module is selected at run time by

    REGISTRY_EXTENSION_MODULE=openg2p_registry_refugee_extension

`migrate_database` creates each register's three tables (register, history,
intake form) in dependency order: the two top-level REGISTERs first, then the
shared ledger that references them, then the child TABLEs.
"""

import asyncio
import logging

from .config import Settings

_config = Settings.get_config()

from openg2p_fastapi_common.app import Initializer as BaseInitializer
from openg2p_fastapi_common.context import component_registry
from openg2p_registry_core.app import Initializer as CoreInitializer
from openg2p_registry_core.services.intake_form_data_service import (
    G2PIntakeFormDataService,
)

from .register_domain.models import (
    G2PIntakeFormAssistanceLedger,
    G2PIntakeFormHouseholdMember,
    G2PRegisterHistoryHouseholdMember,
    G2PRegisterHouseholdMember,
    G2PIntakeFormAssistanceReferral,
    G2PIntakeFormIdRenewalRequest,
    G2PIntakeFormNGOPartner,
    G2PIntakeFormRefugeeHousehold,
    G2PIntakeFormSelfRelianceSurvey,
    G2PRegisterAssistanceLedger,
    G2PRegisterAssistanceReferral,
    G2PRegisterHistoryAssistanceLedger,
    G2PRegisterHistoryAssistanceReferral,
    G2PRegisterHistoryIdRenewalRequest,
    G2PRegisterHistoryNGOPartner,
    G2PRegisterHistoryRefugeeHousehold,
    G2PRegisterHistorySelfRelianceSurvey,
    G2PRegisterIdRenewalRequest,
    G2PRegisterNGOPartner,
    G2PRegisterRefugeeHousehold,
    G2PRegisterSelfRelianceSurvey,
)
from .register_domain.services import (
    G2PRefugeeIntakeFormDataService,
    SelfRelianceScoreService,
)
from .assignment import (
    G2PRpcmsAssignment,
    G2PRpcmsProgrammeEnrolment,
    RpcmsAssignmentController,
    RpcmsAssignmentService,
)
from .bulk_import import (
    G2PRpcmsImportBatch,
    G2PRpcmsImportHousehold,
    G2PRpcmsImportMapping,
    G2PRpcmsImportMember,
    RpcmsBulkImportService,
    RpcmsHouseholdImportController,
)

from .partner_correction import (
    G2PRpcmsPartnerCorrection,
    RpcmsPartnerCorrectionController,
    RpcmsPartnerCorrectionService,
)

from .register_domain.services.household_ids import SEQUENCE as HOUSEHOLD_SEQUENCE

_logger = logging.getLogger(_config.logging_default_logger_name)


async def _add_missing_columns(models) -> None:
    """Add columns introduced after a table was first created.

    The platform's `create_migrate` is `metadata.create_all`, which creates a
    missing TABLE but never adds a missing COLUMN to one that exists. Without
    this, a registry created before a field was added would fail on its first
    insert. Additive only: nothing is altered. Retired columns are dropped
    separately, by name (_drop_retired_columns).
    """
    from openg2p_fastapi_common.context import dbengine
    from sqlalchemy import inspect as sa_inspect

    def sync(sconn):
        inspector = sa_inspect(sconn)
        for model in models:
            table = model.__table__
            if not inspector.has_table(table.name):
                continue
            existing = {c["name"] for c in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in existing:
                    continue
                coltype = column.type.compile(dialect=sconn.dialect)
                _logger.info("adding column %s.%s", table.name, column.name)
                sconn.exec_driver_sql(
                    f'ALTER TABLE "{table.name}" ADD COLUMN IF NOT EXISTS '
                    f'"{column.name}" {coltype}'
                )

    async with dbengine.get().begin() as conn:
        await conn.run_sync(sync)


# Columns RPCMS no longer has (dropped 11 Dec 2026), all of them empty:
#   programme_code         superseded by g2p_rpcms_programme_enrolments (8 Dec)
#   village                Master Data has no village level, so never filled
#   id_expiry_date         paused 25 Nov 2026 and off every screen
#   registered_by_partner, mapped_by, mapped_at (staging only)
#                          removed from the import models on 24 Nov 2026
# A household's register row, its history and its intake form share the
# columns, so all three lose them. registered_by_partner stays on households.
_HOUSEHOLD_TABLES = ("g2p_register_refugee_households",
                     "g2p_register_history_refugee_households",
                     "g2p_intake_form_refugee_households")
RETIRED_COLUMNS = {
    **{t: ("programme_code", "village", "id_expiry_date") for t in _HOUSEHOLD_TABLES},
    "g2p_rpcms_import_batches": ("programme_code", "registered_by_partner",
                                 "mapped_by", "mapped_at"),
    "g2p_rpcms_import_households": ("programme_code", "registered_by_partner",
                                    "id_expiry_date"),
}


async def _drop_retired_columns() -> None:
    """Drop RETIRED_COLUMNS where they still exist. Runs after the
    programme_code enrolment backfill, which is the only reader."""
    for table, columns in RETIRED_COLUMNS.items():
        drops = ", ".join(f'DROP COLUMN IF EXISTS "{c}"' for c in columns)
        await _backfill(f'ALTER TABLE IF EXISTS "{table}" {drops}')


async def _backfill(sql: str) -> None:
    """Run one idempotent data backfill statement."""
    from openg2p_fastapi_common.context import dbengine
    from sqlalchemy import text

    async with dbengine.get().begin() as conn:
        result = await conn.execute(text(sql))
        if (result.rowcount or 0) > 0:  # DDL reports -1
            _logger.info("backfilled %s row(s): %s", result.rowcount, sql)


def _install_component_override(instance, base_cls) -> None:
    """Place `instance` ahead of every other registered `base_cls` component.

    `get_component()` returns the FIRST registered instance of a class, and the
    API main constructs the core initializer before this one, so the subclass
    has to be moved in front of the core instance or it is never used. Same
    approach as farmer-registry.
    """
    registry = component_registry
    if instance in registry:
        registry.remove(instance)
    first = next(
        (i for i, c in enumerate(registry) if isinstance(c, base_cls)), len(registry)
    )
    registry.insert(first, instance)


class Initializer(BaseInitializer):
    def initialize(self, **kwargs):
        super().initialize()
        CoreInitializer().initialize()

        # External verification on intake: ProGres for households, URSB and the
        # NGO Bureau for partners. Must sit AHEAD of the core intake service.
        _install_component_override(
            G2PRefugeeIntakeFormDataService(), G2PIntakeFormDataService
        )

        # Register the domain services with the component registry.
        SelfRelianceScoreService()

        # Bulk household import from a CSV. The service must exist before the
        # controller, which resolves it in its constructor. The controller
        # mounts its own router, so the endpoints appear in whichever API
        # process loaded this extension.
        RpcmsBulkImportService()
        # post_init() is what mounts the router: BaseController only builds it,
        # and the platform calls post_init() on each controller by hand (see
        # openg2p_registry_staff_api/app.py). Without it the endpoints exist as
        # methods and appear nowhere in the API.
        RpcmsHouseholdImportController().post_init()

        # Assigning registered households to a partner, then to a programme.
        # Separate from the import on purpose: the pool is the REGISTER, not an
        # upload, so a household that arrived through the staff form is
        # assigned on the same screen as one that came from a file.
        RpcmsAssignmentService()
        RpcmsAssignmentController().post_init()

        # "Correct and resubmit" on a rejected partner registration (22 Dec
        # 2026): a new draft with what the partner typed copied over.
        RpcmsPartnerCorrectionService()
        RpcmsPartnerCorrectionController().post_init()

    def migrate_database(self, args):
        async def migrate():
            _logger.info("Migrating RPCMS registry extension database")

            # 1. Top-level registers.
            await G2PRegisterRefugeeHousehold.create_migrate()
            await G2PRegisterHistoryRefugeeHousehold.create_migrate()
            await G2PIntakeFormRefugeeHousehold.create_migrate()

            await G2PRegisterNGOPartner.create_migrate()
            await G2PRegisterHistoryNGOPartner.create_migrate()
            await G2PIntakeFormNGOPartner.create_migrate()

            # 2. The shared assistance ledger - RETIRED 17 Dec 2026, kept
            #    dormant: no screen or code path reads or writes it, but the
            #    tables stay so no recorded row is dropped.
            await G2PRegisterAssistanceLedger.create_migrate()
            await G2PRegisterHistoryAssistanceLedger.create_migrate()
            await G2PIntakeFormAssistanceLedger.create_migrate()

            # Referrals hang off the ledger: a blocked attempt references the
            # ledger row it collided with.
            await G2PRegisterAssistanceReferral.create_migrate()
            await G2PRegisterHistoryAssistanceReferral.create_migrate()
            await G2PIntakeFormAssistanceReferral.create_migrate()

            # 3. Child tables of RefugeeHousehold.
            await G2PRegisterSelfRelianceSurvey.create_migrate()
            await G2PRegisterHistorySelfRelianceSurvey.create_migrate()
            await G2PIntakeFormSelfRelianceSurvey.create_migrate()

            await G2PRegisterIdRenewalRequest.create_migrate()
            await G2PRegisterHistoryIdRenewalRequest.create_migrate()
            await G2PIntakeFormIdRenewalRequest.create_migrate()

            await G2PRegisterHouseholdMember.create_migrate()
            await G2PRegisterHistoryHouseholdMember.create_migrate()
            await G2PIntakeFormHouseholdMember.create_migrate()

            # 4. Bulk-import staging. Not registers: a CSV is checked and
            #    authenticated here before it becomes submissions. Independent
            #    of the registers, so the order does not matter.
            await G2PRpcmsImportBatch.create_migrate()
            await G2PRpcmsImportHousehold.create_migrate()
            await G2PRpcmsImportMember.create_migrate()
            await G2PRpcmsImportMapping.create_migrate()

            # 4b. The assignment trail. Independent of everything above: it
            #     records decisions about register rows that already exist.
            await G2PRpcmsAssignment.create_migrate()
            # 4c. Programme enrolments (8 Dec 2026): a household may be in
            #     several programmes, so they are rows, not a column.
            await G2PRpcmsProgrammeEnrolment.create_migrate()
            # 4d. Which rejected partner registration each correction draft
            #     corrects (22 Dec 2026).
            await G2PRpcmsPartnerCorrection.create_migrate()

            # 5. Columns added since the tables were first created.
            await _add_missing_columns([
                G2PRegisterRefugeeHousehold,
                G2PRegisterHistoryRefugeeHousehold,
                G2PIntakeFormRefugeeHousehold,
                G2PRegisterNGOPartner,
                G2PRegisterHistoryNGOPartner,
                G2PIntakeFormNGOPartner,
                # Members gained their own ProGres ID and its answer (8 Dec 2026).
                G2PRegisterHouseholdMember,
                G2PRegisterHistoryHouseholdMember,
                G2PIntakeFormHouseholdMember,
                # Staging tables gain columns too (the raw file, its mapping):
                # an existing table has to grow them or the first upload after
                # an upgrade fails.
                G2PRpcmsImportBatch,
                G2PRpcmsImportHousehold,
                G2PRpcmsImportMember,
                G2PRpcmsImportMapping,
                G2PRpcmsAssignment,
                G2PRpcmsProgrammeEnrolment,
            ])
            # The counter behind household references, HH-<year>-<number>.
            await _backfill(f"CREATE SEQUENCE IF NOT EXISTS {HOUSEHOLD_SEQUENCE}")
            # One programme per household became many (8 Dec 2026): enrol
            # every household in the programme its old column named, while
            # that column still exists - _drop_retired_columns removes it
            # next. Guarded on ANY enrolment for the pair, so a withdrawal is
            # not undone.
            await _backfill(
                "DO $$ BEGIN IF EXISTS (SELECT 1 FROM information_schema.columns "
                "  WHERE table_name = 'g2p_register_refugee_households' "
                "    AND column_name = 'programme_code') THEN "
                "INSERT INTO g2p_rpcms_programme_enrolments "
                "  (enrolment_id, internal_record_id, progres_id, programme_code, "
                "   status, enrolled_by, enrolled_at) "
                "SELECT gen_random_uuid()::text, h.internal_record_id, h.progres_id, "
                "       h.programme_code, 'ACTIVE', 'migration: programme_code', now() "
                "FROM g2p_register_refugee_households h "
                "WHERE h.programme_code IS NOT NULL AND h.programme_code <> '' "
                "  AND NOT EXISTS (SELECT 1 FROM g2p_rpcms_programme_enrolments e "
                "    WHERE e.internal_record_id = h.internal_record_id "
                "      AND e.programme_code = h.programme_code); "
                "END IF; END $$"
            )
            await _drop_retired_columns()
            await _backfill(
                "UPDATE g2p_register_refugee_households h SET programmes = ("
                "  SELECT string_agg(e.programme_code, ', ' ORDER BY e.programme_code) "
                "  FROM g2p_rpcms_programme_enrolments e "
                "  WHERE e.internal_record_id = h.internal_record_id "
                "    AND e.status = 'ACTIVE') "
                "WHERE h.programmes IS NULL AND EXISTS (SELECT 1 FROM "
                "  g2p_rpcms_programme_enrolments e WHERE e.status = 'ACTIVE' "
                "  AND e.internal_record_id = h.internal_record_id)"
            )
            # Members aged 60 or over, counted for households that have
            # members (the rest keep their typed counts, as before).
            await _backfill(
                "UPDATE g2p_register_refugee_households h SET "
                "  number_of_elderly_members = (SELECT count(*) FROM "
                "    g2p_register_household_members m WHERE "
                "    m.link_internal_record_id = h.internal_record_id "
                "    AND m.record_status = 'ACTIVE' AND m.age >= 60) "
                "WHERE h.number_of_elderly_members IS NULL AND EXISTS (SELECT 1 FROM "
                "  g2p_register_household_members m WHERE "
                "  m.link_internal_record_id = h.internal_record_id "
                "  AND m.record_status = 'ACTIVE')"
            )
            # Members aged 18 or over, the same way (10 Dec 2026).
            await _backfill(
                "UPDATE g2p_register_refugee_households h SET "
                "  number_of_adult_members = (SELECT count(*) FROM "
                "    g2p_register_household_members m WHERE "
                "    m.link_internal_record_id = h.internal_record_id "
                "    AND m.record_status = 'ACTIVE' AND m.age >= 18) "
                "WHERE h.number_of_adult_members IS NULL AND EXISTS (SELECT 1 FROM "
                "  g2p_register_household_members m WHERE "
                "  m.link_internal_record_id = h.internal_record_id "
                "  AND m.record_status = 'ACTIVE')"
            )
            # A partner registered before validation existed has not been
            # validated: its status is PENDING, not blank.
            await _backfill(
                "UPDATE g2p_register_ngo_partners SET validation_status = 'PENDING' "
                "WHERE validation_status IS NULL"
            )

        asyncio.run(migrate())
