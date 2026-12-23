// api/compliance.test.ts — P5 合规 API 契约：路径/方法/FormData/字段
import { beforeEach, describe, expect, it, vi } from 'vitest'

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn() }))
vi.mock('./http', () => ({ default: h }))
import {
  createReview,
  getAnnualDue,
  getComplianceStatus,
  getReview,
  listReviews,
  reconcileBasis,
  retryReview,
  reviewFinding,
  uploadPolicy,
} from './compliance'

describe('compliance API', () => {
  beforeEach(() => vi.clearAllMocks())

  it('uploadPolicy 用 FormData 字段 file/title 提交', async () => {
    h.post.mockResolvedValue({ data: { policy_document_id: 1, parse_status: 'parsed', clause_count: 2 } })
    const file = new File(['hello'], 'p.txt', { type: 'text/plain' })
    const result = await uploadPolicy(file, '测试制度')
    const [url, body] = h.post.mock.calls[0]
    expect(url).toBe('/compliance/policies')
    expect(body).toBeInstanceOf(FormData)
    expect((body as FormData).get('file')).toBe(file)
    expect((body as FormData).get('title')).toBe('测试制度')
    expect(result.clause_count).toBe(2)
  })

  it('reads lists/reviews/status/annual due with admin endpoints', async () => {
    h.get.mockResolvedValue({ data: {} })
    await listReviews(20)
    expect(h.get).toHaveBeenCalledWith('/compliance/reviews', { params: { limit: 20 } })
    await getReview(7)
    expect(h.get).toHaveBeenCalledWith('/compliance/reviews/7')
    await getAnnualDue()
    expect(h.get).toHaveBeenCalledWith('/compliance/admin/annual-due')
    await getComplianceStatus()
    expect(h.get).toHaveBeenCalledWith('/compliance/admin/status')
  })

  it('writes use POST/PATCH exact payloads; no direct LLM calls', async () => {
    h.post.mockResolvedValue({ data: { review: { id: 1 } } })
    h.patch.mockResolvedValue({ data: { review: { id: 1 } } })
    await createReview({ policy_document_id: 3, scope: { industry: ['m'] }, trigger_type: 'annual', supersedes_review_id: 2 })
    expect(h.post).toHaveBeenCalledWith('/compliance/reviews', {
      policy_document_id: 3, scope: { industry: ['m'] }, trigger_type: 'annual', supersedes_review_id: 2,
    })
    await retryReview(4)
    expect(h.post).toHaveBeenCalledWith('/compliance/reviews/4/retry')
    await reviewFinding(9, 'confirmed', 'ok')
    expect(h.patch).toHaveBeenCalledWith('/compliance/findings/9/review', { action: 'confirmed', note: 'ok' })
    await reconcileBasis()
    expect(h.post).toHaveBeenCalledWith('/compliance/admin/reconcile-basis')
  })
})
