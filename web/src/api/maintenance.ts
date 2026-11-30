// web/src/api/maintenance.ts — 受控维护操作（管理端）
//
// 后端契约见 docker/api/maintenance.py + pilotstd/monitor/maintenance_ops.py：
//   GET  /api/maintenance/ops                   列出操作契约（admin）
//   POST /api/maintenance/ops/{op_id}/dry-run   生成计划并签发一次性 plan_token（admin）
//   POST /api/maintenance/ops/{op_id}/apply     携带 plan_token + confirm=true 执行（admin）
import type { AxiosResponse } from 'axios'
import http from './http'

export type MaintenanceRiskLevel = 'low' | 'medium' | 'high'

export interface MaintenanceOpItem {
  op_id: string
  risk_level: MaintenanceRiskLevel | string
  mutates_db: boolean
  backup_required: boolean
  dry_run_supported: boolean
  timeout_seconds: number
  categories: string[]
}

export interface MaintenanceOpsResponse {
  ops: MaintenanceOpItem[]
}

export interface MaintenancePlanUpdate {
  table: string
  row_id: number
  column: string
  old: string | number | null
  new: string | number | null
}

export interface MaintenancePlanItem {
  category: string
  reason: string
  updates: MaintenancePlanUpdate[]
}

export interface MaintenancePlanCounts {
  planned_items: number
  planned_updates: number
  unresolved: number
  by_category: Record<string, number>
  checked: Record<string, number>
}

export interface MaintenanceDryRunResponse {
  op_id: string
  dry_run: boolean
  plan_hash: string
  plan_token: string
  expires_in_seconds: number
  counts: MaintenancePlanCounts
  items: MaintenancePlanItem[]
  items_truncated: boolean
  unresolved: Record<string, unknown>[]
  unresolved_truncated: boolean
  observed: Record<string, unknown>
  duration_ms: number
}

export interface MaintenanceApplyResponse {
  op_id: string
  plan_hash: string
  before: MaintenancePlanCounts
  after: MaintenancePlanCounts
  applied_rows: number
  already_clean: boolean
  audit_log_id: number
  backup_file: string
  duration_ms: number
}

export function listMaintenanceOps(): Promise<AxiosResponse<MaintenanceOpsResponse>> {
  return http.get<MaintenanceOpsResponse>('/maintenance/ops')
}

export function dryRunMaintenanceOp(opId: string): Promise<AxiosResponse<MaintenanceDryRunResponse>> {
  return http.post<MaintenanceDryRunResponse>(`/maintenance/ops/${opId}/dry-run`)
}

export function applyMaintenanceOp(
  opId: string,
  planToken: string,
): Promise<AxiosResponse<MaintenanceApplyResponse>> {
  return http.post<MaintenanceApplyResponse>(`/maintenance/ops/${opId}/apply`, {
    plan_token: planToken,
    confirm: true,
  })
}
