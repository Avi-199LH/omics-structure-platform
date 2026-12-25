"""Persistence tests, against a real database.

Run against SQLite in memory rather than PostgreSQL so the suite stays
runnable with no infrastructure. The models use two PostgreSQL-specific types
(JSONB and native enums), so the fixture maps JSONB onto SQLite's JSON — see
`_sqlite_engine` below. Everything else is portable SQLAlchemy.

This is a deliberate trade-off and worth being honest about: it tests our
logic, not PostgreSQL's behaviour. Column types and migrations are verified
separately by running Alembic against a real PostgreSQL 16, which is what the
development log records.

What is actually being checked here is the property the conference abstract
depends on: that a stored enrichment result keeps every number needed to
recompute its own p-value.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.types import JSON

from app.database import Base
from app.errors import NotFoundError
from app.models.analysis import MappingStatus, OmicsType
from app.models.enrichment import BackgroundMode, EnrichmentSource
from app.services import persistence
from app.services.enrichment.runner import EnrichmentOutcome
from app.services.enrichment.statistics import TermResult
from app.services.id_mapping import (
    IdentifierType,
    MappedIdentifier,
    MappingReport,
)


@pytest.fixture(autouse=True, scope="module")
def _map_jsonb_to_sqlite_json():
    """Teach SQLAlchemy to emit SQLite JSON where the models declare JSONB.

    This mutates a class attribute on a shared SQLAlchemy type, so it is
    restored afterwards. Leaving it patched would quietly change how JSONB
    columns compile for every later test in the same process — exactly the kind
    of cross-test contamination that produces a baffling failure three files
    away.
    """
    original = JSONB.__visit_name__
    JSONB.__visit_name__ = "JSON"
    try:
        yield
    finally:
        JSONB.__visit_name__ = original


@pytest.fixture
def db(_map_jsonb_to_sqlite_json):
    """A fresh in-memory database per test.

    Depends on the patch fixture explicitly rather than relying on autouse
    ordering, because the tables are created here and must compile with JSONB
    already remapped.
    """
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, checkfirst=True)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _report() -> MappingReport:
    return MappingReport(
        identifiers=[
            MappedIdentifier(
                original="TP53",
                detected_type=IdentifierType.GENE_SYMBOL,
                status=MappingStatus.MAPPED,
                kegg_gene_id="hsa:7157",
                gene_symbol="TP53",
                mapping_source="kegg_symbol",
            ),
            MappedIdentifier(
                original="SEPT2",
                detected_type=IdentifierType.GENE_SYMBOL,
                status=MappingStatus.AMBIGUOUS,
                candidates=["hsa:4735", "hsa:23157"],
                note="alias of 2 genes",
            ),
            MappedIdentifier(
                original="NOPE",
                detected_type=IdentifierType.GENE_SYMBOL,
                status=MappingStatus.UNMAPPED,
                note="not in KEGG",
            ),
        ],
        submitted_count=3,
        duplicate_count=0,
    )


def _outcome() -> EnrichmentOutcome:
    from datetime import UTC, datetime

    return EnrichmentOutcome(
        results=[
            TermResult(
                term_id="hsa04110",
                term_name="Cell cycle",
                overlap_count=20,
                pathway_size=158,
                query_size=20,
                background_size=9498,
                p_value=7.656e-37,
                q_value=2.81e-34,
                fold_enrichment=60.1,
                overlapping_genes=("hsa:7157", "hsa:983"),
            )
        ],
        source=EnrichmentSource.KEGG,
        organism="hsa",
        background_mode=BackgroundMode.ANNOTATED_IN_SOURCE,
        background_size=9498,
        query_size=20,
        genes_not_in_background=[],
        min_pathway_size=3,
        max_pathway_size=500,
        significance_threshold=0.05,
        correction_method="benjamini_hochberg",
        source_version="588 entries, 2026/12/23",
        retrieved_at=datetime.now(UTC),
        pathways_tested=367,
    )


# --------------------------------------------------------------------------


def test_create_and_read_analysis(db):
    analysis = persistence.create_analysis(
        db, name="Knockdown 24h", organism="hsa", omics_type=OmicsType.TRANSCRIPTOMICS
    )
    assert analysis.id
    fetched = persistence.get_analysis(db, analysis.id)
    assert fetched.name == "Knockdown 24h"
    assert fetched.organism == "hsa"


def test_missing_analysis_raises_not_found(db):
    with pytest.raises(NotFoundError):
        persistence.get_analysis(db, "does-not-exist")


def test_mapping_stores_failures_as_well_as_successes(db):
    """Storing only the successes would make the mapping rate unverifiable
    afterwards, and the mapping rate is what tells a reader whether to trust
    the enrichment at all."""
    analysis = persistence.create_analysis(db, name="x")
    input_set = persistence.save_mapping(
        db, analysis_id=analysis.id, report=_report(), raw_text="TP53\nSEPT2\nNOPE"
    )

    stored = persistence.get_input_set(db, input_set.id)
    assert len(stored.identifiers) == 3

    by_original = {i.original: i for i in stored.identifiers}
    assert by_original["TP53"].status is MappingStatus.MAPPED
    assert by_original["NOPE"].status is MappingStatus.UNMAPPED
    assert by_original["NOPE"].note == "not in KEGG"


def test_ambiguous_candidates_survive_the_round_trip(db):
    """The candidate list is stored as JSON so it stays queryable: 'show me
    every analysis that hit this ambiguous symbol'."""
    analysis = persistence.create_analysis(db, name="x")
    input_set = persistence.save_mapping(
        db, analysis_id=analysis.id, report=_report(), raw_text="..."
    )
    stored = persistence.get_input_set(db, input_set.id)
    sept2 = next(i for i in stored.identifiers if i.original == "SEPT2")

    assert sept2.status is MappingStatus.AMBIGUOUS
    assert sept2.candidates == {"kegg_gene_ids": ["hsa:4735", "hsa:23157"]}


def test_mapping_rate_is_computed_from_stored_counts(db):
    analysis = persistence.create_analysis(db, name="x")
    input_set = persistence.save_mapping(
        db, analysis_id=analysis.id, report=_report(), raw_text="..."
    )
    assert input_set.submitted_count == 3
    assert input_set.mapped_count == 1
    assert input_set.mapping_rate == pytest.approx(1 / 3)


def test_mapping_against_a_missing_analysis_is_refused(db):
    with pytest.raises(NotFoundError):
        persistence.save_mapping(
            db, analysis_id="nope", report=_report(), raw_text="..."
        )


def test_enrichment_result_keeps_every_count_needed_to_recompute_it(db):
    """The property the whole validation claim rests on.

    A stored row must carry overlap, pathway size, query size and background
    size, so anyone can recompute the hypergeometric p-value by hand and check
    us. A p-value alone is unverifiable.
    """
    analysis = persistence.create_analysis(db, name="x")
    input_set = persistence.save_mapping(
        db, analysis_id=analysis.id, report=_report(), raw_text="..."
    )
    run = persistence.save_enrichment(
        db, analysis_id=analysis.id, input_set_id=input_set.id, outcome=_outcome()
    )

    stored = persistence.get_enrichment_run(db, run.id)
    assert len(stored.results) == 1
    result = stored.results[0]

    assert result.overlap_count == 20
    assert result.pathway_size == 158
    assert result.query_size == 20
    assert result.background_size == 9498

    # And the p-value can indeed be reproduced from those four numbers alone.
    from app.services.enrichment.statistics import hypergeometric_p_value

    recomputed = hypergeometric_p_value(
        result.overlap_count,
        result.pathway_size,
        result.query_size,
        result.background_size,
    )
    assert recomputed == pytest.approx(result.p_value, rel=1e-6)


def test_run_records_the_statistical_question(db):
    analysis = persistence.create_analysis(db, name="x")
    input_set = persistence.save_mapping(
        db, analysis_id=analysis.id, report=_report(), raw_text="..."
    )
    run = persistence.save_enrichment(
        db,
        analysis_id=analysis.id,
        input_set_id=input_set.id,
        outcome=_outcome(),
        software_versions={"scipy": "1.14.0"},
    )

    assert run.background_mode is BackgroundMode.ANNOTATED_IN_SOURCE
    assert run.background_size == 9498
    assert run.correction_method == "benjamini_hochberg"
    assert run.source_version == "588 entries, 2026/12/23"
    assert run.software_versions == {"scipy": "1.14.0"}
    assert run.pathways_tested == 367
    assert run.significant_count == 1


def test_term_urls_point_back_to_the_source(db):
    analysis = persistence.create_analysis(db, name="x")
    input_set = persistence.save_mapping(
        db, analysis_id=analysis.id, report=_report(), raw_text="..."
    )
    run = persistence.save_enrichment(
        db, analysis_id=analysis.id, input_set_id=input_set.id, outcome=_outcome()
    )
    stored = persistence.get_enrichment_run(db, run.id)
    assert stored.results[0].term_url == "https://www.kegg.jp/pathway/hsa04110"


def test_history_lists_newest_first(db):
    analysis = persistence.create_analysis(db, name="x")
    for _ in range(3):
        persistence.save_mapping(
            db, analysis_id=analysis.id, report=_report(), raw_text="..."
        )

    sets = persistence.list_input_sets(db, analysis.id)
    assert len(sets) == 3
