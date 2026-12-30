// AggregateSearchView.localPdfHits.test.ts — 聚合搜索页「本地查询结果」面板集成测试
//
// 与 AggregateSearchView.tabs.test.ts（双主标签/站点信息二级/旧后端/三语）分文件守 G-010。
// 覆盖：
//   1. 切到本地主标签：命中/状态/页码/打开链接/覆盖率摘要齐全，外部面板状态保持；
//   2. 外部与本地都为空：外部空状态 + 本地 0 命中态/覆盖提示/覆盖率摘要；
//   3. 外部站点全部失败但本地有命中：空状态不出现、站点失败提示保留、本地命中独立可见；
//   4. 新后端但无 local_pdf_coverage：隐藏覆盖率摘要，静态覆盖提示仍在。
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

function mountView(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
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

describe('AggregateSearchView 本地查询结果面板', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockedCapabilities.mockResolvedValue({ capabilities: {} })
  })

  it('切到本地主标签：命中/状态/页码/打开链接/覆盖率摘要齐全，外部面板状态保持', async () => {
    mockedSearch.mockResolvedValueOnce(localResponse())
    const wrapper = mountView()
    await doSearch(wrapper)
    await switchTab(wrapper, '本地查询结果')

    const external = externalPanel(wrapper)!
    const local = localPanel(wrapper)!
    expect(local.attributes('data-p-active')).toBe('true')
    expect(external.attributes('data-p-active')).toBe('false')
    // 外部面板未被卸载/合并，仍保留原外部条目
    expect(external.findAll('.agg-item')).toHaveLength(1)

    expect(local.find('.agg-local-title').text()).toBe('本地查询结果')
    expect(local.find('.agg-local-scope').text()).toContain('覆盖已处理及已回填文件')
    expect(local.find('.agg-local-scope').text()).toContain('未回填的历史文件不会出现在结果中')
    expect(local.find('.agg-local-coverage').text()).toBe(
      '已索引 3/10 份 PDF（42 页） · B 作业：完成 5、部分 1、跳过 1、失败 1、待处理 1、处理中 2',
    )

    const items = local.findAll('.agg-local-item')
    expect(items).toHaveLength(2)
    expect(items[0].text()).toContain('GB/T 1.1-2020')
    expect(items[0].text()).toContain('标准化工作导则')
    expect(items[0].find('.agg-local-status').text()).toBe('现行')
    expect(items[0].text()).toContain('本地正文片段：标准化工作的导则。')
    expect(items[0].find('.agg-local-page').text()).toBe('第 3 页')
    // 标准号/名称为空时标题回退 file_name；空状态显示「未知」（与 Win 对齐）
    expect(items[1].find('.agg-local-number').text()).toBe('历史扫描件.pdf')
    expect(items[1].find('.agg-local-page').text()).toBe('第 1 页')
    expect(items[1].find('.agg-local-status').text()).toBe('未知')

    const links = local.findAll('a.agg-local-open')
    expect(links).toHaveLength(2)
    expect(links[0].attributes('href')).toBe('/api/query/local-pdf/lineage%2F001#page=3')
    expect(links[0].attributes('target')).toBe('_blank')
    expect(links[0].attributes('rel')).toBe('noopener')
    expect(links[1].attributes('href')).toBe('/api/query/local-pdf/lineage-002#page=1')
    // 本地面板不含空状态/外部排序理由；同一标准号在两个主标签各出现一次，是有意口径（不合并）
    expect(local.find('.agg-empty').exists()).toBe(false)
    expect(local.find('.agg-rank-reason').exists()).toBe(false)
    expect(local.text()).toContain('GB/T 1.1-2020')
    expect(external.text()).toContain('GB/T 1.1-2020')
  })

  it('外部与本地都为空：外部显示空状态；本地主标签显示 0 命中、覆盖提示与覆盖率摘要', async () => {
    mockedSearch.mockResolvedValueOnce(
      localResponse([], COVERAGE, {
        items: [],
        reason: 'not_found_any',
        sites: [{ site: 'std_gov', ok: true, elapsed_ms: 90, count: 0, error: '' }],
        stats: { sites_total: 1, sites_ok: 1, sites_failed: 0, items: 0 },
      }),
    )
    const wrapper = mountView()
    await doSearch(wrapper, '不存在的标准')

    const external = externalPanel(wrapper)!
    const local = localPanel(wrapper)!
    expect(wrapper.find('.agg-empty').exists()).toBe(true)
    expect(external.find('.agg-empty').text()).toContain('未找到匹配的标准')
    // 0 命中时本地主标签仍存在（新后端返回空数组），只是不显示计数角标
    expect(wrapper.findAll('[role="tab"]')).toHaveLength(2)
    expect(wrapper.find('.agg-tab-count').exists()).toBe(false)

    await switchTab(wrapper, '本地查询结果')
    expect(local.attributes('data-p-active')).toBe('true')
    expect(local.find('.agg-local-title').text()).toBe('本地查询结果')
    expect(local.find('.agg-local-scope').text()).toContain('未回填的历史文件不会出现在结果中')
    expect(local.find('.agg-local-coverage').text()).toContain('已索引 3/10 份 PDF（42 页）')
    expect(local.find('.agg-local-empty').text()).toBe('本地正文未命中')
    expect(local.findAll('.agg-local-item')).toHaveLength(0)
    // 全局空状态只在外部面板，不在本地面板
    expect(local.find('.agg-empty').exists()).toBe(false)
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('外部站点全部失败但本地有命中：空状态不出现，站点失败提示保留，本地命中独立可见', async () => {
    mockedSearch.mockResolvedValueOnce(
      localResponse(LOCAL_HITS, COVERAGE, {
        items: [],
        reason: 'all_sites_failed',
        sites: [{ site: 'std_gov', ok: false, elapsed_ms: 8000, count: 0, error: 'timeout', error_kind: 'timeout' }],
        stats: {
          sites_total: 1,
          sites_ok: 0,
          sites_failed: 1,
          items: 0,
          sites_detail: [
            { site: 'std_gov', ok: false, elapsed_ms: 8000, count: 0, error_kind: 'timeout', error: 'timeout' },
          ],
        },
      }),
    )
    const wrapper = mountView()
    await doSearch(wrapper)

    const external = externalPanel(wrapper)!
    expect(wrapper.find('.agg-empty').exists()).toBe(false)
    const failed = external.find('.agg-sites-failed')
    expect(failed.exists()).toBe(true)
    expect(failed.text()).toContain('1 个站点暂不可用')
    expect(external.find('.agg-external-local-hint').exists()).toBe(true)

    await switchTab(wrapper, '本地查询结果')
    expect(localPanel(wrapper)!.findAll('.agg-local-item')).toHaveLength(2)
    expect(localPanel(wrapper)!.find('.agg-local-status').text()).toBe('现行')
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('新后端但无 local_pdf_coverage（DB 异常/字段缺失）：隐藏覆盖率摘要，静态覆盖提示仍在', async () => {
    mockedSearch.mockResolvedValueOnce(localResponse(LOCAL_HITS, null))
    const wrapper = mountView()
    await doSearch(wrapper)
    await switchTab(wrapper, '本地查询结果')

    const local = localPanel(wrapper)!
    expect(local.find('.agg-local-coverage').exists()).toBe(false)
    expect(local.find('.agg-local-scope').text()).toBe('本地正文检索覆盖已处理及已回填文件；未回填的历史文件不会出现在结果中')
    expect(local.findAll('.agg-local-item')).toHaveLength(2)
    expect(local.find('.agg-local-refresh').exists()).toBe(true)
  })
})
