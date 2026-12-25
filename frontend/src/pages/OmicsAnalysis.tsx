import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ApiError,
  createAnalysis,
  mapIdentifiers,
  runEnrichment,
  type EnrichmentResponse,
  type MappedIdentifier,
  type MappingResult,
} from '../api/client'
import { useSettings } from '../lib/SettingsContext'
import { ErrorState } from '../components/feedback/States'
import { EnrichmentChart } from '../components/viz/EnrichmentChart'

/**
 * Modules A and B in the browser: paste a gene list, see what mapped, run
 * enrichment.
 *
 * The workflow is deliberately two explicit steps rather than one button.
 * Mapping comes back with a rate and a list of what failed, and the researcher
 * should look at that *before* computing statistics — a 60% mapping rate
 * invalidates whatever enrichment follows, and burying the mapping behind an
 * automatic "analyse" action would hide exactly the thing they need to check.
 */

const EXAMPLE_GENES = [
  'TP53', 'CDK1', 'MDM2', 'CCNB1', 'RB1', 'CDKN1A', 'CCNE1', 'CDK2',
  'E2F1', 'CDC20', 'BUB1', 'MAD2L1', 'PLK1', 'WEE1', 'CHEK1', 'ATM',
  'ATR', 'CDC25A', 'CCNA2', 'SKP2',
].join('\n')

export function OmicsAnalysis() {
  // Organism and threshold live in Settings, because they are part of the
  // scientific question rather than of this page. They are editable here too
  // -- a researcher changing organism mid-analysis should not have to leave
  // the page -- and a change made here updates the saved setting, so the two
  // can never disagree about what the next run will use.
  const { settings, update } = useSettings()
  const { organism, significanceThreshold: threshold } = settings

  const [text, setText] = useState('')

  const [analysisId, setAnalysisId] = useState<string | null>(null)
  const [mapping, setMapping] = useState<MappingResult | null>(null)
  const [enrichment, setEnrichment] = useState<EnrichmentResponse | null>(null)

  const [busy, setBusy] = useState<'mapping' | 'enriching' | null>(null)
  const [error, setError] = useState<ApiError | null>(null)

  async function handleMap() {
    setBusy('mapping')
    setError(null)
    setMapping(null)
    setEnrichment(null)
    setAnalysisId(null)

    try {
      // An analysis is created first so the mapping and the enrichment are
      // stored together and the run can be cited later.
      const analysis = await createAnalysis({
        name: `Analysis ${new Date().toLocaleString()}`,
        organism,
        omics_type: 'transcriptomics',
      })
      setAnalysisId(analysis.id)
      const result = await mapIdentifiers({
        identifiers: text,
        organism,
        analysis_id: analysis.id,
      })
      setMapping(result)
    } catch (err) {
      setError(asApiError(err))
    } finally {
      setBusy(null)
    }
  }

  async function handleEnrich() {
    if (!mapping) return
    setBusy('enriching')
    setError(null)

    try {
      const result = await runEnrichment({
        gene_ids: mapping.mapped_kegg_gene_ids,
        organism,
        significance_threshold: threshold,
        // Surfaced in Settings. These change which pathways are tested at
        // all, so they must travel with the request rather than relying on
        // the server's defaults.
        background_mode: settings.backgroundMode,
        min_pathway_size: settings.minPathwaySize,
        max_pathway_size: settings.maxPathwaySize,
        // Both are needed to persist: a stored run must trace back to the
        // mapping that produced its query, or its provenance is incomplete.
        ...(analysisId && mapping.input_set_id
          ? { analysis_id: analysisId, input_set_id: mapping.input_set_id }
          : {}),
      })
      setEnrichment(result)
    } catch (err) {
      setError(asApiError(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h2 className="text-xl font-semibold text-navy-900">Omics Analysis</h2>
        <p className="mt-1 text-sm text-navy-600">
          Map identifiers to KEGG genes, then test which pathways are
          over-represented.
        </p>
      </header>

      {/* --- Input --------------------------------------------------- */}
      <section className="rounded border border-navy-200 bg-white">
        <div className="border-b border-navy-200 px-5 py-3">
          <h3 className="text-sm font-semibold text-navy-900">1. Identifiers</h3>
          <p className="mt-0.5 text-xs text-navy-500">
            Gene symbols, NCBI gene IDs, UniProt accessions or KEGG gene IDs. One
            per line, or a pasted CSV — only the first column is read.
          </p>
        </div>

        <div className="space-y-3 px-5 py-4">
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={8}
            spellCheck={false}
            placeholder={'TP53\nCDK1\nMDM2'}
            className="w-full rounded border border-navy-300 px-3 py-2 font-mono text-sm focus:border-accent-500 focus:outline-none"
          />

          <div className="flex flex-wrap items-end gap-4">
            <label className="text-xs text-navy-700">
              <span className="mb-1 block font-medium">Organism</span>
              <select
                value={organism}
                onChange={(e) => update({ organism: e.target.value })}
                className="rounded border border-navy-300 px-2 py-1.5 text-sm"
              >
                <option value="hsa">Human (hsa)</option>
                <option value="mmu">Mouse (mmu)</option>
                <option value="rno">Rat (rno)</option>
                <option value="dre">Zebrafish (dre)</option>
              </select>
            </label>

            <label className="text-xs text-navy-700">
              <span className="mb-1 block font-medium">Significance (q)</span>
              <select
                value={threshold}
                onChange={(e) =>
                  update({ significanceThreshold: Number(e.target.value) })
                }
                className="rounded border border-navy-300 px-2 py-1.5 text-sm"
              >
                <option value={0.01}>0.01</option>
                <option value={0.05}>0.05</option>
                <option value={0.1}>0.10</option>
              </select>
            </label>

            <button
              onClick={handleMap}
              disabled={!text.trim() || busy !== null}
              className="rounded bg-accent-600 px-4 py-2 text-sm font-medium text-white hover:bg-accent-500 disabled:cursor-not-allowed disabled:bg-navy-300"
            >
              {busy === 'mapping' ? 'Mapping…' : 'Map identifiers'}
            </button>

            <button
              onClick={() => setText(EXAMPLE_GENES)}
              disabled={busy !== null}
              className="text-xs text-accent-600 underline hover:text-accent-500"
            >
              Load example (20 cell-cycle genes)
            </button>
          </div>
        </div>
      </section>

      {error && <ErrorState error={error} />}

      {/* --- Mapping results ------------------------------------------ */}
      {mapping && (
        <section className="rounded border border-navy-200 bg-white">
          <div className="border-b border-navy-200 px-5 py-3">
            <h3 className="text-sm font-semibold text-navy-900">2. Mapping result</h3>
          </div>

          <div className="grid grid-cols-2 gap-px bg-navy-200 sm:grid-cols-5">
            <Stat label="Submitted" value={mapping.submitted_count} />
            <Stat label="Mapped" value={mapping.mapped_count} />
            <Stat label="Ambiguous" value={mapping.ambiguous_count} />
            <Stat label="Unmapped" value={mapping.unmapped_count} />
            <Stat
              label="Mapping rate"
              value={`${Math.round(mapping.mapping_rate * 100)}%`}
              emphasis={mapping.mapping_rate < 0.7}
            />
          </div>

          {mapping.mapping_rate < 0.7 && (
            <p className="border-b border-navy-200 bg-amber-50 px-5 py-3 text-xs text-amber-900">
              Fewer than 70% of identifiers mapped. Enrichment computed from this
              list may be unreliable — check the unmapped entries below before
              interpreting any result.
            </p>
          )}

          <IdentifierTable identifiers={mapping.identifiers} />

          <div className="border-t border-navy-200 px-5 py-4">
            <button
              onClick={handleEnrich}
              disabled={mapping.mapped_kegg_gene_ids.length === 0 || busy !== null}
              className="rounded bg-accent-600 px-4 py-2 text-sm font-medium text-white hover:bg-accent-500 disabled:cursor-not-allowed disabled:bg-navy-300"
            >
              {busy === 'enriching'
                ? 'Computing enrichment…'
                : `Run enrichment on ${mapping.mapped_kegg_gene_ids.length} genes`}
            </button>
          </div>
        </section>
      )}

      {/* --- Enrichment ------------------------------------------------ */}
      {enrichment && (
        <>
          <EnrichmentChart results={enrichment.results} threshold={threshold} />
          <EnrichmentTable
            response={enrichment}
            threshold={threshold}
            queryGenes={mapping?.mapped_kegg_gene_ids ?? []}
          />
          <Provenance provenance={enrichment.provenance} />
        </>
      )}
    </div>
  )
}

function Stat({
  label,
  value,
  emphasis = false,
}: {
  label: string
  value: string | number
  emphasis?: boolean
}) {
  return (
    <div className="bg-white px-5 py-3">
      <div className="text-xs text-navy-500">{label}</div>
      <div
        className={[
          'mt-0.5 text-lg font-semibold',
          emphasis ? 'text-amber-700' : 'text-navy-900',
        ].join(' ')}
      >
        {value}
      </div>
    </div>
  )
}

const STATUS_STYLES: Record<string, string> = {
  mapped: 'bg-emerald-50 text-emerald-800',
  ambiguous: 'bg-amber-50 text-amber-800',
  unmapped: 'bg-red-50 text-red-800',
  duplicate: 'bg-navy-100 text-navy-600',
}

function IdentifierTable({ identifiers }: { identifiers: MappedIdentifier[] }) {
  return (
    <div className="max-h-80 overflow-y-auto">
      <table className="w-full text-left text-xs">
        <thead className="sticky top-0 bg-navy-50 text-navy-600">
          <tr>
            <th className="px-5 py-2 font-medium">Submitted</th>
            <th className="px-3 py-2 font-medium">Type</th>
            <th className="px-3 py-2 font-medium">Status</th>
            <th className="px-3 py-2 font-medium">KEGG gene</th>
            <th className="px-3 py-2 font-medium">Symbol</th>
            <th className="px-5 py-2 font-medium">Note</th>
          </tr>
        </thead>
        <tbody>
          {identifiers.map((item, i) => (
            <tr key={`${item.original}-${i}`} className="border-t border-navy-100">
              <td className="px-5 py-2 font-mono text-navy-900">{item.original}</td>
              <td className="px-3 py-2 text-navy-500">
                {item.detected_type.replace(/_/g, ' ')}
              </td>
              <td className="px-3 py-2">
                <span
                  className={`rounded px-1.5 py-0.5 font-medium ${
                    STATUS_STYLES[item.status] ?? ''
                  }`}
                >
                  {item.status}
                </span>
              </td>
              <td className="px-3 py-2 font-mono text-navy-600">
                {item.kegg_gene_id ?? '—'}
              </td>
              <td className="px-3 py-2 text-navy-700">{item.gene_symbol ?? '—'}</td>
              <td className="px-5 py-2 text-navy-500">{item.note ?? ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function EnrichmentTable({
  response,
  threshold,
  queryGenes,
}: {
  response: EnrichmentResponse
  threshold: number
  queryGenes: string[]
}) {
  return (
    <section className="rounded border border-navy-200 bg-white">
      <div className="border-b border-navy-200 px-5 py-3">
        <h3 className="text-sm font-semibold text-navy-900">
          3. Enriched pathways
        </h3>
        <p className="mt-0.5 text-xs text-navy-500">
          {response.significant_count} significant of {response.pathways_tested}{' '}
          tested, at q &lt; {threshold}. Raw and adjusted p-values are both shown
          because they answer different questions.
        </p>
      </div>

      <div className="max-h-[32rem] overflow-y-auto">
        <table className="w-full text-left text-xs">
          <thead className="sticky top-0 bg-navy-50 text-navy-600">
            <tr>
              <th className="px-5 py-2 font-medium">Pathway</th>
              <th className="px-3 py-2 font-medium">Overlap</th>
              <th className="px-3 py-2 font-medium">Expected</th>
              <th className="px-3 py-2 font-medium">Fold</th>
              <th className="px-3 py-2 font-medium">p</th>
              <th className="px-3 py-2 font-medium">q (FDR)</th>
              <th className="px-5 py-2 font-medium" />
            </tr>
          </thead>
          <tbody>
            {response.results.slice(0, 100).map((r) => (
              <tr
                key={r.term_id}
                className={`border-t border-navy-100 ${
                  r.q_value < threshold ? '' : 'text-navy-400'
                }`}
              >
                <td className="px-5 py-2">
                  <a
                    href={r.term_url ?? '#'}
                    target="_blank"
                    rel="noreferrer"
                    className="text-accent-600 hover:underline"
                  >
                    {r.term_name}
                  </a>
                  <div className="font-mono text-[10px] text-navy-400">
                    {r.term_id}
                  </div>
                </td>
                <td className="px-3 py-2 font-mono">
                  {r.overlap_count}/{r.pathway_size}
                </td>
                <td className="px-3 py-2 font-mono">{r.expected_count}</td>
                <td className="px-3 py-2 font-mono">{r.fold_enrichment.toFixed(1)}×</td>
                <td className="px-3 py-2 font-mono">{r.p_value.toExponential(1)}</td>
                <td className="px-3 py-2 font-mono">{r.q_value.toExponential(1)}</td>
                <td className="px-5 py-2 whitespace-nowrap">
                  {/* The hop the platform is built around: open this pathway
                      as a diagram with the user's own genes already
                      highlighted, no retyping. */}
                  <Link
                    to={`/pathways?id=${encodeURIComponent(r.term_id)}&genes=${encodeURIComponent(queryGenes.join(','))}`}
                    className="rounded border border-navy-200 px-2 py-1 text-[11px] text-accent-600 hover:bg-navy-50"
                  >
                    View map →
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {response.genes_not_in_background.length > 0 && (
        <p className="border-t border-navy-200 px-5 py-3 text-xs text-navy-600">
          {response.genes_not_in_background.length} submitted gene(s) were
          excluded because they have no KEGG pathway annotation, so they could
          not appear in any pathway.
        </p>
      )}
    </section>
  )
}

function Provenance({ provenance }: { provenance: Record<string, unknown> }) {
  return (
    <section className="rounded border border-navy-200 bg-white px-5 py-4">
      <h3 className="text-sm font-semibold text-navy-900">Provenance</h3>
      <p className="mt-0.5 text-xs text-navy-500">
        Everything needed to reproduce this run. A q-value without its background
        set and database version cannot be compared with another tool's.
      </p>
      <dl className="mt-3 grid grid-cols-1 gap-x-6 gap-y-1 text-xs sm:grid-cols-2">
        {Object.entries(provenance).map(([key, value]) => (
          <div key={key} className="flex justify-between gap-3 border-b border-navy-100 py-1">
            <dt className="text-navy-500">{key.replace(/_/g, ' ')}</dt>
            <dd className="font-mono text-navy-800">
              {Array.isArray(value) ? value.join(' – ') : String(value)}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

function asApiError(err: unknown): ApiError {
  return err instanceof ApiError
    ? err
    : new ApiError(0, {
        code: 'unknown_error',
        message: 'Something went wrong. Check the server logs.',
        detail: {},
        retryable: true,
      })
}
