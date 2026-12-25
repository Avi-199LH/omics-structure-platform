"""Tests for how structures are ranked and presented.

Uses fake adapters rather than live services: the question here is the
platform's own ordering and failure rules, not whether RCSB is up.
"""

from __future__ import annotations

import pytest

from app.adapters.structures import StructureSummary
from app.adapters.uniprot import UniProtEntry
from app.services.structure_service import MAX_EXPERIMENTAL_STRUCTURES, StructureService


def _entry(pdb_ids: list[str]) -> UniProtEntry:
    return UniProtEntry(
        accession="P04637",
        uniprot_id="P53_HUMAN",
        protein_name="Cellular tumor antigen p53",
        gene_symbol="TP53",
        organism_name="Homo sapiens",
        organism_taxon_id=9606,
        sequence="MEEPQSDPSV",
        sequence_length=393,
        reviewed=True,
        cross_references={"PDB": pdb_ids},
    )


class _FakeUniProt:
    def __init__(self, entry: UniProtEntry) -> None:
        self._entry = entry

    async def get_entry(self, accession: str) -> UniProtEntry:
        return self._entry


class _FakeRcsb:
    """Returns a structure per id, with resolutions driven by the id."""

    def __init__(self, resolutions: dict[str, float | None], fail: set[str] | None = None):
        self._resolutions = resolutions
        self._fail = fail or set()

    async def get_entry(self, pdb_id: str) -> StructureSummary:
        if pdb_id in self._fail:
            raise RuntimeError("RCSB is unreachable for this entry")
        resolution = self._resolutions.get(pdb_id)
        return StructureSummary(
            kind="experimental",
            source="rcsb_pdb",
            external_id=pdb_id,
            experimental_method="X-RAY DIFFRACTION" if resolution else "SOLUTION NMR",
            resolution_angstrom=resolution,
        )


class _FakeAlphaFold:
    def __init__(self, available: bool = True, explode: bool = False) -> None:
        self._available = available
        self._explode = explode

    async def get_prediction(self, accession: str) -> StructureSummary | None:
        if self._explode:
            raise RuntimeError("AlphaFold DB is down")
        if not self._available:
            return None
        return StructureSummary(
            kind="predicted",
            source="alphafold_db",
            external_id=f"AF-{accession}-F1",
            model_version="6",
        )


def _service(entry: UniProtEntry, rcsb: _FakeRcsb, af: _FakeAlphaFold) -> StructureService:
    return StructureService(
        uniprot=_FakeUniProt(entry),  # type: ignore[arg-type]
        rcsb=rcsb,  # type: ignore[arg-type]
        alphafold=af,  # type: ignore[arg-type]
    )


class TestRanking:
    @pytest.mark.asyncio
    async def test_best_resolution_first(self) -> None:
        service = _service(
            _entry(["1AAA", "2BBB", "3CCC"]),
            _FakeRcsb({"1AAA": 2.8, "2BBB": 1.5, "3CCC": 2.2}),
            _FakeAlphaFold(available=False),
        )
        report = await service.get_structures("P04637")
        assert [s.external_id for s in report.experimental] == ["2BBB", "3CCC", "1AAA"]

    @pytest.mark.asyncio
    async def test_structures_without_resolution_sort_last_not_first(self) -> None:
        # An NMR structure has no resolution. Treating None as 0.0 would rank
        # it as the best structure available, which is wrong.
        service = _service(
            _entry(["1NMR", "2XRY"]),
            _FakeRcsb({"1NMR": None, "2XRY": 3.4}),
            _FakeAlphaFold(available=False),
        )
        report = await service.get_structures("P04637")
        assert [s.external_id for s in report.experimental] == ["2XRY", "1NMR"]

    @pytest.mark.asyncio
    async def test_prediction_is_always_last_and_never_ranked_with_measurements(
        self,
    ) -> None:
        # The AlphaFold model must not sort above a poor-resolution structure.
        # They are different kinds of evidence, not competing scores.
        service = _service(
            _entry(["1BAD"]),
            _FakeRcsb({"1BAD": 4.5}),
            _FakeAlphaFold(available=True),
        )
        report = await service.get_structures("P04637")
        assert [s.kind for s in report.structures] == ["experimental", "predicted"]
        assert report.structures[-1].external_id == "AF-P04637-F1"

    @pytest.mark.asyncio
    async def test_prediction_comes_first_only_when_nothing_was_measured(self) -> None:
        service = _service(_entry([]), _FakeRcsb({}), _FakeAlphaFold(available=True))
        report = await service.get_structures("P04637")
        assert len(report.structures) == 1
        assert report.structures[0].kind == "predicted"
        assert report.experimental == []


class TestHonestyAboutWhatIsMissing:
    @pytest.mark.asyncio
    async def test_capping_the_list_is_disclosed(self) -> None:
        ids = [f"{i}AAA" for i in range(1, 21)]
        service = _service(
            _entry(ids),
            _FakeRcsb({pdb: 2.0 for pdb in ids}),
            _FakeAlphaFold(available=False),
        )
        report = await service.get_structures("P04637")
        assert len(report.experimental) == MAX_EXPERIMENTAL_STRUCTURES
        assert report.total_pdb_entries == 20
        # Silently showing 8 of 20 would misrepresent the evidence available.
        assert any("20 PDB entries" in note for note in report.notes)

    @pytest.mark.asyncio
    async def test_one_failed_entry_does_not_lose_the_others(self) -> None:
        service = _service(
            _entry(["1GOOD", "2BORK", "3GOOD"]),
            _FakeRcsb({"1GOOD": 1.9, "3GOOD": 2.1}, fail={"2BORK"}),
            _FakeAlphaFold(available=False),
        )
        report = await service.get_structures("P04637")
        assert [s.external_id for s in report.experimental] == ["1GOOD", "3GOOD"]
        assert any("2BORK" in note for note in report.notes)

    @pytest.mark.asyncio
    async def test_alphafold_outage_is_not_reported_as_no_model(self) -> None:
        # "There is no prediction" and "we could not check" are different
        # facts, and conflating them would be a quiet lie.
        service = _service(
            _entry(["1AAA"]),
            _FakeRcsb({"1AAA": 2.0}),
            _FakeAlphaFold(explode=True),
        )
        report = await service.get_structures("P04637")
        assert report.alphafold_available is False
        assert any("could not be reached" in note for note in report.notes)
        assert any("unknown whether" in note for note in report.notes)
        # The experimental structure still arrives.
        assert len(report.experimental) == 1

    @pytest.mark.asyncio
    async def test_nothing_available_says_so(self) -> None:
        service = _service(_entry([]), _FakeRcsb({}), _FakeAlphaFold(available=False))
        report = await service.get_structures("P04637")
        assert report.structures == []
        assert any("No experimental structure" in note for note in report.notes)
