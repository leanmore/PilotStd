// AggregateSitesStatus.test.ts — 聚合「站点状态」摘要（2026-11-30）
//
// 覆盖：N/M 站点成功、失败站点摘要（站点 id + 失败分类）、点击展开脱敏错误与耗时、
// partial_sites_failed 提示、旧后端（只有 sites[]）回退、三语文案。
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import PrimeVue from 'primevue/config'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import type { AggregateSite, AggregateSiteDetail } from '@/types/api'
import AggregateSitesStatus from './AggregateSitesStatus.vue'

function makeI18n(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

const SITES: AggregateSite[] = [
  { site: 'std_gov', ok: true, elapsed_ms: 120, count: 2, error: '' },
  { site: 'csres', ok: true, elapsed_ms: 300, count: 1, error: '' },
  { site: 'dbba', ok: false, elapsed_ms: 8000, count: 0, error: 'timeout' },
]
const DETAILS: AggregateSiteDetail[] = [
  { site: 'std_gov', ok: true, elapsed_ms: 120, count: 2, error_kind: '', error: '' },
  { site: 'csres', ok: true, elapsed_ms: 300, count: 1, error_kind: '', error: '' },
  { site: 'dbba', ok: false, elapsed_ms: 8000, count: 0, error_kind: 'timeout', error: 'timeout' },
]

function mountStatus(props: Record<string, unknown> = {}, locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  return mount(AggregateSitesStatus, {
    props: { sitesTotal: 3, sitesOk: 2, sites: SITES, details: DETAILS, ...props },
    global: { plugins: [PrimeVue, makeI18n(locale)] },
  })
}

describe('AggregateSitesStatus 站点状态摘要', () => {
  it('展示成功计数与失败站点摘要（站点 id + 失败分类）', () => {
    const wrapper = mountStatus()
    // 站点信息是外部结果内的二级信息：带「站点信息」小标签（不是主标签）
    expect(wrapper.find('.agg-sites-title').text()).toBe('站点信息')
    expect(wrapper.find('.agg-sites-status').text()).toBe('2 / 3 站点成功')
    const failed = wrapper.find('.agg-sites-failed')
    expect(failed.exists()).toBe(true)
    expect(failed.text()).toContain('1 个站点暂不可用')
    const briefs = wrapper.findAll('.agg-site-brief')
    expect(briefs).toHaveLength(1)
    expect(briefs[0].text()).toBe('dbba · 超时')
    // 展开前不渲染错误明细
    expect(wrapper.findAll('.agg-site-error')).toHaveLength(0)
  })

  it('点击失败入口展开逐站脱敏错误与耗时', async () => {
    const wrapper = mountStatus()
    await wrapper.find('.agg-sites-failed').trigger('click')
    const rows = wrapper.findAll('.agg-site-error')
    expect(rows).toHaveLength(1)
    expect(rows[0].text()).toContain('dbba')
    expect(rows[0].text()).toContain('timeout')
    expect(rows[0].text()).toContain('8000 ms')
  })

  it('partial_sites_failed 时提示「结果可能不完整」', () => {
    const wrapper = mountStatus({ reason: 'partial_sites_failed' })
    const warning = wrapper.find('.agg-partial-warning')
    expect(warning.exists()).toBe(true)
    expect(warning.text()).toContain('部分站点失败，结果可能不完整')
  })

  it('全站成功时不渲染失败入口与 partial 提示', () => {
    const sites: AggregateSite[] = [{ site: 'std_gov', ok: true, elapsed_ms: 10, count: 1, error: '' }]
    const wrapper = mountStatus({ sites, details: [], sitesOk: 1, sitesTotal: 1 })
    expect(wrapper.find('.agg-sites-failed').exists()).toBe(false)
    expect(wrapper.find('.agg-partial-warning').exists()).toBe(false)
    expect(wrapper.find('.agg-sites-status').text()).toBe('1 / 1 站点成功')
  })

  it('旧后端只有 sites[]（无 error_kind）时回退：分类按未知错误展示', async () => {
    const sites: AggregateSite[] = [{ site: 'csres', ok: false, elapsed_ms: 500, count: 0, error: 'HTTP 403' }]
    const wrapper = mountStatus({ sites, details: [], sitesOk: 0, sitesTotal: 1 })
    expect(wrapper.find('.agg-site-brief').text()).toBe('csres · 未知错误')
    await wrapper.find('.agg-sites-failed').trigger('click')
    expect(wrapper.find('.agg-site-error').text()).toContain('HTTP 403')
  })

  it('三语：en / zh-TW 文案来自 locales（无裸 key）', () => {
    const enWrapper = mountStatus({}, 'en')
    expect(enWrapper.find('.agg-sites-title').text()).toBe('Site info')
    expect(enWrapper.find('.agg-sites-status').text()).toBe('2 / 3 sites succeeded')
    expect(enWrapper.find('.agg-site-brief').text()).toBe('dbba · Timeout')
    expect(enWrapper.html()).not.toContain('aggregate_search.')

    const twWrapper = mountStatus({ reason: 'partial_sites_failed' }, 'zh-TW')
    expect(twWrapper.find('.agg-sites-title').text()).toBe('站點資訊')
    expect(twWrapper.find('.agg-sites-status').text()).toBe('2 / 3 站點成功')
    expect(twWrapper.find('.agg-site-brief').text()).toBe('dbba · 逾時')
    expect(twWrapper.find('.agg-partial-warning').text()).toContain('部分站點失敗，結果可能不完整')
  })
})
