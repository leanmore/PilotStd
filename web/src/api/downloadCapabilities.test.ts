// downloadCapabilities.test.ts — 下载能力批量标注 API 组装（GET /download/capabilities）
//
// 契约重点：
//   - numbers 去空白/去重/逗号拼接；上限 200（与后端一致），空列表不发请求；
//   - source_sites 仅在有值时传，按下标与 numbers 对齐；
//   - routeTag 透传给路由级 AbortController；取消时拦截器 resolve(null) → 返回 null；
//   - 失败原样抛出，由调用方降级（页面不渲染徽标，不打断搜索）。
import { beforeEach, describe, expect, it, vi } from 'vitest'

const h = vi.hoisted(() => ({ get: vi.fn() }))
vi.mock('./http', () => ({ default: h }))

import { MAX_CAPABILITY_NUMBERS, getDownloadCapabilities } from './downloadCapabilities'

const payload = {
  capabilities: {
    'GB 2894-2025': {
      downloadable: true,
      type: 'full_text',
      adapter: 'openstd_download',
      reason: 'full_text_available',
      requires_hcno: true,
    },
  },
}

describe('downloadCapabilities API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('去空白/去重后逗号拼接进 params，返回 capabilities', async () => {
    h.get.mockResolvedValueOnce({ data: payload })

    const result = await getDownloadCapabilities([' GB 2894-2025 ', '', 'GB 2894-2025'])

    expect(h.get).toHaveBeenCalledWith('/download/capabilities', {
      params: { numbers: 'GB 2894-2025' },
    })
    expect(result).toEqual(payload)
  })

  it('有 source_sites 时按原样逗号拼接（与 numbers 对齐）', async () => {
    h.get.mockResolvedValueOnce({ data: payload })

    await getDownloadCapabilities(['GB 2894-2025', 'AQ/T 9007-2019'], undefined, ['std_gov', 'hbba'])

    expect(h.get).toHaveBeenCalledWith('/download/capabilities', {
      params: { numbers: 'GB 2894-2025,AQ/T 9007-2019', source_sites: 'std_gov,hbba' },
    })
  })

  it('routeTag 透传给路由级取消池', async () => {
    h.get.mockResolvedValueOnce({ data: payload })

    await getDownloadCapabilities(['GB 2894-2025'], '/aggregate')

    expect(h.get).toHaveBeenCalledWith('/download/capabilities', {
      params: { numbers: 'GB 2894-2025' },
      routeTag: '/aggregate',
    })
  })

  it('空列表直接返回空结果且不发请求（聚合页空结果场景）', async () => {
    await expect(getDownloadCapabilities([])).resolves.toEqual({ capabilities: {} })
    expect(h.get).not.toHaveBeenCalled()
  })

  it('超过上限时截断到 MAX_CAPABILITY_NUMBERS（与后端 200 一致）', async () => {
    h.get.mockResolvedValueOnce({ data: { capabilities: {} } })
    const numbers = Array.from({ length: MAX_CAPABILITY_NUMBERS + 5 }, (_, i) => `GB ${i}-2020`)

    await getDownloadCapabilities(numbers)

    const params = h.get.mock.calls[0][1].params as { numbers: string }
    expect(params.numbers.split(',')).toHaveLength(MAX_CAPABILITY_NUMBERS)
  })

  it('请求被路由切换取消（拦截器 resolve null）时返回 null', async () => {
    h.get.mockResolvedValueOnce(null)

    await expect(getDownloadCapabilities(['GB 2894-2025'])).resolves.toBeNull()
  })

  it('失败原样抛出（由页面降级为不渲染徽标）', async () => {
    const err = new Error('network down')
    h.get.mockRejectedValueOnce(err)

    await expect(getDownloadCapabilities(['GB 2894-2025'])).rejects.toBe(err)
  })
})
