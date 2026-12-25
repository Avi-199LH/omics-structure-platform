"""Analysis session routes.

An analysis is the container everything else hangs from: a gene list, the
mappings made from it, the enrichment runs over those mappings, and later the
structures and docking jobs. Creating one is the first thing a researcher does.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.analysis import (
    AnalysisCreate,
    AnalysisDetail,
    AnalysisOut,
    EnrichmentRunSummary,
    InputSetSummary,
)
from app.services import persistence

router = APIRouter(tags=["analyses"])


@router.post("/analyses", response_model=AnalysisOut, status_code=201)
def create_analysis(payload: AnalysisCreate, db: Session = Depends(get_db)) -> AnalysisOut:
    """Start a new analysis session."""
    analysis = persistence.create_analysis(
        db,
        name=payload.name,
        organism=payload.organism,
        omics_type=payload.omics_type,
        description=payload.description,
    )
    return AnalysisOut.model_validate(analysis)


@router.get("/analyses", response_model=list[AnalysisOut])
def list_analyses(limit: int = 50, db: Session = Depends(get_db)) -> list[AnalysisOut]:
    """Most recent analyses first. This is the history the dashboard shows."""
    return [
        AnalysisOut.model_validate(a)
        for a in persistence.list_analyses(db, limit=min(max(limit, 1), 200))
    ]


@router.get("/analyses/{analysis_id}", response_model=AnalysisDetail)
def get_analysis(analysis_id: str, db: Session = Depends(get_db)) -> AnalysisDetail:
    """One analysis with every mapping and enrichment run performed under it."""
    analysis = persistence.get_analysis(db, analysis_id)

    return AnalysisDetail(
        **AnalysisOut.model_validate(analysis).model_dump(),
        input_sets=[
            InputSetSummary(
                id=s.id,
                source_filename=s.source_filename,
                submitted_count=s.submitted_count,
                unique_count=s.unique_count,
                mapped_count=s.mapped_count,
                mapping_rate=round(s.mapping_rate, 4),
                created_at=s.created_at,
            )
            for s in persistence.list_input_sets(db, analysis_id)
        ],
        enrichment_runs=[
            EnrichmentRunSummary.model_validate(r)
            for r in persistence.list_enrichment_runs(db, analysis_id)
        ],
    )
