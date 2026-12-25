import { Route, Routes } from 'react-router-dom'
import { Shell } from './components/layout/Shell'
import { CapabilityProvider } from './lib/CapabilityContext'
import { SettingsProvider } from './lib/SettingsContext'
import { OmicsAnalysis } from './pages/OmicsAnalysis'
import { Overview } from './pages/Overview'
import { PathwayExplorer } from './pages/PathwayExplorer'
import Documentation from './pages/Documentation'
import Settings from './pages/Settings'
import LigandAnalysis from './pages/LigandAnalysis'
import ProteinStructure from './pages/ProteinStructure'

/**
 * Route table.
 *
 * Overview, Omics Analysis, Pathway Explorer and Protein Structure are
 * implemented. Every other section renders `Placeholder`,
 * which states plainly which phase will build it rather than showing a mock
 * dashboard. A screen that looks finished and does nothing is worse than an
 * honest "not built yet": it makes it impossible to tell real progress from
 * decoration, which is exactly what the development brief forbids.
 */
export default function App() {
  return (
    <CapabilityProvider>
      <SettingsProvider>
        <Shell>
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/omics" element={<OmicsAnalysis />} />
            <Route path="/pathways" element={<PathwayExplorer />} />
            <Route path="/proteins" element={<ProteinStructure />} />
            <Route path="/ligands" element={<LigandAnalysis />} />
            <Route path="/documentation" element={<Documentation />} />
            <Route path="/settings" element={<Settings />} />
          </Routes>
        </Shell>
      </SettingsProvider>
    </CapabilityProvider>
  )
}
