import { describe, it, expect, vi, beforeEach } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { flushPromises, mount, shallowMount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createRouter, createMemoryHistory } from 'vue-router'
import PrimeVue from 'primevue/config'
import SettingsView from './SettingsView.vue'
import { SETTINGS_TAB_KEYS } from './settings/constants'
import zhCN from '@/locales/zh-CN.json'
import en from '@/locales/en.json'
import ConfirmationService from 'primevue/confirmationservice'
import ToastService from 'primevue/toastservice'

// mock API 模块 — SettingsView 和子组件导入的函数较多
vi.mock('@/api', () => ({
  getUsers: vi.fn().mockResolvedValue({ users: [] }),
  addUser: vi.fn().mockResolvedValue({ ok: true }),
  deleteUser: vi.fn().mockResolvedValue({ ok: true }),
  changePassword: vi.fn().mockResolvedValue({ ok: true }),
  getSettings: vi.fn().mockResolvedValue({}),
  putSettings: vi.fn().mockResolvedValue({ ok: true }),
  uploadFile: vi.fn().mockResolvedValue({ url: '/bg.jpg' }),
  getToken: vi.fn().mockResolvedValue({ token: 'pst_mock_token' }),
  refreshToken: vi.fn().mockResolvedValue({ token: 'pst_new_token' }),
}))

// mock http 模块（熔断配置等）
vi.mock('@/api/http', () => ({
  getApiErrorMessage: vi.fn(() => 'mock error'),
  default: {
    get: vi.fn().mockImplementation((url: string) => Promise.resolve({
      data: url === '/cache/config'
        ? { max_size_mb: 100, auto_cleanup: true, cleanup_ratio: 0.1 }
        : { failure_threshold: 3, freeze_durations: [30, 120, 360, 720], reset_window_hours: 24 },
    })),
    put: vi.fn().mockResolvedValue({ data: { ok: true } }),
  },
}))

// stub 深层子组件（Settings Tab 子组件内部引用的组件）
const StubNotificationConfig = { name: 'NotificationConfig', template: '<div class="notification-config" />', methods: { saveConfig: vi.fn() } }
const StubWechatTrustIP = { name: 'WechatTrustIP', template: '<div class="wechat-trust-ip" />' }
const StubCacheConfig = { name: 'CacheConfig', template: '<div class="cache-config" />' }
const StubFileMonitor = { name: 'FileMonitor', template: '<div class="file-monitor" />' }
const StubTaskManager = { name: 'TaskManager', template: '<div class="task-manager" />' }
const StubValidityConfig = { name: 'ValidityConfig', template: '<div class="validity-config" />', methods: { doSave: vi.fn() } }

// 导入 store 以获取 THEMES
import { useAppStore } from '@/stores/app'

const routes = [{ path: '/settings', component: SettingsView }]

function mountComponent(locale: 'zh-CN' | 'en' = 'zh-CN') {
  const pinia = createPinia()
  setActivePinia(pinia)
  useAppStore().role = 'admin'
  const i18n = createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, en } })
  const router = createRouter({ history: createMemoryHistory(), routes })

  return shallowMount(SettingsView, {
    global: {
      plugins: [pinia, i18n, router, ConfirmationService, ToastService],
      stubs: {
        Button: { name: 'Button', template: '<button class="p-button">{{ label }}</button>', props: ['label', 'icon', 'size', 'severity', 'loading', 'text'] },
        AppButton: { name: 'Button', template: '<button class="p-button"><slot>{{ label }}</slot></button>', props: ['label', 'icon', 'size', 'severity', 'loading', 'text', 'type', 'outlined', 'rounded', 'bare', 'block', 'badge'] },
        ConfirmDialog: { name: 'ConfirmDialog', template: '<div class="confirm-dialog" />' },
        Toast: { name: 'Toast', template: '<div class="toast" />' },
        DataView: { name: 'DataView', template: '<div class="dataview"><slot name="list" :items="value" /></div>', props: ['value', 'size'] },
        Dialog: { name: 'Dialog', template: '<div class="dialog"><slot /></div>', props: ['visible', 'header', 'modal', 'style'] },
        Tag: { name: 'Tag', template: '<span class="tag">{{ value }}</span>', props: ['value', 'severity'] },
        Select: { name: 'Select', template: '<select class="p-select" />', props: ['modelValue', 'options', 'optionLabel', 'optionValue'] },
        InputNumber: { name: 'InputNumber', template: '<input type="number" class="inputnumber" />', props: ['modelValue', 'min', 'showButtons'] },
        Message: { name: 'Message', template: '<div class="message"><slot /></div>', props: ['severity', 'closable'] },
        NotificationConfig: StubNotificationConfig,
        WechatTrustIP: StubWechatTrustIP,
        CacheConfig: StubCacheConfig,
        FileMonitor: StubFileMonitor,
        TaskManager: StubTaskManager,
        ValidityConfig: StubValidityConfig,
      },
    },
  })
}

describe('SettingsView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders page title 设置', async () => {
    const wrapper = mountComponent()
    await nextTick()
    expect(wrapper.find('h1').text()).toBe('设置')
  })

  it('renders tab bar with all expected tabs', () => {
    const wrapper = mountComponent()
    const tabs = wrapper.findAll('.tab-bar button[data-tab]')
    expect(tabs.length).toBe(SETTINGS_TAB_KEYS.length)
  })

  it('defaults active tab to storage', () => {
    const wrapper = mountComponent()
    const activeBtn = wrapper.find('.tab-bar button[data-tab="storage"].active')
    expect(activeBtn.exists()).toBe(true)
    expect(activeBtn.text()).toBe('存储')
  })

  it('has valid tabComponentMap with all 13 entries', () => {
    const wrapper = mountComponent()
    // 动态组件映射完整性 — 13 个 Tab 按钮 = 13 个组件映射
    const tabs = wrapper.findAll('.tab-bar button[data-tab]')
    expect(tabs.length).toBe(SETTINGS_TAB_KEYS.length)
    // 每个 Tab 按钮的 key 与 tabComponentMap 键对应
    const labels = tabs.map(btn => btn.text())
    expect(labels).toContain('存储')
    expect(labels).toContain('用户')
    expect(labels).toContain('API 令牌')
  })

  it('renders footer action bar with 应用 and 确定 buttons', () => {
    const wrapper = mountComponent()
    const footer = wrapper.find('.settings-footer')
    expect(footer.exists()).toBe(true)
    const buttons = footer.findAll('.p-button')
    expect(buttons.length).toBeGreaterThanOrEqual(2)
  })

  it('shows version info in footer', () => {
    const wrapper = mountComponent()
    const footer = wrapper.find('.settings-footer')
    expect(footer.text()).toContain('PilotStd v')
  })

  it('切换语言到 en 后页面文案随之变化（i18n 生效）', async () => {
    const zh = mountComponent('zh-CN')
    await nextTick()
    expect(zh.find('h1').text()).toBe('设置')

    const english = mountComponent('en')
    await nextTick()
    expect(english.find('h1').text()).toBe('Settings')
    expect(english.html()).toContain('Apply')
    expect(english.html()).toContain('OK')
  })

  it('界面 Tab 的 props 必须解包 computed ref（localeOptions.value）', () => {
    // 历史 bug（2026-07-01 87b36f0b）：v-bind="tabProps" 里 localeOptions 是 computed ref
    // 且没取 .value，PrimeVue Select 拿到 Ref 后 visibleOptions.findIndex 报错，
    // 整个界面 Tab 渲染中断（“界面语言”只剩标签、没有下拉框）。
    // 这里锁源码形态：该行必须取 .value；后续重构若又漏解包会在这里红。
    const src = readFileSync(resolve(__dirname, 'SettingsView.vue'), 'utf8')
    expect(src).toMatch(/localeOptions:\s*localeOptions\.value/)
  })

  it('系统 Tab：设置页只渲染缓存容量配置，无统计/立即清理（真实 SettingsTabSystem + CacheConfig）', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    useAppStore().role = 'admin'
    const i18n = createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zhCN, en } })
    const router = createRouter({ history: createMemoryHistory(), routes })
    await router.push('/settings?tab=system')
    await router.isReady()
    const wrapper = mount(SettingsView, {
      global: {
        plugins: [pinia, i18n, router, PrimeVue, ConfirmationService, ToastService],
        stubs: {
          AppConfirmDialog: true,
          Button: { name: 'Button', template: '<button class="p-button">{{ label }}</button>', props: ['label', 'icon', 'size', 'severity', 'loading', 'text'] },
          AppButton: { name: 'Button', template: '<button class="p-button"><slot>{{ label }}</slot></button>', props: ['label', 'icon', 'size', 'severity', 'loading', 'text', 'type', 'outlined', 'rounded', 'bare', 'block', 'badge'] },
          Toast: { name: 'Toast', template: '<div class="toast" />' },
          Tag: { name: 'Tag', template: '<span class="tag">{{ value }}</span>', props: ['value', 'severity'] },
        },
      },
    })
    await flushPromises()

    expect(wrapper.find('[data-test="cache-config"]').exists()).toBe(true)
    expect(wrapper.findAll('input[type="radio"]')).toHaveLength(3)
    expect(wrapper.text()).toContain('缓存大小上限')
    expect(wrapper.text()).not.toContain('使用量')
    expect(wrapper.text()).not.toContain('立即清理')
    expect(wrapper.text()).not.toContain('刷新统计')
    expect(wrapper.find('[data-test="cache-cleanup"]').exists()).toBe(false)
    expect(wrapper.findComponent({ name: 'CacheMaintenance' }).exists()).toBe(false)
  })
})

describe('SettingsView 普通用户', () => {
  it('不加载 admin API，只渲染外观设置', async () => {
    vi.clearAllMocks()
    const pinia = createPinia()
    setActivePinia(pinia)
    useAppStore().role = 'user'
    const i18n = createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zhCN, en } })
    const router = createRouter({ history: createMemoryHistory(), routes })
    const wrapper = shallowMount(SettingsView, {
      global: { plugins: [pinia, i18n, router, ConfirmationService, ToastService], stubs: { ConfirmDialog: true, Toast: true } },
    })
    await nextTick()
    const api = await import('@/api')
    expect(api.getSettings).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain(zhCN.settings.admin_only)
  })
})
