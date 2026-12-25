"""Saving analyses, mappings and enrichment runs.

Kept separate from the services that compute things. `id_mapping.py` and
`enrichment/runner.py` do not touch the database at all — they take input and
return results — and this module is what writes those results down.

That split is deliberate and is why the science is testable: every statistical
test in the suite runs with no database at all. If the runner wrote its own
rows, testing the maths would require a live PostgreSQL.

WHY PERSIST AT ALL
------------------
Three reasons, in order of importance:

1. **Reproducibility.** The conference abstract promises recorded database
   versions, retrieval dates and parameters. A result that exists only in an
   HTTP response cannot be cited six months later.
2. **The integration spine.** A docking job in Module F needs to know which
   pathway, protein and analysis it came from. That chain lives in the database.
3. **Analysis history**, which Module G's dashboard displays.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.errors import NotFoundError
from app.models.analysis import Analysis, InputIdentifier, InputSet, OmicsType
from app.models.enrichment import EnrichmentResult, EnrichmentRun
from app.services.enrichment.runner import EnrichmentOutcome
from app.services.id_mapping import MappingReport

logger = logging.getLogger(__name__)

# Enrichment against human KEGG tests ~370 pathways, and we keep every one so
# that a q-value can be recomputed later. Reactome and GO will push this past a
# thousand rows per run, which is still small, but the insert is batched.
RESULT_INSERT_BATCH = 500


def create_analysis(
    db: Session,
    *,
    name: str,
    organism: str = "hsa",
    omics_type: OmicsType = OmicsType.TRANSCRIPTOMICS,
    description: str | None = None,
) -> Analysis:
    analysis = Analysis(
        name=name,
        organism=organism,
        omics_type=omics_type,
        description=description,
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)

    logger.info(
        "analysis created",
        extra={"ctx_analysis_id": analysis.id, "ctx_organism": organism},
    )
    return analysis


def get_analysis(db: Session, analysis_id: str) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise NotFoundError(
            f"No analysis with id {analysis_id}.", {"analysis_id": analysis_id}
        )
    return analysis


def list_analyses(db: Session, *, limit: int = 50) -> list[Analysis]:
    stmt = select(Analysis).order_by(Analysis.created_at.desc()).limit(limit)
    return list(db.scalars(stmt))


def save_mapping(
    db: Session,
    *,
    analysis_id: str,
    report: MappingReport,
    raw_text: str,
    source_filename: str | None = None,
) -> InputSet:
    """Store a mapping run, including everything that failed to map.

    The unmapped and ambiguous rows are the point. Storing only the successes
    would make the mapping rate unverifiable afterwards, and the mapping rate
    is what tells a reader whether to trust the enrichment at all.
    """
    get_analysis(db, analysis_id)  # raises NotFoundError if absent

    input_set = InputSet(
        analysis_id=analysis_id,
        source_filename=source_filename,
        raw_text=raw_text,
        submitted_count=report.submitted_count,
        unique_count=report.unique_count,
        mapped_count=len(report.mapped),
    )
    db.add(input_set)
    db.flush()  # assigns input_set.id without committing

    db.add_all(
        InputIdentifier(
            input_set_id=input_set.id,
            original=item.original,
            detected_type=item.detected_type.value,
            canonical_id=item.kegg_gene_id,
            gene_symbol=item.gene_symbol,
            uniprot_accession=item.uniprot_accession,
            status=item.status,
            mapping_source=item.mapping_source,
            # JSONB, so the candidate list is queryable later: "show me every
            # analysis that hit this ambiguous symbol".
            candidates={"kegg_gene_ids": item.candidates} if item.candidates else None,
            note=item.note,
        )
        for item in report.identifiers
    )

    db.commit()
    db.refresh(input_set)

    logger.info(
        "mapping saved",
        extra={
            "ctx_analysis_id": analysis_id,
            "ctx_input_set_id": input_set.id,
            "ctx_mapped": input_set.mapped_count,
            "ctx_mapping_rate": round(input_set.mapping_rate, 3),
        },
    )
    return input_set


def save_enrichment(
    db: Session,
    *,
    analysis_id: str,
    input_set_id: str,
    outcome: EnrichmentOutcome,
    software_versions: dict | None = None,
) -> EnrichmentRun:
    """Store an enrichment run and all of its pathway results.

    Every result keeps its four counts (overlap, pathway size, query size,
    background size), not just the p-value, so the hypergeometric test can be
    recomputed by hand from the stored row alone.
    """
    get_analysis(db, analysis_id)

    run = EnrichmentRun(
        analysis_id=analysis_id,
        input_set_id=input_set_id,
        source=outcome.source,
        organism=outcome.organism,
        background_mode=outcome.background_mode,
        background_size=outcome.background_size,
        query_size=outcome.query_size,
        min_pathway_size=outcome.min_pathway_size,
        max_pathway_size=outcome.max_pathway_size,
        correction_method=outcome.correction_method,
        significance_threshold=outcome.significance_threshold,
        source_version=outcome.source_version,
        retrieved_at=outcome.retrieved_at,
        software_versions=software_versions,
        pathways_tested=outcome.pathways_tested,
        significant_count=len(outcome.significant),
    )
    db.add(run)
    db.flush()

    rows = [
        EnrichmentResult(
            run_id=run.id,
            term_id=result.term_id,
            term_name=result.term_name,
            term_url=_term_url(outcome, result.term_id),
            overlap_count=result.overlap_count,
            pathway_size=result.pathway_size,
            query_size=result.query_size,
            background_size=result.background_size,
            p_value=result.p_value,
            q_value=result.q_value,
            fold_enrichment=result.fold_enrichment,
            overlapping_genes=list(result.overlapping_genes),
        )
        for result in outcome.results
    ]

    for start in range(0, len(rows), RESULT_INSERT_BATCH):
        db.add_all(rows[start : start + RESULT_INSERT_BATCH])
        db.flush()

    db.commit()
    db.refresh(run)

    logger.info(
        "enrichment saved",
        extra={
            "ctx_analysis_id": analysis_id,
            "ctx_run_id": run.id,
            "ctx_results": len(rows),
            "ctx_significant": run.significant_count,
        },
    )
    return run


def get_enrichment_run(db: Session, run_id: str) -> EnrichmentRun:
    stmt = (
        select(EnrichmentRun)
        .options(selectinload(EnrichmentRun.results))
        .where(EnrichmentRun.id == run_id)
    )
    run = db.scalars(stmt).first()
    if run is None:
        raise NotFoundError(f"No enrichment run with id {run_id}.", {"run_id": run_id})
    return run


def list_enrichment_runs(db: Session, analysis_id: str) -> list[EnrichmentRun]:
    stmt = (
        select(EnrichmentRun)
        .where(EnrichmentRun.analysis_id == analysis_id)
        .order_by(EnrichmentRun.created_at.desc())
    )
    return list(db.scalars(stmt))


def list_input_sets(db: Session, analysis_id: str) -> list[InputSet]:
    stmt = (
        select(InputSet)
        .where(InputSet.analysis_id == analysis_id)
        .order_by(InputSet.created_at.desc())
    )
    return list(db.scalars(stmt))


def get_input_set(db: Session, input_set_id: str) -> InputSet:
    stmt = (
        select(InputSet)
        .options(selectinload(InputSet.identifiers))
        .where(InputSet.id == input_set_id)
    )
    input_set = db.scalars(stmt).first()
    if input_set is None:
        raise NotFoundError(
            f"No input set with id {input_set_id}.", {"input_set_id": input_set_id}
        )
    return input_set


def _term_url(outcome: EnrichmentOutcome, term_id: str) -> str | None:
    """Link a term back to its source database.

    Stored rather than computed on read, so an exported report still resolves
    even if the URL format changes.
    """
    source = outcome.source.value
    if source == "kegg":
        return f"https://www.kegg.jp/pathway/{term_id}"
    if source == "reactome":
        return f"https://reactome.org/content/detail/{term_id}"
    if source.startswith("go_"):
        return f"https://www.ebi.ac.uk/QuickGO/term/{term_id}"
    return None
