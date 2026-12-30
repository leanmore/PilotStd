// stores/app.locale.test.ts — 语言单一入口回归（2026-12-30）
//
// 锁定「store.locale → i18n.global / <html lang> / localStorage / 后端偏好」链路：
//   1. 启动时本地已有 zh-CN / en / zh-TW 立即对齐（无需刷新、无需等登录）；
//   2. 运行时切换语言即时生效并写回 localStorage；
//   3. 非法语言值回退 zh-CN，且 store / i18n / html lang / localStorage 保持一致；
//   4. 登录后后端 ui.language 覆盖本地并同步 i18n/html lang；
//   5. 登录后变更语言经 useUserPreferences 500ms 防抖同步到后端偏好。
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { createPinia, setActivePinia } from 'pinia'

const mocks = vi.hoisted(() => ({
  getAll: vi.fn(),
  setAll: vi.fn(),
  httpGet: vi.fn(),
}))

vi.mock('@/stores/preferences', () => ({
  usePreferencesStore: () => ({ getAll: mocks.getAll, setAll: mocks.setAll }),
}))
vi.mock('@/api/http', () => ({
  default: { get: (...args: unknown[]) => mocks.httpGet(...args) },
  getApiErrorMessage: vi.fn(() => 'mock error'),
}))

const rawLocale = () => localStorage.getItem('pilotstd_locale')

/** 重新加载 store / i18n / useUserPreferences 模块，模拟一次全新页面启动 */
async function boot(storedLocale?: string) {
  localStorage.clear()
  if (storedLocale !== undefined) localStorage.setItem('pilotstd_locale', storedLocale)
  // index.html 静态 lang 为 zh-CN；启动后必须被对齐
  document.documentElement.lang = 'zh-CN'
  vi.resetModules()
  const { useAppStore } = await import('./app')
  const { i18n, savedLocale } = await import('@/i18n')
  const store = useAppStore()
  await nextTick()
  return { store, i18n, savedLocale }
}

beforeAll(() => {
  // jsdom 的 html 元素没有初始 lang 属性；补上与真实 index.html 相同的起点
  document.documentElement.lang = 'zh-CN'
})

describe('app store 语言同步', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.getAll.mockResolvedValue({})
    mocks.setAll.mockResolvedValue(undefined)
    mocks.httpGet.mockResolvedValue({ data: {} })
    setActivePinia(createPinia())
  })

  it.each([
    ['none', undefined, 'zh-CN', '首页'],
    ['en', 'en', 'en', 'Home'],
    ['zh-TW', 'zh-TW', 'zh-TW', '首頁'],
  ])('启动：localStorage=%s 时 i18n 与 <html lang> 立即一致', async (_label, stored, expected, home) => {
    const { store, i18n, savedLocale } = await boot(stored)
    expect(savedLocale).toBe(expected)
    expect(store.locale).toBe(expected)
    expect(i18n.global.locale.value).toBe(expected)
    expect(i18n.global.t('nav.home')).toBe(home)
    expect(document.documentElement.lang).toBe(expected)
  })

  it('启动：非法本地值回退 zh-CN 并回写 localStorage，不污染 i18n/html lang', async () => {
    const { store, i18n, savedLocale } = await boot('fr')
    expect(savedLocale).toBe('zh-CN')
    expect(store.locale).toBe('zh-CN')
    expect(i18n.global.locale.value).toBe('zh-CN')
    expect(document.documentElement.lang).toBe('zh-CN')
    expect(rawLocale()).toBe('zh-CN')
  })

  it('运行时切换：en → zh-TW → zh-CN 即时更新 i18n、<html lang>、localStorage', async () => {
    const { store, i18n } = await boot()
    const cases = [
      ['en', 'Home'],
      ['zh-TW', '首頁'],
      ['zh-CN', '首页'],
    ] as const
    for (const [locale, home] of cases) {
      store.locale = locale
      await nextTick()
      expect(store.locale).toBe(locale)
      expect(i18n.global.locale.value).toBe(locale)
      expect(i18n.global.t('nav.home')).toBe(home)
      expect(document.documentElement.lang).toBe(locale)
      expect(rawLocale()).toBe(locale)
    }
  })

  it('运行时非法值：归一为 zh-CN 并持久化一致（界面不落未知 locale）', async () => {
    const { store, i18n } = await boot('en')
    store.locale = 'fr'
    await nextTick()
    await nextTick()
    expect(store.locale).toBe('zh-CN')
    expect(i18n.global.locale.value).toBe('zh-CN')
    expect(document.documentElement.lang).toBe('zh-CN')
    expect(rawLocale()).toBe('zh-CN')
  })

  it('登录后：后端 ui.language 覆盖本地并同步 i18n / <html lang> / localStorage', async () => {
    mocks.getAll.mockResolvedValue({ ui: { language: 'zh-TW' } })
    const { store, i18n } = await boot('en')
    expect(store.locale).toBe('en')

    store.loggedIn = true
    await vi.waitFor(() => expect(store.locale).toBe('zh-TW'))
    await nextTick()
    expect(i18n.global.locale.value).toBe('zh-TW')
    expect(i18n.global.t('nav.home')).toBe('首頁')
    expect(document.documentElement.lang).toBe('zh-TW')
    expect(rawLocale()).toBe('zh-TW')
  })

  it('登录后：切换语言经 500ms 防抖把 ui.language 写回后端偏好', async () => {
    const { store } = await boot()
    store.loggedIn = true
    // 等 loadPreferences 完成（loadFromBackend 置初始化标记、/auth/me 返回）
    await vi.waitFor(() => expect(mocks.httpGet).toHaveBeenCalledWith('/auth/me'))
    await new Promise((resolve) => setTimeout(resolve, 0))
    mocks.setAll.mockClear()

    store.locale = 'en'
    await nextTick()
    expect(mocks.setAll).not.toHaveBeenCalled()

    await new Promise((resolve) => setTimeout(resolve, 650))
    expect(mocks.setAll).toHaveBeenCalled()
    const payload = mocks.setAll.mock.calls.at(-1)?.[0] as { ui?: { language?: string } }
    expect(payload.ui?.language).toBe('en')
  })
})
