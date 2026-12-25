/**
 * Shown for every section that has not been built yet.
 *
 * It states the module, the phase that will build it, and that nothing here
 * works yet. No mock charts, no sample tables, no disabled buttons implying a
 * feature exists. An honest empty screen keeps the project's real progress
 * legible.
 */
export function Placeholder({
  title,
  module,
  phase,
}: {
  title: string
  module: string
  phase: string
}) {
  return (
    <div className="space-y-4">
      <header>
        <h2 className="text-xl font-semibold text-navy-900">{title}</h2>
        {module !== '-' && (
          <p className="mt-1 text-sm text-navy-600">Module {module}</p>
        )}
      </header>

      <div className="rounded border border-dashed border-navy-300 bg-white px-6 py-10 text-center">
        <p className="text-sm font-medium text-navy-700">Not implemented yet</p>
        <p className="mx-auto mt-2 max-w-md text-sm text-navy-500">
          This section is scheduled for {phase}. Nothing on this screen is
          functional, and no sample data is shown, so that real progress stays
          distinguishable from interface scaffolding.
        </p>
      </div>
    </div>
  )
}
