// AggregateSearchView.localState.test.ts — 本地检索状态/重试集成（P3-07/P2-08）
//
// 后端契约：`GET /api/query/aggregate` 的 `stats.local_pdf_state = {status, error}`；
// 非 ok 时 `local_pdf_hits` 仍为 [] 且外部结果照常。覆盖：
//   1. timeout：超时错误 + 重试；重试成功后新命中出现、停留本地主标签、外部结果仍在；
//   2. error（settings_invalid）：错误+重试；重试成功且 0 命中后回到「本地正文未命中」；
//   3. disabled / unavailable：说明原因、无重试按钮、不显示「本地正文未命中」、不自动重试；
//   4. 旧后端无 local_pdf_state：无 local_pdf_hits 时仅外部主标签；有 local_pdf_hits 时保持既有空态；
//   5. 外部结果不受本地非 ok 状态影响（条目/站点失败/partial 提示照常）；
//   6. 三语 en：状态/重试/主标签文案本地化。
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
import type { AggregateResponse, LocalPdfCoverage, LocalPdfHit, LocalPdfState } from '@/types/api'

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

const COVERAGE: LocalPdfCoverage = {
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

const TIMEOUT: LocalPdfState = { status: 'timeout', error: 'local_search_timeout' }
const FAILED: LocalPdfState = { status: 'error', error: 'local_search_settings_invalid' }
const DISABLED: LocalPdfState = { status: 'disabled', error: '' }
const UNAVAILABLE: LocalPdfState = { status: 'unavailable', error: '' }
const OK: LocalPdfState = { status: 'ok', error: '' }

/**
 * 构造带本地状态的响应。state 传 undefined 表示不带 local_pdf_state（旧/上一版后端），
 * 但仍带 local_pdf_hits 数组；传 null 表示显式 null。
 */
function stateResponse(
  state: LocalPdfState | null | undefined,
  hits: LocalPdfHit[] = [],
  coverage: LocalPdfCoverage | null = COVERAGE,
  overrides: Partial<AggregateResponse> = {},
): AggregateResponse {
  const stats: AggregateResponse['stats'] = {
    ...BASE.stats,
    ...(overrides.stats ?? {}),
    local_pdf_hits: hits.length,
    local_pdf_coverage: coverage,
  }
  if (state !== undefined) stats.local_pdf_state = state
  return { ...BASE, ...overrides, local_pdf_hits: hits, stats }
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

describe('AggregateSearchView 本地检索状态与重试（P3-07/P2-08）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockedCapabilities.mockResolvedValue({ capabilities: {} })
  })

  it('timeout：本地超时错误 + 重试；重试成功后新命中出现并停留本地主标签，外部结果仍在', async () => {
    let resolveRetry!: (value: AggregateResponse | null) => void
    mockedSearch
      .mockResolvedValueOnce(stateResponse(TIMEOUT))
      .mockReturnValueOnce(new Promise((resolve) => { resolveRetry = resolve }))
    const wrapper = mountView()
    await doSearch(wrapper)

    // 外部结果照常；本地标签存在但默认停用
    expect(wrapper.findAll('[role="tab"]')).toHaveLength(2)
    expect(externalPanel(wrapper)!.findAll('.agg-item')).toHaveLength(1)
    expect(wrapper.find('.agg-empty').exists()).toBe(false)

    await switchTab(wrapper, '本地查询结果')
    let local = localPanel(wrapper)!
    expect(local.attributes('data-p-active')).toBe('true')
    const state = local.find('.agg-local-state')
    expect(state.exists()).toBe(true)
    expect(state.classes()).toContain('agg-local-state--timeout')
    expect(state.find('.agg-local-state-text').text()).toBe('本地正文检索超时，请缩小检索范围或稍后重试')
    expect(local.find('.agg-local-retry').text()).toContain('重试本地检索')
    // 超时不能误显示为「本地正文未命中」
    expect(local.find('.agg-local-empty').exists()).toBe(false)
    expect(local.findAll('.agg-local-item')).toHaveLength(0)
    expect(local.find('.agg-local-coverage').text()).toContain('已索引 3/10 份 PDF（42 页）')

    await local.find('.agg-local-retry').trigger('click')
    await nextTick()
    // 重试复用刷新机制：重跑聚合检索（同关键词/参数），局部 loading、旧状态保留
    expect(mockedSearch).toHaveBeenCalledTimes(2)
    expect(mockedSearch).toHaveBeenNthCalledWith(2, 'GB/T 1.1-2020', 6, '/aggregate')
    local = localPanel(wrapper)!
    expect(local.attributes('data-p-active')).toBe('true')
    expect(local.find('.agg-local-retry').attributes('disabled')).toBeDefined()
    expect(local.find('.agg-local-retry').attributes('aria-busy')).toBe('true')
    expect(local.find('.agg-local-state').exists()).toBe(true)
    expect(wrapper.findComponent(AppLoading).exists()).toBe(false)
    // 重试中再次点击不产生并发请求
    await local.find('.agg-local-retry').trigger('click')
    await nextTick()
    expect(mockedSearch).toHaveBeenCalledTimes(2)

    resolveRetry(stateResponse(OK, [HIT_A, HIT_NEW], COVERAGE_AFTER))
    await flushPromises()
    local = localPanel(wrapper)!
    expect(local.attributes('data-p-active')).toBe('true')
    expect(local.find('.agg-local-state').exists()).toBe(false)
    expect(local.find('.agg-local-empty').exists()).toBe(false)
    expect(local.findAll('.agg-local-item')).toHaveLength(2)
    expect(local.text()).toContain('新完成 B 作业后出现的命中片段')
    expect(local.find('.agg-local-coverage').text()).toContain('已索引 4/10 份 PDF（55 页）')
    expect(externalPanel(wrapper)!.findAll('.agg-item')).toHaveLength(1)
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('error（settings_invalid）：显示失败 + 重试；重试成功且 0 命中后回到「本地正文未命中」', async () => {
    mockedSearch
      .mockResolvedValueOnce(stateResponse(FAILED))
      .mockResolvedValueOnce(stateResponse(OK, []))
    const wrapper = mountView()
    await doSearch(wrapper)
    await switchTab(wrapper, '本地查询结果')

    let local = localPanel(wrapper)!
    expect(local.find('.agg-local-state-text').text()).toBe('本地正文检索失败')
    expect(local.find('.agg-local-state').attributes('data-error')).toBe('local_search_settings_invalid')
    expect(local.find('.agg-local-retry').exists()).toBe(true)
    expect(local.find('.agg-local-empty').exists()).toBe(false)
    // 重试前外部结果不受影响
    expect(externalPanel(wrapper)!.findAll('.agg-item')).toHaveLength(1)

    await local.find('.agg-local-retry').trigger('click')
    await flushPromises()
    local = localPanel(wrapper)!
    expect(mockedSearch).toHaveBeenCalledTimes(2)
    expect(local.find('.agg-local-state').exists()).toBe(false)
    expect(local.find('.agg-local-retry').exists()).toBe(false)
    expect(local.find('.agg-local-empty').text()).toBe('本地正文未命中')
    expect(local.findAll('.agg-local-item')).toHaveLength(0)
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('disabled：显示未启用、无重试按钮、不显示未命中、不自动重试；外部结果照常', async () => {
    mockedSearch.mockResolvedValueOnce(stateResponse(DISABLED))
    const wrapper = mountView()
    await doSearch(wrapper)

    expect(wrapper.findAll('[role="tab"]')).toHaveLength(2)
    expect(externalPanel(wrapper)!.findAll('.agg-item')).toHaveLength(1)
    expect(wrapper.find('.agg-empty').exists()).toBe(false)
    await switchTab(wrapper, '本地查询结果')

    const local = localPanel(wrapper)!
    expect(local.find('.agg-local-state-text').text()).toBe('本地正文检索未启用')
    expect(local.find('.agg-local-state').classes()).toContain('agg-local-state--disabled')
    expect(local.find('.agg-local-retry').exists()).toBe(false)
    expect(local.find('.agg-local-empty').exists()).toBe(false)
    // 标题行刷新入口仍可用（用户可手动重试），但不会自动重放请求
    expect(local.find('.agg-local-refresh').exists()).toBe(true)
    expect(mockedSearch).toHaveBeenCalledTimes(1)
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('unavailable：显示不可用、无重试按钮、不显示未命中；无覆盖率时隐藏摘要并保留范围提示', async () => {
    mockedSearch.mockResolvedValueOnce(stateResponse(UNAVAILABLE, [], null))
    const wrapper = mountView()
    await doSearch(wrapper)
    await switchTab(wrapper, '本地查询结果')

    const local = localPanel(wrapper)!
    expect(local.find('.agg-local-state-text').text()).toBe('本地正文检索不可用（本机数据库未就绪）')
    expect(local.find('.agg-local-state').classes()).toContain('agg-local-state--unavailable')
    expect(local.find('.agg-local-retry').exists()).toBe(false)
    expect(local.find('.agg-local-empty').exists()).toBe(false)
    expect(local.find('.agg-local-coverage').exists()).toBe(false)
    expect(local.find('.agg-local-scope').text()).toContain('未回填的历史文件不会出现在结果中')
    // 本机数据库未就绪时外部结果照常
    expect(externalPanel(wrapper)!.findAll('.agg-item')).toHaveLength(1)
    expect(wrapper.find('.agg-empty').exists()).toBe(false)
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('旧后端无 local_pdf_state：无 local_pdf_hits 仅外部主标签；有 local_pdf_hits 时保持既有空态', async () => {
    // (a) 旧后端：两个字段都没有 → 只渲染外部主标签，不出现本地状态/本地空态
    mockedSearch.mockResolvedValueOnce({ ...BASE })
    const legacy = mountView()
    await doSearch(legacy)
    expect(legacy.findAll('[role="tab"]')).toHaveLength(1)
    expect(legacy.find('.agg-local-hits').exists()).toBe(false)
    expect(legacy.find('.agg-local-state').exists()).toBe(false)
    expect(legacy.find('.agg-local-empty').exists()).toBe(false)
    expect(legacy.findAll('.agg-item')).toHaveLength(1)

    // (b) 上一版新后端：有 local_pdf_hits 但无 local_pdf_state → 现有空态兼容（0 命中显示「本地正文未命中」）
    mockedSearch.mockResolvedValueOnce(stateResponse(undefined, []))
    const previous = mountView()
    await doSearch(previous)
    await switchTab(previous, '本地查询结果')
    const local = localPanel(previous)!
    expect(local.find('.agg-local-state').exists()).toBe(false)
    expect(local.find('.agg-local-retry').exists()).toBe(false)
    expect(local.find('.agg-local-empty').text()).toBe('本地正文未命中')
    expect(local.findAll('.agg-local-item')).toHaveLength(0)
    expect(externalPanel(previous)!.findAll('.agg-item')).toHaveLength(1)
  })

  it('外部结果不受本地非 ok 状态影响：条目/站点失败/partial 提示照常，本地仅在自己的标签内报错', async () => {
    mockedSearch.mockResolvedValueOnce(
      stateResponse(TIMEOUT, [], COVERAGE, {
        reason: 'partial_sites_failed',
        sites: [
          { site: 'std_gov', ok: true, elapsed_ms: 50, count: 1, error: '' },
          { site: 'dbba', ok: false, elapsed_ms: 8000, count: 0, error: 'timeout', error_kind: 'timeout' },
        ],
        stats: {
          sites_total: 2,
          sites_ok: 1,
          sites_failed: 1,
          items: 1,
          sites_detail: [
            { site: 'std_gov', ok: true, elapsed_ms: 50, count: 1, error_kind: '', error: '' },
            { site: 'dbba', ok: false, elapsed_ms: 8000, count: 0, error_kind: 'timeout', error: 'timeout' },
          ],
        },
      }),
    )
    const wrapper = mountView()
    await doSearch(wrapper)

    const external = externalPanel(wrapper)!
    expect(external.findAll('.agg-item')).toHaveLength(1)
    expect(external.find('.agg-sites-failed').text()).toContain('1 个站点暂不可用')
    expect(external.find('.agg-partial-warning').text()).toContain('部分站点失败，结果可能不完整')
    expect(wrapper.find('.agg-empty').exists()).toBe(false)

    await switchTab(wrapper, '本地查询结果')
    expect(localPanel(wrapper)!.find('.agg-local-state-text').text()).toContain('超时')
    expect(localPanel(wrapper)!.find('.agg-local-empty').exists()).toBe(false)
    // 切回外部：外部条目/站点状态仍在
    await switchTab(wrapper, '外部查询结果')
    expect(externalPanel(wrapper)!.findAll('.agg-item')).toHaveLength(1)
    expect(externalPanel(wrapper)!.find('.agg-sites-failed').exists()).toBe(true)
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('三语 en：本地状态/重试与主标签文案来自 locales，不出现裸 key', async () => {
    mockedSearch.mockResolvedValueOnce(stateResponse(TIMEOUT))
    const wrapper = mountView('en')
    await doSearch(wrapper)

    const tabs = wrapper.findAll('[role="tab"]').map(node => node.text())
    expect(tabs[0]).toContain('External results')
    expect(tabs[1]).toContain('Local results')
    await switchTab(wrapper, 'Local results')
    const local = localPanel(wrapper)!
    expect(local.find('.agg-local-state-text').text()).toBe(
      'Local full-text search timed out; narrow the query or try again later',
    )
    expect(local.find('.agg-local-retry').text()).toContain('Retry local search')
    expect(local.find('.agg-local-empty').exists()).toBe(false)
    expect(wrapper.html()).not.toContain('aggregate_search.')
  })
})
