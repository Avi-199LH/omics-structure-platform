"""KEGG adapter tests, run against recorded responses rather than the live API.

Tests that depend on KEGG being up are not tests, they are a weather report.
The fixtures here are trimmed captures of real rest.kegg.jp responses, so the
parsing logic is exercised against KEGG's actual text format while the suite
stays runnable with the network off.

The retry tests are the important ones. They encode behaviour we observed for
real: PubChem answered "server busy" on this project's very first API call and
succeeded on retry, so the retry path is not hypothetical.
"""

import httpx
import pytest
import respx

from app.adapters.base import _memory_cache
from app.adapters.kegg import KEGG_BASE_URL, KeggAdapter
from app.errors import UpstreamDataError, UpstreamUnavailableError

# Real KEGG response format: "hsa04110\tCell cycle - Homo sapiens (human)"
PATHWAY_LIST = (
    "hsa01100\tMetabolic pathways - Homo sapiens (human)\n"
    "hsa04110\tCell cycle - Homo sapiens (human)\n"
    "hsa04115\tp53 signaling pathway - Homo sapiens (human)\n"
)

# Real format: "hsa:7157\tpath:hsa04110"
LINK_TABLE = (
    "hsa:7157\tpath:hsa04110\n"
    "hsa:7157\tpath:hsa04115\n"
    "hsa:1017\tpath:hsa04110\n"
    "hsa:596\tpath:hsa04115\n"
)

INFO_TEXT = (
    "kegg\tKEGG (Kyoto Encyclopedia of Genes and Genomes)\n"
    "             pathway        588  2026/12/23\n"
    "             brite          208  2026/12/24\n"
)


@pytest.fixture(autouse=True)
def _clear_cache():
    """The adapter cache is process-wide, so each test starts from empty."""
    _memory_cache.clear()
    yield
    _memory_cache.clear()


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------


@respx.mock
async def test_pathway_names_have_the_organism_suffix_stripped():
    """KEGG appends " - Homo sapiens (human)" to all 373 pathway titles.

    Keeping it would repeat the same 24 characters in every row of the results
    table, so the adapter strips it.
    """
    respx.get(f"{KEGG_BASE_URL}/list/pathway/hsa").mock(
        return_value=httpx.Response(200, text=PATHWAY_LIST)
    )

    pathways = await KeggAdapter().list_pathways("hsa")

    assert [p.pathway_id for p in pathways] == ["hsa01100", "hsa04110", "hsa04115"]
    assert pathways[1].name == "Cell cycle"
    assert pathways[2].name == "p53 signaling pathway"
    assert pathways[1].url == "https://www.kegg.jp/pathway/hsa04110"


@respx.mock
async def test_gene_sets_build_the_background_from_the_link_table():
    """The background set is the genes KEGG has any annotation for.

    Three distinct genes appear in the fixture, so the background size is 3 —
    this is the `N` of every hypergeometric test against KEGG.
    """
    respx.get(f"{KEGG_BASE_URL}/link/pathway/hsa").mock(
        return_value=httpx.Response(200, text=LINK_TABLE)
    )
    respx.get(f"{KEGG_BASE_URL}/list/pathway/hsa").mock(
        return_value=httpx.Response(200, text=PATHWAY_LIST)
    )

    gene_sets = await KeggAdapter().get_gene_sets("hsa")

    assert gene_sets.background_size == 3
    assert gene_sets.all_genes == {"hsa:7157", "hsa:1017", "hsa:596"}
    # The "path:" prefix must be stripped, or nothing joins to pathway names.
    assert gene_sets.pathway_to_genes["hsa04110"] == {"hsa:7157", "hsa:1017"}
    assert gene_sets.gene_to_pathways["hsa:7157"] == {"hsa04110", "hsa04115"}
    assert gene_sets.pathway_names["hsa04110"] == "Cell cycle"


@respx.mock
async def test_release_info_is_parsed_for_provenance():
    respx.get(f"{KEGG_BASE_URL}/info/kegg").mock(
        return_value=httpx.Response(200, text=INFO_TEXT)
    )
    info = await KeggAdapter().get_release_info()
    assert "KEGG (Kyoto Encyclopedia" in info["release_line"]
    assert info["pathway"] == "588 entries, 2026/12/23"


@respx.mock
async def test_identifier_conversion():
    respx.get(url__startswith=f"{KEGG_BASE_URL}/conv/hsa/").mock(
        return_value=httpx.Response(
            200, text="ncbi-geneid:7157\thsa:7157\nncbi-geneid:1017\thsa:1017\n"
        )
    )
    mapping = await KeggAdapter().convert_ncbi_gene_ids("hsa", ["7157", "1017"])
    assert mapping == {"7157": "hsa:7157", "1017": "hsa:1017"}


@respx.mock
async def test_unmapped_identifiers_are_omitted_not_invented():
    """KEGG simply does not return a line for an ID it cannot map.

    The adapter must not fabricate an entry. The caller records the absence as
    `unmapped`, visibly, which is Module A's job.
    """
    respx.get(url__startswith=f"{KEGG_BASE_URL}/conv/hsa/").mock(
        return_value=httpx.Response(200, text="ncbi-geneid:7157\thsa:7157\n")
    )
    mapping = await KeggAdapter().convert_ncbi_gene_ids("hsa", ["7157", "99999999"])
    assert mapping == {"7157": "hsa:7157"}
    assert "99999999" not in mapping


# --------------------------------------------------------------------------
# Caching and retrying
# --------------------------------------------------------------------------


@respx.mock
async def test_second_request_is_served_from_cache():
    """KEGG's human link table is 40,087 rows. Fetching it per analysis rather
    than per day would be abusive, so the cache is a courtesy requirement."""
    route = respx.get(f"{KEGG_BASE_URL}/list/pathway/hsa").mock(
        return_value=httpx.Response(200, text=PATHWAY_LIST)
    )

    adapter = KeggAdapter()
    await adapter.list_pathways("hsa")
    await adapter.list_pathways("hsa")

    assert route.call_count == 1


@respx.mock
async def test_transient_error_is_retried_then_succeeds():
    """A 503 followed by a 200 must yield the 200.

    This is the PubChem-busy case, which happened on the first real API call
    this project ever made.
    """
    route = respx.get(f"{KEGG_BASE_URL}/list/pathway/hsa").mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(200, text=PATHWAY_LIST),
        ]
    )

    pathways = await KeggAdapter().list_pathways("hsa")

    assert route.call_count == 2
    assert len(pathways) == 3


@respx.mock
async def test_persistent_outage_raises_a_retryable_error():
    respx.get(f"{KEGG_BASE_URL}/list/pathway/hsa").mock(return_value=httpx.Response(503))

    with pytest.raises(UpstreamUnavailableError) as exc_info:
        await KeggAdapter().list_pathways("hsa")

    # The frontend offers a retry button based on this flag.
    assert exc_info.value.retryable is True
    assert "kegg" in exc_info.value.detail["source"]


@respx.mock
async def test_missing_record_is_not_retried():
    """A 404 will still be a 404 in three seconds, so retrying wastes the
    user's time and the source's capacity."""
    route = respx.get(f"{KEGG_BASE_URL}/get/hsa99999/kgml").mock(
        return_value=httpx.Response(404)
    )

    with pytest.raises(UpstreamDataError):
        await KeggAdapter().get_kgml("hsa99999")

    assert route.call_count == 1


@respx.mock
async def test_empty_response_raises_rather_than_returning_nothing():
    """An empty background set must be an error, never a silent zero.

    If this returned an empty result, enrichment would run against a background
    of zero genes and produce meaningless output rather than failing.
    """
    respx.get(f"{KEGG_BASE_URL}/link/pathway/hsa").mock(
        return_value=httpx.Response(200, text="")
    )
    respx.get(f"{KEGG_BASE_URL}/list/pathway/hsa").mock(
        return_value=httpx.Response(200, text=PATHWAY_LIST)
    )

    with pytest.raises(UpstreamDataError, match="no gene-to-pathway links"):
        await KeggAdapter().get_gene_sets("hsa")


# --------------------------------------------------------------------------
# Input validation
# --------------------------------------------------------------------------


@pytest.mark.parametrize("organism", ["", "h", "HSA", "hsa1", "../etc", "hs a"])
async def test_bad_organism_codes_are_rejected(organism):
    """The organism code goes straight into a URL path, and a typo would
    otherwise produce an empty background set rather than an error."""
    with pytest.raises(ValueError, match="organism code"):
        await KeggAdapter().list_pathways(organism)


@pytest.mark.parametrize("pathway", ["hsa", "04110", "hsa0411", "../../x", "HSA04110"])
async def test_bad_pathway_identifiers_are_rejected(pathway):
    with pytest.raises(ValueError, match="pathway identifier"):
        await KeggAdapter().get_kgml(pathway)


async def test_conversion_batch_limit_is_enforced():
    """KEGG accepts at most 100 identifiers per conversion request."""
    with pytest.raises(ValueError, match="at most 100"):
        await KeggAdapter().convert_ncbi_gene_ids("hsa", [str(i) for i in range(101)])
