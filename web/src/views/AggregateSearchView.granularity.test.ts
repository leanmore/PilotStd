// AggregateSearchView.granularity.test.ts — 聚合页「输入形态 / 站点状态 / 空结果归因」集成（2026-11-30）
//
// 与 AggregateSearchView.test.ts（基础功能）分文件，控制单文件规模（G-010）；
// 覆盖验收点：
//   1. 搜索框输入形态提示（标准号→精确查询 / 名称→关键词搜索 / 混合）；
//   2. 每条结果展示命中站点数（N 站命中），既有排序理由/可下载徽标不受影响；
//   3. 站点状态「N / M 站点成功」+ 失败站点摘要 + 展开逐站原因 + partial 提示；
//   4. 空结果按 reason 分「未收录」与「站点异常」两种文案。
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
import type { AggregateResponse } from '@/types/api'

vi.mock('@/composables/useAppToast', () => ({
  useAppToast: () => ({ success: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn(), removeGroup: vi.fn() }),
}))
vi.mock('@/api/queryAggregate', () => ({ getAggregateSearch: vi.fn() }))
vi.mock('@/api/downloadCapabilities', () => ({ getDownloadCapabilities: vi.fn() }))

const mockedSearch = vi.mocked(getAggregateSearch)
const mockedCapabilities = vi.mocked(getDownloadCapabilities)

const BASE: AggregateResponse = {
  enabled: true,
  query: 'GB/T 1.1-2020',
  query_kind: 'number',
  normalized_query: 'GB/T 1.1-2020',
  reason: '',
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
  stats: {
    sites_total: 2,
    sites_ok: 2,
    sites_failed: 0,
    items: 2,
    sites_detail: [
      { site: 'std_gov', ok: true, elapsed_ms: 120, count: 1, error_kind: '', error: '' },
      { site: 'dbba', ok: true, elapsed_ms: 300, count: 2, error_kind: '', error: '' },
    ],
  },
}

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

describe('AggregateSearchView 输入形态与站点颗粒度', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockedCapabilities.mockResolvedValue({ capabilities: {} })
  })

  it('输入形态提示：标准号 → 精确查询；名称 → 关键词搜索；混合 → 混合提示', async () => {
    const wrapper = mountView()
    const input = wrapper.find('input')

    await input.setValue('GB/T 1.1-2020')
    expect(wrapper.find('.agg-query-kind').text()).toContain('识别为标准号 · 精确查询')

    await input.setValue('压力容器')
    expect(wrapper.find('.agg-query-kind').text()).toContain('识别为名称/关键词 · 关键词搜索')

    await input.setValue('压力容器 GB/T 48564-2026')
    expect(wrapper.find('.agg-query-kind').text()).toContain('名称与标准号混合')

    await input.setValue('')
    expect(wrapper.find('.agg-query-kind').exists()).toBe(false)
  })

  it('输入形态提示三语：en 下为英文文案，zh-TW 下为繁体文案', async () => {
    const enWrapper = mountView('en')
    await enWrapper.find('input').setValue('GB/T 1.1-2020')
    expect(enWrapper.find('.agg-query-kind').text()).toBe('Standard number detected · Exact lookup')

    const twWrapper = mountView('zh-TW')
    await twWrapper.find('input').setValue('压力容器')
    expect(twWrapper.find('.agg-query-kind').text()).toContain('識別為名稱/關鍵詞 · 關鍵詞搜尋')
  })

  it('每条结果展示命中站点数，排序理由与置信度徽标保持', async () => {
    mockedSearch.mockResolvedValueOnce(BASE)
    const wrapper = mountView()
    await doSearch(wrapper)

    const hitSites = wrapper.findAll('.agg-hit-sites').map(node => node.text())
    expect(hitSites).toEqual(['2 站命中', '1 站命中'])
    // 既有 R7 排序理由 / 置信度不因新增命中站点数而丢失
    expect(wrapper.findAll('.agg-rank-reason')).toHaveLength(2)
    expect(wrapper.findAll('.agg-confidence')).toHaveLength(2)
  })

  it('站点状态：N / M 站点成功 + 失败站点摘要，点击展开逐站原因', async () => {
    mockedSearch.mockResolvedValueOnce({
      ...BASE,
      items: [BASE.items[0]],
      sites: [
        { site: 'std_gov', ok: true, elapsed_ms: 120, count: 1, error: '' },
        { site: 'dbba', ok: false, elapsed_ms: 8000, count: 0, error: 'timeout' },
        { site: 'csres', ok: false, elapsed_ms: 9500, count: 0, error: 'circuit open' },
      ],
      stats: {
        ...BASE.stats,
        sites_total: 3,
        sites_ok: 1,
        sites_failed: 2,
        items: 1,
        sites_detail: [
          { site: 'std_gov', ok: true, elapsed_ms: 120, count: 1, error_kind: '', error: '' },
          { site: 'dbba', ok: false, elapsed_ms: 8000, count: 0, error_kind: 'timeout', error: 'timeout' },
          { site: 'csres', ok: false, elapsed_ms: 9500, count: 0, error_kind: 'exception', error: 'circuit open' },
        ],
      },
    })
    const wrapper = mountView()
    await doSearch(wrapper)

    expect(wrapper.find('.agg-sites-status').text()).toBe('1 / 3 站点成功')
    const briefs = wrapper.findAll('.agg-site-brief').map(node => node.text())
    expect(briefs).toEqual(['dbba · 超时', 'csres · 异常'])

    await wrapper.find('.agg-sites-failed').trigger('click')
    const rows = wrapper.findAll('.agg-site-error')
    expect(rows).toHaveLength(2)
    expect(rows[0].text()).toContain('timeout')
    expect(rows[0].text()).toContain('8000 ms')
    expect(rows[1].text()).toContain('circuit open')
    // 失败站点不吞掉成功站点的结果
    expect(wrapper.findAll('.agg-item')).toHaveLength(1)
  })

  it('partial_sites_failed：有命中但部分站点失败 → 提示结果可能不完整', async () => {
    mockedSearch.mockResolvedValueOnce({
      ...BASE,
      reason: 'partial_sites_failed',
      sites: [
        { site: 'std_gov', ok: true, elapsed_ms: 120, count: 1, error: '' },
        { site: 'dbba', ok: false, elapsed_ms: 8000, count: 0, error: 'timeout' },
      ],
      stats: {
        ...BASE.stats,
        sites_total: 2,
        sites_ok: 1,
        sites_failed: 1,
        sites_detail: [
          { site: 'std_gov', ok: true, elapsed_ms: 120, count: 1, error_kind: '', error: '' },
          { site: 'dbba', ok: false, elapsed_ms: 8000, count: 0, error_kind: 'timeout', error: 'timeout' },
        ],
      },
    })
    const wrapper = mountView()
    await doSearch(wrapper)

    expect(wrapper.find('.agg-partial-warning').text()).toContain('部分站点失败，结果可能不完整')
    expect(wrapper.findAll('.agg-item')).toHaveLength(2)
  })

  it('空结果 all_sites_failed：显示站点异常文案 + 各站原因，而不是「未找到」', async () => {
    mockedSearch.mockResolvedValueOnce({
      ...BASE,
      items: [],
      reason: 'all_sites_failed',
      sites: [{ site: 'dbba', ok: false, elapsed_ms: 8000, count: 0, error: 'timeout' }],
      stats: {
        ...BASE.stats,
        sites_total: 1,
        sites_ok: 0,
        sites_failed: 1,
        items: 0,
        sites_detail: [{ site: 'dbba', ok: false, elapsed_ms: 8000, count: 0, error_kind: 'timeout', error: 'timeout' }],
      },
    })
    const wrapper = mountView()
    await doSearch(wrapper, '压力容器')

    const empty = wrapper.find('.agg-empty')
    expect(empty.text()).toContain('站点异常，本次没有拿到结果')
    expect(empty.text()).not.toContain('未找到匹配的标准')
    expect(wrapper.findAll('.agg-empty-failure')).toHaveLength(1)
    expect(wrapper.findAll('.agg-empty-failure')[0].text()).toContain('dbba')
  })

  it('空结果 not_found_any：站点正常但未收录 → 「未找到匹配的标准」', async () => {
    mockedSearch.mockResolvedValueOnce({
      ...BASE,
      items: [],
      reason: 'not_found_any',
      sites: [{ site: 'std_gov', ok: true, elapsed_ms: 90, count: 0, error: '' }],
      stats: {
        ...BASE.stats,
        sites_total: 1,
        sites_ok: 1,
        sites_failed: 0,
        items: 0,
        sites_detail: [{ site: 'std_gov', ok: true, elapsed_ms: 90, count: 0, error_kind: '', error: '' }],
      },
    })
    const wrapper = mountView()
    await doSearch(wrapper, '不存在的标准xyz')

    expect(wrapper.find('.agg-empty').text()).toContain('未找到匹配的标准')
    expect(wrapper.find('.agg-empty').text()).not.toContain('站点异常')
  })

  it('按站点分组视图同样展示命中站点数', async () => {
    mockedSearch.mockResolvedValueOnce(BASE)
    const wrapper = mountView()
    await doSearch(wrapper)

    const toGrouped = wrapper.findAll('.stub-selectbutton button').find(b => b.text() === '按站点分组')
    await toGrouped!.trigger('click')

    const hitTexts = wrapper.findAll('.agg-group-item .agg-hit-sites').map(node => node.text())
    expect(hitTexts).toEqual(['2 站命中', '2 站命中', '1 站命中'])
  })
})
