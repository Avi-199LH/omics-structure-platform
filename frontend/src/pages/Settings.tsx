/**
 * Settings: the parameters that decide what the statistics mean.
 *
 * Deliberately not a preferences page. Nothing here is cosmetic -- every
 * control changes which pathways come out significant, which is why each one
 * carries an explanation of what it does to the result rather than a bare
 * label.
 */

import {
  DEFAULT_SETTINGS,
  ORGANISMS,
  useSettings,
} from '../lib/SettingsContext'

export default function Settings() {
  const { settings, update, reset, isDefault } = useSettings()

  return (
    <div className="max-w-3xl space-y-6 pb-12">
      <header>
        <h1 className="text-xl font-semibold text-navy-900">Settings</h1>
        <p className="mt-1 text-sm text-navy-600">
          These are analysis parameters, not display preferences. Each one
          changes which pathways come out significant, so two runs with
          different settings here are not comparable with each other. Every
          stored run records the values it actually used.
        </p>
      </header>

      <Field
        label="Organism"
        help="The KEGG organism whose pathway annotation is used. Your identifiers must belong to the same organism."
      >
        <select
          value={settings.organism}
          onChange={(e) => update({ organism: e.target.value })}
          className="w-full rounded border border-navy-300 px-3 py-2 text-sm focus:border-accent-500 focus:outline-none focus:ring-1 focus:ring-accent-500"
        >
          {ORGANISMS.map((o) => (
            <option key={o.code} value={o.code}>
              {o.name} ({o.code})
            </option>
          ))}
        </select>
      </Field>

      <Field
        label="Background set"
        help="The population your gene list is compared against. It matters a lot: the same gene list gives different p-values against different backgrounds."
      >
        <p className="text-sm text-navy-800">
          All genes KEGG annotates for this organism (about 9,500 for human).
          This is fixed, and it is recorded with every run.
        </p>
      </Field>

      <Field
        label="Significance threshold"
        help="The q-value below which a pathway is called significant. This is the corrected value, not the raw p-value."
      >
        <div className="flex items-center gap-3">
          <input
            type="number"
            min={0.0001}
            max={1}
            step={0.005}
            value={settings.significanceThreshold}
            onChange={(e) =>
              update({
                significanceThreshold: clamp(
                  Number(e.target.value),
                  0.0001,
                  1,
                  DEFAULT_SETTINGS.significanceThreshold,
                ),
              })
            }
            className="w-32 rounded border border-navy-300 px-3 py-2 font-mono text-sm focus:border-accent-500 focus:outline-none focus:ring-1 focus:ring-accent-500"
          />
          <span className="text-xs text-navy-500">
            0.05 is conventional. It is a convention, not a fact about biology.
          </span>
        </div>
      </Field>

      <Field
        label="Pathway size limits"
        help="Pathways outside this range are excluded before multiple-testing correction, not after. That ordering matters: the correction divides by the number of tests, so filtering afterwards would give different q-values for the same data."
      >
        <div className="flex flex-wrap items-center gap-3">
          <label className="text-xs text-navy-600">
            Minimum
            <input
              type="number"
              min={1}
              max={settings.maxPathwaySize}
              value={settings.minPathwaySize}
              onChange={(e) =>
                update({
                  minPathwaySize: clamp(
                    Math.round(Number(e.target.value)),
                    1,
                    settings.maxPathwaySize,
                    DEFAULT_SETTINGS.minPathwaySize,
                  ),
                })
              }
              className="ml-2 w-24 rounded border border-navy-300 px-3 py-2 font-mono text-sm focus:border-accent-500 focus:outline-none focus:ring-1 focus:ring-accent-500"
            />
          </label>
          <label className="text-xs text-navy-600">
            Maximum
            <input
              type="number"
              min={settings.minPathwaySize}
              max={5000}
              value={settings.maxPathwaySize}
              onChange={(e) =>
                update({
                  maxPathwaySize: clamp(
                    Math.round(Number(e.target.value)),
                    settings.minPathwaySize,
                    5000,
                    DEFAULT_SETTINGS.maxPathwaySize,
                  ),
                })
              }
              className="ml-2 w-24 rounded border border-navy-300 px-3 py-2 font-mono text-sm focus:border-accent-500 focus:outline-none focus:ring-1 focus:ring-accent-500"
            />
          </label>
        </div>
        <p className="mt-2 text-xs text-navy-500">
          Very small pathways produce unstable statistics from one or two
          genes. Very large ones are so general that enrichment in them says
          little.
        </p>
      </Field>

      <div className="flex items-center gap-3 border-t border-navy-200 pt-4">
        <button
          type="button"
          onClick={reset}
          disabled={isDefault}
          className="rounded border border-navy-300 px-3 py-1.5 text-sm text-navy-700 hover:bg-navy-50 disabled:opacity-40"
        >
          Restore defaults
        </button>
        <span className="text-xs text-navy-500">
          {isDefault
            ? 'Currently using the defaults.'
            : 'Changed from the defaults. Saved in this browser and applied to new runs.'}
        </span>
      </div>
    </div>
  )
}

function Field({
  label,
  help,
  children,
}: {
  label: string
  help: string
  children: React.ReactNode
}) {
  return (
    <section className="rounded-lg border border-navy-200 bg-white p-4">
      <h2 className="text-sm font-semibold text-navy-900">{label}</h2>
      <p className="mb-3 mt-0.5 text-xs leading-relaxed text-navy-500">{help}</p>
      {children}
    </section>
  )
}

/** Keep a number in range, falling back when the field is empty or NaN. */
function clamp(value: number, min: number, max: number, fallback: number): number {
  if (!Number.isFinite(value)) return fallback
  return Math.min(max, Math.max(min, value))
}
