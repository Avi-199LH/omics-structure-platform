/**
 * Interactive 3D protein structure viewer, built on 3Dmol.js.
 *
 * WHY THE COLOURING DIFFERS BY KIND
 * --------------------------------
 * An experimental structure is coloured by chain: every atom in it was
 * measured, so there is no per-residue confidence to show, and what a reader
 * most needs to see is how many distinct molecules are in the file. PDB
 * entries are frequently complexes -- 1H26 is CDK2 with cyclin A and a p53
 * peptide -- and a single-colour render hides that completely.
 *
 * (3Dmol's `colorscheme: 'ssPyMOL'` was tried first and renders everything
 * grey: it fails silently rather than erroring. Found by sampling pixels out
 * of the rendered canvas, not by reading the docs.)
 *
 * A predicted structure is coloured by pLDDT, AlphaFold's own per-residue
 * confidence, which it stores in the B-factor column of the coordinate file.
 * Colouring a prediction uniformly would hide exactly the information a
 * researcher needs, because the parts AlphaFold gets wrong are not randomly
 * scattered -- they are the low-confidence regions, which are often genuinely
 * disordered rather than badly modelled.
 *
 * The pLDDT colour scale below is AlphaFold's own published one, kept
 * unchanged so that a user who has seen an AlphaFold page reads this the same
 * way. It is the one place in this interface that does not use the platform
 * palette, and that is deliberate: matching the source is worth more here than
 * matching ourselves.
 */

import { useEffect, useRef, useState } from 'react'
import type { ApiError, StructureSummary } from '../../api/client'
import { ErrorState, Loading } from '../feedback/States'

/**
 * Chain colours for experimental structures.
 *
 * Validated against the viewer's dark surface (#0b1220): lightness band,
 * chroma floor, colourblind separation, and contrast all pass. Chains are
 * also labelled in the legend below the viewer, so identity never rests on
 * colour alone.
 */
export const CHAIN_COLORS = [
  '#3b82d6',
  '#cf7a2e',
  '#2aa077',
  '#b05aad',
  '#b09c2a',
  '#0e9dc4',
] as const

// AlphaFold's published confidence bands.
export const PLDDT_BANDS = [
  { min: 90, color: '#0053D6', label: 'Very high (pLDDT > 90)' },
  { min: 70, color: '#65CBF3', label: 'Confident (70-90)' },
  { min: 50, color: '#FFDB13', label: 'Low (50-70)' },
  { min: 0, color: '#FF7D45', label: 'Very low (< 50)' },
] as const

function plddtColor(bFactor: number): string {
  for (const band of PLDDT_BANDS) {
    if (bFactor >= band.min) return band.color
  }
  return PLDDT_BANDS[PLDDT_BANDS.length - 1].color
}

type Style = 'cartoon' | 'stick' | 'sphere'

interface Props {
  structure: StructureSummary
  /** Where coordinates are served from. The browser never fetches PDB directly. */
  coordinatesUrl: string
}

export function StructureViewer({ structure, coordinatesUrl }: Props) {
  const mountRef = useRef<HTMLDivElement>(null)
  const viewerRef = useRef<any>(null)
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [message, setMessage] = useState('')
  const [style, setStyle] = useState<Style>('cartoon')
  const [atomCount, setAtomCount] = useState<number | null>(null)
  const [chains, setChains] = useState<string[]>([])

  const isPrediction = structure.kind === 'predicted'

  // Load the structure. Re-runs when the structure changes, not when the
  // style does -- restyling must not re-download several megabytes.
  useEffect(() => {
    let cancelled = false
    const mount = mountRef.current
    if (!mount) return

    setStatus('loading')
    setAtomCount(null)
    setChains([])

    async function load() {
      try {
        const [{ createViewer }, response] = await Promise.all([
          import('3dmol/build/3Dmol.js') as Promise<any>,
          fetch(coordinatesUrl),
        ])

        if (!response.ok) {
          throw new Error(
            `The structure file could not be retrieved (HTTP ${response.status}).`,
          )
        }
        const text = await response.text()
        if (cancelled || !mount) return

        mount.innerHTML = ''
        const viewer = createViewer(mount, { backgroundColor: '#0b1220' })
        viewerRef.current = viewer
        viewer.addModel(text, 'pdb')
        const atoms = (viewer.getModel(0)?.selectedAtoms({}) ?? []) as {
          chain: string
        }[]
        setAtomCount(atoms.length || null)
        setChains([...new Set(atoms.map((a) => a.chain).filter(Boolean))].sort())
        applyStyle(viewer, style, isPrediction)
        viewer.zoomTo()
        viewer.render()
        setStatus('ready')
      } catch (err) {
        if (cancelled) return
        setMessage(
          err instanceof Error ? err.message : 'The 3D viewer failed to start.',
        )
        setStatus('error')
      }
    }

    void load()
    return () => {
      cancelled = true
      viewerRef.current = null
      if (mount) mount.innerHTML = ''
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [coordinatesUrl, isPrediction])

  // Restyle in place, without refetching.
  useEffect(() => {
    const viewer = viewerRef.current
    if (!viewer || status !== 'ready') return
    applyStyle(viewer, style, isPrediction)
    viewer.render()
  }, [style, status, isPrediction])

  return (
    <div className="overflow-hidden rounded-lg border border-navy-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-navy-200 bg-navy-50 px-3 py-2">
        <div className="flex items-center gap-2">
          <KindBadge kind={structure.kind} />
          <span className="font-mono text-xs text-navy-700">
            {structure.external_id}
          </span>
          {atomCount !== null && (
            <span className="text-xs text-navy-500">
              {atomCount.toLocaleString()} atoms
            </span>
          )}
        </div>
        <div className="flex gap-1" role="group" aria-label="Representation">
          {(['cartoon', 'stick', 'sphere'] as const).map((option) => (
            <button
              key={option}
              type="button"
              onClick={() => setStyle(option)}
              aria-pressed={style === option}
              className={`rounded border px-2 py-1 text-xs capitalize ${
                style === option
                  ? 'border-accent-500 bg-accent-50 text-accent-700'
                  : 'border-navy-200 bg-white text-navy-600 hover:bg-navy-100'
              }`}
            >
              {option}
            </button>
          ))}
        </div>
      </div>

      <div className="relative" style={{ height: 420 }}>
        <div ref={mountRef} className="absolute inset-0" />
        {status === 'loading' && (
          <div className="absolute inset-0 grid place-items-center bg-white/90">
            <Loading what="the structure file" />
          </div>
        )}
        {status === 'error' && (
          <div className="absolute inset-0 grid place-items-center bg-white p-4">
            <ErrorState
              error={{ name: 'ApiError', message, retryable: false } as ApiError}
            />
          </div>
        )}
      </div>

      <div className="space-y-2 border-t border-navy-200 px-3 py-2">
        {!isPrediction && status === 'ready' && chains.length > 1 && (
          <div>
            <p className="mb-1 text-xs font-medium text-navy-700">
              Coloured by chain — this entry contains {chains.length} chains
            </p>
            <ul className="flex flex-wrap gap-x-4 gap-y-1">
              {chains.map((chain) => (
                <li key={chain} className="flex items-center gap-1.5 text-xs text-navy-600">
                  <span
                    aria-hidden
                    className="inline-block h-2.5 w-2.5 rounded-sm ring-1 ring-black/10"
                    style={{
                      backgroundColor:
                        CHAIN_COLORS[chainIndex(chain) % CHAIN_COLORS.length],
                    }}
                  />
                  Chain {chain}
                </li>
              ))}
            </ul>
          </div>
        )}
        {isPrediction && status === 'ready' && (
          <div>
            <p className="mb-1 text-xs font-medium text-navy-700">
              Coloured by pLDDT, AlphaFold's per-residue confidence
            </p>
            <ul className="flex flex-wrap gap-x-4 gap-y-1">
              {PLDDT_BANDS.map((band) => (
                <li key={band.label} className="flex items-center gap-1.5 text-xs text-navy-600">
                  <span
                    aria-hidden
                    className="inline-block h-2.5 w-2.5 rounded-sm ring-1 ring-black/10"
                    style={{ backgroundColor: band.color }}
                  />
                  {band.label}
                </li>
              ))}
            </ul>
          </div>
        )}
        {structure.confidence_note && (
          <p className="text-xs leading-relaxed text-navy-600">
            {structure.confidence_note}
          </p>
        )}
        <p className="text-xs text-navy-500">
          Drag to rotate, scroll to zoom. Rendered with 3Dmol.js.{' '}
          <a
            className="text-accent-600 underline"
            href={structure.source_url}
            target="_blank"
            rel="noreferrer noopener"
          >
            View at {structure.source === 'rcsb_pdb' ? 'RCSB PDB' : 'AlphaFold DB'}
          </a>
        </p>
      </div>
    </div>
  )
}

export function KindBadge({ kind }: { kind: string }) {
  const predicted = kind === 'predicted'
  return (
    <span
      className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-medium ${
        predicted
          ? 'bg-evidence-predictedSoft text-evidence-predicted'
          : 'bg-evidence-experimentalSoft text-evidence-experimental'
      }`}
    >
      {/* An icon as well as colour, so the distinction survives colourblindness,
          greyscale printing and forced-colours mode. */}
      <span aria-hidden>{predicted ? '◇' : '◆'}</span>
      {predicted ? 'Predicted' : 'Experimental'}
    </span>
  )
}

/** Stable colour per chain id, so a chain keeps its colour across restyles. */
function chainIndex(chain: string): number {
  const code = (chain || 'A').charCodeAt(0)
  return Math.max(0, code - 65)
}

function applyStyle(viewer: any, style: Style, isPrediction: boolean) {
  viewer.setStyle({}, {})

  const colorRule = isPrediction
    ? { colorfunc: (atom: { b: number }) => plddtColor(atom.b) }
    : {
        colorfunc: (atom: { chain: string }) =>
          CHAIN_COLORS[chainIndex(atom.chain) % CHAIN_COLORS.length],
      }

  if (style === 'cartoon') {
    viewer.setStyle({}, { cartoon: { ...colorRule, thickness: 0.3 } })
  } else if (style === 'stick') {
    viewer.setStyle({}, { stick: { ...colorRule, radius: 0.15 } })
  } else {
    viewer.setStyle({}, { sphere: { ...colorRule, scale: 0.3 } })
  }
}
