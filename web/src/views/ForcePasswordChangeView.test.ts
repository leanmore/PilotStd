// web/src/views/ForcePasswordChangeView.test.ts — OBS-08 强制改密页：校验、成功闭环、退出与三语。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createRouter, createMemoryHistory } from 'vue-router'
import { createPinia, setActivePinia } from 'pinia'
import PrimeVue from 'primevue/config'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'

const h = vi.hoisted(() => ({ changePassword: vi.fn(), post: vi.fn(), notifyAuthChanged: vi.fn() }))

vi.mock('@/api/auth', () => ({ changePassword: h.changePassword }))
vi.mock('@/api/http', () => ({
  default: { post: h.post, get: vi.fn() },
  notifyAuthChanged: h.notifyAuthChanged,
}))
vi.mock('@/composables/useUserPreferences', () => ({
  useUserPreferences: () => ({
    theme: { value: 'light' },
    locale: { value: 'zh-CN' },
    loadFromBackend: vi.fn().mockResolvedValue(undefined),
  }),
}))

import ForcePasswordChangeView from './ForcePasswordChangeView.vue'
import { useAppStore } from '@/stores/app'

type Locale = 'zh-CN' | 'zh-TW' | 'en'
const locales = { 'zh-CN': zhCN, 'zh-TW': zhTW, en } as const

function makeI18n(locale: Locale) {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

async function mountPage(locale: Locale = 'zh-CN') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useAppStore()
  store.loggedIn = true
  store.userId = 7
  store.username = 'weakuser'
  store.role = 'user'
  store.mustChangePassword = true
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/change-password', component: ForcePasswordChangeView },
      { path: '/login', component: { template: '<div class="login-stub">Login</div>' } },
      { path: '/', component: { template: '<div class="home-stub">Home</div>' } },
    ],
  })
  await router.push('/change-password')
  await router.isReady()
  const wrapper = mount(ForcePasswordChangeView, {
    global: { plugins: [pinia, router, PrimeVue, makeI18n(locale)] },
  })
  return { wrapper, store, router }
}

async function fill(wrapper: Awaited<ReturnType<typeof mountPage>>['wrapper'], oldPw: string, newPw: string, confirmPw: string) {
  const inputs = wrapper.findAll('input')
  expect(inputs).toHaveLength(3)
  await inputs[0].setValue(oldPw)
  await inputs[1].setValue(newPw)
  await inputs[2].setValue(confirmPw)
}

async function submit(wrapper: Awaited<ReturnType<typeof mountPage>>['wrapper']) {
  await wrapper.find('form').trigger('submit')
  await flushPromises()
}

beforeEach(() => {
  vi.clearAllMocks()
  h.changePassword.mockReset()
  h.post.mockReset()
})

describe('ForcePasswordChangeView 结构与无跳过入口', () => {
  it('有旧密码/新密码/确认三个输入，只有提交与退出两个动作，无跳过/稍后/进入主界面入口', async () => {
    const { wrapper, store } = await mountPage('zh-CN')
    expect(wrapper.findAll('input[type="password"]')).toHaveLength(3)
    const labels = wrapper.findAll('button').map((b) => b.text().trim())
    expect(labels).toEqual([zhCN.auth.force_password.submit, zhCN.auth.force_password.logout])
    expect(wrapper.findAll('a')).toHaveLength(0)
    expect(wrapper.find('.home-stub').exists()).toBe(false)
    expect(store.mustChangePassword).toBe(true)
    expect(store.loggedIn).toBe(true)
  })
})

describe('ForcePasswordChangeView 前端校验', () => {
  it('任一字段为空 → 必填提示，不发请求', async () => {
    const { wrapper } = await mountPage('zh-CN')
    await submit(wrapper)
    expect(wrapper.find('[role="alert"]').text()).toBe(zhCN.auth.force_password.err_required)
    expect(h.changePassword).not.toHaveBeenCalled()
  })

  it('新密码太短/缺字母/缺数字 → 复用 register.* 同序规则错误，不发请求', async () => {
    const { wrapper } = await mountPage('zh-CN')
    await fill(wrapper, 'OldPass123', 'short', 'short')
    await submit(wrapper)
    expect(wrapper.find('[role="alert"]').text()).toBe(zhCN.register.password_too_short)

    await fill(wrapper, 'OldPass123', '12345678', '12345678')
    await submit(wrapper)
    expect(wrapper.find('[role="alert"]').text()).toBe(zhCN.register.password_need_letter)

    await fill(wrapper, 'OldPass123', 'abcdefgh', 'abcdefgh')
    await submit(wrapper)
    expect(wrapper.find('[role="alert"]').text()).toBe(zhCN.register.password_need_digit)
    expect(h.changePassword).not.toHaveBeenCalled()
  })

  it('两次新密码不一致 → 提示不一致，不发请求', async () => {
    const { wrapper } = await mountPage('zh-CN')
    await fill(wrapper, 'OldPass123', 'NewStrongPass456', 'DifferentPass456')
    await submit(wrapper)
    expect(wrapper.find('[role="alert"]').text()).toBe(zhCN.auth.force_password.err_mismatch)
    expect(h.changePassword).not.toHaveBeenCalled()
  })

  it.each<[Locale, string]>([
    ['zh-CN', zhCN.register.password_too_short],
    ['zh-TW', zhTW.register.password_too_short],
    ['en', en.register.password_too_short],
  ])('三语策略错误 %s 不显示裸 key', async (locale, expected) => {
    const { wrapper } = await mountPage(locale)
    await fill(wrapper, 'OldPass123', 'short', 'short')
    await submit(wrapper)
    const text = wrapper.find('[role="alert"]').text()
    expect(text).toBe(expected)
    expect(wrapper.text()).not.toContain('register.password_too_short')
  })
})

describe('ForcePasswordChangeView 提交结果', () => {
  it('成功后清空 store、跳 /login?password_changed=1（不进入主界面）', async () => {
    h.changePassword.mockResolvedValue({ ok: true })
    const { wrapper, store, router } = await mountPage('zh-CN')
    await fill(wrapper, 'OldPass123', 'NewStrongPass456', 'NewStrongPass456')
    await submit(wrapper)
    expect(h.changePassword).toHaveBeenCalledWith('OldPass123', 'NewStrongPass456')
    expect(h.notifyAuthChanged).toHaveBeenCalledTimes(1)
    expect(store.loggedIn).toBe(false)
    expect(store.mustChangePassword).toBe(false)
    expect(store.username).toBe('')
    expect(store.userId).toBe(0)
    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.password_changed).toBe('1')
  })

  it('旧密码不正确（400）→ 三语本地化提示，仍停留强制改密页且保留登录态', async () => {
    h.changePassword.mockRejectedValue({ response: { status: 400, data: { detail: '旧密码不正确' } } })
    const { wrapper, store, router } = await mountPage('en')
    await fill(wrapper, 'WrongPass123', 'NewStrongPass456', 'NewStrongPass456')
    await submit(wrapper)
    expect(wrapper.find('[role="alert"]').text()).toBe(en.auth.force_password.err_rejected)
    expect(store.loggedIn).toBe(true)
    expect(store.mustChangePassword).toBe(true)
    expect(router.currentRoute.value.path).toBe('/change-password')
  })

  it('退出登录：调用 POST /logout、清空 store、回 /login（无修改成功提示）', async () => {
    h.post.mockResolvedValue({ data: { ok: true } })
    const { wrapper, store, router } = await mountPage('zh-CN')
    const logoutButton = wrapper.findAll('button').find((b) => b.text().trim() === zhCN.auth.force_password.logout)
    expect(logoutButton).toBeTruthy()
    await logoutButton!.trigger('click')
    await flushPromises()
    expect(h.post).toHaveBeenCalledWith('/logout', undefined, { skipGlobalAuthRedirect: true })
    expect(h.notifyAuthChanged).toHaveBeenCalledTimes(1)
    expect(store.loggedIn).toBe(false)
    expect(store.mustChangePassword).toBe(false)
    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.password_changed).toBeUndefined()
  })

  it('退出接口异常也必须清本地状态并回 /login，不能把用户困在强制页', async () => {
    h.post.mockRejectedValue(new Error('network down'))
    const { wrapper, store, router } = await mountPage('zh-CN')
    const logoutButton = wrapper.findAll('button').find((b) => b.text().trim() === zhCN.auth.force_password.logout)
    await logoutButton!.trigger('click')
    await flushPromises()
    expect(store.loggedIn).toBe(false)
    expect(store.mustChangePassword).toBe(false)
    expect(router.currentRoute.value.path).toBe('/login')
  })
})

describe('OBS-08 三语 locales', () => {
  it('auth.password_change_required 与强制页全部文案在 zh-CN/zh-TW/en 均存在且非空', () => {
    const zhKeys = Object.keys(zhCN.auth.force_password).sort()
    expect(zhKeys.length).toBeGreaterThan(0)
    for (const locale of Object.values(locales)) {
      const auth = (locale as { auth?: { password_change_required?: string; force_password?: Record<string, string> } }).auth
      expect(auth?.password_change_required).toBeTruthy()
      expect(Object.keys(auth?.force_password ?? {}).sort()).toEqual(zhKeys)
      for (const value of Object.values(auth?.force_password ?? {})) expect(value.trim()).not.toBe('')
    }
    expect(en.auth.password_change_required).not.toBe(zhCN.auth.password_change_required)
    expect(zhTW.auth.force_password.err_mismatch).not.toBe(zhCN.auth.force_password.err_mismatch)
  })
})
