// web/src/api/monitorTasks.ts — 后台任务可观测性只读 API（执行历史 / 健康度）
import type { AxiosResponse } from 'axios'
import http from './http'
import type { RouteTag } from '../types/route-tag'

/** 单条后台任务执行记录（status 为原始值，result 为归一后的展示值） */
export interface TaskRunItem {
  id: number
  task_id: string
  trigger: string
  started_at: string | null
  finished_at: string
  duration_ms: number | null
  status: string
  result: string
  error_summary: string | null
  /** 批次4：稳定失败原因码 + 三语 message_key + 可读摘要 + 计数（历史行计数为 null） */
  reason_code: string | null
  reason_key: string | null
  summary: string | null
  counts: TaskRunCounts | null
}

/** 单次执行的处理计数（历史行整组为 null，表示不可统计而非 0 条） */
export interface TaskRunCounts {
  processed: number | null
  succeeded: number | null
  failed: number | null
  skipped: number | null
}

export interface TaskRunsResponse {
  total: number
  limit: number
  offset: number
  items: TaskRunItem[]
}

/** 结构化停滞/异常原因（T-03：code + 三语 message_key + detail） */
export interface TaskHealthReason {
  code: string
  message_key: string
  detail: string
}

/** 单任务健康摘要（停滞判定为只读报告，不自动重启任务） */
export interface TaskHealthItem {
  task_id: string
  registered: boolean
  expected_interval_seconds: number | null
  next_run_at: string | null
  last_run_at: string | null
  last_status: string | null
  last_error: string | null
  last_success_at: string | null
  last_failure_at: string | null
  last_failure_reason_code: string | null
  last_failure_reason_key: string | null
  last_failure_reason_detail: string | null
  total_runs: number
  success_count: number
  partial_count: number
  failure_count: number
  skipped_count: number
  success_rate: number | null
  consecutive_failures: number
  avg_duration_ms: number | null
  overdue: boolean
  stalled: boolean
  reasons: TaskHealthReason[]
  reason_codes: string[]
}

export interface TaskHealthResponse {
  generated_at: string
  overdue_factor: number
  failure_threshold: number
  window_days: number
  tasks: TaskHealthItem[]
}

export interface TaskRunsQuery {
  task_id?: string
  limit?: number
  offset?: number
}

/** 链路（管道运行）单个阶段的耗时/计数（T-02/T-04） */
export interface PipelineStageItem {
  step: string
  status: string
  started_at: string | null
  finished_at: string | null
  duration_ms: number | null
  counts: Record<string, number>
  error: string | null
}

/** 一次批处理的链路摘要（outcome 为 run 终态；历史行为 unknown） */
export interface PipelineRunItem {
  run_id: string
  current_step: string
  status: string
  outcome: string
  trigger: string
  progress: number
  created_at: string
  updated_at: string
  finished_at: string | null
  duration_ms: number | null
  stages: PipelineStageItem[]
  error_summary: string | null
}

export interface PipelineRunsResponse {
  total: number
  limit: number
  offset: number
  items: PipelineRunItem[]
}

export interface PipelineRunsQuery {
  limit?: number
  offset?: number
}

/** 分页查询执行历史（可按 task_id 过滤） */
export function getTaskRuns(
  params: TaskRunsQuery,
  options?: { routeTag?: RouteTag },
): Promise<AxiosResponse<TaskRunsResponse>> {
  return http.get<TaskRunsResponse>('/monitor/task-runs', { params, ...options })
}

/** 查询全部任务健康度（只读） */
export function getTaskHealth(
  options?: { routeTag?: RouteTag },
): Promise<AxiosResponse<TaskHealthResponse>> {
  return http.get<TaskHealthResponse>('/monitor/task-health', options)
}

/** 查询最近批处理的链路摘要（只读，含每阶段耗时/计数） */
export function getPipelineRuns(
  params: PipelineRunsQuery = {},
  options?: { routeTag?: RouteTag },
): Promise<AxiosResponse<PipelineRunsResponse>> {
  return http.get<PipelineRunsResponse>('/monitor/pipeline-runs', { params, ...options })
}
