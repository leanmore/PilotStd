// queryAggregate.test.ts — 全局聚合搜索 API 组装（GET /api/query/aggregate）
//
// 契约重点：
//   - query 与 max_sites 都放在 query params（默认 max_sites=6，与后端默认一致）；
//   - 只取 .data（页面直接消费响应体）；routeTag 透传给路由级 AbortController；
//   - 请求被取消时拦截器 resolve(null) ⇒ 这里归一为 null（页面忽略，不当错误）；
//   - 409（未启用）等失败原样抛出，由页面识别为「未启用」而非通用错误。
import { beforeEach, describe, expect, it, vi } from 'vitest'

const h = vi.hoisted(() => ({ get: vi.fn() }))
vi.mock('./http', () => ({ default: h }))

import { DEFAULT_AGGREGATE_MAX_SITES, getAggregateSearch } from './queryAggregate'

const payload = {
  enabled: true,
  query: 'GB/T 1.1-2020',
  elapsed_ms: 1234,
  items: [
    {
      standard_number: 'GB/T 1.1-2020',
      standard_name: '标准化工作导则 第1部分',
      status: '现行',
      status_key: 'active',
      confidence: 'exact',
      sources: ['std_gov', 'dbba'],
    },
  ],
  sites: [{ site: 'std_gov', ok: true, elapsed_ms: 120, count: 1, error: '' }],
  stats: { sites_total: 1, sites_ok: 1, sites_failed: 0, items: 1 },
}

describe('queryAggregate API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('GET /query/aggregate：query + 默认 max_sites=6 进 params，返回响应体', async () => {
    h.get.mockResolvedValueOnce({ data: payload })

    const result = await getAggregateSearch('GB/T 1.1-2020')

    expect(h.get).toHaveBeenCalledWith('/query/aggregate', {
      params: { query: 'GB/T 1.1-2020', max_sites: 6 },
    })
    expect(result).toEqual(payload)
  })

  it('显式 maxSites 覆盖默认值，routeTag 透传给路由级取消池', async () => {
    h.get.mockResolvedValueOnce({ data: payload })

    await getAggregateSearch('关键词', 3, '/aggregate')

    expect(h.get).toHaveBeenCalledWith('/query/aggregate', {
      params: { query: '关键词', max_sites: 3 },
      routeTag: '/aggregate',
    })
  })

  it('默认 max_sites 常量与后端 query.aggregate.max_sites 默认一致（6）', () => {
    expect(DEFAULT_AGGREGATE_MAX_SITES).toBe(6)
  })

  it('请求被路由切换取消（拦截器 resolve null）时返回 null，不当错误抛出', async () => {
    h.get.mockResolvedValueOnce(null)

    await expect(getAggregateSearch('GB/T 1.1-2020')).resolves.toBeNull()
  })

  it('409 未启用等失败原样抛出（不吞错，由页面展示明确提示）', async () => {
    const err = { response: { status: 409, data: { error: 'aggregate disabled (query.aggregate.enabled=false)' } } }
    h.get.mockRejectedValueOnce(err)

    await expect(getAggregateSearch('GB/T 1.1-2020')).rejects.toBe(err)
  })
})
