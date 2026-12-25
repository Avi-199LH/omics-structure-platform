# Integrated Omics, Pathway, Structure & Docking Platform
## Phase 1 — Project inspection, architecture and development roadmap

Working name: **PathoDock** (placeholder — rename freely)
Date: 2026-12-25
Author of plan: Claude (thread: *Plan integrated omics and docking platform*)
Requested by: Avinash Pandey, B.Tech Biotechnology (2nd year), Lovely Professional University

---

## 0. What Phase 1 covered

| Step | Status |
|---|---|
| Read both abstracts | Done |
| Inspect project directory for existing code | Done — **no existing code** |
| Identify existing dependencies | Done — see §2 |
| Prepare system architecture | §3 |
| Define module boundaries | §4 |
| Development roadmap | §7 |
| Identify external API dependencies | §5 — **all tested live, see §5.1** |

**No application code has been written yet.** That begins in Phase 2, on your go-ahead.

---

## 1. What the two abstracts actually commit us to

Both documents describe the same project. The THRIVE 2027 form is the formal
submission (Poster, track: *Omics Technologies & Systems Biology*); the KEGG
abstract is a fuller version of the same science.

The scientific claim we must be able to defend on a poster is narrow and
specific. Extracted from the METHODS paragraph, the platform must:

1. Accept **gene, protein or metabolite lists** from transcriptomic, proteomic
   or metabolomic experiments.
2. **Map them to KEGG pathways**, cross-referencing Reactome, Gene Ontology
   and other public databases.
3. **Rank enriched pathways** and display them as **interactive maps** with
   **exportable reports**.
4. From any enriched pathway, open **key proteins in a structure viewer**,
   retrieve **experimental or predicted** structures, **analyse ligand
   properties**, and **run molecular docking**.
5. Be validated by **comparison with established pathway tools on public
   datasets**, plus a usability study.

Two consequences follow, and they shape every decision below.

**(a) The novelty is the linkage, not any single module.** Nothing here
out-performs DAVID, g:Profiler, Enrichr, PDBe or AutoDock on its own. The
contribution the abstract claims is that one continuous workflow carries a
gene list all the way to a docking pose without the user leaving the tool or
re-typing identifiers. So the integration spine (§4.9) is the product. A set
of nine good-but-disconnected pages would not satisfy the abstract.

**(b) "Comparison with established pathway tools" is a hard numeric promise.**
If our enrichment p-values do not match g:Profiler or DAVID on the same input
and the same background, the poster's validation section fails. This is why
§4.2 insists on genuinely computed statistics with an explicitly recorded
background set, and why §9 makes concordance testing a first-class milestone
rather than an afterthought.

---

## 2. Project inspection — current state

**Cloud workspace** (`/mnt/project-files/`, shared by this project):

```
KEGG Pathway Platform Conference Abstract v2.docx   10.3 KB
THRIVE_2027_Abstract_Submission.docx               28.1 KB
uploads/                                            (empty)
plan/ARCHITECTURE_AND_ROADMAP.md                    (this file)
```

There is **no existing source code, no repository, no dependency manifest and
no database**. This is a greenfield build. Development rule 9 ("do not
overwrite existing project files without inspecting them") therefore has
nothing to protect yet — but see the open question in §11 about whether a
partial project already exists in your local `PycharmProjects` folder.

**Build machine available to this session** (verified):

| Tool | Version | Note |
|---|---|---|
| Python | 3.13.18 | |
| Node.js | 22.24.0 | npm 10.9.9 |
| Docker | 29.10.2 | Compose available |
| PostgreSQL client | 16.16 | server via Docker |
| CPU | 4 cores | **no GPU** — see §6 |
| RAM | 15 GB | |
| Disk | 61 GB free | |
| Bioinformatics packages | none installed | clean slate |

**Your machine**: Windows x64, `desktop-9pgf2gc`. No folder is connected to
this thread yet. Relevant because Windows changes two things: Docker needs
WSL2, and AutoDock Vina's Linux binary will only run inside a container or
WSL. Addressed in §6.4.

---

## 3. System architecture

### 3.1 The shape of the system, in plain terms

Think of the platform as **four layers**, each only talking to the one below it.

```
┌──────────────────────────────────────────────────────────────────────┐
│  1. BROWSER — React + TypeScript                                     │
│     Nine pages. Draws tables, charts, pathway maps, 3D structures.    │
│     Holds no biology logic. Asks the API for everything.              │
└───────────────────────────────┬──────────────────────────────────────┘
                                │  HTTPS / JSON  (and Server-Sent Events
                                │                 for job progress)
┌───────────────────────────────┴──────────────────────────────────────┐
│  2. API — Python + FastAPI                                           │
│     Validates input, owns the science, decides what is a real result  │
│     and what is "unavailable". Returns JSON. Never blocks on docking. │
└──────┬──────────────────────┬──────────────────────┬─────────────────┘
       │                      │                      │
┌──────┴────────┐  ┌──────────┴──────────┐  ┌────────┴────────────────┐
│ 3a. POSTGRES  │  │ 3b. CACHE + QUEUE   │  │ 3c. WORKER              │
│ Analyses,     │  │ Redis: HTTP cache   │  │ Long jobs: enrichment    │
│ jobs, results,│  │ for external APIs,  │  │ on big lists, structure  │
│ provenance    │  │ job queue           │  │ prep, AutoDock Vina runs │
└───────────────┘  └─────────────────────┘  └────────┬────────────────┘
                                                      │
┌─────────────────────────────────────────────────────┴────────────────┐
│  4. EXTERNAL DATA — KEGG · Reactome · GO · UniProt · AlphaFold DB ·   │
│     RCSB PDB · PubChem.  Reached only through one adapter per source. │
└──────────────────────────────────────────────────────────────────────┘
```

### 3.2 Why this shape, and not something simpler

**Why separate the frontend from the backend at all?** Because the science
needs Python. RDKit, Biopython, GSEApy and AutoDock Vina have no browser
equivalent. The browser cannot compute a hypergeometric p-value over 40,000
gene-pathway links or parse an mmCIF file at acceptable speed. So the biology
lives in Python and the browser becomes a presentation layer. This also
satisfies rule 11 (no secrets in frontend code): the browser never talks to
KEGG or PubChem directly, so no credential or tool-identifying header is ever
exposed, and we get one place to cache and rate-limit.

**Why a worker and a queue rather than just computing in the request?** A
docking run takes minutes; an HTTP request that takes minutes will be killed
by any proxy, and the UI would freeze. Your master prompt already requires
this ("Docking should run through a backend job system rather than blocking
the web interface"). The rule we will hold to: **any operation that can exceed
~5 seconds returns a `job_id` immediately**, and the browser polls or
subscribes for progress. Docking, large enrichment runs and structure
preparation all go through the queue; everything else answers directly.

**Why PostgreSQL and not SQLite?** Mostly for the job table. Two processes
(API and worker) write to it concurrently, which is exactly where SQLite's
single-writer lock hurts. Postgres also gives us real `JSONB` columns, which
matter because enrichment results and docking parameters are nested documents
we want to query ("show me every analysis that used an FDR cut-off of 0.05").

**Why Redis is doing two different jobs.** It is the job broker *and* the
HTTP cache for external APIs. The cache is not an optimisation, it is a
courtesy requirement: KEGG, PubChem and UniProt are free public services that
ask clients not to hammer them. Caching a KEGG pathway list for 24 hours turns
a hundred user analyses into one upstream request. PubChem already returned
`PUGREST.ServerBusy` during our test (§5.1), which is exactly the failure the
cache and a retry-with-backoff are there to absorb.

### 3.3 One decision I recommend changing from your brief

Your brief suggests **GSEApy**. I recommend we **implement the
over-representation statistics ourselves** (`scipy.stats.hypergeom` +
Benjamini–Hochberg, roughly 60 lines) and treat GSEApy as an optional
*cross-check* dependency rather than the engine.

The technical reason: GSEApy's `enrichr` function is a client for the Enrichr
web service, and its `enrich`/offline path wants gene-set files in GMT format.
Neither gives us what the abstract needs — a transparent calculation over a
**KEGG background we fetched and version-stamped ourselves**. If a reviewer at
THRIVE asks "what was your background set, and how many genes were in it?",
we must be able to answer precisely. With our own implementation the answer is
in the provenance record. With a hosted service, the background is whatever
that service chose, on whatever date, and our §9 concordance test degrades
from a validation into a tautology.

The hypergeometric test is also genuinely simple, and you will understand your
own tool better for having it written out. I will explain the statistics in
full when we build Module B.

Everything else in your stack I agree with, and will use as specified.

---

## 4. Module boundaries

Each module is a **FastAPI router + a service layer + a frontend page**. The
service layer is where biology lives; the router only translates HTTP. This
split is what makes the modules independently testable — we can unit-test
enrichment with no web server running at all.

### 4.1 Module A — Omics input
*Boundary:* turns messy human input into a clean, deduplicated, **mapped**
identifier set, and nothing more.

Accepts gene symbols, Entrez/NCBI gene IDs, Ensembl IDs, UniProt accessions,
KEGG compound IDs; CSV/TXT upload or pasted list. Output is a persisted
`InputSet` with, for each submitted token: the original string, the resolved
canonical ID, the mapping source, and a status of `mapped`, `ambiguous`,
`unmapped` or `duplicate`.

*Why it matters biologically:* identifier chaos is the single largest source of
silent error in pathway analysis. Gene symbols are not stable (`MARCH1` became
`MARCHF1`), Excel famously converts `SEPT2` to a date, and one symbol can map
to several Entrez IDs. A tool that quietly drops 20% of the input produces
enrichment results that look fine and are wrong. So **unmapped identifiers are
reported prominently, never hidden** — and the mapping rate goes into the
report (§4.8) and the poster.

### 4.2 Module B — Enrichment engine
*Boundary:* given a mapped gene set and a chosen background, returns ranked
pathways with honest statistics. Knows nothing about proteins or structures.

For each pathway: overlap count, pathway size, background size, raw
hypergeometric p-value, BH-adjusted q-value, fold enrichment, and the actual
overlapping gene symbols. Sources: KEGG, Reactome, GO (BP/MF/CC).

*The biology:* over-representation analysis asks one question — if I had drawn
*k* genes at random from a universe of *N*, how surprised should I be that *x*
of them fall in a pathway of size *n*? The hypergeometric distribution answers
exactly that. Because we ask it 373 times for human KEGG alone, some pathway
will look significant by chance; Benjamini–Hochberg controls the resulting
false discovery rate. We display raw and adjusted values side by side, as your
brief requires, because they answer different questions.

*The hard requirement, restated:* the background set is a parameter, not a
constant. Default = all genes annotated in the chosen source; optional =
user-supplied (e.g. all genes detected on their array). These give different
p-values, and the tool must say which was used.

### 4.3 Module C — Pathway explorer
*Boundary:* renders one pathway, highlights the user's genes, and emits
"protein X was clicked" events. Does not fetch structures itself.

Built from **KGML** (KEGG's XML description of a map: nodes, coordinates,
relations) rendered as an interactive SVG overlay. Zoom, pan, click-through.
*Licensing constraint — read §5.2.*

### 4.4 Module D — Protein structure
*Boundary:* UniProt accession in; sequence, metadata, and a ranked list of
available structures out.

Experimental structures from RCSB PDB, predicted from AlphaFold DB, sequence
and annotation from UniProt. 3D rendering with **Mol\*** (my recommendation
over 3Dmol.js: it is the viewer RCSB and PDBe themselves ship, it reads
mmCIF natively, and it can colour by B-factor, which is how AlphaFold stores
pLDDT confidence).

*Non-negotiable display rule:* experimental and predicted structures are never
shown as equivalent. Experimental entries carry method and resolution;
AlphaFold models carry a pLDDT confidence colouring and a visible "computational
prediction" label. Your brief says this, the abstract implies it, and it is
also simply true — a 2.2 Å crystal structure and a predicted model are
different kinds of evidence.

We do **not** implement structure prediction. We retrieve AlphaFold DB's
existing models, as your brief instructs. The adapter interface is written so
a future predictor can be added as another provider.

### 4.5 Module E — Ligand analysis
*Boundary:* compound identifier or SMILES in; descriptors and a 2D depiction out.

PubChem for lookup by name/CID; **RDKit** for computed descriptors (MW, LogP,
H-bond donors/acceptors, rotatable bonds, TPSA, ring count, Lipinski
violations) and for 2D structure rendering. Descriptors computed locally by
RDKit are labelled as such and distinguished from PubChem's own reported
values, because they are not always identical (XLogP3 vs RDKit MolLogP use
different models).

### 4.6 Module F — Molecular docking
*Boundary:* a prepared receptor + a prepared ligand + a grid box in; a job, and
then poses with binding affinities, out.

AutoDock Vina as a subprocess; Meeko for ligand preparation (SMILES →
3D conformer → PDBQT); receptor preparation strips waters/heteroatoms and
assigns the needed atom types. Binding-site selection either from a chosen
co-crystallised ligand's centroid or manual box coordinates.

*Honesty requirements, which your brief states and I am restating because they
are the easiest thing to get wrong:* no fabricated scores, ever. If
preparation fails, if the structure is unsuitable, or if the worker is
unavailable, the UI says so explicitly. And every result carries the standing
caveat: **a Vina score is a scoring-function estimate, not a measured binding
affinity and not evidence of therapeutic effect.** Scores are in kcal/mol and
are comparable between poses of one docking run, only loosely between ligands,
and not at all across different receptors or software versions.

### 4.7 Module G — Dashboard
*Boundary:* read-only aggregate over one analysis session. Counts, status,
history, and navigation links between related entities. No computation.

### 4.8 Module H — Report generator
*Boundary:* serialises one analysis to PDF and CSV.

Carries input dataset, parameters (including background set and FDR cut-off),
mapping results with the unmapped list, enrichment tables, structure sources
with PDB/AlphaFold IDs and versions, ligand descriptors, docking results and
parameters, data-source citations with **retrieval dates and database
versions**, and software versions. This module is what makes the work
reproducible, and reproducibility is the difference between a demo and a
research tool.

### 4.9 The integration spine
The modules above are nodes; this is the edge set. It is implemented as an
`AnalysisSession` aggregate in Postgres plus a small set of linking services:

```
InputSet ──map──> Genes ──enrich──> Pathway
                                      │
                      pathway → KEGG genes → UniProt accessions
                                      ↓
                                   Protein ──> Structures (PDB | AlphaFold)
                                      │                     │
                                      │                     └─ co-crystal ligands
                                      ↓                              ↓
                                   Ligand (PubChem/SMILES) ──────> Docking job
                                      │                              │
                                      └──────────────────────────────┘
                                                   ↓
                                            Report (§4.8)
```

Concretely: clicking an enriched pathway must pre-populate the protein module
with that pathway's gene products, and selecting a protein must pre-populate
docking's receptor field. Every hop carries the `analysis_id`, so the report
can reconstruct the whole chain. **If a milestone would ship a module without
its spine connection, the connection ships in the same milestone.**

---

## 5. External API dependencies

### 5.1 All seven tested live, today

Your session's network initially blocked every one of these. You approved the
host allowlist, and I then verified each endpoint actually responds:

| Source | Endpoint tested | Result |
|---|---|---|
| **KEGG** | `rest.kegg.jp/info/kegg` | Live — release reported, pathway DB dated 2026-12-23 |
| KEGG | `/list/pathway/hsa` | **373 human pathways** |
| KEGG | `/link/pathway/hsa` | **40,087 gene→pathway links** — this is our background set |
| KEGG | `/conv/hsa/ncbi-geneid:7157` | `ncbi-geneid:7157 → hsa:7157` — ID mapping works |
| KEGG | `/get/hsa04110/kgml` | KGML v0.7.2 XML returned — Module C is feasible |
| **UniProt** | `/uniprotkb/P04637.json` | `P53_HUMAN`, name, gene, sequence |
| **AlphaFold** | `/api/prediction/P04637` | `AF-P04637-F1`, **model version 6**, PDB + CIF URLs |
| **RCSB PDB** | `/core/entry/1TUP` | p53–DNA complex, **2.2 Å** |
| **PubChem** | aspirin CID 2244 | First call: `PUGREST.ServerBusy`. **Retry: MW 180.16, XLogP 1.2, 1 HBD, SMILES** |
| **Reactome** | `/data/database/version` | **v99** |
| Gene Ontology | `current.geneontology.org` | host allowed |

That PubChem failure on the first attempt is the most useful thing in the
table. It is not a fluke to be ignored — it is the normal behaviour of a busy
public API, and it is why every adapter gets retry-with-exponential-backoff and
a cache before we build anything on top.

No API keys are required for any of these. Nothing needs to be kept secret,
which simplifies deployment considerably.

### 5.2 KEGG licensing — the one real legal constraint

KEGG is free to access for academic use through the website and REST API, but
**it is not open data**. Bulk download via FTP requires a paid academic
subscription, redistribution is restricted, and the pathway map images and
KGML carry copyright. The terms are at <https://www.kegg.jp/kegg/legal.html>
and we should both read them before the tool is shown publicly.

What this means for the build, practically:

- **Fetch on demand and cache briefly** (hours, not months). Do not build and
  ship a mirror of KEGG. A short-lived cache for performance is ordinary API
  courtesy; a redistributable copy is not.
- **Do not host KEGG map images.** Render our own SVG from KGML coordinates,
  and link out to the KEGG map for the official rendering. This is also the
  better engineering choice, because our own SVG can be interactive and theirs
  is a flat picture.
- **Cite KEGG properly** in the report and the UI, with retrieval date and
  release, which §4.8 already does.
- If this ever becomes a hosted public service rather than an academic
  demonstration, the licensing question must be revisited first.

Reactome (CC0), GO (CC BY), UniProt (CC BY), RCSB (public domain), AlphaFold
DB (CC BY) and PubChem (public domain) are all permissive, so KEGG is the only
source needing care. One architectural consequence: **Reactome and GO should be
first-class, not decorative**, so the platform still has a defensible
enrichment story if KEGG terms ever constrain us.

### 5.3 Rate limits and manners
Every adapter sends a descriptive, non-identifying `User-Agent`, respects
`Retry-After`, backs off exponentially, and caps concurrency. KEGG's `/link`
and `/list` endpoints return large payloads, so those are fetched once per day
and cached, not per request. We will not put your name or email in outbound
request headers.

---

## 6. Technical risks and computational requirements

Ordered by how likely they are to hurt, highest first.

### 6.1 Docking is the hard part — and it is already solved, mostly
**Tested today:** the `vina` **pip package fails to build** (no wheel; it needs
Boost and SWIG from source). But the **official static binary runs fine**:
`AutoDock Vina v1.2.5` from the ccsb-scripps GitHub release executes on this
machine, and `meeko 0.9.0` installs cleanly as a wheel.

So the design is: **ship the Vina binary in the worker's Docker image and call
it as a subprocess.** Not the Python bindings. This avoids a fragile source
build, pins an exact reproducible version for the report, and isolates docking
from the API process entirely.

Remaining docking risk is scientific, not technical: **receptor preparation is
where docking runs go wrong.** Missing side chains, alternate conformations,
bound cofactors, protonation states and whether to keep structural waters all
change results. An AlphaFold model in particular has no ligand, no cofactors
and often a low-confidence disordered region that may sit in the binding site.
Mitigation: prefer experimental structures as receptors; warn clearly when
docking into a predicted model; record every preparation choice in the report;
and in the UI, show *why* a box was placed where it was.

### 6.2 Compute budget
| Operation | Cost | Where it runs |
|---|---|---|
| ID mapping, 100 genes | < 2 s | API, cached |
| KEGG background fetch | ~10 s, once/day | Worker, cached |
| Enrichment, 500 genes × 3 sources | 1–3 s | API |
| KGML parse + SVG render | < 1 s | API, cached |
| Structure fetch + Mol\* render | 1–5 s | API + browser |
| RDKit descriptors | < 100 ms | API |
| **Vina docking, exhaustiveness 8, 20×20×20 Å box** | **1–5 min on 4 cores** | **Worker** |
| Vina, large box or exhaustiveness 32 | 15–40 min | Worker |

**No GPU is needed.** Vina is CPU-only, and AlphaFold models are downloaded,
not computed. 4 cores and 15 GB RAM are adequate; docking throughput is the
only thing that would benefit from more cores. Practical cap for a demo:
one docking job at a time, exhaustiveness 8, box ≤ 25 Å, with the UI stating
the expected wait. Queue depth limits prevent a single user from saturating
the worker.

### 6.3 Scientific-credibility risks
- **Enrichment that does not match established tools** — mitigated by §9's
  concordance testing against g:Profiler/DAVID on public datasets, run early
  rather than at the end.
- **Identifier drift** — gene symbols change; we map to stable accessions
  internally and display symbols only as labels.
- **Species assumptions** — KEGG is species-specific (`hsa`, `mmu`, …). The
  organism must be an explicit user choice, never a silent default, or every
  downstream number is meaningless.
- **Over-claiming in the UI** — the standing caveat in §4.6 appears next to
  docking output, not buried in documentation.

### 6.4 Environment risks
- **Windows + Linux Vina binary.** Your machine is Windows; the Vina binary we
  tested is Linux x86-64. Docker Desktop with the WSL2 backend solves this, and
  Docker Compose is the deployment target anyway. Worth confirming WSL2 is
  enabled on `desktop-9pgf2gc` before Phase 6.
- **Network allowlist.** Now configured for this session's environment. A
  fresh environment or a different machine will need the same ten hosts; this
  will be documented in the README.
- **Public-API availability.** Any of the seven can be down on demo day. Every
  module must degrade gracefully and say which source failed — and the demo
  dataset in §9 should be runnable from cache.

---

## 7. Milestones

Eight phases, as your brief sets out. I have attached a realistic size to each
and named the deliverable that proves it works.

| # | Milestone | Proof it works | Rough size |
|---|---|---|---|
| **M1** | Repo skeleton, Docker Compose, FastAPI + React both serving, health check green, CI running | `docker compose up` → both apps reachable; `/health` returns 200 | Small |
| **M2** | Backend foundation: DB models, migrations, validation, logging, error envelope, OpenAPI docs | Tests pass; `/docs` lists routes; a bad request returns a structured error | Small–medium |
| **M3** | Frontend foundation: nine-page shell, navigation, API client, loading/error/empty states, design system | Click every nav item; every page talks to a real endpoint | Medium |
| **M4** | **Module A + B — the scientific core.** ID mapping, KEGG/Reactome/GO adapters, hypergeometric ORA, BH correction, enrichment table and chart | Upload a public gene list → ranked pathways with p and q values that **match g:Profiler** | **Large — the critical one** |
| **M5** | Module C — KGML pathway explorer with input genes highlighted and clickable nodes | Click an enriched pathway → interactive map → click a gene → lands on Module D | Medium–large |
| **M6** | Module D + E — UniProt/RCSB/AlphaFold retrieval, Mol\* viewer with pLDDT colouring, PubChem + RDKit descriptors | View 1TUP and AF-P04637 side by side, clearly labelled; get aspirin's descriptors | Medium–large |
| **M7** | **Module F — docking.** Worker, queue, Vina in image, Meeko prep, grid box UI, pose viewer | Submit a real docking job → watch progress → see poses in Mol\* → download PDBQT | **Large — the risky one** |
| **M8** | Module G + H + integration spine fully wired; PDF/CSV reports with full provenance | Run the whole chain end-to-end, export the PDF, check every number traces back | Medium |
| **M9** | Validation (§9), test suite, deployment docs, README, DEVELOPMENT_LOG, example datasets | Concordance figures for the poster; green test suite; a stranger can install it | Medium |

M4 and M7 are where the project succeeds or fails. The rest is scaffolding
around them — necessary scaffolding, but scaffolding.

---

## 8. Minimum viable product

**The MVP is M1 → M4 → a thin slice of M6.**

That is: *upload a gene list, get correctly computed KEGG/Reactome/GO
enrichment, click a pathway, see its proteins, open one in a 3D viewer, export
a CSV.*

Why this is the right cut:

- It demonstrates the **linkage claim** — omics → pathway → protein → structure
  — which is the abstract's actual contribution. A gene list that reaches a
  rotating 3D structure in four clicks tells the whole story.
- Its statistics are **verifiable against published tools**, so the poster has
  real validation content even if docking is still in progress. The THRIVE
  abstract already says "Results: not applicable at this stage", so honest
  work-in-progress is expected and acceptable.
- It depends on **no fragile infrastructure** — no worker, no queue, no Vina,
  no PDBQT preparation. Everything in it answers in seconds.

Docking (M7) is the **differentiator, not the MVP.** It is the slowest and most
failure-prone module, and attempting it before the spine exists is the single
most likely way to end up with an impressive-looking tool that produces numbers
nobody should trust. It gets built properly, after the foundation holds.

If time runs short before the conference, the fallback is: MVP complete and
solid, docking module present with real preparation and a clearly-labelled
"docking backend not provisioned in this deployment" state. That is an honest
poster. Fabricated scores would not be.

---

## 9. Validation plan

Set up in M4, reported in M9.

**Datasets** (public, citable, reproducible):
- A GEO differential-expression gene list with a well-known answer — e.g. a
  TP53-pathway or cell-cycle-dominated signature, where the expected enriched
  pathways are known in advance.
- A small curated positive control: a hand-picked set of 20 genes all drawn
  from one KEGG pathway. If that pathway is not the top hit with a tiny
  q-value, the engine is broken. This test is cheap and catches most bugs.
- A negative control: 200 random genes. Should yield **no** significant
  enrichment after FDR correction. A tool that finds significance in noise is
  worse than no tool.

**Checks:** identifier-mapping accuracy against UniProt/NCBI ground truth;
p-value and rank concordance with g:Profiler and DAVID (report Spearman
correlation of ranks and overlap of the top 20); hypergeometric implementation
verified against `scipy` reference values and hand-worked examples; structure
retrieval verified against known PDB metadata; RDKit descriptors checked
against PubChem's reported values with discrepancies explained; docking
reproducibility tested by re-running with a fixed seed and by re-docking a
co-crystallised ligand back into its own structure (**redocking RMSD < 2 Å is
the standard sanity check** — if we cannot reproduce a known pose, our
preparation pipeline is wrong).

Every run records database versions, retrieval dates, parameters and software
versions, as §4.8 requires.

---

## 10. Initial file structure

```
omics-structure-platform/
├── README.md
├── DEVELOPMENT_LOG.md
├── docker-compose.yml
├── .env.example
├── .gitignore
│
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── migrations/
│   ├── tests/
│   │   ├── unit/            # statistics, parsers, descriptors — no network
│   │   ├── integration/     # adapters against recorded fixtures
│   │   └── fixtures/        # captured API responses, so tests run offline
│   └── app/
│       ├── main.py
│       ├── config.py
│       ├── database.py
│       ├── logging_conf.py
│       ├── errors.py                 # one error envelope for the whole API
│       ├── models/                   # SQLAlchemy ORM
│       │   ├── analysis.py  input_set.py  enrichment.py
│       │   └── protein.py   ligand.py     docking_job.py
│       ├── schemas/                  # Pydantic request/response contracts
│       ├── api/v1/
│       │   ├── router.py
│       │   └── routes/
│       │       ├── health.py    omics.py      enrichment.py
│       │       ├── pathways.py  proteins.py   ligands.py
│       │       ├── docking.py   dashboard.py  reports.py
│       ├── services/                 # ← the biology lives here
│       │   ├── id_mapping.py
│       │   ├── enrichment/
│       │   │   ├── statistics.py     # hypergeometric + BH, pure functions
│       │   │   ├── background.py     # background set construction
│       │   │   └── runner.py
│       │   ├── pathway_render.py     # KGML → interactive SVG model
│       │   ├── structure_service.py
│       │   ├── ligand_service.py
│       │   ├── docking/
│       │   │   ├── receptor_prep.py  ligand_prep.py
│       │   │   ├── grid_box.py       vina_runner.py
│       │   │   └── parse_results.py
│       │   ├── linkage.py            # ← the integration spine (§4.9)
│       │   └── report/
│       │       ├── pdf_builder.py    csv_builder.py  provenance.py
│       ├── adapters/                 # one file per external source
│       │   ├── base.py               # cache, retry, backoff, UA — shared
│       │   ├── kegg.py      reactome.py   gene_ontology.py
│       │   ├── uniprot.py   rcsb.py       alphafold.py
│       │   └── pubchem.py
│       └── workers/
│           ├── queue.py  tasks.py
│
├── frontend/
│   ├── Dockerfile  package.json  vite.config.ts  tailwind.config.ts
│   └── src/
│       ├── main.tsx  App.tsx  routes.tsx
│       ├── api/                      # generated-ish typed client + hooks
│       ├── components/
│       │   ├── layout/     # Shell, Sidebar, TopBar
│       │   ├── feedback/   # Loading, ErrorState, EmptyState, JobProgress
│       │   ├── data/       # DataTable, StatTile, ProvenanceBadge
│       │   └── viz/        # EnrichmentChart, PathwayMap, MolstarViewer,
│       │                   # Molecule2D, PoseViewer
│       ├── pages/          # Overview, OmicsAnalysis, PathwayExplorer,
│       │                   # ProteinStructure, LigandAnalysis,
│       │                   # MolecularDocking, Reports, Documentation,
│       │                   # Settings
│       └── lib/
│
├── data/
│   └── examples/                     # public datasets for reproducible tests
└── docs/
    ├── architecture.md  api.md  science.md  deployment.md
    └── limitations.md                # provenance + scientific caveats
```

Two things to notice, because they are deliberate.

`services/enrichment/statistics.py` holds **pure functions** — numbers in,
numbers out, no database, no network. That is what lets us unit-test the
science properly and verify it against `scipy` and hand calculations.

`tests/fixtures/` holds **captured API responses**, so the test suite runs
with the network off. Tests that depend on KEGG being up are not tests, they
are a weather report.

---

## 11. Open questions before Phase 2

1. **Does a partial project already exist on your machine?** I can see a
   `PycharmProjects` folder on `desktop-9pgf2gc` but no folder is connected to
   this thread. If there is existing code, say so and I will ask for access and
   inspect it before writing anything — development rule 9.
2. **Where should the code live?** No GitHub repository is attached to this
   project. I would recommend one, so work is versioned and reviewable. I can
   create a private repo, or build in the shared project folder, or write
   straight to your machine.
3. **Organism scope for the MVP** — human (`hsa`) only to start, with the
   selector built but populated later? That is what I would recommend.
4. **Project name** — "PathoDock" is my placeholder.

None of these block me. If you just say "go", I will start Phase 2 with a
private GitHub repo, human-only MVP scope, and a fresh build assuming no
existing code.

---

## 12. Data sources to cite

| Source | Use | Licence |
|---|---|---|
| KEGG | Pathways, KGML, gene→pathway, ID conversion | Academic use; **restrictions apply** — §5.2 |
| Reactome | Pathway enrichment cross-reference | CC0 |
| Gene Ontology | GO term enrichment | CC BY 4.0 |
| UniProt | Protein sequence, annotation, ID mapping | CC BY 4.0 |
| RCSB PDB | Experimental structures | Public domain |
| AlphaFold DB (EMBL-EBI / DeepMind) | Predicted structures, pLDDT | CC BY 4.0 |
| PubChem (NCBI) | Compound lookup, reported properties | Public domain |
| RDKit | Computed molecular descriptors, 2D depiction | BSD |
| AutoDock Vina 1.2.5 | Docking | Apache 2.0 |
| Mol\* | 3D structure visualisation | MIT |

---

*End of Phase 1. No application code written. Awaiting go-ahead for Phase 2.*
