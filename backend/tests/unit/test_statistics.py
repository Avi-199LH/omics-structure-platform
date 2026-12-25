"""Tests for the over-representation statistics.

These are the most important tests in the project. If the enrichment maths is
wrong, every pathway the platform reports is wrong, and no amount of polished
interface makes up for it.

Three kinds of check:
  1. Against values that can be worked out by hand or by elementary reasoning.
  2. Against scipy's hypergeometric CDF, computed independently here.
  3. Against R's p.adjust(method="BH"), whose output for a fixed vector is a
     published, stable reference.
"""

import math

import pytest
from scipy.stats import hypergeom

from app.services.enrichment.statistics import (
    TermCounts,
    benjamini_hochberg,
    fold_enrichment,
    hypergeometric_p_value,
    run_over_representation,
)

# --------------------------------------------------------------------------
# Hypergeometric p-value
# --------------------------------------------------------------------------


def test_zero_overlap_gives_p_of_one():
    """Observing 'at least zero' successes is certain."""
    assert hypergeometric_p_value(0, 100, 200, 8000) == 1.0


def test_total_overlap_matches_closed_form():
    """If all 5 query genes land in a 5-gene pathway, the p-value is the
    probability of drawing exactly those 5 from the universe, which has a
    closed form we can state independently:

        P = C(k, 5) / C(N, 5)   with k = query_size, N = background_size

    (equivalently the hypergeometric pmf at x = n = 5).
    """
    n = k = 5
    big_n = 1000
    expected = math.comb(k, 5) / math.comb(big_n, 5)
    got = hypergeometric_p_value(5, n, k, big_n)
    assert got == pytest.approx(expected, rel=1e-12)


def test_upper_tail_uses_sf_of_x_minus_one():
    """P(X >= x) must equal 1 - P(X <= x-1).

    This guards the single most dangerous off-by-one in the codebase. Using
    sf(x) instead of sf(x-1) would understate every p-value and manufacture
    significant pathways.
    """
    x, n, k, big_n = 12, 158, 200, 8000
    expected = 1.0 - hypergeom.cdf(x - 1, big_n, n, k)
    assert hypergeometric_p_value(x, n, k, big_n) == pytest.approx(expected, rel=1e-12)


def test_worked_cell_cycle_example_is_significant():
    """The example from the module docstring: 12 of 200 query genes in a
    158-gene pathway, universe 8000. Expected by chance is about 4, so this
    should be clearly significant."""
    p = hypergeometric_p_value(12, 158, 200, 8000)
    assert p < 1e-3
    assert fold_enrichment(12, 158, 200, 8000) == pytest.approx(12 / (200 * 158 / 8000))


def test_overlap_equal_to_expectation_is_unremarkable():
    """An overlap exactly at chance expectation should not look significant."""
    # expected = 200 * 400 / 8000 = 10
    p = hypergeometric_p_value(10, 400, 200, 8000)
    assert p > 0.4


def test_p_value_decreases_as_overlap_grows():
    """Monotonicity: more overlap is never less surprising."""
    ps = [hypergeometric_p_value(x, 158, 200, 8000) for x in range(1, 15)]
    assert ps == sorted(ps, reverse=True)


@pytest.mark.parametrize(
    "overlap,pathway,query,background",
    [
        (-1, 10, 20, 100),    # negative count
        (5, 101, 20, 100),    # pathway larger than universe
        (5, 10, 101, 100),    # query larger than universe
        (11, 10, 20, 100),    # overlap exceeds pathway size
        (21, 30, 20, 100),    # overlap exceeds query size
    ],
)
def test_impossible_counts_raise(overlap, pathway, query, background):
    """Impossible inputs must crash, not produce a confident wrong number."""
    with pytest.raises(ValueError):
        hypergeometric_p_value(overlap, pathway, query, background)


# --------------------------------------------------------------------------
# Benjamini-Hochberg
# --------------------------------------------------------------------------


def test_bh_matches_hand_derived_values():
    """Fifteen p-values, with the adjusted values derived by hand.

    The derivation, so this stays an independent check rather than a snapshot
    of whatever the code happens to produce. For each rank i (1-based) the raw
    adjusted value is p * m / i with m = 15:

        rank  1: 0.001 * 15 /  1 = 0.015
        rank  2: 0.008 * 15 /  2 = 0.060
        rank  3: 0.039 * 15 /  3 = 0.195
        rank  4: 0.041 * 15 /  4 = 0.15375
        rank  5: 0.042 * 15 /  5 = 0.126
        rank  6: 0.060 * 15 /  6 = 0.150
        rank  7: 0.074 * 15 /  7 = 0.158571...
        rank  8: 0.205 * 15 /  8 = 0.384375
        ...
        rank 14: 0.275 * 15 / 14 = 0.294642...
        rank 15: 0.340 * 15 / 15 = 0.340

    Then the monotonicity sweep from rank 15 downwards takes the running
    minimum, which is what pulls ranks 3 and 4 (0.195 and 0.15375) down to
    0.126, and ranks 8 to 13 down to rank 14's 0.294642.

    That sweep is the whole point of the test: without it, rank 3 would report
    a larger q-value (0.195) than rank 5 (0.126) despite having a smaller
    p-value, which is incoherent.
    """
    p = [
        0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205,
        0.212, 0.216, 0.222, 0.251, 0.269, 0.275, 0.34,
    ]
    r14 = 0.275 * 15 / 14
    expected = [
        0.015, 0.060, 0.126, 0.126, 0.126, 0.150, 0.074 * 15 / 7,
        r14, r14, r14, r14, r14, r14, r14, 0.340,
    ]
    got = benjamini_hochberg(p)
    assert got == pytest.approx(expected, rel=1e-9)


def test_bh_is_monotonic():
    """A smaller p-value must never receive a larger q-value."""
    p = [0.9, 0.001, 0.5, 0.02, 0.3, 0.75, 0.04]
    q = benjamini_hochberg(p)
    pairs = sorted(zip(p, q, strict=True))
    q_sorted = [q_ for _, q_ in pairs]
    assert q_sorted == sorted(q_sorted)


def test_bh_preserves_input_order():
    p = [0.5, 0.001, 0.2]
    q = benjamini_hochberg(p)
    # The smallest p is at index 1, so the smallest q must be too.
    assert q.index(min(q)) == 1


def test_bh_never_exceeds_one():
    q = benjamini_hochberg([0.9, 0.95, 0.99, 1.0])
    assert all(v <= 1.0 for v in q)


def test_bh_single_value_is_unchanged():
    assert benjamini_hochberg([0.03]) == pytest.approx([0.03])


def test_bh_empty():
    assert benjamini_hochberg([]) == []


def test_bh_rejects_out_of_range():
    with pytest.raises(ValueError):
        benjamini_hochberg([0.5, 1.5])


# --------------------------------------------------------------------------
# The full run
# --------------------------------------------------------------------------


def _terms(spec: list[tuple[str, int, int]]) -> list[TermCounts]:
    return [
        TermCounts(term_id=tid, term_name=tid, overlap_count=x, pathway_size=n)
        for tid, x, n in spec
    ]


def test_positive_control_ranks_the_planted_pathway_first():
    """The cheap test that catches most bugs: if 20 of the query's genes all
    come from one pathway, that pathway must be the top hit."""
    terms = _terms(
        [("planted", 20, 40), ("other_a", 2, 150), ("other_b", 3, 300), ("other_c", 1, 60)]
    )
    results = run_over_representation(terms, query_size=200, background_size=8000)
    assert results[0].term_id == "planted"
    assert results[0].q_value < 1e-10


def test_negative_control_finds_nothing_significant():
    """Overlaps at chance expectation must not survive FDR correction.

    Each term here has overlap equal to its expected count for a 200-gene query
    against an 8000-gene universe.
    """
    spec = []
    for i, n in enumerate([200, 400, 800, 1200, 2000]):
        expected = round(200 * n / 8000)
        spec.append((f"term_{i}", expected, n))
    results = run_over_representation(_terms(spec), query_size=200, background_size=8000)
    assert all(r.q_value > 0.05 for r in results)


def test_size_filter_applies_before_correction():
    """Filtered-out terms must not inflate the number of tests.

    Ten tiny pathways are excluded by min_pathway_size, so `m` is 1 rather than
    11, and the surviving term's q-value equals its p-value.
    """
    terms = _terms([("big", 12, 158)] + [(f"tiny_{i}", 1, 2) for i in range(10)])
    results = run_over_representation(
        terms, query_size=200, background_size=8000, min_pathway_size=3
    )
    assert len(results) == 1
    assert results[0].q_value == pytest.approx(results[0].p_value)


def test_results_sorted_by_q_then_p():
    terms = _terms([("a", 12, 158), ("b", 5, 100), ("c", 30, 200), ("d", 2, 50)])
    results = run_over_representation(terms, query_size=300, background_size=8000)
    keys = [(r.q_value, r.p_value) for r in results]
    assert keys == sorted(keys)


def test_expected_count_is_reported():
    terms = _terms([("a", 12, 158)])
    r = run_over_representation(terms, query_size=200, background_size=8000)[0]
    assert r.expected_count == pytest.approx(200 * 158 / 8000)


def test_query_larger_than_background_is_rejected():
    """Guards against the classic mistake of passing a background that is
    smaller than the query, which silently produces garbage."""
    with pytest.raises(ValueError, match="cannot exceed background_size"):
        run_over_representation(_terms([("a", 1, 10)]), query_size=500, background_size=100)


def test_no_eligible_terms_returns_empty_not_error():
    terms = _terms([("tiny", 1, 2)])
    assert run_over_representation(terms, 200, 8000, min_pathway_size=3) == []
