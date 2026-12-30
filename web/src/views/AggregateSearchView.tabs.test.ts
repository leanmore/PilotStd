// AggregateSearchView.tabs.test.ts — 聚合搜索页双主标签信息架构（P3-02）集成测试
//
// 覆盖：
//   1. 主标签只有「外部查询结果 / 本地查询结果」；默认外部面板；本地命中不混入外部结果；
//   2. 站点信息是外部结果内的二级信息：不在主标签列表，只在外部面板，本地面板不含；
//   3. 外部无结果但有本地命中：不显示全局空状态；外部提示本地命中并可一键切到本地；
//   4. 旧响应无 local_pdf_hits：仅外部主标签，不显示本地命中/刷新/覆盖率（不误标本地能力）；
//   5. 旧响应无 local_pdf_hits 且外部无结果：仍显示「未找到」空状态；
//   6. 主标签切换保留外部合并/分组视图模式；
//   7. en / zh-TW 主标签、站点信息、本地标题与状态来自 locales（无裸 key）。
// 本地渲染/覆盖率/空态细节见 AggregateSearchView.localPdfHits.test.ts；刷新见 .refresh.test.ts。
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
import type { AggregateResponse, LocalPdfCoverage, LocalPdfHit } from '@/types/api'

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
  reason: '',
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

const COVERAGE: LocalPdfCoverage = {
  total_active_pdfs: 10,
  indexed_active_pdfs: 3,
  unindexed_active_pdfs: 7,
  indexed_pages: 42,
  indexed_chars: 12345,
  jobs: { pending: 1, processing: 2, completed: 5, partial: 1, skipped: 1, failed: 1 },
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

function localResponse(
  hits: LocalPdfHit[] = LOCAL_HITS,
  coverage: LocalPdfCoverage | null = COVERAGE,
  overrides: Partial<AggregateResponse> = {},
): AggregateResponse {
  return {
    ...EXTERNAL_RESPONSE,
    ...overrides,
    local_pdf_hits: hits,
    stats: {
      ...EXTERNAL_RESPONSE.stats,
      ...(overrides.stats ?? {}),
      local_pdf_hits: hits.length,
      local_pdf_coverage: coverage,
    },
  }
}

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

function tabTexts(wrapper: ReturnType<typeof mountView>): string[] {
  return wrapper.findAll('[role="tab"]').map(node => node.text())
}

async function switchTab(wrapper: ReturnType<typeof mountView>, label: string) {
  const tab = wrapper.findAll('[role="tab"]').find(node => node.text().includes(label))
  expect(tab, `未找到主标签：${label}`).toBeTruthy()
  await tab!.trigger('click')
  await flushPromises()
}

function panelWith(wrapper: ReturnType<typeof mountView>, selector: string) {
  return wrapper.findAll('[role="tabpanel"]').find(panel => panel.find(selector).exists())
}

function externalPanel(wrapper: ReturnType<typeof mountView>) {
  return panelWith(wrapper, '.agg-external')
}

function localPanel(wrapper: ReturnType<typeof mountView>) {
  return panelWith(wrapper, '.agg-local-hits')
}

describe('AggregateSearchView 双主标签信息架构（P3-02）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockedCapabilities.mockResolvedValue({ capabilities: {} })
  })

  it('双主标签：只有「外部查询结果 / 本地查询结果」，默认外部面板，本地结果未混入外部', async () => {
    mockedSearch.mockResolvedValueOnce(localResponse())
    const wrapper = mountView()
    await doSearch(wrapper)

    const tabs = tabTexts(wrapper)
    expect(tabs).toHaveLength(2)
    expect(tabs[0]).toContain('外部查询结果')
    expect(tabs[1]).toContain('本地查询结果')
    // 本地主标签显示命中数角标（仅辅助信息）
    expect(wrapper.find('.agg-tab-count').text()).toBe('2')

    const external = externalPanel(wrapper)!
    const local = localPanel(wrapper)!
    expect(external).toBeTruthy()
    expect(local).toBeTruthy()
    // 默认停用外部主标签：外部结果照常渲染，本地命中只存在于本地面板
    expect(external.attributes('data-p-active')).toBe('true')
    expect(local.attributes('data-p-active')).toBe('false')
    expect(external.findAll('.agg-item')).toHaveLength(1)
    expect(external.findAll('.agg-local-item')).toHaveLength(0)
    expect(external.find('.agg-local-hits').exists()).toBe(false)
    expect(local.find('.agg-item').exists()).toBe(false)
    expect(local.findAll('.agg-local-item')).toHaveLength(2)
    // 外部结果未被本地命中改写（仍是后端外部条目）
    expect(external.find('.agg-summary').text()).toContain('1 条结果')
  })

  it('站点信息是外部结果内二级信息：不是主标签，只在外部面板，本地面板不含', async () => {
    mockedSearch.mockResolvedValueOnce(localResponse())
    const wrapper = mountView()
    await doSearch(wrapper)

    // 主标签列表只有两类结果，不含站点信息
    const tabs = tabTexts(wrapper)
    expect(tabs).toHaveLength(2)
    expect(tabs.join('|')).not.toContain('站点信息')
    expect(wrapper.find('[role="tablist"]').text()).not.toContain('站点信息')

    const external = externalPanel(wrapper)!
    const siteInfo = external.find('.agg-sites')
    expect(siteInfo.exists()).toBe(true)
    expect(siteInfo.find('.agg-sites-title').text()).toBe('站点信息')
    expect(siteInfo.find('.agg-sites-status').text()).toBe('1 / 1 站点成功')
    // 站点信息不是第三个主标签，也不是本地面板内容
    expect(localPanel(wrapper)!.find('.agg-sites').exists()).toBe(false)

    await switchTab(wrapper, '本地查询结果')
    expect(externalPanel(wrapper)!.find('.agg-sites').exists()).toBe(true)
    expect(localPanel(wrapper)!.find('.agg-sites').exists()).toBe(false)
    expect(wrapper.find('[role="tablist"]').text()).not.toContain('站点信息')
  })

  it('外部无结果但有本地命中：不显示空状态；外部提示本地命中并可一键切到本地主标签', async () => {
    mockedSearch.mockResolvedValueOnce(
      localResponse(LOCAL_HITS, COVERAGE, {
        items: [],
        reason: 'not_found_any',
        stats: { sites_total: 1, sites_ok: 1, sites_failed: 0, items: 0 },
      }),
    )
    const wrapper = mountView()
    await doSearch(wrapper, '标准化工作导则')

    const external = externalPanel(wrapper)!
    // 既有空状态语义：外部与本地都无命中才显示 AggregateEmptyState
    expect(wrapper.find('.agg-empty').exists()).toBe(false)
    const hint = external.find('.agg-external-local-hint')
    expect(hint.exists()).toBe(true)
    expect(hint.text()).toContain('外部站点未找到匹配的标准，本地查询结果有 2 条命中')
    expect(hint.find('.agg-view-local').exists()).toBe(true)
    expect(external.findAll('.agg-item')).toHaveLength(0)
    expect(external.attributes('data-p-active')).toBe('true')

    // 一键切到本地主标签
    await hint.find('.agg-view-local').trigger('click')
    await flushPromises()
    expect(localPanel(wrapper)!.attributes('data-p-active')).toBe('true')
    expect(externalPanel(wrapper)!.attributes('data-p-active')).toBe('false')
    expect(localPanel(wrapper)!.findAll('.agg-local-item')).toHaveLength(2)
    expect(localPanel(wrapper)!.find('a.agg-local-open').attributes('href')).toBe(
      '/api/query/local-pdf/lineage%2F001#page=3',
    )
    expect(toast.error).not.toHaveBeenCalled()

    // 外部合并/分组视图不受影响：按站点分组仍可切换，本地命中不出现于外部面板
    await switchTab(wrapper, '外部查询结果')
    const toGrouped = wrapper.findAll('.stub-selectbutton button').find(b => b.text() === '按站点分组')
    expect(toGrouped).toBeTruthy()
    await toGrouped!.trigger('click')
    expect(externalPanel(wrapper)!.findAll('.agg-group')).toHaveLength(1)
    expect(externalPanel(wrapper)!.find('.agg-empty').exists()).toBe(false)
    expect(externalPanel(wrapper)!.find('.agg-local-item').exists()).toBe(false)
    expect(localPanel(wrapper)!.findAll('.agg-local-item')).toHaveLength(2)
  })

  it('旧响应无 local_pdf_hits：只有外部主标签，不显示本地命中/刷新/覆盖率（不误标本地能力）', async () => {
    const legacy: AggregateResponse = { ...EXTERNAL_RESPONSE }
    mockedSearch.mockResolvedValueOnce(legacy)
    const wrapper = mountView()
    await doSearch(wrapper)

    expect(tabTexts(wrapper)).toHaveLength(1)
    expect(tabTexts(wrapper)[0]).toContain('外部查询结果')
    expect(wrapper.findAll('.agg-tab-local')).toHaveLength(0)
    expect(wrapper.find('.agg-local-hits').exists()).toBe(false)
    expect(wrapper.find('.agg-local-refresh').exists()).toBe(false)
    expect(wrapper.find('.agg-local-coverage').exists()).toBe(false)
    expect(wrapper.find('.agg-empty').exists()).toBe(false)
    expect(wrapper.findAll('.agg-item')).toHaveLength(1)
    expect(wrapper.find('.agg-item').text()).toContain('GB/T 1.1-2020')
    expect(wrapper.find('.agg-sites-status').text()).toBe('1 / 1 站点成功')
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
    expect(tabTexts(wrapper)).toHaveLength(1)
    expect(wrapper.find('.agg-local-hits').exists()).toBe(false)
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('主标签切换保留外部视图模式与合并/分组行为', async () => {
    mockedSearch.mockResolvedValueOnce(localResponse())
    const wrapper = mountView()
    await doSearch(wrapper)

    const external = externalPanel(wrapper)!
    expect(external.findAll('.agg-item')).toHaveLength(1)
    const toGrouped = wrapper.findAll('.stub-selectbutton button').find(b => b.text() === '按站点分组')
    await toGrouped!.trigger('click')
    expect(external.findAll('.agg-group')).toHaveLength(1)
    expect(external.find('.agg-group').text()).toContain('std_gov')
    expect(external.find('.agg-group').text()).toContain('GB/T 1.1-2020')

    // 切到本地再切回：外部仍保持「按站点分组」，本地命中不受影响
    await switchTab(wrapper, '本地查询结果')
    expect(localPanel(wrapper)!.findAll('.agg-local-item')).toHaveLength(2)
    await switchTab(wrapper, '外部查询结果')
    expect(externalPanel(wrapper)!.findAll('.agg-group')).toHaveLength(1)
    expect(externalPanel(wrapper)!.find('.agg-item').exists()).toBe(false)

    const toMerged = wrapper.findAll('.stub-selectbutton button').find(b => b.text() === '合并列表')
    await toMerged!.trigger('click')
    expect(externalPanel(wrapper)!.findAll('.agg-item')).toHaveLength(1)
    expect(externalPanel(wrapper)!.findAll('.agg-local-item')).toHaveLength(0)
  })

  it('三语：en 下主标签/站点信息/本地标题/状态/覆盖率摘要来自 locales，不出现裸 key', async () => {
    mockedSearch.mockResolvedValueOnce(localResponse())
    const wrapper = mountView('en')
    await doSearch(wrapper)

    const tabs = tabTexts(wrapper)
    expect(tabs).toHaveLength(2)
    expect(tabs[0]).toContain('External results')
    expect(tabs[1]).toContain('Local results')
    expect(externalPanel(wrapper)!.find('.agg-sites-title').text()).toBe('Site info')

    await switchTab(wrapper, 'Local results')
    const local = localPanel(wrapper)!
    expect(local.find('.agg-local-title').text()).toBe('Local results')
    expect(local.find('.agg-local-count').text()).toBe('2 hits')
    expect(local.find('.agg-local-page').text()).toBe('Page 3')
    expect(local.find('.agg-local-open').text()).toContain('Open local PDF')
    expect(local.find('.agg-local-refresh').text()).toContain('Refresh local results')
    expect(local.find('.agg-local-scope').text()).toContain('unbackfilled historical files are not included')
    expect(local.findAll('.agg-local-status').map(node => node.text())).toEqual(['Active', 'Unknown'])
    expect(local.find('.agg-local-coverage').text()).toContain('Indexed 3/10 PDFs (42 pages)')
    expect(local.find('.agg-local-coverage').text()).toContain('B jobs: completed 5, partial 1, skipped 1, failed 1, pending 1, processing 2')
    expect(wrapper.html()).not.toContain('aggregate_search.')
  })

  it('三语：zh-TW 下主标签/站点信息/本地标题与状态为繁体词典', async () => {
    mockedSearch.mockResolvedValueOnce(localResponse())
    const wrapper = mountView('zh-TW')
    await doSearch(wrapper)

    const tabs = tabTexts(wrapper)
    expect(tabs[0]).toContain('外部查詢結果')
    expect(tabs[1]).toContain('本地查詢結果')
    expect(externalPanel(wrapper)!.find('.agg-sites-title').text()).toBe('站點資訊')

    await switchTab(wrapper, '本地查詢結果')
    const local = localPanel(wrapper)!
    expect(local.find('.agg-local-title').text()).toBe('本地查詢結果')
    expect(local.find('.agg-local-status').text()).toBe('現行')
    expect(local.find('.agg-local-coverage').text()).toContain('已索引 3/10 份 PDF（42 頁）')
    expect(wrapper.html()).not.toContain('aggregate_search.')
  })
})
