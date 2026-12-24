// web/src/api/compliance.ts — P5 合规审查 API（admin-only；与 P4/P5 后端契约一一对应）
import http from './http'

export type ItemState = 'pending' | 'reviewed_ok' | 'finding' | 'unverifiable' | 'invalid_output' | 'failed'
export type ReviewStatus = 'pending' | 'running' | 'incomplete' | 'completed' | 'failed'
export type FindingReviewStatus = 'pending' | 'confirmed' | 'rejected' | 'fixed'
export type FindingAction = 'confirmed' | 'rejected' | 'fixed'
export type Verdict = 'no_issue' | 'potential_issue' | 'unverifiable' | ''

export interface ComplianceBasis {
  snapshot_id: number
  policy_clause_id: number
  basis_kind: 'legal' | 'standard' | 'online' | string
  source_site: string
  source_id: string
  legal_clause_id: number | null
  clause_no: string
  standard_number: string
  text_hash: string
  text: string
  source_url: string
  status_at_review: string
  evidence_level: string
  adopted_witness: string
  usable_until_at_review: string
  based_on_generation_at_review: number
  coverage_annotation: string | null
  partial_coverage: boolean
  live_checked_at: string
  status_checked_at: string
  text_obtained_at: string
  frozen_at: string
  metadata: Record<string, unknown>
}

export interface ComplianceFinding {
  finding_id: number
  review_item_id: number
  policy_clause_id: number
  legal_clause_id: number | null
  basis_snapshot_id: number
  basis_snapshot: ComplianceBasis | null
  issue_type: string
  severity: 'low' | 'medium' | 'high' | string
  quote_policy: string
  quote_legal: string
  source_url: string
  reason: string
  suggestion: string
  confidence_raw: number
  confidence_penalty: number
  confidence_effective: number
  partial_coverage: boolean
  review_status: FindingReviewStatus
  reviewer: string
  review_note: string
  reviewed_at: string
  llm_call_log_id: number | null
}

export interface ComplianceLlmCall {
  id: number
  review_item_id: number | null
  attempt: number
  provider: string
  model: string
  status: string
  error_code: string
  input_tokens: number
  output_tokens: number
  usage_source: string
  cached: boolean
  latency_ms: number
  created_at: string
}

export interface ComplianceItem {
  item_id: number
  policy_clause_id: number
  clause_no: string
  path: string
  policy_text: string
  state: ItemState
  verdict: Verdict
  error_code: string
  attempt_count: number
  terminal_at: string
  llm_calls: ComplianceLlmCall[]
  basis: ComplianceBasis[]
  findings: ComplianceFinding[]
}

export interface ComplianceCoverage {
  total_items: number
  pending: number
  reviewed_ok: number
  finding: number
  unverifiable: number
  invalid_output: number
  failed: number
  terminal: number
  incomplete: number
  findings: number
  finding_review_status: Record<FindingReviewStatus, number>
  obligations: { enabled: boolean; status: string; counted_in_coverage: boolean }
}

export interface ComplianceQuality {
  gold_set_status: 'missing' | 'provided' | string
  recall: string
  precision: string
  false_positive_rate: string
  note: string
}

export interface ComplianceReviewMeta {
  id: number
  status: ReviewStatus
  stored_status: ReviewStatus
  completed: boolean
  complete: boolean
  incomplete_reasons: string[]
  trigger_type: string
  supersedes_review_id: number | null
  scope: Record<string, unknown>
  scope_hash: string
  prompt_set_version: string
  model_config: Record<string, unknown>
  basis_snapshot_hash: string
  basis_outdated_at: string
  basis_outdated_reason: string
  needs_rereview: boolean
  created_at: string
  started_at: string
  completed_at: string
  updated_at: string
}

export interface CompliancePolicyMeta {
  id: number
  title: string
  original_filename: string
  file_ext: string
  file_sha256: string
  size_bytes: number
  parse_status: string
  parse_error: string
  clause_count: number
  doc_no: string
  issuer: string
  effective_date: string
}

export interface ComplianceReport {
  review: ComplianceReviewMeta
  policy: CompliancePolicyMeta | null
  coverage: ComplianceCoverage
  items: ComplianceItem[]
  findings: ComplianceFinding[]
  llm_calls: ComplianceLlmCall[]
  quality: ComplianceQuality
  disclaimer: string
}

export interface PolicyUploadResponse {
  policy_document_id: number
  title: string
  original_filename: string
  file_ext: string
  file_sha256: string
  parse_status: string
  parse_error: string
  clause_count: number
  deduplicated: boolean
}

export interface ReviewSummary {
  id: number
  policy_document_id: number
  policy_title: string
  original_filename: string
  status: ReviewStatus
  trigger_type: string
  supersedes_review_id: number | null
  basis_outdated_at: string
  needs_rereview: number
  total_items: number
  findings_count: number
  pending_findings: number
  created_at: string
  completed_at: string
}

export interface AnnualDueItem {
  policy_document_id: number
  title: string
  last_completed_review_id: number | null
  last_completed_at: string
  reason: string
  suggested_scope: Record<string, unknown>
  has_scope: boolean
  latest_review_id: number | null
}

export interface ComplianceStatus {
  api_ready: boolean
  schema_version: number
  llm_enabled: boolean
  llm_provider: string
  llm_model: string
  storage_ready: boolean
  obligations_enabled: boolean
  scheduler_registered: boolean
  gold_set_status: string
  quality: string
}

export interface StandardAdoptionInput {
  standard_number: string
  adoption_basis: string
  adoption_evidence: string
}

export interface ScopePayload {
  industry?: string[]
  region?: string[]
  enterprise_type?: string[]
  product?: string[]
  business?: string[]
  standard_adoptions?: StandardAdoptionInput[]
}

export async function uploadPolicy(file: File, title = ''): Promise<PolicyUploadResponse> {
  const fd = new FormData()
  fd.append('file', file)
  fd.append('title', title)
  return (await http.post('/compliance/policies', fd)).data as PolicyUploadResponse
}

export async function listReviews(limit = 50): Promise<{ reviews: ReviewSummary[] }> {
  return (await http.get('/compliance/reviews', { params: { limit } })).data as { reviews: ReviewSummary[] }
}

export async function getReview(reviewId: number): Promise<ComplianceReport> {
  return (await http.get(`/compliance/reviews/${reviewId}`)).data as ComplianceReport
}

export async function createReview(payload: {
  policy_document_id: number
  scope: ScopePayload
  trigger_type?: string
  supersedes_review_id?: number | null
  run?: boolean
}): Promise<ComplianceReport> {
  return (await http.post('/compliance/reviews', payload)).data as ComplianceReport
}

export async function retryReview(reviewId: number): Promise<ComplianceReport> {
  return (await http.post(`/compliance/reviews/${reviewId}/retry`)).data as ComplianceReport
}

export async function reviewFinding(
  findingId: number,
  action: FindingAction,
  note = '',
): Promise<ComplianceReport> {
  return (await http.patch(`/compliance/findings/${findingId}/review`, { action, note })).data as ComplianceReport
}

export async function getAnnualDue(): Promise<{ due: AnnualDueItem[] }> {
  return (await http.get('/compliance/admin/annual-due')).data as { due: AnnualDueItem[] }
}

export async function reconcileBasis(): Promise<{ marked_count: number; marked_reviews: unknown[] }> {
  return (await http.post('/compliance/admin/reconcile-basis')).data as { marked_count: number; marked_reviews: unknown[] }
}

export async function getComplianceStatus(): Promise<ComplianceStatus> {
  return (await http.get('/compliance/admin/status')).data as ComplianceStatus
}
