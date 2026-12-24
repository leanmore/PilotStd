// web/src/utils/complianceErrors.ts — 合规 API 错误码 → i18n key；绝不显示 [object Object]
import axios from 'axios'

export interface ComplianceErrorInfo {
  code: string
  messageKey: string
}

const CODE_KEYS: Record<string, string> = {
  network: 'compliance.errors.network',
  scope_required: 'compliance.errors.scope_required',
  policy_not_found: 'compliance.errors.policy_not_found',
  policy_not_ready_for_review: 'compliance.errors.policy_not_ready_for_review',
  no_usable_basis: 'compliance.errors.no_usable_basis',
  llm_disabled: 'compliance.errors.llm_disabled',
  llm_config_incomplete: 'compliance.errors.llm_config_incomplete',
  llm_daily_call_budget_exceeded: 'compliance.errors.budget_exceeded',
  llm_daily_token_budget_exceeded: 'compliance.errors.budget_exceeded',
  invalid_output: 'compliance.errors.invalid_output',
  timeout: 'compliance.errors.provider_failed',
  network_error: 'compliance.errors.provider_failed',
  http_429: 'compliance.errors.provider_failed',
  invalid_finding_transition: 'compliance.errors.invalid_finding_transition',
  basis_outdated_review: 'compliance.errors.basis_outdated_review',
  nothing_to_retry: 'compliance.errors.nothing_to_retry',
  unsupported_policy_type: 'compliance.errors.unsupported_policy_type',
  policy_magic_mismatch: 'compliance.errors.policy_magic_mismatch',
  empty_policy_file: 'compliance.errors.empty_policy_file',
  policy_file_too_large: 'compliance.errors.policy_file_too_large',
  scope_invalid: 'compliance.errors.scope_invalid',
  scope_adoption_invalid: 'compliance.errors.scope_adoption_invalid',
  invalid_finding_action: 'compliance.errors.invalid_finding_action',
  finding_not_found: 'compliance.errors.finding_not_found',
}

// P3 硬校验/P4 二次核对短码：统一归「模型输出未通过硬校验」，不暴露为未知错误。
const OUTPUT_PREFIXES = [
  'missing_', 'quote_', 'basis_', 'confidence_', 'terminal_', 'unexpected_', 'response_',
  'findings_', 'finding_not_', 'legal_clause_', 'policy_clause_', 'source_url_', 'invalid_json',
  'invalid_field_', 'invalid_verdict', 'invalid_issue_', 'invalid_severity', 'unsupported_response_',
  'no_issue_', 'potential_issue_', 'payload_', 'validation_',
]

function codeKey(code: string): string {
  // 已知短码精确映射；Provider/校验类前缀走兜底，避免把原始响应体当文案。
  if (CODE_KEYS[code]) return CODE_KEYS[code]
  if (OUTPUT_PREFIXES.some((p) => code.startsWith(p))) return 'compliance.errors.invalid_output'
  if (code.startsWith('http_')) return 'compliance.errors.provider_failed'
  if (code.startsWith('p4_')) return 'compliance.errors.output_mismatch'
  if (code.startsWith('policy_parse_failed')) return 'compliance.errors.parse_failed'
  return 'compliance.errors.unknown'
}

export function extractComplianceError(err: unknown): ComplianceErrorInfo {
  // 先处理 axios 响应里的 FastAPI detail（对象 {code} 或字符串）；网络错误单独识别。
  if (axios.isAxiosError(err)) {
    const detail = (err.response?.data as { detail?: unknown } | undefined)?.detail
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      const code = String((detail as { code?: unknown }).code || '')
      // 只接受短安全码；空/超长值不直接回显，避免把响应体注入界面。
      if (code && code.length <= 64) return { code, messageKey: codeKey(code) }
    }
    if (typeof detail === 'string' && detail.trim()) {
      return { code: 'http_error', messageKey: 'compliance.errors.unknown' }
    }
    // 无响应是网络异常，不能当成 HTTP 业务码或显示空文案。
    if (!err.response) return { code: 'network', messageKey: CODE_KEYS.network }
    return { code: `http_${err.response.status}`, messageKey: 'compliance.errors.http_error' }
  }
  if (err instanceof Error) {
    return { code: err.name || 'error', messageKey: 'compliance.errors.unknown' }
  }
  return { code: 'unknown', messageKey: 'compliance.errors.unknown' }
}

export function complianceErrorCode(err: unknown): string {
  return extractComplianceError(err).code
}

export function complianceErrorKey(code: string): string {
  return codeKey(code)
}
