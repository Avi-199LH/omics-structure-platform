"""Module B: wiring real annotation data to the statistics engine.

`statistics.py` knows nothing about biology — it takes counts and returns
p-values. This module is what turns a researcher's gene list into those counts:
it fetches the annotation, builds the background, computes the overlaps, and
records exactly what question was asked so the result can be reproduced.

THE BACKGROUND SET IS THE IMPORTANT DECISION HERE
-------------------------------------------------
Everything else in this file is bookkeeping. The background set determines
every p-value, and there are two defensible choices:

  ANNOTATED_IN_SOURCE  Every gene the source has any pathway annotation for.
                       For human KEGG that is about 9,500 genes. This is what
                       most published tools do by default, so it is what makes
                       our results comparable to theirs.

  USER_SUPPLIED        The genes the user actually measured — everything
                       detected on their array or in their sequencing run.
                       Statistically the better choice, because a gene that
                       could never have been detected was never at risk of
                       appearing in the result list. It usually yields fewer,
                       more trustworthy hits.

The platform defaults to ANNOTATED_IN_SOURCE for comparability and records the
choice on every run. Neither is wrong; reporting a p-value without saying which
was used is.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from app.adapters.kegg import KeggAdapter
from app.errors import InvalidInputError
from app.models.enrichment import BackgroundMode, EnrichmentSource
from app.services.enrichment.statistics import TermCounts, TermResult, run_over_representation

logger = logging.getLogger(__name__)


@dataclass
class EnrichmentRequest:
    """One enrichment question, fully specified."""

    gene_ids: list[str]
    organism: str = "hsa"
    source: EnrichmentSource = EnrichmentSource.KEGG
    background_mode: BackgroundMode = BackgroundMode.ANNOTATED_IN_SOURCE
    background_gene_ids: list[str] | None = None
    min_pathway_size: int = 3
    max_pathway_size: int = 500
    significance_threshold: float = 0.05

    def validate(self) -> None:
        if not self.gene_ids:
            raise InvalidInputError(
                "No mapped genes were provided, so no enrichment can be computed. "
                "Check the identifier mapping results first."
            )
        if self.min_pathway_size < 1:
            raise InvalidInputError("The minimum pathway size must be at least 1.")
        if self.max_pathway_size < self.min_pathway_size:
            raise InvalidInputError(
                "The maximum pathway size must not be smaller than the minimum."
            )
        if not 0 < self.significance_threshold <= 1:
            raise InvalidInputError(
                "The significance threshold must be greater than 0 and at most 1."
            )
        if self.background_mode is BackgroundMode.USER_SUPPLIED and not self.background_gene_ids:
            raise InvalidInputError(
                "A user-supplied background was selected but no background gene list "
                "was provided."
            )


@dataclass
class EnrichmentOutcome:
    """Results plus the complete record of how they were produced."""

    results: list[TermResult]
    source: EnrichmentSource
    organism: str
    background_mode: BackgroundMode
    background_size: int
    query_size: int
    genes_not_in_background: list[str]
    min_pathway_size: int
    max_pathway_size: int
    significance_threshold: float
    correction_method: str
    source_version: str | None
    retrieved_at: datetime
    pathways_tested: int

    @property
    def significant(self) -> list[TermResult]:
        return [r for r in self.results if r.q_value < self.significance_threshold]

    def provenance(self) -> dict[str, object]:
        """The block that goes into the exported report.

        Everything needed to reproduce the run, and nothing that would let a
        reader mistake an estimate for a measurement.
        """
        return {
            "source": self.source.value,
            "organism": self.organism,
            "source_version": self.source_version,
            "retrieved_at": self.retrieved_at.isoformat(),
            "background_mode": self.background_mode.value,
            "background_size": self.background_size,
            "query_size": self.query_size,
            "genes_excluded_from_background": len(self.genes_not_in_background),
            "pathway_size_filter": [self.min_pathway_size, self.max_pathway_size],
            "pathways_tested": self.pathways_tested,
            "statistical_test": "hypergeometric over-representation (upper tail)",
            "correction_method": self.correction_method,
            "significance_threshold": self.significance_threshold,
        }


class EnrichmentRunner:
    def __init__(self, kegg: KeggAdapter | None = None) -> None:
        self.kegg = kegg or KeggAdapter()

    async def run(self, request: EnrichmentRequest) -> EnrichmentOutcome:
        request.validate()

        if request.source is not EnrichmentSource.KEGG:
            # Honest rather than silently falling back to KEGG. Reactome and GO
            # adapters are Phase 4's remaining work.
            raise InvalidInputError(
                f"The {request.source.value} source is not implemented yet. "
                "Only KEGG enrichment is available in this build.",
                {"requested_source": request.source.value, "available": ["kegg"]},
            )

        gene_sets = await self.kegg.get_gene_sets(request.organism)
        release = await self.kegg.get_release_info()

        # --- build the background ----------------------------------------
        if request.background_mode is BackgroundMode.USER_SUPPLIED:
            assert request.background_gene_ids is not None  # validate() guarantees this
            # Intersected with the annotation: a user background gene that KEGG
            # knows nothing about cannot be in any pathway, and leaving it in
            # would inflate N and deflate every p-value.
            background = set(request.background_gene_ids) & gene_sets.all_genes
            if not background:
                raise InvalidInputError(
                    "None of the supplied background genes have KEGG pathway "
                    "annotation, so no background set could be built."
                )
        else:
            background = gene_sets.all_genes

        # --- build the query ----------------------------------------------
        requested = dict.fromkeys(request.gene_ids)  # preserves order, drops repeats
        query = {g for g in requested if g in background}
        not_in_background = [g for g in requested if g not in background]

        if not query:
            raise InvalidInputError(
                f"None of the {len(requested)} submitted genes are in the "
                f"{request.organism} KEGG background of {len(background)} annotated "
                "genes, so no enrichment can be computed. Check the organism setting "
                "and the identifier mapping results.",
                {
                    "submitted": len(requested),
                    "background_size": len(background),
                    "organism": request.organism,
                },
            )

        # --- count overlaps ------------------------------------------------
        terms: list[TermCounts] = []
        for pathway_id, pathway_genes in gene_sets.pathway_to_genes.items():
            # Restricted to the background, so pathway_size and overlap are
            # counted in the same universe as the query. Mixing universes is
            # the classic way to get a pathway_size larger than N.
            members = pathway_genes & background
            if not members:
                continue
            overlap = members & query
            terms.append(
                TermCounts(
                    term_id=pathway_id,
                    term_name=gene_sets.pathway_names.get(pathway_id, pathway_id),
                    overlap_count=len(overlap),
                    pathway_size=len(members),
                    # Stored as KEGG gene IDs, which are stable. The API layer
                    # substitutes display symbols from the gene index, so this
                    # module stays free of presentation concerns.
                    overlapping_genes=tuple(sorted(overlap)),
                )
            )

        results = run_over_representation(
            terms,
            query_size=len(query),
            background_size=len(background),
            min_pathway_size=request.min_pathway_size,
            max_pathway_size=request.max_pathway_size,
        )

        outcome = EnrichmentOutcome(
            results=results,
            source=request.source,
            organism=request.organism,
            background_mode=request.background_mode,
            background_size=len(background),
            query_size=len(query),
            genes_not_in_background=not_in_background,
            min_pathway_size=request.min_pathway_size,
            max_pathway_size=request.max_pathway_size,
            significance_threshold=request.significance_threshold,
            correction_method="benjamini_hochberg",
            source_version=release.get("pathway"),
            retrieved_at=datetime.now(UTC),
            pathways_tested=len(results),
        )

        logger.info(
            "enrichment complete",
            extra={
                "ctx_source": request.source.value,
                "ctx_organism": request.organism,
                "ctx_query_size": outcome.query_size,
                "ctx_background_size": outcome.background_size,
                "ctx_tested": outcome.pathways_tested,
                "ctx_significant": len(outcome.significant),
            },
        )
        return outcome
