"""Module A and B routes: identifier mapping and pathway enrichment.

These routes are translation only. They decode the request, call a service, and
encode the result. No biology happens here — that is all in
`services/id_mapping.py` and `services/enrichment/runner.py`, which is what
makes the science unit-testable without an HTTP server.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.adapters.kegg import KeggAdapter
from app.database import get_db
from app.errors import InvalidInputError
from app.models.enrichment import BackgroundMode
from app.schemas.omics import (
    EnrichmentRequestIn,
    EnrichmentResponse,
    EnrichmentResultOut,
    MappedIdentifierOut,
    MappingRequest,
    MappingResponse,
)
from app.services import persistence
from app.services.enrichment.runner import EnrichmentRequest, EnrichmentRunner
from app.services.id_mapping import IdentifierMapper, parse_identifier_text

logger = logging.getLogger(__name__)
router = APIRouter(tags=["omics"])

# A generous ceiling for an identifier list. Anything larger is a data file,
# not a gene list, and should not be read into memory.
MAX_UPLOAD_BYTES = 2 * 1024 * 1024


@router.post(
    "/omics/map",
    response_model=MappingResponse,
    summary="Map submitted identifiers to KEGG gene IDs",
)
async def map_identifiers(
    request: MappingRequest, db: Session = Depends(get_db)
) -> MappingResponse:
    """Detect each identifier's type and resolve it to a KEGG gene ID.

    Accepts gene symbols (including outdated ones, via KEGG's alias table),
    NCBI gene IDs, UniProt accessions and KEGG gene IDs. Ensembl IDs and
    metabolite identifiers are recognised and explained rather than silently
    failing.

    Every submitted token is returned with a status. Nothing is dropped.
    """
    tokens = parse_identifier_text(request.identifiers)
    report = await IdentifierMapper().map_identifiers(
        tokens, organism=request.organism, taxon_id=request.taxon_id
    )

    # Saved only when the caller names an analysis. Mapping without one is a
    # legitimate throwaway check ("does this list map?"), and forcing an
    # analysis to exist first would make the simple case needlessly heavy.
    input_set_id = None
    if request.analysis_id:
        input_set = persistence.save_mapping(
            db,
            analysis_id=request.analysis_id,
            report=report,
            raw_text=request.identifiers,
        )
        input_set_id = input_set.id

    return _mapping_response(report, request.organism, input_set_id)


@router.post(
    "/omics/map/upload",
    response_model=MappingResponse,
    summary="Map identifiers from an uploaded CSV or TXT file",
)
async def map_identifiers_from_file(
    file: UploadFile = File(..., description="CSV or TXT, one identifier per line."),
    organism: str = Form("hsa"),
    taxon_id: int = Form(9606),
    analysis_id: str | None = Form(None),
    db: Session = Depends(get_db),
) -> MappingResponse:
    """Same as /omics/map, but reading the list from a file.

    Only the first column of a delimited file is read, so an exported
    differential-expression table can be uploaded without editing it first.
    """
    raw = await file.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise InvalidInputError(
            f"The uploaded file is {len(raw) // 1024} KB, which exceeds the "
            f"{MAX_UPLOAD_BYTES // 1024} KB limit. Upload a filtered gene list "
            "rather than a full data matrix.",
            {"bytes": len(raw), "limit": MAX_UPLOAD_BYTES},
        )

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # A spreadsheet saved as .csv on Windows is often cp1252, and a binary
        # .xlsx renamed to .csv is a common mistake worth naming explicitly.
        try:
            text = raw.decode("cp1252")
        except UnicodeDecodeError as exc:
            raise InvalidInputError(
                "The file could not be read as text. Export it as CSV or TXT; "
                "Excel .xlsx files are not plain text and cannot be read directly.",
                {"filename": file.filename},
            ) from exc

    if not organism.isascii() or not organism.islower() or not 3 <= len(organism) <= 4:
        raise InvalidInputError(f"Not a KEGG organism code: {organism!r}.")

    tokens = parse_identifier_text(text)
    report = await IdentifierMapper().map_identifiers(
        tokens, organism=organism, taxon_id=taxon_id
    )

    input_set_id = None
    if analysis_id:
        input_set = persistence.save_mapping(
            db,
            analysis_id=analysis_id,
            report=report,
            raw_text=text,
            source_filename=file.filename,
        )
        input_set_id = input_set.id

    return _mapping_response(report, organism, input_set_id)


@router.post(
    "/enrichment",
    response_model=EnrichmentResponse,
    summary="Run pathway over-representation analysis",
)
async def run_enrichment(
    request: EnrichmentRequestIn, db: Session = Depends(get_db)
) -> EnrichmentResponse:
    """Compute pathway enrichment with a hypergeometric test and BH correction.

    The statistics are genuinely computed, not looked up. Every response
    carries the background mode and size, the pathway size filter, the number
    of pathways tested and the source version, because a q-value without those
    cannot be reproduced or compared with another tool.
    """
    runner = EnrichmentRunner()
    outcome = await runner.run(
        EnrichmentRequest(
            gene_ids=request.gene_ids,
            organism=request.organism,
            source=request.source,
            background_mode=request.background_mode,
            background_gene_ids=request.background_gene_ids,
            min_pathway_size=request.min_pathway_size,
            max_pathway_size=request.max_pathway_size,
            significance_threshold=request.significance_threshold,
        )
    )

    # Symbols are substituted here, at the presentation boundary, so the
    # service layer stays free of display concerns. The index is cached, so
    # this costs nothing after the first call.
    index = await KeggAdapter().get_gene_index(request.organism)

    results = [
        EnrichmentResultOut(
            term_id=r.term_id,
            term_name=r.term_name,
            term_url=f"https://www.kegg.jp/pathway/{r.term_id}",
            overlap_count=r.overlap_count,
            pathway_size=r.pathway_size,
            query_size=r.query_size,
            background_size=r.background_size,
            expected_count=round(r.expected_count, 3),
            p_value=r.p_value,
            q_value=r.q_value,
            fold_enrichment=round(r.fold_enrichment, 3),
            significant=r.q_value < request.significance_threshold,
            overlapping_genes=list(r.overlapping_genes),
            overlapping_symbols=[
                index.kegg_to_primary.get(g, g) for g in r.overlapping_genes
            ],
        )
        for r in outcome.results
    ]

    # Persisted only when the caller supplies both an analysis and the input
    # set the genes came from, so a stored run always traces back to the exact
    # mapping that produced its query. A run with no provenance chain is worse
    # than no stored run.
    run_id = None
    if request.analysis_id and request.input_set_id:
        run = persistence.save_enrichment(
            db,
            analysis_id=request.analysis_id,
            input_set_id=request.input_set_id,
            outcome=outcome,
            software_versions=software_versions(),
        )
        run_id = run.id

    return EnrichmentResponse(
        run_id=run_id,
        results=results,
        significant_count=len(outcome.significant),
        pathways_tested=outcome.pathways_tested,
        query_size=outcome.query_size,
        background_size=outcome.background_size,
        genes_not_in_background=outcome.genes_not_in_background,
        provenance=outcome.provenance(),
    )


@router.get(
    "/enrichment/background",
    summary="Describe the background set that would be used",
)
async def describe_background(organism: str = "hsa") -> dict:
    """Report the background set before running anything.

    Exists so a user can see what universe their p-values will be computed
    against, rather than discovering it in a provenance block afterwards.
    """
    if not organism.isascii() or not organism.islower() or not 3 <= len(organism) <= 4:
        raise InvalidInputError(f"Not a KEGG organism code: {organism!r}.")

    kegg = KeggAdapter()
    gene_sets = await kegg.get_gene_sets(organism)
    release = await kegg.get_release_info()

    sizes = [len(g) for g in gene_sets.pathway_to_genes.values()]
    return {
        "organism": organism,
        "mode": BackgroundMode.ANNOTATED_IN_SOURCE.value,
        "background_size": gene_sets.background_size,
        "pathway_count": len(gene_sets.pathway_to_genes),
        "median_pathway_size": sorted(sizes)[len(sizes) // 2] if sizes else 0,
        "largest_pathway_size": max(sizes) if sizes else 0,
        "source": "kegg",
        "source_version": release.get("pathway"),
    }


def software_versions() -> dict[str, str]:
    """Recorded on every stored run, as the abstract's reproducibility claim
    requires. A q-value is only reproducible if the code that produced it is
    identifiable."""
    import platform

    import scipy

    return {
        "platform_version": "0.1.0",
        "python": platform.python_version(),
        "scipy": scipy.__version__,
    }


def _mapping_response(
    report, organism: str, input_set_id: str | None = None
) -> MappingResponse:
    return MappingResponse(
        input_set_id=input_set_id,
        submitted_count=report.submitted_count,
        unique_count=report.unique_count,
        mapped_count=len(report.mapped),
        ambiguous_count=len(report.ambiguous),
        unmapped_count=len(report.unmapped),
        duplicate_count=report.duplicate_count,
        mapping_rate=round(report.mapping_rate, 4),
        organism=organism,
        identifiers=[
            MappedIdentifierOut(
                original=i.original,
                detected_type=i.detected_type.value,
                status=i.status.value,
                kegg_gene_id=i.kegg_gene_id,
                gene_symbol=i.gene_symbol,
                uniprot_accession=i.uniprot_accession,
                mapping_source=i.mapping_source,
                candidates=i.candidates,
                note=i.note,
            )
            for i in report.identifiers
        ],
        mapped_kegg_gene_ids=report.kegg_gene_ids,
    )
