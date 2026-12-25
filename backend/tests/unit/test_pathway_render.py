"""Tests for the KGML parser.

Pure parsing, no network. The fixture reproduces KGML's real structure,
including the parts that are easy to get wrong: entries standing for several
genes at once, group entries with no graphics, relations pointing at entries
that were not drawn, and inhibition subtypes.

The governing rule under test: the parser invents nothing. If KGML does not
assert a node or an edge, none appears in the render model.
"""

import pytest

from app.errors import UpstreamDataError
from app.services.pathway_render import highlight_genes, parse_kgml

KGML = """<?xml version="1.0"?>
<pathway name="path:hsa04110" org="hsa" number="04110" title="Cell cycle"
         image="https://www.kegg.jp/kegg/pathway/hsa/hsa04110.png"
         link="https://www.kegg.jp/pathway/hsa04110">
  <entry id="1" name="hsa:7157" type="gene" link="https://www.kegg.jp/dbget-bin/www_bget?hsa:7157">
    <graphics name="TP53, BCC7, P53" fgcolor="#000000" bgcolor="#BFFFBF"
              type="rectangle" x="590" y="337" width="46" height="17"/>
  </entry>
  <entry id="2" name="hsa:1017 hsa:1019 hsa:1021" type="gene">
    <graphics name="CDK2, CDKN2, p33..." type="rectangle"
              x="457" y="562" width="46" height="17"/>
  </entry>
  <entry id="3" name="path:hsa04115" type="map">
    <graphics name="p53 signaling pathway" type="roundrectangle"
              x="200" y="100" width="92" height="25"/>
  </entry>
  <entry id="4" name="cpd:C00575" type="compound">
    <graphics name="C00575" type="circle" x="300" y="200" width="8" height="8"/>
  </entry>
  <entry id="5" name="undefined" type="group">
    <graphics type="rectangle" x="500" y="400" width="92" height="34"/>
    <component id="1"/>
    <component id="2"/>
  </entry>
  <entry id="7" name="undefined" type="group">
    <graphics type="rectangle" x="520" y="430" width="92" height="34"/>
  </entry>
  <entry id="6" name="hsa:999" type="gene">
    <graphics name="NOCOORDS" type="rectangle" width="46" height="17"/>
  </entry>
  <relation entry1="1" entry2="2" type="PPrel">
    <subtype name="inhibition" value="--|"/>
    <subtype name="phosphorylation" value="+p"/>
  </relation>
  <relation entry1="2" entry2="3" type="GErel">
    <subtype name="expression" value="--&gt;"/>
  </relation>
  <relation entry1="1" entry2="99" type="PPrel">
    <subtype name="activation" value="--&gt;"/>
  </relation>
</pathway>
"""


def test_pathway_metadata():
    m = parse_kgml(KGML)
    assert m.pathway_id == "hsa04110"  # the "path:" prefix is stripped
    assert m.title == "Cell cycle"
    assert m.organism == "hsa"
    assert m.kegg_url == "https://www.kegg.jp/pathway/hsa04110"


def test_entries_with_coordinates_become_nodes():
    m = parse_kgml(KGML)
    ids = {n.entry_id for n in m.nodes}
    assert ids == {"1", "2", "3", "4", "5", "7"}


def test_complex_is_labelled_from_its_members():
    """A KGML group is a protein complex, and KEGG gives it no name of its own
    — only <component> references.

    Regression test: these first rendered as boxes labelled "?", which tells
    the reader nothing and looks like a bug. Caught by looking at a real
    rendered map, where 17 of 134 boxes were unlabelled.
    """
    m = parse_kgml(KGML)
    group = next(n for n in m.nodes if n.entry_id == "5")
    assert group.label == "TP53+CDK2"


def test_complex_inherits_its_members_gene_ids():
    """So clicking a complex offers every protein in it, rather than nothing."""
    m = parse_kgml(KGML)
    group = next(n for n in m.nodes if n.entry_id == "5")
    assert group.kegg_ids == ["hsa:7157", "hsa:1017", "hsa:1019", "hsa:1021"]


def test_complex_with_no_members_falls_back_to_a_readable_label():
    m = parse_kgml(KGML)
    group = next(n for n in m.nodes if n.entry_id == "7")
    assert group.label == "complex"


def test_no_node_is_left_unlabelled():
    """The property the regression test above protects, stated directly."""
    m = parse_kgml(KGML)
    assert all(n.label and n.label != "?" for n in m.nodes)


def test_entry_without_coordinates_is_skipped():
    """A box with no position cannot be placed. Dropping it is correct;
    guessing a position would put a gene somewhere KEGG never put it."""
    m = parse_kgml(KGML)
    assert "6" not in {n.entry_id for n in m.nodes}


def test_one_box_can_stand_for_several_genes():
    """KEGG draws paralogues sharing a role as a single box, so an entry's
    name holds several identifiers."""
    m = parse_kgml(KGML)
    node = next(n for n in m.nodes if n.entry_id == "2")
    assert node.kegg_ids == ["hsa:1017", "hsa:1019", "hsa:1021"]


def test_label_is_the_first_name_not_the_whole_list():
    m = parse_kgml(KGML)
    assert next(n for n in m.nodes if n.entry_id == "1").label == "TP53"
    assert next(n for n in m.nodes if n.entry_id == "2").label == "CDK2"


def test_geometry_is_preserved_exactly():
    m = parse_kgml(KGML)
    node = next(n for n in m.nodes if n.entry_id == "1")
    assert (node.x, node.y, node.width, node.height) == (590.0, 337.0, 46.0, 17.0)
    assert node.shape == "rectangle"


def test_shapes_are_carried_through():
    m = parse_kgml(KGML)
    assert next(n for n in m.nodes if n.entry_id == "3").shape == "roundrectangle"
    assert next(n for n in m.nodes if n.entry_id == "4").shape == "circle"


def test_relations_become_edges_with_readable_labels():
    m = parse_kgml(KGML)
    edge = next(e for e in m.edges if e.source_entry_id == "1")
    assert edge.target_entry_id == "2"
    assert edge.relation_type == "PPrel"
    assert edge.relation_label == "protein-protein interaction"
    assert set(edge.subtypes) == {"inhibition", "phosphorylation"}


def test_edges_to_undrawn_entries_are_dropped():
    """Entry 99 does not exist, so an arrow to it would point into empty
    space."""
    m = parse_kgml(KGML)
    assert all(e.target_entry_id != "99" for e in m.edges)
    assert len(m.edges) == 2


def test_canvas_is_sized_from_the_content():
    m = parse_kgml(KGML)
    # Widest node is entry 1 at x=590 with width 46, so 613 + 40 margin.
    assert m.width == pytest.approx(590 + 23 + 40)
    assert m.height == pytest.approx(562 + 8.5 + 40)


def test_a_complex_with_three_or_more_members_summarises_the_rest():
    xml = KGML.replace('<component id="2"/>', '<component id="2"/><component id="4"/>')
    m = parse_kgml(xml)
    group = next(n for n in m.nodes if n.entry_id == "5")
    assert group.label == "TP53+CDK2+1"


# --------------------------------------------------------------------------
# Highlighting
# --------------------------------------------------------------------------


def test_highlighting_matches_on_exact_kegg_ids():
    m = highlight_genes(parse_kgml(KGML), {"hsa:7157"})
    tp53 = next(n for n in m.nodes if n.entry_id == "1")
    cdk2 = next(n for n in m.nodes if n.entry_id == "2")

    assert tp53.highlighted is True
    assert tp53.matched_gene_ids == ["hsa:7157"]
    assert cdk2.highlighted is False

    # The complex containing TP53 highlights too, which is correct: the gene
    # really is part of that complex, and KEGG draws it in both places.
    group = next(n for n in m.nodes if n.entry_id == "5")
    assert group.highlighted is True
    assert m.highlighted_count == 2


def test_a_multi_gene_box_highlights_if_any_member_matches():
    m = highlight_genes(parse_kgml(KGML), {"hsa:1019"})
    node = next(n for n in m.nodes if n.entry_id == "2")
    assert node.highlighted is True
    assert node.matched_gene_ids == ["hsa:1019"]


def test_no_matches_highlights_nothing():
    m = highlight_genes(parse_kgml(KGML), {"hsa:00000"})
    assert m.highlighted_count == 0


# --------------------------------------------------------------------------
# Failure modes
# --------------------------------------------------------------------------


def test_malformed_xml_raises():
    with pytest.raises(UpstreamDataError, match="could not be parsed"):
        parse_kgml("<pathway><entry>")


def test_wrong_document_type_raises():
    with pytest.raises(UpstreamDataError, match="not a KGML pathway"):
        parse_kgml("<html><body>404</body></html>")


def test_pathway_with_no_drawable_entries_raises():
    """An empty diagram would misrepresent the biology, so it is an error
    rather than a blank canvas."""
    empty = '<pathway name="path:hsa99999" org="hsa" title="Empty"></pathway>'
    with pytest.raises(UpstreamDataError, match="no drawable entries"):
        parse_kgml(empty)
