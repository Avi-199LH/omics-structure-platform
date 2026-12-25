"""The analysis session: the spine every other record hangs from.

Biologically, one `Analysis` is one experiment being interpreted — a researcher
drops in a gene list from one RNA-seq comparison and then explores it. Every
pathway, protein, ligand and docking job created while exploring that list
carries the same `analysis_id`, which is what lets the report module (§4.8 of
the plan) reconstruct the whole chain afterwards.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class OmicsType(str, enum.Enum):
    """Which kind of experiment the input came from.

    This is not cosmetic: it changes what identifiers are expected and which
    databases make sense. A metabolomics list maps to KEGG COMPOUND, not to
    genes, and cannot be run through gene-based GO enrichment at all.
    """

    TRANSCRIPTOMICS = "transcriptomics"
    PROTEOMICS = "proteomics"
    METABOLOMICS = "metabolomics"
    MIXED = "mixed"


class Analysis(Base):
    __tablename__ = "analysis"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    omics_type: Mapped[OmicsType] = mapped_column(
        Enum(OmicsType, name="omics_type"), default=OmicsType.TRANSCRIPTOMICS
    )

    # KEGG organism code, e.g. "hsa" for human. Explicit by design: a silent
    # default would make every downstream enrichment number meaningless for a
    # non-human dataset.
    organism: Mapped[str] = mapped_column(String(16), default="hsa")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    input_sets: Mapped[list[InputSet]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan"
    )


class InputSet(Base):
    """One submitted list of identifiers, plus the outcome of mapping it."""

    __tablename__ = "input_set"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    analysis_id: Mapped[str] = mapped_column(
        ForeignKey("analysis.id", ondelete="CASCADE"), index=True
    )

    source_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    raw_text: Mapped[str] = mapped_column(Text)

    submitted_count: Mapped[int] = mapped_column(default=0)
    unique_count: Mapped[int] = mapped_column(default=0)
    mapped_count: Mapped[int] = mapped_column(default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    analysis: Mapped[Analysis] = relationship(back_populates="input_sets")
    identifiers: Mapped[list[InputIdentifier]] = relationship(
        back_populates="input_set", cascade="all, delete-orphan"
    )

    @property
    def mapping_rate(self) -> float:
        """Shown prominently in the UI and the report. A low rate is the single
        most common cause of quietly-wrong enrichment results."""
        return self.mapped_count / self.unique_count if self.unique_count else 0.0


class MappingStatus(str, enum.Enum):
    MAPPED = "mapped"
    AMBIGUOUS = "ambiguous"  # resolved to more than one canonical ID
    UNMAPPED = "unmapped"
    DUPLICATE = "duplicate"


class InputIdentifier(Base):
    """One submitted token and what became of it.

    We keep the original string forever. When a user asks "why is my gene
    missing from the results?", the answer must be in the data, not a guess.
    """

    __tablename__ = "input_identifier"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    input_set_id: Mapped[str] = mapped_column(
        ForeignKey("input_set.id", ondelete="CASCADE"), index=True
    )

    original: Mapped[str] = mapped_column(String(255))
    detected_type: Mapped[str | None] = mapped_column(String(40), nullable=True)

    canonical_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    gene_symbol: Mapped[str | None] = mapped_column(String(64), nullable=True)
    uniprot_accession: Mapped[str | None] = mapped_column(String(32), nullable=True)

    status: Mapped[MappingStatus] = mapped_column(
        Enum(MappingStatus, name="mapping_status"), default=MappingStatus.UNMAPPED
    )
    mapping_source: Mapped[str | None] = mapped_column(String(40), nullable=True)
    candidates: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    input_set: Mapped[InputSet] = relationship(back_populates="identifiers")
