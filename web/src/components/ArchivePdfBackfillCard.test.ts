// ArchivePdfBackfillCard：运行与维护 → 维护操作中的历史 PDF 回填监控/控制链路与三语
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import { createI18n } from 'vue-i18n'
import ArchivePdfBackfillCard from './ArchivePdfBackfillCard.vue'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'

const mocks = vi.hoisted(() => ({
  getStatus: vi.fn(),
  dryRun: vi.fn(),
  start: vi.fn(),
  stop: vi.fn(),
  toastSuccess: vi.fn(),
  toastInfo: vi.fn(),
  toastError: vi.fn(),
}))
vi.mock('@/api/archivePdfBackfill', () => ({
  getArchivePdfBackfillStatus: mocks.getStatus,
  dryRunArchivePdfBackfill: mocks.dryRun,
  startArchivePdfBackfill: mocks.start,
  stopArchivePdfBackfill: mocks.stop,
}))
vi.mock('@/composables/useAppToast', () => ({
  appToast: { success: mocks.toastSuccess, info: mocks.toastInfo, error: mocks.toastError },
}))

const STARTED_AT = '2027-01-01T08:00:00+08:00'
const FINISHED_AT = '2027-01-01T08:05:00+08:00'
const JOB_COUNTS = { completed: 2, failed: 1 }

function overall() {
  return {
    known_candidates: 3, attempted: 2, indexed_candidates: 2, completed: 2, partial: 0, skipped: 0,
    failed: 0, in_progress: 0,
    candidate_coverage: { count: 2, known: 3, label: '2/3', ratio: 0.6667 },
    indexed_coverage: { count: 2, known: 3, label: '2/3', ratio: 0.6667 },
    pages_total: 8, pages_indexed: 8, pages_ocr: 0, pages_exempt: 0, pages_failed: 0,
    text_rows: 8, index_chars: 100, failed_pages_count: 0,
    first_started_at: STARTED_AT, last_finished_at: FINISHED_AT,
  }
}

function makeStatus(overrides: Record<string, unknown> = {}) {
  return {
    running: false,
    run: {
      status: 'completed', running: false, run_id: 'run-20270101', started_at: STARTED_AT,
      finished_at: FINISHED_AT, updated_at: FINISHED_AT, stop_requested: false, error_code: '',
    },
    coverage: {
      total_active_pdfs: 3, indexed_active_pdfs: 2, unindexed_active_pdfs: 1,
      indexed_pages: 8, indexed_chars: 100, jobs: JOB_COUNTS,
    },
    state: { found: true, run_id: 'run-20270101', started_at: STARTED_AT, updated_at: FINISHED_AT, overall: overall() },
    report: {
      found: true, generated_at: FINISHED_AT, dry_run: false, run_id: 'run-20270101', selection: null,
      run: {
        processed: 2, completed: 2, partial: 0, skipped: 0, failed: 0, interrupted: false,
        started_at: STARTED_AT, finished_at: FINISHED_AT, elapsed_s: 60,
      },
      overall: overall(), db_counts: { archive_pdf_job: 3 },
    },
    ...overrides,
  }
}

const RUNNING_STATUS = makeStatus({
  running: true,
  run: {
    status: 'running', running: true, run_id: 'run-20270101', started_at: STARTED_AT,
    finished_at: '', updated_at: STARTED_AT, stop_requested: false, error_code: '',
  },
})
const STOPPED_STATUS = makeStatus({
  running: false,
  run: {
    status: 'stopped', running: false, run_id: 'run-20270101', started_at: STARTED_AT,
    finished_at: FINISHED_AT, updated_at: FINISHED_AT, stop_requested: true, error_code: '',
  },
})
const IDLE_STATUS = makeStatus({
  running: false,
  run: {
    status: 'idle', running: false, run_id: '', started_at: '', finished_at: '', updated_at: '',
    stop_requested: false, error_code: '',
  },
})
const DRY_RUN = {
  dry_run: true,
  generated_at: FINISHED_AT,
  selection: {
    file_index_rows: 4, active_pdf_rows: 3, candidates: 2, selected: 2, resumed: 1,
    excluded: { inactive: 1, already_indexed: 2 },
  },
  coverage: null,
}

const wrappers: Array<{ unmount: () => void }> = []

function makeI18n(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

async function mountCard(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN', routeTag?: string) {
  const i18n = makeI18n(locale)
  const wrapper = mount(ArchivePdfBackfillCard, {
    props: routeTag ? { routeTag: routeTag as never } : {},
    global: { plugins: [PrimeVue, i18n] },
  })
  wrappers.push(wrapper)
  await flushPromises()
  return { wrapper, i18n }
}

const fmt = (iso: string, locale: string) => new Date(iso).toLocaleString(locale)

describe('ArchivePdfBackfillCard', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.getStatus.mockReset().mockResolvedValue(makeStatus())
    mocks.dryRun.mockReset()
    mocks.start.mockReset().mockResolvedValue({ started: true, reason: '' })
    mocks.stop.mockReset().mockResolvedValue({ stop_requested: true, running: true })
    mocks.toastSuccess.mockReset()
    mocks.toastInfo.mockReset()
    mocks.toastError.mockReset()
  })

  afterEach(() => {
    for (const wrapper of wrappers.splice(0)) wrapper.unmount()
    vi.useRealTimers()
  })

  it('挂载即加载 status（/monitor/tasks routeTag）并展示覆盖率、运行状态、断点与报告摘要', async () => {
    const { wrapper } = await mountCard()

    expect(mocks.getStatus).toHaveBeenCalledWith('/monitor/tasks')
    const text = wrapper.text()
    expect(text).toContain('历史 PDF 回填')
    expect(text).toContain('查看本地正文索引覆盖率与回填状态')
    expect(wrapper.find('[data-test="backfill-coverage"]').text()).toBe('2 / 3 篇 PDF 已索引，1 篇待回填')
    expect(wrapper.find('[data-test="backfill-coverage-detail"]').text()).toBe(
      '8 页 / 100 字符已入索引 · 已登记 B 索引作业 3 个',
    )
    expect(wrapper.find('[data-test="backfill-run-status"]').text()).toBe('已完成')
    expect(text).toContain('运行标识：run-20270101')
    expect(wrapper.find('[data-test="backfill-started-at"]').text()).toBe(fmt(STARTED_AT, 'zh-CN'))
    expect(wrapper.find('[data-test="backfill-finished-at"]').text()).toBe(fmt(FINISHED_AT, 'zh-CN'))
    expect(wrapper.find('[data-test="backfill-state-summary"]').text()).toBe(
      `run-20270101 · 已处理 2/3 · 更新于 ${fmt(FINISHED_AT, 'zh-CN')}`,
    )
    expect(wrapper.find('[data-test="backfill-report-summary"]').text()).toBe(
      `${fmt(FINISHED_AT, 'zh-CN')} · 处理 2（完成 2 / 部分 0 / 跳过 0 / 失败 0）`,
    )
    expect(wrapper.find('[data-test="backfill-dry-run"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="backfill-start"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="backfill-stop"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="backfill-confirm"]').exists()).toBe(false)
  })

  it('三语切换：标题/状态/覆盖率与日期按当前 locale 本地化', async () => {
    const { wrapper: enWrapper } = await mountCard('en')
    const enText = enWrapper.text()
    expect(enText).toContain('Historical PDF backfill')
    expect(enText).toContain('2 / 3 PDFs indexed, 1 awaiting backfill')
    expect(enText).toContain('8 pages / 100 characters indexed')
    expect(enText).toContain('3 B-channel index jobs recorded')
    expect(enWrapper.find('[data-test="backfill-run-status"]').text()).toBe('Completed')
    expect(enWrapper.find('[data-test="backfill-started-at"]').text()).toBe(fmt(STARTED_AT, 'en'))

    const { wrapper: twWrapper } = await mountCard('zh-TW')
    const twText = twWrapper.text()
    expect(twText).toContain('歷史 PDF 回填')
    expect(twText).toContain('2 / 3 篇 PDF 已索引，1 篇待回填')
    expect(twWrapper.find('[data-test="backfill-run-status"]').text()).toBe('已完成')
    expect(twWrapper.find('[data-test="backfill-started-at"]').text()).toBe(fmt(STARTED_AT, 'zh-TW'))
  })

  it('空状态：覆盖率不可用、无断点、无报告时明确占位，不伪造 0 计数', async () => {
    mocks.getStatus.mockResolvedValueOnce(makeStatus({
      coverage: null,
      state: { found: false, run_id: '', started_at: '', updated_at: '', overall: null },
      report: { found: false, generated_at: '', dry_run: false, run_id: '', selection: null, run: null, overall: null, db_counts: {} },
      run: IDLE_STATUS.run,
    }))
    const { wrapper } = await mountCard()

    expect(wrapper.find('[data-test="backfill-coverage"]').text()).toBe('覆盖率暂不可用')
    expect(wrapper.find('[data-test="backfill-coverage-detail"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="backfill-state-summary"]').text()).toBe('暂无断点状态')
    expect(wrapper.find('[data-test="backfill-report-summary"]').text()).toBe('暂无回填报告')
    expect(wrapper.find('[data-test="backfill-run-status"]').text()).toBe('空闲')
    expect(wrapper.find('[data-test="backfill-started-at"]').text()).toBe('-')
    expect(wrapper.find('[data-test="backfill-finished-at"]').exists()).toBe(false)
  })

  it('报告仅含生成时间（无 run 计数）时只展示生成时间', async () => {
    mocks.getStatus.mockResolvedValueOnce(makeStatus({
      report: {
        found: true, generated_at: FINISHED_AT, dry_run: false, run_id: '', selection: null, run: null,
        overall: null, db_counts: {},
      },
    }))
    const { wrapper } = await mountCard()
    expect(wrapper.find('[data-test="backfill-report-summary"]').text()).toBe(
      `报告已生成（${fmt(FINISHED_AT, 'zh-CN')}）`,
    )
  })

  it('检查候选：POST dry-run，汇总候选/已选/续跑/排除（排除为各原因之和）并提示成功', async () => {
    mocks.dryRun.mockResolvedValueOnce(DRY_RUN)
    const { wrapper } = await mountCard()

    await wrapper.find('[data-test="backfill-dry-run"]').trigger('click')
    await flushPromises()

    expect(mocks.dryRun).toHaveBeenCalledWith('/monitor/tasks')
    expect(mocks.toastSuccess).toHaveBeenCalledWith({ key: 'monitor_tasks.backfill.dry_run_success' })
    expect(wrapper.find('[data-test="backfill-dry-run-result"]').text()).toBe(
      '候选检查完成：候选 2 个，本次可选 2 个（续跑 1 个），排除 3 个',
    )
  })

  it('检查候选失败：按后端 code 显示三语错误并提示，不显示结果摘要', async () => {
    mocks.dryRun.mockRejectedValueOnce({
      response: { data: { detail: { code: 'dry_run_failed', message_key: 'x', detail: '/secret/path' } } },
    })
    const { wrapper } = await mountCard()

    await wrapper.find('[data-test="backfill-dry-run"]').trigger('click')
    await flushPromises()

    expect(mocks.toastError).toHaveBeenCalledWith({ key: 'monitor_tasks.backfill.error.dry_run_failed' })
    expect(wrapper.find('[data-test="backfill-error"]').text()).toBe('候选检查失败，请稍后重试')
    expect(wrapper.find('[data-test="backfill-dry-run-result"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('/secret/path')
  })

  it('开始回填必须二次确认：取消不发请求，确认后才 POST 并提示开始、刷新为运行中', async () => {
    mocks.getStatus.mockReset()
      .mockResolvedValueOnce(IDLE_STATUS)
      .mockResolvedValue(RUNNING_STATUS)
    const { wrapper } = await mountCard()

    await wrapper.find('[data-test="backfill-start"]').trigger('click')
    await flushPromises()

    expect(mocks.start).not.toHaveBeenCalled()
    expect(wrapper.find('[data-test="backfill-confirm"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="backfill-confirm-text"]').text()).toContain('默认从上次断点续跑')
    expect(wrapper.find('[data-test="backfill-confirm-text"]').text()).toContain('保留断点')

    await wrapper.find('[data-test="backfill-cancel-start"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="backfill-confirm"]').exists()).toBe(false)
    expect(mocks.start).not.toHaveBeenCalled()

    await wrapper.find('[data-test="backfill-start"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="backfill-confirm-start"]').trigger('click')
    await flushPromises()

    expect(mocks.start).toHaveBeenCalledWith('/monitor/tasks')
    expect(mocks.toastSuccess).toHaveBeenCalledWith({ key: 'monitor_tasks.backfill.started' })
    expect(wrapper.find('[data-test="backfill-confirm"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="backfill-run-status"]').text()).toBe('运行中')
    expect(wrapper.find('[data-test="backfill-stop"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="backfill-start"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="backfill-dry-run"]').attributes('disabled')).toBeDefined()
    expect(mocks.getStatus).toHaveBeenCalledTimes(2)
  })

  it('启动返回 409 already_running：提示已在运行、不重复启动并刷新状态', async () => {
    mocks.getStatus.mockReset()
      .mockResolvedValueOnce(IDLE_STATUS)
      .mockResolvedValue(RUNNING_STATUS)
    mocks.start.mockRejectedValueOnce({
      response: { data: { detail: { code: 'already_running', message_key: 'x', detail: '/secret/path' } } },
    })
    const { wrapper } = await mountCard()

    await wrapper.find('[data-test="backfill-start"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="backfill-confirm-start"]').trigger('click')
    await flushPromises()

    expect(mocks.toastError).toHaveBeenCalledWith({ key: 'monitor_tasks.backfill.error.already_running' })
    expect(wrapper.find('[data-test="backfill-error"]').text()).toBe(
      '已有回填在运行中，请等待结束或先请求停止',
    )
    expect(wrapper.find('[data-test="backfill-confirm"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('/secret/path')
    expect(mocks.getStatus).toHaveBeenCalledTimes(2)
    expect(wrapper.find('[data-test="backfill-stop"]').exists()).toBe(true)
  })

  it('请求停止：运行中显示按钮，POST stop 后提示并刷新为“正在停止”', async () => {
    mocks.getStatus.mockReset()
      .mockResolvedValueOnce(RUNNING_STATUS)
      .mockResolvedValue(makeStatus({
        running: true,
        run: { ...RUNNING_STATUS.run, stop_requested: true },
      }))
    const { wrapper } = await mountCard()

    expect(wrapper.find('[data-test="backfill-run-status"]').text()).toBe('运行中')
    expect(wrapper.find('[data-test="backfill-stop"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="backfill-stop-requested"]').exists()).toBe(false)

    await wrapper.find('[data-test="backfill-stop"]').trigger('click')
    await flushPromises()

    expect(mocks.stop).toHaveBeenCalledWith('/monitor/tasks')
    expect(mocks.toastInfo).toHaveBeenCalledWith({ key: 'monitor_tasks.backfill.stop_success' })
    expect(wrapper.find('[data-test="backfill-run-status"]').text()).toBe('正在停止')
    expect(wrapper.find('[data-test="backfill-stop-requested"]').text()).toBe('已请求停止，等待当前文件完成')
    expect(mocks.getStatus).toHaveBeenCalledTimes(2)
  })

  it('停止幂等：后端返回 stop_requested=false 时提示当前没有运行中的回填', async () => {
    mocks.getStatus.mockResolvedValue(RUNNING_STATUS)
    mocks.stop.mockResolvedValueOnce({ stop_requested: false, running: false })
    const { wrapper } = await mountCard()

    await wrapper.find('[data-test="backfill-stop"]').trigger('click')
    await flushPromises()

    expect(mocks.toastInfo).toHaveBeenCalledWith({ key: 'monitor_tasks.backfill.stop_noop' })
    expect(mocks.toastInfo).not.toHaveBeenCalledWith({ key: 'monitor_tasks.backfill.stop_success' })
  })

  it('停止失败：提示 stop_failed，保留运行中状态并允许重试', async () => {
    mocks.getStatus.mockResolvedValue(RUNNING_STATUS)
    mocks.stop.mockRejectedValueOnce({ response: { data: { detail: { code: 'stop_failed' } } } })
    const { wrapper } = await mountCard()

    await wrapper.find('[data-test="backfill-stop"]').trigger('click')
    await flushPromises()

    expect(mocks.toastError).toHaveBeenCalledWith({ key: 'monitor_tasks.backfill.error.stop_failed' })
    expect(wrapper.find('[data-test="backfill-error"]').text()).toBe('请求停止失败，请稍后重试')
    expect(wrapper.find('[data-test="backfill-run-status"]').text()).toBe('运行中')
    expect(wrapper.find('[data-test="backfill-stop"]').attributes('disabled')).toBeUndefined()
  })

  it('首屏加载失败：显示加载失败占位并 toast，不抛白屏', async () => {
    mocks.getStatus.mockRejectedValueOnce(new Error('network'))
    const { wrapper } = await mountCard()

    expect(wrapper.find('[data-test="backfill-load-failed"]').text()).toBe('加载回填状态失败')
    expect(mocks.toastError).toHaveBeenCalledWith({ key: 'monitor_tasks.backfill.error.status_failed' })
    expect(wrapper.find('[data-test="backfill-start"]').exists()).toBe(false)
  })

  it('手动刷新失败：保留旧状态、显示错误提示且可再次刷新', async () => {
    const { wrapper } = await mountCard()
    mocks.getStatus.mockRejectedValueOnce({ response: { data: { detail: { code: 'status_failed' } } } })

    await wrapper.find('[data-test="backfill-refresh"]').trigger('click')
    await flushPromises()

    expect(mocks.toastError).toHaveBeenCalledWith({ key: 'monitor_tasks.backfill.error.status_failed' })
    expect(wrapper.find('[data-test="backfill-error"]').text()).toBe('加载回填状态失败，请稍后重试')
    expect(wrapper.find('[data-test="backfill-coverage"]').text()).toBe('2 / 3 篇 PDF 已索引，1 篇待回填')
    expect(mocks.getStatus).toHaveBeenCalledTimes(2)
  })

  it('运行中每 5 秒轮询；完成后停止轮询并显示已完成与断点可续跑提示', async () => {
    vi.useFakeTimers()
    mocks.getStatus.mockReset()
      .mockResolvedValueOnce(RUNNING_STATUS)
      .mockResolvedValueOnce(STOPPED_STATUS)
      .mockResolvedValue(STOPPED_STATUS)
    const { wrapper } = await mountCard()

    expect(mocks.getStatus).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[data-test="backfill-run-status"]').text()).toBe('运行中')

    await vi.advanceTimersByTimeAsync(5000)
    await flushPromises()
    expect(mocks.getStatus).toHaveBeenCalledTimes(2)
    expect(wrapper.find('[data-test="backfill-run-status"]').text()).toBe('已停止')
    expect(wrapper.find('[data-test="backfill-resume-hint"]').text()).toContain('断点已保留，可再次开始续跑')
    expect(wrapper.find('[data-test="backfill-stop"]').exists()).toBe(false)

    await vi.advanceTimersByTimeAsync(10000)
    await flushPromises()
    expect(mocks.getStatus).toHaveBeenCalledTimes(2)
  })

  it('组件卸载清理轮询定时器：卸载后不再请求状态', async () => {
    vi.useFakeTimers()
    mocks.getStatus.mockReset().mockResolvedValue(RUNNING_STATUS)
    const { wrapper } = await mountCard()

    await vi.advanceTimersByTimeAsync(5000)
    await flushPromises()
    expect(mocks.getStatus).toHaveBeenCalledTimes(2)

    wrapper.unmount()
    wrappers.pop()
    await vi.advanceTimersByTimeAsync(15000)
    await flushPromises()
    expect(mocks.getStatus).toHaveBeenCalledTimes(2)
  })

  it('额外敏感字段（路径/items/正文）不进入页面', async () => {
    mocks.getStatus.mockResolvedValueOnce(makeStatus({
      db_path: '/secret/server/app.db',
      library_root: '/secret/library',
      state: {
        found: true, run_id: 'run-1', started_at: STARTED_AT, updated_at: FINISHED_AT, overall: overall(),
        items: { '1': { file_name: 'leak.pdf', text: 'leak text' } },
        library_root: '/secret/library',
      },
      report: {
        found: true, generated_at: FINISHED_AT, dry_run: false, run_id: 'run-1', selection: null,
        run: { processed: 1, completed: 1, partial: 0, skipped: 0, failed: 0, interrupted: false, started_at: STARTED_AT, finished_at: FINISHED_AT, elapsed_s: 1 },
        overall: overall(), db_counts: {}, items: [{ file_name: 'leak.pdf', text: 'leak text' }],
      },
    }))
    const { wrapper } = await mountCard()

    const rendered = `${wrapper.text()} ${wrapper.html()}`
    expect(rendered).not.toContain('/secret')
    expect(rendered).not.toContain('leak.pdf')
    expect(rendered).not.toContain('leak text')
  })
})
