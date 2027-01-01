// archivePdfBackfill.test.ts — 历史 PDF 回填（GOV-06）Web 控制 API 组装
//
// 契约重点：4 个端点路径/方法/请求体必须与 docker/api/archive_pdf_backfill.py 一致（G-051）；
// routeTag 透传给路由级 AbortController（默认 /monitor/tasks）；start 必须显式带 confirm=true。
import { beforeEach, describe, expect, it, vi } from 'vitest'

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('./http', () => ({ default: h }))

import {
  ARCHIVE_PDF_BACKFILL_ROUTE_TAG,
  dryRunArchivePdfBackfill,
  getArchivePdfBackfillStatus,
  startArchivePdfBackfill,
  stopArchivePdfBackfill,
} from './archivePdfBackfill'

const STATUS = {
  running: false,
  run: {
    status: 'completed', running: false, run_id: 'run-1', started_at: '2027-01-01T00:00:00+08:00',
    finished_at: '2027-01-01T00:01:00+08:00', updated_at: '2027-01-01T00:01:00+08:00',
    stop_requested: false, error_code: '',
  },
  coverage: null,
  state: { found: false, run_id: '', started_at: '', updated_at: '', overall: null },
  report: {
    found: false, generated_at: '', dry_run: false, run_id: '', selection: null, run: null,
    overall: null, db_counts: {},
  },
}
const DRY_RUN = {
  dry_run: true,
  generated_at: '2027-01-01T00:00:00+08:00',
  selection: { file_index_rows: 3, active_pdf_rows: 3, candidates: 2, selected: 2, resumed: 1, excluded: { inactive: 1 } },
  coverage: null,
}

describe('archivePdfBackfill API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('status 走 GET /maintenance/archive-pdf-backfill/status，默认 /monitor/tasks routeTag 并解包 data', async () => {
    h.get.mockResolvedValueOnce({ data: STATUS })

    await expect(getArchivePdfBackfillStatus()).resolves.toEqual(STATUS)
    expect(h.get).toHaveBeenCalledWith('/maintenance/archive-pdf-backfill/status', {
      routeTag: '/monitor/tasks',
    })
  })

  it('status 透传调用方 routeTag', async () => {
    h.get.mockResolvedValueOnce({ data: STATUS })

    await getArchivePdfBackfillStatus('/settings')

    expect(h.get).toHaveBeenCalledWith('/maintenance/archive-pdf-backfill/status', {
      routeTag: '/settings',
    })
  })

  it('dry-run 走 POST（无请求体），带 routeTag，返回候选摘要', async () => {
    h.post.mockResolvedValueOnce({ data: DRY_RUN })

    await expect(dryRunArchivePdfBackfill()).resolves.toEqual(DRY_RUN)
    expect(h.post).toHaveBeenCalledWith(
      '/maintenance/archive-pdf-backfill/dry-run',
      undefined,
      { routeTag: '/monitor/tasks' },
    )
  })

  it('start 走 POST 且显式带 confirm=true（后端硬约束）', async () => {
    h.post.mockResolvedValueOnce({ data: { started: true, reason: '' } })

    await expect(startArchivePdfBackfill('/monitor/tasks')).resolves.toEqual({ started: true, reason: '' })
    expect(h.post).toHaveBeenCalledWith(
      '/maintenance/archive-pdf-backfill/start',
      { confirm: true },
      { routeTag: '/monitor/tasks' },
    )
  })

  it('stop 走 POST（无请求体），带 routeTag，返回幂等语义字段', async () => {
    h.post.mockResolvedValueOnce({ data: { stop_requested: false, running: false } })

    await expect(stopArchivePdfBackfill()).resolves.toEqual({ stop_requested: false, running: false })
    expect(h.post).toHaveBeenCalledWith(
      '/maintenance/archive-pdf-backfill/stop',
      undefined,
      { routeTag: '/monitor/tasks' },
    )
  })

  it('默认 routeTag 常量固定为 /monitor/tasks（卡片挂在运行与维护）', () => {
    expect(ARCHIVE_PDF_BACKFILL_ROUTE_TAG).toBe('/monitor/tasks')
  })
})
