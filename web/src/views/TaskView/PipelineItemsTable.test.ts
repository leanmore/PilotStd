// views/TaskView/PipelineItemsTable.test.ts — 逐条状态表（D-01/D-06 前端出口）
//
// 锁定的用户可见行为：
// - 每条标准一行：状态徽标（三语，不显示机器码）+ 失败原因（机器键翻译成可读文案）+ 耗时；
// - 成功条目的原因列显示 "-"（不渲染空白单元格）；
// - 加载态使用 AppLoading（内嵌），空列表由 AppTable 自身空态承接。
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import en from '@/locales/en.json'
import zhTW from '@/locales/zh-TW.json'
import PipelineItemsTable from './PipelineItemsTable.vue'
import type { PipelineItem } from '@/types/task'

function makeI18n(locale: 'zh-CN' | 'en' | 'zh-TW') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, en, 'zh-TW': zhTW } })
}

function item(overrides: Partial<PipelineItem> = {}): PipelineItem {
  return {
    standard_number: 'GB/T 1-2020',
    standard_name: '测试标准',
    status: 'archived',
    stage: 'archive',
    reason_code: '',
    reason: '',
    duration_ms: 0,
    stage_history: [],
    created_at: '2026-11-30T00:00:00+08:00',
    updated_at: '2026-11-30T00:00:00+08:00',
    ...overrides,
  }
}

function mountTable(items: PipelineItem[], locale: 'zh-CN' | 'en' | 'zh-TW' = 'zh-CN', loading = false) {
  return mount(PipelineItemsTable, {
    props: { items, loading },
    global: { plugins: [PrimeVue, makeI18n(locale)] },
  })
}

describe('PipelineItemsTable', () => {
  it('逐条渲染标准号/名称/状态徽标/耗时', () => {
    const wrapper = mountTable([item({ duration_ms: 1500 })])
    const text = wrapper.text()
    expect(text).toContain('GB/T 1-2020')
    expect(text).toContain('测试标准')
    expect(text).toContain('已归档')
    expect(text).toContain('1500 毫秒')
    expect(text).not.toContain('archived')
  })

  it('失败条目展示可读原因（机器键翻译），并保留原始原因', () => {
    const wrapper = mountTable([
      item({
        standard_number: 'GB/T 2-2020',
        status: 'failed',
        reason_code: 'permission',
        reason: '[Errno 13] Permission denied',
      }),
    ])
    const text = wrapper.text()
    expect(text).toContain('失败')
    expect(text).toContain('权限不足')
    expect(text).toContain('Permission denied')
    expect(text).not.toContain('permission')
  })

  it('成功条目的原因列显示 "-"（无空白单元格）', () => {
    const wrapper = mountTable([item()])
    expect(wrapper.find('.reason-empty').exists()).toBe(true)
    expect(wrapper.find('.reason-empty').text()).toBe('-')
  })

  it('英文环境状态与原因均为英文（三语）', () => {
    const wrapper = mountTable(
      [item({ status: 'failed', reason_code: 'timeout', reason: 'timed out' })],
      'en',
    )
    const text = wrapper.text()
    expect(text).toContain('Failed')
    expect(text).toContain('Processing timed out')
  })

  it('加载中渲染 AppLoading 而不是空表', () => {
    const wrapper = mountTable([], 'zh-CN', true)
    expect(wrapper.find('.app-loading').exists()).toBe(true)
  })
})
