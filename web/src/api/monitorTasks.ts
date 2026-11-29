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
}

export interface TaskRunsResponse {
  total: number
  limit: number
  offset: number
  items: TaskRunItem[]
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
  total_runs: number
  success_count: number
  failure_count: number
  skipped_count: number
  success_rate: number | null
  consecutive_failures: number
  avg_duration_ms: number | null
  overdue: boolean
  stalled: boolean
  reasons: string[]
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
