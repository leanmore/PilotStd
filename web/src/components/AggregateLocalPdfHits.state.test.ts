// AggregateLocalPdfHits.state.test.ts — 本地检索状态展示与重试（P3-07/P2-08）
//
// 后端契约：`stats.local_pdf_state = { status: ok|disabled|unavailable|timeout|error, error }`；
// 非 ok 时 `local_pdf_hits` 仍为 []。覆盖：
//   1. 旧后端无 state / state=ok：保持既有命中/「本地正文未命中」空态；
//   2. disabled：显示「本地正文检索未启用」，不给重试按钮，不显示「本地正文未命中」；
//   3. unavailable：显示「本地正文检索不可用（本机数据库未就绪）」，不给重试按钮，不显示未命中；
//   4. timeout / error（含 settings_invalid）：明确错误 + 「重试本地检索」，不显示未命中；
//   5. 未知非 ok 状态：按错误态兜底（给重试），不误显示为未命中；
//   6. 重试走既有 refresh emit；refreshing 时重试/刷新按钮 loading+inert，不重复 emit；
//   7. 三语：en / zh-TW 状态与重试文案来自 locales，不出现裸 key。
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import PrimeVue from 'primevue/config'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import AggregateLocalPdfHits from './AggregateLocalPdfHits.vue'
import type { LocalPdfCoverage, LocalPdfHit, LocalPdfState } from '@/types/api'

const HIT: LocalPdfHit = {
  lineage_id: 'lin/state-1',
  standard_number: 'GB/T 1.1-2020',
  standard_name: '标准化工作导则 第1部分',
  status: '现行',
  page_no: 3,
  snippet: '本地正文片段',
  file_name: 'GBT 1.1-2020.pdf',
}

const COVERAGE: LocalPdfCoverage = {
  total_active_pdfs: 10,
  indexed_active_pdfs: 3,
  unindexed_active_pdfs: 7,
  indexed_pages: 42,
  indexed_chars: 12345,
  jobs: { pending: 1, processing: 2, completed: 5, partial: 1, skipped: 1, failed: 1 },
}

type Locale = 'zh-CN' | 'zh-TW' | 'en'

function mountHits(
  locale: Locale = 'zh-CN',
  extra: {
    hits?: LocalPdfHit[]
    state?: LocalPdfState | null
    refreshing?: boolean
    coverage?: LocalPdfCoverage | null
  } = {},
) {
  const i18n = createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
  return mount(AggregateLocalPdfHits, {
    props: { hits: [], coverage: COVERAGE, ...extra },
    global: { plugins: [PrimeVue, i18n] },
  })
}

const TIMEOUT: LocalPdfState = { status: 'timeout', error: 'local_search_timeout' }
const FAILED: LocalPdfState = { status: 'error', error: 'local_search_failed' }
const SETTINGS_INVALID: LocalPdfState = { status: 'error', error: 'local_search_settings_invalid' }
const DISABLED: LocalPdfState = { status: 'disabled', error: '' }
const UNAVAILABLE: LocalPdfState = { status: 'unavailable', error: '' }

describe('AggregateLocalPdfHits 本地检索状态（P3-07/P2-08）', () => {
  it('旧后端无 state / state=null / state=ok：保持既有命中与「本地正文未命中」空态', () => {
    for (const state of [undefined, null, { status: 'ok', error: '' }]) {
      const empty = mountHits('zh-CN', { state })
      expect(empty.find('.agg-local-state').exists()).toBe(false)
      expect(empty.find('.agg-local-empty').text()).toBe('本地正文未命中')
      expect(empty.find('.agg-local-retry').exists()).toBe(false)
    }
    // ok + 命中：正常渲染命中，无状态提示/无未命中
    const ok = mountHits('zh-CN', { state: { status: 'ok', error: '' }, hits: [HIT] })
    expect(ok.find('.agg-local-state').exists()).toBe(false)
    expect(ok.find('.agg-local-empty').exists()).toBe(false)
    expect(ok.findAll('.agg-local-item')).toHaveLength(1)
    expect(ok.find('.agg-local-status').text()).toBe('现行')
  })

  it('timeout：显示超时错误 + 重试按钮，不显示「本地正文未命中」；覆盖率/范围提示保留', () => {
    const wrapper = mountHits('zh-CN', { state: TIMEOUT, coverage: COVERAGE })
    const state = wrapper.find('.agg-local-state')
    expect(state.exists()).toBe(true)
    expect(state.classes()).toContain('agg-local-state--timeout')
    expect(state.attributes('data-state')).toBe('timeout')
    expect(state.attributes('data-error')).toBe('local_search_timeout')
    expect(state.find('.agg-local-state-text').text()).toBe('本地正文检索超时，请缩小检索范围或稍后重试')
    const retry = wrapper.find('.agg-local-retry')
    expect(retry.exists()).toBe(true)
    expect(retry.text()).toContain('重试本地检索')
    // 非 ok 状态不能被误报为「本地正文未命中」
    expect(wrapper.find('.agg-local-empty').exists()).toBe(false)
    expect(wrapper.findAll('.agg-local-item')).toHaveLength(0)
    // 独立信息：覆盖率摘要与静态范围提示仍显示，标题行刷新入口仍在
    expect(wrapper.find('.agg-local-scope').text()).toContain('未回填的历史文件不会出现在结果中')
    expect(wrapper.find('.agg-local-coverage').text()).toContain('已索引 3/10 份 PDF（42 页）')
    expect(wrapper.find('.agg-local-refresh').exists()).toBe(true)
  })

  it('error（local_search_failed / settings_invalid）：显示「本地正文检索失败」+ 重试，保留 error 机器码', () => {
    const failed = mountHits('zh-CN', { state: FAILED })
    expect(failed.find('.agg-local-state-text').text()).toBe('本地正文检索失败')
    expect(failed.find('.agg-local-retry').exists()).toBe(true)
    expect(failed.find('.agg-local-empty').exists()).toBe(false)
    expect(failed.find('.agg-local-state').attributes('data-error')).toBe('local_search_failed')

    const invalid = mountHits('zh-CN', { state: SETTINGS_INVALID })
    expect(invalid.find('.agg-local-state-text').text()).toBe('本地正文检索失败')
    expect(invalid.find('.agg-local-retry').exists()).toBe(true)
    expect(invalid.find('.agg-local-empty').exists()).toBe(false)
    // error 机器码只进 data 属性供排查，不作为裸英文文案展示
    expect(invalid.find('.agg-local-state').attributes('data-error')).toBe('local_search_settings_invalid')
    expect(invalid.find('.agg-local-state-text').text()).not.toContain('local_search')
  })

  it('disabled：显示「本地正文检索未启用」，不给重试按钮，不显示未命中；标题行刷新入口仍在', () => {
    const wrapper = mountHits('zh-CN', { state: DISABLED })
    const state = wrapper.find('.agg-local-state')
    expect(state.exists()).toBe(true)
    expect(state.classes()).toContain('agg-local-state--disabled')
    expect(state.find('.agg-local-state-text').text()).toBe('本地正文检索未启用')
    expect(wrapper.find('.agg-local-retry').exists()).toBe(false)
    expect(wrapper.find('.agg-local-empty').exists()).toBe(false)
    expect(wrapper.find('.agg-local-refresh').exists()).toBe(true)
    // 静态范围提示/覆盖率仍保留，避免把「未启用」误当「已覆盖但无命中」
    expect(wrapper.find('.agg-local-scope').exists()).toBe(true)
    expect(wrapper.find('.agg-local-coverage').exists()).toBe(true)
  })

  it('unavailable：显示「本地正文检索不可用（本机数据库未就绪）」，不给重试，不显示未命中', () => {
    const wrapper = mountHits('zh-CN', { state: UNAVAILABLE, coverage: null })
    const state = wrapper.find('.agg-local-state')
    expect(state.exists()).toBe(true)
    expect(state.classes()).toContain('agg-local-state--unavailable')
    expect(state.find('.agg-local-state-text').text()).toBe('本地正文检索不可用（本机数据库未就绪）')
    expect(wrapper.find('.agg-local-retry').exists()).toBe(false)
    expect(wrapper.find('.agg-local-empty').exists()).toBe(false)
    // DB 未就绪时无覆盖率数据：隐藏摘要，静态范围提示仍在
    expect(wrapper.find('.agg-local-coverage').exists()).toBe(false)
    expect(wrapper.find('.agg-local-scope').exists()).toBe(true)
  })

  it('未知非 ok 状态：按错误态兜底并给重试，不误显示「本地正文未命中」', () => {
    const wrapper = mountHits('zh-CN', { state: { status: 'future_state', error: '' } })
    expect(wrapper.find('.agg-local-state-text').text()).toBe('本地正文检索失败')
    expect(wrapper.find('.agg-local-retry').exists()).toBe(true)
    expect(wrapper.find('.agg-local-empty').exists()).toBe(false)
    expect(wrapper.find('.agg-local-state').attributes('data-state')).toBe('future_state')
  })

  it('重试走既有 refresh emit；refreshing 时重试/刷新按钮 loading+inert，不重复 emit', async () => {
    const wrapper = mountHits('zh-CN', { state: TIMEOUT })
    const retry = wrapper.find('.agg-local-retry')
    await retry.trigger('click')
    expect(wrapper.emitted('refresh')).toHaveLength(1)

    await wrapper.setProps({ refreshing: true })
    const busyRetry = wrapper.find('.agg-local-retry')
    const busyRefresh = wrapper.find('.agg-local-refresh')
    expect(busyRetry.attributes('disabled')).toBeDefined()
    expect(busyRetry.attributes('aria-busy')).toBe('true')
    expect(busyRefresh.attributes('disabled')).toBeDefined()
    await busyRetry.trigger('click')
    expect(wrapper.emitted('refresh')).toHaveLength(1)

    await wrapper.setProps({ refreshing: false })
    await wrapper.find('.agg-local-retry').trigger('click')
    expect(wrapper.emitted('refresh')).toHaveLength(2)
  })

  it('三语 en：timeout / disabled / unavailable / error 文案与重试按钮本地化，无裸 key', () => {
    const timeout = mountHits('en', { state: TIMEOUT })
    expect(timeout.find('.agg-local-state-text').text()).toBe('Local full-text search timed out; narrow the query or try again later')
    expect(timeout.find('.agg-local-retry').text()).toContain('Retry local search')
    expect(timeout.find('.agg-local-empty').exists()).toBe(false)
    expect(timeout.html()).not.toContain('aggregate_search.')

    const disabled = mountHits('en', { state: DISABLED })
    expect(disabled.find('.agg-local-state-text').text()).toBe('Local full-text search is disabled')
    expect(disabled.find('.agg-local-retry').exists()).toBe(false)
    expect(disabled.find('.agg-local-empty').exists()).toBe(false)

    const unavailable = mountHits('en', { state: UNAVAILABLE })
    expect(unavailable.find('.agg-local-state-text').text()).toBe(
      'Local full-text search is unavailable (local database not ready)',
    )

    const failed = mountHits('en', { state: FAILED })
    expect(failed.find('.agg-local-state-text').text()).toBe('Local full-text search failed')
    expect(failed.find('.agg-local-retry').text()).toContain('Retry local search')
  })

  it('三语 zh-TW：disabled / timeout / error 状态与重试文案为繁体词典', () => {
    const disabled = mountHits('zh-TW', { state: DISABLED })
    expect(disabled.find('.agg-local-state-text').text()).toBe('本地正文檢索未啟用')
    expect(disabled.find('.agg-local-empty').exists()).toBe(false)

    const timeout = mountHits('zh-TW', { state: TIMEOUT })
    expect(timeout.find('.agg-local-state-text').text()).toBe('本地正文檢索逾時，請縮小檢索範圍或稍後重試')
    expect(timeout.find('.agg-local-retry').text()).toContain('重試本機檢索')
    expect(timeout.find('.agg-local-empty').exists()).toBe(false)

    const failed = mountHits('zh-TW', { state: FAILED })
    expect(failed.find('.agg-local-state-text').text()).toBe('本地正文檢索失敗')

    const unavailable = mountHits('zh-TW', { state: UNAVAILABLE })
    expect(unavailable.find('.agg-local-state-text').text()).toBe('本地正文檢索不可用（本機資料庫未就緒）')
    expect(unavailable.html()).not.toContain('aggregate_search.')
  })
})
