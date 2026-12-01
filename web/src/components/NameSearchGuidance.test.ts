// NameSearchGuidance.test.ts — Q-07 未识别输入的名称搜索引导（0.246.0）
//
// 覆盖：只对 name_only/unrecognized 行渲染引导；可读文案来自 locales；
// 深链目标 `/aggregate?q=<原文>`（中文整体 URL 编码）；去重 + 最多 3 条。
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createRouter, createMemoryHistory } from 'vue-router'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import NameSearchGuidance from './NameSearchGuidance.vue'

const routes = [
  { path: '/', component: { template: '<div />' } },
  { path: '/aggregate', component: { template: '<div />' } },
]

const NAME = '气瓶安全技术规程'
const NAME_ENCODED = encodeURIComponent(NAME)

async function mountGuidance(
  results: Record<string, unknown>[],
  locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN',
) {
  const i18n = createI18n({
    legacy: false,
    locale,
    messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en },
  })
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push('/')
  await router.isReady()
  const wrapper = mount(NameSearchGuidance, {
    props: { results },
    global: { plugins: [i18n, router] },
  })
  return wrapper
}

const nameOnlyRow = {
  standard_number: NAME,
  standard_name: '',
  raw_input: NAME,
  result_kind: 'unrecognized',
  input_kind: 'name_only',
  match_status: '',
}

describe('NameSearchGuidance 名称搜索引导', () => {
  it('name_only 行渲染引导文案与聚合页深链（中文 URL 编码）', async () => {
    const wrapper = await mountGuidance([nameOnlyRow])

    expect(wrapper.text()).toContain('可按名称搜索')
    const link = wrapper.find('a')
    expect(link.exists()).toBe(true)
    expect(link.attributes('href')).toBe(`/aggregate?q=${NAME_ENCODED}`)
    expect(link.text()).toContain(NAME)
  })

  it('只对未识别输入渲染；命中/未收录行不出现引导', async () => {
    const wrapper = await mountGuidance([
      { standard_number: 'GB/T 1-2020', standard_name: '甲', result_kind: 'matched', input_kind: 'number', raw_input: 'GB/T 1-2020' },
      { standard_number: 'GB/T 2-2020', result_kind: 'not_found', input_kind: 'number', raw_input: 'GB/T 2-2020' },
    ])
    expect(wrapper.find('a').exists()).toBe(false)
    expect(wrapper.text()).toBe('')
  })

  it('同一条原文去重，且最多渲染 3 条深链', async () => {
    const rows = [
      nameOnlyRow,
      { ...nameOnlyRow },
      { standard_number: '压力容器规程', raw_input: '压力容器规程', result_kind: 'unrecognized', input_kind: 'name_only' },
      { standard_number: '乱码 ABC', raw_input: '乱码 ABC', result_kind: 'unrecognized', input_kind: 'unrecognized' },
      { standard_number: '其它名称', raw_input: '其它名称', result_kind: 'unrecognized', input_kind: 'name_only' },
    ]
    const wrapper = await mountGuidance(rows)
    const links = wrapper.findAll('a')
    expect(links).toHaveLength(3)
    expect(links[0].attributes('href')).toBe(`/aggregate?q=${NAME_ENCODED}`)
    expect(links[1].text()).toContain('压力容器规程')
  })

  it('raw_input 缺失时回退 standard_number 作为 q 参数', async () => {
    const wrapper = await mountGuidance([
      { standard_number: '测试名称', result_kind: 'unrecognized', input_kind: 'unrecognized' },
    ])
    expect(wrapper.find('a').attributes('href')).toBe(`/aggregate?q=${encodeURIComponent('测试名称')}`)
  })

  it('三语文案来自 locales（不出现裸 key）', async () => {
    const zh = await mountGuidance([nameOnlyRow], 'zh-CN')
    expect(zh.text()).toContain('前往聚合搜索按名称查找')
    expect(zh.html()).not.toContain('task.name_search')

    const tw = await mountGuidance([nameOnlyRow], 'zh-TW')
    expect(tw.text()).toContain('前往聚合搜尋按名稱查找')

    const english = await mountGuidance([nameOnlyRow], 'en')
    expect(english.text()).toContain('Search by name in Aggregate Search')
    expect(english.html()).not.toContain('task.name_search')
  })
})
