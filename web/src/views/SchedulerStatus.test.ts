import { describe, it, expect, vi, beforeEach } from 'vitest'
import zhCN from '@/locales/zh-CN.json'
import en from '@/locales/en.json'
import { flushPromises, mount, shallowMount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import PrimeVue from 'primevue/config'
import SchedulerStatus from './SchedulerStatus.vue'
import Card from 'primevue/card'
import Button from 'primevue/button'
import Badge from 'primevue/badge'
import { getSchedulerStatus } from '@/api/scheduler'

vi.mock('@/api/scheduler', () => ({
  getSchedulerStatus: vi.fn(),
}))
const mockedGetSchedulerStatus = vi.mocked(getSchedulerStatus)

const StubCard = {
  name: 'Card',
  template: '<div class="card-stub"><slot name="content" /></div>',
}

// 模板已改用 DS 封装 <AppTable>（模块二-B2），stub 的键与组件名必须同步成 AppTable，
// 否则 findComponent(StubDataTable) 找不到节点，断言静默失败。
const StubDataTable = {
  name: 'AppTable',
  template: '<div class="datatable-stub"><slot v-for="item in value" name="body" :data="item" /></div>',
  props: ['value', 'stripedRows', 'size', 'loading'],
}

function makeI18n(locale: 'zh-CN' | 'en') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, en } })
}

function mountComponent(locale: 'zh-CN' | 'en' = 'zh-CN') {
  return shallowMount(SchedulerStatus, {
    global: {
      plugins: [makeI18n(locale)],
      stubs: { Card: StubCard, AppCard: StubAppCard, Button, Badge, AppTable: StubDataTable, PageContainer: StubPageContainer },
    },
  })
}

// DS 模块三：模板已改用 <PageContainer>（标题内建 h2.page-title）与 <AppCard>。
// shallowMount 会把两者 stub 成空壳，导致标题/卡片内容不渲染、断言全红。
// 替身只还原「标题 + 插槽透传」的最小结构，内容仍走真实插槽。
const StubPageContainer = {
  name: 'PageContainer',
  props: ['title', 'subtitle', 'maxWidth', 'flush', 'padded'],
  template: '<div class="page-container-stub"><h2 v-if="title" class="page-title">{{ title }}</h2><slot /></div>',
}
const StubAppCard = {
  name: 'AppCard',
  props: ['elevated', 'bare'],
  template: '<div class="card-stub"><slot /><slot name="content" /><slot name="title" /><slot name="footer" /></div>',
}

describe('SchedulerStatus', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders page title 调度器状态', () => {
    mockedGetSchedulerStatus.mockResolvedValueOnce({
      data: { running: false, job_count: 0, jobs: [], timestamp: '2026-06-30T00:00:00Z' },
    })
    const wrapper = mountComponent()
    expect(wrapper.find('.page-title').text()).toBe('调度器状态')
  })

  it('shows Badge as 已停止 when scheduler is not running', async () => {
    mockedGetSchedulerStatus.mockResolvedValueOnce({
      data: { running: false, job_count: 0, jobs: [], timestamp: '2026-06-30T00:00:00Z' },
    })
    const wrapper = mountComponent()
    await nextTick()
    await nextTick()
    const badge = wrapper.findComponent(Badge)
    expect(badge.exists()).toBe(true)
    expect(badge.props('value')).toBe('已停止')
    expect(badge.props('severity')).toBe('danger')
  })

  it('shows Badge as 运行中 when scheduler is running', async () => {
    mockedGetSchedulerStatus.mockResolvedValueOnce({
      data: { running: true, job_count: 3, jobs: [], timestamp: '2026-06-30T00:00:00Z' },
    })
    const wrapper = mountComponent()
    await nextTick()
    await nextTick()
    const badge = wrapper.findComponent(Badge)
    expect(badge.props('value')).toBe('运行中')
    expect(badge.props('severity')).toBe('success')
  })

  it('renders job count from API response', async () => {
    mockedGetSchedulerStatus.mockResolvedValueOnce({
      data: { running: true, job_count: 5, jobs: [], timestamp: '2026-06-30T00:00:00Z' },
    })
    const wrapper = mountComponent()
    await nextTick()
    await nextTick()
    expect(wrapper.html()).toContain('任务数: 5')
  })

  it('passes empty jobs array to AppTable', async () => {
    mockedGetSchedulerStatus.mockResolvedValueOnce({
      data: { running: false, job_count: 0, jobs: [], timestamp: '' },
    })
    const wrapper = mountComponent()
    await nextTick()
    await nextTick()
    const dt = wrapper.findComponent(StubDataTable)
    expect(dt.props('value')).toEqual([])
  })

  it('切换语言到 en 后文案随之变化（i18n 生效）', async () => {
    const zh = mountComponent('zh-CN')
    await nextTick()
    expect(zh.find('.page-title').text()).toBe('调度器状态')

    const english = mountComponent('en')
    await nextTick()
    expect(english.find('.page-title').text()).toBe('Scheduler Status')
  })
})

/**
 * 任务列渲染（真实挂载）：主字段中文名 + 副行小字原始 id。
 *
 * 浅挂载的 AppTable 替身不渲染「默认插槽里的 Column」，无法断言行内容，
 * 故这组用例改用真实 PrimeVue 表格（与 MonitorTasksView.test.ts 同口径）。
 */
function mountReal(locale: 'zh-CN' | 'en' = 'zh-CN') {
  return mount(SchedulerStatus, {
    global: {
      plugins: [PrimeVue, makeI18n(locale)],
      // 生产环境由 main.ts 全局注册 Badge（本视图未单独 import），测试里补注册
      components: { Badge },
    },
  })
}

const JOBS = [
  { id: 'auto_scan', next_run_time: '2026-06-30T01:00:00Z', trigger: 'cron', pending: false },
  { id: 'mystery_new_job', next_run_time: null, trigger: 'interval', pending: true },
]

describe('SchedulerStatus 任务名列', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('主字段显示中文任务名，副行小字与 title 保留原始 id（未知 id 回退原 id）', async () => {
    mockedGetSchedulerStatus.mockResolvedValueOnce({
      data: { running: true, job_count: 2, jobs: JOBS, timestamp: '2026-06-30T00:00:00Z' },
    })
    const wrapper = mountReal()
    await flushPromises()

    // 列头由「任务 ID」改为「任务」，行内主字段是用户可读名
    expect(wrapper.findAll('th')[0].text()).toBe('任务')
    const labels = wrapper.findAll('.task-label')
    expect(labels.map((node) => node.text())).toEqual(['自动扫描', 'mystery_new_job'])
    expect(labels.map((node) => node.attributes('title'))).toEqual(['auto_scan', 'mystery_new_job'])
    // 副行只对已登记 id 渲染，避免未知 id 同一行重复显示两遍
    expect(wrapper.findAll('.task-id').map((node) => node.text())).toEqual(['auto_scan'])
    expect(labels[1].classes()).not.toContain('task-id')
  })

  it('切到 en 后任务名随语言切换，原始 id 不变', async () => {
    mockedGetSchedulerStatus.mockResolvedValueOnce({
      data: { running: true, job_count: 1, jobs: [JOBS[0]], timestamp: '2026-06-30T00:00:00Z' },
    })
    const wrapper = mountReal('en')
    await flushPromises()

    expect(wrapper.findAll('th')[0].text()).toBe('Task')
    expect(wrapper.find('.task-label').text()).toBe('Auto scan')
    expect(wrapper.find('.task-id').text()).toBe('auto_scan')
  })
})
