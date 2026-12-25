"""UniProt adapter.

UniProt is the reference for protein sequence and annotation, and it is how a
proteomics identifier (an accession like P04637) becomes something the
gene-based pathway databases can use.

Returns JSON, unlike KEGG. Licence: CC BY 4.0, so unlike KEGG there is no
restriction on caching or redistribution — only on attribution, which the
report module handles.

Endpoints used:
    /uniprotkb/{accession}.json     one entry
    /uniprotkb/search              query by gene symbol or name
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from app.adapters.base import BaseAdapter
from app.config import get_settings
from app.errors import NotFoundError, UpstreamDataError

logger = logging.getLogger(__name__)

UNIPROT_BASE_URL = "https://rest.uniprot.org"

# The official UniProt accession pattern, from their own documentation. Two
# alternatives: the older 6-character form (P04637) and the newer 10-character
# form (A0A022YWF9).
ACCESSION_PATTERN = re.compile(
    r"^(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})$"
)


def looks_like_uniprot_accession(token: str) -> bool:
    """Used by the identifier detector in services/id_mapping.py.

    Worth being strict here: a loose pattern would classify ordinary gene
    symbols as accessions and send them to the wrong lookup.
    """
    return bool(ACCESSION_PATTERN.match(token.strip().upper()))


@dataclass
class UniProtEntry:
    accession: str
    uniprot_id: str | None
    protein_name: str | None
    gene_symbol: str | None
    organism_name: str | None
    organism_taxon_id: int | None
    sequence: str | None
    sequence_length: int | None
    reviewed: bool
    # Cross-references we can follow: {"PDB": ["1TUP", ...], "KEGG": ["hsa:7157"]}
    cross_references: dict[str, list[str]]

    @property
    def url(self) -> str:
        return f"https://www.uniprot.org/uniprotkb/{self.accession}"


class UniProtAdapter(BaseAdapter):
    def __init__(self) -> None:
        super().__init__(
            source_name="uniprot",
            base_url=UNIPROT_BASE_URL,
            default_ttl=get_settings().cache_ttl_entity,
        )

    async def get_entry(self, accession: str) -> UniProtEntry:
        """Fetch one entry by accession.

        Requests only the fields we use. UniProt entries are large — the full
        P04637 record is hundreds of kilobytes of annotation — and asking for
        everything would waste their bandwidth and our cache.
        """
        accession = accession.strip().upper()
        if not looks_like_uniprot_accession(accession):
            raise ValueError(f"Not a UniProt accession: {accession!r}")

        fields = (
            "accession,id,protein_name,gene_primary,organism_name,organism_id,"
            "sequence,reviewed,xref_pdb,xref_kegg"
        )

        try:
            result = await self.fetch(f"/uniprotkb/{accession}.json?fields={fields}")
        except UpstreamDataError as exc:
            if exc.detail.get("status") == 404:
                raise NotFoundError(
                    f"UniProt has no entry for accession {accession}.",
                    {"accession": accession},
                ) from exc
            raise

        return _parse_entry(result.json())

    async def search_by_gene(
        self, gene_symbol: str, taxon_id: int = 9606, *, reviewed_only: bool = True
    ) -> list[UniProtEntry]:
        """Find entries for a gene symbol in one organism.

        `reviewed_only` defaults to True, which restricts results to
        Swiss-Prot: manually curated entries. The alternative, TrEMBL, is
        automatically annotated and contains many near-duplicate predicted
        entries for the same gene. For a structure-analysis workflow the
        curated entry is almost always the one a researcher wants, and getting
        forty unreviewed isoform records instead would be unhelpful.
        """
        symbol = gene_symbol.strip()
        if not re.fullmatch(r"[A-Za-z0-9._\-]{1,30}", symbol):
            raise ValueError(f"Not a usable gene symbol: {gene_symbol!r}")

        query = f"gene:{symbol} AND organism_id:{taxon_id}"
        if reviewed_only:
            query += " AND reviewed:true"

        fields = (
            "accession,id,protein_name,gene_primary,organism_name,organism_id,"
            "sequence,reviewed,xref_pdb,xref_kegg"
        )
        path = f"/uniprotkb/search?query={query}&fields={fields}&size=10&format=json"

        result = await self.fetch(path)
        payload = result.json()

        if not isinstance(payload, dict) or "results" not in payload:
            raise UpstreamDataError(
                "UniProt returned an unexpected search response.",
                {"source": "uniprot", "gene": symbol},
            )

        return [_parse_entry(entry) for entry in payload["results"]]


def _is_reviewed(entry_type: object) -> bool:
    """True only for Swiss-Prot (manually curated) entries.

    Written as its own function because the obvious one-liner is wrong:
    "unreviewed" contains "reviewed", so a naive substring test marks every
    TrEMBL entry as curated.
    """
    text = str(entry_type or "").lower()
    if "unreviewed" in text:
        return False
    return "reviewed" in text


def _parse_entry(data: dict[str, Any]) -> UniProtEntry:
    """Translate UniProt's nested JSON into a flat record.

    Defensive throughout: UniProt omits fields rather than nulling them, so
    every access has to tolerate absence. A TrEMBL entry may have no gene name
    at all.
    """
    if not isinstance(data, dict) or "primaryAccession" not in data:
        raise UpstreamDataError(
            "UniProt returned an entry with no accession.", {"source": "uniprot"}
        )

    description = data.get("proteinDescription") or {}
    recommended = description.get("recommendedName") or {}
    submitted = (description.get("submissionNames") or [{}])[0]
    protein_name = (recommended.get("fullName") or submitted.get("fullName") or {}).get("value")

    genes = data.get("genes") or []
    gene_symbol = (genes[0].get("geneName") or {}).get("value") if genes else None

    organism = data.get("organism") or {}
    sequence = (data.get("sequence") or {}).get("value")

    cross_references: dict[str, list[str]] = {}
    for xref in data.get("uniProtKBCrossReferences") or []:
        database = xref.get("database")
        identifier = xref.get("id")
        if database and identifier:
            cross_references.setdefault(database, []).append(identifier)

    return UniProtEntry(
        accession=data["primaryAccession"],
        uniprot_id=data.get("uniProtkbId"),
        protein_name=protein_name,
        gene_symbol=gene_symbol,
        organism_name=organism.get("scientificName"),
        organism_taxon_id=organism.get("taxonId"),
        sequence=sequence,
        sequence_length=len(sequence) if sequence else None,
        # entryType is "UniProtKB reviewed (Swiss-Prot)" or
        # "UniProtKB unreviewed (TrEMBL)". Note that "unreviewed" contains
        # "reviewed" as a substring, so the negative must be tested first.
        #
        # Surfaced because curated and automatic annotation are different kinds
        # of evidence, the same way experimental and predicted structures are.
        reviewed=_is_reviewed(data.get("entryType")),
        cross_references=cross_references,
    )
