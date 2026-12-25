"""Scientific controls for the enrichment engine, run against the LIVE KEGG API.

Unlike the unit tests, this script needs a network connection. It exists
because the unit tests prove the maths is right in isolation, and this proves
the maths is right when wired to real annotation data.

Two controls, both of which must pass:

POSITIVE CONTROL
    Draw 20 genes at random from a single KEGG pathway and run enrichment. That
    pathway must come first, with a very small q-value. If it does not, the
    engine, the background, or the gene-set join is broken.

    Other pathways will also appear, and that is correct biology rather than a
    bug: KEGG pathways genuinely share genes. Cell cycle genes really are in
    Cellular senescence and in several cancer pathways.

NEGATIVE CONTROL
    Draw 200 genes at random from the whole background. After FDR correction,
    nothing should be significant. Raw p-values below 0.05 are expected here —
    that is exactly what multiple-testing correction exists to absorb. A tool
    that finds significance in noise is worse than no tool at all.

Usage:
    python scripts/validate_enrichment.py [--organism hsa] [--pathway hsa04110]
"""

from __future__ import annotations

import argparse
import asyncio
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.adapters.kegg import KeggAdapter  # noqa: E402
from app.services.enrichment.statistics import (  # noqa: E402
    TermCounts,
    run_over_representation,
)


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--organism", default="hsa")
    parser.add_argument("--pathway", default="hsa04110", help="pathway for the positive control")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    random.seed(args.seed)

    adapter = KeggAdapter()
    release = await adapter.get_release_info()
    gene_sets = await adapter.get_gene_sets(args.organism)

    background = gene_sets.all_genes
    n_background = len(background)

    print("KEGG release :", release.get("release_line", "unknown"))
    print("Pathway DB   :", release.get("pathway", "unknown"))
    print(f"Organism     : {args.organism}")
    print(f"Background   : {n_background} annotated genes")
    print(f"Pathways     : {len(gene_sets.pathway_to_genes)}")
    print()

    def enrich(query: list[str]):
        q = set(query) & background
        terms = [
            TermCounts(
                term_id=pid,
                term_name=gene_sets.pathway_names.get(pid, pid),
                overlap_count=len(genes & q),
                pathway_size=len(genes),
                overlapping_genes=tuple(sorted(genes & q)),
            )
            for pid, genes in gene_sets.pathway_to_genes.items()
        ]
        return run_over_representation(terms, len(q), n_background), len(q)

    def report(results, query_size: int, label: str) -> None:
        significant = [r for r in results if r.q_value < 0.05]
        print(f"{label}  (query = {query_size} genes)")
        print(f"  significant after FDR: {len(significant)}")
        print(f"  {'pathway':10s} {'name':34s} {'overlap':>9s} {'p':>11s} {'q':>11s} {'fold':>6s}")
        for r in results[:5]:
            print(
                f"  {r.term_id:10s} {r.term_name[:34]:34s} "
                f"{r.overlap_count:4d}/{r.pathway_size:<4d} "
                f"{r.p_value:11.3e} {r.q_value:11.3e} {r.fold_enrichment:6.1f}"
            )
        print()

    failures: list[str] = []

    # --- positive control -------------------------------------------------
    members = sorted(gene_sets.pathway_to_genes[args.pathway])
    sample_size = min(20, len(members))
    results, q_size = enrich(random.sample(members, sample_size))
    report(results, q_size, f"POSITIVE CONTROL: {sample_size} genes from {args.pathway}")

    if not results:
        failures.append("positive control produced no results at all")
    elif results[0].term_id != args.pathway:
        failures.append(
            f"positive control ranked {results[0].term_id} first, expected {args.pathway}"
        )
    elif results[0].q_value >= 1e-10:
        failures.append(
            f"positive control q-value {results[0].q_value:.2e} is not convincingly small"
        )

    # --- negative control -------------------------------------------------
    results, q_size = enrich(random.sample(sorted(background), 200))
    report(results, q_size, "NEGATIVE CONTROL: 200 random genes")

    significant = [r for r in results if r.q_value < 0.05]
    if significant:
        failures.append(
            f"negative control found {len(significant)} significant pathways; expected none"
        )

    # --- verdict ----------------------------------------------------------
    if failures:
        print("FAILED")
        for f in failures:
            print("  -", f)
        return 1

    print("Both controls passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
