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

## What it looks like

Every screenshot below is a real run against the live databases. Nothing in
them is typed in by hand.

### Pathway enrichment

Twenty known cell-cycle genes go in. Cell cycle comes out on top at
q = 2.8 × 10⁻³⁴, with 20 of the pathway's 158 genes matched where chance
predicts 0.333 — a 60-fold enrichment. 37 of 364 pathways are significant.

![Enrichment results: a bar chart of the top 15 pathways, a results table with
overlap, fold, p and q columns, and a provenance panel](docs/images/enrichment.png)

The provenance panel at the bottom is the part that matters for a report. It
records the KEGG version (588 entries, 2026/12/23), the background set and its
size (9,498 genes), the statistical test, the correction method and the
retrieval time. A q-value without those numbers cannot be compared with
anything.

### Protein structure

p53 from AlphaFold DB, coloured by pLDDT — the model's own confidence in each
residue.

![The AlphaFold model of p53 in cartoon view, with a blue core and orange
tails, above a table of experimental PDB structures](docs/images/protein-structure.png)

This picture is a small validation in itself. The DNA-binding core is blue
(very high confidence) and both tails are orange (very low), which matches
what is known from experiment: the ends of p53 are intrinsically disordered.
The model was not told that.

Below it are the experimental structures from RCSB PDB. The one opened by
default is the **most complete**, not the sharpest, because a 1.5 Å fragment
covering 31 of 393 residues is not a picture of the protein.

### Ligand analysis

A compound is looked up in PubChem, then its properties are computed locally
with RDKit.

![The 2D structure of a compound drawn from its
SMILES](docs/images/ligand-structure.png)

![A table of molecular descriptors: molecular weight, logP, hydrogen-bond
donors and acceptors, TPSA and others](docs/images/ligand-descriptors.png)

Each descriptor says where it came from and what it means, and the RDKit
version is recorded, because a computed number without the software version
that produced it cannot be reproduced.

### Not shown

The pathway map is deliberately missing from this README. The app draws it
from KEGG's data, and KEGG's licence allows academic use but not
redistribution, so it is not published here. Run the app to see it.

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
