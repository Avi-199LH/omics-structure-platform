"""Module D: assembling everything known about one protein's structure.

Given a UniProt accession (or a KEGG gene ID), this returns the protein's
identity and sequence from UniProt, its experimental structures from RCSB PDB,
and its predicted model from AlphaFold DB — as one list, with every entry
labelled by kind.

WHY THE RANKING MATTERS
-----------------------
P53 has 318 PDB cross-references. Showing all of them unranked would be
useless, and fetching metadata for all of them would be 318 requests to a
public API for one page view.

So experimental structures are ranked and the list is capped. The ranking is
by resolution, best first, because for most purposes the highest-resolution
structure of a protein is the one a researcher wants to look at first — and
critically, for docking, resolution is one of the main determinants of whether
the result means anything.

The predicted model is always included and always last, never mixed into the
experimental ranking. A prediction is not a low-ranked measurement; it is a
different kind of evidence, and sorting them into one list by "quality" would
imply a comparison that cannot be made.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from app.adapters.kegg import KeggAdapter
from app.adapters.structures import AlphaFoldAdapter, RcsbAdapter, StructureSummary
from app.adapters.uniprot import UniProtAdapter, UniProtEntry, looks_like_uniprot_accession
from app.errors import NotFoundError

logger = logging.getLogger(__name__)

# How many PDB entries to fetch metadata for. Each is one request to RCSB, so
# this is a direct trade between page richness and being a good API citizen.
MAX_EXPERIMENTAL_STRUCTURES = 8


@dataclass
class ProteinStructureReport:
    entry: UniProtEntry
    structures: list[StructureSummary]
    total_pdb_entries: int
    structures_shown: int
    alphafold_available: bool
    notes: list[str]
    default_structure_id: str | None = None

    @property
    def experimental(self) -> list[StructureSummary]:
        return [s for s in self.structures if s.kind == "experimental"]

    @property
    def predicted(self) -> list[StructureSummary]:
        return [s for s in self.structures if s.kind == "predicted"]


class StructureService:
    def __init__(
        self,
        uniprot: UniProtAdapter | None = None,
        rcsb: RcsbAdapter | None = None,
        alphafold: AlphaFoldAdapter | None = None,
        kegg: KeggAdapter | None = None,
    ) -> None:
        self.uniprot = uniprot or UniProtAdapter()
        self.rcsb = rcsb or RcsbAdapter()
        self.alphafold = alphafold or AlphaFoldAdapter()
        self.kegg = kegg or KeggAdapter()

    async def resolve_accession(self, identifier: str, organism: str = "hsa") -> str:
        """Accept a UniProt accession, a gene symbol or a KEGG gene ID.

        This is what lets a click in the pathway explorer — which deals in KEGG
        gene IDs — land on a protein page without the user translating
        anything.
        """
        value = identifier.strip()

        if looks_like_uniprot_accession(value):
            return value.upper()

        # A KEGG gene ID: ask the index for its symbol, then UniProt for the
        # accession. Going via the symbol rather than guessing keeps every hop
        # backed by a database assertion.
        symbol = value
        if ":" in value:
            index = await self.kegg.get_gene_index(organism)
            symbol = index.kegg_to_primary.get(value.lower()) or ""
            if not symbol:
                raise NotFoundError(
                    f"KEGG has no gene {value} for organism {organism}, so no "
                    "protein could be identified.",
                    {"identifier": identifier, "organism": organism},
                )

        taxon = _TAXON_BY_ORGANISM.get(organism, 9606)
        matches = await self.uniprot.search_by_gene(symbol, taxon_id=taxon)
        if not matches:
            raise NotFoundError(
                f"UniProt has no reviewed entry for gene '{symbol}' in this organism.",
                {"gene_symbol": symbol, "taxon_id": taxon},
            )
        return matches[0].accession

    async def get_structures(self, accession: str) -> ProteinStructureReport:
        """Collect everything known about one protein's structure."""
        entry = await self.uniprot.get_entry(accession)

        pdb_ids = entry.cross_references.get("PDB", [])
        notes: list[str] = []

        # RCSB metadata and the AlphaFold lookup are independent, so they run
        # together rather than one after the other.
        selected = pdb_ids[:MAX_EXPERIMENTAL_STRUCTURES]
        experimental_task = asyncio.gather(
            *(self.rcsb.get_entry(pdb_id) for pdb_id in selected),
            return_exceptions=True,
        )
        predicted_task = self._safe_alphafold(entry.accession, notes)

        experimental_results, predicted = await asyncio.gather(
            experimental_task, predicted_task
        )

        experimental: list[StructureSummary] = []
        for pdb_id, result in zip(selected, experimental_results, strict=True):
            if isinstance(result, BaseException):
                # One unavailable entry must not lose the rest of the page.
                notes.append(
                    f"Metadata for PDB entry {pdb_id} could not be retrieved "
                    f"({result.__class__.__name__}); it is omitted."
                )
                continue
            experimental.append(result)

        # Best resolution first. Entries without a resolution (NMR, for
        # instance) sort last rather than being treated as perfect.
        experimental.sort(
            key=lambda s: (s.resolution_angstrom is None, s.resolution_angstrom or 0.0)
        )

        if len(pdb_ids) > len(selected):
            notes.append(
                f"UniProt lists {len(pdb_ids)} PDB entries for this protein; the "
                f"first {len(selected)} were retrieved and are shown ranked by "
                "resolution."
            )

        if not experimental and not predicted:
            notes.append(
                "No experimental structure and no AlphaFold model are available "
                "for this protein."
            )

        structures = experimental + ([predicted] if predicted else [])

        # WHICH STRUCTURE TO SHOW FIRST
        # The list is ranked by resolution, because resolution is what decides
        # whether a structure is good enough to dock into. But the structure
        # to *open* is chosen by coverage instead.
        #
        # Found by looking at the real page: p53's best-resolution entry is
        # 1AIE at 1.5 A, which is 31 of its 393 residues -- the tetramerisation
        # domain alone. Opening it shows a single helix, and a reader who does
        # not check the residue count comes away believing that is p53. The
        # most complete structure is the honest first impression; the ranked
        # table is right there for anyone who wants the sharpest one.
        default = max(
            experimental,
            key=lambda s: (s.modelled_residue_count or 0, -(s.resolution_angstrom or 99)),
            default=None,
        )
        default_id = (default or predicted).external_id if (default or predicted) else None

        logger.info(
            "structures assembled",
            extra={
                "ctx_accession": entry.accession,
                "ctx_experimental": len(experimental),
                "ctx_predicted": bool(predicted),
                "ctx_pdb_total": len(pdb_ids),
            },
        )

        return ProteinStructureReport(
            entry=entry,
            structures=structures,
            total_pdb_entries=len(pdb_ids),
            structures_shown=len(structures),
            alphafold_available=predicted is not None,
            notes=notes,
            default_structure_id=default_id,
        )

    async def _safe_alphafold(
        self, accession: str, notes: list[str]
    ) -> StructureSummary | None:
        """An AlphaFold outage must not take the whole protein page with it.

        A missing model is normal and already returns None. This catches the
        other case — the service being unreachable — and records it as a note,
        so the page still shows the experimental structures and says plainly
        what could not be checked.
        """
        try:
            return await self.alphafold.get_prediction(accession)
        except Exception as exc:
            notes.append(
                "AlphaFold DB could not be reached, so it is unknown whether a "
                f"predicted model exists ({exc.__class__.__name__})."
            )
            return None


# KEGG organism code to NCBI taxonomy ID, for the organisms the UI offers.
_TAXON_BY_ORGANISM = {
    "hsa": 9606,
    "mmu": 10090,
    "rno": 10116,
    "dre": 7955,
}
