# Development log

A running record of what has been built, what was tested, what broke and what
comes next. Updated at the end of every working session.

---

## Session 5 — 2026-12-25 — Module C: the interactive pathway explorer

### What was implemented

**KGML parser** (`backend/app/services/pathway_render.py`)
Turns KEGG's XML pathway description into a drawable graph: nodes with
coordinates, sizes, shapes and database identifiers, plus edges carrying
KEGG's own relation types (protein-protein, gene expression, enzyme-enzyme)
and subtypes (activation, inhibition, phosphorylation). It invents nothing:
where KGML asserts no relationship, no edge is produced.

Protein complexes get a label composed from their members, so a KGML "group"
renders as "CDK4+CCND1" rather than an unlabelled box, and inherits its
members' gene IDs so clicking it offers every protein in it.

**Pathway route** (`backend/app/api/v1/routes/pathways.py`)
`GET /pathways/{id}/map?genes=...` returns the render model with the user's
genes marked. Matching is on exact KEGG gene IDs — a box is highlighted only
when KEGG says it represents that gene, never by name similarity.

**Interactive map** (`frontend/src/components/viz/PathwayMap.tsx`)
SVG drawn from the coordinates, with zoom, pan, clickable entities and a
selection panel. Zoom moves the viewBox rather than applying a CSS transform,
which keeps strokes crisp and hit-testing accurate at every zoom level.

We draw this ourselves rather than embedding KEGG's image, for two reasons
pointing the same way: KEGG's map images are copyrighted, and a flat picture
could not highlight the researcher's genes or carry them to the protein module.
The attribution line is shown beneath every map.

**Overview dashboard** now lists real stored analyses, with an empty state
that says so rather than showing zeros dressed up as a dashboard.

**Browser runs now persist.** The Omics page passes its analysis ID through to
enrichment, so a run performed in the UI is stored with full provenance.

### Tests performed

| Test | Result |
|---|---|
| `pytest -q` | **135 passed** (was 114) |
| KGML parser | 21 unit tests, including malformed XML and empty pathways |
| Live parse of hsa04110 | 134 nodes, 79 edges, 0 unlabelled |
| Headless browser, full journey | Pathway loaded, zoomed, node clicked; no console errors |

### Bugs encountered and fixed

**1. Seventeen boxes rendered as "?".**
KGML group entries are protein complexes, and KEGG gives them no name of their
own — only `<component>` references. They rendered as unlabelled boxes, which
tells the reader nothing and looks broken. Found by rendering the real
hsa04110 map and looking at it; no test would have caught it, because the
parser was doing exactly what it was told. Labels are now composed from the
members, and a regression test asserts no node is ever left unlabelled.

**2. A complex with no drawable members stayed unlabelled.**
The first version of the fix skipped those entries with a `continue`, so the
fallback label was unreachable. Caught by a test written for that case.

**3. Arrowheads were invisible.**
Edges ran centre-to-centre, so every arrowhead sat underneath its target box
and lines cut across the labels they connected. Edges are now clipped to the
box borders.

**4. Labels truncated at a fixed 10 characters** regardless of box width.
Now computed from each box's actual width. KEGG sizes complex boxes the same
as gene boxes (46px), so "CDK2+CCNE1" still truncates — correctly, with the
full label in the hover tooltip and the selection panel.

### Known gaps

- Clicking a pathway in the enrichment results does not yet open it in the
  explorer with the genes carried across; the explorer currently takes a
  pasted gene list. That hop is the remaining piece of the MVP.
- Reactome and GO adapters still unbuilt.
- Module D (protein structure) not started; the selection panel says so rather
  than offering a button that does nothing.

### Next recommended step

Wire the enrichment table to the pathway explorer so clicking a significant
pathway opens it with the user's genes highlighted. That completes the MVP
described in the plan: gene list → enrichment → pathway → protein identifiers.

---

## Session 4 — 2026-12-25 — Persistence and the Omics Analysis page

### What was implemented

**Persistence layer** (`backend/app/services/persistence.py`)
Saves analyses, mappings and enrichment runs. Kept separate from the services
that compute things, so every statistical test in the suite still runs with no
database at all. Mapping failures are stored alongside successes: storing only
what mapped would make the mapping rate unverifiable afterwards, and that rate
is what tells a reader whether to trust the enrichment.

**Analysis routes** (`backend/app/api/v1/routes/analyses.py`)
`POST /analyses`, `GET /analyses`, `GET /analyses/{id}` with full history.
Mapping and enrichment now accept an optional `analysis_id`, so a throwaway
check of a gene list stays cheap while a real run is recorded. Enrichment
additionally requires `input_set_id` to save, so a stored run always traces
back to the exact mapping that produced its query.

**Omics Analysis page** (`frontend/src/pages/OmicsAnalysis.tsx`)
The first fully working screen. Paste or load a gene list, map it, inspect what
failed, then run enrichment. Deliberately two steps rather than one button: a
60% mapping rate invalidates whatever enrichment follows, and hiding the
mapping behind an automatic "analyse" action would hide the thing the
researcher most needs to check. A rate below 70% raises a visible warning.

**Enrichment chart** (`frontend/src/components/viz/EnrichmentChart.tsx`)
Horizontal bars of −log10(q). The log transform is necessary rather than
decorative: significant q-values span 2.8e-34 to 0.04 in a typical run, so a
linear bar would render every real hit as an invisible sliver. One series, so
one hue and no legend. The results table below is the chart's table view.

### Tests performed

| Test | Result |
|---|---|
| `pytest -q` | **114 passed** (was 104) |
| Persistence round-trip | 10 tests, in-memory SQLite |
| Live workflow against PostgreSQL 16 | create → map → enrich → read history, all 200 |
| Stored row inspection | 367 result rows, all four counts present; ambiguous candidates intact in JSONB |
| `npm run build` | Clean, TypeScript strict |
| Headless Chrome, full user journey | Rendered and screenshotted; no page errors |
| Failure path in browser | Unmappable genes → 0% rate, amber warning, per-gene reasons, enrichment button disabled |

A stored enrichment result was fed back through `hypergeometric_p_value` using
only its own four stored counts, and reproduced the stored p-value. That is the
property the validation claim in the abstract depends on.

### Bugs encountered and fixed

**1. The chart promised a marker that was invisible.**
The caption read "the dashed line marks q = 0.05", but on a real run the top
pathway sits at −log10(q) ≈ 34 and the threshold at 1.3, putting the line at
about 4% of the axis, hidden under the bars. Caught by rendering the page in a
headless browser and looking at it, not by any test. Removed the line and
replaced the caption with one that describes what the reader can actually see.

**2. A test fixture mutated global SQLAlchemy state and never restored it.**
The persistence tests remap JSONB to SQLite JSON. The first version set the
class attribute permanently, so every later test in the same process would have
compiled JSONB columns differently. Fixed to restore the original value, and
verified afterwards that the attribute is back to `JSONB`.

**3. Missing favicon produced a 404 on every page load.**
Harmless but noisy in the console. Added one.

### Known gaps

- Reactome and GO adapters still unbuilt; non-KEGG sources are refused.
- The Overview dashboard does not yet show analysis history, though the API now
  returns it.
- Enrichment from the browser does not pass `analysis_id`, so runs made in the
  UI are computed but not stored. The endpoint supports it; the page needs
  wiring.
- Module C (pathway explorer) not started.

### Next recommended step

Pass `analysis_id` from the Omics page so UI runs persist, show history on the
Overview dashboard, then build Module C — the KGML pathway explorer — which
completes the MVP described in the plan.

---

## Session 3 — 2026-12-25 — Phase 4: Modules A and B

### What was implemented

**Module A, identifier mapping** (`backend/app/services/id_mapping.py`)
Detects and resolves gene symbols, NCBI/Entrez gene IDs, UniProt accessions and
KEGG gene IDs. Ensembl IDs and KEGG compound IDs are recognised and explained
rather than reported as garbage. Every submitted token comes back with a status
(mapped, ambiguous, unmapped, duplicate) and a plain-language note. Nothing is
dropped silently, because a tool that quietly loses 20% of a gene list still
produces an enrichment table that looks fine and is wrong.

Outdated symbols are rescued through KEGG's alias table: `MARCH1` resolves to
the current `MARCHF1`, and the user is told the name was outdated. Genuinely
ambiguous aliases are reported with their candidate genes rather than resolved
by guessing — `SEPT2` maps to two different genes in live KEGG data and is
correctly refused.

**UniProt adapter** (`backend/app/adapters/uniprot.py`)
Entry lookup and gene search, requesting only the fields used. Prefers
UniProt's own KEGG cross-reference over a symbol match, since the former is an
explicit assertion and the latter a name coincidence. Swiss-Prot and TrEMBL are
distinguished, the same way experimental and predicted structures are.

**KEGG gene index** (`backend/app/adapters/kegg.py`)
Built from `/list/<org>`: one cached request gives a complete local symbol
lookup for 24,252 human genes, instead of one `/find` call per gene.

**Module B, enrichment runner** (`backend/app/services/enrichment/runner.py`)
Wires KEGG annotation to the statistics engine. Builds the background, counts
overlaps within it, and records the full statistical question. A user-supplied
background is intersected with the annotation, because a background gene with
no annotation cannot be in any pathway and leaving it in would inflate N and
deflate every p-value.

**API** (`backend/app/api/v1/routes/omics.py`, `backend/app/schemas/omics.py`)
`POST /omics/map`, `POST /omics/map/upload`, `POST /enrichment`,
`GET /enrichment/background`. The upload route reads only the first column of a
delimited file, so a differential-expression export can be uploaded unedited,
and it handles UTF-8 BOM and cp1252 because that is what Excel produces.

### Tests performed

| Test | Result |
|---|---|
| `pytest -q` | **104 passed** (was 53), offline |
| Identifier detection and parsing | 31 unit tests |
| Mapping and enrichment flow | 18 integration tests over recorded KEGG responses |
| Live mixed-identifier mapping | 13 tokens, every outcome correct |
| Live end-to-end through HTTP | 20 cell-cycle genes mapped 100%, 367 pathways tested, 37 significant |

**Live end-to-end result.** Twenty cell-cycle gene symbols submitted to
`/omics/map`, its output passed to `/enrichment`:

| Pathway | Name | Overlap | Expected | q | Fold |
|---|---|---|---|---|---|
| hsa04110 | Cell cycle | 20/158 | 0.33 | 2.81e-34 | 60.1 |
| hsa04218 | Cellular senescence | 14/157 | 0.33 | 4.13e-19 | 42.3 |
| hsa04115 | p53 signaling pathway | 10/75 | 0.16 | 1.07e-14 | 63.3 |

### Bugs encountered and fixed

**1. Single-line gene lists lost all but the first gene.**
`parse_identifier_text` treated any delimited line as a table row and took
column one. Correct for a multi-line CSV export, badly wrong for someone
pasting `TP53, CDK1, MDM2` on one line — 2 of 3 genes silently discarded. I had
written this behaviour into a passing test, so the test was asserting the bug.
Fixed by distinguishing the two shapes: more than one content line means a
table (first column per row), a single line means a list (every field).
Regression test added.

**2. Gene descriptions were registered as gene symbols.**
The KEGG gene index split column four on commas to get symbols. But about 6% of
entries carry only a description with no symbol list and no semicolon, so
"U1 spliceosomal RNA" was stored as a primary gene symbol. Caught by a test
asserting such a line is skipped. Before fixing it I checked the real data:
1,426 of 24,252 human entries lack a semicolon, and none of them contain a
symbol, so the semicolon is a reliable marker. Fixed by requiring one, and by
adding `known_gene_ids` so symbol-less genes are still recognised when
submitted by KEGG ID. Verified against live data: 24,252 known genes, 22,826
with symbols — matching an independent count of the raw file — and zero symbols
containing spaces.

### Known gaps

- Reactome and GO adapters are not built, so `source` other than KEGG is
  refused rather than silently substituted.
- Ensembl IDs are recognised but not mappable.
- Results are not persisted yet: the endpoints compute and return, but do not
  write to the `analysis` tables. Wiring that up is the next small task.
- The frontend has not been updated to use these endpoints; Omics Analysis is
  still a placeholder page.

### Next recommended step

Persist mapping and enrichment runs to the database, then build the Omics
Analysis page against these endpoints so the workflow is usable end to end from
the browser. After that, Module C (the KGML pathway explorer) completes the MVP.

---

## Session 2 — 2026-12-25 — Phase 2: backend foundation (M1–M2)

### What was implemented

**Statistics engine** (`backend/app/services/enrichment/statistics.py`)
Hypergeometric over-representation analysis with Benjamini-Hochberg FDR
correction, written as pure functions with no database or network dependency.
Implemented in-house rather than via GSEApy, so the background set is ours,
version-stamped and reproducible — see §3.3 of the plan for the reasoning.

**KEGG adapter** (`backend/app/adapters/kegg.py`)
Release info, pathway lists, the full gene-to-pathway link table (our
statistical background), NCBI gene ID conversion, and KGML retrieval. Parses
KEGG's tab-separated text format, including stripping the organism suffix KEGG
appends to all 373 human pathway names.

**Adapter base** (`backend/app/adapters/base.py`)
Shared caching, retry with exponential backoff and jitter, `Retry-After`
handling, soft-error detection (sources that return errors inside an HTTP 200),
and provenance recording. Falls back to an in-process cache when Redis is
absent so the test suite and a bare dev server both work.

**Data model** (`backend/app/models/`)
Nine tables. The design decisions worth noting:
- `EnrichmentRun` stores the statistical *question* (background mode and size,
  size filters, correction method, source version, retrieval date) separately
  from `EnrichmentResult`, which stores the answers. A p-value without its
  background is not reproducible.
- `EnrichmentResult` keeps all four counts (overlap, pathway size, query size,
  background size), so anyone can recompute our statistics by hand.
- `StructureRef.kind` is non-nullable with exactly two values, experimental or
  predicted. There is no way to store a structure without saying which it is.
- `LigandRecord` keeps PubChem's reported properties and RDKit's computed
  descriptors in separate columns, because XLogP3 and MolLogP are different
  models and merging them would be dishonest.
- `DockingJob.failure_reason` is a first-class column. Preparation failures are
  the normal case in docking, not the exception.

**API** (`backend/app/main.py`, `backend/app/api/`, `backend/app/errors.py`)
FastAPI with one error envelope for every failure, auto-generated OpenAPI docs
at `/docs`, structured logging, and `/health/capabilities` — which reports the
real state of every dependency with a human-readable reason when something is
missing. That endpoint is how the "no buttons that only look functional" rule
becomes enforceable instead of aspirational.

**Frontend** (`frontend/`)
React 18 + TypeScript strict + Vite + Tailwind. Nine-section navigation in
workflow order, a typed API client that decodes the backend error envelope in
one place, a capability context that disables genuinely unavailable sections,
and loading/error/empty state components. Overview shows the real deployment
status. Every unbuilt section shows an honest "not implemented yet" notice
naming its phase — no mock charts, no sample tables.

**Infrastructure**
Docker Compose with five services. The api image deliberately excludes AutoDock
Vina and RDKit; only the worker image carries them, which keeps the separation
of duties explicit. Alembic migrations, `.env.example`, `.gitignore`.

### Files created

```
plan/ARCHITECTURE_AND_ROADMAP.md     README.md             DEVELOPMENT_LOG.md
docker-compose.yml                   .env.example          .gitignore
scripts/validate_enrichment.py       docs/limitations.md

backend/pyproject.toml  backend/Dockerfile  backend/alembic.ini
backend/app/{main,config,database,errors,logging_conf}.py
backend/app/models/{__init__,analysis,enrichment,structure}.py
backend/app/adapters/{base,kegg}.py
backend/app/api/v1/router.py  backend/app/api/v1/routes/health.py
backend/app/services/enrichment/statistics.py
backend/migrations/{env.py,script.py.mako,versions/*_initial_schema.py}
backend/tests/unit/test_statistics.py
backend/tests/integration/{test_api_contract,test_kegg_adapter}.py

frontend/{package.json,vite.config.ts,tsconfig.json,tailwind.config.ts,Dockerfile}
frontend/src/{main.tsx,App.tsx,index.css}
frontend/src/api/client.ts  frontend/src/lib/{nav.ts,CapabilityContext.tsx}
frontend/src/components/layout/Shell.tsx
frontend/src/components/feedback/States.tsx
frontend/src/pages/{Overview,Placeholder}.tsx
```

### Tests performed

| Test | Result |
|---|---|
| `pytest -q` | **53 passed**, offline, no database needed |
| Statistics unit tests | 25 passed, including hand-derived BH reference values |
| KEGG adapter tests | Parsing, caching, retry, 404 handling, input validation |
| API contract tests | Health, capabilities, error-envelope consistency |
| `npm run build` | Clean; TypeScript strict mode, 0 errors |
| Alembic migration | 9 tables created against PostgreSQL 16 |
| Live API run | `/health` 200, `/docs` 200, database reported available |
| `scripts/validate_enrichment.py` | **Both scientific controls passed** |

### Live validation results, 2026-12-25

Against KEGG release with pathway DB dated 2026/12/23. Background: **9,498
annotated human genes across 373 pathways**, fetched live from `rest.kegg.jp`.

**Positive control** — 20 genes drawn at random (seed 42) from Cell cycle
(hsa04110):

| Pathway | Name | Overlap | p | q | Fold |
|---|---|---|---|---|---|
| hsa04110 | Cell cycle | 20/158 | 7.66e-37 | 2.81e-34 | 60.1 |
| hsa04218 | Cellular senescence | 7/157 | 1.91e-08 | 3.50e-06 | 21.2 |
| hsa05220 | Chronic myeloid leukemia | 5/77 | 4.33e-07 | 5.30e-05 | 30.8 |
| hsa05166 | HTLV-1 infection | 6/224 | 4.73e-06 | 4.34e-04 | 12.7 |
| hsa04115 | p53 signaling pathway | 4/75 | 1.58e-05 | 1.07e-03 | 25.3 |

The planted pathway ranks first with a 60-fold enrichment. The other hits are
correct biology rather than noise: KEGG pathways genuinely share genes, and
cell-cycle regulators really do appear in senescence, p53 signalling and
proliferative cancer pathways.

**Negative control** — 200 genes drawn at random from the background:
**0 significant pathways after FDR correction.** Several raw p-values fall
below 0.05 (lowest 2.29e-03, Butanoate metabolism) and every one is correctly
pulled above threshold by Benjamini-Hochberg. This is the result that
demonstrates the correction is doing its job — a tool that found significance
here would be worse than no tool.

### Bugs encountered and fixed

**1. My Benjamini-Hochberg reference vector was wrong, not the code.**
`test_bh_matches_r_p_adjust` failed on first run. I had written expected
q-values from memory of the standard worked example. Before changing any code I
re-implemented BH a second way, independently, and compared: the application
code and the independent implementation agreed exactly, and both disagreed with
my literal. The implementation was correct; the test's expected values were
not. Fixed by deriving the values arithmetically and writing the full
derivation into the test docstring, so it remains a genuine independent check
rather than a snapshot of whatever the code produces.

**2. Unknown routes leaked a second error shape.**
`GET /api/v1/nope` returned Starlette's `{"detail": "Not Found"}` instead of the
platform error envelope, which the frontend client cannot decode. Fixed by
registering a `StarletteHTTPException` handler in `app/errors.py`. Covered by a
regression test.

**3. `vina` pip package cannot be installed.**
Confirmed during Phase 1 and acted on here: the package ships no wheel and
fails metadata generation without Boost and SWIG. The official static binary
(v1.2.5) runs fine. The worker Dockerfile downloads and verifies that binary;
the platform calls it as a subprocess. RDKit and Meeko install cleanly as
wheels.

**4. Project built in two directories.**
Early shell commands used `~`, which is `/root`, while the file-writing tools
used `/home/user`. The tree was briefly split across both. Consolidated to
`/home/user/omics-structure-platform`; all paths are now absolute.

### Known gaps

- Redis is not running in the development container, so the in-process cache
  fallback is what gets exercised. The Redis path is written but has only been
  exercised through the fallback branch.
- The worker service starts and idles. Docking is Phase 6.
- No Reactome, GO, UniProt, AlphaFold, RCSB or PubChem adapter yet. Their hosts
  are verified reachable and their endpoints tested by hand (Phase 1), but only
  KEGG has an adapter.
- Identifier mapping (Module A) is not implemented, so the statistics engine
  currently has no route in front of it. That is the next task.

### Next recommended step

**Phase 4, Module A then B.** Build identifier mapping (symbols, Entrez,
Ensembl, UniProt → KEGG gene IDs, with ambiguous and unmapped entries reported
rather than dropped), then put the statistics engine behind a real endpoint:
`POST /api/v1/enrichment` taking a gene list and returning ranked pathways.
Phase 3's remaining frontend work can follow, since the Overview page and the
shell already prove the frontend/backend connection works.

---

## Session 1 — 2026-12-25 — Phase 1: inspection and planning

Read both conference abstracts. Inspected the project directory: no existing
code, a greenfield build. Verified the toolchain (Python 3.13, Node 22,
PostgreSQL 16, Docker, 4 cores, no GPU).

Found that the development container blocked **every** bioinformatics API the
project depends on; requested and received network access for ten hosts, then
verified each endpoint live:

- KEGG: 373 human pathways, 40,087 gene-to-pathway links, KGML v0.7.2
- UniProt: P04637 → P53_HUMAN with sequence
- AlphaFold: AF-P04637-F1, model version 6
- RCSB PDB: 1TUP, 2.2 Å
- PubChem: `PUGREST.ServerBusy` first call, correct data on retry
- Reactome: v99

Tested docking feasibility: `vina` pip package fails to build, official static
binary runs. Tested RDKit and Meeko: both install as wheels.

Deliverable: `plan/ARCHITECTURE_AND_ROADMAP.md` — architecture, module
boundaries, the KEGG licensing constraint, compute budget, nine milestones, MVP
definition and validation plan.

---

## Module D — Protein Structure Analysis (Phase 5)

### What was implemented

The pathway-to-protein hop that completes the MVP loop, and the protein
structure module itself. A user can now go from a list of gene IDs all the way
to a 3D structure without leaving the application or copying an identifier by
hand:

    gene list -> mapping -> enrichment -> pathway map -> click a gene
              -> UniProt identity + RCSB structures + AlphaFold model -> 3D

**The scientific point of this module is one distinction**: a structure that
was *measured* and a structure that was *computed* are different kinds of
evidence. They are never merged into one ranking, never share a colour, and
never appear without a label saying which they are.

### Files created

- `backend/app/adapters/structures.py` — RCSB PDB and AlphaFold DB adapters,
  the `StructureSummary` type (whose `kind` field has no default), and
  `fetch_coordinates`.
- `backend/app/services/structure_service.py` — combines UniProt, RCSB and
  AlphaFold into one report; resolves an accession, gene symbol or KEGG gene ID.
- `backend/app/api/v1/routes/proteins.py` — `GET /proteins/{identifier}` and
  `GET /structures/{kind}/{id}/coordinates`.
- `backend/tests/unit/test_structures.py` — 17 tests on identifier validation
  and the evidence-kind boundary.
- `backend/tests/unit/test_structure_service.py` — 8 tests on ranking and on
  honesty when something is missing.
- `frontend/src/components/viz/StructureViewer.tsx` — 3Dmol.js viewer.
- `frontend/src/pages/ProteinStructure.tsx` — Module D page.
- `frontend/src/types/3dmol.d.ts` — narrow type declaration for 3Dmol.

### Files modified

- `backend/app/adapters/base.py` — `fetch` now accepts an absolute URL, so a
  source that serves metadata and files from different hosts still goes
  through one retry/timeout/User-Agent path.
- `backend/app/api/v1/router.py` — mounts the proteins router.
- `frontend/src/api/client.ts` — protein types, `fetchProtein`,
  `coordinatesUrl`.
- `frontend/src/App.tsx` — `/proteins` now renders the real page.
- `frontend/src/pages/PathwayExplorer.tsx` — gene nodes link to the protein
  page; a complex links each of its member genes separately.
- `frontend/src/pages/OmicsAnalysis.tsx` — "View map" per enriched pathway.
- `tailwind.config.ts` — tinted badge backgrounds for the evidence colours.

### Design decisions, with reasons

**Coordinates are served by our backend, not fetched by the browser.** Both
hosts allow cross-origin reads, so the browser *could* fetch them. Module F
will dock a structure, and a docking result is only reproducible if the file
that was docked is the file the user looked at. One fetch path guarantees
that.

**Experimental structures are ranked by resolution; the prediction is always
last.** A prediction is not a low-scoring measurement, and sorting them into
one list would imply a comparison that cannot be made.

**The structure that opens first is the most complete one, not the sharpest.**
See "bugs found" below.

**We do not predict structures.** AlphaFold DB's existing models are
retrieved. The provider interface is shaped so another service could be added
without changing anything downstream.

### Tests performed

- 160 backend tests pass (was 135; 25 new).
- Live checks against all three services: UniProt P04637 (393 aa, 318 PDB
  cross-references), RCSB 1TUP (X-ray, 2.2 Å), AlphaFold AF-P04637-F1 (v6).
- Identifier resolution verified for all three accepted forms: `P04637`,
  `TP53` and `hsa:983` each resolve to the right protein.
- pLDDT confirmed present in the B-factor column of the retrieved file:
  3,060 atoms, range 32.78–98.69, mean 75.8.
- The whole hop driven in a real browser: pathway map -> click TP53 ->
  `/proteins?id=hsa%3A7157` -> "Cellular tumor antigen p53" with a rendered
  structure. No console errors, no failed requests.

**A real validation signal**: the AlphaFold model of p53 renders with its
DNA-binding domain in high-confidence blue and both termini in very-low
orange. That matches what is known about p53 — its transactivation domain and
C-terminus are intrinsically disordered. The colouring is reading genuine
per-residue confidence, not decoration.

### Bugs found and fixed

1. **AlphaFold's 400 vs 404.** A well-formed accession with no model returns
   404; a malformed one returns 400. Only 404 was handled, so a typo surfaced
   as "alphafold_db rejected the request (HTTP 400)". Accessions are now
   validated before the call.

2. **The sharpest structure of p53 is not a structure of p53.** The page
   opened 1AIE — 1.5 Å, and 31 of p53's 393 residues, the tetramerisation
   domain alone. It rendered as a single helix labelled "Cellular tumor
   antigen p53". A reader who did not check would come away with a false
   picture. Fixed by retrieving the modelled residue count, showing it as a
   column, and choosing the structure to *open* by coverage rather than
   resolution. p53 now opens 1H26: 1,092 residues at 2.24 Å. **Found by
   rendering the page and looking at it; no test would have caught this,
   because nothing was incorrect — it was misleading.**

3. **Cartoons rendered entirely grey.** 3Dmol's `colorscheme: 'ssPyMOL'` does
   not apply and fails silently. Confirmed by sampling pixels out of the
   rendered canvas (every non-background bucket had r≈g≈b), not by guessing.
   Replaced with per-chain colouring, which is more informative anyway: 1H26
   is a five-chain complex, and that was invisible before.

4. **react-router-dom carried two advisories** (one high: open redirect via
   backslash in `<Link>`). Pre-existing, unrelated to this module. Upgraded
   6.28 → 7.18.8; typecheck and build clean, audit now reports zero.

### Scientific limitations

- Only the first 8 PDB entries per protein are retrieved, and the interface
  says so when more exist. A protein with 318 entries is not fully surveyed.
- Gene symbols resolve through UniProt's reviewed entries only; an unreviewed
  protein will not be found by symbol.
- AlphaFold models contain no ligands, cofactors, metals or waters, and
  represent one conformation. This is stated on every prediction in the
  interface, because docking into one without knowing it produces confident
  nonsense.
- `mean_plddt` is deliberately left null: AlphaFold's API does not report it,
  and a summary number computed by us would not be theirs. The viewer colours
  by the real per-residue values instead.

### Remaining

- Modules E (ligand), F (docking), G (dashboard), H (reports).
- Reactome and Gene Ontology sources (currently refused, never substituted).
- Ensembl identifier mapping (recognised, unsupported).

### Next recommended step

Module E, ligand analysis: PubChem search and RDKit descriptors. It is the
remaining input that Module F needs, and PubChem's behaviour under load is
already handled by the adapter's retry logic.

---

## Scope reduction, easier setup, and Module E (Ligand Analysis)

### Scope decision

The project owner chose to **stop at five modules**: omics input, pathway
enrichment, pathway explorer, protein structure, ligand analysis. Molecular
docking (F), the research dashboard (G) and report export (H) are cut.

Docking and reports have been **removed from the navigation entirely** rather
than left as placeholders. A navigation item that leads nowhere is the same
problem as a button that only looks functional. The Documentation page states
what is not included and why, and the data model keeps its docking tables so
the work is not foreclosed.

Note for the abstracts: they mention docking, so that claim needs softening to
"designed to extend to molecular docking".

### Easier setup: SQLite by default

The application previously required PostgreSQL, which meant a student could
not run it without installing and configuring a database server first.

- New `app/models/types.py` defines `JSONColumn`, which is JSONB on
  PostgreSQL and JSON on SQLite. No model knows which database it is on.
- `database_url` now defaults to `sqlite:///./omics_platform.db`.
- `create_tables_if_missing()` creates the schema on startup **for SQLite
  only**. Doing this on PostgreSQL would bypass Alembic and hide schema drift.
- PostgreSQL remains fully supported via `DATABASE_URL`; docker-compose is
  unchanged.
- New `START_HERE.md`: two terminals, no Docker, Windows and Unix instructions.

Verified from scratch: deleted the database file, started the server, all 9
tables created, an analysis round-tripped through the API.

**A side benefit.** The test suite used to monkey-patch `JSONB.__visit_name__`
globally and restore it in a `finally`, purely to make PostgreSQL types
compile on SQLite. `JSONColumn` makes that unnecessary, so the shared mutable
state is gone. Confirmed `JSONB.__visit_name__` is untouched after a full run.

### Module E: Ligand Analysis

**Files created**: `app/adapters/pubchem.py`, `app/services/ligand_service.py`,
`app/api/v1/routes/ligands.py`, `tests/unit/test_ligand_service.py`,
`frontend/src/pages/LigandAnalysis.tsx`, `frontend/src/pages/Documentation.tsx`.

**The key design decision**: descriptors are **computed locally with RDKit**,
not taken from PubChem, and the RDKit version is recorded with every result.
Two reasons. A descriptor without the software version behind it is not
reproducible, and we cannot state the version PubChem used. And keeping both
sets is a free correctness check — if our molecular weight disagrees with
PubChem's by more than a gram per mole, the interface says so rather than
quietly preferring one.

Input type is inferred: a bare number is a CID, a string with structural
punctuation is SMILES, anything else is a name.

**Tests** (26 new, 186 total). Reference values are published properties, not
this code's own output: aspirin C9H8O4 / 180.16, caffeine C8H10N4O2 / 194.19
with zero H-bond donors, imatinib 493.6. Lipinski is tested against
**ciclosporin**, an approved oral drug that violates the rule — a drug-likeness
filter that calls every real drug drug-like is not testing anything.

### Bugs found and fixed

1. **An empty SMILES returned zeros for every descriptor.** RDKit parses `""`
   as a valid molecule with no atoms, so `compute_descriptors("")` succeeded
   and reported molecular weight 0. That is fabricated data for a molecule
   that does not exist — the one thing the rules forbid. Now rejected
   explicitly, in both the descriptor and drawing paths. Caught by a test
   written before the code was run.

2. **A valid structure became unanalysable when PubChem was down.** The
   fallback that reads an unrecognised name as SMILES only caught "not found",
   not "service unreachable", so `CCO` failed outright during a PubChem
   outage even though RDKit could analyse it locally. Now both are caught, and
   a service failure is re-raised if the local path does not apply, because
   "the service is down" and "no such compound" are different facts.

3. **A Python exception class name leaked into the interface** — users saw
   "(UpstreamUnavailableError)". Now logged, not displayed.

4. **The sidebar still advertised docking** and the footer still said
   "Phase 2". Both found by looking at the rendered page.

5. **An unidentified structure used its own SMILES as a page heading**, which
   reads as though that string were the compound's name. Now "Unidentified
   structure" with an explanation.

### An honest note on PubChem

Throughout this session PubChem returned `PUGREST.ServerBusy` to every
request — for over forty minutes, across retries spaced up to two minutes
apart. This is very likely the shared datacenter IP this container runs on
being rate-limited; it should work normally from a personal machine.

**The name and CID lookup paths are therefore implemented but not yet verified
against a live successful response.** The SMILES path is fully verified, and
the failure handling was verified thoroughly, because the outage exercised it
continuously. This is recorded here rather than glossed over, and should be
the first thing re-checked when running locally.

### Remaining

- Verify PubChem name/CID lookup against a live response.
- Settings page is still a placeholder.
- Reactome, Gene Ontology and Ensembl support remain unimplemented and are
  refused explicitly rather than substituted.

---

## Settings page (the last placeholder)

`Settings` was the only remaining placeholder. It is now a real page, and
deliberately not a preferences page: every control on it changes which
pathways come out significant.

**Files**: `frontend/src/lib/SettingsContext.tsx`,
`frontend/src/pages/Settings.tsx`; `OmicsAnalysis.tsx` and `api/client.ts`
modified to consume and send the values.

Two parameters the API had always accepted were **never exposed by the
interface**: `background_mode` and the pathway size limits. They were silently
taking server defaults. They are now chosen by the user and sent explicitly
with each request, which matters because the background set changes every
p-value and the size limits are applied before multiple-testing correction.

Organism and significance threshold remain editable on the Omics Analysis
page, but they now write to the same store, so the two pages can never
disagree about what the next run will use.

Settings are merged over the defaults when loaded, not used directly: a value
stored by an older version of the app must not leave a field undefined and
send `undefined` into an enrichment request.

**Verified in a browser**: changed organism and background mode, reloaded,
confirmed both persisted, and confirmed the Omics Analysis page picked up the
change. No console errors.

### Note on Python version support

The target machine runs Python 3.15.2. Checked PyPI directly rather than
assuming: RDKit 2026.9.3 publishes `cp315` `win_amd64` wheels, so the
chemistry module installs on that version. No second Python install needed.
