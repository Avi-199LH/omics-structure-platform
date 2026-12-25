/**
 * The single place the frontend talks to the backend.
 *
 * Every request goes through `apiFetch`, which means the error envelope the
 * backend defines in app/errors.py is decoded in exactly one place. Components
 * receive either data or a typed `ApiError` and never have to inspect raw
 * responses.
 *
 * Why no direct calls to KEGG or PubChem from here: the browser must never
 * talk to an external scientific database directly. Doing so would scatter our
 * requests across every user's IP (which public APIs reasonably object to),
 * remove our caching and retry layer, and put the platform's request
 * signature into client-side code.
 */

export interface ApiErrorBody {
  code: string
  message: string
  detail: Record<string, unknown>
  retryable: boolean
}

export class ApiError extends Error {
  readonly code: string
  readonly detail: Record<string, unknown>
  readonly retryable: boolean
  readonly status: number

  constructor(status: number, body: ApiErrorBody) {
    super(body.message)
    this.name = 'ApiError'
    this.status = status
    this.code = body.code
    this.detail = body.detail ?? {}
    this.retryable = body.retryable ?? false
  }
}

const API_BASE = '/api/v1'

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response

  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    })
  } catch {
    // The network itself failed: the API is down, or the dev server is not
    // running. Say that plainly rather than showing an empty table.
    throw new ApiError(0, {
      code: 'network_unreachable',
      message:
        'Could not reach the analysis server. Check that the backend is running.',
      detail: {},
      retryable: true,
    })
  }

  if (!response.ok) {
    let body: ApiErrorBody
    try {
      const parsed = (await response.json()) as { error?: ApiErrorBody }
      body = parsed.error ?? {
        code: 'unknown_error',
        message: `The server returned HTTP ${response.status}.`,
        detail: {},
        retryable: response.status >= 500,
      }
    } catch {
      body = {
        code: 'unknown_error',
        message: `The server returned HTTP ${response.status} with no details.`,
        detail: {},
        retryable: response.status >= 500,
      }
    }
    throw new ApiError(response.status, body)
  }

  return (await response.json()) as T
}

// --- System ---------------------------------------------------------------

export interface CapabilityState {
  available: boolean
  reason?: string
  backend?: string
  path?: string
}

export interface Capabilities {
  database: CapabilityState
  cache: CapabilityState
  docking_engine: CapabilityState
  chemistry: CapabilityState
  ligand_preparation: CapabilityState
  structure_parsing: CapabilityState
  environment: string
}

/**
 * Read what this deployment can actually do.
 *
 * The app calls this once at startup and uses it to disable features that are
 * genuinely unavailable, showing the server's own reason. This is how the
 * "no buttons that only look functional" rule is enforced.
 */
export function fetchCapabilities(): Promise<Capabilities> {
  return apiFetch<Capabilities>('/health/capabilities')
}
