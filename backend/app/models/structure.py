"""Proteins, structures, ligands and docking jobs.

The one rule encoded structurally here: `StructureRef.kind` is not optional and
has exactly two values. There is no way to store a structure without saying
whether it was measured in a laboratory or predicted by a computer, because
presenting those as equivalent is the most damaging thing a tool like this
could do.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Float, ForeignKey, String, Text, func
from app.models.types import JSONColumn
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class ProteinRecord(Base):
    """A protein as UniProt describes it, cached locally."""

    __tablename__ = "protein_record"

    uniprot_accession: Mapped[str] = mapped_column(String(32), primary_key=True)
    uniprot_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    protein_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    gene_symbol: Mapped[str | None] = mapped_column(String(64), nullable=True)
    organism_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sequence: Mapped[str | None] = mapped_column(Text, nullable=True)
    sequence_length: Mapped[int | None] = mapped_column(nullable=True)
    reviewed: Mapped[bool] = mapped_column(default=False)

    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    structures: Mapped[list[StructureRef]] = relationship(
        back_populates="protein", cascade="all, delete-orphan"
    )


class StructureKind(str, enum.Enum):
    EXPERIMENTAL = "experimental"   # RCSB PDB: X-ray, cryo-EM, NMR
    PREDICTED = "predicted"         # AlphaFold DB


class StructureRef(Base):
    __tablename__ = "structure_ref"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    uniprot_accession: Mapped[str] = mapped_column(
        ForeignKey("protein_record.uniprot_accession", ondelete="CASCADE"), index=True
    )

    kind: Mapped[StructureKind] = mapped_column(Enum(StructureKind, name="structure_kind"))
    source: Mapped[str] = mapped_column(String(40))          # "rcsb_pdb" | "alphafold_db"
    external_id: Mapped[str] = mapped_column(String(64))      # "1TUP" | "AF-P04637-F1"

    # Experimental metadata. Null for predictions, which is itself informative.
    experimental_method: Mapped[str | None] = mapped_column(String(80), nullable=True)
    resolution_angstrom: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Prediction metadata. AlphaFold stores per-residue pLDDT confidence in the
    # B-factor column, which is why the viewer can colour by it directly.
    model_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    mean_plddt: Mapped[float | None] = mapped_column(Float, nullable=True)

    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    coordinates_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    extra: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)

    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    protein: Mapped[ProteinRecord] = relationship(back_populates="structures")

    @property
    def is_prediction(self) -> bool:
        return self.kind is StructureKind.PREDICTED


class LigandRecord(Base):
    """A small molecule, with PubChem's reported values and RDKit's computed
    ones kept in separate columns.

    They are not the same number. PubChem's XLogP3 and RDKit's MolLogP use
    different models and routinely differ by a few tenths. Merging them would
    be convenient and dishonest.
    """

    __tablename__ = "ligand_record"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)

    name: Mapped[str | None] = mapped_column(Text, nullable=True)
    pubchem_cid: Mapped[int | None] = mapped_column(nullable=True, index=True)
    smiles: Mapped[str] = mapped_column(Text)
    inchikey: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)

    pubchem_properties: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    rdkit_descriptors: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)

    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    PREPARING = "preparing"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class DockingJob(Base):
    """A docking run: its inputs, its parameters, and its honest outcome.

    `failure_reason` is a first-class column, not an afterthought. Preparation
    failures are the normal case in docking, not the exception, and the user is
    entitled to know whether the problem was a missing side chain, an
    unsuitable predicted model, or an absent Vina binary.
    """

    __tablename__ = "docking_job"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    analysis_id: Mapped[str | None] = mapped_column(
        ForeignKey("analysis.id", ondelete="SET NULL"), nullable=True, index=True
    )

    structure_ref_id: Mapped[str] = mapped_column(
        ForeignKey("structure_ref.id", ondelete="CASCADE")
    )
    ligand_id: Mapped[str] = mapped_column(ForeignKey("ligand_record.id", ondelete="CASCADE"))

    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status"), default=JobStatus.QUEUED, index=True
    )
    progress_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # --- docking box and settings, recorded for reproducibility ---
    center_x: Mapped[float] = mapped_column(Float)
    center_y: Mapped[float] = mapped_column(Float)
    center_z: Mapped[float] = mapped_column(Float)
    size_x: Mapped[float] = mapped_column(Float)
    size_y: Mapped[float] = mapped_column(Float)
    size_z: Mapped[float] = mapped_column(Float)
    exhaustiveness: Mapped[int] = mapped_column(default=8)
    num_modes: Mapped[int] = mapped_column(default=9)
    seed: Mapped[int | None] = mapped_column(nullable=True)

    # How the receptor was prepared. Every choice matters to the result.
    preparation_notes: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    engine_version: Mapped[str | None] = mapped_column(String(80), nullable=True)

    # Poses: [{mode, affinity_kcal_mol, rmsd_lb, rmsd_ub}, ...]
    poses: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    output_path: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def best_affinity(self) -> float | None:
        """Lowest (most negative) Vina score among the poses.

        A scoring-function estimate in kcal/mol. Not a measured binding
        affinity, and not evidence of a therapeutic effect.
        """
        if not self.poses:
            return None
        return min(p["affinity_kcal_mol"] for p in self.poses)
