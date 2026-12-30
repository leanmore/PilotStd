// AggregateLocalPdfHits.test.ts — 聚合搜索「本地归档 PDF 正文命中」区
//
// 覆盖验收点：
//   1. 命中渲染：标准号/名称/状态/页码/纯文本 snippet/文件名；
//   2. 打开本地 PDF：同源相对链接 + encodeURIComponent(lineage_id) + #page=N，新窗口；
//   3. 标准号为空回退 file_name；标准名仍可展示；
//   4. snippet 只做纯文本插值（不解析 HTML）；
//   5. 0 命中仍显示覆盖范围提示（覆盖已处理及已回填文件；未回填历史文件不出现）；
//   6. P2-04 状态本地化：raw 中文/英文键 → aggregate_search.status.*，未知回退 raw，空值「未知」；
//   7. P2-09 刷新：按钮常驻（含 0 命中），emit refresh；refreshing 时禁用并显示加载态；
//   8. P2-05 覆盖率/B 作业摘要：有 coverage 时显示三语摘要，无 coverage/null 保持静态提示；
//   9. 三语文案来自 locales，不出现裸 key。
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import PrimeVue from 'primevue/config'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import AggregateLocalPdfHits from './AggregateLocalPdfHits.vue'
import type { LocalPdfCoverage, LocalPdfHit } from '@/types/api'

const HIT: LocalPdfHit = {
  lineage_id: 'lin/2026 #1?x=2',
  standard_number: 'GB/T 1.1-2020',
  standard_name: '标准化工作导则 第1部分',
  status: '现行',
  page_no: 3,
  snippet: '本文件规定了标准化工作的导则与起草规则。',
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
  hits: LocalPdfHit[] = [HIT],
  locale: Locale = 'zh-CN',
  extra: { coverage?: LocalPdfCoverage | null; refreshing?: boolean } = {},
) {
  const i18n = createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
  return mount(AggregateLocalPdfHits, {
    props: { hits, ...extra },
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
    // P3-02：标题改为「本地查询结果」
    expect(wrapper.find('.agg-local-title').text()).toBe('本地查询结果')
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

  it('standard_number 为空回退 file_name；status 为空显示「未知」；标准名仍可展示', () => {
    const wrapper = mountHits([
      { ...HIT, standard_number: '', standard_name: '某某标准', status: '', file_name: '扫描件 01.pdf', page_no: 1 },
    ])
    expect(wrapper.find('.agg-local-number').text()).toBe('扫描件 01.pdf')
    // 标题已是文件名，不再重复展示文件名行
    expect(wrapper.find('.agg-local-file').exists()).toBe(false)
    expect(wrapper.find('.agg-local-name').text()).toBe('某某标准')
    // 与 Win raw_status_text 对齐：空状态显示「未知」，不再隐藏整列
    expect(wrapper.find('.agg-local-status').text()).toBe('未知')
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

  it('0 命中仍显示覆盖范围提示（含已回填口径），并说明本地未命中', () => {
    const wrapper = mountHits([])
    expect(wrapper.find('.agg-local-hits').exists()).toBe(true)
    expect(wrapper.find('.agg-local-scope').text()).toBe('本地正文检索覆盖已处理及已回填文件；未回填的历史文件不会出现在结果中')
    expect(wrapper.find('.agg-local-empty').text()).toBe('本地正文未命中')
    expect(wrapper.findAll('.agg-local-item')).toHaveLength(0)
    // 刷新入口在 0 命中时也可用（新索引可能带来新命中）
    expect(wrapper.find('.agg-local-refresh').exists()).toBe(true)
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
    expect(items[1].find('.agg-local-status').text()).toBe('未知')
    const links = wrapper.findAll('a.agg-local-open')
    expect(links[0].attributes('href')).toBe('/api/query/local-pdf/lin%2F2026%20%231%3Fx%3D2#page=3')
    expect(links[1].attributes('href')).toBe('/api/query/local-pdf/lin-2#page=12')
  })

  it('P2-04 状态本地化：raw 中文值按 aggregate_search.status.* 映射（en 全量口径）', () => {
    const raws = ['现行', '即将实施', '未生效', '废止', '已废止', '被代替', '作废', '过期', '待确认', '未知']
    const expected = ['Active', 'Upcoming', 'Upcoming', 'Withdrawn', 'Withdrawn', 'Superseded', 'Voided', 'Expired', 'Pending', 'Unknown']
    const hits = raws.map((status, index) => ({ ...HIT, lineage_id: `lin-${index}`, status }))
    const wrapper = mountHits(hits, 'en')
    expect(wrapper.findAll('.agg-local-status').map(node => node.text())).toEqual(expected)
  })

  it('P2-04 状态本地化：英文键（大小写不敏感）与未知值回退 raw；zh-TW 为繁体词典', () => {
    const enWrapper = mountHits(
      [
        { ...HIT, lineage_id: 'a', status: 'active' },
        { ...HIT, lineage_id: 'b', status: 'Active' },
        { ...HIT, lineage_id: 'c', status: 'WITHDRAWN' },
        { ...HIT, lineage_id: 'd', status: '自定义状态' },
        { ...HIT, lineage_id: 'e', status: '' },
      ],
      'en',
    )
    expect(enWrapper.findAll('.agg-local-status').map(node => node.text())).toEqual([
      'Active',
      'Active',
      'Withdrawn',
      '自定义状态',
      'Unknown',
    ])

    const twWrapper = mountHits(
      [
        { ...HIT, lineage_id: 'a', status: '现行' },
        { ...HIT, lineage_id: 'b', status: '废止' },
        { ...HIT, lineage_id: 'c', status: 'active' },
        { ...HIT, lineage_id: 'd', status: '' },
        { ...HIT, lineage_id: 'e', status: '自定义状态' },
      ],
      'zh-TW',
    )
    expect(twWrapper.findAll('.agg-local-status').map(node => node.text())).toEqual([
      '現行',
      '已廢止',
      '現行',
      '未知',
      '自定义状态',
    ])
    // 状态原文（简体）不会在繁体界面直接出现
    expect(twWrapper.find('.agg-local-status').text()).not.toBe('现行')
  })

  it('P2-09 刷新：按钮常驻并可点击 emit refresh；refreshing 时禁用且不重复 emit', async () => {
    const wrapper = mountHits([HIT])
    const button = wrapper.find('.agg-local-refresh')
    expect(button.exists()).toBe(true)
    expect(button.text()).toContain('刷新本地结果')
    expect(button.attributes('disabled')).toBeUndefined()

    await button.trigger('click')
    expect(wrapper.emitted('refresh')).toHaveLength(1)

    await wrapper.setProps({ refreshing: true })
    const busy = wrapper.find('.agg-local-refresh')
    expect(busy.attributes('disabled')).toBeDefined()
    expect(busy.attributes('aria-busy')).toBe('true')
    await busy.trigger('click')
    // 刷新中按钮 inert：不再次 emit，避免重复并发
    expect(wrapper.emitted('refresh')).toHaveLength(1)

    await wrapper.setProps({ refreshing: false })
    await wrapper.find('.agg-local-refresh').trigger('click')
    expect(wrapper.emitted('refresh')).toHaveLength(2)
  })

  it('P2-05 覆盖率/B 作业摘要：有 coverage 时三语显示（含 0 命中）', () => {
    const zh = mountHits([HIT], 'zh-CN', { coverage: COVERAGE })
    expect(zh.find('.agg-local-coverage').text()).toBe(
      '已索引 3/10 份 PDF（42 页） · B 作业：完成 5、部分 1、跳过 1、失败 1、待处理 1、处理中 2',
    )
    // 静态覆盖范围提示同时保留（P2-06 口径）
    expect(zh.find('.agg-local-scope').text()).toContain('未回填的历史文件不会出现在结果中')

    const tw = mountHits([HIT], 'zh-TW', { coverage: COVERAGE })
    expect(tw.find('.agg-local-coverage').text()).toBe(
      '已索引 3/10 份 PDF（42 頁） · B 作業：完成 5、部分 1、跳過 1、失敗 1、待處理 1、處理中 2',
    )

    const english = mountHits([HIT], 'en', { coverage: COVERAGE })
    expect(english.find('.agg-local-coverage').text()).toBe(
      'Indexed 3/10 PDFs (42 pages) · B jobs: completed 5, partial 1, skipped 1, failed 1, pending 1, processing 2',
    )

    // 0 命中时覆盖率摘要仍显示（覆盖提示不依赖命中数）；缺失的 jobs 键按 0 兜底
    const zero = mountHits([], 'zh-CN', {
      coverage: { ...COVERAGE, indexed_active_pdfs: 0, indexed_pages: 0, jobs: { completed: 0 } },
    })
    expect(zero.find('.agg-local-coverage').text()).toBe(
      '已索引 0/10 份 PDF（0 页） · B 作业：完成 0、部分 0、跳过 0、失败 0、待处理 0、处理中 0',
    )
    expect(zero.find('.agg-local-empty').exists()).toBe(true)
  })

  it('P2-05 无 coverage / coverage 为 null（旧后端或 DB 异常）：隐藏摘要，保留静态覆盖提示', () => {
    for (const extra of [{}, { coverage: null }]) {
      const wrapper = mountHits([HIT], 'zh-CN', extra)
      expect(wrapper.find('.agg-local-coverage').exists()).toBe(false)
      expect(wrapper.find('.agg-local-scope').text()).toBe('本地正文检索覆盖已处理及已回填文件；未回填的历史文件不会出现在结果中')
      expect(wrapper.findAll('.agg-local-item')).toHaveLength(1)
      expect(wrapper.html()).not.toContain('aggregate_search.')
    }
  })

  it('三语文案来自 locales：zh-TW / en 无裸 key', () => {
    const tw = mountHits([HIT], 'zh-TW', { coverage: COVERAGE })
    expect(tw.find('.agg-local-title').text()).toBe('本地查詢結果')
    expect(tw.find('.agg-local-page').text()).toBe('第 3 頁')
    expect(tw.find('.agg-local-open').text()).toContain('開啟本地 PDF')
    expect(tw.find('.agg-local-scope').text()).toContain('涵蓋已處理及已回填檔案')
    expect(tw.find('.agg-local-refresh').text()).toContain('重新整理本機結果')
    expect(tw.html()).not.toContain('aggregate_search.')

    const english = mountHits([HIT], 'en', { coverage: COVERAGE })
    expect(english.find('.agg-local-title').text()).toBe('Local results')
    expect(english.find('.agg-local-count').text()).toBe('1 hits')
    expect(english.find('.agg-local-page').text()).toBe('Page 3')
    expect(english.find('.agg-local-open').text()).toContain('Open local PDF')
    expect(english.find('.agg-local-scope').text()).toContain('unbackfilled historical files are not included')
    expect(english.find('.agg-local-status').text()).toBe('Active')
    expect(english.find('.agg-local-refresh').text()).toContain('Refresh local results')
    expect(english.html()).not.toContain('aggregate_search.')
  })

  it('覆盖范围提示在三语下均为本地化文案（P2-06 已回填口径）', () => {
    expect(mountHits([], 'zh-CN').find('.agg-local-scope').text()).toBe(
      '本地正文检索覆盖已处理及已回填文件；未回填的历史文件不会出现在结果中',
    )
    expect(mountHits([], 'zh-TW').find('.agg-local-scope').text()).toBe(
      '本地正文檢索涵蓋已處理及已回填檔案；未回填的歷史檔案不會出現在結果中',
    )
    expect(mountHits([], 'en').find('.agg-local-scope').text()).toBe(
      'Local full-text search covers processed and backfilled files; unbackfilled historical files are not included.',
    )
  })
})
