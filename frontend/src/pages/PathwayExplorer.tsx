import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  ApiError,
  fetchPathwayMap,
  isGeneLike,
  type PathwayMapData,
  type PathwayNode,
} from '../api/client'
import { ErrorState, Loading } from '../components/feedback/States'
import { PathwayMapView } from '../components/viz/PathwayMap'

/**
 * Module C: the interactive pathway explorer.
 *
 * Open a KEGG pathway, optionally overlay your own genes, and click through to
 * the proteins involved. This is the hop that makes the platform's central
 * claim real — a pathway hit stops being a row in a table and becomes a
 * diagram you can interrogate.
 *
 * The gene list is pasted as KEGG gene IDs. In the finished workflow the user
 * arrives here by clicking a pathway in the enrichment results, with their
 * genes already carried across; that wiring is the next step and the page
 * says so rather than implying it already happens.
 */

const SUGGESTED = [
  { id: 'hsa04110', name: 'Cell cycle' },
  { id: 'hsa04115', name: 'p53 signalling' },
  { id: 'hsa04151', name: 'PI3K-Akt signalling' },
  { id: 'hsa04210', name: 'Apoptosis' },
]

export function PathwayExplorer() {
  const [searchParams] = useSearchParams()
  const [pathwayId, setPathwayId] = useState(searchParams.get('id') ?? 'hsa04110')
  const [geneText, setGeneText] = useState(searchParams.get('genes') ?? '')
  const [data, setData] = useState<PathwayMapData | null>(null)
  const [selected, setSelected] = useState<PathwayNode | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)

  // When arriving from the enrichment table, the pathway and the user's genes
  // are both in the URL, so the map opens already highlighted. This is the hop
  // the whole platform is built around: a row in a results table becomes a
  // diagram you can interrogate, without retyping anything.
  //
  // `load` reads the current gene text, so it is called from an effect with
  // the incoming values rather than from render. The ref guards against
  // re-running when the user later edits the fields by hand.
  const autoLoaded = useRef(false)
  useEffect(() => {
    const id = searchParams.get('id')
    if (!id || autoLoaded.current) return
    autoLoaded.current = true
    void load(id, searchParams.get('genes') ?? '')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams])

  async function load(id: string, genesOverride?: string) {
    setLoading(true)
    setError(null)
    setSelected(null)
    setPathwayId(id)

    const genes = (genesOverride ?? geneText)
      .split(/[\s,]+/)
      .map((g) => g.trim())
      .filter(Boolean)

    try {
      setData(await fetchPathwayMap(id, genes))
    } catch (err) {
      setData(null)
      setError(
        err instanceof ApiError
          ? err
          : new ApiError(0, {
              code: 'unknown_error',
              message: 'Could not load the pathway map.',
              detail: {},
              retryable: true,
            }),
      )
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h2 className="text-xl font-semibold text-navy-900">Pathway Explorer</h2>
        <p className="mt-1 text-sm text-navy-600">
          Open a KEGG pathway, highlight your genes, and click an entity to see
          what it represents.
        </p>
      </header>

      <section className="rounded border border-navy-200 bg-white px-5 py-4">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-navy-700">
            <span className="mb-1 block font-medium">KEGG pathway ID</span>
            <input
              value={pathwayId}
              onChange={(e) => setPathwayId(e.target.value.trim())}
              placeholder="hsa04110"
              className="w-36 rounded border border-navy-300 px-2 py-1.5 font-mono text-sm"
            />
          </label>

          <label className="min-w-[18rem] flex-1 text-xs text-navy-700">
            <span className="mb-1 block font-medium">
              Highlight these KEGG gene IDs (optional)
            </span>
            <input
              value={geneText}
              onChange={(e) => setGeneText(e.target.value)}
              placeholder="hsa:7157, hsa:983, hsa:1017"
              className="w-full rounded border border-navy-300 px-2 py-1.5 font-mono text-sm"
            />
          </label>

          <button
            onClick={() => load(pathwayId)}
            disabled={!pathwayId || loading}
            className="rounded bg-accent-600 px-4 py-2 text-sm font-medium text-white hover:bg-accent-500 disabled:bg-navy-300"
          >
            {loading ? 'Loading…' : 'Open pathway'}
          </button>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
          <span className="text-navy-500">Try:</span>
          {SUGGESTED.map((p) => (
            <button
              key={p.id}
              onClick={() => load(p.id)}
              disabled={loading}
              className="rounded border border-navy-200 px-2 py-1 text-navy-700 hover:bg-navy-50"
            >
              {p.name}
            </button>
          ))}
        </div>
      </section>

      {loading && <Loading what="pathway map" />}
      {error && <ErrorState error={error} onRetry={() => load(pathwayId)} />}

      {data && !loading && (
        <>
          <section className="overflow-hidden rounded border border-navy-200 bg-white">
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-navy-200 px-5 py-3">
              <div>
                <h3 className="text-sm font-semibold text-navy-900">
                  {data.title}{' '}
                  <span className="font-mono text-xs text-navy-400">
                    {data.pathway_id}
                  </span>
                </h3>
                <p className="mt-0.5 text-xs text-navy-500">
                  {data.nodes.length} entities, {data.edges.length} relations
                  {data.highlighted_count > 0 && (
                    <>
                      {' · '}
                      <span className="font-medium text-accent-600">
                        {data.highlighted_count} matching your genes
                      </span>
                    </>
                  )}
                  {' · '}scroll to zoom, drag to pan
                </p>
              </div>
              <a
                href={data.kegg_url}
                target="_blank"
                rel="noreferrer"
                className="text-xs text-accent-600 hover:underline"
              >
                Official KEGG map ↗
              </a>
            </div>

            <PathwayMapView
              data={data}
              selectedEntryId={selected?.entry_id ?? null}
              onSelectNode={setSelected}
            />

            <p className="border-t border-navy-200 bg-navy-50 px-5 py-2 text-[11px] text-navy-500">
              {data.attribution}
            </p>
          </section>

          <section className="rounded border border-navy-200 bg-white px-5 py-4">
            <h3 className="text-sm font-semibold text-navy-900">Selected entity</h3>
            {!selected && (
              <p className="mt-2 text-sm text-navy-500">
                Click a gene or pathway link in the diagram to see its
                identifiers.
              </p>
            )}
            {selected && (
              <div className="mt-2 space-y-2 text-sm">
                <div className="flex items-center gap-2">
                  <span className="font-medium text-navy-900">{selected.label}</span>
                  <span className="rounded bg-navy-100 px-1.5 py-0.5 text-xs text-navy-600">
                    {selected.entry_type}
                  </span>
                  {selected.highlighted && (
                    <span className="rounded bg-accent-500 px-1.5 py-0.5 text-xs text-white">
                      in your gene list
                    </span>
                  )}
                </div>

                <div className="font-mono text-xs text-navy-600">
                  {selected.kegg_ids.join(', ') || 'no identifiers'}
                </div>

                {isGeneLike(selected) && selected.kegg_ids.length > 0 && (
                  <div className="space-y-1">
                    {/* A KEGG complex box covers several genes, so each one
                        gets its own link rather than silently using the first.
                        A single gene is the common case and renders as one
                        button. */}
                    {selected.kegg_ids.map((keggId) => (
                      <Link
                        key={keggId}
                        to={`/proteins?id=${encodeURIComponent(keggId)}`}
                        className="block rounded bg-accent-600 px-3 py-1.5 text-center text-xs font-medium text-white hover:bg-accent-500"
                      >
                        {selected.kegg_ids.length > 1
                          ? `Structures for ${keggId} →`
                          : 'View protein structure →'}
                      </Link>
                    ))}
                    <p className="text-xs text-navy-500">
                      Opens UniProt identity plus experimental and predicted
                      structures for this gene.
                    </p>
                  </div>
                )}
                {selected.entry_type === 'map' && (
                  <button
                    onClick={() => {
                      const next = selected.kegg_ids[0]?.replace('path:', '')
                      if (next) load(next)
                    }}
                    className="rounded bg-accent-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-accent-500"
                  >
                    Open this pathway
                  </button>
                )}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  )
}
