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
  /** Which population the query is compared against. Changes every p-value. */
  background_mode?: 'ANNOTATED_IN_SOURCE' | 'USER_SUPPLIED'
  /** Applied before multiple-testing correction, so it changes the q-values. */
  min_pathway_size?: number
  max_pathway_size?: number
}): Promise<EnrichmentResponse> {
  return apiFetch<EnrichmentResponse>('/enrichment', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export interface InputSetSummary {
  id: string
  source_filename: string | null
  submitted_count: number
  unique_count: number
  mapped_count: number
  mapping_rate: number
  created_at: string
}

export interface EnrichmentRunSummary {
  id: string
  input_set_id: string
  source: string
  organism: string
  background_size: number
  query_size: number
  pathways_tested: number
  significant_count: number
  significance_threshold: number
  source_version: string | null
  created_at: string
}

export interface AnalysisDetail extends Analysis {
  input_sets: InputSetSummary[]
  enrichment_runs: EnrichmentRunSummary[]
}

export function getAnalysis(id: string): Promise<AnalysisDetail> {
  return apiFetch<AnalysisDetail>(`/analyses/${encodeURIComponent(id)}`)
}

// --- Module C: pathway explorer ------------------------------------------

export interface PathwayNode {
  entry_id: string
  entry_type: string
  kegg_ids: string[]
  label: string
  x: number
  y: number
  width: number
  height: number
  shape: string
  highlighted: boolean
  matched_gene_ids: string[]
}

export interface PathwayEdge {
  source_entry_id: string
  target_entry_id: string
  relation_type: string
  relation_label: string
  subtypes: string[]
}

export interface PathwayMapData {
  pathway_id: string
  title: string
  organism: string
  kegg_url: string
  width: number
  height: number
  nodes: PathwayNode[]
  edges: PathwayEdge[]
  highlighted_count: number
  attribution: string
}

/** KEGG entry types that represent a protein product worth opening. */
export const GENE_LIKE_TYPES = new Set(['gene', 'ortholog', 'enzyme'])

export function isGeneLike(node: PathwayNode): boolean {
  return GENE_LIKE_TYPES.has(node.entry_type)
}

export function fetchPathwayMap(
  pathwayId: string,
  geneIds: string[] = [],
): Promise<PathwayMapData> {
  const query = geneIds.length > 0 ? `?genes=${encodeURIComponent(geneIds.join(','))}` : ''
  return apiFetch<PathwayMapData>(
    `/pathways/${encodeURIComponent(pathwayId)}/map${query}`,
  )
}

// -- Module D: protein structure ----------------------------------------

export interface StructureSummary {
  /** 'experimental' or 'predicted'. Never absent: see the backend schema. */
  kind: 'experimental' | 'predicted'
  source: string
  external_id: string
  title: string | null
  experimental_method: string | null
  resolution_angstrom: number | null
  modelled_residue_count: number | null
  model_version: string | null
  mean_plddt: number | null
  coordinates_url: string | null
  cif_url: string | null
  source_url: string
  confidence_note: string | null
}

export interface ProteinResponse {
  accession: string
  uniprot_id: string | null
  protein_name: string | null
  gene_symbol: string | null
  organism_name: string | null
  sequence: string | null
  sequence_length: number | null
  reviewed: boolean
  uniprot_url: string
  structures: StructureSummary[]
  total_pdb_entries: number
  alphafold_available: boolean
  default_structure_id: string | null
  notes: string[]
}

/** Look up a protein by UniProt accession, gene symbol or KEGG gene ID. */
export function fetchProtein(
  identifier: string,
  organism = 'hsa',
): Promise<ProteinResponse> {
  return apiFetch<ProteinResponse>(
    `/proteins/${encodeURIComponent(identifier)}?organism=${encodeURIComponent(organism)}`,
  )
}

/**
 * URL for a structure's coordinates, served by our backend.
 *
 * Deliberately not a direct link to files.rcsb.org or alphafold.ebi.ac.uk:
 * Module F must dock the same bytes that were displayed here, and that only
 * holds if one place fetches them.
 */
export function coordinatesUrl(
  structure: StructureSummary,
  fmt: 'pdb' | 'cif' = 'pdb',
): string {
  return `${API_BASE}/structures/${structure.kind}/${encodeURIComponent(
    structure.external_id,
  )}/coordinates?fmt=${fmt}`
}

// -- Module E: ligand analysis ------------------------------------------

export interface LigandDescriptors {
  molecular_weight: number
  exact_mass: number
  logp: number
  hbd: number
  hba: number
  rotatable_bonds: number
  tpsa: number
  heavy_atoms: number
  rings: number
  aromatic_rings: number
  formal_charge: number
  canonical_smiles: string
  molecular_formula: string
  /** Software and version behind every number above. */
  computed_with: string
  lipinski_violations: string[]
}

export interface PubChemInfo {
  cid: number
  name: string | null
  iupac_name: string | null
  inchikey: string | null
  molecular_formula: string | null
  url: string
  properties: Record<string, unknown>
}

export interface LigandResponse {
  query: string
  structure_source: string
  descriptors: LigandDescriptors
  /** 2D depiction drawn by RDKit on the server. */
  svg_2d: string
  pubchem: PubChemInfo | null
  alternative_cids: number[]
  notes: string[]
  lipinski_thresholds: Record<string, number>
}

/** Analyse a ligand by compound name, PubChem CID or SMILES string. */
export function analyseLigand(query: string): Promise<LigandResponse> {
  return apiFetch<LigandResponse>(
    `/ligands/analyse?query=${encodeURIComponent(query)}`,
  )
}
