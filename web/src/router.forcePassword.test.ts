// router.forcePassword.test.ts — OBS-08 路由守卫：flagged 用户直达任意受保护路由必须落到强制改密页。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const h = vi.hoisted(() => ({ get: vi.fn() }))

vi.mock('@/api/http', () => ({
  default: { get: h.get },
  cancelByRouteTag: vi.fn(),
  notifyAuthChanged: vi.fn(),
  withAppBase: (url: string) => url,
}))
// LoginView is statically imported by the router; mock the API barrel so the router test does not
// pull every api module into the module graph.
vi.mock('@/api', () => ({
  login: vi.fn(),
  getLoginBackground: vi.fn().mockResolvedValue({ url: '' }),
}))
vi.mock('@/composables/useUserPreferences', () => ({
  useUserPreferences: () => ({
    theme: { value: 'light' },
    locale: { value: 'zh-CN' },
    loadFromBackend: vi.fn().mockResolvedValue(undefined),
  }),
}))
vi.mock('@/views/SettingsView.vue', () => ({ default: { template: '<div>settings-stub</div>' } }))
vi.mock('@/views/HomeView.vue', () => ({ default: { template: '<div>home-stub</div>' } }))

import router from './router'
import { useAppStore } from './stores/app'

const flaggedMe = { data: { id: 7, username: 'weakuser', role: 'user', must_change_password: true } }
const normalMe = { data: { id: 2, username: 'normal', role: 'user', must_change_password: false } }

describe('router OBS-08 强制改密守卫', () => {
  beforeEach(async () => {
    setActivePinia(createPinia())
    h.get.mockReset()
    await router.replace('/login')
  })

  it('刷新后直达 /settings：/auth/me 返回 flag=1 时改道强制改密页', async () => {
    h.get.mockResolvedValue(flaggedMe)
    const store = useAppStore()
    await router.push('/settings')
    expect(router.currentRoute.value.path).toBe('/change-password')
    expect(store.loggedIn).toBe(true)
    expect(store.mustChangePassword).toBe(true)
    expect(h.get).toHaveBeenCalledWith('/auth/me', { skipGlobalAuthRedirect: true })
  })

  it('已登录且 flag=1：直达 / 或 /settings 都被送回 /change-password', async () => {
    const store = useAppStore()
    store.loggedIn = true
    store.username = 'weakuser'
    store.role = 'user'
    store.mustChangePassword = true

    await router.push('/')
    expect(router.currentRoute.value.path).toBe('/change-password')

    await router.push('/settings')
    expect(router.currentRoute.value.path).toBe('/change-password')
  })

  it('刷新时直接停在 /change-password：/auth/me 返回 flag=1 时允许停留', async () => {
    h.get.mockResolvedValue(flaggedMe)
    const store = useAppStore()
    await router.push('/change-password')
    expect(router.currentRoute.value.path).toBe('/change-password')
    expect(store.loggedIn).toBe(true)
    expect(store.mustChangePassword).toBe(true)
  })

  it('flag=0 普通用户刷新后直达 /settings 不受影响', async () => {
    h.get.mockResolvedValue(normalMe)
    const store = useAppStore()
    await router.push('/settings')
    expect(router.currentRoute.value.path).toBe('/settings')
    expect(store.mustChangePassword).toBe(false)
    expect(store.username).toBe('normal')
  })

  it('flag=0 普通用户主动访问 /change-password 被送回主界面 /', async () => {
    h.get.mockResolvedValue(normalMe)
    const store = useAppStore()
    await router.push('/change-password')
    expect(router.currentRoute.value.path).toBe('/')
    expect(store.mustChangePassword).toBe(false)
  })
})
