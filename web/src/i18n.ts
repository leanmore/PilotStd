// web/src/i18n.ts — 全局 i18n 实例（从 main.ts 抽出，供**非组件模块**调用）
//
// 组件内一律用 `useI18n()` 解构的 t；composable / 工具模块没有组件上下文，
// 只能用这里的 `i18n.global.t`。实例仍由 main.ts `app.use(i18n)` 注册，语言切换逻辑不变。
import { createI18n } from 'vue-i18n'
import { getItem } from '@/lib/storage'
import zhCN from './locales/zh-CN.json'
import en from './locales/en.json'
import zhTW from './locales/zh-TW.json'

/** 应用支持的界面语言（BCP 47）；store / `<html lang>` / 持久化统一使用这组值 */
export const SUPPORTED_LOCALES = ['zh-CN', 'zh-TW', 'en'] as const
export type AppLocale = (typeof SUPPORTED_LOCALES)[number]

/** 非法/缺失的语言值统一回退 zh-CN，避免未知 locale 只靠 fallback 渲染却污染 `<html lang>` 与存储 */
export function normalizeLocale(value: unknown): AppLocale {
  return (SUPPORTED_LOCALES as readonly unknown[]).includes(value) ? (value as AppLocale) : 'zh-CN'
}

const rawLocale = getItem('locale')
// 兼容旧版 JSON.stringify 写入的带引号值（如 "\"zh-CN\""）
export const savedLocale: AppLocale = normalizeLocale(rawLocale ? rawLocale.replace(/^"|"$/g, '') : 'zh-CN')

export const messages = {
  'zh-CN': zhCN,
  en,
  'zh-TW': zhTW,
}

export const i18n = createI18n({
  legacy: false,
  locale: savedLocale,
  fallbackLocale: 'zh-CN',
  messages,
})
