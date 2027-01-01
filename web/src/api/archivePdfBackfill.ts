// web/src/api/archivePdfBackfill.ts — 历史 PDF 回填（GOV-06）Web 控制 API
//
// 后端契约见 docker/api/archive_pdf_backfill.py（全部 admin；POST 走全局 CSRF）：
//   GET  /api/maintenance/archive-pdf-backfill/status   只读监控（覆盖率 + 运行 + state/report 摘要）
//   POST /api/maintenance/archive-pdf-backfill/dry-run  只读候选检查（不写 DB/state，不写审计）
//   POST /api/maintenance/archive-pdf-backfill/start    {"confirm": true} 后启动后台回填（默认续跑、单飞）
//   POST /api/maintenance/archive-pdf-backfill/stop     请求在当前文件完成后停止并保留断点
//
// 响应只含计数/状态/时间/安全错误码，不含路径、items、PDF 正文；本模块不拼接任何路径参数。
import http from './http'
import type { RouteTag } from '../types/route-tag'

/** 默认路由标签：回填卡片当前挂在“运行与维护 → 维护操作”标签内 */
export const ARCHIVE_PDF_BACKFILL_ROUTE_TAG: RouteTag = '/monitor/tasks'

/** 本地正文索引覆盖率（与 `/api/query/aggregate` 的 local_pdf_coverage 同口径） */
export interface ArchivePdfBackfillCoverage {
  total_active_pdfs: number
  indexed_active_pdfs: number
  unindexed_active_pdfs: number
  indexed_pages: number
  indexed_chars: number
  jobs: Record<string, number>
}

/** 候选/索引覆盖比 */
export interface ArchivePdfBackfillRatio {
  count: number
  known: number
  label: string
  ratio: number
}

/** 回填累计覆盖/页计数（后端已去掉 failed_pages 明细与 items） */
export interface ArchivePdfBackfillOverall {
  known_candidates: number
  attempted: number
  indexed_candidates: number
  completed: number
  partial: number
  skipped: number
  failed: number
  in_progress: number
  candidate_coverage: ArchivePdfBackfillRatio
  indexed_coverage: ArchivePdfBackfillRatio
  pages_total: number
  pages_indexed: number
  pages_ocr: number
  pages_exempt: number
  pages_failed: number
  text_rows: number
  index_chars: number
  failed_pages_count: number
  first_started_at: string
  last_finished_at: string
}

/** dry-run/报告候选计数（不含 candidate_ids/selected_ids） */
export interface ArchivePdfBackfillSelection {
  file_index_rows: number
  active_pdf_rows: number
  candidates: number
  selected: number
  resumed: number
  excluded: Record<string, number>
}

/** 一次运行的处理计数与时间（不含 processed_ids） */
export interface ArchivePdfBackfillRunSummary {
  processed: number
  completed: number
  partial: number
  skipped: number
  failed: number
  interrupted: boolean
  started_at: string
  finished_at: string
  elapsed_s: number
}

/** state 文件摘要（未找到时 found=false） */
export interface ArchivePdfBackfillState {
  found: boolean
  run_id: string
  started_at: string
  updated_at: string
  overall: ArchivePdfBackfillOverall | null
}

/** 最近脱敏报告摘要（未找到时 found=false） */
export interface ArchivePdfBackfillReport {
  found: boolean
  generated_at: string
  dry_run: boolean
  run_id: string
  selection: ArchivePdfBackfillSelection | null
  run: ArchivePdfBackfillRunSummary | null
  overall: ArchivePdfBackfillOverall | null
  db_counts: Record<string, number>
}

/** 当前/最近运行信息；status 为 idle/running/completed/failed/stopped/interrupted */
export interface ArchivePdfBackfillRunInfo {
  status: string
  running: boolean
  run_id: string
  started_at: string
  finished_at: string
  updated_at: string
  stop_requested: boolean
  error_code: string
}

/** `GET .../status` 响应 */
export interface ArchivePdfBackfillStatus {
  running: boolean
  run: ArchivePdfBackfillRunInfo
  coverage: ArchivePdfBackfillCoverage | null
  state: ArchivePdfBackfillState
  report: ArchivePdfBackfillReport
}

/** `POST .../dry-run` 响应：只读候选摘要 + 覆盖率 */
export interface ArchivePdfBackfillDryRun {
  dry_run: boolean
  generated_at: string
  selection: ArchivePdfBackfillSelection
  coverage: ArchivePdfBackfillCoverage | null
}

export interface ArchivePdfBackfillStartResult {
  started: boolean
  reason: string
}

export interface ArchivePdfBackfillStopResult {
  stop_requested: boolean
  running: boolean
}

/** 读取回填监控状态（只读，不写审计） */
export async function getArchivePdfBackfillStatus(
  routeTag: RouteTag = ARCHIVE_PDF_BACKFILL_ROUTE_TAG,
): Promise<ArchivePdfBackfillStatus> {
  return (await http.get('/maintenance/archive-pdf-backfill/status', { routeTag })).data
}

/** 只读候选检查（不写 DB/state/report/status，不写审计） */
export async function dryRunArchivePdfBackfill(
  routeTag: RouteTag = ARCHIVE_PDF_BACKFILL_ROUTE_TAG,
): Promise<ArchivePdfBackfillDryRun> {
  return (await http.post('/maintenance/archive-pdf-backfill/dry-run', undefined, { routeTag })).data
}

/** 启动后台回填（必须带 confirm=true；后端仍会再次校验并写审计） */
export async function startArchivePdfBackfill(
  routeTag: RouteTag = ARCHIVE_PDF_BACKFILL_ROUTE_TAG,
): Promise<ArchivePdfBackfillStartResult> {
  return (await http.post('/maintenance/archive-pdf-backfill/start', { confirm: true }, { routeTag })).data
}

/** 请求停止后台回填（仅置停止事件，当前文件完成后收口） */
export async function stopArchivePdfBackfill(
  routeTag: RouteTag = ARCHIVE_PDF_BACKFILL_ROUTE_TAG,
): Promise<ArchivePdfBackfillStopResult> {
  return (await http.post('/maintenance/archive-pdf-backfill/stop', undefined, { routeTag })).data
}
