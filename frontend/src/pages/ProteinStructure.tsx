/**
 * Module D: Protein Structure Analysis.
 *
 * Accepts a UniProt accession, a gene symbol or a KEGG gene ID, and shows the
 * protein's identity and sequence from UniProt alongside every structure
 * available for it: experimental entries from RCSB PDB and the predicted model
 * from AlphaFold DB.
 *
 * The two kinds are never blended. Experimental structures are listed first,
 * ranked by resolution; the prediction sits in its own section below, because
 * a prediction is a different kind of evidence and not a low-scoring
 * measurement.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  coordinatesUrl,
  fetchProtein,
  type ApiError,
  type ProteinResponse,
  type StructureSummary,
} from '../api/client'
import { EmptyState, ErrorState, Loading } from '../components/feedback/States'
import { KindBadge, StructureViewer } from '../components/viz/StructureViewer'

const EXAMPLES = ['P04637', 'CDK1', 'hsa:1017', 'EGFR']

export default function ProteinStructure() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [query, setQuery] = useState(searchParams.get('id') ?? '')
  const [protein, setProtein] = useState<ProteinResponse | null>(null)
  const [selected, setSelected] = useState<StructureSummary | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)

  const load = useCallback(async (identifier: string) => {
    const trimmed = identifier.trim()
    if (!trimmed) return
    setLoading(true)
    setError(null)
    setProtein(null)
    setSelected(null)
    try {
      const result = await fetchProtein(trimmed)
      setProtein(result)
      // The backend picks which structure to open: the most complete one,
      // not the sharpest. p53's sharpest entry covers 31 of its 393 residues,
      // and opening that would show a single helix and call it p53.
      setSelected(
        result.structures.find(
          (s) => s.external_id === result.default_structure_id,
        ) ??
          result.structures.find((s) => s.kind === 'experimental') ??
          result.structures[0] ??
          null,
      )
    } catch (err) {
      setError(asApiError(err))
    } finally {
      setLoading(false)
    }
  }, [])

  // Arriving from the pathway explorer with ?id=hsa:1017 loads immediately,
  // so a click on a pathway node lands on a filled-in page.
  const autoLoaded = useRef<string | null>(null)
  useEffect(() => {
    const id = searchParams.get('id')
    if (!id || autoLoaded.current === id) return
    autoLoaded.current = id
    setQuery(id)
    void load(id)
  }, [searchParams, load])

  function submit(event: React.FormEvent) {
    event.preventDefault()
    autoLoaded.current = query.trim()
    setSearchParams(query.trim() ? { id: query.trim() } : {})
    void load(query)
  }

  const experimental = protein?.structures.filter((s) => s.kind === 'experimental') ?? []
  const predicted = protein?.structures.filter((s) => s.kind === 'predicted') ?? []

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-xl font-semibold text-navy-900">Protein Structure</h1>
        <p className="mt-1 max-w-3xl text-sm text-navy-600">
          Identity and sequence from UniProt, experimental structures from the RCSB
          Protein Data Bank, and the predicted model from AlphaFold DB. Experimental
          and predicted structures are labelled throughout and never presented as
          equivalent.
        </p>
      </header>

      <form onSubmit={submit} className="rounded-lg border border-navy-200 bg-white p-4">
        <label
          htmlFor="protein-query"
          className="block text-sm font-medium text-navy-800"
        >
          UniProt accession, gene symbol or KEGG gene ID
        </label>
        <div className="mt-2 flex flex-wrap gap-2">
          <input
            id="protein-query"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="P04637"
            className="min-w-[14rem] flex-1 rounded border border-navy-300 px-3 py-2 font-mono text-sm focus:border-accent-500 focus:outline-none focus:ring-1 focus:ring-accent-500"
          />
          <button
            type="submit"
            disabled={loading || !query.trim()}
            className="rounded bg-accent-600 px-4 py-2 text-sm font-medium text-white hover:bg-accent-700 disabled:opacity-50"
          >
            {loading ? 'Looking up…' : 'Look up protein'}
          </button>
        </div>
        <p className="mt-2 text-xs text-navy-500">
          Try{' '}
          {EXAMPLES.map((example, i) => (
            <span key={example}>
              {i > 0 && ', '}
              <button
                type="button"
                onClick={() => {
                  setQuery(example)
                  autoLoaded.current = example
                  setSearchParams({ id: example })
                  void load(example)
                }}
                className="font-mono text-accent-600 underline"
              >
                {example}
              </button>
            </span>
          ))}
          . A gene symbol is resolved through UniProt's reviewed (Swiss-Prot) entries.
        </p>
      </form>

      {loading && <Loading what="UniProt, RCSB PDB and AlphaFold DB" />}

      {error && (
        <ErrorState error={error} onRetry={() => void load(query)} />
      )}

      {!loading && !error && !protein && (
        <EmptyState message="No protein loaded. Enter an identifier above, or arrive here by clicking a gene in the Pathway Explorer." />
      )}

      {protein && (
        <>
          <ProteinIdentity protein={protein} />

          {protein.notes.length > 0 && (
            <ul className="space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
              {protein.notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          )}

          {selected && (
            <section>
              <h2 className="mb-2 text-sm font-semibold text-navy-900">
                3D structure
              </h2>
              <StructureViewer
                key={`${selected.kind}:${selected.external_id}`}
                structure={selected}
                coordinatesUrl={coordinatesUrl(selected)}
              />
            </section>
          )}

          <StructureList
            title="Experimental structures"
            blurb={
              experimental.length > 0
                ? `Measured in a laboratory. Ranked by resolution, best first; lower is better. The structure opened above is the most complete one rather than the sharpest, because a high-resolution fragment is not a structure of the whole protein. ${
                    protein.total_pdb_entries > experimental.length
                      ? `UniProt lists ${protein.total_pdb_entries} PDB entries in total.`
                      : ''
                  }`
                : 'No experimental structure has been deposited for this protein.'
            }
            structures={experimental}
            selected={selected}
            onSelect={setSelected}
          />

          <StructureList
            title="Predicted model"
            blurb={
              predicted.length > 0
                ? 'Computed from sequence by AlphaFold. Not a measurement: it contains no ligands, cofactors or waters, and represents a single conformation. Open it to see per-residue confidence.'
                : 'AlphaFold DB has no model for this protein.'
            }
            structures={predicted}
            selected={selected}
            onSelect={setSelected}
          />
        </>
      )}
    </div>
  )
}

function ProteinIdentity({ protein }: { protein: ProteinResponse }) {
  const [showSequence, setShowSequence] = useState(false)
  return (
    <section className="rounded-lg border border-navy-200 bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-navy-900">
            {protein.protein_name ?? protein.accession}
          </h2>
          <p className="mt-0.5 text-sm text-navy-600">
            {protein.gene_symbol && (
              <span className="font-medium text-navy-800">{protein.gene_symbol}</span>
            )}
            {protein.gene_symbol && ' · '}
            <span className="font-mono">{protein.accession}</span>
            {protein.organism_name && ` · ${protein.organism_name}`}
          </p>
        </div>
        <span
          className={`rounded px-2 py-0.5 text-[11px] font-medium ${
            protein.reviewed
              ? 'bg-evidence-experimentalSoft text-evidence-experimental'
              : 'bg-navy-100 text-navy-600'
          }`}
          title={
            protein.reviewed
              ? 'Swiss-Prot: manually curated by UniProt'
              : 'TrEMBL: automatically annotated, not manually reviewed'
          }
        >
          {protein.reviewed ? 'Reviewed (Swiss-Prot)' : 'Unreviewed (TrEMBL)'}
        </span>
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Fact label="Length" value={protein.sequence_length ? `${protein.sequence_length} aa` : '—'} />
        <Fact label="PDB entries" value={String(protein.total_pdb_entries)} />
        <Fact
          label="AlphaFold model"
          value={protein.alphafold_available ? 'Available' : 'None'}
        />
        <Fact label="UniProt ID" value={protein.uniprot_id ?? '—'} />
      </dl>

      <div className="mt-4 flex flex-wrap gap-3 text-xs">
        <a
          className="text-accent-600 underline"
          href={protein.uniprot_url}
          target="_blank"
          rel="noreferrer noopener"
        >
          UniProt entry
        </a>
        {protein.sequence && (
          <button
            type="button"
            onClick={() => setShowSequence((v) => !v)}
            className="text-accent-600 underline"
          >
            {showSequence ? 'Hide sequence' : 'Show sequence'}
          </button>
        )}
      </div>

      {showSequence && protein.sequence && (
        <pre className="mt-3 max-h-48 overflow-auto rounded bg-navy-50 p-3 font-mono text-[11px] leading-relaxed text-navy-800">
          {protein.sequence.replace(/(.{60})/g, '$1\n')}
        </pre>
      )}
    </section>
  )
}

function StructureList({
  title,
  blurb,
  structures,
  selected,
  onSelect,
}: {
  title: string
  blurb: string
  structures: StructureSummary[]
  selected: StructureSummary | null
  onSelect: (s: StructureSummary) => void
}) {
  return (
    <section>
      <h2 className="text-sm font-semibold text-navy-900">{title}</h2>
      <p className="mb-2 mt-0.5 max-w-3xl text-xs text-navy-500">{blurb}</p>
      {structures.length === 0 ? null : (
        <div className="overflow-x-auto rounded-lg border border-navy-200 bg-white">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-navy-200 bg-navy-50 text-left text-xs uppercase tracking-wide text-navy-500">
                <th className="px-3 py-2 font-medium">ID</th>
                <th className="px-3 py-2 font-medium">Evidence</th>
                <th className="px-3 py-2 font-medium">Method / version</th>
                <th className="px-3 py-2 font-medium">Resolution</th>
                <th className="px-3 py-2 font-medium">Residues</th>
                <th className="px-3 py-2 font-medium">Title</th>
                <th className="px-3 py-2 font-medium">View</th>
              </tr>
            </thead>
            <tbody>
              {structures.map((s) => {
                const isSelected =
                  selected?.external_id === s.external_id && selected.kind === s.kind
                return (
                  <tr
                    key={`${s.kind}:${s.external_id}`}
                    className={`border-b border-navy-100 last:border-0 ${
                      isSelected ? 'bg-accent-50' : ''
                    }`}
                  >
                    <td className="px-3 py-2 font-mono text-xs">{s.external_id}</td>
                    <td className="px-3 py-2">
                      <KindBadge kind={s.kind} />
                    </td>
                    <td className="px-3 py-2 text-xs text-navy-600">
                      {s.experimental_method ??
                        (s.model_version ? `AlphaFold v${s.model_version}` : '—')}
                    </td>
                    <td className="px-3 py-2 text-xs tabular-nums text-navy-600">
                      {s.resolution_angstrom !== null
                        ? `${s.resolution_angstrom.toFixed(2)} Å`
                        : /* NMR and predictions have no resolution. An em dash
                             rather than a zero, which would read as perfect. */
                          '—'}
                    </td>
                    <td className="px-3 py-2 text-xs tabular-nums text-navy-600">
                      {/* Coverage. Without it a sharp fragment reads as a
                          structure of the whole protein. */}
                      {s.modelled_residue_count ?? '—'}
                    </td>
                    <td className="max-w-xs truncate px-3 py-2 text-xs text-navy-600" title={s.title ?? ''}>
                      {s.title ?? '—'}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2">
                      <button
                        type="button"
                        onClick={() => onSelect(s)}
                        className="rounded border border-navy-200 px-2 py-1 text-[11px] text-accent-600 hover:bg-navy-50"
                      >
                        {isSelected ? 'Showing' : 'Show in 3D'}
                      </button>
                      <a
                        href={coordinatesUrl(s)}
                        className="ml-1 rounded border border-navy-200 px-2 py-1 text-[11px] text-navy-600 hover:bg-navy-50"
                      >
                        .pdb
                      </a>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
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
