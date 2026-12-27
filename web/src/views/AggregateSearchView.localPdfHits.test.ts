// AggregateSearchView.localPdfHits.test.ts — 聚合搜索页「本地正文命中区」集成测试
//
// 与主视图测试分文件守 G-010 行数。覆盖：
//   1. 有本地命中：命中区渲染 snippet/页码/状态/打开链接（编码），外部结果仍正常；
//   2. 外部无结果但有本地命中：不显示「没有结果」空状态（合并/分组视图都不显示）；
//   3. 旧响应无 local_pdf_hits：外部结果正常渲染、不出现本地命中区；空结果仍显示空状态；
//   4. 外部与本地都为空：显示空状态 + 覆盖范围提示；
//   5. 外部站点全部失败但本地有命中：失败提示保留、不显示空状态；
//   6. 三语文案来自 locales，不出现裸 key。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import PrimeVue from 'primevue/config'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import AggregateSearchView from './AggregateSearchView.vue'
import { getAggregateSearch } from '@/api/queryAggregate'
import { getDownloadCapabilities } from '@/api/downloadCapabilities'
import type { AggregateResponse, LocalPdfHit } from '@/types/api'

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

const EXTERNAL_RESPONSE: AggregateResponse = {
  enabled: true,
  query: 'GB/T 1.1-2020',
  elapsed_ms: 100,
  items: [
    {
      standard_number: 'GB/T 1.1-2020',
      standard_name: '标准化工作导则 第1部分',
      status: '现行',
      status_key: 'active',
      confidence: 'exact',
      sources: ['std_gov'],
      rank_score: 1,
      rank_reason: 'active',
    },
  ],
  sites: [{ site: 'std_gov', ok: true, elapsed_ms: 50, count: 1, error: '' }],
  stats: { sites_total: 1, sites_ok: 1, sites_failed: 0, items: 1 },
}

const LOCAL_HITS: LocalPdfHit[] = [
  {
    lineage_id: 'lineage/001',
    standard_number: 'GB/T 1.1-2020',
    standard_name: '标准化工作导则',
    status: '现行',
    page_no: 3,
    snippet: '本地正文片段：标准化工作的导则。',
    file_name: 'GBT 1.1-2020.pdf',
  },
  {
    lineage_id: 'lineage-002',
    standard_number: '',
    standard_name: '',
    status: '',
    page_no: 1,
    snippet: '回退文件名的命中片段',
    file_name: '历史扫描件.pdf',
  },
]

/** 「按站点分组」替身：渲染可点击的分段按钮，模拟 AppSelectButton 的 v-model 语义 */
const StubSelectButton = {
  name: 'AppSelectButton',
  props: ['modelValue', 'options', 'optionLabel', 'optionValue'],
  emits: ['update:modelValue'],
  template: `<div class="stub-selectbutton">
    <button v-for="opt in options" :key="opt.value" @click="$emit('update:modelValue', opt.value)">{{ opt.label }}</button>
  </div>`,
}

type Locale = 'zh-CN' | 'zh-TW' | 'en'

function mountView(locale: Locale = 'zh-CN') {
  const i18n = createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
  return mount(AggregateSearchView, {
    global: {
      plugins: [PrimeVue, i18n],
      stubs: { AppSelectButton: StubSelectButton },
    },
  })
}

async function doSearch(wrapper: ReturnType<typeof mountView>, keyword = 'GB/T 1.1-2020') {
  await wrapper.find('input').setValue(keyword)
  await wrapper.find('.search-row button').trigger('click')
  await flushPromises()
}

describe('AggregateSearchView 本地正文命中区', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockedCapabilities.mockResolvedValue({ capabilities: {} })
  })

  it('有本地命中：命中区渲染 snippet/页码/状态/打开链接，外部结果仍正常', async () => {
    mockedSearch.mockResolvedValueOnce({ ...EXTERNAL_RESPONSE, local_pdf_hits: LOCAL_HITS })
    const wrapper = mountView()
    await doSearch(wrapper)

    expect(wrapper.findAll('.agg-item')).toHaveLength(1)
    const section = wrapper.find('.agg-local-hits')
    expect(section.exists()).toBe(true)
    expect(section.find('.agg-local-title').text()).toBe('本地正文命中')
    expect(section.find('.agg-local-scope').text()).toContain('覆盖已处理文件')
    expect(section.find('.agg-local-scope').text()).toContain('历史文件未索引')

    const items = section.findAll('.agg-local-item')
    expect(items).toHaveLength(2)
    expect(items[0].text()).toContain('GB/T 1.1-2020')
    expect(items[0].text()).toContain('标准化工作导则')
    expect(items[0].text()).toContain('现行')
    expect(items[0].text()).toContain('本地正文片段：标准化工作的导则。')
    expect(items[0].find('.agg-local-page').text()).toBe('第 3 页')
    // 标准号/名称为空时标题回退 file_name
    expect(items[1].find('.agg-local-number').text()).toBe('历史扫描件.pdf')
    expect(items[1].find('.agg-local-page').text()).toBe('第 1 页')
    expect(items[1].find('.agg-local-status').exists()).toBe(false)

    const links = section.findAll('a.agg-local-open')
    expect(links).toHaveLength(2)
    expect(links[0].attributes('href')).toBe('/api/query/local-pdf/lineage%2F001#page=3')
    expect(links[0].attributes('target')).toBe('_blank')
    expect(links[0].attributes('rel')).toBe('noopener')
    expect(links[1].attributes('href')).toBe('/api/query/local-pdf/lineage-002#page=1')
    expect(wrapper.find('.agg-empty').exists()).toBe(false)
  })

  it('外部无结果但有本地命中：不显示空状态，合并/分组视图下本地命中都可见', async () => {
    mockedSearch.mockResolvedValueOnce({
      ...EXTERNAL_RESPONSE,
      items: [],
      local_pdf_hits: LOCAL_HITS,
      reason: 'not_found_any',
      sites: [{ site: 'std_gov', ok: true, elapsed_ms: 80, count: 0, error: '' }],
      stats: { sites_total: 1, sites_ok: 1, sites_failed: 0, items: 0 },
    })
    const wrapper = mountView()
    await doSearch(wrapper, '标准化工作导则')

    expect(wrapper.findAll('.agg-item')).toHaveLength(0)
    expect(wrapper.find('.agg-empty').exists()).toBe(false)
    expect(wrapper.find('.agg-local-hits').exists()).toBe(true)
    expect(wrapper.findAll('.agg-local-item')).toHaveLength(2)
    expect(wrapper.find('a.agg-local-open').attributes('href')).toBe('/api/query/local-pdf/lineage%2F001#page=3')
    expect(toast.error).not.toHaveBeenCalled()

    // 切到按站点分组：分组正常渲染，本地命中仍可见且不出现全局空状态
    const toGrouped = wrapper.findAll('.stub-selectbutton button').find(b => b.text() === '按站点分组')
    expect(toGrouped).toBeTruthy()
    await toGrouped!.trigger('click')
    expect(wrapper.findAll('.agg-group')).toHaveLength(1)
    expect(wrapper.find('.agg-empty').exists()).toBe(false)
    expect(wrapper.findAll('.agg-local-item')).toHaveLength(2)
  })

  it('旧响应无 local_pdf_hits：外部结果正常渲染，不出现本地命中区', async () => {
    const legacy: AggregateResponse = { ...EXTERNAL_RESPONSE }
    mockedSearch.mockResolvedValueOnce(legacy)
    const wrapper = mountView()
    await doSearch(wrapper)

    expect(wrapper.findAll('.agg-item')).toHaveLength(1)
    expect(wrapper.find('.agg-item').text()).toContain('GB/T 1.1-2020')
    expect(wrapper.find('.agg-local-hits').exists()).toBe(false)
    expect(wrapper.find('.agg-empty').exists()).toBe(false)
    expect(wrapper.html()).not.toContain('aggregate_search.')
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('旧响应无 local_pdf_hits 且外部无结果：仍显示「未找到」空状态', async () => {
    mockedSearch.mockResolvedValueOnce({
      ...EXTERNAL_RESPONSE,
      items: [],
      reason: 'not_found_any',
      sites: [{ site: 'std_gov', ok: true, elapsed_ms: 90, count: 0, error: '' }],
      stats: { sites_total: 1, sites_ok: 1, sites_failed: 0, items: 0 },
    })
    const wrapper = mountView()
    await doSearch(wrapper, '不存在的标准')

    const empty = wrapper.find('.agg-empty')
    expect(empty.exists()).toBe(true)
    expect(empty.text()).toContain('未找到匹配的标准')
    expect(wrapper.find('.agg-local-hits').exists()).toBe(false)
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('外部与本地都为空：显示空状态，并保留本地覆盖范围提示', async () => {
    mockedSearch.mockResolvedValueOnce({
      ...EXTERNAL_RESPONSE,
      items: [],
      local_pdf_hits: [],
      reason: 'not_found_any',
      sites: [{ site: 'std_gov', ok: true, elapsed_ms: 90, count: 0, error: '' }],
      stats: { sites_total: 1, sites_ok: 1, sites_failed: 0, items: 0 },
    })
    const wrapper = mountView()
    await doSearch(wrapper, '不存在的标准')

    expect(wrapper.find('.agg-empty').exists()).toBe(true)
    expect(wrapper.find('.agg-local-hits').exists()).toBe(true)
    expect(wrapper.find('.agg-local-scope').text()).toContain('历史文件未索引')
    expect(wrapper.find('.agg-local-empty').text()).toBe('本地正文未命中')
  })

  it('外部站点全部失败但本地有命中：空状态不出现，站点失败提示仍保留', async () => {
    mockedSearch.mockResolvedValueOnce({
      ...EXTERNAL_RESPONSE,
      items: [],
      local_pdf_hits: LOCAL_HITS,
      reason: 'all_sites_failed',
      sites: [{ site: 'std_gov', ok: false, elapsed_ms: 8000, count: 0, error: 'timeout', error_kind: 'timeout' }],
      stats: { sites_total: 1, sites_ok: 0, sites_failed: 1, items: 0 },
    })
    const wrapper = mountView()
    await doSearch(wrapper)

    expect(wrapper.find('.agg-empty').exists()).toBe(false)
    expect(wrapper.find('.agg-local-hits').exists()).toBe(true)
    expect(wrapper.findAll('.agg-local-item')).toHaveLength(2)
    const failed = wrapper.find('.agg-sites-failed')
    expect(failed.exists()).toBe(true)
    expect(failed.text()).toContain('1 个站点暂不可用')
  })

  it('本地命中区不改变现有合并/分组行为：切换后外部条目与本地命中都在', async () => {
    mockedSearch.mockResolvedValueOnce({ ...EXTERNAL_RESPONSE, local_pdf_hits: LOCAL_HITS })
    const wrapper = mountView()
    await doSearch(wrapper)

    const toGrouped = wrapper.findAll('.stub-selectbutton button').find(b => b.text() === '按站点分组')
    await toGrouped!.trigger('click')
    expect(wrapper.findAll('.agg-group')).toHaveLength(1)
    expect(wrapper.find('.agg-group').text()).toContain('std_gov')
    expect(wrapper.find('.agg-group').text()).toContain('GB/T 1.1-2020')
    expect(wrapper.findAll('.agg-local-item')).toHaveLength(2)

    const toMerged = wrapper.findAll('.stub-selectbutton button').find(b => b.text() === '合并列表')
    await toMerged!.trigger('click')
    expect(wrapper.findAll('.agg-item')).toHaveLength(1)
    expect(wrapper.findAll('.agg-local-item')).toHaveLength(2)
    expect(wrapper.find('.agg-local-snippet').text()).toBe('本地正文片段：标准化工作的导则。')
  })

  it('三语：en 下本地命中区文案来自 locales，不出现裸 key', async () => {
    mockedSearch.mockResolvedValueOnce({ ...EXTERNAL_RESPONSE, local_pdf_hits: LOCAL_HITS })
    const wrapper = mountView('en')
    await doSearch(wrapper)

    const section = wrapper.find('.agg-local-hits')
    expect(section.find('.agg-local-title').text()).toBe('Local PDF full-text hits')
    expect(section.find('.agg-local-count').text()).toBe('2 hits')
    expect(section.find('.agg-local-page').text()).toBe('Page 3')
    expect(section.find('a.agg-local-open').text()).toContain('Open local PDF')
    expect(section.find('.agg-local-scope').text()).toContain('historical files are not indexed')
    expect(wrapper.html()).not.toContain('aggregate_search.')
  })
})
