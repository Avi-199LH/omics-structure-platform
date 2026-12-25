"""Module E: ligand analysis.

THE BIOLOGY, BRIEFLY
--------------------
A ligand is a small molecule that binds a protein. Most drugs are ligands.
Before anyone asks whether a particular molecule might bind a particular
protein, there are cheap questions worth asking first, and they are all
properties of the molecule alone:

- **Molecular weight.** Large molecules struggle to cross membranes.
- **LogP.** How the molecule partitions between oil and water. Too low and it
  will not cross a membrane; too high and it will not dissolve in blood.
- **Hydrogen-bond donors and acceptors.** These make the specific contacts
  that hold a ligand in a binding site, but each one also costs energy to
  strip of water first.
- **Rotatable bonds.** A floppy molecule pays an entropy penalty on binding.
- **Topological polar surface area (TPSA).** Correlates with the ability to
  cross the gut wall and the blood-brain barrier.

Lipinski's "rule of five" bundles the first three into a rough filter for oral
drug-likeness. It is a **heuristic about historical oral drugs, not a law of
chemistry** -- plenty of real drugs break it, and this module says so rather
than presenting a pass as a verdict.

WHY WE COMPUTE RATHER THAN RETRIEVE
-----------------------------------
PubChem publishes its own values for most of these. We keep them, but the
numbers this platform *reports* are computed here with RDKit, because a
descriptor without the software version that produced it is not reproducible,
and we can state RDKit's version.

Keeping both is also a free correctness check. If our molecular weight and
PubChem's disagree by more than rounding, something has parsed the structure
wrong, and the interface says so rather than quietly picking one.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from app.adapters.pubchem import PubChemAdapter, PubChemCompound
from app.errors import (
    DependencyMissingError,
    InvalidInputError,
    NotFoundError,
    UpstreamDataError,
    UpstreamUnavailableError,
)

logger = logging.getLogger(__name__)

# Lipinski's thresholds. Named rather than inlined so the report can state
# exactly what was applied.
LIPINSKI_MAX_MOLECULAR_WEIGHT = 500.0
LIPINSKI_MAX_LOGP = 5.0
LIPINSKI_MAX_HBD = 5
LIPINSKI_MAX_HBA = 10

# How far our molecular weight may differ from PubChem's before we flag it.
# Generous, because the two can legitimately differ over isotope averaging
# and salt forms; this is meant to catch a parsing error, not rounding.
MASS_DISAGREEMENT_TOLERANCE = 1.0


def rdkit_available() -> bool:
    try:
        import rdkit  # noqa: F401
    except ImportError:
        return False
    return True


def rdkit_version() -> str | None:
    try:
        import rdkit
    except ImportError:
        return None
    return rdkit.__version__


@dataclass
class Descriptors:
    """Descriptors computed locally by RDKit, with the version that did it."""

    molecular_weight: float
    exact_mass: float
    logp: float
    hbd: int
    hba: int
    rotatable_bonds: int
    tpsa: float
    heavy_atoms: int
    rings: int
    aromatic_rings: int
    formal_charge: int
    canonical_smiles: str
    molecular_formula: str
    computed_with: str

    @property
    def lipinski_violations(self) -> list[str]:
        """Which of Lipinski's four thresholds this molecule exceeds."""
        violations = []
        if self.molecular_weight > LIPINSKI_MAX_MOLECULAR_WEIGHT:
            violations.append(
                f"Molecular weight {self.molecular_weight:.1f} exceeds "
                f"{LIPINSKI_MAX_MOLECULAR_WEIGHT:.0f}"
            )
        if self.logp > LIPINSKI_MAX_LOGP:
            violations.append(f"LogP {self.logp:.2f} exceeds {LIPINSKI_MAX_LOGP:.0f}")
        if self.hbd > LIPINSKI_MAX_HBD:
            violations.append(
                f"{self.hbd} hydrogen-bond donors exceeds {LIPINSKI_MAX_HBD}"
            )
        if self.hba > LIPINSKI_MAX_HBA:
            violations.append(
                f"{self.hba} hydrogen-bond acceptors exceeds {LIPINSKI_MAX_HBA}"
            )
        return violations


@dataclass
class LigandReport:
    query: str
    descriptors: Descriptors
    svg_2d: str
    compound: PubChemCompound | None = None
    alternatives: list[int] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def source_of_structure(self) -> str:
        return "PubChem" if self.compound else "the SMILES you supplied"


def compute_descriptors(smiles: str) -> Descriptors:
    """Compute molecular descriptors from a SMILES string using RDKit.

    Raises InvalidInputError on a structure RDKit cannot parse, rather than
    returning zeros. A molecule that will not parse has no descriptors, and
    reporting zeros would be fabricating data.
    """
    if not rdkit_available():
        raise DependencyMissingError(
            "RDKit is not installed, so molecular descriptors cannot be "
            "computed. Install it with: pip install rdkit",
            {"dependency": "rdkit"},
        )

    from rdkit import Chem, RDLogger
    from rdkit.Chem import Crippen, Descriptors as D, rdMolDescriptors

    # RDKit logs parse failures to stderr; we surface them as errors instead.
    RDLogger.DisableLog("rdApp.error")

    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise InvalidInputError(
            f"RDKit could not parse this structure: {smiles!r}. "
            "Check the SMILES string, or search by compound name instead.",
            {"smiles": smiles},
        )

    # An empty string parses successfully as a molecule with no atoms, and
    # every descriptor of it is zero. Returning that would be reporting
    # fabricated numbers for a molecule that does not exist, so it is caught
    # here rather than allowed through as a valid result.
    if mol.GetNumAtoms() == 0:
        raise InvalidInputError(
            f"This structure contains no atoms: {smiles!r}.",
            {"smiles": smiles},
        )

    return Descriptors(
        molecular_weight=round(D.MolWt(mol), 3),
        exact_mass=round(D.ExactMolWt(mol), 4),
        logp=round(Crippen.MolLogP(mol), 3),
        hbd=rdMolDescriptors.CalcNumHBD(mol),
        hba=rdMolDescriptors.CalcNumHBA(mol),
        rotatable_bonds=rdMolDescriptors.CalcNumRotatableBonds(mol),
        tpsa=round(rdMolDescriptors.CalcTPSA(mol), 2),
        heavy_atoms=mol.GetNumHeavyAtoms(),
        rings=rdMolDescriptors.CalcNumRings(mol),
        aromatic_rings=rdMolDescriptors.CalcNumAromaticRings(mol),
        formal_charge=Chem.GetFormalCharge(mol),
        canonical_smiles=Chem.MolToSmiles(mol),
        molecular_formula=rdMolDescriptors.CalcMolFormula(mol),
        computed_with=f"RDKit {rdkit_version()}",
    )


def render_2d_svg(smiles: str, width: int = 420, height: int = 320) -> str:
    """Draw the molecule as an SVG.

    Rendered here rather than fetched from PubChem for two reasons: it works
    for a structure the user typed that PubChem has never seen, and SVG stays
    sharp at any zoom, which a bitmap does not.
    """
    if not rdkit_available():
        raise DependencyMissingError(
            "RDKit is not installed, so 2D structures cannot be drawn.",
            {"dependency": "rdkit"},
        )

    from rdkit import Chem
    from rdkit.Chem import rdDepictor
    from rdkit.Chem.Draw import rdMolDraw2D

    mol = Chem.MolFromSmiles(smiles)
    if mol is None or mol.GetNumAtoms() == 0:
        raise InvalidInputError(
            f"RDKit could not draw this structure: {smiles!r}.", {"smiles": smiles}
        )

    rdDepictor.Compute2DCoords(mol)
    drawer = rdMolDraw2D.MolDraw2DSVG(width, height)
    drawer.drawOptions().addStereoAnnotation = True
    drawer.DrawMolecule(mol)
    drawer.FinishDrawing()
    return drawer.GetDrawingText()


class LigandService:
    def __init__(self, pubchem: PubChemAdapter | None = None) -> None:
        self.pubchem = pubchem or PubChemAdapter()

    async def analyse(self, query: str) -> LigandReport:
        """Analyse a ligand given a name, a PubChem CID or a SMILES string.

        The input type is inferred, because asking a user to classify their
        own input is a question the software can answer itself.
        """
        cleaned = query.strip()
        if not cleaned:
            raise InvalidInputError("Enter a compound name, a PubChem CID or a SMILES string.")

        notes: list[str] = []
        compound: PubChemCompound | None = None
        alternatives: list[int] = []

        if cleaned.isdigit():
            compound = await self.pubchem.get_compound(int(cleaned))
        elif _looks_like_smiles(cleaned):
            # Analyse the structure the user gave regardless of whether
            # PubChem knows it, then try to identify it as a courtesy.
            try:
                cids = await self.pubchem.search_by_smiles(cleaned)
                if cids:
                    compound = await self.pubchem.get_compound(cids[0])
                else:
                    notes.append(
                        "PubChem has no entry matching this exact structure. The "
                        "descriptors below are computed from the structure you "
                        "supplied."
                    )
            except Exception as exc:  # the structure is still analysable
                # The exception type is logged, not shown: a class name
                # means nothing to the person reading the page.
                logger.warning(
                    "pubchem lookup failed for a supplied structure",
                    extra={"ctx_error": exc.__class__.__name__},
                )
                notes.append(
                    "PubChem could not be reached, so this compound has not "
                    "been identified by name. The descriptors below are "
                    "computed from the structure you supplied and are "
                    "unaffected."
                )
        else:
            lookup_failed: Exception | None = None
            try:
                cids = await self.pubchem.search_by_name(cleaned)
            except NotFoundError:
                cids = []
            except (UpstreamUnavailableError, UpstreamDataError) as exc:
                # PubChem being down must not make a perfectly good structure
                # unanalysable. Remember the failure and fall through to the
                # local path; if that does not apply either, re-raise it,
                # because "the service is down" and "no such compound" are
                # different facts and the user needs the right one.
                cids = []
                lookup_failed = exc

            if not cids:
                # The detector is conservative, so a short SMILES with no
                # distinctive punctuation -- "CCO" for ethanol -- reaches this
                # branch as if it were a name. Rather than fail, try parsing
                # it as a structure before giving up.
                if rdkit_available() and _parses_as_molecule(cleaned):
                    notes.append(
                        "This was read as a SMILES structure"
                        + (
                            ", because PubChem could not be reached to look it "
                            "up as a name."
                            if lookup_failed
                            else ", because PubChem knows no compound by that "
                            "name but it is a valid structure."
                        )
                    )
                    descriptors = compute_descriptors(cleaned)
                    return LigandReport(
                        query=cleaned,
                        descriptors=descriptors,
                        svg_2d=render_2d_svg(cleaned),
                        notes=notes,
                    )
                if lookup_failed is not None:
                    raise lookup_failed
                raise NotFoundError(
                    f"PubChem has no compound named '{cleaned}'.",
                    {"query": cleaned},
                )
            compound = await self.pubchem.get_compound(cids[0])
            alternatives = cids[1:]
            if alternatives:
                notes.append(
                    f"'{cleaned}' matches {len(cids)} PubChem entries. CID "
                    f"{cids[0]} is shown; the others are listed so you can "
                    "check that this is the molecule you meant."
                )

        smiles = compound.smiles if compound else cleaned
        if not smiles:
            raise NotFoundError(
                "PubChem returned no structure for this compound, so its "
                "descriptors cannot be computed.",
                {"query": cleaned},
            )

        descriptors = compute_descriptors(smiles)
        svg = render_2d_svg(smiles)

        if compound:
            notes.extend(_cross_check(descriptors, compound))

        logger.info(
            "ligand analysed",
            extra={
                "ctx_query": cleaned,
                "ctx_cid": compound.cid if compound else None,
                "ctx_mw": descriptors.molecular_weight,
            },
        )

        return LigandReport(
            query=cleaned,
            descriptors=descriptors,
            svg_2d=svg,
            compound=compound,
            alternatives=alternatives,
            notes=notes,
        )


def _cross_check(descriptors: Descriptors, compound: PubChemCompound) -> list[str]:
    """Compare our numbers against PubChem's and report any disagreement.

    This is the point of keeping both. A silent disagreement between two
    computations of the same quantity is how wrong numbers reach a report.
    """
    notes: list[str] = []

    their_mass = _as_float(compound.properties.get("MolecularWeight"))
    if their_mass is not None:
        difference = abs(their_mass - descriptors.molecular_weight)
        if difference > MASS_DISAGREEMENT_TOLERANCE:
            notes.append(
                f"Molecular weight disagreement: RDKit computes "
                f"{descriptors.molecular_weight:.2f} from the structure, PubChem "
                f"reports {their_mass:.2f}. This usually means the two are "
                "describing different forms of the compound, such as a salt "
                "versus the free base. Check which you intend before using "
                "these numbers."
            )

    their_formula = compound.molecular_formula
    if their_formula and their_formula != descriptors.molecular_formula:
        notes.append(
            f"Molecular formula disagreement: RDKit derives "
            f"{descriptors.molecular_formula}, PubChem reports {their_formula}."
        )

    return notes


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _looks_like_smiles(value: str) -> bool:
    """Decide whether a string is a structure rather than a name.

    Deliberately conservative. A false positive sends a real compound name to
    the structure parser and produces a confusing error; a false negative just
    means one wasted lookup that falls through to a clear "not found".

    Characters like `=`, `#`, `(` and digits-next-to-letters do not occur in
    ordinary compound names but are the substance of SMILES.
    """
    if not value or " " in value.strip():
        return False
    if any(ch in value for ch in "=#@[]()/\\+"):
        return True
    # Lower-case aromatic atoms next to ring-closure digits, e.g. c1ccccc1.
    return any(
        value[i].islower() and value[i + 1].isdigit() for i in range(len(value) - 1)
    ) and value[0].isalpha()


def _parses_as_molecule(value: str) -> bool:
    """Whether RDKit can read this string as a structure, quietly."""
    from rdkit import Chem, RDLogger

    RDLogger.DisableLog("rdApp.error")
    return Chem.MolFromSmiles(value) is not None
