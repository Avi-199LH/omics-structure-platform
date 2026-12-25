# Omics Structure Platform

A college bioinformatics project. You give it a list of genes; it tells you
which biological pathways they belong to, shows their proteins in 3D, and lets
you look up small molecules such as drugs.

Developed for **THRIVE 2027 – Global Summit on Research, Innovation &
Healthcare Transformation**, track *Omics Technologies & Systems Biology*.

- **To run it:** [START_HERE.md](START_HERE.md)
- **To understand and explain it:** [PROJECT_GUIDE.md](PROJECT_GUIDE.md)
- **What it cannot do:** [docs/limitations.md](docs/limitations.md)

## The five modules

```
Gene list → 1. Identifier mapping → 2. Pathway enrichment → 3. Pathway map
          → 4. Protein structure → 5. Ligand analysis
```

| Module | What it does | Data from |
|---|---|---|
| 1. Identifier mapping | Recognises the genes you typed | KEGG, UniProt |
| 2. Pathway enrichment | Tests which pathways appear more than chance predicts | KEGG |
| 3. Pathway explorer | Draws the pathway with your genes highlighted | KEGG |
| 4. Protein structure | Shows experimental and predicted 3D structures | RCSB PDB, AlphaFold DB |
| 5. Ligand analysis | Computes properties of a small molecule | PubChem, RDKit |

Molecular docking, report export, and Reactome/GO enrichment are **not**
included. They are possible future work.

## Built with

- **Backend:** Python, FastAPI, SciPy, RDKit, SQLite
- **Frontend:** React, TypeScript, Tailwind CSS, 3Dmol.js

```
backend/app/adapters/    one file per external database
backend/app/services/    the science: statistics, mapping, structures, ligands
backend/app/api/v1/      the web addresses the frontend calls
frontend/src/pages/      one file per page of the app
backend/tests/           automated tests
```

## Tests

From the `backend` folder, on Windows:

```powershell
.venv\Scripts\python.exe -m pip install -e ".[science,dev]"
.venv\Scripts\python.exe -m pytest -q
```

The tests use recorded responses, so they do not depend on KEGG being online.

## Data licences

UniProt and AlphaFold DB are CC BY 4.0; RCSB PDB and PubChem are public domain.
**KEGG is not open data.** It is free for academic use, but redistribution is
restricted, so this project draws its own diagrams and caches responses only
briefly. Read <https://www.kegg.jp/kegg/legal.html> before hosting it publicly.

This is a research and teaching tool, not a clinical one.
