import type { EnrichmentResult } from '../../api/client'

/**
 * Top enriched pathways, as a horizontal bar chart of statistical evidence.
 *
 * DESIGN DECISIONS, and why:
 *
 * **Horizontal bars, not vertical.** Pathway names are long ("Progesterone-
 * mediated oocyte maturation"). Horizontal bars give the label a full line
 * instead of forcing a rotated axis.
 *
 * **The bar encodes -log10(q), not q itself.** Significant q-values span many
 * orders of magnitude (2.8e-34 to 0.04 in a typical run), so a linear bar of q
 * would render every real hit as an invisible sliver. -log10 turns that into a
 * readable scale where taller means stronger evidence. The raw q-value is
 * printed beside each bar so nothing is hidden behind the transform.
 *
 * **One series, so one hue and no legend.** This is a magnitude chart, not a
 * comparison between categories; a categorical palette would imply a
 * distinction that does not exist. Non-significant bars drop to a neutral grey,
 * which is a state, not a second series.
 *
 * **No significance threshold line.** An earlier version drew a dashed rule at
 * q = 0.05 and said so in the caption. On a real run the strongest pathway sits
 * near -log10(q) = 34 and the threshold at 1.3, so the line landed at about 4%
 * of the axis, hidden underneath the bars. A caption promising a marker the
 * reader cannot see is worse than no marker, and the significance state is
 * already carried by the bar colour and printed exactly in the table below.
 *
 * **Text stays in text inks.** Values and labels never take the series colour.
 *
 * The results table below this chart is its table view, so the data is
 * available without relying on colour or on reading bar lengths.
 */

const MAX_BARS = 15

export function EnrichmentChart({
  results,
  threshold,
}: {
  results: EnrichmentResult[]
  threshold: number
}) {
  const shown = results.slice(0, MAX_BARS)
  if (shown.length === 0) return null

  // -log10(q), floored so a q of exactly 0 (underflow on extreme values) still
  // renders rather than producing Infinity.
  const scored = shown.map((r) => ({
    result: r,
    score: r.q_value > 0 ? -Math.log10(r.q_value) : 320,
  }))

  const maxScore = Math.max(...scored.map((s) => s.score), -Math.log10(threshold))
  const anySignificant = shown.some((r) => r.q_value < threshold)
  const anyNotSignificant = shown.some((r) => r.q_value >= threshold)

  return (
    <figure className="rounded border border-navy-200 bg-white">
      <figcaption className="border-b border-navy-200 px-5 py-3">
        <h3 className="text-sm font-semibold text-navy-900">
          Top {shown.length} pathways by statistical evidence
        </h3>
        <p className="mt-0.5 text-xs text-navy-500">
          Bar length is −log<sub>10</sub> of the FDR-adjusted q-value, so longer
          means stronger evidence.
          {anySignificant && anyNotSignificant
            ? ` Blue bars are significant at q < ${threshold}; grey bars are not.`
            : anySignificant
              ? ` All shown are significant at q < ${threshold}.`
              : ` None reach q < ${threshold}.`}
        </p>
      </figcaption>

      <div className="space-y-2 px-5 py-4">
        {scored.map(({ result, score }) => {
          const widthPct = Math.max((score / maxScore) * 100, 0.5)
          const isSignificant = result.q_value < threshold

          return (
            <div key={result.term_id} className="group">
              <div className="flex items-baseline justify-between gap-3 text-xs">
                <span className="truncate text-navy-800" title={result.term_name}>
                  {result.term_name}
                </span>
                <span className="shrink-0 font-mono text-navy-500">
                  q={formatQ(result.q_value)}
                </span>
              </div>

              <div className="relative mt-1 h-3">
                {/* Track */}
                <div className="absolute inset-0 rounded-sm bg-navy-100" />

                {/* Bar: anchored to the baseline, rounded only at the data end */}
                <div
                  className={[
                    'absolute inset-y-0 left-0 rounded-r-[4px] transition-opacity',
                    isSignificant ? 'bg-accent-500' : 'bg-navy-300',
                    'group-hover:opacity-80',
                  ].join(' ')}
                  style={{ width: `${widthPct}%` }}
                />
              </div>

              {/* Hover detail. An HTML chart is interactive by default, so the
                  per-mark detail ships with it rather than being an extra. */}
              <div className="mt-1 hidden text-[11px] text-navy-600 group-hover:block">
                <span className="font-mono">{result.term_id}</span>
                {' · '}
                {result.overlap_count} of {result.pathway_size} genes
                {' · '}
                {result.expected_count} expected by chance
                {' · '}
                {result.fold_enrichment.toFixed(1)}× enriched
              </div>
            </div>
          )
        })}
      </div>
    </figure>
  )
}

function formatQ(q: number): string {
  if (q === 0) return '<1e-300'
  if (q < 0.001) return q.toExponential(1)
  return q.toFixed(3)
}
