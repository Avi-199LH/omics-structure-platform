"""Tests for ligand descriptors and input handling.

The reference values below are published properties of well-known molecules,
not numbers copied from this code's own output. A test that only checks the
code against itself proves nothing.
"""

from __future__ import annotations

import pytest

from app.errors import InvalidInputError
from app.services.ligand_service import (
    LIPINSKI_MAX_MOLECULAR_WEIGHT,
    _looks_like_smiles,
    compute_descriptors,
    render_2d_svg,
)

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
CAFFEINE = "Cn1cnc2c1c(=O)n(C)c(=O)n2C"
IMATINIB = "Cc1ccc(NC(=O)c2ccc(CN3CCN(C)CC3)cc2)cc1Nc1nccc(-c2cccnc2)n1"
# Ciclosporin: an approved drug that breaks Lipinski comprehensively. Included
# because a drug-likeness filter that calls every real drug drug-like is not
# testing anything.
CICLOSPORIN = (
    "CC[C@H]1NC(=O)[C@H]([C@H](O)[C@H](C)C/C=C/C)N(C)C(=O)[C@H](C(C)C)N(C)C(=O)"
    "[C@H](CC(C)C)N(C)C(=O)[C@H](CC(C)C)N(C)C(=O)[C@@H](C)NC(=O)[C@H](C)NC(=O)"
    "[C@H](CC(C)C)N(C)C(=O)[C@@H](NC(=O)[C@H](CC(C)C)N(C)C(=O)CN(C)C1=O)C(C)C"
)


class TestDescriptorsAgainstPublishedValues:
    """Each expected value is the published property of that molecule."""

    def test_aspirin(self) -> None:
        d = compute_descriptors(ASPIRIN)
        assert d.molecular_formula == "C9H8O4"
        assert d.molecular_weight == pytest.approx(180.16, abs=0.05)
        assert d.hbd == 1  # the carboxylic acid OH
        assert d.hba == 3
        assert d.rings == 1
        assert d.aromatic_rings == 1

    def test_caffeine(self) -> None:
        d = compute_descriptors(CAFFEINE)
        assert d.molecular_formula == "C8H10N4O2"
        assert d.molecular_weight == pytest.approx(194.19, abs=0.05)
        assert d.hbd == 0  # no donors at all; caffeine has no free N-H or O-H
        assert d.rotatable_bonds == 0

    def test_imatinib(self) -> None:
        d = compute_descriptors(IMATINIB)
        assert d.molecular_weight == pytest.approx(493.6, abs=0.5)
        assert d.aromatic_rings == 4

    def test_descriptors_record_the_software_version(self) -> None:
        # A descriptor without the version that produced it is not
        # reproducible, which is the whole reason we compute rather than
        # retrieve these.
        d = compute_descriptors(ASPIRIN)
        assert d.computed_with.startswith("RDKit ")
        assert any(ch.isdigit() for ch in d.computed_with)

    def test_canonical_smiles_is_stable_across_equivalent_inputs(self) -> None:
        # The same molecule written two ways must canonicalise identically,
        # otherwise the same compound could be stored twice under different
        # structures.
        a = compute_descriptors("OC(=O)c1ccccc1OC(C)=O")
        b = compute_descriptors(ASPIRIN)
        assert a.canonical_smiles == b.canonical_smiles


class TestLipinski:
    def test_aspirin_violates_nothing(self) -> None:
        assert compute_descriptors(ASPIRIN).lipinski_violations == []

    def test_an_approved_drug_can_violate_the_rule(self) -> None:
        # Ciclosporin is a real, approved, orally administered drug that
        # breaks the rule badly. If this ever returns no violations, the
        # thresholds have been broken, not the chemistry.
        d = compute_descriptors(CICLOSPORIN)
        assert d.molecular_weight > LIPINSKI_MAX_MOLECULAR_WEIGHT
        assert len(d.lipinski_violations) >= 2
        assert any("Molecular weight" in v for v in d.lipinski_violations)

    def test_violations_name_the_number_and_the_threshold(self) -> None:
        # A bare "fails Lipinski" is not actionable. Each violation has to say
        # what the value was and what it was compared against.
        for violation in compute_descriptors(CICLOSPORIN).lipinski_violations:
            assert "exceeds" in violation
            assert any(ch.isdigit() for ch in violation)


class TestInvalidInput:
    @pytest.mark.parametrize(
        "bad", ["not a molecule!!", "C(C(C", "xyzzy123~~", "))((", ""]
    )
    def test_unparseable_structures_raise_rather_than_return_zeros(
        self, bad: str
    ) -> None:
        # Returning zeros for a structure that would not parse would be
        # fabricating data, which is the one thing this platform must not do.
        with pytest.raises(InvalidInputError):
            compute_descriptors(bad)

    def test_the_error_names_the_offending_input(self) -> None:
        with pytest.raises(InvalidInputError) as exc:
            compute_descriptors("C(C(C")
        assert "C(C(C" in str(exc.value)


class TestSmilesDetection:
    @pytest.mark.parametrize(
        "value",
        ["CC(=O)O", "c1ccccc1", "CC(=O)Oc1ccccc1C(=O)O", "C[C@H](N)C(=O)O"],
    )
    def test_structures_are_recognised(self, value: str) -> None:
        assert _looks_like_smiles(value)

    @pytest.mark.parametrize(
        "value",
        [
            "aspirin",
            "acetylsalicylic acid",
            "vitamin C",
            "2244",
            "",
            "sodium chloride",
        ],
    )
    def test_names_are_not_mistaken_for_structures(self, value: str) -> None:
        # A false positive here sends a real compound name to the structure
        # parser and produces a baffling error, so the detector is
        # deliberately conservative in this direction.
        assert not _looks_like_smiles(value)


class TestRendering:
    def test_produces_an_svg(self) -> None:
        svg = render_2d_svg(ASPIRIN)
        assert "<svg" in svg
        assert "</svg>" in svg
        assert len(svg) > 500

    def test_unparseable_structure_raises(self) -> None:
        with pytest.raises(InvalidInputError):
            render_2d_svg("not a molecule!!")
