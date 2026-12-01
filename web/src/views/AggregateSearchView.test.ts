// AggregateSearchView.test.ts — 全局聚合搜索前端聚合页（P2）
//
// 覆盖验收点（docs/plans/2026-11-26-global-aggregate-search-plan.md §4）：
//   1. 成功合并列表：标准号/名称/状态标签/置信度徽标/来源站 chips + 统计摘要；
//   2. 可切换「按站点分组」，同号多站按 sources 归组，切回合并列表；
//   3. 409（聚合搜索未启用）显示明确内联提示，且**不**弹错误 toast；
//   4. 站点失败可见：显示 N 个站点暂不可用，可展开逐站 error；
//   5. 空结果给出「未找到」提示（不误报为失败）；
//   6. 加载态复用 AppLoading 骨架屏；回车与按钮都能触发检索；
//   7. 三语文案（zh-CN / en）来自 locales，不出现裸 key。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import PrimeVue from 'primevue/config'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import AggregateSearchView from './AggregateSearchView.vue'
import AppLoading from '@/components/ui/AppLoading.vue'
import { getAggregateSearch } from '@/api/queryAggregate'
import { getDownloadCapabilities } from '@/api/downloadCapabilities'
import type { AggregateResponse } from '@/types/api'

const toast = vi.hoisted(() => ({
  success: vi.fn(),
  info: vi.fn(),
  warn: vi.fn(),
  error: vi.fn(),
  removeGroup: vi.fn(),
}))
vi.mock('@/composables/useAppToast', () => ({ useAppToast: () => toast }))
vi.mock('@/api/queryAggregate', () => ({ getAggregateSearch: vi.fn() }))
vi.mock('@/api/downloadCapabilities', () => ({ getDownloadCapabilities: vi.fn() }))

const mockedSearch = vi.mocked(getAggregateSearch)
const mockedCapabilities = vi.mocked(getDownloadCapabilities)

const RESPONSE: AggregateResponse = {
  enabled: true,
  query: 'GB/T 1.1-2020',
  elapsed_ms: 1234,
  items: [
    {
      standard_number: 'GB/T 1.1-2020',
      standard_name: '标准化工作导则 第1部分',
      status: '现行',
      status_key: 'active',
      confidence: 'exact',
      sources: ['std_gov', 'dbba'],
      rank_score: 2.61,
      rank_reason: 'active/2sites/downloadable',
    },
    {
      standard_number: 'GB/T 1.2-2020',
      standard_name: '标准化工作导则 第2部分',
      status: '废止',
      status_key: 'withdrawn',
      confidence: 'keyword',
      sources: ['dbba'],
      rank_score: 0.86,
      rank_reason: 'withdrawn',
    },
  ],
  sites: [
    { site: 'std_gov', ok: true, elapsed_ms: 120, count: 1, error: '' },
    { site: 'dbba', ok: true, elapsed_ms: 300, count: 2, error: '' },
  ],
  stats: { sites_total: 2, sites_ok: 2, sites_failed: 0, items: 2 },
}

/** 「按站点分组」替身：渲染可点击的分段按钮，模拟 AppSelectButton 的 v-model 语义 */
const StubSelectButton = {
  name: 'AppSelectButton',
  props: ['modelValue', 'options', 'optionLabel', 'optionValue'],
  emits: ['update:modelValue'],
  template: `<div class="stub-selectbutton">
    <button v-for="opt in options" :key="opt.value" @click="$emit('update:modelValue', opt.value)">{{ opt.label }}</button>
  </div>`,
}

function makeI18n(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

function mountView(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  return mount(AggregateSearchView, {
    global: {
      plugins: [PrimeVue, makeI18n(locale)],
      stubs: { AppSelectButton: StubSelectButton },
    },
  })
}

async function doSearch(wrapper: ReturnType<typeof mountView>, keyword = 'GB/T 1.1-2020') {
  await wrapper.find('input').setValue(keyword)
  await wrapper.find('.search-row button').trigger('click')
  await flushPromises()
}

describe('AggregateSearchView 聚合搜索页', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    // 默认能力标注为空（各用例需要徽标时再覆盖）
    mockedCapabilities.mockResolvedValue({ capabilities: {} })
  })

  it('成功后默认渲染合并列表：标准号/名称/状态/置信度/来源站 + 统计摘要', async () => {
    mockedSearch.mockResolvedValueOnce(RESPONSE)
    const wrapper = mountView()

    await doSearch(wrapper)

    expect(mockedSearch).toHaveBeenCalledWith('GB/T 1.1-2020', 6, '/aggregate')
    const items = wrapper.findAll('.agg-item')
    expect(items).toHaveLength(2)
    expect(items[0].text()).toContain('GB/T 1.1-2020')
    expect(items[0].text()).toContain('标准化工作导则 第1部分')
    expect(items[0].text()).toContain('现行')
    expect(items[0].text()).toContain('精确')
    expect(items[0].text()).toContain('std_gov')
    expect(items[0].text()).toContain('dbba')
    expect(items[1].text()).toContain('已废止')
    expect(items[1].text()).toContain('关键词')
    // 来源站 chips：item1 两站 + item2 一站
    expect(wrapper.findAll('.agg-source')).toHaveLength(3)
    // 统计摘要用 stats + elapsed_ms 插值（2 条结果 / 2 个站点 / 1234ms）
    const summary = wrapper.find('.agg-summary').text()
    expect(summary).toContain('2 条结果')
    expect(summary).toContain('2 / 2')
    expect(summary).toContain('1234 ms')
    // 默认合并视图：无分组容器、无失败提示
    expect(wrapper.find('.agg-groups').exists()).toBe(false)
    expect(wrapper.find('.agg-sites-failed').exists()).toBe(false)
  })

  it('可切换「按站点分组」：同号多站按 sources 归组，可切回合并列表', async () => {
    mockedSearch.mockResolvedValueOnce(RESPONSE)
    const wrapper = mountView()
    await doSearch(wrapper)

    const toGrouped = wrapper.findAll('.stub-selectbutton button').find(b => b.text() === '按站点分组')
    expect(toGrouped).toBeTruthy()
    await toGrouped!.trigger('click')

    const groups = wrapper.findAll('.agg-group')
    expect(groups).toHaveLength(2)
    expect(groups[0].text()).toContain('std_gov')
    expect(groups[0].findAll('.agg-group-item')).toHaveLength(1)
    expect(groups[1].text()).toContain('dbba')
    // GB/T 1.1（std_gov+dbba）与 GB/T 1.2（dbba）都在 dbba 分组
    expect(groups[1].findAll('.agg-group-item')).toHaveLength(2)

    const toMerged = wrapper.findAll('.stub-selectbutton button').find(b => b.text() === '合并列表')
    await toMerged!.trigger('click')
    expect(wrapper.findAll('.agg-item')).toHaveLength(2)
    expect(wrapper.find('.agg-groups').exists()).toBe(false)
  })

  it('409（未启用）显示明确内联提示，不弹错误 toast、不渲染结果', async () => {
    mockedSearch.mockRejectedValueOnce({
      response: { status: 409, data: { error: 'aggregate disabled (query.aggregate.enabled=false)' } },
    })
    const wrapper = mountView()

    await doSearch(wrapper)

    const disabled = wrapper.find('.agg-disabled')
    expect(disabled.exists()).toBe(true)
    expect(disabled.text()).toContain('聚合搜索未启用')
    expect(disabled.text()).toContain('query.aggregate.enabled=false')
    expect(wrapper.findAll('.agg-item')).toHaveLength(0)
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('站点失败可见：显示 N 个站点暂不可用，展开后逐站 error 与耗时', async () => {
    mockedSearch.mockResolvedValueOnce({
      ...RESPONSE,
      items: [RESPONSE.items[0]],
      sites: [
        { site: 'std_gov', ok: true, elapsed_ms: 120, count: 1, error: '' },
        { site: 'dbba', ok: false, elapsed_ms: 8000, count: 0, error: 'timeout' },
        { site: 'csres', ok: false, elapsed_ms: 9500, count: 0, error: 'circuit open' },
      ],
      stats: { sites_total: 3, sites_ok: 1, sites_failed: 2, items: 1 },
    })
    const wrapper = mountView()
    await doSearch(wrapper)

    const failedButton = wrapper.find('.agg-sites-failed')
    expect(failedButton.exists()).toBe(true)
    expect(failedButton.text()).toContain('2 个站点暂不可用')
    // 展开前不渲染逐站错误
    expect(wrapper.findAll('.agg-site-error')).toHaveLength(0)

    await failedButton.trigger('click')
    const rows = wrapper.findAll('.agg-site-error')
    expect(rows).toHaveLength(2)
    expect(rows[0].text()).toContain('dbba')
    expect(rows[0].text()).toContain('timeout')
    expect(rows[0].text()).toContain('8000 ms')
    expect(rows[1].text()).toContain('csres')
    expect(rows[1].text()).toContain('circuit open')
    // 失败站点不吞掉成功站点的结果
    expect(wrapper.findAll('.agg-item')).toHaveLength(1)
  })

  it('空结果给出「未找到」提示，而不是误报为失败', async () => {
    mockedSearch.mockResolvedValueOnce({
      ...RESPONSE,
      items: [],
      sites: [{ site: 'std_gov', ok: true, elapsed_ms: 90, count: 0, error: '' }],
      stats: { sites_total: 1, sites_ok: 1, sites_failed: 0, items: 0 },
    })
    const wrapper = mountView()
    await doSearch(wrapper, '不存在的标准')

    const empty = wrapper.find('.agg-empty')
    expect(empty.exists()).toBe(true)
    expect(empty.text()).toContain('未找到匹配的标准')
    expect(wrapper.findAll('.agg-item')).toHaveLength(0)
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('加载态复用 AppLoading 骨架屏（不使用裸 loading/ProgressSpinner）', async () => {
    let resolveSearch!: (value: AggregateResponse | null) => void
    mockedSearch.mockReturnValueOnce(new Promise((resolve) => { resolveSearch = resolve }))
    const wrapper = mountView()

    await wrapper.find('input').setValue('GB/T 1.1-2020')
    await wrapper.find('.search-row button').trigger('click')
    await nextTick()

    const loading = wrapper.findComponent(AppLoading)
    expect(loading.exists()).toBe(true)
    expect(loading.props('variant')).toBe('skeleton')

    resolveSearch(RESPONSE)
    await flushPromises()
    expect(wrapper.findComponent(AppLoading).exists()).toBe(false)
    expect(wrapper.findAll('.agg-item')).toHaveLength(2)
  })

  it('回车触发检索；空关键词不发请求', async () => {
    mockedSearch.mockResolvedValue(RESPONSE)
    const wrapper = mountView()

    const input = wrapper.find('input')
    await input.trigger('keyup.enter')
    expect(mockedSearch).not.toHaveBeenCalled()

    await input.setValue('GB/T 1.1-2020')
    await input.trigger('keyup.enter')
    await flushPromises()
    expect(mockedSearch).toHaveBeenCalledWith('GB/T 1.1-2020', 6, '/aggregate')
  })

  it('非 409 错误走 useAppToast 错误提示（仍保留聚合失败语义）', async () => {
    mockedSearch.mockRejectedValueOnce(new Error('network down'))
    const wrapper = mountView()
    await doSearch(wrapper)

    expect(toast.error).toHaveBeenCalledTimes(1)
    expect(toast.error.mock.calls[0][0]).toMatchObject({ key: 'aggregate_search.search_failed' })
    expect(wrapper.find('.agg-disabled').exists()).toBe(false)
  })

  it('结果行展示下载能力徽标：可下载 / 仅元数据 / 无适配器（批量标注一次请求）', async () => {
    mockedSearch.mockResolvedValueOnce(RESPONSE)
    mockedCapabilities.mockResolvedValueOnce({
      capabilities: {
        'GB/T 1.1-2020': {
          downloadable: true,
          type: 'full_text',
          adapter: 'openstd_download',
          reason: 'full_text_available',
          requires_hcno: true,
        },
        'GB/T 1.2-2020': {
          downloadable: false,
          type: 'unsupported',
          adapter: '',
          reason: 'no_adapter_for_std_type',
        },
      },
    })
    const wrapper = mountView()

    await doSearch(wrapper)
    await nextTick()

    // 一次批量请求，标准号与来源站按下标对齐（每条的 sources[0]）
    expect(mockedCapabilities).toHaveBeenCalledTimes(1)
    expect(mockedCapabilities).toHaveBeenCalledWith(
      ['GB/T 1.1-2020', 'GB/T 1.2-2020'],
      '/aggregate',
      ['std_gov', 'dbba'],
    )
    const items = wrapper.findAll('.agg-item')
    expect(items[0].find('.agg-capability').text()).toBe('可下载')
    expect(items[1].find('.agg-capability').text()).toBe('无适配器')
  })

  it('能力标注失败时降级为无徽标：搜索结果照常渲染、不弹错误 toast', async () => {
    mockedSearch.mockResolvedValueOnce(RESPONSE)
    mockedCapabilities.mockRejectedValueOnce(new Error('capabilities down'))
    const wrapper = mountView()

    await doSearch(wrapper)

    expect(wrapper.findAll('.agg-item')).toHaveLength(2)
    expect(wrapper.findAll('.agg-capability')).toHaveLength(0)
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('items 内联能力字段优先（C-03）：不发批量能力请求即可渲染徽标', async () => {
    const response: AggregateResponse = {
      ...RESPONSE,
      items: [
        { ...RESPONSE.items[0], downloadable: true, download_type: 'full_text', requires_hcno: true },
        { ...RESPONSE.items[1], downloadable: false, download_type: 'unsupported', requires_hcno: false },
      ],
    }
    mockedSearch.mockResolvedValueOnce(response)
    const wrapper = mountView()

    await doSearch(wrapper)
    await nextTick()

    // 内联字段齐全 ⇒ 零额外请求（省一次往返）
    expect(mockedCapabilities).not.toHaveBeenCalled()
    const items = wrapper.findAll('.agg-item')
    expect(items[0].find('.agg-capability').text()).toBe('可下载')
    expect(items[1].find('.agg-capability').text()).toBe('无适配器')
  })

  it('内联能力缺失项回退批量接口：只请求缺失项（旧后端/降级兼容）', async () => {
    const response: AggregateResponse = {
      ...RESPONSE,
      items: [
        { ...RESPONSE.items[0], downloadable: true, download_type: 'full_text', requires_hcno: true },
        // 旧后端无内联字段 / 能力服务降级为 null ⇒ 该条回退批量查询
        { ...RESPONSE.items[1], downloadable: null, download_type: null, requires_hcno: null },
      ],
    }
    mockedSearch.mockResolvedValueOnce(response)
    mockedCapabilities.mockResolvedValueOnce({
      capabilities: {
        'GB/T 1.2-2020': {
          downloadable: false,
          type: 'unsupported',
          adapter: '',
          reason: 'no_adapter_for_std_type',
        },
      },
    })
    const wrapper = mountView()

    await doSearch(wrapper)
    await nextTick()

    expect(mockedCapabilities).toHaveBeenCalledTimes(1)
    expect(mockedCapabilities).toHaveBeenCalledWith(['GB/T 1.2-2020'], '/aggregate', ['dbba'])
    const items = wrapper.findAll('.agg-item')
    expect(items[0].find('.agg-capability').text()).toBe('可下载') // 内联命中
    expect(items[1].find('.agg-capability').text()).toBe('无适配器') // 回退命中
  })

  it('「按站点分组」视图同样展示下载能力徽标', async () => {
    mockedSearch.mockResolvedValueOnce(RESPONSE)
    mockedCapabilities.mockResolvedValueOnce({
      capabilities: {
        'GB/T 1.1-2020': {
          downloadable: true,
          type: 'full_text',
          adapter: 'openstd_download',
          reason: 'full_text_available',
          requires_hcno: true,
        },
        'GB/T 1.2-2020': {
          downloadable: false,
          type: 'unsupported',
          adapter: '',
          reason: 'no_adapter_for_std_type',
        },
      },
    })
    const wrapper = mountView()
    await doSearch(wrapper)
    await nextTick()

    const toGrouped = wrapper.findAll('.stub-selectbutton button').find(b => b.text() === '按站点分组')
    await toGrouped!.trigger('click')

    const groups = wrapper.findAll('.agg-group')
    expect(groups[0].find('.agg-capability').text()).toBe('可下载')
    expect(groups[1].findAll('.agg-capability').map(tag => tag.text())).toEqual(['可下载', '无适配器'])
  })

  it('结果行展示排序理由（机器键本地化）且键盘可聚焦', async () => {
    mockedSearch.mockResolvedValueOnce(RESPONSE)
    const wrapper = mountView()
    await doSearch(wrapper)

    const reasons = wrapper.findAll('.agg-rank-reason')
    expect(reasons).toHaveLength(2)
    expect(reasons[0].text()).toBe('现行 / 2 站 / 可下载')
    expect(reasons[1].text()).toBe('已废止')
    // 键盘可达：静态说明文本可聚焦，且语义为 note
    expect(reasons[0].attributes('tabindex')).toBe('0')
    expect(reasons[0].attributes('role')).toBe('note')
    // 不出现裸 i18n key / 机器键
    expect(wrapper.html()).not.toContain('aggregate_search.rank_reason')
    expect(reasons[0].text()).not.toContain('2sites')
  })

  it('排序理由三语：en 下为英文文案', async () => {
    mockedSearch.mockResolvedValueOnce(RESPONSE)
    const wrapper = mountView('en')
    await doSearch(wrapper)

    const reasons = wrapper.findAll('.agg-rank-reason')
    expect(reasons[0].text()).toBe('Active / 2 sites / Downloadable')
    expect(reasons[1].text()).toBe('Withdrawn')
  })

  it('「按站点分组」视图同样展示排序理由', async () => {
    mockedSearch.mockResolvedValueOnce(RESPONSE)
    const wrapper = mountView()
    await doSearch(wrapper)

    const toGrouped = wrapper.findAll('.stub-selectbutton button').find(b => b.text() === '按站点分组')
    await toGrouped!.trigger('click')

    const groups = wrapper.findAll('.agg-group')
    expect(groups[0].findAll('.agg-rank-reason').map(node => node.text())).toEqual(['现行 / 2 站 / 可下载'])
    expect(groups[1].findAll('.agg-rank-reason').map(node => node.text())).toEqual(['现行 / 2 站 / 可下载', '已废止'])
  })

  it('三语文案来自 locales：en 下标题/按钮为英文且无裸 key', async () => {
    mockedSearch.mockRejectedValueOnce({ response: { status: 409, data: { error: 'disabled' } } })
    const wrapper = mountView('en')
    await doSearch(wrapper, 'GB/T 1.1-2020')

    expect(wrapper.find('.page-title').text()).toBe('Aggregate Search')
    expect(wrapper.find('.search-row button').text()).toContain('Search')
    expect(wrapper.find('.agg-disabled').text()).toContain('Aggregate search is not enabled')
    expect(wrapper.html()).not.toContain('aggregate_search.')
  })

  it('Q-07 名称查询深链：/aggregate?q= 带入输入并自动检索', async () => {
    window.history.pushState({}, '', '/aggregate?q=GB%2FT%201.1-2020')
    mockedSearch.mockResolvedValueOnce(RESPONSE)
    try {
      const wrapper = mountView()
      await flushPromises()

      expect((wrapper.find('input').element as HTMLInputElement).value).toBe('GB/T 1.1-2020')
      expect(mockedSearch).toHaveBeenCalledWith('GB/T 1.1-2020', 6, '/aggregate')
    } finally {
      window.history.pushState({}, '', '/')
    }
  })

  it('Q-07 深链无 q 参数时不自动检索（默认空态不变）', async () => {
    mockedSearch.mockClear()
    mountView()
    await flushPromises()
    expect(mockedSearch).not.toHaveBeenCalled()
  })

  it('Q-07 深链 q 为中文名称（URL 编码）：解码后带入并检索', async () => {
    const name = '气瓶安全技术规程'
    window.history.pushState({}, '', `/aggregate?q=${encodeURIComponent(name)}`)
    mockedSearch.mockResolvedValueOnce(RESPONSE)
    const wrapper = mountView()
    await flushPromises()
    expect((wrapper.find('input').element as HTMLInputElement).value).toBe(name)
    expect(mockedSearch).toHaveBeenCalledWith(name, 6, '/aggregate')
    window.history.pushState({}, '', '/')
  })
})
