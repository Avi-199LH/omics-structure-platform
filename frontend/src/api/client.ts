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

// --- Analyses -------------------------------------------------------------

export interface Analysis {
  id: string
  name: string
  description: string | null
  organism: string
  omics_type: string
  created_at: string
  updated_at: string
}

export function createAnalysis(body: {
  name: string
  organism: string
  omics_type: string
}): Promise<Analysis> {
  return apiFetch<Analysis>('/analyses', { method: 'POST', body: JSON.stringify(body) })
}

export function listAnalyses(): Promise<Analysis[]> {
  return apiFetch<Analysis[]>('/analyses')
}

// --- Module A: identifier mapping ----------------------------------------

export interface MappedIdentifier {
  original: string
  detected_type: string
  status: 'mapped' | 'ambiguous' | 'unmapped' | 'duplicate'
  kegg_gene_id: string | null
  gene_symbol: string | null
  uniprot_accession: string | null
  mapping_source: string | null
  candidates: string[]
  note: string | null
}

export interface MappingResult {
  submitted_count: number
  unique_count: number
  mapped_count: number
  ambiguous_count: number
  unmapped_count: number
  duplicate_count: number
  mapping_rate: number
  organism: string
  input_set_id: string | null
  identifiers: MappedIdentifier[]
  mapped_kegg_gene_ids: string[]
}

export function mapIdentifiers(body: {
  identifiers: string
  organism: string
  analysis_id?: string
}): Promise<MappingResult> {
  return apiFetch<MappingResult>('/omics/map', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

// --- Module B: enrichment -------------------------------------------------

export interface EnrichmentResult {
  term_id: string
  term_name: string
  term_url: string | null
  overlap_count: number
  pathway_size: number
  query_size: number
  background_size: number
  expected_count: number
  p_value: number
  q_value: number
  fold_enrichment: number
  significant: boolean
  overlapping_genes: string[]
  overlapping_symbols: string[]
}

export interface EnrichmentResponse {
  run_id: string | null
  results: EnrichmentResult[]
  significant_count: number
  pathways_tested: number
  query_size: number
  background_size: number
  genes_not_in_background: string[]
  provenance: Record<string, unknown>
}

export function runEnrichment(body: {
  gene_ids: string[]
  organism: string
  analysis_id?: string
  input_set_id?: string
  significance_threshold?: number
}): Promise<EnrichmentResponse> {
  return apiFetch<EnrichmentResponse>('/enrichment', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}
