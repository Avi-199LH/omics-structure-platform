import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { ApiError, fetchCapabilities, type Capabilities } from '../api/client'

/**
 * Loads the backend's capability report once and shares it with the whole app.
 *
 * This is the mechanism behind the "no buttons that only look functional" rule.
 * The backend inspects its own environment at runtime — is the database up, is
 * Vina installed, is RDKit importable — and the interface disables what is
 * genuinely unavailable, showing the server's own explanation.
 */

interface CapabilityState {
  capabilities: Capabilities | null
  loading: boolean
  error: ApiError | null
  reload: () => void
}

const Context = createContext<CapabilityState>({
  capabilities: null,
  loading: true,
  error: null,
  reload: () => {},
})

export function CapabilityProvider({ children }: { children: ReactNode }) {
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<ApiError | null>(null)
  const [nonce, setNonce] = useState(0)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)

    fetchCapabilities()
      .then((data) => {
        if (!cancelled) setCapabilities(data)
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(
            err instanceof ApiError
              ? err
              : new ApiError(0, {
                  code: 'unknown_error',
                  message: 'Could not read the server capability report.',
                  detail: {},
                  retryable: true,
                }),
          )
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [nonce])

  return (
    <Context.Provider
      value={{ capabilities, loading, error, reload: () => setNonce((n) => n + 1) }}
    >
      {children}
    </Context.Provider>
  )
}

export function useCapabilities() {
  return useContext(Context)
}

/** Is one named capability usable, and if not, why not? */
export function useCapability(name: keyof Capabilities | undefined) {
  const { capabilities } = useCapabilities()
  if (!name || !capabilities) return { available: true as boolean, reason: undefined }
  const entry = capabilities[name]
  if (typeof entry === 'string') return { available: true as boolean, reason: undefined }
  return { available: entry.available, reason: entry.reason }
}
