/**
 * Module E: Ligand Analysis.
 *
 * A ligand is a small molecule that binds a protein; most drugs are ligands.
 * This page identifies one from a name, a PubChem CID or a SMILES string, and
 * reports the molecular properties that decide whether it behaves like a drug.
 *
 * Every descriptor shown is computed on our server by RDKit, and the page
 * states the RDKit version that produced them. PubChem's own values are shown
 * separately rather than merged, so the two can be compared.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  analyseLigand,
  type ApiError,
  type LigandDescriptors,
  type LigandResponse,
} from '../api/client'
import { EmptyState, ErrorState, Loading } from '../components/feedback/States'

const EXAMPLES = [
  { label: 'aspirin', hint: 'by name' },
  { label: '2244', hint: 'by PubChem CID' },
  { label: 'imatinib', hint: 'a kinase inhibitor' },
  { label: 'CC(=O)Oc1ccccc1C(=O)O', hint: 'by SMILES' },
]

export default function LigandAnalysis() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [query, setQuery] = useState(searchParams.get('q') ?? '')
  const [result, setResult] = useState<LigandResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)

  const load = useCallback(async (value: string) => {
    const trimmed = value.trim()
    if (!trimmed) return
    setLoading(true)
    setError(null)
    setResult(null)
    try {
      setResult(await analyseLigand(trimmed))
    } catch (err) {
      setError(asApiError(err))
    } finally {
      setLoading(false)
    }
  }, [])

  const autoLoaded = useRef<string | null>(null)
  useEffect(() => {
    const q = searchParams.get('q')
    if (!q || autoLoaded.current === q) return
    autoLoaded.current = q
    setQuery(q)
    void load(q)
  }, [searchParams, load])

  function run(value: string) {
    autoLoaded.current = value.trim()
    setSearchParams(value.trim() ? { q: value.trim() } : {})
    void load(value)
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-xl font-semibold text-navy-900">Ligand Analysis</h1>
        <p className="mt-1 max-w-3xl text-sm text-navy-600">
          Identify a small molecule and compute its molecular descriptors.
          Compounds are looked up in PubChem; every descriptor shown is computed
          here with RDKit, so the software version behind each number is known.
        </p>
      </header>

      <form
        onSubmit={(e) => {
          e.preventDefault()
          run(query)
        }}
        className="rounded-lg border border-navy-200 bg-white p-4"
      >
        <label htmlFor="ligand-query" className="block text-sm font-medium text-navy-800">
          Compound name, PubChem CID or SMILES
        </label>
        <div className="mt-2 flex flex-wrap gap-2">
          <input
            id="ligand-query"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="aspirin"
            className="min-w-[16rem] flex-1 rounded border border-navy-300 px-3 py-2 font-mono text-sm focus:border-accent-500 focus:outline-none focus:ring-1 focus:ring-accent-500"
          />
          <button
            type="submit"
            disabled={loading || !query.trim()}
            className="rounded bg-accent-600 px-4 py-2 text-sm font-medium text-white hover:bg-accent-700 disabled:opacity-50"
          >
            {loading ? 'Analysing…' : 'Analyse ligand'}
          </button>
        </div>
        <p className="mt-2 text-xs text-navy-500">
          Try{' '}
          {EXAMPLES.map((example, i) => (
            <span key={example.label}>
              {i > 0 && ', '}
              <button
                type="button"
                onClick={() => {
                  setQuery(example.label)
                  run(example.label)
                }}
                className="font-mono text-accent-600 underline"
                title={example.hint}
              >
                {example.label}
              </button>
            </span>
          ))}
          .
        </p>
      </form>

      {loading && <Loading what="PubChem, then computing descriptors" />}
      {error && <ErrorState error={error} onRetry={() => void load(query)} />}
      {!loading && !error && !result && (
        <EmptyState message="No ligand analysed yet. Enter a compound name, a PubChem CID or a SMILES string above." />
      )}

      {result && (
        <>
          {result.notes.length > 0 && (
            <ul className="space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
              {result.notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          )}

          <div className="grid gap-4 lg:grid-cols-[minmax(0,420px)_1fr]">
            <Structure2D result={result} />
            <Identity result={result} />
          </div>

          <DescriptorTable descriptors={result.descriptors} />
          <DrugLikeness result={result} />

          {result.pubchem && Object.keys(result.pubchem.properties).length > 0 && (
            <PubChemComparison result={result} />
          )}
        </>
      )}
    </div>
  )
}

function Structure2D({ result }: { result: LigandResponse }) {
  // The SVG is rendered inside an <img> via a data URL rather than injected
  // into the DOM. An <img> never executes script, so even though this SVG
  // comes from our own server, a structure string a user typed can never
  // become executable markup on the page.
  const src = `data:image/svg+xml;base64,${btoa(
    unescape(encodeURIComponent(result.svg_2d)),
  )}`
  return (
    <section className="rounded-lg border border-navy-200 bg-white p-4">
      <h2 className="text-sm font-semibold text-navy-900">2D structure</h2>
      <img
        src={src}
        alt={`2D chemical structure of ${result.pubchem?.name ?? result.query}`}
        className="mx-auto mt-2 max-w-full"
      />
      <p className="mt-2 break-all font-mono text-[11px] text-navy-500">
        {result.descriptors.canonical_smiles}
      </p>
      <p className="mt-1 text-xs text-navy-500">
        Drawn by RDKit from {result.structure_source}.
      </p>
    </section>
  )
}

function Identity({ result }: { result: LigandResponse }) {
  const p = result.pubchem
  return (
    <section className="rounded-lg border border-navy-200 bg-white p-4">
      <h2 className="text-lg font-semibold text-navy-900">
        {/* An unidentified structure has no name, and showing its SMILES as a
            title reads as though that string were the compound's name. */}
        {p?.name ?? 'Unidentified structure'}
      </h2>
      {!p && (
        <p className="mt-0.5 text-xs text-navy-500">
          Not matched to a PubChem entry. Everything below is derived from the
          structure itself.
        </p>
      )}
      {p?.iupac_name && (
        <p className="mt-0.5 text-xs italic text-navy-500">{p.iupac_name}</p>
      )}

      <dl className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-3">
        <Fact label="Formula" value={result.descriptors.molecular_formula} />
        <Fact
          label="Molecular weight"
          value={`${result.descriptors.molecular_weight.toFixed(2)} g/mol`}
        />
        <Fact label="PubChem CID" value={p ? String(p.cid) : 'not identified'} />
      </dl>

      {p?.inchikey && (
        <p className="mt-3 break-all font-mono text-[11px] text-navy-500">
          InChIKey {p.inchikey}
        </p>
      )}

      {p && (
        <a
          className="mt-3 inline-block text-xs text-accent-600 underline"
          href={p.url}
          target="_blank"
          rel="noreferrer noopener"
        >
          PubChem entry
        </a>
      )}

      {result.alternative_cids.length > 0 && (
        <p className="mt-3 text-xs text-navy-500">
          Other PubChem entries match this name:{' '}
          {result.alternative_cids.map((cid, i) => (
            <span key={cid}>
              {i > 0 && ', '}
              <a
                className="font-mono text-accent-600 underline"
                href={`https://pubchem.ncbi.nlm.nih.gov/compound/${cid}`}
                target="_blank"
                rel="noreferrer noopener"
              >
                {cid}
              </a>
            </span>
          ))}
          .
        </p>
      )}
    </section>
  )
}

function DescriptorTable({ descriptors }: { descriptors: LigandDescriptors }) {
  const rows: { label: string; value: string; note: string }[] = [
    {
      label: 'Molecular weight',
      value: `${descriptors.molecular_weight.toFixed(3)} g/mol`,
      note: 'Average mass. Large molecules cross membranes poorly.',
    },
    {
      label: 'Exact mass',
      value: `${descriptors.exact_mass.toFixed(4)} Da`,
      note: 'Monoisotopic mass, as used in mass spectrometry.',
    },
    {
      label: 'LogP',
      value: descriptors.logp.toFixed(3),
      note: 'Predicted oil/water partition. Computed estimate, not measured.',
    },
    {
      label: 'H-bond donors',
      value: String(descriptors.hbd),
      note: 'Each makes specific contacts, but costs energy to desolvate.',
    },
    {
      label: 'H-bond acceptors',
      value: String(descriptors.hba),
      note: 'As above.',
    },
    {
      label: 'Rotatable bonds',
      value: String(descriptors.rotatable_bonds),
      note: 'A flexible molecule pays an entropy penalty when it binds.',
    },
    {
      label: 'TPSA',
      value: `${descriptors.tpsa.toFixed(2)} Å²`,
      note: 'Polar surface area. Correlates with gut and blood-brain transit.',
    },
    { label: 'Heavy atoms', value: String(descriptors.heavy_atoms), note: 'Non-hydrogen atoms.' },
    {
      label: 'Rings',
      value: `${descriptors.rings} (${descriptors.aromatic_rings} aromatic)`,
      note: 'Rings give a molecule a defined shape.',
    },
    {
      label: 'Formal charge',
      value: String(descriptors.formal_charge),
      note: 'Net charge of the structure as drawn.',
    },
  ]

  return (
    <section>
      <h2 className="text-sm font-semibold text-navy-900">Molecular descriptors</h2>
      <p className="mb-2 mt-0.5 text-xs text-navy-500">
        Computed with {descriptors.computed_with}. Recorded because a descriptor
        without the software version that produced it cannot be reproduced.
      </p>
      <div className="overflow-x-auto rounded-lg border border-navy-200 bg-white">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-navy-200 bg-navy-50 text-left text-xs uppercase tracking-wide text-navy-500">
              <th className="px-3 py-2 font-medium">Property</th>
              <th className="px-3 py-2 font-medium">Value</th>
              <th className="px-3 py-2 font-medium">What it means</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.label} className="border-b border-navy-100 last:border-0">
                <td className="px-3 py-2 text-navy-800">{row.label}</td>
                <td className="whitespace-nowrap px-3 py-2 font-mono text-xs tabular-nums text-navy-900">
                  {row.value}
                </td>
                <td className="px-3 py-2 text-xs text-navy-500">{row.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function DrugLikeness({ result }: { result: LigandResponse }) {
  const violations = result.descriptors.lipinski_violations
  const t = result.lipinski_thresholds
  return (
    <section className="rounded-lg border border-navy-200 bg-white p-4">
      <h2 className="text-sm font-semibold text-navy-900">
        Lipinski's rule of five
      </h2>
      <p className="mt-1 text-xs leading-relaxed text-navy-600">
        A rough filter summarising what orally administered drugs have
        historically looked like: molecular weight under {t.max_molecular_weight},
        LogP under {t.max_logp}, at most {t.max_hbd} hydrogen-bond donors and{' '}
        {t.max_hba} acceptors.{' '}
        <strong className="font-medium text-navy-800">
          It is a heuristic, not a law of chemistry.
        </strong>{' '}
        Many approved drugs violate it, and passing it says nothing about
        whether a molecule binds any particular protein.
      </p>

      {violations.length === 0 ? (
        <p className="mt-3 text-sm text-navy-800">
          This molecule violates none of the four thresholds.
        </p>
      ) : (
        <ul className="mt-3 space-y-1">
          {violations.map((v) => (
            <li key={v} className="flex items-start gap-2 text-sm text-navy-800">
              <span aria-hidden className="mt-0.5 text-evidence-predicted">
                ◆
              </span>
              {v}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function PubChemComparison({ result }: { result: LigandResponse }) {
  const props = result.pubchem?.properties ?? {}
  return (
    <section>
      <h2 className="text-sm font-semibold text-navy-900">
        PubChem's own values, for comparison
      </h2>
      <p className="mb-2 mt-0.5 max-w-3xl text-xs text-navy-500">
        Shown separately rather than merged with ours. Keeping both is a free
        correctness check: if the two disagree, one of them has read the
        structure differently, and that appears as a note above.
      </p>
      <div className="overflow-x-auto rounded-lg border border-navy-200 bg-white">
        <table className="w-full text-sm">
          <tbody>
            {Object.entries(props).map(([key, value]) => (
              <tr key={key} className="border-b border-navy-100 last:border-0">
                <td className="px-3 py-1.5 text-xs text-navy-600">{key}</td>
                <td className="px-3 py-1.5 font-mono text-xs text-navy-900">
                  {String(value)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-navy-500">{label}</dt>
      <dd className="mt-0.5 text-sm font-medium text-navy-900">{value}</dd>
    </div>
  )
}

function asApiError(err: unknown): ApiError {
  if (err && typeof err === 'object' && 'message' in err) return err as ApiError
  return { name: 'ApiError', message: String(err), retryable: false } as ApiError
}
