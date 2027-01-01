// SettingsTabSystem 测试
//
// 契约：系统设置 Tab 仅保留缓存容量配置（真实 CacheConfig）；缓存统计/清理与任务队列、
// 调度、任务健康、维护操作均已收敛到“运行与维护”页（/monitor/tasks）。
// 折叠显隐由父组件 sections 决定。
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import SettingsTabSystem from './SettingsTabSystem.vue'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  put: vi.fn(),
  toastError: vi.fn(),
}))
vi.mock('@/api/http', () => ({ default: { get: mocks.get, put: mocks.put } }))
vi.mock('@/composables/useAppToast', () => ({ appToast: { error: mocks.toastError } }))

function mountTab(sections = { cacheManager: true }) {
  return mount(SettingsTabSystem, {
    props: { sections },
    global: {
      plugins: [PrimeVue, createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zhCN } })],
    },
  })
}

describe('SettingsTabSystem 折叠区域', () => {
  beforeEach(() => {
    mocks.get.mockReset().mockResolvedValue({ data: { max_size_mb: 100, auto_cleanup: true, cleanup_ratio: 0.1 } })
    mocks.put.mockReset().mockResolvedValue({ data: { ok: true } })
    mocks.toastError.mockReset()
  })

  it('只渲染缓存容量配置：没有统计、明细、立即清理/刷新统计，也不重复挂任务管理/维护操作', async () => {
    const wrapper = mountTab()
    await flushPromises()
    const headers = wrapper.findAll('.collapsible-header')
    expect(headers.map((h) => h.text())).toEqual(['缓存管理'])
    expect(wrapper.find('[data-test="cache-config"]').exists()).toBe(true)
    const text = wrapper.text()
    expect(text).toContain('缓存大小上限')
    expect(wrapper.findAll('input[type="radio"]')).toHaveLength(3)
    expect(text).not.toContain('使用量')
    expect(text).not.toContain('立即清理')
    expect(text).not.toContain('刷新统计')
    expect(text).not.toContain('清理完成')
    expect(text).not.toContain('standard_info_cache')
    expect(wrapper.find('[data-test="cache-cleanup"]').exists()).toBe(false)
    expect(wrapper.find('.task-stub').exists()).toBe(false)
    expect(wrapper.find('.maintenance-stub').exists()).toBe(false)
  })

  it('sections 为 false 时缓存配置子组件隐藏但保留在 DOM（v-show，不重新挂载）', async () => {
    const collapsed = mountTab({ cacheManager: false })
    await flushPromises()
    expect(collapsed.find('[data-test="cache-config"]').exists()).toBe(true)
    expect(collapsed.findComponent({ name: 'CacheConfig' }).isVisible()).toBe(false)

    const expanded = mountTab({ cacheManager: true })
    await flushPromises()
    expect(expanded.findComponent({ name: 'CacheConfig' }).isVisible()).toBe(true)
  })

  it('点击缓存区折叠头只翻转 cacheManager', async () => {
    const wrapper = mountTab({ cacheManager: true })
    await flushPromises()
    await wrapper.find('.collapsible-header').trigger('click')
    expect(wrapper.emitted('update:sections')![0][0]).toEqual({ cacheManager: false })
  })

  it('折叠图标随 sections 变化（pi-chevron-up ↔ pi-chevron-down）', async () => {
    const wrapper = mountTab({ cacheManager: true })
    await flushPromises()
    const icon = () => wrapper.find('.collapsible-icon').classes()
    expect(icon()).toContain('pi-chevron-up')
    await wrapper.setProps({ sections: { cacheManager: false } })
    expect(icon()).toContain('pi-chevron-down')
  })
})
