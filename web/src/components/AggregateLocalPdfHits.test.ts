// AggregateLocalPdfHits.test.ts — 聚合搜索「本地归档 PDF 正文命中」区
//
// 覆盖验收点：
//   1. 命中渲染：标准号/名称/状态/页码/纯文本 snippet/文件名；
//   2. 打开本地 PDF：同源相对链接 + encodeURIComponent(lineage_id) + #page=N，新窗口；
//   3. 标准号为空回退 file_name；status 为空不渲染；
//   4. snippet 只做纯文本插值（不解析 HTML）；
//   5. 0 命中仍显示覆盖范围提示（历史文件未索引）；
//   6. 三语文案来自 locales，不出现裸 key。
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import PrimeVue from 'primevue/config'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import AggregateLocalPdfHits from './AggregateLocalPdfHits.vue'
import type { LocalPdfHit } from '@/types/api'

const HIT: LocalPdfHit = {
  lineage_id: 'lin/2026 #1?x=2',
  standard_number: 'GB/T 1.1-2020',
  standard_name: '标准化工作导则 第1部分',
  status: '现行',
  page_no: 3,
  snippet: '本文件规定了标准化工作的导则与起草规则。',
  file_name: 'GBT 1.1-2020.pdf',
}

type Locale = 'zh-CN' | 'zh-TW' | 'en'

function mountHits(hits: LocalPdfHit[] = [HIT], locale: Locale = 'zh-CN') {
  const i18n = createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
  return mount(AggregateLocalPdfHits, {
    props: { hits },
    global: { plugins: [PrimeVue, i18n] },
  })
}

describe('AggregateLocalPdfHits 本地正文命中区', () => {
  it('渲染命中：标准号/名称/状态/页码/snippet/文件名 + 标题与计数', () => {
    const wrapper = mountHits()
    const item = wrapper.find('.agg-local-item')
    expect(item.exists()).toBe(true)
    expect(wrapper.findAll('.agg-local-item')).toHaveLength(1)
    expect(item.find('.agg-local-number').text()).toBe('GB/T 1.1-2020')
    expect(item.find('.agg-local-name').text()).toBe('标准化工作导则 第1部分')
    expect(item.find('.agg-local-status').text()).toBe('现行')
    expect(item.find('.agg-local-page').text()).toBe('第 3 页')
    expect(item.find('.agg-local-snippet').text()).toBe('本文件规定了标准化工作的导则与起草规则。')
    expect(item.find('.agg-local-file').text()).toBe('GBT 1.1-2020.pdf')
    expect(wrapper.find('.agg-local-title').text()).toBe('本地正文命中')
    expect(wrapper.find('.agg-local-count').text()).toBe('共 1 条')
  })

  it('打开本地 PDF：同源相对链接 + lineage_id 编码 + 页码锚点 + 新窗口', () => {
    const wrapper = mountHits()
    const link = wrapper.find('a.agg-local-open')
    expect(link.exists()).toBe(true)
    expect(link.attributes('href')).toBe('/api/query/local-pdf/lin%2F2026%20%231%3Fx%3D2#page=3')
    expect(link.attributes('target')).toBe('_blank')
    expect(link.attributes('rel')).toBe('noopener')
    expect(link.text()).toContain('打开本地 PDF')
    // 不拼绝对地址/不带 API key（同源会话 cookie 自动携带）
    expect(link.attributes('href')).not.toContain('http')
    expect(link.attributes('href')).not.toContain('api_key')
  })

  it('standard_number 为空回退 file_name；status 为空不渲染；标准名仍可展示', () => {
    const wrapper = mountHits([
      { ...HIT, standard_number: '', standard_name: '某某标准', status: '', file_name: '扫描件 01.pdf', page_no: 1 },
    ])
    expect(wrapper.find('.agg-local-number').text()).toBe('扫描件 01.pdf')
    // 标题已是文件名，不再重复展示文件名行
    expect(wrapper.find('.agg-local-file').exists()).toBe(false)
    expect(wrapper.find('.agg-local-name').text()).toBe('某某标准')
    expect(wrapper.find('.agg-local-status').exists()).toBe(false)
    expect(wrapper.find('.agg-local-page').text()).toBe('第 1 页')
    expect(wrapper.find('a.agg-local-open').attributes('href')).toContain('/api/query/local-pdf/')
  })

  it('标准号与名称都为空时标题回退 file_name', () => {
    const wrapper = mountHits([{ ...HIT, standard_number: '', standard_name: '', file_name: 'only-file.pdf' }])
    expect(wrapper.find('.agg-local-number').text()).toBe('only-file.pdf')
    expect(wrapper.find('.agg-local-name').exists()).toBe(false)
    expect(wrapper.find('.agg-local-file').exists()).toBe(false)
  })

  it('snippet 为纯文本插值：不解析 HTML（防 XSS）', () => {
    const raw = '<img src=x onerror="alert(1)"> 1 < 2 & 3 > 2'
    const wrapper = mountHits([{ ...HIT, snippet: raw }])
    const snippet = wrapper.find('.agg-local-snippet')
    expect(snippet.text()).toBe(raw)
    expect(snippet.find('img').exists()).toBe(false)
    expect(wrapper.find('.agg-local-item').html()).not.toContain('<img')
  })

  it('0 命中仍显示覆盖范围提示（历史文件未索引），并说明本地未命中', () => {
    const wrapper = mountHits([])
    expect(wrapper.find('.agg-local-hits').exists()).toBe(true)
    expect(wrapper.find('.agg-local-scope').text()).toBe('本地正文检索覆盖已处理文件；历史文件未索引')
    expect(wrapper.find('.agg-local-empty').text()).toBe('本地正文未命中')
    expect(wrapper.findAll('.agg-local-item')).toHaveLength(0)
  })

  it('多条命中按后端顺序渲染，各自链接独立（不同页码/血缘）', () => {
    const hits: LocalPdfHit[] = [
      HIT,
      { ...HIT, lineage_id: 'lin-2', standard_number: '', standard_name: '', status: '', page_no: 12, file_name: 'fallback.pdf' },
    ]
    const wrapper = mountHits(hits)
    const items = wrapper.findAll('.agg-local-item')
    expect(items).toHaveLength(2)
    expect(items[0].find('.agg-local-number').text()).toBe('GB/T 1.1-2020')
    expect(items[1].find('.agg-local-number').text()).toBe('fallback.pdf')
    expect(items[1].find('.agg-local-page').text()).toBe('第 12 页')
    expect(items[1].find('.agg-local-status').exists()).toBe(false)
    const links = wrapper.findAll('a.agg-local-open')
    expect(links[0].attributes('href')).toBe('/api/query/local-pdf/lin%2F2026%20%231%3Fx%3D2#page=3')
    expect(links[1].attributes('href')).toBe('/api/query/local-pdf/lin-2#page=12')
  })

  it('三语文案来自 locales：zh-TW / en 无裸 key', () => {
    const tw = mountHits([HIT], 'zh-TW')
    expect(tw.find('.agg-local-title').text()).toBe('本地正文命中')
    expect(tw.find('.agg-local-page').text()).toBe('第 3 頁')
    expect(tw.find('.agg-local-open').text()).toContain('開啟本地 PDF')
    expect(tw.find('.agg-local-scope').text()).toContain('涵蓋已處理檔案')
    expect(tw.html()).not.toContain('aggregate_search.')

    const english = mountHits([HIT], 'en')
    expect(english.find('.agg-local-title').text()).toBe('Local PDF full-text hits')
    expect(english.find('.agg-local-count').text()).toBe('1 hits')
    expect(english.find('.agg-local-page').text()).toBe('Page 3')
    expect(english.find('.agg-local-open').text()).toContain('Open local PDF')
    expect(english.find('.agg-local-scope').text()).toContain('historical files are not indexed')
    expect(english.html()).not.toContain('aggregate_search.')
  })

  it('覆盖范围提示在三语下均为本地化文案（不是硬编码中文/英文）', () => {
    expect(mountHits([], 'zh-CN').find('.agg-local-scope').text()).toBe('本地正文检索覆盖已处理文件；历史文件未索引')
    expect(mountHits([], 'zh-TW').find('.agg-local-scope').text()).toBe('本地正文檢索涵蓋已處理檔案；歷史檔案未索引')
    expect(mountHits([], 'en').find('.agg-local-scope').text()).toBe(
      'Local full-text search covers processed files only; historical files are not indexed.',
    )
  })
})
