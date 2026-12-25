"""KEGG adapter.

KEGG's REST API returns tab-separated plain text, not JSON, so this adapter
does more parsing than the others.

LICENSING — read before changing anything here
----------------------------------------------
KEGG is freely accessible for academic use through this API, but it is **not
open data**. Bulk download via FTP requires a paid subscription, redistribution
is restricted, and the pathway map images and KGML carry copyright. Terms:
https://www.kegg.jp/kegg/legal.html

Two rules follow, and they are enforced by design rather than by discipline:

1. **Cache for hours, not forever.** `cache_ttl_reference_data` is 24 hours.
   A short-lived performance cache is ordinary API courtesy; a permanent local
   mirror would be redistribution.
2. **Never serve KEGG's map images.** We fetch KGML (the XML description of a
   map: nodes, coordinates, relations) and render our own interactive SVG from
   the coordinates. We link out to KEGG for the official rendering. This is
   both the licensing-safe choice and the better one, since our SVG can be
   clickable and theirs is a flat picture.

Endpoints used, all verified live against rest.kegg.jp:
    /info/kegg                  release and per-database versions
    /list/pathway/<org>         373 pathways for hsa
    /link/pathway/<org>         40,087 gene-to-pathway links for hsa
    /conv/<org>/ncbi-geneid:N   identifier conversion
    /get/<pathway>/kgml         the map description
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from app.adapters.base import BaseAdapter, FetchResult
from app.config import get_settings
from app.errors import UpstreamDataError

logger = logging.getLogger(__name__)

KEGG_BASE_URL = "https://rest.kegg.jp"


@dataclass
class KeggPathway:
    pathway_id: str   # "hsa04110"
    name: str         # "Cell cycle"

    @property
    def url(self) -> str:
        return f"https://www.kegg.jp/pathway/{self.pathway_id}"


@dataclass
class KeggGeneIndex:
    """Gene symbols to KEGG gene IDs, for one organism.

    Built from /list/<org>, which returns every gene with its symbols and
    description, e.g.

        hsa:7157  CDS  17:complement(...)  TP53, BCC7, P53, TRP53; cellular ...

    The fourth column holds comma-separated symbols before a semicolon, then a
    description. The *first* symbol is the primary one; the rest are aliases.

    Keeping aliases matters biologically. Gene symbols are not stable —
    `MARCH1` was renamed `MARCHF1`, and researchers' lists are full of older
    names. Matching aliases rescues identifiers that a primary-symbol-only
    lookup would silently drop.

    But aliases are also *ambiguous*: one alias can belong to several genes.
    Primary and alias lookups are therefore kept in separate dictionaries, so
    the mapper can prefer an unambiguous primary hit and flag a genuinely
    ambiguous alias rather than quietly picking one.

    Not every KEGG gene has symbols. Of 24,252 human entries, 1,426 carry only
    a description ("U1 spliceosomal RNA", "5S ribosomal RNA") with no symbol
    list and no semicolon. Those genes exist and must be recognised when
    submitted by KEGG ID, but they have no symbol to look up by — hence
    `known_gene_ids` alongside the symbol dictionaries.
    """

    organism: str
    # Upper-cased primary symbol -> KEGG gene ID. One-to-one in practice.
    primary_to_kegg: dict[str, str]
    # Upper-cased alias -> every KEGG gene ID claiming it. Often one-to-many.
    alias_to_kegg: dict[str, set[str]]
    # KEGG gene ID -> its primary symbol, for display. Only genes with symbols.
    kegg_to_primary: dict[str, str]
    # Every KEGG gene ID the organism has, symbols or not. For existence checks.
    known_gene_ids: set[str] = field(default_factory=set)

    @property
    def gene_count(self) -> int:
        return len(self.known_gene_ids)


@dataclass
class KeggGeneSets:
    """The complete annotation for one organism: which genes sit in which
    pathway, and the universe of annotated genes.

    This object *is* the statistical background. `all_genes` is the set of
    genes KEGG has any pathway annotation for, and its size is the `N` in every
    hypergeometric test we run against KEGG.
    """

    organism: str
    pathway_to_genes: dict[str, set[str]]
    gene_to_pathways: dict[str, set[str]]
    pathway_names: dict[str, str]
    source_version: str | None = None

    @property
    def all_genes(self) -> set[str]:
        return set(self.gene_to_pathways)

    @property
    def background_size(self) -> int:
        return len(self.gene_to_pathways)


class KeggAdapter(BaseAdapter):
    def __init__(self) -> None:
        super().__init__(
            source_name="kegg",
            base_url=KEGG_BASE_URL,
            default_ttl=get_settings().cache_ttl_reference_data,
        )

    # -- version / provenance ---------------------------------------------

    async def get_release_info(self) -> dict[str, str]:
        """Parse /info/kegg into a version record for the report.

        The first line carries the overall release; subsequent indented lines
        carry per-database entry counts and dates, e.g.

            pathway        588  2026/12/23
        """
        result = await self.fetch("/info/kegg", accept="text/plain")
        info: dict[str, str] = {}

        lines = result.text.splitlines()
        if lines:
            info["release_line"] = lines[0].strip()

        for line in lines[1:]:
            parts = line.split()
            if len(parts) >= 3 and re.match(r"^\d{4}/\d{2}/\d{2}$", parts[-1]):
                info[parts[0]] = f"{parts[-2]} entries, {parts[-1]}"

        return info

    # -- pathways ----------------------------------------------------------

    async def list_pathways(self, organism: str) -> list[KeggPathway]:
        """All pathways for an organism.

        Response lines look like:
            hsa04110	Cell cycle - Homo sapiens (human)

        KEGG appends the organism name to every pathway title; we strip it,
        because "Cell cycle" is what belongs in a results table and
        " - Homo sapiens (human)" repeated 373 times is noise.
        """
        _validate_organism(organism)
        result = await self.fetch(f"/list/pathway/{organism}", accept="text/plain")

        pathways: list[KeggPathway] = []
        for line in result.text.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            pathway_id = parts[0].strip()
            name = re.sub(r"\s+-\s+[^-]+\([^)]*\)\s*$", "", parts[1].strip())
            pathways.append(KeggPathway(pathway_id=pathway_id, name=name or parts[1].strip()))

        if not pathways:
            raise UpstreamDataError(
                f"KEGG returned no pathways for organism '{organism}'. "
                "Check that the organism code is correct.",
                {"source": "kegg", "organism": organism},
            )
        return pathways

    async def get_gene_sets(self, organism: str) -> KeggGeneSets:
        """Fetch the full gene-to-pathway annotation: our background set.

        Two requests (the link table and the pathway names), both cached for 24
        hours. For human this is about 40,000 links, which is why it is fetched
        once per day rather than per analysis.

        Link lines look like:
            hsa:7157	path:hsa04110

        We normalise `path:hsa04110` to `hsa04110` and keep gene IDs in KEGG's
        own `hsa:7157` form, which is what /conv returns and what KGML uses.
        """
        _validate_organism(organism)

        link_result = await self.fetch(f"/link/pathway/{organism}", accept="text/plain")
        pathways = await self.list_pathways(organism)

        pathway_to_genes: dict[str, set[str]] = {}
        gene_to_pathways: dict[str, set[str]] = {}

        for line in link_result.text.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            gene_id = parts[0].strip()
            pathway_id = parts[1].strip().removeprefix("path:")
            if not gene_id or not pathway_id:
                continue
            pathway_to_genes.setdefault(pathway_id, set()).add(gene_id)
            gene_to_pathways.setdefault(gene_id, set()).add(pathway_id)

        if not gene_to_pathways:
            raise UpstreamDataError(
                f"KEGG returned no gene-to-pathway links for '{organism}', so no "
                "background set could be built and no enrichment can be computed.",
                {"source": "kegg", "organism": organism},
            )

        logger.info(
            "KEGG gene sets loaded",
            extra={
                "ctx_organism": organism,
                "ctx_pathways": len(pathway_to_genes),
                "ctx_background_size": len(gene_to_pathways),
                "ctx_from_cache": link_result.provenance.from_cache,
            },
        )

        return KeggGeneSets(
            organism=organism,
            pathway_to_genes=pathway_to_genes,
            gene_to_pathways=gene_to_pathways,
            pathway_names={p.pathway_id: p.name for p in pathways},
        )

    async def get_gene_index(self, organism: str) -> KeggGeneIndex:
        """Build the symbol lookup index for an organism.

        One request (about 24,000 lines for human), cached for 24 hours. Doing
        the symbol lookup locally against this index rather than calling KEGG's
        /find endpoint per gene turns a 500-request analysis into a single
        cached request, which is the difference between a polite client and an
        abusive one.
        """
        _validate_organism(organism)
        result = await self.fetch(f"/list/{organism}", accept="text/plain")

        primary_to_kegg: dict[str, str] = {}
        alias_to_kegg: dict[str, set[str]] = {}
        kegg_to_primary: dict[str, str] = {}
        known_gene_ids: set[str] = set()

        for line in result.text.splitlines():
            parts = line.split("\t")
            if len(parts) < 4:
                continue

            kegg_id = parts[0].strip()
            if not kegg_id:
                continue
            known_gene_ids.add(kegg_id)

            # Fourth column is either "SYM1, SYM2; description" or, for the
            # ~6% of entries with no symbols, a bare description such as
            # "U1 spliceosomal RNA". The semicolon is the only marker that a
            # symbol list is present, and it is reliable: of the 1,426 human
            # entries without one, none contain a symbol. Splitting on comma
            # regardless would register "U1 spliceosomal RNA" as a gene symbol.
            if ";" not in parts[3]:
                continue

            symbol_field = parts[3].split(";", 1)[0]
            symbols = [s.strip() for s in symbol_field.split(",") if s.strip()]
            if not symbols:
                continue

            primary = symbols[0]
            kegg_to_primary[kegg_id] = primary
            primary_to_kegg.setdefault(primary.upper(), kegg_id)

            for alias in symbols:
                alias_to_kegg.setdefault(alias.upper(), set()).add(kegg_id)

        if not kegg_to_primary:
            raise UpstreamDataError(
                f"KEGG returned no genes for organism '{organism}', so no symbols "
                "can be mapped.",
                {"source": "kegg", "organism": organism},
            )

        logger.info(
            "KEGG gene index loaded",
            extra={
                "ctx_organism": organism,
                "ctx_genes": len(known_gene_ids),
                "ctx_genes_with_symbols": len(kegg_to_primary),
                "ctx_from_cache": result.provenance.from_cache,
            },
        )

        return KeggGeneIndex(
            organism=organism,
            primary_to_kegg=primary_to_kegg,
            alias_to_kegg=alias_to_kegg,
            kegg_to_primary=kegg_to_primary,
            known_gene_ids=known_gene_ids,
        )

    # -- identifier conversion --------------------------------------------

    async def convert_ncbi_gene_ids(
        self, organism: str, ncbi_gene_ids: list[str]
    ) -> dict[str, str]:
        """Map NCBI/Entrez gene IDs to KEGG gene IDs.

        KEGG accepts up to 100 identifiers per request, so callers with longer
        lists must chunk. Returns {original_ncbi_id: kegg_id} and simply omits
        anything KEGG could not map — the caller records those as unmapped,
        visibly, rather than dropping them silently.
        """
        _validate_organism(organism)
        if not ncbi_gene_ids:
            return {}
        if len(ncbi_gene_ids) > 100:
            raise ValueError("KEGG accepts at most 100 identifiers per conversion request")

        query = "+".join(f"ncbi-geneid:{gid}" for gid in ncbi_gene_ids)
        result = await self.fetch(
            f"/conv/{organism}/{query}",
            accept="text/plain",
            ttl=get_settings().cache_ttl_entity,
        )

        mapping: dict[str, str] = {}
        for line in result.text.splitlines():
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            source_id = parts[0].strip().removeprefix("ncbi-geneid:")
            mapping[source_id] = parts[1].strip()
        return mapping

    # -- pathway maps ------------------------------------------------------

    async def get_kgml(self, pathway_id: str) -> FetchResult:
        """Fetch one pathway's KGML.

        Returned as raw text with its provenance attached; parsing into a
        render model belongs in services/pathway_render.py, not here. An
        adapter's job is to get bytes from a source and say where they came
        from.
        """
        if not re.fullmatch(r"[a-z]{3,4}\d{5}", pathway_id):
            raise ValueError(f"Not a KEGG pathway identifier: {pathway_id!r}")
        return await self.fetch(f"/get/{pathway_id}/kgml", accept="application/xml")


def _validate_organism(organism: str) -> None:
    """KEGG organism codes are three or four lowercase letters, e.g. hsa, mmu.

    Validated rather than trusted because this value goes straight into a URL
    path, and because a typo here would silently produce an empty background
    set rather than an error.
    """
    if not re.fullmatch(r"[a-z]{3,4}", organism):
        raise ValueError(
            f"Not a KEGG organism code: {organism!r}. Expected something like 'hsa'."
        )
