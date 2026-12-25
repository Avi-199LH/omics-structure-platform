/**
 * Analysis settings: the parameters that change what the statistics mean.
 *
 * WHY THESE LIVE IN ONE PLACE
 * ---------------------------
 * Every one of these is part of the scientific question being asked, not a
 * display preference. The background set, the pathway size limits and the
 * significance threshold all change which pathways come out significant, so
 * two runs with different settings are not comparable.
 *
 * Keeping them here means one place defines the defaults, the Omics Analysis
 * page cannot drift from the Settings page, and every stored run records the
 * values it actually used.
 *
 * Persisted in localStorage, because a researcher who sets a background mode
 * for their experiment should not have to set it again on every page load.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react'

export interface AnalysisSettings {
  /** KEGG organism code. */
  organism: string
  /**
   * annotated_in_source: every gene KEGG annotates for this organism.
   * Comparable with published tools, which is why it is the default.
   *
   * user_supplied: only the genes the experiment actually measured. More
   * defensible statistically, but not comparable with anything else.
   */
  backgroundMode: 'annotated_in_source' | 'user_supplied'
  /** q-value below which a pathway is called significant. */
  significanceThreshold: number
  /** Pathways smaller than this are excluded before correction. */
  minPathwaySize: number
  /** Pathways larger than this are excluded before correction. */
  maxPathwaySize: number
}

export const DEFAULT_SETTINGS: AnalysisSettings = {
  organism: 'hsa',
  backgroundMode: 'annotated_in_source',
  significanceThreshold: 0.05,
  minPathwaySize: 5,
  maxPathwaySize: 500,
}

export const ORGANISMS = [
  { code: 'hsa', name: 'Homo sapiens (human)' },
  { code: 'mmu', name: 'Mus musculus (mouse)' },
  { code: 'rno', name: 'Rattus norvegicus (rat)' },
  { code: 'dre', name: 'Danio rerio (zebrafish)' },
] as const

const STORAGE_KEY = 'omics-platform.analysis-settings.v2'

interface SettingsContextValue {
  settings: AnalysisSettings
  update: (patch: Partial<AnalysisSettings>) => void
  reset: () => void
  isDefault: boolean
}

const SettingsContext = createContext<SettingsContextValue | null>(null)

function load(): AnalysisSettings {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return DEFAULT_SETTINGS
    const parsed = JSON.parse(raw) as Partial<AnalysisSettings>
    // Merged over the defaults rather than used directly: a stored value from
    // an older version of the app must not leave a field undefined and send
    // `undefined` into an enrichment request.
    return { ...DEFAULT_SETTINGS, ...parsed }
  } catch {
    return DEFAULT_SETTINGS
  }
}

export function SettingsProvider({ children }: { children: React.ReactNode }) {
  const [settings, setSettings] = useState<AnalysisSettings>(load)

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(settings))
    } catch {
      // Private browsing or a full quota. Settings still work for this
      // session; losing them on reload is not worth failing over.
    }
  }, [settings])

  const update = useCallback((patch: Partial<AnalysisSettings>) => {
    setSettings((current) => ({ ...current, ...patch }))
  }, [])

  const reset = useCallback(() => setSettings(DEFAULT_SETTINGS), [])

  const value = useMemo(
    () => ({
      settings,
      update,
      reset,
      isDefault:
        JSON.stringify(settings) === JSON.stringify(DEFAULT_SETTINGS),
    }),
    [settings, update, reset],
  )

  return (
    <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>
  )
}

export function useSettings(): SettingsContextValue {
  const context = useContext(SettingsContext)
  if (!context) {
    throw new Error('useSettings must be used inside a SettingsProvider')
  }
  return context
}
