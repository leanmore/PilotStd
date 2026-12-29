// AggregateSearchView.refresh.test.ts — 聚合搜索页「刷新本地结果」（P2-09）集成测试
//
// 现状约束：后端没有本地独立检索端点（只有 GET /api/query/aggregate + /api/query/local-pdf/{id}），
// 因此 Web 刷新只能重跑聚合搜索（会同时重新查询外部站点）；本文件锁定其可观察行为：
//   1. 本地结果区「刷新本地结果」触发重新检索（同关键词/参数），新索引命中可见，停留在本地主标签；
//   2. 刷新中：按钮 loading/禁用、搜索与输入禁用，重复点击/回车不产生并发请求；旧结果暂留；
//   3. 刷新失败（非 409）：toast 错误提示 + 保留旧结果与当前标签（失败降级），可再次刷新成功；
//   4. 刷新遇到 409：进入未启用内联提示，不弹错误 toast；
//   5. 旧后端无 local_pdf_hits：不提供刷新入口、不发额外请求。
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

const EXTERNAL_ITEM = {
  standard_number: 'GB/T 1.1-2020',
  standard_name: '标准化工作导则 第1部分',
  status: '现行',
  status_key: 'active',
  confidence: 'exact',
  sources: ['std_gov'],
  rank_score: 1,
  rank_reason: 'active',
}

const BASE: AggregateResponse = {
  enabled: true,
  query: 'GB/T 1.1-2020',
  reason: '',
  elapsed_ms: 100,
  items: [EXTERNAL_ITEM],
  sites: [{ site: 'std_gov', ok: true, elapsed_ms: 50, count: 1, error: '' }],
  stats: { sites_total: 1, sites_ok: 1, sites_failed: 0, items: 1 },
}

const HIT_A: LocalPdfHit = {
  lineage_id: 'lineage-a',
  standard_number: 'GB/T 1.1-2020',
  standard_name: '标准化工作导则',
  status: '现行',
  page_no: 3,
  snippet: '原有索引命中片段',
  file_name: 'GBT 1.1-2020.pdf',
}

const HIT_NEW: LocalPdfHit = {
  lineage_id: 'lineage-new',
  standard_number: 'GB/T 1.2-2020',
  standard_name: '新完成索引的标准',
  status: '现行',
  page_no: 5,
  snippet: '新完成 B 作业后出现的命中片段',
  file_name: 'GBT 1.2-2020.pdf',
}

const COVERAGE_BEFORE: LocalPdfCoverage = {
  total_active_pdfs: 10,
  indexed_active_pdfs: 3,
  unindexed_active_pdfs: 7,
  indexed_pages: 42,
  indexed_chars: 12000,
  jobs: { pending: 1, processing: 2, completed: 5, partial: 1, skipped: 1, failed: 1 },
}

const COVERAGE_AFTER: LocalPdfCoverage = {
  total_active_pdfs: 10,
  indexed_active_pdfs: 4,
  unindexed_active_pdfs: 6,
  indexed_pages: 55,
  indexed_chars: 15000,
  jobs: { pending: 0, processing: 1, completed: 6, partial: 1, skipped: 1, failed: 1 },
}

function response(overrides: Partial<AggregateResponse> = {}): AggregateResponse {
  return { ...BASE, ...overrides }
}

function searchResponse(
  hits: LocalPdfHit[],
  coverage: LocalPdfCoverage,
  overrides: Partial<AggregateResponse> = {},
): AggregateResponse {
  return response({
    ...overrides,
    local_pdf_hits: hits,
    stats: {
      ...BASE.stats,
      ...(overrides.stats ?? {}),
      local_pdf_hits: hits.length,
      local_pdf_coverage: coverage,
    },
  })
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

function localPanel(wrapper: ReturnType<typeof mountView>) {
  return wrapper.findAll('[role="tabpanel"]').find(panel => panel.find('.agg-local-hits').exists())
}

function externalPanel(wrapper: ReturnType<typeof mountView>) {
  return wrapper.findAll('[role="tabpanel"]').find(panel => panel.find('.agg-external').exists())
}

describe('AggregateSearchView 刷新本地结果（P2-09）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockedCapabilities.mockResolvedValue({ capabilities: {} })
  })

  it('刷新触发重新检索（同关键词/参数）：新索引命中可见、覆盖率更新、停留在本地主标签', async () => {
    mockedSearch
      .mockResolvedValueOnce(searchResponse([HIT_A], COVERAGE_BEFORE))
      .mockResolvedValueOnce(searchResponse([HIT_A, HIT_NEW], COVERAGE_AFTER))
    const wrapper = mountView()
    await doSearch(wrapper)
    await switchTab(wrapper, '本地查询结果')

    let local = localPanel(wrapper)!
    expect(local.attributes('data-p-active')).toBe('true')
    expect(local.findAll('.agg-local-item')).toHaveLength(1)
    expect(local.findAll('.agg-local-item')[0].text()).toContain('原有索引命中片段')

    const refreshButton = local.find('.agg-local-refresh')
    expect(refreshButton.exists()).toBe(true)
    expect(refreshButton.text()).toContain('刷新本地结果')
    // 刷新入口只在本地结果区，不在外部结果区
    expect(externalPanel(wrapper)!.find('.agg-local-refresh').exists()).toBe(false)

    await refreshButton.trigger('click')
    await flushPromises()

    // 重跑聚合搜索（当前后端无本地独立检索端点）：同一关键词、上限与路由标签
    expect(mockedSearch).toHaveBeenCalledTimes(2)
    expect(mockedSearch).toHaveBeenNthCalledWith(2, 'GB/T 1.1-2020', 6, '/aggregate')
    expect(toast.error).not.toHaveBeenCalled()

    // 不重开页面/不切标签：仍在本地主标签，新索引命中与更新后的覆盖率可见
    local = localPanel(wrapper)!
    expect(local.attributes('data-p-active')).toBe('true')
    expect(externalPanel(wrapper)!.attributes('data-p-active')).toBe('false')
    expect(local.findAll('.agg-local-item')).toHaveLength(2)
    expect(local.text()).toContain('新完成 B 作业后出现的命中片段')
    expect(local.find('.agg-local-coverage').text()).toContain('已索引 4/10 份 PDF（55 页）')
    // 外部结果也随聚合响应刷新（当前方案的代价，见报告）；外部面板仍保留外部条目
    expect(externalPanel(wrapper)!.findAll('.agg-item')).toHaveLength(1)
  })

  it('刷新中：按钮 loading/禁用、输入与搜索禁用、旧结果暂留；重复点击/回车不产生并发请求', async () => {
    let resolveRefresh!: (value: AggregateResponse | null) => void
    mockedSearch
      .mockResolvedValueOnce(searchResponse([HIT_A], COVERAGE_BEFORE))
      .mockReturnValueOnce(new Promise((resolve) => { resolveRefresh = resolve }))
    const wrapper = mountView()
    await doSearch(wrapper)
    await switchTab(wrapper, '本地查询结果')

    await localPanel(wrapper)!.find('.agg-local-refresh').trigger('click')
    await nextTick()

    // 刷新中：第二次请求已发出且未返回
    expect(mockedSearch).toHaveBeenCalledTimes(2)
    const local = localPanel(wrapper)!
    const busy = local.find('.agg-local-refresh')
    expect(busy.attributes('disabled')).toBeDefined()
    expect(busy.attributes('aria-busy')).toBe('true')
    // 局部加载态：旧结果与当前主标签仍在（不显示整页骨架屏）
    expect(local.attributes('data-p-active')).toBe('true')
    expect(local.findAll('.agg-local-item')).toHaveLength(1)
    expect(wrapper.findComponent(AppLoading).exists()).toBe(false)
    // 搜索侧同样禁用，刷新中不可再触发
    expect(wrapper.find('.search-row button').attributes('disabled')).toBeDefined()
    expect(wrapper.find('input').attributes('disabled')).toBeDefined()

    // 重复点击刷新 / 回车：被并发保护与 inert 按钮拦截，不产生第 3 次请求
    await busy.trigger('click')
    await wrapper.find('input').trigger('keyup.enter')
    await nextTick()
    expect(mockedSearch).toHaveBeenCalledTimes(2)

    resolveRefresh(searchResponse([HIT_A, HIT_NEW], COVERAGE_AFTER))
    await flushPromises()

    const done = localPanel(wrapper)!
    expect(done.findAll('.agg-local-item')).toHaveLength(2)
    expect(done.find('.agg-local-refresh').attributes('disabled')).toBeUndefined()
    expect(done.find('.agg-local-refresh').attributes('aria-busy')).toBeUndefined()
    expect(wrapper.find('.search-row button').attributes('disabled')).toBeUndefined()
    expect(wrapper.find('input').attributes('disabled')).toBeUndefined()
    expect(done.attributes('data-p-active')).toBe('true')
  })

  it('刷新失败（非 409）：toast 错误提示、保留旧结果与当前标签（失败降级），可再次刷新成功', async () => {
    mockedSearch
      .mockResolvedValueOnce(searchResponse([HIT_A], COVERAGE_BEFORE))
      .mockRejectedValueOnce(new Error('network down'))
      .mockResolvedValueOnce(searchResponse([HIT_A, HIT_NEW], COVERAGE_AFTER))
    const wrapper = mountView()
    await doSearch(wrapper)
    await switchTab(wrapper, '本地查询结果')

    await localPanel(wrapper)!.find('.agg-local-refresh').trigger('click')
    await flushPromises()

    expect(toast.error).toHaveBeenCalledTimes(1)
    expect(toast.error.mock.calls[0][0]).toMatchObject({ key: 'aggregate_search.search_failed' })

    // 失败降级：旧结果不丢、当前主标签不跳走、刷新按钮恢复可用
    let local = localPanel(wrapper)!
    expect(local.attributes('data-p-active')).toBe('true')
    expect(local.findAll('.agg-local-item')).toHaveLength(1)
    expect(local.text()).toContain('原有索引命中片段')
    expect(externalPanel(wrapper)!.findAll('.agg-item')).toHaveLength(1)
    const retry = local.find('.agg-local-refresh')
    expect(retry.attributes('disabled')).toBeUndefined()

    await retry.trigger('click')
    await flushPromises()
    expect(mockedSearch).toHaveBeenCalledTimes(3)
    local = localPanel(wrapper)!
    expect(local.findAll('.agg-local-item')).toHaveLength(2)
    expect(local.text()).toContain('新完成 B 作业后出现的命中片段')
    // 仅第一次失败弹 toast，重试成功不再报错
    expect(toast.error).toHaveBeenCalledTimes(1)
  })

  it('刷新遇到 409：进入未启用内联提示，不弹错误 toast、不渲染结果', async () => {
    mockedSearch
      .mockResolvedValueOnce(searchResponse([HIT_A], COVERAGE_BEFORE))
      .mockRejectedValueOnce({ response: { status: 409, data: { error: 'aggregate disabled' } } })
    const wrapper = mountView()
    await doSearch(wrapper)
    await switchTab(wrapper, '本地查询结果')

    await localPanel(wrapper)!.find('.agg-local-refresh').trigger('click')
    await flushPromises()

    expect(toast.error).not.toHaveBeenCalled()
    const disabled = wrapper.find('.agg-disabled')
    expect(disabled.exists()).toBe(true)
    expect(disabled.text()).toContain('聚合搜索未启用')
    expect(wrapper.find('.agg-tabs').exists()).toBe(false)
    expect(wrapper.find('.agg-local-hits').exists()).toBe(false)
  })

  it('刷新后发起新搜索：回到外部主标签并重新进入整页加载态', async () => {
    let resolveNewSearch!: (value: AggregateResponse | null) => void
    mockedSearch
      .mockResolvedValueOnce(searchResponse([HIT_A], COVERAGE_BEFORE))
      .mockResolvedValueOnce(searchResponse([HIT_A, HIT_NEW], COVERAGE_AFTER))
      .mockReturnValueOnce(new Promise((resolve) => { resolveNewSearch = resolve }))
    const wrapper = mountView()
    await doSearch(wrapper)
    await switchTab(wrapper, '本地查询结果')
    await localPanel(wrapper)!.find('.agg-local-refresh').trigger('click')
    await flushPromises()
    expect(localPanel(wrapper)!.attributes('data-p-active')).toBe('true')

    // 刷新完成后，新搜索走整页加载态并回到外部主标签
    await wrapper.find('input').setValue('GB/T 1.2-2020')
    await wrapper.find('.search-row button').trigger('click')
    await nextTick()
    expect(wrapper.findComponent(AppLoading).exists()).toBe(true)
    expect(wrapper.find('.agg-tabs').exists()).toBe(false)

    resolveNewSearch(response({ query: 'GB/T 1.2-2020' }))
    await flushPromises()
    expect(mockedSearch).toHaveBeenNthCalledWith(3, 'GB/T 1.2-2020', 6, '/aggregate')
    expect(externalPanel(wrapper)!.attributes('data-p-active')).toBe('true')
    // 新搜索的响应是旧后端形态（无 local_pdf_hits）：本地标签不应残留
    expect(wrapper.findAll('[role="tab"]')).toHaveLength(1)
    expect(wrapper.find('.agg-local-hits').exists()).toBe(false)
  })

  it('旧后端（无 local_pdf_hits）：不提供刷新入口，搜索只发一次请求', async () => {
    mockedSearch.mockResolvedValueOnce(response())
    const wrapper = mountView()
    await doSearch(wrapper)

    expect(mockedSearch).toHaveBeenCalledTimes(1)
    expect(wrapper.find('.agg-local-hits').exists()).toBe(false)
    expect(wrapper.find('.agg-local-refresh').exists()).toBe(false)
    expect(wrapper.findAll('[role="tab"]')).toHaveLength(1)
    expect(wrapper.find('.agg-item').exists()).toBe(true)
  })
})
