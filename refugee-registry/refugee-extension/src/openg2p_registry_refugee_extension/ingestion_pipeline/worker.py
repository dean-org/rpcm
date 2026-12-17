"""Configure the native ingestion worker and route imported PMT to AWE."""

import asyncio
import logging
import os

import httpx
from celery.signals import worker_process_init
from openg2p_registry_celery_worker.main import celery_app
from openg2p_registry_celery_worker.engine import Engine
from openg2p_registry_core.models import (
    DataModel,
    G2PRegisterChangeRequest,
    G2PRegisterChangeRequestPayload,
    IncomingClassifiedData,
)
from openg2p_registry_core.services.g2p_awe_integration_service import (
    G2PAweIntegrationService,
)
from openg2p_registry_core.services.g2p_change_request_section_payload_service import (
    G2PChangeRequestSectionPayloadService,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

if G2PChangeRequestSectionPayloadService.get_component() is None:
    G2PChangeRequestSectionPayloadService()

logger = logging.getLogger(__name__)
TASK_NAME = "rpcms.start_imported_pmt_approvals"


@worker_process_init.connect
def configure_worker_sessions(**kwargs):
    """Give tasks fresh connections because the platform uses a loop per task module."""
    engine = create_async_engine(Engine.get_async_engine().url, poolclass=NullPool)
    Engine.get_async_session_maker().configure(bind=engine)


@celery_app.task(name=TASK_NAME)
def start_imported_pmt_approvals():
    token_url = os.environ.get("RPCMS_AWE_TOKEN_URL")
    if token_url:
        asyncio.run(_start_imported_pmt_approvals(token_url))


async def _start_imported_pmt_approvals(token_url):
    # Use a separate pool because the platform's ingestion tasks own their
    # event loops and async sessions.
    engine = create_async_engine(Engine.construct_async_db_datasource(), poolclass=NullPool)
    sessions = async_sessionmaker(engine)
    request = G2PRegisterChangeRequest
    try:
        async with sessions() as session:
            request_ids = (await session.scalars(
                select(request.change_request_id)
                .join(IncomingClassifiedData, request.change_request_id == IncomingClassifiedData.change_request_id)
                .join(DataModel, IncomingClassifiedData.data_model_id == DataModel.data_model_id)
                .where(
                    DataModel.data_model_mnemonic == "ODK_PMT_UPDATE",
                    request.section_id == "refugee_household_pmt_section",
                    request.approval_status == "PENDING",
                    request.awe_request_id.is_(None),
                )
                .distinct()
            )).all()
        if not request_ids:
            return

        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(token_url, data={
                "grant_type": "client_credentials",
                "client_id": os.environ["RPCMS_AWE_CLIENT_ID"],
                "client_secret": os.environ["RPCMS_AWE_CLIENT_SECRET"],
            })
            response.raise_for_status()
            token = response.json()["access_token"]

        workflow = G2PAweIntegrationService.get_component()
        for request_id in request_ids:
            try:
                async with sessions.begin() as session:
                    change_request = await session.get(request, request_id, with_for_update=True)
                    if not change_request or change_request.approval_status != "PENDING" or change_request.awe_request_id:
                        continue
                    payload = await session.get(G2PRegisterChangeRequestPayload, request_id)
                    await workflow.start_change_request_workflow(
                        session, change_request, payload.change_payload if payload else None,
                        bearer_token=token, requester=change_request.created_by,
                    )
            except Exception:
                logger.exception("Could not start the approval workflow for PMT request %s", request_id)
    finally:
        await engine.dispose()


__all__ = ["celery_app"]
