"""Module A: turning messy human input into mapped, canonical identifiers.

This is the least glamorous module in the platform and the one most likely to
decide whether its results are correct.

WHY IT MATTERS
--------------
Identifier chaos is the largest source of silent error in pathway analysis.
A few of the ways a gene list goes wrong:

- **Symbols are renamed.** `MARCH1` became `MARCHF1`, `SEPT2` became `SEPTIN2`.
  A list exported two years ago uses names the current database no longer has.
- **Spreadsheets corrupt them.** Excel converts `SEPT2` to a date and `MARCH1`
  to 1-Mar. This is so common that HGNC renamed the genes partly because of it.
- **One symbol can mean several genes.** Aliases are not unique: `P53` is an
  alias of TP53, but aliases in general can be claimed by multiple loci.
- **Mixed identifier types arrive together**, because a researcher pasted two
  columns from different tools.

A tool that quietly drops 20% of the input still produces an enrichment table
that looks entirely reasonable, and is wrong. So the governing rule of this
module is: **nothing is dropped silently.** Every submitted token comes back
with a status and, where relevant, the candidates it was ambiguous between.

WHAT IT DOES NOT DO
-------------------
It does not guess. An ambiguous alias is reported as ambiguous with its
candidate list, not resolved by picking the first match. Resolving ambiguity is
the researcher's call, because only they know what their experiment measured.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from enum import Enum

from app.adapters.kegg import KeggAdapter, KeggGeneIndex
from app.adapters.uniprot import UniProtAdapter, looks_like_uniprot_accession
from app.errors import InvalidInputError
from app.models.analysis import MappingStatus

logger = logging.getLogger(__name__)

# KEGG accepts at most 100 identifiers per /conv request.
KEGG_CONV_BATCH_SIZE = 100

# A sanity bound on input size. Not arbitrary: a list longer than this is
# almost certainly a whole expression matrix pasted by mistake rather than a
# differential-expression result, and mapping it would hammer the APIs.
MAX_IDENTIFIERS = 5000


class IdentifierType(str, Enum):
    GENE_SYMBOL = "gene_symbol"
    NCBI_GENE_ID = "ncbi_gene_id"
    ENSEMBL_GENE = "ensembl_gene"
    UNIPROT_ACCESSION = "uniprot_accession"
    KEGG_GENE = "kegg_gene"
    KEGG_COMPOUND = "kegg_compound"
    UNKNOWN = "unknown"


# Patterns are deliberately strict. A loose pattern that classifies a gene
# symbol as something else sends it to the wrong lookup, where it fails — and
# an identifier that failed for the wrong reason is harder to debug than one
# that was never recognised.
_NCBI_GENE = re.compile(r"^\d{1,9}$")
_ENSEMBL_GENE = re.compile(r"^ENS[A-Z]*G\d{11}(?:\.\d+)?$", re.IGNORECASE)
_KEGG_GENE = re.compile(r"^[a-z]{3,4}:\d+$", re.IGNORECASE)
_KEGG_COMPOUND = re.compile(r"^C\d{5}$", re.IGNORECASE)
_GENE_SYMBOL = re.compile(r"^[A-Za-z][A-Za-z0-9._\-@]{0,29}$")


def detect_identifier_type(token: str) -> IdentifierType:
    """Classify one identifier by shape.

    Order matters. UniProt accessions are checked before gene symbols because
    some accessions (`P04637`) also satisfy the gene-symbol pattern, and the
    accession interpretation is the right one — no human gene is named P04637.
    """
    value = token.strip()
    if not value:
        return IdentifierType.UNKNOWN

    if _KEGG_GENE.match(value):
        return IdentifierType.KEGG_GENE
    if _NCBI_GENE.match(value):
        return IdentifierType.NCBI_GENE_ID
    if _ENSEMBL_GENE.match(value):
        return IdentifierType.ENSEMBL_GENE
    if _KEGG_COMPOUND.match(value):
        return IdentifierType.KEGG_COMPOUND
    if looks_like_uniprot_accession(value):
        return IdentifierType.UNIPROT_ACCESSION
    if _GENE_SYMBOL.match(value):
        return IdentifierType.GENE_SYMBOL

    return IdentifierType.UNKNOWN


def parse_identifier_text(text: str) -> list[str]:
    """Split pasted text or an uploaded file into identifiers.

    Two shapes of input have to be told apart, and getting this wrong loses
    data either way:

    **A table** (several lines, each with delimited columns) is a results
    export: gene in column one, then log-fold-change and p-value. Only the
    first column is an identifier. Reading the rest would turn `2.31` into an
    unmapped identifier and make the mapping rate look artificially bad.

    **A list on one line** (`TP53, CDK1, MDM2`) is someone pasting their genes
    separated by commas. Here every field is an identifier, and taking only the
    first would silently discard the entire list but one gene.

    The rule: if the input has more than one content line, treat it as a table
    and read the first column of each row. If it is a single line, treat the
    delimiters as separating identifiers and take them all.
    """
    lines = [
        stripped
        for raw_line in text.splitlines()
        if (stripped := raw_line.strip()) and not stripped.startswith("#")
    ]

    if not lines:
        return []

    single_line = len(lines) == 1
    identifiers: list[str] = []

    for line in lines:
        fields = _split_fields(line)
        chosen = fields if single_line else fields[:1]
        for field_value in chosen:
            token = field_value.strip().strip("\"'")
            if token:
                identifiers.append(token)

    return identifiers


def _split_fields(line: str) -> list[str]:
    """Split one line on whichever delimiter it uses.

    Checked in order of how unambiguous they are: a tab is almost always a
    column separator, whereas a space may just be sloppy spacing around commas.
    """
    for delimiter in ("\t", ",", ";"):
        if delimiter in line:
            return line.split(delimiter)
    return line.split()


@dataclass
class MappedIdentifier:
    """One submitted token and what became of it."""

    original: str
    detected_type: IdentifierType
    status: MappingStatus
    kegg_gene_id: str | None = None
    gene_symbol: str | None = None
    uniprot_accession: str | None = None
    mapping_source: str | None = None
    candidates: list[str] = field(default_factory=list)
    note: str | None = None


@dataclass
class MappingReport:
    """The outcome of mapping a whole list.

    `mapping_rate` is surfaced prominently in the interface and in every
    exported report, because a low rate invalidates the enrichment that follows
    and the user has to see it before they interpret anything.
    """

    identifiers: list[MappedIdentifier]
    submitted_count: int
    duplicate_count: int

    @property
    def unique_count(self) -> int:
        return len([i for i in self.identifiers if i.status is not MappingStatus.DUPLICATE])

    @property
    def mapped(self) -> list[MappedIdentifier]:
        return [i for i in self.identifiers if i.status is MappingStatus.MAPPED]

    @property
    def unmapped(self) -> list[MappedIdentifier]:
        return [i for i in self.identifiers if i.status is MappingStatus.UNMAPPED]

    @property
    def ambiguous(self) -> list[MappedIdentifier]:
        return [i for i in self.identifiers if i.status is MappingStatus.AMBIGUOUS]

    @property
    def mapping_rate(self) -> float:
        return len(self.mapped) / self.unique_count if self.unique_count else 0.0

    @property
    def kegg_gene_ids(self) -> list[str]:
        """The query set for enrichment: mapped genes only, deduplicated.

        Ambiguous and unmapped identifiers are deliberately excluded. Including
        a guessed resolution would put an unverified gene into the statistics.
        """
        seen: set[str] = set()
        out: list[str] = []
        for item in self.mapped:
            if item.kegg_gene_id and item.kegg_gene_id not in seen:
                seen.add(item.kegg_gene_id)
                out.append(item.kegg_gene_id)
        return out


class IdentifierMapper:
    """Maps mixed identifier lists to KEGG gene IDs."""

    def __init__(
        self,
        kegg: KeggAdapter | None = None,
        uniprot: UniProtAdapter | None = None,
    ) -> None:
        self.kegg = kegg or KeggAdapter()
        self.uniprot = uniprot or UniProtAdapter()

    async def map_identifiers(
        self, tokens: list[str], organism: str = "hsa", *, taxon_id: int = 9606
    ) -> MappingReport:
        """Map a list of identifiers, reporting every outcome.

        Duplicates are marked rather than removed, so the user can see that
        their list of 300 contained 40 repeats — which is itself worth knowing,
        since it usually means two conditions were concatenated by accident.
        """
        if not tokens:
            raise InvalidInputError(
                "No identifiers were provided. Paste a list or upload a file with "
                "one identifier per line."
            )
        if len(tokens) > MAX_IDENTIFIERS:
            raise InvalidInputError(
                f"{len(tokens)} identifiers were provided, which exceeds the limit of "
                f"{MAX_IDENTIFIERS}. This usually means a full expression matrix was "
                "pasted rather than a result list. Filter to the genes of interest first.",
                {"submitted": len(tokens), "limit": MAX_IDENTIFIERS},
            )

        submitted_count = len(tokens)
        results: list[MappedIdentifier] = []
        seen: set[str] = set()
        to_resolve: list[MappedIdentifier] = []

        # --- pass 1: classify, and mark duplicates -------------------------
        for token in tokens:
            cleaned = token.strip()
            if not cleaned:
                continue

            key = cleaned.upper()
            detected = detect_identifier_type(cleaned)

            if key in seen:
                results.append(
                    MappedIdentifier(
                        original=cleaned,
                        detected_type=detected,
                        status=MappingStatus.DUPLICATE,
                        note="This identifier appears more than once in the input.",
                    )
                )
                continue
            seen.add(key)

            item = MappedIdentifier(
                original=cleaned,
                detected_type=detected,
                status=MappingStatus.UNMAPPED,
            )

            if detected is IdentifierType.UNKNOWN:
                item.note = (
                    "Not recognised as a gene symbol, NCBI gene ID, Ensembl gene ID, "
                    "UniProt accession or KEGG identifier."
                )
            elif detected is IdentifierType.KEGG_COMPOUND:
                # Metabolites are valid input but are not genes, so they cannot
                # enter gene-based enrichment. Said plainly rather than
                # reported as a failure.
                item.note = (
                    "Metabolite identifier. Metabolites are not used in gene-based "
                    "pathway enrichment; metabolite pathway mapping is a separate step."
                )
            else:
                to_resolve.append(item)

            results.append(item)

        # --- pass 2: resolve, grouped by type to batch requests -------------
        gene_index = await self.kegg.get_gene_index(organism)

        await self._resolve_kegg_genes(
            [i for i in to_resolve if i.detected_type is IdentifierType.KEGG_GENE], gene_index
        )
        await self._resolve_symbols(
            [i for i in to_resolve if i.detected_type is IdentifierType.GENE_SYMBOL], gene_index
        )
        await self._resolve_ncbi_ids(
            [i for i in to_resolve if i.detected_type is IdentifierType.NCBI_GENE_ID],
            organism,
            gene_index,
        )
        await self._resolve_uniprot(
            [i for i in to_resolve if i.detected_type is IdentifierType.UNIPROT_ACCESSION],
            gene_index,
        )
        self._mark_ensembl_unsupported(
            [i for i in to_resolve if i.detected_type is IdentifierType.ENSEMBL_GENE]
        )

        duplicate_count = len([i for i in results if i.status is MappingStatus.DUPLICATE])

        report = MappingReport(
            identifiers=results,
            submitted_count=submitted_count,
            duplicate_count=duplicate_count,
        )

        logger.info(
            "identifier mapping complete",
            extra={
                "ctx_submitted": submitted_count,
                "ctx_unique": report.unique_count,
                "ctx_mapped": len(report.mapped),
                "ctx_ambiguous": len(report.ambiguous),
                "ctx_unmapped": len(report.unmapped),
                "ctx_mapping_rate": round(report.mapping_rate, 3),
            },
        )
        return report

    # -- resolvers ---------------------------------------------------------

    async def _resolve_kegg_genes(
        self, items: list[MappedIdentifier], index: KeggGeneIndex
    ) -> None:
        """Already in KEGG form; just confirm the gene exists."""
        for item in items:
            kegg_id = item.original.lower()
            # Checked against every known gene, not only those with symbols:
            # about 6% of KEGG genes (ribosomal RNAs and the like) carry a
            # description but no symbol, and they are still valid genes.
            if kegg_id in index.known_gene_ids:
                item.kegg_gene_id = kegg_id
                item.gene_symbol = index.kegg_to_primary.get(kegg_id)
                item.status = MappingStatus.MAPPED
                item.mapping_source = "kegg"
            else:
                item.note = (
                    f"KEGG has no gene {item.original} for organism "
                    f"{index.organism}. Check the organism setting."
                )

    async def _resolve_symbols(
        self, items: list[MappedIdentifier], index: KeggGeneIndex
    ) -> None:
        """Resolve gene symbols against the cached KEGG index.

        Primary symbols are tried first. Only if that fails do we consult
        aliases, and an alias claimed by more than one gene is reported as
        ambiguous with its candidates rather than resolved by guessing.

        This two-tier approach is what rescues renamed genes without inventing
        mappings: `MARCHF1` hits a primary symbol; an old list saying `MARCH1`
        hits it as an alias.
        """
        for item in items:
            key = item.original.upper()

            kegg_id = index.primary_to_kegg.get(key)
            if kegg_id:
                item.kegg_gene_id = kegg_id
                item.gene_symbol = index.kegg_to_primary.get(kegg_id, item.original)
                item.status = MappingStatus.MAPPED
                item.mapping_source = "kegg_symbol"
                continue

            aliases = index.alias_to_kegg.get(key, set())
            if len(aliases) == 1:
                kegg_id = next(iter(aliases))
                primary = index.kegg_to_primary.get(kegg_id, item.original)
                item.kegg_gene_id = kegg_id
                item.gene_symbol = primary
                item.status = MappingStatus.MAPPED
                item.mapping_source = "kegg_alias"
                if primary.upper() != key:
                    item.note = (
                        f"'{item.original}' is an alias; mapped to the current "
                        f"symbol '{primary}'."
                    )
            elif len(aliases) > 1:
                item.status = MappingStatus.AMBIGUOUS
                item.candidates = sorted(aliases)
                item.note = (
                    f"'{item.original}' is an alias of {len(aliases)} different genes "
                    "and was not mapped. Choose the intended gene, or use a stable "
                    "identifier such as an NCBI gene ID."
                )
            else:
                item.note = (
                    f"No gene with symbol or alias '{item.original}' in KEGG for "
                    f"organism {index.organism}."
                )

    async def _resolve_ncbi_ids(
        self, items: list[MappedIdentifier], organism: str, index: KeggGeneIndex
    ) -> None:
        """Convert NCBI/Entrez gene IDs via KEGG, in batches of 100."""
        if not items:
            return

        by_id = {item.original: item for item in items}
        ids = list(by_id)

        for start in range(0, len(ids), KEGG_CONV_BATCH_SIZE):
            batch = ids[start : start + KEGG_CONV_BATCH_SIZE]
            mapping = await self.kegg.convert_ncbi_gene_ids(organism, batch)

            for ncbi_id in batch:
                item = by_id[ncbi_id]
                kegg_id = mapping.get(ncbi_id)
                if kegg_id:
                    item.kegg_gene_id = kegg_id
                    item.gene_symbol = index.kegg_to_primary.get(kegg_id)
                    item.status = MappingStatus.MAPPED
                    item.mapping_source = "kegg_conv"
                else:
                    item.note = (
                        f"KEGG could not map NCBI gene ID {ncbi_id} for organism "
                        f"{organism}. The gene may be withdrawn, or belong to another "
                        "organism."
                    )

    async def _resolve_uniprot(
        self, items: list[MappedIdentifier], index: KeggGeneIndex
    ) -> None:
        """Resolve protein accessions by asking UniProt for the gene.

        One request per accession — UniProt has no batch endpoint we can use
        without their asynchronous ID-mapping job API, which is overkill here.
        Responses are cached, so a repeated analysis costs nothing.

        UniProt often carries a direct KEGG cross-reference, which is preferred
        over the symbol route because it is an explicit assertion by UniProt
        rather than a name match.
        """
        for item in items:
            try:
                entry = await self.uniprot.get_entry(item.original)
            except Exception as exc:
                item.note = (
                    f"Could not retrieve {item.original} from UniProt: "
                    f"{exc.__class__.__name__}."
                )
                continue

            item.uniprot_accession = entry.accession
            item.gene_symbol = entry.gene_symbol

            # Preferred route: UniProt's own KEGG cross-reference.
            for kegg_ref in entry.cross_references.get("KEGG", []):
                if kegg_ref.lower() in index.known_gene_ids:
                    item.kegg_gene_id = kegg_ref.lower()
                    item.status = MappingStatus.MAPPED
                    item.mapping_source = "uniprot_kegg_xref"
                    break

            if item.status is MappingStatus.MAPPED:
                continue

            # Fallback: match the gene symbol UniProt reports.
            if entry.gene_symbol:
                kegg_id = index.primary_to_kegg.get(entry.gene_symbol.upper())
                if kegg_id:
                    item.kegg_gene_id = kegg_id
                    item.status = MappingStatus.MAPPED
                    item.mapping_source = "uniprot_symbol"
                    continue

            item.note = (
                f"{item.original} resolved to "
                f"{entry.gene_symbol or 'an entry with no gene name'} in UniProt, but "
                f"no matching gene exists in KEGG for organism {index.organism}."
            )

    def _mark_ensembl_unsupported(self, items: list[MappedIdentifier]) -> None:
        """Ensembl IDs are recognised but not yet mappable.

        Mapping them needs either Ensembl's REST API or UniProt's asynchronous
        ID-mapping service, neither of which is wired up yet. Recognising the
        type and saying so is far more useful than reporting them as
        unrecognised garbage, because the user learns the identifier is valid
        and the tool is incomplete — which is the truth.
        """
        for item in items:
            item.note = (
                "Ensembl gene IDs are recognised but not yet supported. Convert to "
                "gene symbols or NCBI gene IDs, or use a different identifier type."
            )
