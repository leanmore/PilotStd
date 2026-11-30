// web/src/api/monitorTasks.test.ts — 后台任务可观测性只读 API 契约
//
// 契约：GET /monitor/task-runs（task_id / limit / offset 查询参数 + routeTag）
//       GET /monitor/task-health（routeTag）；返回完整 AxiosResponse 由调用方读 data。
import { beforeEach, describe, expect, it, vi } from 'vitest'

const h = vi.hoisted(() => ({ get: vi.fn() }))

vi.mock('./http', () => ({ default: h }))

import { getPipelineRuns, getTaskHealth, getTaskRuns } from './monitorTasks'

describe('monitorTasks API', () => {
  beforeEach(() => vi.clearAllMocks())

  it('getTaskRuns 走 GET /monitor/task-runs 并透传过滤与分页参数', async () => {
    const response = { status: 200, data: { total: 1, limit: 5, offset: 0, items: [] } }
    h.get.mockResolvedValueOnce(response)

    const result = await getTaskRuns(
      { task_id: 'auto_scan', limit: 5, offset: 0 },
      { routeTag: '/monitor/tasks' },
    )

    expect(h.get).toHaveBeenCalledWith('/monitor/task-runs', {
      params: { task_id: 'auto_scan', limit: 5, offset: 0 },
      routeTag: '/monitor/tasks',
    })
    expect(result).toBe(response)
  })

  it('getTaskHealth 走 GET /monitor/task-health 并透传 routeTag', async () => {
    const response = {
      status: 200,
      data: { generated_at: '2026-11-29T00:00:00Z', overdue_factor: 1.5, failure_threshold: 3, window_days: 30, tasks: [] },
    }
    h.get.mockResolvedValueOnce(response)

    const result = await getTaskHealth({ routeTag: '/monitor/tasks' })

    expect(h.get).toHaveBeenCalledWith('/monitor/task-health', { routeTag: '/monitor/tasks' })
    expect(result).toBe(response)
  })

  it('失败原样透传（由调用方降级）', async () => {
    const err = new Error('monitor down')
    h.get.mockRejectedValueOnce(err)

    await expect(getTaskHealth()).rejects.toBe(err)
  })

  it('getPipelineRuns 走 GET /monitor/pipeline-runs 并透传 limit/offset 与 routeTag', async () => {
    const response = { status: 200, data: { total: 0, limit: 10, offset: 0, items: [] } }
    h.get.mockResolvedValueOnce(response)

    const result = await getPipelineRuns({ limit: 10, offset: 0 }, { routeTag: '/monitor/tasks' })

    expect(h.get).toHaveBeenCalledWith('/monitor/pipeline-runs', {
      params: { limit: 10, offset: 0 },
      routeTag: '/monitor/tasks',
    })
    expect(result).toBe(response)
  })
})
