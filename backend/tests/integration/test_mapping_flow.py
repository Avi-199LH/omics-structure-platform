"""Mapping and enrichment against recorded KEGG responses.

Runs offline. The fixtures reproduce KEGG's real text formats, including the
`/list/<org>` line shape that the symbol index is built from:

    hsa:7157  CDS  17:complement(...)  TP53, BCC7, P53; cellular tumor antigen p53

The alias behaviour is the most important thing covered here. Gene symbols are
not stable, researchers' lists contain outdated names, and the difference
between rescuing those and silently dropping them is the difference between a
correct enrichment result and a plausible wrong one.
"""

import httpx
import pytest
import respx

from app.adapters.base import _memory_cache
from app.adapters.kegg import KEGG_BASE_URL, KeggAdapter
from app.errors import InvalidInputError
from app.models.analysis import MappingStatus
from app.models.enrichment import BackgroundMode
from app.services.enrichment.runner import EnrichmentRequest, EnrichmentRunner
from app.services.id_mapping import IdentifierMapper

# Note MARCH1 appears only as an alias of MARCHF1 (the real 2020 rename), and
# SHARED is deliberately an alias of two different genes.
GENE_LIST = (
    "hsa:7157\tCDS\t17:complement(1..2)\tTP53, BCC7, P53; cellular tumor antigen p53\n"
    "hsa:983\tCDS\t10:(1..2)\tCDK1, CDC2, SHARED; cyclin dependent kinase 1\n"
    "hsa:4193\tCDS\t12:(1..2)\tMDM2, HDMX, SHARED; E3 ubiquitin-protein ligase\n"
    "hsa:55016\tCDS\t4:(1..2)\tMARCHF1, MARCH1; E3 ubiquitin-protein ligase MARCHF1\n"
    "hsa:891\tCDS\t5:(1..2)\tCCNB1; G2/mitotic-specific cyclin-B1\n"
    "hsa:9999\tncRNA\t1:(1..2)\tU1 spliceosomal RNA\n"  # no symbol list, must be skipped
)

PATHWAY_LIST = (
    "hsa04110\tCell cycle - Homo sapiens (human)\n"
    "hsa04115\tp53 signaling pathway - Homo sapiens (human)\n"
)

LINK_TABLE = (
    "hsa:7157\tpath:hsa04110\n"
    "hsa:7157\tpath:hsa04115\n"
    "hsa:983\tpath:hsa04110\n"
    "hsa:891\tpath:hsa04110\n"
    "hsa:4193\tpath:hsa04115\n"
    "hsa:55016\tpath:hsa04115\n"
)

INFO_TEXT = "kegg\tKEGG\n             pathway        588  2026/12/23\n"


@pytest.fixture(autouse=True)
def _clear_cache():
    _memory_cache.clear()
    yield
    _memory_cache.clear()


@pytest.fixture
def _kegg_mocked():
    with respx.mock:
        respx.get(f"{KEGG_BASE_URL}/list/hsa").mock(
            return_value=httpx.Response(200, text=GENE_LIST)
        )
        respx.get(f"{KEGG_BASE_URL}/list/pathway/hsa").mock(
            return_value=httpx.Response(200, text=PATHWAY_LIST)
        )
        respx.get(f"{KEGG_BASE_URL}/link/pathway/hsa").mock(
            return_value=httpx.Response(200, text=LINK_TABLE)
        )
        respx.get(f"{KEGG_BASE_URL}/info/kegg").mock(
            return_value=httpx.Response(200, text=INFO_TEXT)
        )
        respx.get(url__startswith=f"{KEGG_BASE_URL}/conv/hsa/").mock(
            return_value=httpx.Response(200, text="ncbi-geneid:7157\thsa:7157\n")
        )
        yield


# --------------------------------------------------------------------------
# The gene index
# --------------------------------------------------------------------------


async def test_gene_index_separates_primary_symbols_from_aliases(_kegg_mocked):
    index = await KeggAdapter().get_gene_index("hsa")

    assert index.primary_to_kegg["TP53"] == "hsa:7157"
    assert index.kegg_to_primary["hsa:7157"] == "TP53"
    # An alias claimed by two genes must keep both candidates.
    assert index.alias_to_kegg["SHARED"] == {"hsa:983", "hsa:4193"}
    # A line with no symbol list is skipped, not stored with a junk symbol.
    assert "hsa:9999" not in index.kegg_to_primary


# --------------------------------------------------------------------------
# Mapping outcomes
# --------------------------------------------------------------------------


async def test_primary_symbols_map(_kegg_mocked):
    report = await IdentifierMapper().map_identifiers(["TP53", "CDK1"], "hsa")
    assert [i.kegg_gene_id for i in report.identifiers] == ["hsa:7157", "hsa:983"]
    assert all(i.status is MappingStatus.MAPPED for i in report.identifiers)
    assert report.mapping_rate == 1.0


async def test_outdated_symbol_is_rescued_via_its_alias(_kegg_mocked):
    """`MARCH1` was renamed `MARCHF1` in 2020. An older gene list still says
    MARCH1, and dropping it would be a silent data loss."""
    report = await IdentifierMapper().map_identifiers(["MARCH1"], "hsa")
    item = report.identifiers[0]

    assert item.status is MappingStatus.MAPPED
    assert item.kegg_gene_id == "hsa:55016"
    assert item.gene_symbol == "MARCHF1"
    assert item.mapping_source == "kegg_alias"
    # The user is told their name was outdated, rather than it being hidden.
    assert "alias" in (item.note or "")
    assert "MARCHF1" in (item.note or "")


async def test_ambiguous_alias_is_reported_not_guessed(_kegg_mocked):
    """`SHARED` belongs to two genes. Picking one would put an unverified gene
    into the statistics."""
    report = await IdentifierMapper().map_identifiers(["SHARED"], "hsa")
    item = report.identifiers[0]

    assert item.status is MappingStatus.AMBIGUOUS
    assert item.kegg_gene_id is None
    assert sorted(item.candidates) == ["hsa:4193", "hsa:983"]
    # And it must not reach the query set.
    assert report.kegg_gene_ids == []


async def test_duplicates_are_marked_not_removed(_kegg_mocked):
    """A list of 300 containing 40 repeats usually means two conditions were
    concatenated by accident, which the user should see."""
    report = await IdentifierMapper().map_identifiers(["TP53", "TP53", "tp53"], "hsa")

    assert report.submitted_count == 3
    assert report.duplicate_count == 2
    assert report.unique_count == 1
    assert report.kegg_gene_ids == ["hsa:7157"]


async def test_unknown_symbol_reports_why(_kegg_mocked):
    report = await IdentifierMapper().map_identifiers(["NOT_A_GENE"], "hsa")
    item = report.identifiers[0]
    assert item.status is MappingStatus.UNMAPPED
    assert "NOT_A_GENE" in (item.note or "")


async def test_metabolite_is_recognised_and_explained(_kegg_mocked):
    """Metabolites are valid input, just not for gene-based enrichment. Saying
    so is more useful than calling them unrecognised."""
    report = await IdentifierMapper().map_identifiers(["C00031"], "hsa")
    item = report.identifiers[0]
    assert item.status is MappingStatus.UNMAPPED
    assert "Metabolite" in (item.note or "")


async def test_ensembl_is_recognised_as_unsupported(_kegg_mocked):
    report = await IdentifierMapper().map_identifiers(["ENSG00000141510"], "hsa")
    assert "not yet supported" in (report.identifiers[0].note or "")


async def test_ncbi_gene_ids_map_through_conv(_kegg_mocked):
    report = await IdentifierMapper().map_identifiers(["7157"], "hsa")
    item = report.identifiers[0]
    assert item.kegg_gene_id == "hsa:7157"
    assert item.mapping_source == "kegg_conv"


async def test_query_set_excludes_everything_unverified(_kegg_mocked):
    """Only confirmed mappings reach enrichment."""
    report = await IdentifierMapper().map_identifiers(
        ["TP53", "SHARED", "NOT_A_GENE", "C00031", "ENSG00000141510", "TP53"], "hsa"
    )
    assert report.kegg_gene_ids == ["hsa:7157"]


async def test_empty_input_is_rejected():
    with pytest.raises(InvalidInputError, match="No identifiers"):
        await IdentifierMapper().map_identifiers([], "hsa")


async def test_oversized_input_is_rejected():
    """A list this long is a whole expression matrix, and mapping it would
    hammer the public APIs."""
    with pytest.raises(InvalidInputError, match="exceeds the limit"):
        await IdentifierMapper().map_identifiers([f"GENE{i}" for i in range(5001)], "hsa")


# --------------------------------------------------------------------------
# Enrichment over the same fixtures
# --------------------------------------------------------------------------


async def test_enrichment_counts_within_the_background(_kegg_mocked):
    """Pathway size and overlap must be counted in the same universe as the
    query, or a pathway can come out larger than the background."""
    outcome = await EnrichmentRunner().run(
        EnrichmentRequest(gene_ids=["hsa:7157", "hsa:983"], organism="hsa", min_pathway_size=1)
    )

    assert outcome.background_size == 5  # five annotated genes in the link table
    assert outcome.query_size == 2

    by_id = {r.term_id: r for r in outcome.results}
    assert by_id["hsa04110"].overlap_count == 2
    assert by_id["hsa04110"].pathway_size == 3
    assert all(r.pathway_size <= r.background_size for r in outcome.results)


async def test_provenance_records_the_statistical_question(_kegg_mocked):
    outcome = await EnrichmentRunner().run(
        EnrichmentRequest(gene_ids=["hsa:7157"], organism="hsa", min_pathway_size=1)
    )
    provenance = outcome.provenance()

    assert provenance["background_mode"] == "annotated_in_source"
    assert provenance["background_size"] == 5
    assert provenance["correction_method"] == "benjamini_hochberg"
    assert provenance["source_version"] == "588 entries, 2026/12/23"
    assert "hypergeometric" in provenance["statistical_test"]
    assert provenance["pathway_size_filter"] == [1, 500]


async def test_user_supplied_background_is_intersected_with_annotation(_kegg_mocked):
    """A background gene KEGG knows nothing about cannot be in any pathway.
    Leaving it in would inflate N and deflate every p-value."""
    outcome = await EnrichmentRunner().run(
        EnrichmentRequest(
            gene_ids=["hsa:7157"],
            organism="hsa",
            background_mode=BackgroundMode.USER_SUPPLIED,
            background_gene_ids=["hsa:7157", "hsa:983", "hsa:00000"],
            min_pathway_size=1,
        )
    )
    assert outcome.background_size == 2
    assert outcome.background_mode is BackgroundMode.USER_SUPPLIED


async def test_genes_outside_the_background_are_reported(_kegg_mocked):
    outcome = await EnrichmentRunner().run(
        EnrichmentRequest(
            gene_ids=["hsa:7157", "hsa:12345"], organism="hsa", min_pathway_size=1
        )
    )
    assert outcome.genes_not_in_background == ["hsa:12345"]
    assert outcome.query_size == 1


async def test_no_overlapping_genes_at_all_is_an_error(_kegg_mocked):
    """Rather than returning an empty table that looks like 'no enrichment
    found', which is a different and misleading claim."""
    with pytest.raises(InvalidInputError, match="(?i)none of the"):
        await EnrichmentRunner().run(
            EnrichmentRequest(gene_ids=["hsa:99999"], organism="hsa")
        )


async def test_unimplemented_source_is_refused_not_silently_substituted(_kegg_mocked):
    from app.models.enrichment import EnrichmentSource

    with pytest.raises(InvalidInputError, match="not implemented"):
        await EnrichmentRunner().run(
            EnrichmentRequest(
                gene_ids=["hsa:7157"], organism="hsa", source=EnrichmentSource.REACTOME
            )
        )
