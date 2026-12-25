"""Contracts for analysis sessions and their history."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.analysis import OmicsType
from app.models.enrichment import EnrichmentSource


class AnalysisCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200, examples=["TP53 knockdown, 24h"])
    description: str | None = None
    organism: str = Field(
        "hsa",
        pattern="^[a-z]{3,4}$",
        description=(
            "KEGG organism code. Explicit by design: a silent default would make "
            "every downstream enrichment number meaningless for a non-human dataset."
        ),
    )
    omics_type: OmicsType = OmicsType.TRANSCRIPTOMICS


class AnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None
    organism: str
    omics_type: OmicsType
    created_at: datetime
    updated_at: datetime


class InputSetSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    source_filename: str | None
    submitted_count: int
    unique_count: int
    mapped_count: int
    mapping_rate: float
    created_at: datetime


class EnrichmentRunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    input_set_id: str
    source: EnrichmentSource
    organism: str
    background_size: int
    query_size: int
    pathways_tested: int
    significant_count: int
    significance_threshold: float
    source_version: str | None
    created_at: datetime


class AnalysisDetail(AnalysisOut):
    """One analysis with its history, for the dashboard."""

    input_sets: list[InputSetSummary]
    enrichment_runs: list[EnrichmentRunSummary]
