// web/src/utils/stdStatus.ts
// 标准状态（后端 `pilotstd/core/status.py`）在前端的**唯一事实源**。
//
// 契约（#32-C / R14-4c，2026-10-01）：
//   后端响应在原有 `status`（数据值，中文，**向后兼容**）之外同时给出 `status_key`
//   （稳定英文键：active/upcoming/withdrawn/superseded/voided/expired/pending/unknown）。
//   前端**一律比较 status_key**，不再比较中文文案 —— 这样状态判定与界面语言彻底解耦，
//   改文案不会静默破坏逻辑（原先 13 处中文比较需 `i18n-allow` 豁免，现已全部消除）。
//
// 注意：本文件只做**语义分级**（颜色/归属），不产出任何用户可见文案，
// 因此不需要 i18n key；状态文案仍由 locales 的既有键族提供。

export type StandardStatusKey =
  | 'active'
  | 'upcoming'
  | 'withdrawn'
  | 'superseded'
  | 'voided'
  | 'expired'
  | 'pending'
  | 'unknown'

/** 状态键 → 颜色语义分级（与后端语义一致：现行绿 / 废止族红 / 待确认黄 / 即将实施蓝 / 未知灰） */
export const STD_STATUS_SEVERITY: Record<StandardStatusKey, string> = {
  active: 'success',
  upcoming: 'info',
  withdrawn: 'danger',
  superseded: 'danger',
  voided: 'danger',
  expired: 'danger',
  pending: 'warn',
  unknown: 'secondary',
}

/** 废止族状态键（等价于后端 `ABOLISHED_STATUSES_WITH_EXPIRED`） */
export const ABOLISHED_STATUS_KEYS: readonly StandardStatusKey[] = [
  'withdrawn',
  'superseded',
  'voided',
  'expired',
]

/** 未知/缺失键的兜底颜色（与改造前各视图的兜底保持一致：默认灰） */
export const STD_STATUS_FALLBACK_SEVERITY = 'secondary'

/** 状态键 → 颜色语义；未知键回退 `fallback`（调用方可传入本视图原有的兜底色） */
export function severityOfStatusKey(key?: string | null, fallback: string = STD_STATUS_FALLBACK_SEVERITY): string {
  if (!key) return fallback
  return STD_STATUS_SEVERITY[key as StandardStatusKey] ?? fallback
}

/** 是否为现行（active）—— 供只需区分"现行/其它"的视图使用 */
export function isActiveStatusKey(key?: string | null): boolean {
  return key === 'active'
}

/** 是否为废止族状态键 */
export function isAbolishedStatusKey(key?: string | null): boolean {
  return !!key && ABOLISHED_STATUS_KEYS.includes(key as StandardStatusKey)
}

/**
 * 状态筛选下拉提交给后端的值：**英文键**（后端 `resolve_status_filter` 同时接受
 * 英文键与历史中文值，故老书签里的中文过滤参数仍然有效）。
 */
export const STD_STATUS_FILTER = {
  current: 'active',
  abolished: 'withdrawn',
  unknown: 'unknown',
} as const

/**
 * 本地命中原始状态（`file_index.status` 历史中文值 / 英文键）→ 状态键。
 *
 * 与后端 `pilotstd/core/status.py` 的 `normalize_status` + `STATUS_EN_KEYS` 口径一致：
 * `废止` / `已废止` → withdrawn、`未生效` → upcoming、`过期` → expired；
 * 英文键大小写不敏感（`Active` → active）。**只做键归一，不产出可见文案**；
 * 未知/空值返回 null，由调用方回退原始值或「未知」（不猜测语义）。
 * 中文项是历史数据契约值（非 UI 文案），不是写死的界面文案。
 */
const RAW_STATUS_KEYS: Record<string, StandardStatusKey> = {
  active: 'active',
  upcoming: 'upcoming',
  withdrawn: 'withdrawn',
  superseded: 'superseded',
  voided: 'voided',
  expired: 'expired',
  pending: 'pending',
  unknown: 'unknown',
  '现行': 'active', // i18n-allow: file_index 历史数据契约值（非 UI 文案）
  '即将实施': 'upcoming', // i18n-allow: file_index 历史数据契约值
  '未生效': 'upcoming', // i18n-allow: 历史兼容别名
  '废止': 'withdrawn', // i18n-allow: file_index 历史数据契约值
  '已废止': 'withdrawn', // i18n-allow: 规范拼写
  '被代替': 'superseded', // i18n-allow: file_index 历史数据契约值
  '作废': 'voided', // i18n-allow: file_index 历史数据契约值
  '过期': 'expired', // i18n-allow: file_index 历史数据契约值
  '待确认': 'pending', // i18n-allow: file_index 历史数据契约值
  '未知': 'unknown', // i18n-allow: file_index 历史数据契约值
}

/** 本地命中 raw status → 状态键；未知/空值返回 null（调用方决定回显 raw 或「未知」） */
export function localStatusKey(raw?: string | null): StandardStatusKey | null {
  const text = (raw ?? '').trim()
  // 空/空白值无法映射：返回 null，由调用方回退「未知」，避免把空白当有效状态
  if (!text) return null
  return RAW_STATUS_KEYS[text] ?? RAW_STATUS_KEYS[text.toLowerCase()] ?? null
}
