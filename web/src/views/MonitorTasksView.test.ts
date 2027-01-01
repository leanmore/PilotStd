// web/src/views/MonitorTasksView.test.ts — 任务监控只读面板
//
// 锁定的用户可见行为：
// - 首屏渲染每任务最近结果 / 连续失败 / 停滞标记（三语可切换）；
// - 展开行按需加载最近 N 次执行记录（task_id + limit 契约）；
// - 加载失败走 AppToast，不抛白屏。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import { createI18n } from 'vue-i18n'
import MonitorTasksView from './MonitorTasksView.vue'
import AppTable from '@/components/ui/AppTable.vue'
import AppLoading from '@/components/ui/AppLoading.vue'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'

const mocks = vi.hoisted(() => ({
  health: vi.fn(),
  runs: vi.fn(),
  pipelines: vi.fn(),
  toastError: vi.fn(),
}))

vi.mock('@/api/monitorTasks', () => ({
  getTaskHealth: mocks.health,
  getTaskRuns: mocks.runs,
  getPipelineRuns: mocks.pipelines,
}))
vi.mock('@/composables/useAppToast', () => ({
  useAppToast: () => ({ error: mocks.toastError, success: vi.fn(), info: vi.fn(), warn: vi.fn() }),
}))

const TASKS = [
  {
    task_id: 'auto_scan',
    registered: true,
    expected_interval_seconds: 86400,
    next_run_at: '2026-11-30T01:00:00+00:00',
    last_run_at: '2026-11-29T01:00:00+00:00',
    last_status: 'partial',
    last_error: null,
    last_success_at: '2026-11-29T01:00:00+00:00',
    last_failure_at: '2026-11-29T02:00:00+00:00',
    last_failure_reason_code: 'timeout',
    last_failure_reason_key: 'monitor_tasks.run_reason.timeout',
    last_failure_reason_detail: 'connect timeout',
    total_runs: 3,
    success_count: 2,
    partial_count: 1,
    failure_count: 0,
    skipped_count: 0,
    success_rate: 0.67,
    consecutive_failures: 0,
    avg_duration_ms: 120,
    overdue: false,
    stalled: false,
    reasons: [],
    reason_codes: [],
  },
  {
    task_id: 'auto_backup',
    registered: true,
    expected_interval_seconds: 604800,
    next_run_at: null,
    last_run_at: '2026-11-20T01:00:00+00:00',
    last_status: 'failed',
    last_error: 'backup returned false',
    last_success_at: '2026-11-01T01:00:00+00:00',
    last_failure_at: '2026-11-20T01:00:00+00:00',
    last_failure_reason_code: 'data_missing',
    last_failure_reason_key: 'monitor_tasks.run_reason.data_missing',
    last_failure_reason_detail: 'backup file missing',
    total_runs: 4,
    success_count: 1,
    partial_count: 0,
    failure_count: 3,
    skipped_count: 0,
    success_rate: 0.25,
    consecutive_failures: 3,
    avg_duration_ms: 80,
    overdue: true,
    stalled: true,
    reasons: [
      { code: 'overdue', message_key: 'monitor_tasks.reason.overdue', detail: '2026-11-01T01:00:00+00:00' },
      { code: 'consecutive_failures', message_key: 'monitor_tasks.reason.consecutive_failures', detail: 'backup file missing' },
    ],
    reason_codes: ['overdue', 'consecutive_failures'],
  },
]

const RUNS = [
  {
    id: 9,
    task_id: 'auto_scan',
    trigger: 'cron',
    started_at: '2026-11-29T01:00:00+00:00',
    finished_at: '2026-11-29T01:00:01+00:00',
    duration_ms: 120,
    status: 'error',
    result: 'failed',
    error_summary: 'boom',
    reason_code: 'timeout',
    reason_key: 'monitor_tasks.run_reason.timeout',
    summary: 'run failed: timeout',
    counts: { processed: 10, succeeded: 7, failed: 3, skipped: 0 },
  },
]

const PIPELINES = [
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
      { step: 'archive', status: 'completed', started_at: '2026-11-29T01:01:00+00:00', finished_at: '2026-11-29T01:02:00+00:00', duration_ms: 60000, counts: { moved: 3, failed: 2 }, error: null },
    ],
  },
]

function makeI18n(locale: 'zh-CN' | 'zh-TW' | 'en') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

function mountView(
  locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN',
  extra: Record<string, unknown> = {},
) {
  return mount(MonitorTasksView, {
    global: {
      plugins: [PrimeVue, makeI18n(locale)],
      stubs: extra,
    },
  })
}

describe('MonitorTasksView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    window.history.replaceState({}, '', '/monitor/tasks')
    mocks.health.mockResolvedValue({
      data: { generated_at: '2026-11-29T12:00:00Z', overdue_factor: 1.5, failure_threshold: 3, window_days: 30, tasks: TASKS },
    })
    mocks.runs.mockResolvedValue({
      data: { total: 1, limit: 5, offset: 0, items: RUNS },
    })
    mocks.pipelines.mockResolvedValue({
      data: { total: 1, limit: 10, offset: 0, items: PIPELINES },
    })
  })

  it('渲染任务列表：最近结果、连续失败与停滞标记', async () => {
    const wrapper = mountView()
    await flushPromises()

    const text = wrapper.text()
    expect(wrapper.find('.page-title').text()).toBe('运行与维护')
    // 任务列：主字段中文名（用户可读），副行小字原始 task_id（排障用）
    expect(text).toContain('自动扫描')
    expect(text).toContain('自动备份')
    expect(text).toContain('auto_scan')
    expect(text).toContain('auto_backup')
    const labels = wrapper.findAll('.task-label')
    expect(labels.map((node) => node.text())).toEqual(['自动扫描', '自动备份'])
    expect(labels.map((node) => node.attributes('title'))).toEqual(['auto_scan', 'auto_backup'])
    expect(wrapper.findAll('.task-id').map((node) => node.text())).toEqual(['auto_scan', 'auto_backup'])
    expect(text).toContain('成功')
    expect(text).toContain('失败')
    expect(text).toContain('停滞')
    expect(text).toContain('超期未成功')
    // T-03：结构化 reasons 按 message_key 三语展示，detail 进 title
    expect(text).toContain('连续失败')
    expect(text).toContain('2026/11/29')
    expect(mocks.health).toHaveBeenCalledWith({ routeTag: '/monitor/tasks' })
  })

  it('首屏同时加载链路区块：批处理终态/阶段/耗时（T-04）', async () => {
    const wrapper = mountView()
    await flushPromises()

    expect(mocks.pipelines).toHaveBeenCalledWith({ limit: 10 }, { routeTag: '/monitor/tasks' })
    const text = wrapper.text()
    expect(text).toContain('链路（最近批处理）')
    expect(text).toContain('部分成功')
    expect(text).toContain('自动管道')
    expect(text).toContain('2026/11/29')
    expect(text).toContain('scan → archive')
    expect(text).toContain('120000 ms')
  })

  it('partial 状态与批次4字段在任务展开行可见', async () => {
    const wrapper = mountView()
    await flushPromises()

    const table = wrapper.findComponent(AppTable)
    table.vm.$emit('update:expandedRows', { auto_scan: true })
    table.vm.$emit('row-expand', { data: { task_id: 'auto_scan' } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('部分成功')
    expect(text).toContain('执行超时')
    expect(text).toContain('run failed: timeout')
    expect(text).toContain('boom')
  })

  it('展开行时按 task_id 加载最近执行记录并展示错误摘要', async () => {
    const wrapper = mountView()
    await flushPromises()

    const table = wrapper.findComponent(AppTable)
    // 模拟 DataTable 的展开事件与展开状态（v-model:expandedRows 由父组件持有）
    table.vm.$emit('update:expandedRows', { auto_scan: true })
    table.vm.$emit('row-expand', { data: { task_id: 'auto_scan' } })
    await flushPromises()

    expect(mocks.runs).toHaveBeenCalledWith(
      { task_id: 'auto_scan', limit: 5 },
      { routeTag: '/monitor/tasks' },
    )
    const text = wrapper.text()
    expect(text).toContain('boom')
    expect(text).toContain('定时')
  })

  it('加载中展示 AppLoading 骨架屏', async () => {
    mocks.health.mockReturnValueOnce(new Promise(() => {}))
    const wrapper = mountView()
    await flushPromises()
    expect(wrapper.findComponent(AppLoading).exists()).toBe(true)
  })

  it('加载失败提示错误并不抛白屏', async () => {
    mocks.health.mockRejectedValueOnce(new Error('network'))
    const wrapper = mountView()
    await flushPromises()
    expect(mocks.toastError).toHaveBeenCalledWith({ key: 'monitor_tasks.load_failed' })
    expect(wrapper.find('.page-title').exists()).toBe(true)
  })

  it('切换语言到 en 后标题、状态文案与任务名随之变化', async () => {
    const english = mountView('en')
    await flushPromises()
    expect(english.find('.page-title').text()).toBe('Operations')
    expect(english.text()).toContain('Stalled')
    expect(english.text()).toContain('Healthy')
    // 任务名走 task_name.* 三语键，原始 id 保留在副行
    expect(english.text()).toContain('Auto scan')
    expect(english.text()).toContain('Auto backup')
    expect(english.text()).toContain('11/29/2026')
    expect(english.text()).toContain('auto_scan')
  })

  it('同一页内切换调度/任务队列/维护操作标签，旧入口不再独立挂载', async () => {
    const wrapper = mountView('zh-CN', {
      SchedulerStatus: {
        name: 'SchedulerStatus',
        props: {
          embedded: { type: Boolean, default: false },
          routeTag: { type: String, default: '' },
        },
        template: '<div class="scheduler-panel" />',
      },
      TaskManager: { name: 'TaskManager', template: '<div class="task-panel" />' },
      MaintenanceOpsCard: { name: 'MaintenanceOpsCard', template: '<div class="maintenance-panel" />' },
    })
    await flushPromises()
    expect(wrapper.find('.task-panel').exists()).toBe(false)
    expect(wrapper.find('.maintenance-panel').exists()).toBe(false)

    await wrapper.find('[data-testid="ops-tab-schedule"]').trigger('click')
    expect(wrapper.find('.scheduler-panel').exists()).toBe(true)
    expect(wrapper.find('.task-panel').exists()).toBe(false)
    const scheduler = wrapper.findComponent({ name: 'SchedulerStatus' })
    expect(scheduler.props('embedded')).toBe(true)
    expect(scheduler.props('routeTag')).toBe('/monitor/tasks')

    await wrapper.find('[data-testid="ops-tab-queue"]').trigger('click')
    expect(wrapper.find('.task-panel').exists()).toBe(true)
    expect(wrapper.find('.scheduler-panel').exists()).toBe(false)

    await wrapper.find('[data-testid="ops-tab-maintenance"]').trigger('click')
    expect(wrapper.find('.maintenance-panel').exists()).toBe(true)
    expect(wrapper.find('.task-panel').exists()).toBe(false)
  })

  it('旧 /scheduler 的 ?tab=schedule 查询参数直接打开调度标签', async () => {
    window.history.replaceState({}, '', '/monitor/tasks?tab=schedule')
    const wrapper = mountView('zh-CN', {
      SchedulerStatus: { name: 'SchedulerStatus', template: '<div class="scheduler-panel" />' },
    })
    await flushPromises()
    expect(wrapper.find('.scheduler-panel').exists()).toBe(true)
    expect(wrapper.find('[data-testid="ops-tab-schedule"]').attributes('aria-selected')).toBe('true')
  })
})
