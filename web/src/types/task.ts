// web/src/types/task.ts — 任务管道运行追踪类型定义

/** 管道五步阶段 */
export type PipelineStep = 'scan' | 'query' | 'download' | 'normalize' | 'archive'

/** 管道运行状态（`partial` = 有成功且有失败，D-05 批级派生状态） */
export type PipelineStatus =
  | 'pending'
  | 'running'
  | 'stopping'
  | 'stopped'
  | 'interrupted'
  | 'completed'
  | 'partial'
  | 'failed'

/** 管道运行记录（对应 GET /api/tasks/runs/{run_id} 响应） */
export interface PipelineRun {
  run_id: string
  current_step: PipelineStep
  status: PipelineStatus
  progress: number // 0–100
  step_results: Record<string, unknown>
  error_message: string
  created_at: string
  updated_at: string
}

/** 逐条状态（对应 GET /api/pipeline/{run_id}/items 的 items[]，D-01~D-06） */
export interface PipelineItem {
  standard_number: string
  standard_name: string
  status: string
  stage: string
  reason_code: string
  reason: string
  duration_ms: number
  stage_history: Array<{ stage: string; status: string; at: string; duration_ms: number }>
  created_at: string
  updated_at: string
}

/** 逐条状态分页响应；`by_status` 固定含全部状态键，是整次运行口径 */
export interface PipelineItemsResponse {
  run_id: string
  total: number
  run_total: number
  limit: number
  offset: number
  by_status: Record<string, number>
  items: PipelineItem[]
}
