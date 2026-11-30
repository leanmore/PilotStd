// web/src/utils/failureReason.ts — 失败原因机器键 → i18n key（下载/归档共用一份映射）
//
// 口径：后端 `reason_code` 是稳定机器键（见 pilotstd/download/failures.py 与
// pilotstd/task/item_status.py），**不在前端翻译值**，只按 key 取三语文案。
// 单一映射表的理由：同一 reason 会同时出现在下载队列（task_queue.result_json）与
// 管道逐条明细（pipeline_items）两个页面，两处各写一份必然漂移。

/** reason_code → i18n 叶子 key（`download.failure_reason.*`）。 */
export const FAILURE_REASON_KEYS: Record<string, string> = {
  // ── 下载 7 类（0.229）──
  no_adapter: 'download.failure_reason.no_adapter',
  requires_hcno: 'download.failure_reason.requires_hcno',
  adopted: 'download.failure_reason.adopted',
  network: 'download.failure_reason.network',
  auth: 'download.failure_reason.auth',
  not_found: 'download.failure_reason.not_found',
  other: 'download.failure_reason.other',
  // ── 归档/规范化 7 类（0.242，D-01）──
  file_missing: 'download.failure_reason.file_missing',
  permission: 'download.failure_reason.permission',
  parse_error: 'download.failure_reason.parse_error',
  move_error: 'download.failure_reason.move_error',
  timeout: 'download.failure_reason.timeout',
  conflict: 'download.failure_reason.conflict',
}

/** 取 reason 的 i18n key；未知 reason 回退 other（不把机器键漏给用户）。 */
export function failureReasonKey(reasonCode: string | null | undefined): string {
  const code = String(reasonCode || '').trim()
  return FAILURE_REASON_KEYS[code] || FAILURE_REASON_KEYS.other
}
