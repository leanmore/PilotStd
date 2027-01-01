// CacheMaintenance：运行与维护 → 维护操作中的缓存统计/明细/清理链路与三语
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import ProgressBar from 'primevue/progressbar'
import { createI18n } from 'vue-i18n'
import { nextTick } from 'vue'
import CacheMaintenance from './CacheMaintenance.vue'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  toastError: vi.fn(),
}))
vi.mock('@/api/http', () => ({ default: { get: mocks.get, post: mocks.post } }))
vi.mock('@/composables/useAppToast', () => ({ appToast: { error: mocks.toastError } }))

const STATS = {
  total_size_mb: 12.5,
  max_size_mb: 100,
  auto_cleanup: true,
  cleanup_ratio: 0.1,
  tables: {
    standard_info_cache: { valid: 10, stale: 2 },
    standard_validity: { valid: 3 },
    announcement_record: { refresh_pending: 1, stale: 4 },
  },
}

function makeI18n(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

async function mountMaintenance(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  const i18n = makeI18n(locale)
  const wrapper = mount(CacheMaintenance, { global: { plugins: [PrimeVue, i18n] } })
  await flushPromises()
  return { wrapper, i18n }
}

describe('CacheMaintenance', () => {
  beforeEach(() => {
    mocks.get.mockReset().mockResolvedValue({ data: STATS })
    mocks.post.mockReset().mockResolvedValue({ data: { ok: true, stats: STATS } })
    mocks.toastError.mockReset()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('挂载即加载 /cache/stats（/monitor/tasks routeTag）：容量、状态计数、各表行数与待刷新数来自后端', async () => {
    const { wrapper } = await mountMaintenance()

    expect(mocks.get).toHaveBeenCalledWith('/cache/stats', { routeTag: '/monitor/tasks' })
    expect(wrapper.find('.stat-value').text()).toBe('12.5 / 100 MB')
    const text = wrapper.text()
    expect(text).toContain('使用量')
    expect(text).toContain('有效 13')      // 10 + 3（跨表汇总）
    expect(text).toContain('失效 6')       // 2 + 4
    expect(text).toContain('刷新中 1')
    expect(text).toContain('12 条')        // standard_info_cache 行数
    expect(text).toContain('2 条待刷新')
    expect(wrapper.findComponent(ProgressBar).props('value')).toBe(13) // 12.5/100 取整
    expect(wrapper.find('input[type="radio"]').exists()).toBe(false) // 容量配置不在此处
  })

  it('加载统计失败时静默回退初始值，不抛错也不弹提示', async () => {
    mocks.get.mockRejectedValueOnce(new Error('boom'))
    const { wrapper } = await mountMaintenance()
    expect(wrapper.find('.stat-value').text()).toBe('0.0 / 50 MB')
    expect(wrapper.findComponent(ProgressBar).props('value')).toBe(0)
    expect(mocks.toastError).not.toHaveBeenCalled()
  })

  it('max_size_mb=0 时百分比守卫为 0（不出现 NaN/Infinity）', async () => {
    mocks.get.mockResolvedValueOnce({ data: { ...STATS, max_size_mb: 0, total_size_mb: 5 } })
    const { wrapper } = await mountMaintenance()
    expect(wrapper.findComponent(ProgressBar).props('value')).toBe(0)
  })

  it('刷新统计按钮重新读取 /cache/stats 并更新使用量', async () => {
    const { wrapper } = await mountMaintenance()
    mocks.get.mockResolvedValueOnce({ data: { ...STATS, total_size_mb: 20 } })
    await wrapper.find('[data-test="cache-refresh"]').trigger('click')
    await flushPromises()

    expect(mocks.get).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.stat-value').text()).toBe('20.0 / 100 MB')
  })

  it('立即清理成功：POST 后重新拉统计并显示“清理完成”，3 秒后自动复位', async () => {
    vi.useFakeTimers()
    const { wrapper } = await mountMaintenance()
    const cleanupBtn = wrapper.findAll('.app-btn').find((b) => b.text().includes('立即清理'))!
    await cleanupBtn.trigger('click')
    await flushPromises()

    expect(mocks.post).toHaveBeenCalledWith('/cache/cleanup')
    expect(mocks.get).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('清理完成')

    await vi.advanceTimersByTimeAsync(3000)
    expect(wrapper.text()).not.toContain('清理完成')
  })

  it('清理失败：弹错误提示且不显示“清理完成”假象', async () => {
    mocks.post.mockRejectedValueOnce(new Error('cleanup boom'))
    const { wrapper } = await mountMaintenance()
    const cleanupBtn = wrapper.findAll('.app-btn').find((b) => b.text().includes('立即清理'))!
    await cleanupBtn.trigger('click')
    await flushPromises()

    expect(mocks.toastError).toHaveBeenCalledWith({ key: 'settings.cache.cleanup_failed', detail: 'cleanup boom' })
    expect(wrapper.text()).not.toContain('清理完成')
    expect(mocks.get).toHaveBeenCalledTimes(1)
  })

  it('切换语言：标题、统计、按钮随当前 locale 即时重绘（zh-CN → en → zh-TW）', async () => {
    const { wrapper, i18n } = await mountMaintenance('zh-CN')
    expect(wrapper.text()).toContain('缓存维护')
    expect(wrapper.text()).toContain('使用量')
    expect(wrapper.text()).toContain('立即清理')

    i18n.global.locale.value = 'en'
    await nextTick()
    expect(wrapper.text()).toContain('Cache Maintenance')
    expect(wrapper.text()).toContain('Usage')
    expect(wrapper.text()).toContain('Clean Up Now')

    i18n.global.locale.value = 'zh-TW'
    await nextTick()
    expect(wrapper.text()).toContain('快取維護')
    expect(wrapper.text()).toContain('使用量')
  })
})
