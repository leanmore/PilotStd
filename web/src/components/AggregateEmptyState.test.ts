// AggregateEmptyState.test.ts — 聚合空结果按归因展示（2026-11-30）
//
// 覆盖验收点：`not_found_any`（站点正常但未收录）与 `all_sites_failed`（站点异常）
// 必须给不同文案与建议；全失败时附各站失败原因；三语无裸 key。
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import PrimeVue from 'primevue/config'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import type { AggregateSite, AggregateSiteDetail } from '@/types/api'
import AggregateEmptyState from './AggregateEmptyState.vue'

function makeI18n(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

const OK_SITES: AggregateSite[] = [{ site: 'std_gov', ok: true, elapsed_ms: 90, count: 0, error: '' }]
const FAILED_DETAILS: AggregateSiteDetail[] = [
  { site: 'std_gov', ok: false, elapsed_ms: 8000, count: 0, error_kind: 'timeout', error: 'timeout' },
  { site: 'csres', ok: false, elapsed_ms: 120, count: 0, error_kind: 'exception', error: 'HTTPError 403' },
]

function mountEmpty(props: Record<string, unknown> = {}, locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  return mount(AggregateEmptyState, {
    props,
    global: { plugins: [PrimeVue, makeI18n(locale)] },
  })
}

describe('AggregateEmptyState 空结果归因', () => {
  it('not_found_any：站点正常但未收录 → 「未找到匹配的标准」+ 换词建议', () => {
    const wrapper = mountEmpty({ reason: 'not_found_any', sites: OK_SITES })
    expect(wrapper.find('.agg-empty').text()).toContain('未找到匹配的标准')
    expect(wrapper.find('.agg-empty').text()).toContain('换个标准号或关键词再试')
    expect(wrapper.findAll('.agg-empty-failure')).toHaveLength(0)
  })

  it('all_sites_failed：站点异常 → 不同文案 + 建议 + 各站失败原因', () => {
    const wrapper = mountEmpty({ reason: 'all_sites_failed', details: FAILED_DETAILS })
    const text = wrapper.find('.agg-empty').text()
    expect(text).toContain('站点异常，本次没有拿到结果')
    expect(text).toContain('可稍后重试')
    const failures = wrapper.findAll('.agg-empty-failure').map(node => node.text())
    expect(failures).toHaveLength(2)
    expect(failures[0]).toContain('std_gov')
    expect(failures[0]).toContain('超时')
    expect(failures[1]).toContain('csres')
    expect(failures[1]).toContain('HTTPError 403')
  })

  it('旧后端无 reason 时按「未找到」兜底（不误报为站点失败）', () => {
    const wrapper = mountEmpty({ sites: OK_SITES })
    expect(wrapper.find('.agg-empty').text()).toContain('未找到匹配的标准')
    expect(wrapper.find('.agg-empty').text()).not.toContain('站点异常')
  })

  it('三语：en 两种归因文案不同且无裸 key', () => {
    const notFound = mountEmpty({ reason: 'not_found_any', sites: OK_SITES }, 'en')
    expect(notFound.find('.agg-empty').text()).toContain('No matching standards')
    expect(notFound.html()).not.toContain('aggregate_search.')

    const allFailed = mountEmpty({ reason: 'all_sites_failed', details: FAILED_DETAILS }, 'en')
    expect(allFailed.find('.agg-empty').text()).toContain('Sites are having trouble')
    expect(allFailed.find('.agg-empty-failure').text()).toContain('Timeout')
  })

  it('zh-TW：两种归因文案', () => {
    const wrapper = mountEmpty({ reason: 'all_sites_failed', details: FAILED_DETAILS }, 'zh-TW')
    expect(wrapper.find('.agg-empty').text()).toContain('站點異常，本次沒有取得結果')
    expect(wrapper.find('.agg-empty-failure').text()).toContain('逾時')
  })
})
