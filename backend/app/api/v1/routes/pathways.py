"""Module C routes: the interactive pathway explorer."""

from __future__ import annotations

import re

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.adapters.kegg import KeggAdapter
from app.errors import InvalidInputError
from app.services.pathway_render import highlight_genes, parse_kgml

router = APIRouter(tags=["pathways"])


class PathwayNodeOut(BaseModel):
    entry_id: str
    entry_type: str
    kegg_ids: list[str]
    label: str
    x: float
    y: float
    width: float
    height: float
    shape: str
    highlighted: bool
    matched_gene_ids: list[str]


class PathwayEdgeOut(BaseModel):
    source_entry_id: str
    target_entry_id: str
    relation_type: str
    relation_label: str
    subtypes: list[str]


class PathwayMapOut(BaseModel):
    pathway_id: str
    title: str
    organism: str
    kegg_url: str
    width: float
    height: float
    nodes: list[PathwayNodeOut]
    edges: list[PathwayEdgeOut]
    highlighted_count: int
    attribution: str = Field(
        ...,
        description=(
            "Shown with every map. KEGG's own pathway images are copyrighted, "
            "so this diagram is drawn from KGML coordinates rather than served "
            "from KEGG."
        ),
    )


@router.get(
    "/pathways/{pathway_id}/map",
    response_model=PathwayMapOut,
    summary="Get an interactive pathway map, with the user's genes highlighted",
)
async def get_pathway_map(
    pathway_id: str,
    genes: str | None = Query(
        None,
        description=(
            "Comma-separated KEGG gene IDs to highlight, e.g. hsa:7157,hsa:983. "
            "Matching is exact: a box is highlighted only when KEGG says it "
            "represents that gene."
        ),
    ),
) -> PathwayMapOut:
    """Fetch a pathway's KGML and return it as a drawable graph.

    The response carries coordinates, shapes and KEGG's own relation types.
    Nothing about the biology is inferred here — if KGML does not assert a
    relationship, no edge is returned.
    """
    if not re.fullmatch(r"[a-z]{3,4}\d{5}", pathway_id):
        raise InvalidInputError(
            f"Not a KEGG pathway identifier: {pathway_id!r}. Expected something "
            "like hsa04110.",
            {"pathway_id": pathway_id},
        )

    result = await KeggAdapter().get_kgml(pathway_id)
    pathway = parse_kgml(result.text)

    if genes:
        gene_ids = {g.strip().lower() for g in genes.split(",") if g.strip()}
        pathway = highlight_genes(pathway, gene_ids)

    return PathwayMapOut(
        pathway_id=pathway.pathway_id,
        title=pathway.title,
        organism=pathway.organism,
        kegg_url=pathway.kegg_url,
        width=pathway.width,
        height=pathway.height,
        nodes=[PathwayNodeOut(**vars(n)) for n in pathway.nodes],
        edges=[PathwayEdgeOut(**vars(e)) for e in pathway.edges],
        highlighted_count=pathway.highlighted_count,
        attribution=(
            "Pathway layout and relationships from KEGG (kegg.jp). Diagram "
            "rendered from KGML; KEGG's own map images are not reproduced."
        ),
    )
