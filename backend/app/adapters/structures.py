"""Structure adapters: RCSB PDB and the AlphaFold Protein Structure Database.

Two sources of 3D protein structure, and the distinction between them is the
single most important thing this module communicates.

EXPERIMENTAL (RCSB PDB)
    A structure measured in a laboratory — X-ray crystallography, cryo-EM or
    NMR. It carries a method and, for diffraction methods, a resolution in
    angstroms. Lower is better: 1.5 Å resolves individual atoms, 3.5 Å resolves
    little more than the backbone fold.

PREDICTED (AlphaFold DB)
    A model computed from sequence. Often excellent, sometimes wrong, and the
    places it is wrong are not random. AlphaFold stores its per-residue
    confidence (pLDDT, 0-100) in the B-factor column of the coordinate file,
    which is why a viewer can colour by it directly:

        pLDDT > 90   very high; the backbone and side chains are reliable
        70-90        confident backbone
        50-70        low; treat with caution
        < 50         very low, and frequently a sign of intrinsic disorder
                     rather than a bad prediction

    A predicted model also has no ligands, no cofactors, no metals and no
    waters, and represents a single conformation. Docking into one without
    knowing that produces confident nonsense.

We do not predict structures ourselves, as the development brief instructs.
We retrieve AlphaFold DB's existing models. The provider interface below is
shaped so another prediction service can be added later without touching
anything that consumes it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Literal

from app.adapters.base import BaseAdapter
from app.adapters.uniprot import looks_like_uniprot_accession
from app.config import get_settings
from app.errors import UpstreamDataError

logger = logging.getLogger(__name__)

RCSB_DATA_URL = "https://data.rcsb.org"
RCSB_FILES_URL = "https://files.rcsb.org"
ALPHAFOLD_URL = "https://alphafold.ebi.ac.uk"

StructureKindLiteral = Literal["experimental", "predicted"]


@dataclass
class StructureSummary:
    """One available structure, from either kind of source.

    `kind` is required and has no default. A structure cannot be described by
    this platform without saying whether it was measured or computed.
    """

    kind: StructureKindLiteral
    source: str
    external_id: str
    title: str | None = None

    # Experimental only. Null for predictions, which is itself informative.
    experimental_method: str | None = None
    resolution_angstrom: float | None = None

    # How many amino acids are actually present in the coordinates. A
    # high-resolution structure of a 31-residue fragment is not a structure of
    # a 393-residue protein, and without this number it looks like one.
    modelled_residue_count: int | None = None

    # Predicted only.
    model_version: str | None = None
    mean_plddt: float | None = None

    coordinates_url: str | None = None
    cif_url: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_prediction(self) -> bool:
        return self.kind == "predicted"

    @property
    def source_url(self) -> str:
        if self.source == "rcsb_pdb":
            return f"https://www.rcsb.org/structure/{self.external_id}"
        return f"https://alphafold.ebi.ac.uk/entry/{self.external_id}"

    @property
    def confidence_note(self) -> str | None:
        """A sentence the interface can show verbatim beside the structure."""
        if self.kind == "experimental":
            if self.resolution_angstrom is not None:
                return (
                    f"Experimentally determined by {self.experimental_method or 'an '
                    'unspecified method'} at {self.resolution_angstrom} Å resolution."
                )
            return (
                f"Experimentally determined by "
                f"{self.experimental_method or 'an unspecified method'}."
            )

        base = (
            "Computational prediction from AlphaFold DB, not an experimental "
            "measurement. It contains no ligands, cofactors or waters, and "
            "represents a single conformation."
        )
        if self.mean_plddt is not None:
            base += f" Mean pLDDT confidence {self.mean_plddt:.1f} of 100."
        return base


class RcsbAdapter(BaseAdapter):
    """Experimental structures from the RCSB Protein Data Bank.

    Licence: public domain, so unlike KEGG there is no caching or
    redistribution restriction.
    """

    def __init__(self) -> None:
        super().__init__(
            source_name="rcsb_pdb",
            base_url=RCSB_DATA_URL,
            default_ttl=get_settings().cache_ttl_entity,
        )

    async def get_entry(self, pdb_id: str) -> StructureSummary:
        """Fetch one PDB entry's metadata."""
        pdb_id = _validate_pdb_id(pdb_id)
        result = await self.fetch(f"/rest/v1/core/entry/{pdb_id}")
        data = result.json()

        if not isinstance(data, dict):
            raise UpstreamDataError(
                "RCSB returned an unexpected entry document.",
                {"source": "rcsb_pdb", "pdb_id": pdb_id},
            )

        entry_info = data.get("rcsb_entry_info") or {}

        # Resolution comes back as a list because an entry can combine
        # methods. The best (lowest) value is the informative one.
        resolutions = entry_info.get("resolution_combined") or []
        resolution = min(resolutions) if resolutions else None

        methods = [
            m.get("method")
            for m in (data.get("exptl") or [])
            if isinstance(m, dict) and m.get("method")
        ]

        return StructureSummary(
            kind="experimental",
            source="rcsb_pdb",
            external_id=pdb_id,
            title=(data.get("struct") or {}).get("title"),
            experimental_method=", ".join(methods) if methods else None,
            resolution_angstrom=resolution,
            modelled_residue_count=(
                entry_info.get("deposited_modeled_polymer_monomer_count")
                or entry_info.get("deposited_polymer_monomer_count")
            ),
            coordinates_url=f"{RCSB_FILES_URL}/download/{pdb_id}.pdb",
            cif_url=f"{RCSB_FILES_URL}/download/{pdb_id}.cif",
            extra={
                "polymer_entity_count": entry_info.get("polymer_entity_count"),
                "deposited_model_count": entry_info.get("deposited_model_count"),
                "released": (data.get("rcsb_accession_info") or {}).get(
                    "initial_release_date"
                ),
            },
        )


class AlphaFoldAdapter(BaseAdapter):
    """Predicted structures from the AlphaFold Protein Structure Database.

    Licence: CC BY 4.0.

    We retrieve existing models. We do not run structure prediction, and the
    platform never claims to.
    """

    def __init__(self) -> None:
        super().__init__(
            source_name="alphafold_db",
            base_url=ALPHAFOLD_URL,
            default_ttl=get_settings().cache_ttl_entity,
        )

    async def get_prediction(self, uniprot_accession: str) -> StructureSummary | None:
        """Fetch the AlphaFold model for an accession, if one exists.

        Returns None rather than raising when AlphaFold simply has no model:
        that is a normal, expected answer for many proteins, not an error. A
        genuine outage still raises, because "the service is down" and "there
        is no model" must not look the same to the caller.
        """
        accession = uniprot_accession.strip().upper()

        # Validated here rather than letting AlphaFold reject it. Verified
        # against the live service: a well-formed accession with no model
        # returns 404, but a malformed one returns 400. Without this check a
        # typo would surface as "alphafold_db rejected the request (HTTP 400)",
        # which tells the user nothing about what to fix.
        if not looks_like_uniprot_accession(accession):
            raise ValueError(
                f"Not a UniProt accession: {uniprot_accession!r}. "
                "Expected something like P04637."
            )

        try:
            result = await self.fetch(f"/api/prediction/{accession}")
        except UpstreamDataError as exc:
            if exc.detail.get("status") == 404:
                return None
            raise

        data = result.json()
        if not isinstance(data, list) or not data:
            return None

        entry = data[0]
        if not isinstance(entry, dict):
            raise UpstreamDataError(
                "AlphaFold returned an unexpected prediction document.",
                {"source": "alphafold_db", "accession": accession},
            )

        version = entry.get("latestVersion")

        return StructureSummary(
            kind="predicted",
            source="alphafold_db",
            external_id=entry.get("entryId") or f"AF-{accession}-F1",
            title=entry.get("uniprotDescription"),
            model_version=str(version) if version is not None else None,
            # AlphaFold's API does not report a mean pLDDT; the per-residue
            # values live in the B-factor column of the coordinate file. We
            # leave this None rather than inventing a summary number, and the
            # viewer colours by the real per-residue values.
            mean_plddt=None,
            coordinates_url=entry.get("pdbUrl"),
            cif_url=entry.get("cifUrl"),
            extra={
                "uniprot_start": entry.get("uniprotStart"),
                "uniprot_end": entry.get("uniprotEnd"),
                "model_created": entry.get("modelCreatedDate"),
                "plddt_in_bfactor": True,
            },
        )


def _validate_pdb_id(pdb_id: str) -> str:
    """PDB IDs are four characters: a digit then three alphanumerics.

    Validated because the value goes straight into a URL path.
    """
    cleaned = pdb_id.strip().upper()
    if len(cleaned) != 4 or not cleaned[0].isdigit() or not cleaned.isalnum():
        raise ValueError(f"Not a PDB identifier: {pdb_id!r}. Expected four characters.")
    return cleaned


async def fetch_coordinates(
    kind: StructureKindLiteral, external_id: str, fmt: str = "pdb"
) -> tuple[bytes, str]:
    """Download one structure's atomic coordinates.

    Returns (bytes, content_type).

    WHY THIS GOES THROUGH THE BACKEND
    ---------------------------------
    Both hosts allow cross-origin reads, so a browser could fetch coordinates
    itself. We do it here instead for one concrete reason: Module F docks a
    structure, and a docking result is only reproducible if the file that was
    docked is the same file the user looked at. One fetch path guarantees that.

    Verified while building this: AlphaFold's file host returns 403 to a
    request carrying no User-Agent. Our adapter always sends one.
    """
    if fmt not in {"pdb", "cif"}:
        raise ValueError(f"Unsupported coordinate format: {fmt!r}. Use 'pdb' or 'cif'.")

    if kind == "experimental":
        adapter: BaseAdapter = RcsbAdapter()
        pdb_id = _validate_pdb_id(external_id)
        url = f"{RCSB_FILES_URL}/download/{pdb_id}.{fmt}"
    else:
        adapter = AlphaFoldAdapter()
        entry_id = external_id.strip().upper()
        if not entry_id.startswith("AF-"):
            raise ValueError(
                f"Not an AlphaFold entry id: {external_id!r}. Expected AF-<accession>-F1."
            )
        # The version is part of the filename, so it is read from the entry
        # rather than guessed: a hardcoded v4 silently 404s when AlphaFold
        # releases v5.
        accession = entry_id.split("-")[1]
        prediction = await AlphaFoldAdapter().get_prediction(accession)
        if prediction is None:
            raise UpstreamDataError(
                f"AlphaFold has no model for {accession}.",
                {"source": "alphafold_db", "accession": accession},
            )
        url = (prediction.cif_url if fmt == "cif" else prediction.coordinates_url) or ""
        if not url:
            raise UpstreamDataError(
                f"AlphaFold did not provide a {fmt.upper()} file for {entry_id}.",
                {"source": "alphafold_db", "entry_id": entry_id},
            )

    # Deliberately uncached. A coordinate file is hundreds of kilobytes to
    # several megabytes, and caching them would fill Redis with data that the
    # browser and any CDN in front of us already cache. Released PDB and
    # AlphaFold entries are immutable, so a re-fetch returns the same bytes.
    result = await adapter.fetch(url, accept="text/plain", use_cache=False)
    content_type = "chemical/x-pdb" if fmt == "pdb" else "chemical/x-mmcif"
    return result.text.encode("utf-8"), content_type
