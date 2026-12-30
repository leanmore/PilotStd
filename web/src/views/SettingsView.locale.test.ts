// views/SettingsView.locale.test.ts — 设置页语言即时切换集成回归（2026-12-30）
//
// 用真实全局 i18n 单例 + 真实 SettingsTabAppearanceMixed 子组件（不 stub 界面 Tab）挂载：
//   管理员：子组件下拉 emit → 父组件写 store.locale → store watcher 同步 i18n / <html lang>
//           → 设置页 h1、Tab 标签、Tab 内容即时切换（无需刷新），localStorage 同步。
//   非管理员：末尾选择框 v-model="store.locale" 同样即时生效。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { createPinia, setActivePinia } from 'pinia'
import { createRouter, createMemoryHistory } from 'vue-router'
import PrimeVue from 'primevue/config'
import ConfirmationService from 'primevue/confirmationservice'
import ToastService from 'primevue/toastservice'
import SettingsView from './SettingsView.vue'
import SettingsTabAppearanceMixed from '@/components/SettingsTabAppearanceMixed.vue'
import { useAppStore } from '@/stores/app'
import { i18n } from '@/i18n'

vi.mock('@/api', () => ({
  getUsers: vi.fn().mockResolvedValue({ users: [] }),
  addUser: vi.fn().mockResolvedValue({ ok: true }),
  deleteUser: vi.fn().mockResolvedValue({ ok: true }),
  changePassword: vi.fn().mockResolvedValue({ ok: true }),
  getSettings: vi.fn().mockResolvedValue({}),
  putSettings: vi.fn().mockResolvedValue({ ok: true }),
  getSettingsSchema: vi.fn().mockResolvedValue({ tabs: {} }),
  getSettingsMetadata: vi.fn().mockResolvedValue({ tabs: [] }),
  uploadFile: vi.fn().mockResolvedValue({ url: '/bg.jpg' }),
  getToken: vi.fn().mockResolvedValue({ token: 'tk' }),
  refreshToken: vi.fn().mockResolvedValue({ token: 'tk2' }),
}))

vi.mock('@/api/http', () => ({
  getApiErrorMessage: vi.fn(() => 'mock error'),
  default: {
    get: vi.fn().mockResolvedValue({ data: {} }),
    put: vi.fn().mockResolvedValue({ data: { ok: true } }),
    post: vi.fn().mockResolvedValue({ data: {} }),
  },
}))

const AppButtonStub = {
  name: 'AppButton',
  props: ['label'],
  template: '<button class="p-button"><slot>{{ label }}</slot></button>',
}
const TagStub = { name: 'Tag', props: ['value'], template: '<span class="tag">{{ value }}</span>' }

const routes = [{ path: '/settings', component: SettingsView }]

const EXPECTED: Record<string, { title: string; storageTab: string; card: string }> = {
  en: { title: 'Settings', storageTab: 'Storage', card: 'Interface Settings' },
  'zh-TW': { title: '設定', storageTab: '儲存', card: '介面設定' },
  'zh-CN': { title: '设置', storageTab: '存储', card: '界面设置' },
}

async function mountView(role: 'admin' | 'user') {
  localStorage.clear()
  document.documentElement.lang = 'zh-CN'
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useAppStore()
  store.role = role
  // 模块级 prefsLocale/i18n 在同文件多个用例间共享，挂载前统一回到 zh-CN 起点
  store.locale = 'zh-CN'
  await nextTick()
  i18n.global.locale.value = 'zh-CN'
  document.documentElement.lang = 'zh-CN'

  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push('/settings?tab=ui')
  await router.isReady()

  const wrapper = mount(SettingsView, {
    global: {
      plugins: [pinia, i18n, router, PrimeVue, ConfirmationService, ToastService],
      stubs: {
        AppConfirmDialog: true,
        AppButton: AppButtonStub,
        Tag: TagStub,
      },
    },
  })
  await flushPromises()
  await nextTick()
  return { wrapper, store }
}

/** 在真实子组件里触发语言下拉（等价于用户在 AppSelect 选中某项） */
async function chooseLocaleInAppearanceTab(wrapper: Awaited<ReturnType<typeof mountView>>['wrapper'], locale: string) {
  const child = wrapper.findComponent(SettingsTabAppearanceMixed)
  expect(child.exists(), '界面 Tab 的真实子组件应已渲染').toBe(true)
  const select = child.findComponent({ name: 'AppSelect' })
  expect(select.exists(), '界面语言下拉应已渲染').toBe(true)
  select.vm.$emit('update:modelValue', locale)
  await nextTick()
  await flushPromises()
  await nextTick()
}

function expectLocaleApplied(
  wrapper: Awaited<ReturnType<typeof mountView>>['wrapper'],
  store: ReturnType<typeof useAppStore>,
  locale: keyof typeof EXPECTED,
) {
  const exp = EXPECTED[locale]
  expect(store.locale).toBe(locale)
  expect(i18n.global.locale.value).toBe(locale)
  expect(document.documentElement.lang).toBe(locale)
  expect(localStorage.getItem('pilotstd_locale')).toBe(locale)
  expect(wrapper.find('h1').text()).toBe(exp.title)
  expect(wrapper.find('.tab-bar [data-tab="storage"]').text()).toBe(exp.storageTab)
  expect(wrapper.findComponent(SettingsTabAppearanceMixed).find('.card-header').text()).toBe(exp.card)
  expect(wrapper.findComponent(SettingsTabAppearanceMixed).props('selectedLocale')).toBe(locale)
}

describe('SettingsView 语言即时切换（真实 i18n + 真实子组件）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('管理员：设置→界面 选择 English 后不刷新即全页英文，再切繁體中文/简体中文同理', async () => {
    const { wrapper, store } = await mountView('admin')
    expectLocaleApplied(wrapper, store, 'zh-CN')

    await chooseLocaleInAppearanceTab(wrapper, 'en')
    expectLocaleApplied(wrapper, store, 'en')

    await chooseLocaleInAppearanceTab(wrapper, 'zh-TW')
    expectLocaleApplied(wrapper, store, 'zh-TW')

    await chooseLocaleInAppearanceTab(wrapper, 'zh-CN')
    expectLocaleApplied(wrapper, store, 'zh-CN')
  })

  it('非管理员：用户设置选择框直接写 store.locale，同样即时切换', async () => {
    const { wrapper, store } = await mountView('user')
    expect(wrapper.find('h1').text()).toBe('设置')
    expect(wrapper.text()).toContain('仅管理员可修改系统设置')

    const selects = wrapper.findAllComponents({ name: 'AppSelect' })
    expect(selects.length).toBe(2)
    const languageSelect = selects[1]

    languageSelect.vm.$emit('update:modelValue', 'en')
    await nextTick()
    await flushPromises()
    await nextTick()

    expect(store.locale).toBe('en')
    expect(i18n.global.locale.value).toBe('en')
    expect(document.documentElement.lang).toBe('en')
    expect(localStorage.getItem('pilotstd_locale')).toBe('en')
    expect(wrapper.find('h1').text()).toBe('Settings')
    expect(wrapper.text()).toContain('Interface Language')
    expect(wrapper.text()).toContain('Only administrators can change system settings')

    languageSelect.vm.$emit('update:modelValue', 'zh-TW')
    await nextTick()
    await flushPromises()
    await nextTick()
    expect(store.locale).toBe('zh-TW')
    expect(document.documentElement.lang).toBe('zh-TW')
    expect(wrapper.find('h1').text()).toBe('設定')
    expect(wrapper.text()).toContain('介面語言')
  })
})
