import type { ReactNode } from 'react'
import { NavLink } from 'react-router-dom'
import { NAV_ITEMS } from '../../lib/nav'
import { useCapabilities, useCapability } from '../../lib/CapabilityContext'
import type { Capabilities } from '../../api/client'

/**
 * The application frame: a fixed sidebar in dark navy over a light workspace,
 * as the design brief specifies.
 */
export function Shell({ children }: { children: ReactNode }) {
  const { capabilities, loading, error } = useCapabilities()

  return (
    <div className="flex min-h-screen">
      <aside className="w-64 shrink-0 bg-navy-900 text-navy-100 flex flex-col">
        <div className="px-5 py-5 border-b border-navy-800">
          <h1 className="text-sm font-semibold tracking-wide text-white">
            Omics Structure Platform
          </h1>
          <p className="mt-1 text-xs text-navy-400">
            Omics · Pathway · Structure
          </p>
        </div>

        <nav className="flex-1 px-2 py-3 space-y-0.5 overflow-y-auto">
          {NAV_ITEMS.map((item) => (
            <NavItemLink key={item.path} path={item.path} label={item.label}
                         requires={item.requires} />
          ))}
        </nav>

        <div className="px-5 py-3 border-t border-navy-800 text-xs text-navy-400">
          {loading && 'Checking server…'}
          {error && <span className="text-amber-400">Server unreachable</span>}
          {capabilities && !error && (
            <span>
              {capabilities.environment} build
              <br />
              <span className="text-navy-500">v0.1.0 · five modules</span>
            </span>
          )}
        </div>
      </aside>

      <main className="flex-1 min-w-0 bg-navy-50">
        <div className="mx-auto max-w-6xl px-8 py-8">{children}</div>
      </main>
    </div>
  )
}

function NavItemLink({ path, label, requires }: {
  path: string
  label: string
  requires?: keyof Capabilities
}) {
  const { available } = useCapability(requires)

  return (
    <NavLink
      to={path}
      end={path === '/'}
      className={({ isActive }) =>
        [
          'block rounded px-3 py-2 text-sm transition-colors',
          isActive ? 'bg-accent-600 text-white' : 'text-navy-200 hover:bg-navy-800',
        ].join(' ')
      }
    >
      <span className="flex items-center justify-between gap-2">
        <span>{label}</span>
        {!available && (
          <span
            className="text-[10px] uppercase tracking-wide text-evidence-unavailable"
            title="A dependency this section needs is not available in this deployment"
          >
            n/a
          </span>
        )}
      </span>
    </NavLink>
  )
}
