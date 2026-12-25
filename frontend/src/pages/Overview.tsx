import { useCapabilities } from '../lib/CapabilityContext'
import { ErrorState, Loading } from '../components/feedback/States'
import type { CapabilityState } from '../api/client'

/**
 * The Overview page.
 *
 * In Phase 2 there are no analyses to summarise yet, so rather than showing
 * invented numbers in stat tiles, this page shows what is genuinely known: the
 * real state of every backend dependency, read from /health/capabilities.
 *
 * That is deliberate. Filling a dashboard with placeholder counts is the
 * fastest way to lose track of what actually works.
 */
export function Overview() {
  const { capabilities, loading, error, reload } = useCapabilities()

  if (loading) return <Loading what="server status" />
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (!capabilities) return null

  const rows: [string, CapabilityState, string][] = [
    ['Database', capabilities.database, 'Stores analyses, mappings and job records'],
    ['Response cache', capabilities.cache, 'Caches external database responses'],
    ['Docking engine', capabilities.docking_engine, 'AutoDock Vina'],
    ['Chemistry toolkit', capabilities.chemistry, 'RDKit descriptors and 2D rendering'],
    ['Ligand preparation', capabilities.ligand_preparation, 'Meeko PDBQT preparation'],
    ['Structure parsing', capabilities.structure_parsing, 'Biopython'],
  ]

  return (
    <div className="space-y-6">
      <header>
        <h2 className="text-xl font-semibold text-navy-900">Overview</h2>
        <p className="mt-1 text-sm text-navy-600">
          Integrated omics interpretation, KEGG pathway enrichment, protein
          structure retrieval and molecular docking.
        </p>
      </header>

      <section className="rounded border border-navy-200 bg-white">
        <div className="border-b border-navy-200 px-5 py-3">
          <h3 className="text-sm font-semibold text-navy-900">Deployment status</h3>
          <p className="mt-0.5 text-xs text-navy-500">
            What this installation can actually do, reported by the server.
          </p>
        </div>
        <table className="w-full text-sm">
          <tbody>
            {rows.map(([label, state, purpose]) => (
              <tr key={label} className="border-b border-navy-100 last:border-0">
                <td className="px-5 py-3 align-top">
                  <div className="font-medium text-navy-900">{label}</div>
                  <div className="text-xs text-navy-500">{purpose}</div>
                </td>
                <td className="px-5 py-3 align-top w-32">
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
      </section>

      <section className="rounded border border-navy-200 bg-white px-5 py-4">
        <h3 className="text-sm font-semibold text-navy-900">Development status</h3>
        <p className="mt-2 text-sm text-navy-600">
          Phase 2 of 8. The enrichment statistics engine and the KEGG adapter are
          implemented and tested against live KEGG data. Interface sections for the
          remaining modules are present but not yet built, and say so.
        </p>
      </section>
    </div>
  )
}
