# Omics Structure Platform

An integrated web platform linking KEGG-based pathway enrichment with protein
structure analysis and molecular docking, for accessible interpretation of
omics data.

Developed for **THRIVE 2027 – Global Summit on Research, Innovation &
Healthcare Transformation**, track *Omics Technologies & Systems Biology*.

> **Development status: Phase 2 of 8.** The enrichment statistics engine and the
> KEGG adapter are implemented and tested against live KEGG data. The remaining
> modules are not built, and the interface says so on every unbuilt page rather
> than showing sample data. See `DEVELOPMENT_LOG.md` for exactly what works.

---

## What this is

The workflow the platform implements, end to end:

```
Omics data → Identifier mapping → Pathway enrichment → Pathway visualisation
  → Protein identification → Structure retrieval → Ligand analysis
  → Molecular docking → Integrated report
```

The contribution is the **linkage**: a gene list reaches a docking pose without
the researcher leaving the tool or re-typing an identifier. No individual
module out-performs the established tool for that job, and the platform does not
claim it does.

Full architecture, risk analysis and roadmap: `plan/ARCHITECTURE_AND_ROADMAP.md`.

---

## Scientific commitments

These are enforced in code, not just stated here.

- **Enrichment statistics are genuinely computed**, not looked up. A
  hypergeometric over-representation test with Benjamini-Hochberg FDR
  correction, implemented in `app/services/enrichment/statistics.py` as pure
  functions, with 25 unit tests including hand-derived reference values.
- **The background set is recorded on every run.** A p-value without its
  background is not reproducible. `EnrichmentRun` stores the background mode,
  its size, the size filters, the correction method and the source version.
- **Experimental and predicted structures are never shown as equivalent.**
  `StructureRef.kind` has exactly two values and is not nullable, so a structure
  cannot be stored without saying which it is.
- **No fabricated results, ever.** When a dependency is missing or a source is
  unreachable, the API returns a structured error naming the cause. There is no
  code path that substitutes plausible-looking data for a failure.
- **Docking scores are labelled for what they are**: scoring-function estimates
  in kcal/mol, not measured binding affinities and not evidence of therapeutic
  effect.

---

## Quick start

### With Docker (recommended)

```bash
cp .env.example .env
docker compose up --build
```

Then open:
- Application: http://localhost:5173
- API documentation: http://localhost:8000/docs
- Deployment status: http://localhost:8000/api/v1/health/capabilities

### Without Docker

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
export DATABASE_URL="postgresql+psycopg://omics:omics@localhost:5432/omics"
alembic upgrade head
uvicorn app.main:app --reload

# Frontend, in a second terminal
cd frontend
npm install
npm run dev
```

### Network access

The platform calls public bioinformatics APIs directly. In a restricted network
these hosts must be reachable:

```
rest.kegg.jp            www.kegg.jp              rest.uniprot.org
alphafold.ebi.ac.uk     data.rcsb.org            files.rcsb.org
search.rcsb.org         pubchem.ncbi.nlm.nih.gov reactome.org
current.geneontology.org
```

No API keys are needed. Every source used is public and keyless.

---

## Checking what actually works

`GET /api/v1/health/capabilities` reports the real state of every dependency —
database, cache, AutoDock Vina, RDKit, Meeko, Biopython — with a plain-language
reason when something is unavailable. The frontend reads it at startup and
disables what is genuinely missing instead of offering a button that fails.

```bash
curl -s localhost:8000/api/v1/health/capabilities | python -m json.tool
```

---

## Tests

```bash
cd backend && pytest -q          # 53 tests, no network or database required
cd frontend && npm run lint      # TypeScript strict mode
```

The test suite runs offline. External API responses are replayed from recorded
fixtures in `tests/integration/`, because a test that fails when KEGG is busy
is a weather report, not a test.

A separate script reproduces the scientific controls against the **live** KEGG
API:

```bash
python scripts/validate_enrichment.py
```

It runs a positive control (20 genes drawn from one pathway, which must rank
that pathway first) and a negative control (200 random genes, which must yield
nothing significant after FDR correction). Results from the most recent run are
in `DEVELOPMENT_LOG.md`.

---

## Project layout

```
backend/app/services/    the biology: statistics, mapping, docking, reports
backend/app/adapters/    one module per external database, sharing cache+retry
backend/app/api/v1/      HTTP routes; translation only, no science
backend/app/models/      SQLAlchemy ORM, including full provenance fields
frontend/src/pages/      the nine primary sections
frontend/src/api/        the single place the browser talks to the backend
plan/                    architecture and roadmap
docs/limitations.md      scientific caveats and data provenance
```

The browser never calls KEGG, PubChem or any other external database directly.
All external traffic goes through the backend, which gives one place for
caching, retrying and rate limiting, and keeps the platform's request signature
out of client-side code.

---

## Data sources and licensing

| Source | Used for | Licence |
|---|---|---|
| [KEGG](https://www.kegg.jp) | Pathways, KGML, gene-to-pathway links, ID conversion | Academic use; **restrictions apply** |
| [Reactome](https://reactome.org) | Pathway enrichment cross-reference | CC0 |
| [Gene Ontology](https://geneontology.org) | GO term enrichment | CC BY 4.0 |
| [UniProt](https://www.uniprot.org) | Sequence, annotation, ID mapping | CC BY 4.0 |
| [RCSB PDB](https://www.rcsb.org) | Experimental structures | Public domain |
| [AlphaFold DB](https://alphafold.ebi.ac.uk) | Predicted structures, pLDDT | CC BY 4.0 |
| [PubChem](https://pubchem.ncbi.nlm.nih.gov) | Compound lookup | Public domain |
| [RDKit](https://www.rdkit.org) | Computed descriptors, 2D depiction | BSD |
| [AutoDock Vina 1.2.5](https://github.com/ccsb-scripps/AutoDock-Vina) | Docking | Apache 2.0 |
| [Mol\*](https://molstar.org) | 3D visualisation | MIT |

**KEGG is not open data.** It is free to access for academic use through the
REST API, but bulk download requires a subscription, redistribution is
restricted, and pathway map images and KGML carry copyright
(<https://www.kegg.jp/kegg/legal.html>). This platform therefore caches KEGG
responses for hours rather than mirroring them, and renders its own SVG from
KGML coordinates instead of serving KEGG's map images. Read the terms before
deploying this publicly.

---

## Limitations

See `docs/limitations.md`. In short: this is a research and teaching tool.
Enrichment results depend on the background set chosen and on annotation that
changes between KEGG releases. Predicted structures are predictions. Docking
scores are estimates from a scoring function and do not demonstrate binding.
