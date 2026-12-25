import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ApiError,
  listAnalyses,
  type Analysis,
  type CapabilityState,
} from '../api/client'
import { ErrorState, Loading } from '../components/feedback/States'
import { useCapabilities } from '../lib/CapabilityContext'

/**
 * The Overview page: analysis history, and an honest report of what this
 * deployment can do.
 *
 * The stat tiles count real stored analyses. When there are none, the page
 * says so and offers a way to start one, rather than showing zeros dressed up
 * as a dashboard. Placeholder numbers in stat tiles are the fastest way to
 * lose track of what actually works.
 */
export function Overview() {
  const { capabilities, loading: capsLoading, error: capsError, reload } = useCapabilities()

  const [analyses, setAnalyses] = useState<Analysis[] | null>(null)
  const [historyError, setHistoryError] = useState<ApiError | null>(null)
  const [historyLoading, setHistoryLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    listAnalyses()
      .then((data) => {
        if (!cancelled) setAnalyses(data)
      })
      .catch((err) => {
        if (!cancelled) {
          setHistoryError(
            err instanceof ApiError
              ? err
              : new ApiError(0, {
                  code: 'unknown_error',
                  message: 'Could not load analysis history.',
                  detail: {},
                  retryable: true,
                }),
          )
        }
      })
      .finally(() => {
        if (!cancelled) setHistoryLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <div className="space-y-6">
      <header>
        <h2 className="text-xl font-semibold text-navy-900">Overview</h2>
        <p className="mt-1 text-sm text-navy-600">
          Integrated omics interpretation, KEGG pathway enrichment, protein
          structure retrieval and molecular docking.
        </p>
      </header>

      {/* --- Analysis history --------------------------------------- */}
      <section className="rounded border border-navy-200 bg-white">
        <div className="flex items-center justify-between border-b border-navy-200 px-5 py-3">
          <div>
            <h3 className="text-sm font-semibold text-navy-900">Analyses</h3>
            <p className="mt-0.5 text-xs text-navy-500">
              Saved analysis sessions, most recent first.
            </p>
          </div>
          <Link
            to="/omics"
            className="rounded bg-accent-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-accent-500"
          >
            New analysis
          </Link>
        </div>

        {historyLoading && <Loading what="analysis history" />}
        {historyError && <ErrorState error={historyError} />}

        {analyses && analyses.length === 0 && (
          <div className="px-5 py-10 text-center">
            <p className="text-sm text-navy-600">No analyses yet.</p>
            <p className="mx-auto mt-1 max-w-sm text-xs text-navy-500">
              Paste a gene list on the Omics Analysis page to map identifiers and
              test which pathways are over-represented.
            </p>
          </div>
        )}

        {analyses && analyses.length > 0 && (
          <table className="w-full text-left text-xs">
            <thead className="bg-navy-50 text-navy-600">
              <tr>
                <th className="px-5 py-2 font-medium">Name</th>
                <th className="px-3 py-2 font-medium">Organism</th>
                <th className="px-3 py-2 font-medium">Experiment</th>
                <th className="px-5 py-2 font-medium">Created</th>
              </tr>
            </thead>
            <tbody>
              {analyses.map((a) => (
                <tr key={a.id} className="border-t border-navy-100">
                  <td className="px-5 py-2 text-navy-900">{a.name}</td>
                  <td className="px-3 py-2 font-mono text-navy-600">{a.organism}</td>
                  <td className="px-3 py-2 text-navy-600">
                    {a.omics_type.replace(/_/g, ' ')}
                  </td>
                  <td className="px-5 py-2 text-navy-500">
                    {new Date(a.created_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {/* --- Deployment status --------------------------------------- */}
      <section className="rounded border border-navy-200 bg-white">
        <div className="border-b border-navy-200 px-5 py-3">
          <h3 className="text-sm font-semibold text-navy-900">Deployment status</h3>
          <p className="mt-0.5 text-xs text-navy-500">
            What this installation can actually do, reported by the server.
          </p>
        </div>

        {capsLoading && <Loading what="server status" />}
        {capsError && <ErrorState error={capsError} onRetry={reload} />}

        {capabilities && (
          <table className="w-full text-sm">
            <tbody>
              {(
                [
                  ['Database', capabilities.database, 'Stores analyses and results'],
                  ['Response cache', capabilities.cache, 'Caches external database responses'],
                  ['Docking engine', capabilities.docking_engine, 'AutoDock Vina'],
                  ['Chemistry toolkit', capabilities.chemistry, 'RDKit descriptors'],
                  ['Ligand preparation', capabilities.ligand_preparation, 'Meeko'],
                  ['Structure parsing', capabilities.structure_parsing, 'Biopython'],
                ] as [string, CapabilityState, string][]
              ).map(([label, state, purpose]) => (
                <tr key={label} className="border-b border-navy-100 last:border-0">
                  <td className="px-5 py-3 align-top">
                    <div className="font-medium text-navy-900">{label}</div>
                    <div className="text-xs text-navy-500">{purpose}</div>
                  </td>
                  <td className="w-32 px-5 py-3 align-top">
                    <span
                      className={[
                        'inline-block rounded px-2 py-0.5 text-xs font-medium',
                        state.available
                          ? 'bg-emerald-50 text-emerald-800'
                          : 'bg-navy-100 text-navy-600',
                      ].join(' ')}
                    >
                      {state.available ? 'available' : 'unavailable'}
                    </span>
                  </td>
                  <td className="px-5 py-3 align-top text-xs text-navy-600">
                    {state.reason ?? ''}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  )
}
