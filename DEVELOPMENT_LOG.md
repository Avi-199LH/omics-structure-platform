# Development log

A running record of what has been built, what was tested, what broke and what
comes next. Updated at the end of every working session.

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
