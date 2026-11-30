// web/src/api/tasks.ts — 管道运行状态 / 逐条状态查询 API
import type { AxiosResponse } from 'axios'
import http from './http'
import type { PipelineItem, PipelineItemsResponse, PipelineRun } from '@/types/task'
import type { RouteTag } from '../types/route-tag'

/** 查询管道执行状态（2 秒轮询用） */
export async function getPipelineRun(runId: string): Promise<PipelineRun> {
  return (await http.get(`/tasks/runs/${runId}`)).data
}

/** 查询管道逐条状态（只读；含整次运行状态分布与分页，D-01~D-06） */
export async function getPipelineItems(
  runId: string,
  options?: { status?: string; limit?: number; offset?: number },
): Promise<PipelineItemsResponse> {
  const params: Record<string, string | number> = {}
  if (options?.status) params.status = options.status
  if (options?.limit != null) params.limit = options.limit
  if (options?.offset != null) params.offset = options.offset
  return (await http.get(`/pipeline/${runId}/items`, { params })).data
}

/** 请求停止 Web 管道；final=true 时确认进入 stopped。 */
export async function stopPipelineRun(runId: string, final = false): Promise<{ ok: boolean }> {
  return (await http.post(`/tasks/runs/${runId}/stop`, undefined, { params: { final } })).data
}

/** 恢复被服务重启中断的管道（Web B：从下一阶段继续）。 */
export async function resumePipelineRun(runId: string): Promise<{ ok: boolean }> {
  return (await http.post(`/tasks/runs/${runId}/resume`)).data
}

/** 下载任务 result_json 的结构化内容（D-04：队列页展示逐条失败原因） */
export interface TaskResult {
  standard_number?: string
  standard_name?: string
  source_site?: string
  download_url?: string
  retry_count?: number
  max_retries?: number
  saved_path?: string
  error_message?: string
  reason_code?: string
  retryable?: boolean
  next_retry_at?: string
  queue_attempts?: number
  [key: string]: unknown
}

export interface TaskItem {
  task_id: string
  task_type: string
  status: string
  total_items: number
  completed_items: number
  failed_items: number
  retry_count: number
  max_retries: number
  queue_name: string
  error_log: string
  result_json: string
  /** result_json 解析后的对象；空/损坏/非对象为 null（D-04） */
  result?: TaskResult | null
  created_at: string
  started_at: string
  finished_at: string
}

export interface TaskListResponse {
  total: number
  page: number
  page_size: number
  items: TaskItem[]
}

export interface TaskCancelResponse {
  ok: boolean
}

export function getTasks(options?: { routeTag?: RouteTag }): Promise<AxiosResponse<TaskListResponse>> {
  return http.get<TaskListResponse>('/tasks', options)
}

export function cancelTask(id: string | number): Promise<AxiosResponse<TaskCancelResponse>> {
  // click 触发，不加 routeTag（走 globalPool）
  return http.post<TaskCancelResponse>(`/tasks/${id}/cancel`)
}

export type { PipelineItem }
