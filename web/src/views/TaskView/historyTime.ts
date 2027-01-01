/**
 * historyTime.ts — 本地任务历史的时间显示助手。
 *
 * 新记录写入 ISO-8601 时间点；显示时按当前应用语言格式化，切换语言后同一记录可重绘。
 * 旧记录保存的是创建时的格式化字符串，无法可靠反解（locale/时区/月日顺序都可能丢失），
 * 因此只识别严格的 ISO 形态，其余值原样显示，不做迁移、不猜测。
 */

/** 只认带 T 和时区的 ISO-8601（toISOString 及等价偏移）；旧 toLocaleString 输出不会匹配。 */
const ISO_TIME_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?(?:Z|[+-]\d{2}:\d{2})$/

export function formatHistoryTime(value: unknown, locale: string): string {
  // 空值或非字符串记录按无效输入返回空串，避免页面显示 undefined 或抛错。
  if (typeof value !== 'string' || value === '') return ''
  // 旧记录与非法值原样保留，避免把旧格式误解析成错误时间点。
  if (!ISO_TIME_RE.test(value)) return value
  const date = new Date(value)
  // 形态像 ISO 但日期无效（如 2026-13-40T99:99:99Z）时回退原文，避免显示 Invalid Date。
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString(locale)
}
