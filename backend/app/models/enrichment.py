"""Enrichment runs and their results.

Two tables rather than one, deliberately. `EnrichmentRun` stores the *question*
asked — which source, which background, which correction, what the database
version was on the day it ran. `EnrichmentResult` stores one pathway's answer.

Keeping the parameters separate from the numbers is what makes the run
reproducible. A p-value with no record of its background set is not a result,
it is a rumour.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Index, String, Text, func
from app.models.types import JSONColumn
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class EnrichmentSource(str, enum.Enum):
    KEGG = "kegg"
    REACTOME = "reactome"
    GO_BP = "go_bp"
    GO_MF = "go_mf"
    GO_CC = "go_cc"


class BackgroundMode(str, enum.Enum):
    """Where the statistical universe came from.

    ANNOTATED_IN_SOURCE: every gene the source has any annotation for. The
        usual default, and what most published tools do.
    USER_SUPPLIED: the genes the user actually measured (e.g. everything
        detected on their platform). Statistically the better choice, because a
        gene that could never have been detected was never at risk of being in
        the list.
    """

    ANNOTATED_IN_SOURCE = "annotated_in_source"
    USER_SUPPLIED = "user_supplied"


class EnrichmentRun(Base):
    __tablename__ = "enrichment_run"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    analysis_id: Mapped[str] = mapped_column(
        ForeignKey("analysis.id", ondelete="CASCADE"), index=True
    )
    input_set_id: Mapped[str] = mapped_column(
        ForeignKey("input_set.id", ondelete="CASCADE"), index=True
    )

    source: Mapped[EnrichmentSource] = mapped_column(
        Enum(EnrichmentSource, name="enrichment_source")
    )
    organism: Mapped[str] = mapped_column(String(16))

    # --- the statistical question, recorded in full ---
    background_mode: Mapped[BackgroundMode] = mapped_column(
        Enum(BackgroundMode, name="background_mode"),
        default=BackgroundMode.ANNOTATED_IN_SOURCE,
    )
    background_size: Mapped[int] = mapped_column()
    query_size: Mapped[int] = mapped_column()
    min_pathway_size: Mapped[int] = mapped_column(default=3)
    max_pathway_size: Mapped[int] = mapped_column(default=500)
    correction_method: Mapped[str] = mapped_column(String(32), default="benjamini_hochberg")
    significance_threshold: Mapped[float] = mapped_column(Float, default=0.05)

    # --- provenance: what the database said about itself, when we asked ---
    source_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    retrieved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    software_versions: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)

    pathways_tested: Mapped[int] = mapped_column(default=0)
    significant_count: Mapped[int] = mapped_column(default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    results: Mapped[list[EnrichmentResult]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class EnrichmentResult(Base):
    """One pathway's outcome in one run.

    The four integers (overlap, pathway_size, query_size, background_size) are
    the complete input to the hypergeometric test. Storing them alongside the
    p-value means anyone can recompute our statistics by hand and check us,
    which is exactly the property the conference abstract's validation section
    depends on.
    """

    __tablename__ = "enrichment_result"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("enrichment_run.id", ondelete="CASCADE"), index=True
    )

    term_id: Mapped[str] = mapped_column(String(64))  # e.g. hsa04110, GO:0006915
    term_name: Mapped[str] = mapped_column(Text)
    term_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    overlap_count: Mapped[int] = mapped_column()
    pathway_size: Mapped[int] = mapped_column()
    query_size: Mapped[int] = mapped_column()
    background_size: Mapped[int] = mapped_column()

    p_value: Mapped[float] = mapped_column(Float)
    q_value: Mapped[float] = mapped_column(Float)
    fold_enrichment: Mapped[float] = mapped_column(Float)

    # The genes actually driving the hit. Clicking a pathway in the UI shows
    # these, and they are the starting point for the protein module.
    overlapping_genes: Mapped[list] = mapped_column(JSONColumn, default=list)

    run: Mapped[EnrichmentRun] = relationship(back_populates="results")


Index("ix_enrichment_result_run_q", EnrichmentResult.run_id, EnrichmentResult.q_value)
