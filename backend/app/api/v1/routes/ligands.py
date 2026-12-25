"""Module E routes: ligand search and molecular descriptors."""

from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.services.ligand_service import (
    LIPINSKI_MAX_HBA,
    LIPINSKI_MAX_HBD,
    LIPINSKI_MAX_LOGP,
    LIPINSKI_MAX_MOLECULAR_WEIGHT,
    LigandService,
)

router = APIRouter(tags=["ligands"])


class DescriptorsOut(BaseModel):
    molecular_weight: float = Field(..., description="Average molecular mass, g/mol.")
    exact_mass: float
    logp: float = Field(
        ...,
        description=(
            "Crippen LogP: predicted octanol/water partition. A computed "
            "estimate, not a measured value."
        ),
    )
    hbd: int = Field(..., description="Hydrogen-bond donors.")
    hba: int = Field(..., description="Hydrogen-bond acceptors.")
    rotatable_bonds: int
    tpsa: float = Field(..., description="Topological polar surface area, Å².")
    heavy_atoms: int
    rings: int
    aromatic_rings: int
    formal_charge: int
    canonical_smiles: str
    molecular_formula: str
    computed_with: str = Field(
        ...,
        description=(
            "The software and version that computed these. Recorded because a "
            "descriptor without it is not reproducible."
        ),
    )
    lipinski_violations: list[str] = Field(
        ...,
        description=(
            "Which of Lipinski's four thresholds this molecule exceeds. A "
            "heuristic about historical oral drugs, not a law of chemistry: "
            "many approved drugs violate it."
        ),
    )


class PubChemOut(BaseModel):
    cid: int
    name: str | None
    iupac_name: str | None
    inchikey: str | None
    molecular_formula: str | None
    url: str
    properties: dict = Field(
        ...,
        description=(
            "PubChem's own computed properties, kept verbatim and separate "
            "from ours so the two can be compared rather than conflated."
        ),
    )


class LigandOut(BaseModel):
    query: str
    structure_source: str = Field(
        ..., description="Where the analysed structure came from."
    )
    descriptors: DescriptorsOut
    svg_2d: str = Field(..., description="2D depiction, drawn locally by RDKit.")
    pubchem: PubChemOut | None
    alternative_cids: list[int] = Field(
        ...,
        description=(
            "Other PubChem entries matching the same name. Listed rather than "
            "silently discarded, because a name is often ambiguous."
        ),
    )
    notes: list[str] = Field(
        ...,
        description=(
            "Anything the user should know, including any disagreement "
            "between our descriptors and PubChem's."
        ),
    )
    lipinski_thresholds: dict = Field(
        ..., description="The thresholds applied, so the result is checkable."
    )


@router.get(
    "/ligands/analyse",
    response_model=LigandOut,
    summary="Analyse a ligand by name, PubChem CID or SMILES",
)
async def analyse_ligand(
    query: str = Query(
        ...,
        min_length=1,
        max_length=500,
        description="A compound name ('aspirin'), a PubChem CID ('2244') or a SMILES string.",
    ),
) -> LigandOut:
    """Identify a small molecule and compute its molecular descriptors.

    Descriptors are computed locally with RDKit rather than taken from
    PubChem, so the software version behind every number is known. PubChem's
    own values are returned alongside, and any disagreement between the two
    appears in `notes`.
    """
    report = await LigandService().analyse(query)
    d = report.descriptors

    return LigandOut(
        query=report.query,
        structure_source=report.source_of_structure,
        descriptors=DescriptorsOut(
            molecular_weight=d.molecular_weight,
            exact_mass=d.exact_mass,
            logp=d.logp,
            hbd=d.hbd,
            hba=d.hba,
            rotatable_bonds=d.rotatable_bonds,
            tpsa=d.tpsa,
            heavy_atoms=d.heavy_atoms,
            rings=d.rings,
            aromatic_rings=d.aromatic_rings,
            formal_charge=d.formal_charge,
            canonical_smiles=d.canonical_smiles,
            molecular_formula=d.molecular_formula,
            computed_with=d.computed_with,
            lipinski_violations=d.lipinski_violations,
        ),
        svg_2d=report.svg_2d,
        pubchem=(
            PubChemOut(
                cid=report.compound.cid,
                name=report.compound.name,
                iupac_name=report.compound.iupac_name,
                inchikey=report.compound.inchikey,
                molecular_formula=report.compound.molecular_formula,
                url=report.compound.url,
                properties=report.compound.properties,
            )
            if report.compound
            else None
        ),
        alternative_cids=report.alternatives,
        notes=report.notes,
        lipinski_thresholds={
            "max_molecular_weight": LIPINSKI_MAX_MOLECULAR_WEIGHT,
            "max_logp": LIPINSKI_MAX_LOGP,
            "max_hbd": LIPINSKI_MAX_HBD,
            "max_hba": LIPINSKI_MAX_HBA,
        },
    )
