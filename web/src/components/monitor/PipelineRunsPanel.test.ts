// web/src/components/monitor/PipelineRunsPanel.test.ts — 链路（批处理）只读区块
//
// 锁定的用户可见行为：
// - 列出最近批处理的终态/来源/总耗时/阶段链；
// - 展开行展示每阶段状态、耗时、计数与错误（T-02 数据经 T-04 呈现）；
// - 历史批次无阶段指标时给出"不可统计"提示，而不是空白；
// - 三语可切换；刷新按钮只发事件、不自行请求（父页面统一加载）。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import { createI18n } from 'vue-i18n'
import PipelineRunsPanel from './PipelineRunsPanel.vue'
import AppTable from '@/components/ui/AppTable.vue'
import AppLoading from '@/components/ui/AppLoading.vue'
import type { PipelineRunItem } from '@/api/monitorTasks'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'

const RUNS: PipelineRunItem[] = [
  {
    run_id: 'run-1234567890',
    current_step: 'archive',
    status: 'completed',
    outcome: 'partial',
    trigger: 'auto',
    progress: 100,
    created_at: '2026-11-29T01:00:00+00:00',
    updated_at: '2026-11-29T01:02:00+00:00',
    finished_at: '2026-11-29T01:02:00+00:00',
    duration_ms: 120000,
    error_summary: null,
    stages: [
      { step: 'scan', status: 'completed', started_at: '2026-11-29T01:00:00+00:00', finished_at: '2026-11-29T01:00:05+00:00', duration_ms: 5000, counts: { total: 5 }, error: null },
      { step: 'archive', status: 'completed', started_at: '2026-11-29T01:01:00+00:00', finished_at: '2026-11-29T01:02:00+00:00', duration_ms: 60000, counts: { moved: 3, failed: 2 }, error: 'two files conflicted' },
    ],
  },
  {
    run_id: 'legacy-run-0001',
    current_step: 'scan',
    status: 'completed',
    outcome: 'unknown',
    trigger: '',
    progress: 20,
    created_at: '2026-11-01T00:00:00+00:00',
    updated_at: '2026-11-01T00:00:00+00:00',
    finished_at: null,
    duration_ms: null,
    error_summary: 'legacy',
    stages: [],
  },
]

function makeI18n(locale: 'zh-CN' | 'zh-TW' | 'en') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

function mountPanel(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN', runs: PipelineRunItem[] = RUNS) {
  return mount(PipelineRunsPanel, {
    props: { runs, loading: false },
    global: { plugins: [PrimeVue, makeI18n(locale)] },
  })
}

describe('PipelineRunsPanel', () => {
  beforeEach(() => vi.clearAllMocks())

  it('渲染批处理终态、来源、总耗时与阶段链', () => {
    const wrapper = mountPanel()
    const text = wrapper.text()
    expect(text).toContain('链路（最近批处理）')
    expect(text).toContain('run-1234')
    expect(text).toContain('部分成功')
    expect(text).toContain('自动管道')
    expect(text).toContain('scan → archive')
    expect(text).toContain('120000 ms')
  })

  it('展开行展示每阶段状态/耗时/计数/错误', async () => {
    const wrapper = mountPanel()
    const outer = wrapper.findComponent(AppTable)
    outer.vm.$emit('update:expandedRows', { 'run-1234567890': true })
    await wrapper.vm.$nextTick()

    const text = wrapper.text()
    expect(text).toContain('阶段明细（2）')
    expect(text).toContain('已完成')
    expect(text).toContain('5000 ms')
    expect(text).toContain('moved=3, failed=2')
    expect(text).toContain('two files conflicted')
  })

  it('历史批次无阶段指标时提示不可统计', async () => {
    const wrapper = mountPanel('zh-CN', [RUNS[1]])
    const outer = wrapper.findComponent(AppTable)
    outer.vm.$emit('update:expandedRows', { 'legacy-run-0001': true })
    await wrapper.vm.$nextTick()
    const text = wrapper.text()
    expect(text).toContain('未知')
    expect(text).toContain('该批次无阶段指标（历史批次不可统计）')
  })

  it('加载中展示骨架屏', () => {
    const wrapper = mount(PipelineRunsPanel, {
      props: { runs: [], loading: true },
      global: { plugins: [PrimeVue, makeI18n('zh-CN')] },
    })
    expect(wrapper.findComponent(AppLoading).exists()).toBe(true)
  })

  it('刷新按钮只发 refresh 事件', async () => {
    const wrapper = mountPanel()
    const button = wrapper.findAll('button')
    let refreshButton = button.find((node) => node.text().includes('刷新'))
    if (!refreshButton) {
      // 图标按钮无文案时退化到第一个按钮
      refreshButton = button[0]
    }
    await refreshButton?.trigger('click')
    expect(wrapper.emitted('refresh')).toBeTruthy()
  })

  it('切换到 en 后标题与终态文案随之变化', () => {
    const wrapper = mountPanel('en')
    const text = wrapper.text()
    expect(text).toContain('Chain (recent batches)')
    expect(text).toContain('Partial')
    expect(text).toContain('Auto pipeline')
  })
})
