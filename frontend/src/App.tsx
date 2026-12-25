import { Route, Routes } from 'react-router-dom'
import { Shell } from './components/layout/Shell'
import { CapabilityProvider } from './lib/CapabilityContext'
import { Overview } from './pages/Overview'
import { Placeholder } from './pages/Placeholder'

/**
 * Route table.
 *
 * Only Overview is implemented. Every other section renders `Placeholder`,
 * which states plainly which phase will build it rather than showing a mock
 * dashboard. A screen that looks finished and does nothing is worse than an
 * honest "not built yet": it makes it impossible to tell real progress from
 * decoration, which is exactly what the development brief forbids.
 */
export default function App() {
  return (
    <CapabilityProvider>
      <Shell>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route
            path="/omics"
            element={<Placeholder title="Omics Analysis" module="A" phase="Phase 4" />}
          />
          <Route
            path="/pathways"
            element={<Placeholder title="Pathway Explorer" module="C" phase="Phase 4" />}
          />
          <Route
            path="/proteins"
            element={<Placeholder title="Protein Structure" module="D" phase="Phase 5" />}
          />
          <Route
            path="/ligands"
            element={<Placeholder title="Ligand Analysis" module="E" phase="Phase 5" />}
          />
          <Route
            path="/docking"
            element={<Placeholder title="Molecular Docking" module="F" phase="Phase 6" />}
          />
          <Route
            path="/reports"
            element={<Placeholder title="Reports" module="H" phase="Phase 7" />}
          />
          <Route
            path="/documentation"
            element={<Placeholder title="Documentation" module="-" phase="Phase 8" />}
          />
          <Route
            path="/settings"
            element={<Placeholder title="Settings" module="-" phase="Phase 3" />}
          />
        </Routes>
      </Shell>
    </CapabilityProvider>
  )
}
