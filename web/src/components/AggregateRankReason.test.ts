// AggregateRankReason.test.ts — 排序理由文本（R7：机器键 → 三语文案）
//
// 契约：后端 `rank_reason` 是稳定 ASCII 机器键 `<status>[/<N>sites][/downloadable]`
//（Python 侧不写死中文，G-047）；本组件负责三语本地化 + 键盘可聚焦读取。
// 覆盖：完整语法 / 单因子 / 未知键原样回显 / 空值不渲染 / 三语 / title 排序分。
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import AggregateRankReason from './AggregateRankReason.vue'

type Locale = 'zh-CN' | 'zh-TW' | 'en'

function makeI18n(locale: Locale = 'zh-CN') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

function mountReason(reason: string, score = 0, locale: Locale = 'zh-CN') {
  return mount(AggregateRankReason, {
    props: { reason, score },
    global: { plugins: [makeI18n(locale)] },
  })
}

describe('AggregateRankReason 排序理由', () => {
  it('完整语法：状态 / 多站 / 可下载 三段均本地化', () => {
    const wrapper = mountReason('active/3sites/downloadable', 2.81)
    expect(wrapper.text()).toBe('现行 / 3 站 / 可下载')
    // 排序分仅进 title（排查「为什么这条在前面」），不进正文
    expect(wrapper.attributes('title')).toBe('排序分 2.81')
  })

  it('单因子：只有状态时不渲染分隔符', () => {
    const wrapper = mountReason('withdrawn')
    expect(wrapper.text()).toBe('已废止')
    expect(wrapper.text()).not.toContain('/')
  })

  it('两站命中：Nsites 段带计数', () => {
    expect(mountReason('upcoming/2sites').text()).toBe('即将实施 / 2 站')
  })

  it('未知因子原样回显（后端扩因子时前端不白屏）', () => {
    const wrapper = mountReason('active/brandnewfactor')
    expect(wrapper.text()).toBe('现行 / brandnewfactor')
  })

  it('空 reason（旧后端/未返回）不渲染节点', () => {
    const wrapper = mountReason('')
    expect(wrapper.find('.agg-rank-reason').exists()).toBe(false)
  })

  it('带 score=0 时不渲染 title（无排序分可提示）', () => {
    const wrapper = mountReason('active', 0)
    expect(wrapper.attributes('title')).toBeUndefined()
  })

  it('键盘可达：静态文本可聚焦且标注 role=note', () => {
    const wrapper = mountReason('active/2sites/downloadable')
    expect(wrapper.attributes('tabindex')).toBe('0')
    expect(wrapper.attributes('role')).toBe('note')
  })

  it.each([
    ['zh-TW', 'active/downloadable', '現行 / 可下載'],
    ['en', 'active/2sites/downloadable', 'Active / 2 sites / Downloadable'],
  ] as const)('%s 文案来自 locale，不出现裸 key', (locale, reason, expected) => {
    const wrapper = mountReason(reason, 2.5, locale)
    expect(wrapper.text()).toBe(expected)
    expect(wrapper.html()).not.toContain('aggregate_search.rank_reason')
  })
})
