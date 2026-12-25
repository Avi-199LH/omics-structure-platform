import { useCallback, useRef, useState } from 'react'
import { isGeneLike, type PathwayMapData, type PathwayNode } from '../../api/client'

/**
 * An interactive KEGG pathway diagram, drawn as SVG from KGML coordinates.
 *
 * We draw this ourselves rather than embedding KEGG's picture. KEGG's map
 * images are copyrighted, and a flat image could not do what this needs to do:
 * highlight the researcher's own genes, respond to clicks, and carry them
 * through to the protein module.
 *
 * Nothing here is invented. Every box position, size and label, and every
 * arrow and its meaning, comes from KEGG's own KGML. Where KEGG asserts no
 * relationship, none is drawn.
 *
 * ZOOM AND PAN are implemented by moving the SVG viewBox rather than applying
 * a CSS transform. That keeps strokes and text crisp at any zoom, and keeps
 * hit-testing accurate — a CSS-scaled SVG makes click coordinates drift from
 * what the user sees.
 */

const MIN_SCALE = 0.3
const MAX_SCALE = 4

export function PathwayMapView({
  data,
  onSelectNode,
  selectedEntryId,
}: {
  data: PathwayMapData
  onSelectNode: (node: PathwayNode) => void
  selectedEntryId: string | null
}) {
  const svgRef = useRef<SVGSVGElement>(null)
  const [scale, setScale] = useState(1)
  const [offset, setOffset] = useState({ x: 0, y: 0 })
  const dragState = useRef<{ x: number; y: number; ox: number; oy: number } | null>(null)

  const viewWidth = data.width / scale
  const viewHeight = data.height / scale

  const handleWheel = useCallback(
    (e: React.WheelEvent) => {
      e.preventDefault()
      setScale((s) =>
        Math.min(MAX_SCALE, Math.max(MIN_SCALE, s * (e.deltaY < 0 ? 1.15 : 1 / 1.15))),
      )
    },
    [],
  )

  function handlePointerDown(e: React.PointerEvent) {
    dragState.current = { x: e.clientX, y: e.clientY, ox: offset.x, oy: offset.y }
    ;(e.target as Element).setPointerCapture?.(e.pointerId)
  }

  function handlePointerMove(e: React.PointerEvent) {
    const drag = dragState.current
    if (!drag) return
    // Divide by scale so a drag moves the diagram by the distance the pointer
    // actually travelled on screen, at any zoom level.
    setOffset({
      x: drag.ox - (e.clientX - drag.x) / scale,
      y: drag.oy - (e.clientY - drag.y) / scale,
    })
  }

  function handlePointerUp() {
    dragState.current = null
  }

  const edgeLookup = new Map(data.nodes.map((n) => [n.entry_id, n]))

  return (
    <div className="relative">
      <div className="absolute right-3 top-3 z-10 flex gap-1">
        <ZoomButton label="Zoom in" onClick={() => setScale((s) => Math.min(MAX_SCALE, s * 1.3))}>
          +
        </ZoomButton>
        <ZoomButton label="Zoom out" onClick={() => setScale((s) => Math.max(MIN_SCALE, s / 1.3))}>
          −
        </ZoomButton>
        <ZoomButton
          label="Reset view"
          onClick={() => {
            setScale(1)
            setOffset({ x: 0, y: 0 })
          }}
        >
          ⟲
        </ZoomButton>
      </div>

      <svg
        ref={svgRef}
        viewBox={`${offset.x} ${offset.y} ${viewWidth} ${viewHeight}`}
        className="h-[32rem] w-full cursor-grab touch-none bg-white active:cursor-grabbing"
        onWheel={handleWheel}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerLeave={handlePointerUp}
        role="img"
        aria-label={`${data.title} pathway diagram, ${data.nodes.length} entities`}
      >
        <defs>
          <marker
            id="arrow"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="5"
            markerHeight="5"
            orient="auto-start-reverse"
          >
            <path d="M 0 0 L 10 5 L 0 10 z" fill="#9aabc6" />
          </marker>
        </defs>

        {/* Edges first, so boxes sit on top of them */}
        <g>
          {data.edges.map((edge, i) => {
            const a = edgeLookup.get(edge.source_entry_id)
            const b = edgeLookup.get(edge.target_entry_id)
            if (!a || !b) return null
            const inhibition = edge.subtypes.includes('inhibition')
            const [p1, p2] = clipToBoxes(a, b)
            return (
              <line
                key={`${edge.source_entry_id}-${edge.target_entry_id}-${i}`}
                x1={p1.x}
                y1={p1.y}
                x2={p2.x}
                y2={p2.y}
                stroke="#c7d0e0"
                strokeWidth={1}
                strokeDasharray={inhibition ? '4 3' : undefined}
                markerEnd="url(#arrow)"
              />
            )
          })}
        </g>

        {/* Nodes */}
        <g>
          {data.nodes.map((node) => (
            <NodeShape
              key={node.entry_id}
              node={node}
              selected={node.entry_id === selectedEntryId}
              onSelect={onSelectNode}
            />
          ))}
        </g>
      </svg>
    </div>
  )
}

/**
 * Trim an edge so it runs between the two boxes' borders, not their centres.
 *
 * Drawn centre-to-centre, every arrowhead lands underneath its target box and
 * is invisible, and lines cut across the labels they connect. Clipping to the
 * rectangle boundary puts the arrowhead where the reader expects it.
 */
function clipToBoxes(a: PathwayNode, b: PathwayNode) {
  const dx = b.x - a.x
  const dy = b.y - a.y

  if (dx === 0 && dy === 0) {
    return [
      { x: a.x, y: a.y },
      { x: b.x, y: b.y },
    ]
  }

  return [exitPoint(a, dx, dy), exitPoint(b, -dx, -dy)]
}

/**
 * Where a ray leaving a box's centre in direction (dx, dy) crosses its border.
 *
 * Scales the direction vector until it hits whichever edge comes first: the
 * vertical sides at width/2, or the horizontal ones at height/2.
 */
function exitPoint(node: PathwayNode, dx: number, dy: number) {
  const halfW = node.width / 2 + 1
  const halfH = node.height / 2 + 1

  // How far along the ray each pair of edges sits. The nearer one wins.
  const tx = dx === 0 ? Infinity : halfW / Math.abs(dx)
  const ty = dy === 0 ? Infinity : halfH / Math.abs(dy)
  const t = Math.min(tx, ty)

  return { x: node.x + dx * t, y: node.y + dy * t }
}

function NodeShape({
  node,
  selected,
  onSelect,
}: {
  node: PathwayNode
  selected: boolean
  onSelect: (node: PathwayNode) => void
}) {
  const x = node.x - node.width / 2
  const y = node.y - node.height / 2
  const clickable = isGeneLike(node) || node.entry_type === 'map'

  // Three states, each a different fill:
  //   highlighted  one of the user's own genes
  //   map          a link to another pathway
  //   default      an entity KEGG drew that is not in the user's list
  const fill = node.highlighted
    ? '#2b7fe8'
    : node.entry_type === 'map'
      ? '#e3e8f0'
      : '#ffffff'

  const textFill = node.highlighted ? '#ffffff' : '#1f2a3f'

  return (
    <g
      onClick={() => clickable && onSelect(node)}
      className={clickable ? 'cursor-pointer' : ''}
      role={clickable ? 'button' : undefined}
      aria-label={clickable ? `${node.label}, ${node.entry_type}` : undefined}
    >
      {node.shape === 'circle' ? (
        <circle
          cx={node.x}
          cy={node.y}
          r={Math.max(node.width, node.height) / 2}
          fill={fill}
          stroke={selected ? '#1a63c4' : '#6980a6'}
          strokeWidth={selected ? 2.5 : 1}
        />
      ) : (
        <rect
          x={x}
          y={y}
          width={node.width}
          height={node.height}
          rx={node.shape === 'roundrectangle' ? 7 : 2}
          fill={fill}
          stroke={selected ? '#1a63c4' : '#6980a6'}
          strokeWidth={selected ? 2.5 : 1}
        />
      )}

      <text
        x={node.x}
        y={node.y + 3.5}
        textAnchor="middle"
        fontSize={9}
        fill={textFill}
        style={{ pointerEvents: 'none', userSelect: 'none' }}
      >
        {truncateToBox(node.label, node.width)}
      </text>

      <title>
        {node.label}
        {node.kegg_ids.length > 0 ? ` (${node.kegg_ids.join(', ')})` : ''}
        {node.highlighted ? ' — in your gene list' : ''}
      </title>
    </g>
  )
}

/**
 * Trim a label to what its own box can hold.
 *
 * A fixed character limit wastes the wider boxes: KEGG draws complexes at 92px
 * but genes at 46px, so "CDK2+CCNE1" was being cut to "CDK2+CCN…" inside a box
 * with room to spare. At font-size 9 the sans-serif average is close to
 * 5.1px per character.
 */
function truncateToBox(label: string, boxWidth: number): string {
  const fits = Math.max(3, Math.floor((boxWidth - 4) / 5.1))
  return label.length > fits ? `${label.slice(0, fits - 1)}\u2026` : label
}

function ZoomButton({
  children,
  label,
  onClick,
}: {
  children: React.ReactNode
  label: string
  onClick: () => void
}) {
  return (
    <button
      onClick={onClick}
      aria-label={label}
      title={label}
      className="h-7 w-7 rounded border border-navy-300 bg-white text-sm text-navy-700 hover:bg-navy-50"
    >
      {children}
    </button>
  )
}
