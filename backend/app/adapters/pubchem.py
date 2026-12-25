"""PubChem adapter: finding a compound and retrieving what PubChem knows.

WHAT PUBCHEM IS
---------------
PubChem is the NIH's public chemistry database: roughly 120 million compounds,
each with a numeric identifier called a CID. For this platform it answers one
question — "the user typed 'aspirin', what molecule is that?" — and supplies
the SMILES string, which is the compact text form of a chemical structure that
everything downstream works from.

WHAT THIS ADAPTER DELIBERATELY DOES NOT DO
------------------------------------------
It does not compute molecular properties. PubChem publishes its own computed
properties (molecular weight, XLogP, hydrogen-bond counts) and those are
retrieved here and kept, but the descriptors this platform *reports* are
computed locally with RDKit from the structure — see
`app/services/ligand_service.py`.

Two reasons. First, a descriptor is only meaningful alongside the software
version that produced it, and we can state RDKit's version but not the version
of whatever PubChem used. Second, keeping both and comparing them is a free
correctness check: if our RDKit molecular weight disagrees with PubChem's, one
of us has parsed the structure wrong, and that is worth surfacing rather than
hiding.

A NOTE ON RELIABILITY
---------------------
PubChem answers HTTP 200 with a body saying `PUGREST.ServerBusy` rather than
returning an error status, and it does this often — during development it
refused for several minutes at a stretch. The base adapter already treats that
body as a retryable failure. This is why the platform never reports "no such
compound" when what actually happened was "the service was busy".

PubChem asks for no more than 5 requests per second and no API key.
Licence: public domain (https://www.ncbi.nlm.nih.gov/home/about/policies/).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from app.adapters.base import BaseAdapter
from app.config import get_settings
from app.errors import NotFoundError, UpstreamDataError

logger = logging.getLogger(__name__)

PUBCHEM_URL = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"

# Properties to ask PubChem for.
#
# PubChem renamed two of these in July 2025: CanonicalSMILES became
# ConnectivitySMILES, and IsomericSMILES became AbsoluteSMILES. Both the new
# and old names are read when parsing the response, so this keeps working
# against either vintage of the service rather than silently losing the
# structure if the deployment talks to an older mirror.
REQUESTED_PROPERTIES = (
    "Title",
    "MolecularFormula",
    "MolecularWeight",
    "SMILES",
    "ConnectivitySMILES",
    "XLogP",
    "HBondDonorCount",
    "HBondAcceptorCount",
    "RotatableBondCount",
    "TPSA",
    "Charge",
    "IUPACName",
    "InChIKey",
)

_SMILES_KEYS = ("SMILES", "AbsoluteSMILES", "IsomericSMILES", "ConnectivitySMILES",
                "CanonicalSMILES")


@dataclass
class PubChemCompound:
    """What PubChem says about a compound. Not what we computed."""

    cid: int
    name: str | None
    smiles: str | None
    molecular_formula: str | None
    inchikey: str | None
    iupac_name: str | None

    #: PubChem's own computed properties, kept verbatim and labelled as
    #: theirs. Never mixed with the RDKit descriptors we compute.
    properties: dict[str, Any] = field(default_factory=dict)

    @property
    def url(self) -> str:
        return f"https://pubchem.ncbi.nlm.nih.gov/compound/{self.cid}"


class PubChemAdapter(BaseAdapter):
    def __init__(self) -> None:
        super().__init__(
            source_name="pubchem",
            base_url=PUBCHEM_URL,
            default_ttl=get_settings().cache_ttl_entity,
        )

    async def search_by_name(self, name: str, limit: int = 5) -> list[int]:
        """Resolve a compound name to CIDs, most relevant first.

        Returns a list because a name is often ambiguous: "glucose" matches
        several entries. Presenting the first one as *the* answer would be a
        quiet guess, so the caller is given the choice.
        """
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("A compound name is required.")

        try:
            result = await self.fetch(
                f"/compound/name/{_quote(cleaned)}/cids/JSON"
            )
        except UpstreamDataError as exc:
            if exc.detail.get("status") == 404:
                raise NotFoundError(
                    f"PubChem has no compound named '{cleaned}'.",
                    {"source": "pubchem", "query": cleaned},
                ) from exc
            raise

        cids = (result.json().get("IdentifierList") or {}).get("CID") or []
        return [int(c) for c in cids[:limit]]

    async def search_by_smiles(self, smiles: str) -> list[int]:
        """Find the CID for an exact structure given as SMILES.

        Used when a user pastes a structure rather than a name. A SMILES that
        no PubChem entry matches is not an error -- RDKit can still analyse
        it -- so this returns an empty list rather than raising.
        """
        cleaned = smiles.strip()
        if not cleaned:
            raise ValueError("A SMILES string is required.")
        try:
            result = await self.fetch(
                f"/compound/smiles/{_quote(cleaned)}/cids/JSON"
            )
        except (UpstreamDataError, NotFoundError):
            return []
        cids = (result.json().get("IdentifierList") or {}).get("CID") or []
        return [int(c) for c in cids if c]

    async def get_compound(self, cid: int) -> PubChemCompound:
        """Retrieve one compound's identity and PubChem's own properties."""
        if cid <= 0:
            raise ValueError(f"Not a PubChem CID: {cid}. CIDs are positive integers.")

        props = ",".join(REQUESTED_PROPERTIES)
        try:
            result = await self.fetch(f"/compound/cid/{cid}/property/{props}/JSON")
        except UpstreamDataError as exc:
            if exc.detail.get("status") in (400, 404):
                raise NotFoundError(
                    f"PubChem has no compound with CID {cid}.",
                    {"source": "pubchem", "cid": cid},
                ) from exc
            raise

        table = (result.json().get("PropertyTable") or {}).get("Properties") or []
        if not table:
            raise UpstreamDataError(
                f"PubChem returned no properties for CID {cid}.",
                {"source": "pubchem", "cid": cid},
            )

        row = table[0]

        # Take the first SMILES field present, preferring stereochemistry-aware
        # forms. Which key is used depends on the service version.
        smiles = next((row[k] for k in _SMILES_KEYS if row.get(k)), None)

        return PubChemCompound(
            cid=int(row.get("CID", cid)),
            name=row.get("Title"),
            smiles=smiles,
            molecular_formula=row.get("MolecularFormula"),
            inchikey=row.get("InChIKey"),
            iupac_name=row.get("IUPACName"),
            properties={
                k: v
                for k, v in row.items()
                if k not in {"CID", "Title", *_SMILES_KEYS}
            },
        )

def _quote(value: str) -> str:
    """Percent-encode a path segment.

    SMILES strings contain characters that are structurally meaningful in a
    URL -- `#` for a triple bond above all, which would otherwise truncate
    the path at the fragment marker and silently query the wrong molecule.
    """
    from urllib.parse import quote

    return quote(value, safe="")
