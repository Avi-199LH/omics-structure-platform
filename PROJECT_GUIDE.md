# Project guide: how to understand and explain this project

Read this once, do the demo once, and you can present the project.

## In 30 seconds

> "Experiments often give biologists a long list of genes, but a list does not
> explain anything. My project takes that list, finds which biological pathways
> the genes belong to, checks statistically that this is not just chance, and
> then shows the proteins in 3D. It also looks up small molecules and checks
> whether they look like oral drugs. Normally you would use several separate
> websites for this. My project connects them in one place."

## The problem it solves

Suppose you compare cancer cells with normal cells and 200 genes behave
differently. You now want to know:

1. What do these genes do together?
2. Is that pattern real, or luck?
3. What do their proteins look like?
4. What are the properties of a molecule that interests me?

Good free databases answer each question, but you have to copy names from one
website to the next. This project joins the steps.

## Words you need

| Word | Simple meaning |
|---|---|
| Omics | Studying many genes or proteins at once |
| Pathway | A group of genes that work together on one job, e.g. cell division |
| Enrichment | A pathway appears in your list more than chance predicts |
| p-value | How likely an overlap this large would be by chance alone |
| q-value | The p-value corrected for testing many pathways |
| Ligand | A molecule that binds a protein; many drugs are ligands |
| PDB structure | A protein shape measured in a laboratory |
| AlphaFold model | A protein shape predicted by a computer |

## The five modules

**1. Identifier mapping.** One gene can have several names. TP53 is `TP53` as a
symbol, `7157` at NCBI, `hsa:7157` in KEGG and `P04637` in UniProt. This step
matches what you typed to one KEGG ID, and tells you what it could not match.

**2. Pathway enrichment.** Tests every KEGG pathway against your genes. This is
the main science in the project; see the worked example below.

**3. Pathway explorer.** Draws the pathway and highlights your genes.

**4. Protein structure.** Shows the protein in 3D, clearly marked as
*experimental* (PDB) or *predicted* (AlphaFold).

**5. Ligand analysis.** Type a molecule name. It gets the structure from PubChem
and calculates weight, LogP and other properties using RDKit. It then checks
Lipinski's rule of five:

- molecular weight not above 500
- LogP not above 5
- hydrogen-bond donors not above 5
- hydrogen-bond acceptors not above 10

## The statistics, with real numbers

The app's example list has 20 cell-division genes. For the KEGG pathway
"Cell cycle":

| | |
|---|---|
| Genes with any KEGG pathway | 9,498 |
| Genes in Cell cycle | 158 |
| Genes in our list | 20 |
| Our genes in Cell cycle | 20 |

By chance we would expect 20 × 158 ÷ 9,498 = **0.33** genes. We found **20**.
That is 20 ÷ 0.333 = about **60 times** more than expected. The q-value is about
2.8 × 10⁻³⁴, so chance is not a reasonable explanation.

This list was *chosen* from cell-cycle genes, so it is a check that the tool
works, not a discovery. Say this before an examiner does. KEGG gets updated, so
your numbers may change slightly.

**Which test?** The hypergeometric test. It is like drawing 20 balls from a bag
of 9,498 where 158 are red, and asking how likely it is to get this many reds.

**Why correct the p-value?** We test hundreds of pathways. At a cut-off of 0.05,
about 5 in every 100 could look significant by luck. The Benjamini–Hochberg
method corrects for this and gives the q-value.

## How the code fits together

```
Browser (React) → Backend (Python, FastAPI) → KEGG, UniProt, PDB, AlphaFold, PubChem
                          ↓
                   SQLite file (saved analyses)
```

The **frontend** is what you see. The **backend** fetches data and does the
calculations. If you read only one code file, read
`backend/app/services/enrichment/statistics.py`.

## Five-minute demo

1. **Omics Analysis:** load the example genes and click **Map identifiers**.
   "First it recognises the genes."
2. Click **Run enrichment**. "Cell cycle is first, as it should be."
3. Click **View map**. "These are my genes on the pathway."
4. Click the **TP53** box, scroll down, then click **View protein structure**.
   Under **Predicted model**, click **Show in 3D**. "This is the
   predicted shape of the whole p53 protein." Do not say this about `1H26`, the
   entry that opens first; see the questions below. (Boxes holding several genes show one
   **Structures for...** button per gene instead.)
5. **Ligand Analysis:** type `aspirin`. Weight is 180.16 with no Lipinski
   violations.

Try the demo shortly before presenting. It needs internet, and the first lookup
is slower than later ones. Keep screenshots as a backup.

## Questions you may be asked

**What is new here?**
The connection between the steps. The databases and statistical methods already
exist, and I do not claim to beat specialist tools.

**Did you create the data?**
No. It comes live from public databases. My project connects and analyses it.

**How do you know the results are right?**
Two checks. Genes picked from the cell-cycle pathway put Cell cycle first. In a
recorded check, 200 random genes gave no significant pathway. There are also
automated tests.

**What is the background set, and why does it matter?**
It is all the genes that could have been picked. Changing it changes the
p-value, so the app reports it.

**Experimental or predicted structure: which is better?**
Experimental ones are measured, so I prefer them where they exist. AlphaFold is
useful when there is none, but its low-confidence regions should not be trusted.

**Why does the first TP53 structure show several proteins?**
PDB entry `1H26` is mostly two other proteins, CDK2 and cyclin A, holding a
small 11-residue piece of p53. The app opens the entry with the most residues,
which is not always the best view of your protein. Always read the entry title.

**If a molecule passes Lipinski's rule, is it a drug?**
No. It only looks similar to known oral drugs. It says nothing about whether it
works or is safe, and some approved drugs break the rule.

**Does it do molecular docking?**
No. I kept the project to five modules I can explain. Docking is future work.

**Did you use AI to build it?**
Answer truthfully, and follow your college's rules on declaring it. Then show
that you understand the method; the worked example above is the best place to
start.

## Limitations to admit

- Results depend on how complete KEGG is.
- Pathways share genes, so several related ones often appear together.
- Molecule properties are calculated estimates, not measurements.
- It needs internet, and it is not for medical decisions.

## Easy things to edit yourself

| To change | Open |
|---|---|
| Text on the home page | `frontend/src/pages/Overview.tsx` |
| Example gene list | `EXAMPLE_GENES` in `frontend/src/pages/OmicsAnalysis.tsx` |
| Colours | `frontend/tailwind.config.ts` |
| Names in the sidebar | `frontend/src/lib/nav.ts` |

Save the file and the browser updates by itself while the app is running.
