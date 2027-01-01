// CacheConfig：设置 → 系统只保留缓存容量配置（读取/保存/失败分支/无统计与清理/三语）
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import { createI18n } from 'vue-i18n'
import { nextTick } from 'vue'
import CacheConfig from './CacheConfig.vue'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  put: vi.fn(),
  toastError: vi.fn(),
}))
vi.mock('@/api/http', () => ({ default: { get: mocks.get, put: mocks.put } }))
vi.mock('@/composables/useAppToast', () => ({ appToast: { error: mocks.toastError } }))

const CACHE_CONFIG = { max_size_mb: 100, auto_cleanup: true, cleanup_ratio: 0.1 }

function makeI18n(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

async function mountConfig(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  const i18n = makeI18n(locale)
  const wrapper = mount(CacheConfig, { global: { plugins: [PrimeVue, i18n] } })
  await flushPromises()
  return { wrapper, i18n }
}

describe('CacheConfig', () => {
  beforeEach(() => {
    mocks.get.mockReset().mockResolvedValue({ data: CACHE_CONFIG })
    mocks.put.mockReset().mockResolvedValue({ data: { ok: true } })
    mocks.toastError.mockReset()
  })

  it('挂载读取 /cache/config 并按服务端当前容量选中', async () => {
    const { wrapper } = await mountConfig()

    expect(mocks.get).toHaveBeenCalledWith('/cache/config', { routeTag: '/settings' })
    const radios = wrapper.findAll('input[type="radio"]')
    expect(radios).toHaveLength(3)
    expect(radios.map((r) => (r.element as HTMLInputElement).checked)).toEqual([false, true, false])
  })

  it('只渲染容量配置：无使用量/状态/明细/清理按钮，也不请求统计', async () => {
    const { wrapper } = await mountConfig()
    const text = wrapper.text()

    expect(text).toContain('缓存大小上限')
    expect(text).not.toContain('使用量')
    expect(text).not.toContain('立即清理')
    expect(text).not.toContain('刷新统计')
    expect(text).not.toContain('清理完成')
    expect(text).not.toContain('standard_info_cache')
    expect(wrapper.find('[data-test="cache-cleanup"]').exists()).toBe(false)
    expect(wrapper.find('.stat-value').exists()).toBe(false)
    expect(mocks.get).toHaveBeenCalledTimes(1)
    expect(mocks.get.mock.calls[0][0]).toBe('/cache/config')
  })

  it('选择 200 MB：PUT 数字型配置并重新读取服务端容量', async () => {
    mocks.get.mockResolvedValueOnce({ data: CACHE_CONFIG })
      .mockResolvedValueOnce({ data: { ...CACHE_CONFIG, max_size_mb: 200 } })
    const { wrapper } = await mountConfig()

    await wrapper.findAll('input[type="radio"]')[2].setValue()
    await flushPromises()

    expect(mocks.put).toHaveBeenCalledWith('/cache/config', { max_size_mb: 200 })
    expect(mocks.put.mock.calls[0][1].max_size_mb).toBe(200)
    expect(mocks.get).toHaveBeenCalledTimes(2)
    expect((wrapper.findAll('input[type="radio"]')[2].element as HTMLInputElement).checked).toBe(true)
  })

  it('保存失败：弹错误提示且不回读服务端容量（NEW-16）', async () => {
    mocks.put.mockRejectedValueOnce(new Error('save boom'))
    const { wrapper } = await mountConfig()

    await wrapper.findAll('input[type="radio"]')[0].setValue()
    await flushPromises()

    expect(mocks.toastError).toHaveBeenCalledWith({ key: 'settings.cache.save_failed', detail: 'save boom' })
    expect(mocks.get).toHaveBeenCalledTimes(1)
  })

  it('加载配置失败：保留默认 50 MB 且不打断设置页', async () => {
    mocks.get.mockRejectedValueOnce(new Error('load boom'))
    const { wrapper } = await mountConfig()

    expect((wrapper.findAll('input[type="radio"]')[0].element as HTMLInputElement).checked).toBe(true)
    expect(mocks.toastError).not.toHaveBeenCalled()
  })

  it('切换语言：容量标签与单选组 aria-label 随当前 locale 即时重绘', async () => {
    const { wrapper, i18n } = await mountConfig('zh-CN')
    expect(wrapper.text()).toContain('缓存大小上限')

    i18n.global.locale.value = 'en'
    await nextTick()
    expect(wrapper.text()).toContain('Cache Size Limit')
    expect(wrapper.find('[role="radiogroup"]').attributes('aria-label')).toBe('Cache Size Limit')

    i18n.global.locale.value = 'zh-TW'
    await nextTick()
    expect(wrapper.text()).toContain('快取大小上限')
  })
})
