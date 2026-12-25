"""Over-representation analysis: the statistical heart of the platform.

Pure functions only. Numbers in, numbers out. No database, no network, no
logging. That is what lets us unit-test the science against hand-worked
examples and against scipy's reference implementation, which in turn is what
lets the conference abstract claim validation against established tools.

----------------------------------------------------------------------------
THE BIOLOGY AND THE MATHS
----------------------------------------------------------------------------
A researcher gives us a list of, say, 200 genes that changed in their
experiment. One KEGG pathway, "Cell cycle", contains 158 human genes. Twelve of
the researcher's 200 genes are in that pathway.

Is twelve a lot? That depends entirely on how many genes could have been
chosen from in the first place. If the universe is 8,000 annotated human genes,
then 158/8000 is about 2% of the universe, so from 200 draws we would *expect*
about 4 cell-cycle genes by pure chance. Getting 12 is surprising.

The hypergeometric distribution answers exactly this question: drawing `k`
items without replacement from a universe of `N`, of which `n` are "successes",
what is the probability of getting at least `x` successes?

    N = background_size   the universe of genes that could have been picked
    n = pathway_size      how many of those are in this pathway
    k = query_size        how many genes the researcher gave us (that are
                          themselves in the universe)
    x = overlap_count     how many of theirs fall in this pathway

The p-value is the *upper tail*: P(X >= x). We want the probability of seeing
this much overlap or more, not exactly this much.

A subtlety that is easy to get wrong: P(X >= x) is `sf(x - 1)`, not `sf(x)`.
The survival function `sf(a)` is P(X > a), so P(X >= x) = P(X > x-1). Using
`sf(x)` silently understates every p-value, and the tool would report more
significant pathways than the data supports.

----------------------------------------------------------------------------
WHY WE CORRECT FOR MULTIPLE TESTING
----------------------------------------------------------------------------
We ask that question once per pathway. For human KEGG that is 373 questions
(verified live against rest.kegg.jp). At a 0.05 threshold, roughly 19 pathways
would look "significant" from random data alone.

Benjamini-Hochberg controls the *false discovery rate*: the expected proportion
of our significant calls that are wrong. It is less conservative than
Bonferroni, which controls the probability of even one false positive and is
far too strict for exploratory pathway analysis. BH is what the established
tools we will be compared against use, so it is also the correct choice for
concordance.
"""

from __future__ import annotations

from dataclasses import dataclass

from scipy.stats import hypergeom


@dataclass(frozen=True)
class TermCounts:
    """The complete input to one hypergeometric test."""

    term_id: str
    term_name: str
    overlap_count: int        # x
    pathway_size: int         # n
    overlapping_genes: tuple[str, ...] = ()


@dataclass(frozen=True)
class TermResult:
    """One pathway's answer, with every number needed to recompute it by hand."""

    term_id: str
    term_name: str
    overlap_count: int
    pathway_size: int
    query_size: int
    background_size: int
    p_value: float
    q_value: float
    fold_enrichment: float
    overlapping_genes: tuple[str, ...] = ()

    @property
    def expected_count(self) -> float:
        """How many overlapping genes chance alone would have given us."""
        if self.background_size == 0:
            return 0.0
        return self.query_size * self.pathway_size / self.background_size


def hypergeometric_p_value(
    overlap_count: int,
    pathway_size: int,
    query_size: int,
    background_size: int,
) -> float:
    """P(X >= overlap_count): the probability of this much overlap, or more,
    by chance alone.

    Returns 1.0 for a zero overlap, which is correct rather than merely
    convenient: observing "at least zero" successes is certain.
    """
    _validate_counts(overlap_count, pathway_size, query_size, background_size)

    if overlap_count == 0:
        return 1.0

    # sf(x - 1) == P(X > x - 1) == P(X >= x). See the module docstring.
    p = float(hypergeom.sf(overlap_count - 1, background_size, pathway_size, query_size))

    # Floating point can return a hair below zero or above one at the extremes.
    return min(1.0, max(0.0, p))


def fold_enrichment(
    overlap_count: int,
    pathway_size: int,
    query_size: int,
    background_size: int,
) -> float:
    """Observed overlap divided by the overlap chance would have produced.

    A fold enrichment of 3.0 means the pathway is three times more represented
    in the query than in the background. It is an effect size, and it should be
    read alongside the p-value rather than instead of it: a two-gene overlap in
    a three-gene pathway can have a huge fold enrichment and mean nothing.
    """
    _validate_counts(overlap_count, pathway_size, query_size, background_size)

    if query_size == 0 or pathway_size == 0 or background_size == 0:
        return 0.0

    expected = query_size * pathway_size / background_size
    return overlap_count / expected if expected > 0 else 0.0


def benjamini_hochberg(p_values: list[float]) -> list[float]:
    """Adjust p-values for multiple testing, controlling the false discovery
    rate. Returns q-values in the same order as the input.

    The procedure:
      1. Sort the p-values ascending; let `m` be how many there are.
      2. For the p-value at rank `i` (1-based), compute p * m / i.
      3. Enforce monotonicity by sweeping from the largest rank downwards and
         taking the running minimum. Without this step an adjusted value can
         come out *smaller* than one for a more significant p-value, which is
         nonsense.
      4. Clamp to 1.0 and restore the original order.
    """
    m = len(p_values)
    if m == 0:
        return []

    for p in p_values:
        if not 0.0 <= p <= 1.0:
            raise ValueError(f"p-value out of range: {p}")

    # Indices that would sort p ascending.
    order = sorted(range(m), key=lambda i: p_values[i])

    adjusted = [0.0] * m
    running_min = 1.0

    # Walk from the largest p-value down to the smallest, keeping the running
    # minimum. This is step 3 and step 2 in one pass.
    for rank in range(m, 0, -1):
        idx = order[rank - 1]
        value = p_values[idx] * m / rank
        running_min = min(running_min, value)
        adjusted[idx] = min(1.0, running_min)

    return adjusted


def run_over_representation(
    terms: list[TermCounts],
    query_size: int,
    background_size: int,
    *,
    min_pathway_size: int = 3,
    max_pathway_size: int = 500,
) -> list[TermResult]:
    """Test every term, correct across them, and return results sorted by
    q-value then p-value.

    Size filtering happens *before* correction, and that ordering is load
    bearing. Benjamini-Hochberg divides by the number of tests, so testing
    hundreds of three-gene pathways you never intended to interpret inflates
    `m` and costs you statistical power on the pathways you care about. The
    filter is therefore part of the statistical design, not a display option,
    and the bounds used are recorded on the run.

    Terms with a pathway_size larger than the background are dropped rather
    than tested: that combination is impossible and signals that the background
    and the annotation came from inconsistent sources.
    """
    if query_size < 0 or background_size < 0:
        raise ValueError("query_size and background_size must be non-negative")
    if query_size > background_size:
        raise ValueError(
            f"query_size ({query_size}) cannot exceed background_size "
            f"({background_size}); the query must be a subset of the universe"
        )

    eligible = [
        t
        for t in terms
        if min_pathway_size <= t.pathway_size <= max_pathway_size
        and t.pathway_size <= background_size
        and t.overlap_count <= min(t.pathway_size, query_size)
    ]

    if not eligible:
        return []

    p_values = [
        hypergeometric_p_value(t.overlap_count, t.pathway_size, query_size, background_size)
        for t in eligible
    ]
    q_values = benjamini_hochberg(p_values)

    results = [
        TermResult(
            term_id=t.term_id,
            term_name=t.term_name,
            overlap_count=t.overlap_count,
            pathway_size=t.pathway_size,
            query_size=query_size,
            background_size=background_size,
            p_value=p,
            q_value=q,
            fold_enrichment=fold_enrichment(
                t.overlap_count, t.pathway_size, query_size, background_size
            ),
            overlapping_genes=t.overlapping_genes,
        )
        for t, p, q in zip(eligible, p_values, q_values, strict=True)
    ]

    results.sort(key=lambda r: (r.q_value, r.p_value, -r.overlap_count))
    return results


def _validate_counts(
    overlap_count: int, pathway_size: int, query_size: int, background_size: int
) -> None:
    """Reject impossible count combinations loudly.

    Silent nonsense here would produce a confident, wrong p-value, which is
    worse than a crash: a crash gets fixed, a wrong number gets published.
    """
    if min(overlap_count, pathway_size, query_size, background_size) < 0:
        raise ValueError("counts must be non-negative")
    if pathway_size > background_size:
        raise ValueError(
            f"pathway_size ({pathway_size}) exceeds background_size ({background_size})"
        )
    if query_size > background_size:
        raise ValueError(
            f"query_size ({query_size}) exceeds background_size ({background_size})"
        )
    if overlap_count > min(pathway_size, query_size):
        raise ValueError(
            f"overlap_count ({overlap_count}) exceeds the smaller of pathway_size "
            f"({pathway_size}) and query_size ({query_size})"
        )
