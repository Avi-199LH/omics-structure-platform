"""Tests for identifier detection and input parsing.

Pure functions only — no network. The resolver tests that need KEGG's index
live in tests/integration/test_mapping_flow.py.

Identifier detection is where a whole analysis can go quietly wrong: a token
classified as the wrong type gets sent to the wrong lookup, fails there, and
produces a confusing "unmapped" for a perfectly valid identifier.
"""

import pytest

from app.services.id_mapping import (
    IdentifierType,
    detect_identifier_type,
    parse_identifier_text,
)

# --------------------------------------------------------------------------
# Type detection
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "token,expected",
    [
        # Gene symbols
        ("TP53", IdentifierType.GENE_SYMBOL),
        ("CDK1", IdentifierType.GENE_SYMBOL),
        ("MARCHF1", IdentifierType.GENE_SYMBOL),
        ("HLA-A", IdentifierType.GENE_SYMBOL),
        ("C1orf43", IdentifierType.GENE_SYMBOL),
        # NCBI / Entrez
        ("7157", IdentifierType.NCBI_GENE_ID),
        ("1", IdentifierType.NCBI_GENE_ID),
        # Ensembl
        ("ENSG00000141510", IdentifierType.ENSEMBL_GENE),
        ("ENSG00000141510.17", IdentifierType.ENSEMBL_GENE),
        ("ENSMUSG00000059552", IdentifierType.ENSEMBL_GENE),
        # KEGG
        ("hsa:7157", IdentifierType.KEGG_GENE),
        ("mmu:22059", IdentifierType.KEGG_GENE),
        ("C00031", IdentifierType.KEGG_COMPOUND),
        # UniProt
        ("P04637", IdentifierType.UNIPROT_ACCESSION),
        ("Q9Y6K9", IdentifierType.UNIPROT_ACCESSION),
        ("A0A022YWF9", IdentifierType.UNIPROT_ACCESSION),
        # Nonsense
        ("", IdentifierType.UNKNOWN),
        ("   ", IdentifierType.UNKNOWN),
        ("!!!", IdentifierType.UNKNOWN),
        ("3.14159", IdentifierType.UNKNOWN),
    ],
)
def test_identifier_type_detection(token, expected):
    assert detect_identifier_type(token) is expected


def test_uniprot_accessions_win_over_gene_symbols():
    """P04637 matches the gene-symbol pattern too, and must not be treated as one.

    No human gene is named P04637, so the accession reading is correct. Getting
    this backwards would send p53's accession to the symbol lookup, where it
    would fail and be reported as an unknown gene.
    """
    assert detect_identifier_type("P04637") is IdentifierType.UNIPROT_ACCESSION


def test_detection_tolerates_surrounding_whitespace():
    assert detect_identifier_type("  TP53  ") is IdentifierType.GENE_SYMBOL
    assert detect_identifier_type("\t7157\n") is IdentifierType.NCBI_GENE_ID


# --------------------------------------------------------------------------
# Input parsing
# --------------------------------------------------------------------------


def test_newline_separated_list():
    assert parse_identifier_text("TP53\nCDK1\nMDM2") == ["TP53", "CDK1", "MDM2"]


def test_comma_separated_single_line_keeps_every_gene():
    """Someone pasting `TP53, CDK1, MDM2` means all three.

    Regression test: the first implementation treated any delimited line as a
    table row and took column one only, which silently discarded the whole list
    but one gene.
    """
    assert parse_identifier_text("TP53, CDK1, MDM2") == ["TP53", "CDK1", "MDM2"]


def test_csv_rows_take_the_first_column_only():
    """A differential-expression export can be pasted directly.

    Treating `2.31` as an identifier would be worse than ignoring the column:
    it would show up as an unmapped identifier and make the mapping rate look
    artificially bad.
    """
    text = "gene,log2FC,padj\nTP53,2.31,0.001\nCDK1,-1.8,0.02\n"
    assert parse_identifier_text(text) == ["gene", "TP53", "CDK1"]


def test_tab_separated_rows_take_the_first_column():
    text = "TP53\t2.31\t0.001\nCDK1\t-1.8\t0.02"
    assert parse_identifier_text(text) == ["TP53", "CDK1"]


def test_comment_lines_are_skipped():
    assert parse_identifier_text("# exported from DESeq2\nTP53\nCDK1") == ["TP53", "CDK1"]


def test_blank_lines_are_skipped():
    assert parse_identifier_text("TP53\n\n\nCDK1\n   \n") == ["TP53", "CDK1"]


def test_quotes_are_stripped():
    """Excel wraps fields in quotes when exporting CSV."""
    assert parse_identifier_text('"TP53"\n\'CDK1\'') == ["TP53", "CDK1"]


def test_whitespace_separated_single_line_keeps_every_gene():
    assert parse_identifier_text("TP53 CDK1 MDM2") == ["TP53", "CDK1", "MDM2"]


def test_semicolon_separated_single_line():
    assert parse_identifier_text("TP53;CDK1;MDM2") == ["TP53", "CDK1", "MDM2"]


def test_multiline_table_still_takes_the_first_column():
    """The table case must keep working: more than one line means rows."""
    text = "TP53, 2.31\nCDK1, -1.8\nMDM2, 0.9"
    assert parse_identifier_text(text) == ["TP53", "CDK1", "MDM2"]


def test_empty_input():
    assert parse_identifier_text("") == []
    assert parse_identifier_text("\n\n  \n") == []
