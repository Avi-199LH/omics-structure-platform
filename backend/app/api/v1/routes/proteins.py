"""Module D routes: protein identity, sequence and structures."""

from __future__ import annotations

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from app.adapters.structures import fetch_coordinates
from app.errors import InvalidInputError
from app.services.structure_service import StructureService

router = APIRouter(tags=["proteins"])


class StructureOut(BaseModel):
    kind: str = Field(
        ...,
        description=(
            "'experimental' (measured in a laboratory) or 'predicted' "
            "(computed). Never omitted: the two are different kinds of "
            "evidence and must never be presented as equivalent."
        ),
    )
    source: str
    external_id: str
    title: str | None
    experimental_method: str | None
    resolution_angstrom: float | None
    modelled_residue_count: int | None = Field(
        None,
        description=(
            "Amino acids present in the coordinates. A sharp structure of a "
            "short fragment is not a structure of the whole protein."
        ),
    )
    model_version: str | None
    mean_plddt: float | None
    coordinates_url: str | None
    cif_url: str | None
    source_url: str
    confidence_note: str | None = Field(
        ..., description="A sentence stating what this structure is, shown verbatim."
    )


class ProteinOut(BaseModel):
    accession: str
    uniprot_id: str | None
    protein_name: str | None
    gene_symbol: str | None
    organism_name: str | None
    sequence: str | None
    sequence_length: int | None
    reviewed: bool = Field(
        ...,
        description=(
            "True for Swiss-Prot (manually curated), false for TrEMBL "
            "(automatically annotated)."
        ),
    )
    uniprot_url: str

    structures: list[StructureOut]
    total_pdb_entries: int
    alphafold_available: bool
    default_structure_id: str | None = Field(
        None,
        description=(
            "The structure to open first: the most complete one, not the "
            "sharpest. See StructureService for why."
        ),
    )
    notes: list[str] = Field(
        ...,
        description=(
            "Anything the user should know about what is missing or was not "
            "retrieved. Never empty when something failed."
        ),
    )


@router.get(
    "/proteins/{identifier}",
    response_model=ProteinOut,
    summary="Protein identity, sequence and available structures",
)
async def get_protein(
    identifier: str,
    organism: str = Query(
        "hsa", description="KEGG organism code, used when resolving a gene ID."
    ),
) -> ProteinOut:
    """Look up a protein by UniProt accession, gene symbol or KEGG gene ID.

    Accepting a KEGG gene ID is what lets a click in the pathway explorer land
    here directly, with no translation by the user.

    Structures are returned with experimental entries first, ranked by
    resolution, and the AlphaFold model last. The prediction is never mixed
    into the experimental ranking: it is a different kind of evidence, not a
    low-scoring measurement.
    """
    service = StructureService()
    accession = await service.resolve_accession(identifier, organism=organism)
    report = await service.get_structures(accession)

    return ProteinOut(
        accession=report.entry.accession,
        uniprot_id=report.entry.uniprot_id,
        protein_name=report.entry.protein_name,
        gene_symbol=report.entry.gene_symbol,
        organism_name=report.entry.organism_name,
        sequence=report.entry.sequence,
        sequence_length=report.entry.sequence_length,
        reviewed=report.entry.reviewed,
        uniprot_url=report.entry.url,
        structures=[
            StructureOut(
                kind=s.kind,
                source=s.source,
                external_id=s.external_id,
                title=s.title,
                experimental_method=s.experimental_method,
                resolution_angstrom=s.resolution_angstrom,
                modelled_residue_count=s.modelled_residue_count,
                model_version=s.model_version,
                mean_plddt=s.mean_plddt,
                coordinates_url=s.coordinates_url,
                cif_url=s.cif_url,
                source_url=s.source_url,
                confidence_note=s.confidence_note,
            )
            for s in report.structures
        ],
        total_pdb_entries=report.total_pdb_entries,
        alphafold_available=report.alphafold_available,
        default_structure_id=report.default_structure_id,
        notes=report.notes,
    )


@router.get(
    "/structures/{kind}/{external_id}/coordinates",
    summary="Atomic coordinates for one structure",
    response_class=Response,
)
async def get_coordinates(
    kind: str,
    external_id: str,
    fmt: str = Query("pdb", pattern="^(pdb|cif)$", description="pdb or cif."),
) -> Response:
    """Stream one structure's coordinate file.

    Served from here rather than fetched by the browser so that Module F docks
    the same bytes the user looked at. `kind` must be 'experimental' or
    'predicted' because the two are retrieved from different services.
    """
    if kind not in {"experimental", "predicted"}:
        raise InvalidInputError(
            f"Unknown structure kind '{kind}'. Expected 'experimental' or 'predicted'.",
            {"kind": kind},
        )

    try:
        content, content_type = await fetch_coordinates(kind, external_id, fmt)  # type: ignore[arg-type]
    except ValueError as exc:
        raise InvalidInputError(str(exc), {"external_id": external_id}) from exc

    filename = f"{external_id}.{fmt}"
    return Response(
        content=content,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            # Released entries are immutable, so the browser may hold them.
            "Cache-Control": "public, max-age=86400",
        },
    )
