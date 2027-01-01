// web/src/views/MonitorTasksView.test.ts — 任务监控只读面板
//
// 锁定的用户可见行为：
// - 首屏渲染每任务最近结果 / 连续失败 / 停滞标记（三语可切换）；
// - 展开行按需加载最近 N 次执行记录（task_id + limit 契约）；
// - 加载失败走 AppToast，不抛白屏；
// - 当前标签由 router query 派生，响应后续 query 变化并保留其它 query/hash。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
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
  httpGet: vi.fn(),
  httpPost: vi.fn(),
  appToastError: vi.fn(),
}))

vi.mock('@/api/monitorTasks', () => ({
  getTaskHealth: mocks.health,
  getTaskRuns: mocks.runs,
  getPipelineRuns: mocks.pipelines,
}))
vi.mock('@/composables/useAppToast', () => ({
  useAppToast: () => ({ error: mocks.toastError, success: vi.fn(), info: vi.fn(), warn: vi.fn() }),
  appToast: { error: mocks.appToastError },
}))
vi.mock('@/api/http', () => ({
  getApiErrorMessage: vi.fn(() => 'mock error'),
  default: { get: mocks.httpGet, post: mocks.httpPost },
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

const CACHE_STATS = {
  total_size_mb: 12.5,
  max_size_mb: 100,
  auto_cleanup: true,
  cleanup_ratio: 0.1,
  tables: {
    standard_info_cache: { valid: 10, stale: 2 },
    standard_validity: { valid: 3 },
    announcement_record: { refresh_pending: 1, stale: 4 },
  },
}

const BACKFILL_STATUS = {
  running: false,
  run: { status: 'completed', running: false, run_id: 'run-20270101', started_at: '2027-01-01T08:00:00+08:00', finished_at: '', updated_at: '', stop_requested: false, error_code: '' },
  coverage: { total_active_pdfs: 3, indexed_active_pdfs: 2, unindexed_active_pdfs: 1, indexed_pages: 8, indexed_chars: 100, jobs: { completed: 2 } },
  state: { found: false, run_id: '', started_at: '', updated_at: '', overall: null },
  report: { found: false, generated_at: '', dry_run: false, run_id: '', selection: null, run: null, overall: null, db_counts: {} },
}

const PANEL_STUBS = {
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
  CacheMaintenance: {
    name: 'CacheMaintenance',
    props: { routeTag: { type: String, default: '' } },
    template: '<div class="cache-maintenance-panel" />',
  },
  ArchivePdfBackfillCard: { name: 'ArchivePdfBackfillCard', props: { routeTag: { type: String, default: '' } }, template: '<div class="backfill-panel" />' },
}

function makeI18n(locale: 'zh-CN' | 'zh-TW' | 'en') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

function makeRouter() {
  const empty = { render: () => null }
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/monitor/tasks', component: empty },
      // 与 router.ts 一致：旧 /scheduler 落到 ?tab=schedule
      { path: '/scheduler', redirect: { path: '/monitor/tasks', query: { tab: 'schedule' } } },
    ],
  })
}

async function mountView(
  locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN',
  extra: Record<string, unknown> = {},
  initialPath = '/monitor/tasks',
) {
  const router = makeRouter()
  await router.push(initialPath)
  await router.isReady()
  const wrapper = mount(MonitorTasksView, {
    global: {
      plugins: [PrimeVue, makeI18n(locale), router],
      stubs: extra,
    },
  })
  return { wrapper, router }
}

describe('MonitorTasksView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.health.mockResolvedValue({
      data: { generated_at: '2026-11-29T12:00:00Z', overdue_factor: 1.5, failure_threshold: 3, window_days: 30, tasks: TASKS },
    })
    mocks.runs.mockResolvedValue({
      data: { total: 1, limit: 5, offset: 0, items: RUNS },
    })
    mocks.pipelines.mockResolvedValue({
      data: { total: 1, limit: 10, offset: 0, items: PIPELINES },
    })
    mocks.httpGet.mockReset().mockImplementation((url: string) => Promise.resolve({
      data: url === '/maintenance/archive-pdf-backfill/status' ? BACKFILL_STATUS : CACHE_STATS,
    }))
    mocks.httpPost.mockReset().mockResolvedValue({ data: { ok: true, stats: CACHE_STATS } })
    mocks.appToastError.mockReset()
  })

  it('渲染任务列表：最近结果、连续失败与停滞标记', async () => {
    const { wrapper } = await mountView()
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
    const { wrapper } = await mountView()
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
    const { wrapper } = await mountView()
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
    const { wrapper } = await mountView()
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
    const { wrapper } = await mountView()
    await flushPromises()
    expect(wrapper.findComponent(AppLoading).exists()).toBe(true)
  })

  it('加载失败提示错误并不抛白屏', async () => {
    mocks.health.mockRejectedValueOnce(new Error('network'))
    const { wrapper } = await mountView()
    await flushPromises()
    expect(mocks.toastError).toHaveBeenCalledWith({ key: 'monitor_tasks.load_failed' })
    expect(wrapper.find('.page-title').exists()).toBe(true)
  })

  it('切换语言到 en 后标题、状态文案与任务名随之变化', async () => {
    const { wrapper: english } = await mountView('en')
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
    const { wrapper, router } = await mountView('zh-CN', PANEL_STUBS)
    await flushPromises()
    expect(wrapper.find('.task-panel').exists()).toBe(false)
    expect(wrapper.find('.maintenance-panel').exists()).toBe(false)
    expect(wrapper.find('.cache-maintenance-panel').exists()).toBe(false)

    await wrapper.find('[data-testid="ops-tab-schedule"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('.scheduler-panel').exists()).toBe(true)
    expect(wrapper.find('.task-panel').exists()).toBe(false)
    expect(router.currentRoute.value.query.tab).toBe('schedule')
    const scheduler = wrapper.findComponent({ name: 'SchedulerStatus' })
    expect(scheduler.props('embedded')).toBe(true)
    expect(scheduler.props('routeTag')).toBe('/monitor/tasks')

    await wrapper.find('[data-testid="ops-tab-queue"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('.task-panel').exists()).toBe(true)
    expect(wrapper.find('.scheduler-panel').exists()).toBe(false)
    expect(router.currentRoute.value.query.tab).toBe('queue')

    await wrapper.find('[data-testid="ops-tab-maintenance"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('.maintenance-panel').exists()).toBe(true)
    expect(wrapper.find('.cache-maintenance-panel').exists()).toBe(true)
    expect(wrapper.find('.backfill-panel').exists()).toBe(true)
    expect(wrapper.find('.task-panel').exists()).toBe(false)
    expect(router.currentRoute.value.query.tab).toBe('maintenance')
    expect(wrapper.findComponent({ name: 'CacheMaintenance' }).props('routeTag')).toBe('/monitor/tasks')
    expect(wrapper.findComponent({ name: 'ArchivePdfBackfillCard' }).props('routeTag')).toBe('/monitor/tasks')
  })

  it('维护操作标签并列渲染真实缓存维护区块：统计与清理按钮可见且走 /monitor/tasks routeTag', async () => {
    const { wrapper } = await mountView('zh-CN', {
      SchedulerStatus: PANEL_STUBS.SchedulerStatus,
      TaskManager: PANEL_STUBS.TaskManager,
      MaintenanceOpsCard: PANEL_STUBS.MaintenanceOpsCard,
    }, '/monitor/tasks?tab=maintenance')
    await flushPromises()

    expect(wrapper.find('[data-test="cache-maintenance-card"]').exists()).toBe(true)
    expect(wrapper.find('.maintenance-panel').exists()).toBe(true)
    expect(wrapper.find('[data-test="backfill-card"]').exists()).toBe(true)
    const text = wrapper.text()
    expect(text).toContain('缓存维护')
    expect(text).toContain('使用量')
    expect(text).toContain('12.5 / 100 MB')
    expect(text).toContain('立即清理')
    expect(text).toContain('刷新统计')
    expect(wrapper.find('[data-test="backfill-coverage"]').text()).toBe('2 / 3 篇 PDF 已索引，1 篇待回填')
    expect(mocks.httpGet).toHaveBeenCalledWith('/cache/stats', { routeTag: '/monitor/tasks' })
    expect(mocks.httpGet).toHaveBeenCalledWith('/maintenance/archive-pdf-backfill/status', {
      routeTag: '/monitor/tasks',
    })

    await wrapper.find('[data-test="cache-cleanup"]').trigger('click')
    await flushPromises()
    expect(mocks.httpPost).toHaveBeenCalledWith('/cache/cleanup')
    expect(wrapper.text()).toContain('清理完成')
  })

  it('深链 ?tab=schedule 直接打开调度标签', async () => {
    const { wrapper } = await mountView('zh-CN', PANEL_STUBS, '/monitor/tasks?tab=schedule')
    await flushPromises()
    expect(wrapper.find('.scheduler-panel').exists()).toBe(true)
    expect(wrapper.find('[data-testid="ops-tab-schedule"]').attributes('aria-selected')).toBe('true')
  })

  it('非法 tab 值回退健康视图', async () => {
    const { wrapper } = await mountView('zh-CN', PANEL_STUBS, '/monitor/tasks?tab=bogus')
    await flushPromises()
    expect(wrapper.find('[data-testid="ops-tab-health"]').attributes('aria-selected')).toBe('true')
    expect(wrapper.find('.scheduler-panel').exists()).toBe(false)
  })

  it('旧 /scheduler 书签重定向到 ?tab=schedule 并显示调度', async () => {
    const { wrapper, router } = await mountView('zh-CN', PANEL_STUBS, '/scheduler')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/monitor/tasks?tab=schedule')
    expect(wrapper.find('.scheduler-panel').exists()).toBe(true)
    expect(wrapper.find('[data-testid="ops-tab-schedule"]').attributes('aria-selected')).toBe('true')
  })

  it('后续 router query 变化即时切换标签、面板与 aria-selected', async () => {
    const { wrapper, router } = await mountView('zh-CN', PANEL_STUBS, '/monitor/tasks?tab=schedule')
    await flushPromises()
    expect(wrapper.find('.scheduler-panel').exists()).toBe(true)

    await router.replace({ query: { tab: 'queue' } })
    await flushPromises()
    expect(wrapper.find('.scheduler-panel').exists()).toBe(false)
    expect(wrapper.find('.task-panel').exists()).toBe(true)
    expect(wrapper.find('[data-testid="ops-tab-queue"]').attributes('aria-selected')).toBe('true')
    expect(wrapper.find('[data-testid="ops-tab-schedule"]').attributes('aria-selected')).toBe('false')
  })

  it('同路径回到无 tab query（侧栏链接）时切回健康视图', async () => {
    const { wrapper, router } = await mountView('zh-CN', PANEL_STUBS, '/monitor/tasks?tab=queue')
    await flushPromises()
    expect(wrapper.find('.task-panel').exists()).toBe(true)

    await router.push('/monitor/tasks')
    await flushPromises()
    expect(wrapper.find('.task-panel').exists()).toBe(false)
    expect(wrapper.find('[data-testid="ops-tab-health"]').attributes('aria-selected')).toBe('true')
    expect(router.currentRoute.value.query.tab).toBeUndefined()
  })

  it('点击标签保留其它 query 与 hash，且 path 不变', async () => {
    const { wrapper, router } = await mountView('zh-CN', PANEL_STUBS, '/monitor/tasks?tab=schedule&keep=1#section')
    await flushPromises()
    await wrapper.find('[data-testid="ops-tab-queue"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/monitor/tasks')
    expect(router.currentRoute.value.query).toMatchObject({ tab: 'queue', keep: '1' })
    expect(router.currentRoute.value.hash).toBe('#section')
  })
})
