/**
 * Documentation: what this platform does, how, and what it does not do.
 *
 * Written for the person presenting this work and for anyone evaluating it.
 * The limitations section is as prominent as the methods section on purpose:
 * a scientific tool that only advertises its strengths is not credible.
 */

import { useCapability } from '../lib/CapabilityContext'

export default function Documentation() {
  return (
    <div className="max-w-3xl space-y-8 pb-12">
      <header>
        <h1 className="text-xl font-semibold text-navy-900">Documentation</h1>
        <p className="mt-1 text-sm text-navy-600">
          What this platform computes, where every number comes from, and what
          it deliberately does not claim.
        </p>
      </header>

      <Section title="What problem this solves">
        <p>
          An omics experiment produces a list: a few hundred genes that changed
          between two conditions. The list alone answers nothing. To interpret
          it a researcher has to ask which biological processes those genes
          belong to, whether that overlap is more than coincidence, what the
          corresponding proteins look like in three dimensions, and whether any
          small molecule might act on them.
        </p>
        <p>
          Each of those questions has a good public database behind it, and
          they do not talk to each other. The usual workflow is four or five
          separate web tools with identifiers copied between them by hand,
          which is slow and loses the record of what was done.
        </p>
        <p>
          This platform runs that chain in one place and keeps the provenance:
          which database, which version, which date, which parameters.
        </p>
      </Section>

      <Section title="The workflow">
        <ol className="list-decimal space-y-2 pl-5">
          <li>
            <strong>Omics input.</strong> Paste or upload gene symbols, KEGG
            gene IDs, NCBI gene IDs or UniProt accessions. The type of each
            identifier is detected rather than asked for.
          </li>
          <li>
            <strong>Identifier mapping.</strong> Every identifier is resolved
            against KEGG and UniProt. Anything ambiguous is reported as
            ambiguous, with its candidates, rather than silently resolved to a
            guess.
          </li>
          <li>
            <strong>Pathway enrichment.</strong> An over-representation test
            against KEGG pathways, with multiple-testing correction.
          </li>
          <li>
            <strong>Pathway explorer.</strong> The pathway diagram, drawn from
            KEGG's own KGML description, with your genes highlighted.
          </li>
          <li>
            <strong>Protein structure.</strong> Click a gene to see its protein,
            its experimental structures from the PDB and its AlphaFold model in
            3D.
          </li>
          <li>
            <strong>Ligand analysis.</strong> Look up a small molecule and
            compute its molecular descriptors.
          </li>
        </ol>
      </Section>

      <Section title="How the statistics work">
        <p>
          Enrichment uses a <strong>hypergeometric test</strong>. The question
          it answers is: if I drew as many genes at random as you submitted,
          from the same background, how often would at least this many of them
          belong to this pathway by chance alone? A small p-value means the
          overlap is larger than chance comfortably explains.
        </p>
        <p>
          Because hundreds of pathways are tested at once, raw p-values are
          corrected using the <strong>Benjamini–Hochberg</strong> procedure,
          which controls the false discovery rate. The corrected value is the
          q-value, and it is the one to judge significance by. Pathways are
          filtered by size <em>before</em> correction, because the correction
          divides by the number of tests, so filtering afterwards would change
          the answer.
        </p>
        <p>
          <strong>The background set matters and is recorded with every run.</strong>{' '}
          A p-value computed against "all annotated human genes" and one
          computed against "the genes your platform actually measured" are
          different numbers for the same data. Every stored result keeps the
          four counts behind its p-value, so any result can be recomputed by
          hand from what is saved.
        </p>
      </Section>

      <Section title="Where the data comes from">
        <SourceTable />
        <p className="mt-3 text-xs">
          No database is bundled with this application. Every number is fetched
          live and cached briefly, and each result records its retrieval date.
        </p>
      </Section>

      <Section title="Experimental versus predicted structures">
        <p>
          This distinction is enforced everywhere in the interface, because
          conflating the two is the easiest way for a structural result to
          become misleading.
        </p>
        <p>
          An <strong>experimental</strong> structure was measured in a
          laboratory by X-ray crystallography, cryo-EM or NMR. It carries a
          method and usually a resolution in ångströms; lower is better.
        </p>
        <p>
          A <strong>predicted</strong> structure was computed from sequence by
          AlphaFold. It is often excellent, and where it is wrong it is not
          wrong at random: the low-confidence regions are the unreliable ones,
          which is why predictions are coloured by AlphaFold's own per-residue
          confidence (pLDDT) rather than uniformly. A predicted model contains
          no ligands, no cofactors, no metals and no water, and represents a
          single conformation.
        </p>
        <p>
          This platform does not run structure prediction. It retrieves
          AlphaFold DB's existing models.
        </p>
      </Section>

      <Section title="What this platform does not do">
        <ul className="list-disc space-y-2 pl-5">
          <li>
            <strong>Molecular docking.</strong> Cut from scope. Nothing here
            predicts whether a ligand binds a protein, and no binding score is
            shown anywhere. The data model keeps a place for docking so it can
            be added later.
          </li>
          <li>
            <strong>Report export.</strong> Cut from scope. Results can be read
            and copied from the interface; there is no PDF or CSV export.
          </li>
          <li>
            <strong>Reactome and Gene Ontology enrichment.</strong> Only KEGG
            is implemented. Selecting another source returns an explicit "not
            implemented" error rather than quietly substituting KEGG results.
          </li>
          <li>
            <strong>Ensembl identifiers.</strong> Recognised but not resolved.
            They are reported as unsupported rather than dropped.
          </li>
        </ul>
      </Section>

      <Section title="Limitations worth stating in a presentation">
        <ul className="list-disc space-y-2 pl-5">
          <li>
            Enrichment results are only as good as KEGG's annotation. A pathway
            that is poorly annotated for your organism cannot be found enriched,
            and absence of enrichment is not evidence of absence.
          </li>
          <li>
            Gene symbols are unstable over time. MARCH1 became MARCHF1; SEPT2
            became SEPTIN2 and is additionally corrupted into a date by
            spreadsheet software. Aliases can be ambiguous, and this platform
            reports them as ambiguous rather than picking one.
          </li>
          <li>
            Only the first eight PDB entries per protein are retrieved. A
            protein with hundreds of structures is not fully surveyed, and the
            interface says so when that applies.
          </li>
          <li>
            LogP and all other molecular descriptors are <em>computed
            estimates</em>, not measured values.
          </li>
          <li>
            Lipinski's rule of five is a heuristic describing what oral drugs
            have historically looked like. Many approved drugs violate it.
            Passing it says nothing about whether a molecule binds anything.
          </li>
        </ul>
      </Section>

      <Section title="Validation performed">
        <p>
          The enrichment engine was checked against live KEGG with two
          controls:
        </p>
        <ul className="list-disc space-y-2 pl-5">
          <li>
            <strong>Positive control.</strong> Twenty genes drawn from the
            human cell cycle pathway. Cell cycle ranks first, q = 2.8 × 10⁻³⁴,
            60-fold enrichment.
          </li>
          <li>
            <strong>Negative control.</strong> Two hundred randomly chosen
            genes. <strong>Zero</strong> pathways significant after correction,
            even though raw p-values reach 2.3 × 10⁻³. This is the more
            important result: a tool that finds structure in random data is
            worse than no tool.
          </li>
        </ul>
        <p>
          Molecular descriptors were checked against published values for
          aspirin, caffeine and imatinib. The drug-likeness filter was checked
          against ciclosporin, an approved oral drug that violates the rule, to
          confirm the thresholds are actually applied.
        </p>
      </Section>

      <Section title="Current deployment">
        <CapabilityList />
      </Section>

      <Section title="Citing the sources">
        <p className="text-xs leading-relaxed">
          If you present results from this platform, cite the databases, not
          the platform. KEGG: Kanehisa &amp; Goto, <em>Nucleic Acids Res</em>{' '}
          2000. UniProt: The UniProt Consortium, <em>Nucleic Acids Res</em>{' '}
          2023. RCSB PDB: Berman et al., <em>Nucleic Acids Res</em> 2000.
          AlphaFold: Jumper et al., <em>Nature</em> 2021; Varadi et al.,{' '}
          <em>Nucleic Acids Res</em> 2024. PubChem: Kim et al.,{' '}
          <em>Nucleic Acids Res</em> 2023. RDKit: open-source cheminformatics,{' '}
          rdkit.org. Include the retrieval date, which every result in this
          interface records.
        </p>
      </Section>
    </div>
  )
}

function SourceTable() {
  const sources = [
    {
      name: 'KEGG',
      used: 'Pathway definitions, gene sets, pathway diagrams',
      licence: 'Free for academic web access; not open data',
      note: 'Diagrams are drawn from KGML. KEGG\u2019s own map images are never reproduced.',
    },
    {
      name: 'UniProt',
      used: 'Protein identity, sequence, cross-references',
      licence: 'CC BY 4.0',
      note: 'Reviewed (Swiss-Prot) entries preferred over unreviewed (TrEMBL).',
    },
    {
      name: 'RCSB PDB',
      used: 'Experimental structures and metadata',
      licence: 'Public domain',
      note: 'Resolution and method shown for every entry.',
    },
    {
      name: 'AlphaFold DB',
      used: 'Predicted structures with pLDDT confidence',
      licence: 'CC BY 4.0',
      note: 'Models retrieved, never computed here.',
    },
    {
      name: 'PubChem',
      used: 'Compound identity and structure',
      licence: 'Public domain',
      note: 'Descriptors are computed locally by RDKit, not taken from PubChem.',
    },
  ]
  return (
    <div className="overflow-x-auto rounded-lg border border-navy-200 bg-white">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-navy-200 bg-navy-50 text-left text-xs uppercase tracking-wide text-navy-500">
            <th className="px-3 py-2 font-medium">Source</th>
            <th className="px-3 py-2 font-medium">Used for</th>
            <th className="px-3 py-2 font-medium">Licence</th>
          </tr>
        </thead>
        <tbody>
          {sources.map((s) => (
            <tr key={s.name} className="border-b border-navy-100 last:border-0">
              <td className="px-3 py-2 font-medium text-navy-900">{s.name}</td>
              <td className="px-3 py-2 text-xs text-navy-600">
                {s.used}
                <span className="mt-0.5 block text-navy-500">{s.note}</span>
              </td>
              <td className="px-3 py-2 text-xs text-navy-600">{s.licence}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function CapabilityList() {
  const database = useCapability('database')
  const chemistry = useCapability('chemistry')
  const cache = useCapability('cache')

  const rows = [
    { label: 'Database', state: database },
    { label: 'Chemistry (RDKit)', state: chemistry },
    { label: 'Cache', state: cache },
  ]

  return (
    <div className="space-y-2">
      <p className="text-xs text-navy-500">
        Read live from the backend. A feature that cannot run says so here
        instead of failing when you click it.
      </p>
      <ul className="space-y-1">
        {rows.map((row) => (
          <li key={row.label} className="flex items-start gap-2 text-sm">
            <span
              aria-hidden
              className={
                row.state?.available
                  ? 'text-evidence-experimental'
                  : 'text-evidence-unavailable'
              }
            >
              {row.state?.available ? '●' : '○'}
            </span>
            <span className="text-navy-800">
              {row.label}:{' '}
              <span className="text-navy-600">
                {row.state?.available ? 'available' : 'unavailable'}
              </span>
              {!row.state?.available && row.state?.reason && (
                <span className="mt-0.5 block text-xs text-navy-500">
                  {row.state.reason}
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h2 className="mb-2 text-base font-semibold text-navy-900">{title}</h2>
      <div className="space-y-3 text-sm leading-relaxed text-navy-700">
        {children}
      </div>
    </section>
  )
}
