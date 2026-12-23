// utils/complianceErrors.test.ts — 错误码映射；不得把后端 detail 显示成 [object Object]
import { describe, expect, it } from 'vitest'
import { AxiosError, AxiosHeaders } from 'axios'
import { complianceErrorKey, extractComplianceError } from './complianceErrors'

function axiosError(status?: number, data?: unknown) {
  const config = { headers: new AxiosHeaders() }
  if (status === undefined) return new AxiosError('network', 'ERR_NETWORK', config as never)
  return new AxiosError('http', 'ERR_BAD_RESPONSE', config as never, undefined, {
    status, statusText: 'x', headers: {}, config: config as never, data,
  })
}

describe('complianceErrors', () => {
  it('maps FastAPI detail object short codes to i18n keys', () => {
    expect(extractComplianceError(axiosError(409, { detail: { code: 'basis_outdated_review' } }))).toEqual({
      code: 'basis_outdated_review', messageKey: 'compliance.errors.basis_outdated_review',
    })
    expect(extractComplianceError(axiosError(422, { detail: { code: 'llm_disabled' } })).messageKey).toBe('compliance.errors.llm_disabled')
    expect(extractComplianceError(axiosError(422, { detail: { code: 'llm_daily_token_budget_exceeded' } })).messageKey).toBe('compliance.errors.budget_exceeded')
    expect(complianceErrorKey('p4_payload_mismatch')).toBe('compliance.errors.output_mismatch')
  })

  it('handles network/string detail/non-object without leaking object text', () => {
    expect(extractComplianceError(axiosError()).messageKey).toBe('compliance.errors.network')
    const stringDetail = extractComplianceError(axiosError(400, { detail: 'raw backend detail' }))
    expect(stringDetail.messageKey).toBe('compliance.errors.unknown')
    expect(extractComplianceError(new Error('boom')).messageKey).toBe('compliance.errors.unknown')
    expect(extractComplianceError('x').messageKey).toBe('compliance.errors.unknown')
  })
})
