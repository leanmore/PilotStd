/**
 * 后台任务 id → 三语任务名的唯一映射（`/monitor/tasks` 运行与维护页的调度/健康视图共用；旧 `/scheduler` 仅兼容跳转）。
 *
 * 为什么界面不直接显示 task id：`auto_scan` / `defense_probe` 这类值是
 * 日志、API 与排障用的**内部标识**，对用户不可读。界面主字段显示三语任务名，
 * 原始 id 只作副行 / `title` 悬浮提示，保留排障入口。
 *
 * 维护约定：`docker/scheduler.py` / `docker/app.py` 通过 `register_job_func()`
 * 注册新任务 id 时，必须**同批**在本表与三份 `web/src/locales/{zh-CN,zh-TW,en}.json`
 * 的 `task_name.*` 下补齐；未登记的 id 回退原 id 显示（见 `taskLabelOrId`），
 * 不会出现空白单元格。本表显式列出、禁止运行时拼接键（G-040 才能覆盖全部文案）。
 */

/** 任务 id → 语言包键（`task_name.<id>`） */
export const TASK_LABEL_KEYS: Record<string, string> = {
  auto_scan: 'task_name.auto_scan',
  auto_announce: 'task_name.auto_announce',
  auto_backup: 'task_name.auto_backup',
  auto_health_check: 'task_name.auto_health_check',
  auto_archive_retry: 'task_name.auto_archive_retry',
  date_reminder: 'task_name.date_reminder',
  pending_missing_check: 'task_name.pending_missing_check',
  validity_check: 'task_name.validity_check',
  defense_probe: 'task_name.defense_probe',
  data_reconcile: 'task_name.data_reconcile',
  backup_drill: 'task_name.backup_drill',
  task_progress_report: 'task_name.task_progress_report',
  validity_queue_drain: 'task_name.validity_queue_drain',
  release_suppressed: 'task_name.release_suppressed',
  notification_cleanup: 'task_name.notification_cleanup',
  retention_cleanup: 'task_name.retention_cleanup',
  adapter_health: 'task_name.adapter_health',
  download_retry_drain: 'task_name.download_retry_drain',
  maintenance_op_dry_run: 'task_name.maintenance_op_dry_run',
  maintenance_op_apply: 'task_name.maintenance_op_apply',
}

/** 翻译函数：与 vue-i18n `t` 兼容的最小子集 */
export type TaskLabelTranslator = (key: string) => string

/**
 * 已登记任务返回三语任务名；未登记 / 空 id 返回空串（交给调用方决定回退策略）。
 */
export function taskLabel(id: string | null | undefined, t: TaskLabelTranslator): string {
  const key = id ? TASK_LABEL_KEYS[id] : undefined
  return key ? t(key) : ''
}

/**
 * 同 `taskLabel`，但未登记 / 空 id 回退原 id —— 界面主字段用这个，保证永不空白。
 */
export function taskLabelOrId(id: string | null | undefined, t: TaskLabelTranslator): string {
  return taskLabel(id, t) || id || ''
}
