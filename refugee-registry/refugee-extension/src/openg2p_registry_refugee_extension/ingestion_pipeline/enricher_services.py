"""Validation for ODK survey rows entering the native Gen 2 ingest pipeline."""

from datetime import date
from typing import Literal

from openg2p_registry_core.interfaces.g2p_payload_enricher_interface import (
    G2PPayloadEnricherInterface,
)
from pydantic import BaseModel, Field


class OdkPmtSurvey(BaseModel):
    surveyed_on: date
    main_food_source: Literal[
        "ASSISTANCE_ONLY", "OWN_PRODUCTION_PLUS_ASSISTANCE", "MARKET_INCOME"
    ]
    has_income_source: Literal["yes", "no"]
    children_in_school: int = Field(ge=0, le=20)
    savings_group_member: Literal["yes", "no"]


class OdkPmtSurveyEnricher(G2PPayloadEnricherInterface):
    def enrich(self, data, session):
        return OdkPmtSurvey.model_validate(data).model_dump(mode="json")
