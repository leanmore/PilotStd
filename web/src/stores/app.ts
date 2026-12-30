import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import http from '@/api/http'
import { THEMES, applyThemeToDom } from '@/config/themes'
import { useUserPreferences } from '@/composables/useUserPreferences'
import { migrateLegacyPreferences } from '@/lib/userStorage'
import { i18n, normalizeLocale } from '@/i18n'

export type ThemeId = keyof typeof THEMES

export const useAppStore = defineStore('app', () => {
  const sysDark = window.matchMedia('(prefers-color-scheme: dark)').matches
  const { theme: prefsTheme, locale: prefsLocale, loadFromBackend } = useUserPreferences()

  const defaultTheme: ThemeId = (prefsTheme.value as ThemeId) || (sysDark ? 'dark' : 'light')
  const theme = ref<ThemeId>(defaultTheme)
  // 类型保持 string（与既有 store 契约兼容）；取值仍经 normalizeLocale 归一
  const locale = ref<string>(normalizeLocale(prefsLocale.value || 'zh-CN'))
  const loggedIn = ref(false)
  const userId = ref(0)
  const username = ref('')
  const role = ref('user')
  const dashboardLocked = ref(true)
  const mustChangePassword = ref(false)
  const _initialized = ref(false)

  /** 从后端拉取偏好并覆盖本地（登录后调用） */
  async function loadPreferences() {
    if (!loggedIn.value) return
    if (_initialized.value) return
    // DB 标记为 1 时后端只允许改密/登出/me；跳过偏好接口，避免必被 403 的请求与拦截器重入。
    if (mustChangePassword.value) return

    try {
      await loadFromBackend()

      if (prefsTheme.value && prefsTheme.value in THEMES) {
        theme.value = prefsTheme.value as ThemeId
      }
      if (prefsLocale.value) {
        locale.value = prefsLocale.value
      }
    } catch { /* 保持 localStorage 值 */ }

    // 安全恢复身份：从服务端 JWT 获取，禁止信任客户端存储
    try {
      const { data } = await http.get('/auth/me')
      if (data.id) {
        userId.value = data.id
        migrateLegacyPreferences(data.id)
      }
      if (data.role) {
        role.value = data.role
      }
      if (data.username) {
        username.value = data.username
      }
      // 后端每次请求按 DB 重查，这里以 /auth/me 的数据库值为准刷新客户端双保险状态。
      mustChangePassword.value = Boolean(data.must_change_password)
    } catch { /* 未登录或 token 过期，保持默认值 */ }
    _initialized.value = true
  }

  // 登录成功后自动触发偏好拉取（覆盖显式登录与已登录直接访问两种场景）
  watch(loggedIn, (v) => { if (v) loadPreferences() })

  /** 清除用户状态（登出时调用） */
  function clearUser() {
    loggedIn.value = false
    userId.value = 0
    username.value = ''
    role.value = 'user'
    dashboardLocked.value = true
    mustChangePassword.value = false
    _initialized.value = false
  }

  /** 切换仪表盘布局锁定状态 */
  function toggleDashboardLock() {
    dashboardLocked.value = !dashboardLocked.value
  }

  watch(theme, v => {
    const tc = THEMES[v]
    if (tc) { try { applyThemeToDom(tc) } catch { /* SSR */ } }
    prefsTheme.value = v
  }, { immediate: true })

  // 语言单一入口：store.locale 是全局真相。变更时同步 i18n（组件文案即时切换）、
  // `<html lang>`（无障碍/浏览器语义）与用户偏好（localStorage + 防抖后端保存）。
  // 非法值在此归一为 zh-CN 并回写 prefsLocale，保证存储与界面一致；immediate 让启动
  // 时（含本地已有 en / zh-TW）立刻对齐，无需刷新或等登录后后端偏好返回。
  watch(locale, v => {
    const normalized = normalizeLocale(v)
    // 非法值先归一，避免无效 locale 污染 i18n/存储并导致重复回调。
    if (normalized !== v) {
      locale.value = normalized
      return
    }
    i18n.global.locale.value = normalized
    if (typeof document !== 'undefined') document.documentElement.lang = normalized
    prefsLocale.value = normalized
  }, { immediate: true })

  // NEW-17：matchMedia 监听器必须可 dispose —— 模块级 store 没有 onUnmounted，
  // 原实现注册后从不移除，HMR/重复挂载会累积监听器（与仓库其余 16 个文件
  // 的「成对注册/注销」口径不一致）。
  // 这里保留 mediaQueryList 与 handler 引用，导出 disposeSystemThemeListener()；
  // 正常运行时 store 是单例、只注册一次，故累积风险主要来自 HMR —— dispose 供 HMR
  // 与测试清理使用。
  let _mediaQueryList: MediaQueryList | null = null
  let _mediaHandler: ((e: MediaQueryListEvent) => void) | null = null
  try {
    _mediaQueryList = window.matchMedia('(prefers-color-scheme: dark)')
    _mediaHandler = (e: MediaQueryListEvent) => {
      if (!prefsTheme.value) theme.value = e.matches ? 'dark' : 'light'
    }
    _mediaQueryList.addEventListener('change', _mediaHandler)
  } catch { /* SSR / 不支持 matchMedia 的环境 */ }

  /** 注销系统主题监听（HMR / 测试清理用；正常单例运行无需调用） */
  function disposeSystemThemeListener(): void {
    if (_mediaQueryList && _mediaHandler) {
      _mediaQueryList.removeEventListener('change', _mediaHandler)
      _mediaQueryList = null
      _mediaHandler = null
    }
  }

  return { theme, locale, loggedIn, userId, username, role, dashboardLocked, mustChangePassword, loadPreferences, clearUser, toggleDashboardLock, disposeSystemThemeListener }
})
