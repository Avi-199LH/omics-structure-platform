"""Request and response contracts for Modules A and B.

These Pydantic models are the API's contract. FastAPI validates every request
against them, generates the OpenAPI schema from them, and the frontend's
TypeScript types mirror them. Changing a field here changes the documentation
automatically, which is why the docs cannot drift from the code.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.models.enrichment import BackgroundMode, EnrichmentSource


# --------------------------------------------------------------------------
# Module A: identifier mapping
# --------------------------------------------------------------------------


class MappingRequest(BaseModel):
    identifiers: str = Field(
        ...,
        description=(
            "Identifiers as pasted text or uploaded file contents. One per line, "
            "or comma/tab separated. For delimited rows only the first column is "
            "read, so a differential-expression export can be pasted directly. "
            "Lines beginning with # are ignored."
        ),
        examples=["TP53\nCDK1\nMDM2\nCCNB1\nRB1"],
    )
    organism: str = Field(
        "hsa",
        pattern="^[a-z]{3,4}$",
        description="KEGG organism code, e.g. hsa for human, mmu for mouse.",
    )
    taxon_id: int = Field(
        9606, ge=1, description="NCBI taxonomy ID, used for UniProt lookups."
    )
    analysis_id: str | None = Field(
        None,
        description=(
            "Save the mapping under this analysis. Omit to map without storing "
            "anything, which is useful for checking a list before committing to it."
        ),
    )


class MappedIdentifierOut(BaseModel):
    original: str = Field(..., description="The identifier exactly as submitted.")
    detected_type: str
    status: str = Field(..., description="mapped, ambiguous, unmapped or duplicate.")
    kegg_gene_id: str | None = None
    gene_symbol: str | None = None
    uniprot_accession: str | None = None
    mapping_source: str | None = Field(
        None, description="Which lookup resolved it, for provenance."
    )
    candidates: list[str] = Field(
        default_factory=list,
        description="For ambiguous identifiers, the genes it could refer to.",
    )
    note: str | None = Field(None, description="Why it was not mapped, in plain language.")


class MappingResponse(BaseModel):
    """The full mapping outcome.

    Note that unmapped and ambiguous identifiers are returned in full, not
    counted and discarded. A low mapping rate invalidates any enrichment that
    follows, so the interface has to be able to show the user precisely what
    was lost.
    """

    submitted_count: int
    unique_count: int
    mapped_count: int
    ambiguous_count: int
    unmapped_count: int
    duplicate_count: int
    mapping_rate: float = Field(
        ..., ge=0, le=1, description="Mapped divided by unique. Shown prominently."
    )
    organism: str
    input_set_id: str | None = Field(
        None, description="Set when the mapping was saved to an analysis."
    )
    identifiers: list[MappedIdentifierOut]
    mapped_kegg_gene_ids: list[str] = Field(
        ..., description="The query set to pass to enrichment."
    )


# --------------------------------------------------------------------------
# Module B: enrichment
# --------------------------------------------------------------------------


class EnrichmentRequestIn(BaseModel):
    gene_ids: list[str] = Field(
        ...,
        min_length=1,
        description=(
            "KEGG gene IDs, as returned by the mapping endpoint, e.g. hsa:7157."
        ),
        examples=[["hsa:7157", "hsa:983", "hsa:4193"]],
    )
    organism: str = Field("hsa", pattern="^[a-z]{3,4}$")
    source: EnrichmentSource = Field(
        EnrichmentSource.KEGG,
        description="Annotation source. Only KEGG is implemented in this build.",
    )
    background_mode: BackgroundMode = Field(
        BackgroundMode.ANNOTATED_IN_SOURCE,
        description=(
            "annotated_in_source uses every gene with annotation in the source "
            "(comparable to published tools). user_supplied uses the genes you "
            "actually measured, which is statistically preferable but not "
            "comparable to other tools' defaults."
        ),
    )
    background_gene_ids: list[str] | None = Field(
        None, description="Required when background_mode is user_supplied."
    )
    min_pathway_size: int = Field(
        3,
        ge=1,
        description=(
            "Pathways smaller than this are excluded BEFORE multiple-testing "
            "correction, so the filter affects the q-values. It is part of the "
            "statistical design, not a display option."
        ),
    )
    max_pathway_size: int = Field(500, ge=1)
    significance_threshold: float = Field(
        0.05, gt=0, le=1, description="Applied to the FDR-adjusted q-value."
    )
    analysis_id: str | None = Field(
        None, description="Save the run under this analysis. Requires input_set_id."
    )
    input_set_id: str | None = Field(
        None,
        description=(
            "The mapping these genes came from. Required to save, so that a "
            "stored run always traces back to the mapping that produced it."
        ),
    )


class EnrichmentResultOut(BaseModel):
    """One pathway's result.

    All four counts are returned, not just the p-value, so that anyone can
    recompute the hypergeometric test by hand and verify us. That verifiability
    is what the project's validation claims rest on.
    """

    term_id: str
    term_name: str
    term_url: str | None = None

    overlap_count: int
    pathway_size: int
    query_size: int
    background_size: int
    expected_count: float = Field(
        ..., description="Overlap that chance alone would give: k * n / N."
    )

    p_value: float
    q_value: float = Field(..., description="Benjamini-Hochberg adjusted p-value.")
    fold_enrichment: float
    significant: bool

    overlapping_genes: list[str] = Field(
        default_factory=list, description="KEGG gene IDs driving the hit."
    )
    overlapping_symbols: list[str] = Field(
        default_factory=list, description="The same genes as display symbols."
    )


class EnrichmentResponse(BaseModel):
    run_id: str | None = Field(
        None, description="Set when the run was saved to an analysis."
    )
    results: list[EnrichmentResultOut]
    significant_count: int
    pathways_tested: int
    query_size: int
    background_size: int
    genes_not_in_background: list[str] = Field(
        ...,
        description=(
            "Submitted genes excluded because they have no annotation in the "
            "source. Reported rather than dropped silently."
        ),
    )
    provenance: dict = Field(
        ...,
        description=(
            "Database version, retrieval date, background mode and size, size "
            "filters, statistical test and correction method. Everything needed "
            "to reproduce the run."
        ),
    )
