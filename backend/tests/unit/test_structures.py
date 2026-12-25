"""Tests for the structure adapters and the experimental/predicted boundary.

The thing under test here is not mainly the HTTP plumbing. It is the rule that
this platform never lets a prediction pass as a measurement, and never lets a
missing model look like a broken service.
"""

from __future__ import annotations

import pytest

from app.adapters.structures import (
    StructureSummary,
    _validate_pdb_id,
)


class TestPdbIdValidation:
    """PDB IDs go straight into a URL path, so they are validated."""

    @pytest.mark.parametrize("pdb_id", ["1AIE", "1tup", " 4hhb ", "6M0J"])
    def test_accepts_valid_ids(self, pdb_id: str) -> None:
        assert _validate_pdb_id(pdb_id) == pdb_id.strip().upper()

    @pytest.mark.parametrize(
        "pdb_id",
        [
            "ZZZZ",  # does not start with a digit
            "1AI",  # too short
            "1AIEX",  # too long
            "1AI-",  # not alphanumeric
            "../../etc/passwd",
            "1AIE/../secrets",
            "",
        ],
    )
    def test_rejects_invalid_ids(self, pdb_id: str) -> None:
        with pytest.raises(ValueError, match="Not a PDB identifier"):
            _validate_pdb_id(pdb_id)


class TestStructureSummary:
    """The kind of evidence must always be legible from the object itself."""

    def test_kind_has_no_default(self) -> None:
        # A structure cannot be constructed without saying what kind it is.
        # If a default were ever added, this test fails and the reviewer is
        # forced to think about which default would be safe. (None is.)
        with pytest.raises(TypeError):
            StructureSummary()  # type: ignore[call-arg]

    def test_experimental_note_states_method_and_resolution(self) -> None:
        s = StructureSummary(
            kind="experimental",
            source="rcsb_pdb",
            external_id="1AIE",
            experimental_method="X-RAY DIFFRACTION",
            resolution_angstrom=1.5,
        )
        note = s.confidence_note or ""
        assert "Experimentally determined" in note
        assert "X-RAY DIFFRACTION" in note
        assert "1.5" in note
        assert not s.is_prediction

    def test_experimental_note_without_resolution_does_not_invent_one(self) -> None:
        # NMR structures have no resolution. The note must not imply a number.
        s = StructureSummary(
            kind="experimental",
            source="rcsb_pdb",
            external_id="1DT7",
            experimental_method="SOLUTION NMR",
            resolution_angstrom=None,
        )
        note = s.confidence_note or ""
        assert "SOLUTION NMR" in note
        assert "resolution" not in note.lower()
        assert "Å" not in note

    def test_predicted_note_says_it_is_not_a_measurement(self) -> None:
        s = StructureSummary(
            kind="predicted",
            source="alphafold_db",
            external_id="AF-P04637-F1",
            model_version="6",
        )
        note = (s.confidence_note or "").lower()
        assert "prediction" in note
        assert "not an experimental measurement" in note
        # The three things that make a prediction unsafe to dock naively.
        assert "ligand" in note
        assert "single conformation" in note
        assert s.is_prediction

    def test_source_urls_point_at_the_right_database(self) -> None:
        exp = StructureSummary(
            kind="experimental", source="rcsb_pdb", external_id="1AIE"
        )
        pred = StructureSummary(
            kind="predicted", source="alphafold_db", external_id="AF-P04637-F1"
        )
        assert exp.source_url == "https://www.rcsb.org/structure/1AIE"
        assert pred.source_url == "https://alphafold.ebi.ac.uk/entry/AF-P04637-F1"

    def test_prediction_carries_no_experimental_metadata(self) -> None:
        # A prediction with a resolution would be a category error: nothing was
        # measured, so nothing was resolved. The fields exist but stay None.
        s = StructureSummary(
            kind="predicted", source="alphafold_db", external_id="AF-P04637-F1"
        )
        assert s.resolution_angstrom is None
        assert s.experimental_method is None
