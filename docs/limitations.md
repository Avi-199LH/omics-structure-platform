# Scientific limitations and data provenance

Written for anyone interpreting output from this platform, including its own
authors. Every limitation here is real and none of them are solvable by better
software engineering.

---

## 1. Enrichment results depend on choices, not only on data

**The background set changes the answer.** A hypergeometric p-value asks "how
surprising is this overlap, given the universe of genes that could have been
picked?". Change the universe and the p-value changes. Comparing a q-value from
this tool against one from another tool is only meaningful if both used the
same background. This platform records the background mode and its exact size
on every run, in `EnrichmentRun`, so that comparison is possible.

For the current KEGG human default the background is **9,498 genes** — those
with at least one KEGG pathway annotation. This is smaller than the human
genome, and deliberately so: a gene KEGG knows nothing about was never a
candidate for any pathway.

**The size filter is part of the statistics.** Pathways outside the configured
size bounds (3 to 500 genes by default) are excluded *before* multiple-testing
correction. This is not a display setting. Benjamini-Hochberg divides by the
number of tests, so including hundreds of tiny pathways you never intended to
interpret would cost statistical power on the ones you care about. The bounds
used are recorded on every run.

**Annotation is not stable.** KEGG, Reactome and GO all change between
releases. A pathway can gain or lose genes, and a result reproduced six months
later may differ for that reason alone. Every run records the source version and
retrieval date.

**Pathways overlap, so hits are not independent.** When Cell cycle is enriched,
Cellular senescence and several cancer pathways often are too, because they
genuinely share genes. This is correct output, not redundancy to be filtered,
but it does mean the number of significant pathways is not a count of
independent biological findings.

---

## 2. Identifier mapping loses data, visibly

Gene symbols are not stable identifiers. `MARCH1` became `MARCHF1`; spreadsheet
software converts `SEPT2` to a date; one symbol can map to several Entrez IDs.
Any tool that maps identifiers will fail to map some of them.

This platform reports unmapped and ambiguous identifiers prominently rather
than dropping them quietly, and the mapping rate appears in every report. A low
mapping rate invalidates the enrichment that follows, and the user needs to see
it. **Check the mapping rate before interpreting any result.**

---

## 3. Predicted structures are predictions

AlphaFold models are computational predictions, not measurements. They are
often excellent and sometimes wrong, and the places they are wrong are not
random:

- **Low-confidence regions are real information.** pLDDT below about 70 marks a
  region the model is unsure about; below 50 it frequently indicates intrinsic
  disorder rather than a poorly-predicted fold. The viewer colours by pLDDT so
  this is visible rather than buried in a file.
- **A predicted model has no ligands, no cofactors, no metals and no waters.**
  If the real protein needs a zinc ion or a haem group to fold its active site
  correctly, the prediction will not show it.
- **Predictions are of a single conformation.** Proteins move. A model does not
  tell you which state you are looking at, and docking into the wrong
  conformation produces confident nonsense.

The platform never displays an experimental structure and a predicted model
with the same visual treatment, and `StructureRef.kind` cannot be null.

---

## 4. Docking scores are estimates, not measurements

This is the most easily misread output the platform produces.

An AutoDock Vina score is a **scoring-function estimate** in kcal/mol. It is
not a measured binding affinity, not a dissociation constant, and not evidence
that a compound binds a target in a cell, in an organism, or usefully.

What a Vina score can and cannot support:

| | |
|---|---|
| Comparing poses within one docking run | Reasonable — that is what the score is for |
| Comparing two ligands against the same receptor | Loosely indicative; differences under ~1 kcal/mol are not meaningful |
| Comparing scores across different receptors | Not valid |
| Comparing scores across software or versions | Not valid |
| Evidence of biological binding | **No** |
| Evidence of therapeutic effect | **No** |

**Receptor preparation determines the result more than the ligand does.**
Missing side chains, alternate conformations, protonation states at the
relevant pH, whether structural waters were kept, and where the grid box was
placed all change the output. The platform records every preparation choice,
because a docking score without its preparation parameters cannot be
interpreted or reproduced.

**Redocking is the sanity check.** If a co-crystallised ligand cannot be
redocked into its own structure within about 2 Å RMSD, the preparation pipeline
is wrong and nothing downstream of it should be trusted.

---

## 5. What this platform is for

It is a **research and teaching tool** for exploring and interpreting omics
data, and for generating hypotheses. It is not a clinical decision tool, not a
substitute for experimental validation, and not evidence of drug efficacy.

Results generated with it should be reported with the database versions,
retrieval dates, parameters and software versions that the report module
records. That record is the difference between a result and an anecdote.

---

## 6. Data provenance

Every external record the platform retrieves carries its source, endpoint,
retrieval timestamp and whether it was served from cache. Cache lifetimes are
hours, not months, so a result is never based on arbitrarily stale annotation.

**KEGG licensing.** KEGG is free to access for academic use through its REST
API, but it is not open data: bulk download requires a subscription,
redistribution is restricted, and pathway map images and KGML carry copyright
(<https://www.kegg.jp/kegg/legal.html>). This platform caches KEGG responses
briefly rather than mirroring them, and renders its own SVG from KGML
coordinates rather than serving KEGG's images. Anyone deploying this as a
public service should read those terms first.
