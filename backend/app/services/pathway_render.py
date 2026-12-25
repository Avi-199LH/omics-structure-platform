"""Module C: turning KEGG's KGML into a render model.

WHAT KGML IS
------------
KEGG publishes each pathway map twice: as a picture, and as KGML — an XML
description of the same diagram. KGML gives every box its coordinates, its
size, its shape and the database identifiers it stands for, plus the arrows
between boxes and what each arrow means (activation, inhibition, binding).

    <entry id="25" name="hsa:1017 hsa:1019" type="gene">
      <graphics name="CDK2, CDKN2..." type="rectangle" x="403" y="403"
                width="46" height="17" bgcolor="#BFFFBF"/>
    </entry>
    <relation entry1="25" entry2="31" type="PPrel">
      <subtype name="inhibition" value="--|"/>
    </relation>

WHY WE PARSE IT RATHER THAN SHOWING KEGG'S PICTURE
--------------------------------------------------
Two reasons, and they point the same way.

**Licensing.** KEGG's pathway map images are copyrighted and redistribution is
restricted (https://www.kegg.jp/kegg/legal.html). Serving their PNG from our
own application would be republishing their artwork. Rendering our own diagram
from the coordinates is a different act, and the safe one.

**It is also simply better.** A picture is flat. From KGML we can highlight the
user's own genes, colour by enrichment, make every box clickable and carry the
researcher through to the protein module — which is the whole point of the
platform. We link out to KEGG for the official rendering.

WHAT THIS MODULE DOES NOT DO
----------------------------
It invents nothing. Every node, every edge and every relationship type comes
from KEGG's own XML. If KGML does not assert a relationship, this module does
not draw one.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from xml.etree import ElementTree

from app.errors import UpstreamDataError

logger = logging.getLogger(__name__)

# KGML entry types we render. "group" entries are complexes: boxes containing
# other entries. "map" entries are links to other pathways.
RENDERABLE_TYPES = {"gene", "compound", "map", "ortholog", "group", "enzyme"}

# KEGG's relation types, spelled out. Shown in the UI so a reader does not have
# to know KEGG's abbreviations.
RELATION_TYPE_LABELS = {
    "ECrel": "enzyme-enzyme relation",
    "PPrel": "protein-protein interaction",
    "GErel": "gene expression interaction",
    "PCrel": "protein-compound interaction",
    "maplink": "link to another pathway",
}


@dataclass
class PathwayNode:
    """One box on the map."""

    entry_id: str
    entry_type: str
    kegg_ids: list[str]
    label: str
    x: float
    y: float
    width: float
    height: float
    shape: str
    link: str | None = None

    # For "group" entries (protein complexes), the entry IDs of the members.
    # KEGG gives a group no name of its own, so its label is built from these.
    component_entry_ids: list[str] = field(default_factory=list)

    # Set by the caller when the user's own genes are overlaid.
    highlighted: bool = False
    matched_gene_ids: list[str] = field(default_factory=list)

    @property
    def is_gene(self) -> bool:
        return self.entry_type in {"gene", "ortholog", "enzyme"}


@dataclass
class PathwayEdge:
    """One arrow. Direction and meaning are KEGG's, not ours."""

    source_entry_id: str
    target_entry_id: str
    relation_type: str
    relation_label: str
    subtypes: list[str]


@dataclass
class PathwayMap:
    pathway_id: str
    title: str
    organism: str
    kegg_url: str
    nodes: list[PathwayNode]
    edges: list[PathwayEdge]
    width: float
    height: float

    @property
    def highlighted_count(self) -> int:
        return sum(1 for n in self.nodes if n.highlighted)


def parse_kgml(xml_text: str) -> PathwayMap:
    """Parse KGML into a render model.

    Raises UpstreamDataError rather than returning a half-built map: an
    incomplete pathway diagram would misrepresent the biology, which is worse
    than showing an error.
    """
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError as exc:
        raise UpstreamDataError(
            "KEGG returned a pathway description that could not be parsed as XML.",
            {"source": "kegg", "error": str(exc)},
        ) from exc

    if root.tag != "pathway":
        raise UpstreamDataError(
            "The document returned by KEGG is not a KGML pathway.",
            {"source": "kegg", "root_tag": root.tag},
        )

    pathway_id = (root.get("name") or "").removeprefix("path:")
    title = root.get("title") or pathway_id
    organism = root.get("org") or ""

    nodes: list[PathwayNode] = []
    for entry in root.findall("entry"):
        node = _parse_entry(entry)
        if node is not None:
            nodes.append(node)

    if not nodes:
        raise UpstreamDataError(
            f"KEGG's description of {pathway_id} contains no drawable entries, "
            "so the map cannot be rendered.",
            {"source": "kegg", "pathway_id": pathway_id},
        )

    _label_groups(nodes)

    known_ids = {n.entry_id for n in nodes}
    edges = [
        edge
        for relation in root.findall("relation")
        if (edge := _parse_relation(relation, known_ids)) is not None
    ]

    # The canvas is sized from the content, with a margin, rather than from
    # KEGG's declared image size — which is often absent and sometimes wrong.
    max_x = max((n.x + n.width / 2) for n in nodes) + 40
    max_y = max((n.y + n.height / 2) for n in nodes) + 40

    logger.info(
        "KGML parsed",
        extra={
            "ctx_pathway_id": pathway_id,
            "ctx_nodes": len(nodes),
            "ctx_edges": len(edges),
        },
    )

    return PathwayMap(
        pathway_id=pathway_id,
        title=title,
        organism=organism,
        kegg_url=f"https://www.kegg.jp/pathway/{pathway_id}",
        nodes=nodes,
        edges=edges,
        width=max_x,
        height=max_y,
    )


def _label_groups(nodes: list[PathwayNode]) -> None:
    """Give protein complexes a readable label.

    A KGML "group" entry is a complex — CDK2 bound to cyclin E, say. KEGG gives
    the group itself no name, only a list of <component> references to the
    entries it contains. Left alone these render as an unlabelled box, which
    tells the reader nothing and looks like a bug.

    So the label is composed from the members: "CDK2+CCNE1". The members are
    also drawn in their own right, inside the group's box, which is how KEGG's
    own maps show complexes.
    """
    by_id = {n.entry_id: n for n in nodes}

    for node in nodes:
        if node.entry_type != "group":
            continue

        # A group with no components, or whose components were not drawn, still
        # needs a label — otherwise it renders as an empty box. The `continue`
        # that used to guard this left exactly that case unlabelled.
        member_labels = [
            label
            for cid in node.component_entry_ids
            if (member := by_id.get(cid)) and (label := member.label)
        ]
        if member_labels:
            node.label = "+".join(member_labels[:2])
            if len(member_labels) > 2:
                node.label += f"+{len(member_labels) - 2}"
            # The group inherits its members' gene IDs, so clicking a complex
            # offers every protein in it rather than nothing.
            node.kegg_ids = [
                gid
                for cid in node.component_entry_ids
                if (member := by_id.get(cid))
                for gid in member.kegg_ids
            ]
        else:
            node.label = "complex"


def _parse_entry(entry: ElementTree.Element) -> PathwayNode | None:
    entry_type = entry.get("type") or ""
    if entry_type not in RENDERABLE_TYPES:
        return None

    graphics = entry.find("graphics")
    if graphics is None:
        # No coordinates means nothing to draw. Common for "group" entries,
        # whose members are drawn individually anyway.
        return None

    try:
        x = float(graphics.get("x", "nan"))
        y = float(graphics.get("y", "nan"))
        width = float(graphics.get("width", "46"))
        height = float(graphics.get("height", "17"))
    except ValueError:
        return None

    if x != x or y != y:  # NaN check: an entry with no position
        return None

    # An entry can stand for several genes at once ("hsa:1017 hsa:1019"),
    # because KEGG draws paralogues sharing a role as one box.
    raw_name = entry.get("name") or ""
    kegg_ids = [part for part in raw_name.split() if part and part != "undefined"]

    # The graphics label is also a comma-separated list, often truncated with
    # "...". The first name is the one that fits in the box.
    graphics_name = graphics.get("name") or ""
    label = graphics_name.split(",")[0].strip() or (kegg_ids[0] if kegg_ids else "")

    components = [
        cid for c in entry.findall("component") if (cid := c.get("id"))
    ]

    return PathwayNode(
        entry_id=entry.get("id") or "",
        entry_type=entry_type,
        kegg_ids=kegg_ids,
        label=label,
        x=x,
        y=y,
        width=width,
        height=height,
        shape=graphics.get("type") or "rectangle",
        link=entry.get("link"),
        component_entry_ids=components,
    )


def _parse_relation(
    relation: ElementTree.Element, known_ids: set[str]
) -> PathwayEdge | None:
    source = relation.get("entry1") or ""
    target = relation.get("entry2") or ""

    # Drop edges pointing at entries we did not draw, rather than rendering an
    # arrow into empty space.
    if source not in known_ids or target not in known_ids:
        return None

    relation_type = relation.get("type") or ""
    subtypes = [
        name for st in relation.findall("subtype") if (name := st.get("name"))
    ]

    return PathwayEdge(
        source_entry_id=source,
        target_entry_id=target,
        relation_type=relation_type,
        relation_label=RELATION_TYPE_LABELS.get(relation_type, relation_type),
        subtypes=subtypes,
    )


def highlight_genes(pathway: PathwayMap, gene_ids: set[str]) -> PathwayMap:
    """Mark the nodes containing the user's genes.

    Matching is on KEGG gene IDs, which are exact. No fuzzy name matching: a
    box is highlighted only when KEGG itself says it represents that gene.

    Mutates and returns the same map, since it is built per request.
    """
    for node in pathway.nodes:
        matched = [gid for gid in node.kegg_ids if gid in gene_ids]
        node.matched_gene_ids = matched
        node.highlighted = bool(matched)
    return pathway
