// views/TaskView.test.ts — 归档 items 构造字段补传回归测试
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { shallowMount, flushPromises } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import en from '@/locales/en.json'
import TaskView from './TaskView.vue'
import { resolveActiveRun, restoreResultsFromStepResults } from '@/utils/taskRestore'

const mockPostScan = vi.fn()
const mockPostQuery = vi.fn()
const mockPostDownload = vi.fn()
const mockPostNormalize = vi.fn()
const mockPostArchive = vi.fn()
const mockGetSettings = vi.fn()
const mockStopPipelineRun = vi.fn()
const mockResumePipelineRun = vi.fn()

vi.mock('@/api', () => ({
  postScan: (...args: any[]) => mockPostScan(...args),
  postQuery: (...args: any[]) => mockPostQuery(...args),
  postDownload: (...args: any[]) => mockPostDownload(...args),
  postNormalize: (...args: any[]) => mockPostNormalize(...args),
  postArchive: (...args: any[]) => mockPostArchive(...args),
  getSettings: (...args: any[]) => mockGetSettings(...args),
}))

vi.mock('@/api/tasks', () => ({
  getPipelineRun: vi.fn(),
  // 0.242：TaskView 内嵌 <PipelineBatchSummary> 会读取逐条状态（终态时）；单测里给空结果
  getPipelineItems: vi.fn(async () => ({
    run_id: 'run-1',
    total: 0,
    run_total: 0,
    limit: 200,
    offset: 0,
    by_status: {},
    items: [],
  })),
  stopPipelineRun: (...args: any[]) => mockStopPipelineRun(...args),
  resumePipelineRun: (...args: any[]) => mockResumePipelineRun(...args),
}))

vi.mock('@/composables/useUserPreferences', () => ({
  useUserPreferences: () => ({ taskPath: ref('/inbox') }),
}))

vi.mock('@/lib/storage', () => ({
  getItem: vi.fn(() => null),
  setItem: vi.fn(),
  removeItem: vi.fn(),
}))

vi.mock('@/utils/taskRestore', () => ({
  restoreResultsFromStepResults: vi.fn(() => ({})),
  resolveActiveRun: vi.fn(() => null),
  resumeStartFrom: vi.fn(() => 2),
}))

function makeI18n(locale: 'zh-CN' | 'en' = 'zh-CN') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, en } })
}

function mountTaskViewWithI18n(locale: 'zh-CN' | 'en' = 'zh-CN') {
  const i18n = makeI18n(locale)
  const wrapper = shallowMount(TaskView, {
    global: {
      plugins: [i18n],
      stubs: {
        Button: { name: 'Button', template: '<button class="p-button" @click="$emit(\'click\')"><slot /></button>', props: ['icon', 'label', 'size', 'severity', 'loading', 'text', 'disabled'] },
        AppButton: { name: 'Button', template: '<button class="p-button" @click="$emit(\'click\')"><slot /></button>', props: ['icon', 'label', 'size', 'severity', 'loading', 'text', 'disabled', 'type', 'outlined', 'rounded', 'badge'] },
        Tag: { name: 'Tag', template: '<span><slot /></span>', props: ['value', 'severity'] },
        ProgressBar: { name: 'ProgressBar', template: '<div />', props: ['value'] },
        DataView: { name: 'DataView', template: '<div />' },
        Paginator: { name: 'Paginator', template: '<div />', props: ['rows', 'totalRecords', 'first'] },
        LogBar: { name: 'LogBar', template: '<div />' },
      },
    },
  })
  return { wrapper, i18n }
}

function mountTaskView(locale: 'zh-CN' | 'en' = 'zh-CN') {
  return mountTaskViewWithI18n(locale).wrapper
}

describe('TaskView 归档 items 构造', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockGetSettings.mockResolvedValue({ storage: { scan_paths: ['/inbox'] } })
    mockPostScan.mockResolvedValue({
      run_id: 'run-1',
      total: 1,
      pdf_count: 1,
      word_count: 0,
      dup_skipped: 0,
      skipped_dirs: 0,
      files: [{
        name: 'GB 150-2011.pdf',
        full_path: '/inbox/GB 150-2011.pdf',
        size: 0,
        status: 'parsed',
        standard_number: 'GB 150-2011',
        logical_code: 'GB',
        number: 150,
        year: 2011,
        num_prefix: '',
        num_suffix: '',
        ext: '.pdf',
        language: '',
        std_name: '压力容器',
      }],
    })
    mockPostQuery.mockResolvedValue({ stats: { found: 1, downloadable: 0 }, results: [] })
    mockPostDownload.mockResolvedValue({ stats: { success: 0, skipped: 0 } })
    mockPostNormalize.mockResolvedValue({ results: [{ source_path: '/inbox/GB 150-2011.pdf', new_filename: 'GB 150-2011 压力容器.pdf' }] })
    mockPostArchive.mockResolvedValue({ ok: true })
    mockStopPipelineRun.mockResolvedValue({ ok: true })
    mockResumePipelineRun.mockResolvedValue({ ok: true })
  })

  it('归档 items 包含 logical_code 字段且值正确', async () => {
    const wrapper = mountTaskView()
    await flushPromises()

    // 触发「开始任务」按钮的 click 事件
    wrapper.findComponent({ name: 'Button' }).vm.$emit('click')
    for (let i = 0; i < 10; i++) {
      await flushPromises()
    }

    expect(mockPostArchive).toHaveBeenCalledTimes(1)
    const items = mockPostArchive.mock.calls[0][0]
    expect(items.length).toBe(1)
    expect(items[0].logical_code).toBe('GB')
    expect(items[0].num_prefix).toBe('')
  })

  it('下载成功的文件也进入归档 items', async () => {
    mockPostQuery.mockResolvedValue({
      stats: { found: 1, downloadable: 1 },
      results: [{ standard_number: 'GB 150-2011', match_status: 'exact', is_adopted: false }],
    })
    mockPostDownload.mockResolvedValue({
      stats: { success: 1, skipped: 0 },
      results: [{
        standard_number: 'GB 150-2011',
        standard_name: '压力容器',
        status: 'success',
        saved_path: '/standards/GB 150-2011 压力容器.pdf',
      }],
    })
    const wrapper = mountTaskView()
    await flushPromises()
    wrapper.findComponent({ name: 'Button' }).vm.$emit('click')
    for (let i = 0; i < 10; i++) await flushPromises()

    const items = mockPostArchive.mock.calls[0][0]
    expect(items).toHaveLength(2)
    expect(items.map((i: any) => i.source_path)).toContain('/standards/GB 150-2011 压力容器.pdf')
  })

  it('20 个 exact 项全部进入下载，不再截断为 10', async () => {
    const results = Array.from({ length: 20 }, (_, i) => ({
      standard_number: `GB/T ${i + 1}-2020`,
      match_status: 'exact',
      is_adopted: false,
    }))
    mockPostQuery.mockResolvedValue({ stats: { found: 20, downloadable: 20 }, results })
    mockPostDownload.mockResolvedValue({
      stats: { success: 20, skipped: 0 },
      results: results.map((r, i) => ({
        standard_number: r.standard_number,
        standard_name: `标准 ${i + 1}`,
        status: 'success',
        saved_path: `/standards/${i + 1}.pdf`,
      })),
    })
    const wrapper = mountTaskView()
    await flushPromises()
    wrapper.findComponent({ name: 'Button' }).vm.$emit('click')
    for (let i = 0; i < 12; i++) await flushPromises()

    expect(mockPostDownload).toHaveBeenCalledTimes(1)
    const dlNums = mockPostDownload.mock.calls[0][0]
    expect(dlNums).toHaveLength(20)
    expect(dlNums[0]).toBe('GB/T 1-2020')
    expect(dlNums[19]).toBe('GB/T 20-2020')

    const items = mockPostArchive.mock.calls[0][0]
    expect(items).toHaveLength(21) // 1 个扫描件 + 20 个下载件
    const paths = items.map((i: any) => i.source_path)
    for (let i = 1; i <= 20; i++) expect(paths).toContain(`/standards/${i}.pdf`)
  })

  it('100 个 exact 项全部进入下载与归档（批量覆盖）', async () => {
    const results = Array.from({ length: 100 }, (_, i) => ({
      standard_number: `GB/T ${i + 1}-2020`,
      match_status: 'exact',
      is_adopted: false,
    }))
    mockPostQuery.mockResolvedValue({ stats: { found: 100, downloadable: 100 }, results })
    mockPostDownload.mockResolvedValue({
      stats: { success: 100, skipped: 0 },
      results: results.map((r, i) => ({
        standard_number: r.standard_number,
        standard_name: `标准 ${i + 1}`,
        status: 'success',
        saved_path: `/standards/${i + 1}.pdf`,
      })),
    })
    const wrapper = mountTaskView()
    await flushPromises()
    wrapper.findComponent({ name: 'Button' }).vm.$emit('click')
    for (let i = 0; i < 20; i++) await flushPromises()

    const dlNums = mockPostDownload.mock.calls[0][0]
    expect(dlNums).toHaveLength(100)
    const items = mockPostArchive.mock.calls[0][0]
    expect(items).toHaveLength(101)
    const paths = items.map((i: any) => i.source_path)
    for (let i = 1; i <= 100; i++) expect(paths).toContain(`/standards/${i}.pdf`)
  })

  it('任务页提供停止按钮', async () => {
    const wrapper = mountTaskView()
    await flushPromises()
    // 停止按钮在 DS 批次 1 起统一为 <AppButton type="danger" outlined>；
    // 该文件的 AppButton stub 名为 'Button'（沿用既有查找方式），props 含 type。
    const buttons = wrapper.findAllComponents({ name: 'Button' })
    const stop = buttons.find((b) => String(b.props('label') ?? '').includes('停止'))
    expect(stop).toBeTruthy()
    const kind = stop!.props('type') ?? stop!.props('severity')
    expect(String(kind)).toBe('danger')
  })

  it('切换语言到 en 后文案随之变化（i18n 生效）', async () => {
    const zh = mountTaskView('zh-CN')
    await flushPromises()
    expect(zh.text()).toContain('标准处理流水线')
    expect(zh.text()).toContain('规范化')

    const english = mountTaskView('en')
    await flushPromises()
    expect(english.text()).toContain('Standard processing pipeline')
    expect(english.text()).toContain('Normalize')
  })

  it('查询失败时显示错误并保存 fail 历史（P2-08 覆盖）', async () => {
    localStorage.clear()
    mockPostQuery.mockRejectedValue(new Error('query boom'))
    const wrapper = mountTaskView()
    await flushPromises()
    wrapper.findComponent({ name: 'Button' }).vm.$emit('click')
    for (let i = 0; i < 8; i++) await flushPromises()

    expect(wrapper.text()).toContain('query boom')
    const saved = JSON.parse(localStorage.getItem('pilotstd_tasks') || '[]')
    expect(saved[0]?.status).toBe('fail')
    expect(typeof saved[0]?.time).toBe('string')
    expect(saved[0]?.time).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/)
    expect(Number.isNaN(Date.parse(saved[0]?.time))).toBe(false)
  })

  it('历史详情查看与删除（P2-08 覆盖）', async () => {
    localStorage.clear()
    const record = {
      id: 'r1',
      time: '2026-11-09 21:00:00',
      path: '/inbox',
      scanCount: 1,
      queryFound: 1,
      dlSuccess: 0,
      normCount: 0,
      status: 'success',
      steps: [],
    }
    localStorage.setItem('pilotstd_tasks', JSON.stringify([record]))
    const wrapper = mountTaskView()
    await flushPromises()
    const list = wrapper.findComponent({ name: 'TaskHistoryList' })
    expect(list.exists()).toBe(true)

    list.vm.$emit('view', record)
    await flushPromises()
    expect(wrapper.text()).toContain('2026-11-09 21:00:00')

    vi.spyOn(window, 'confirm').mockReturnValue(true)
    list.vm.$emit('delete', record)
    await flushPromises()
    expect(list.props('history')).toHaveLength(0)
  })

  it('ISO 历史详情按当前语言显示，同一实例切换语言后立即重绘', async () => {
    localStorage.clear()
    const iso = new Date(2026, 10, 29, 12, 0, 0).toISOString()
    const record = {
      id: 'iso-1',
      time: iso,
      path: '/inbox',
      scanCount: 1,
      queryFound: 1,
      dlSuccess: 0,
      normCount: 0,
      status: 'success',
      steps: [],
    }
    localStorage.setItem('pilotstd_tasks', JSON.stringify([record]))
    const { wrapper, i18n } = mountTaskViewWithI18n('zh-CN')
    await flushPromises()
    const list = wrapper.findComponent({ name: 'TaskHistoryList' })
    list.vm.$emit('view', record)
    await flushPromises()
    expect(wrapper.text()).toContain(new Date(iso).toLocaleString('zh-CN'))
    expect(wrapper.text()).not.toContain(iso)

    i18n.global.locale.value = 'en'
    await nextTick()
    expect(wrapper.text()).toContain(new Date(iso).toLocaleString('en'))
    expect(wrapper.text()).not.toContain(iso)
  })

  it('中断任务恢复时显示继续按钮（P2-08 覆盖）', async () => {
    vi.mocked(resolveActiveRun).mockResolvedValue({
      runId: 'run-restored',
      run: {
        run_id: 'run-restored',
        status: 'interrupted',
        current_step: 'download',
        progress: 50,
        step_results: {},
      },
    } as any)
    vi.mocked(restoreResultsFromStepResults).mockReturnValue({
      scan: { total: 1 },
      query: { stats: { found: 1 } },
      download: null,
      normalize: null,
      archive: null,
    } as any)
    const wrapper = mountTaskView()
    await flushPromises()
    await new Promise(r => setTimeout(r, 20))
    await flushPromises()
    const labels = wrapper.findAllComponents({ name: 'Button' }).map(b => b.props('label'))
    expect(labels).toContain('继续任务')
    expect(wrapper.findComponent({ name: 'TaskHistoryList' }).exists()).toBe(true)
  })

  it('运行中点击停止会调用 stopPipelineRun（P2-08 覆盖）', async () => {
    let resolveQuery!: (value: any) => void
    mockPostQuery.mockReturnValue(new Promise((resolve) => { resolveQuery = resolve }))
    const wrapper = mountTaskView()
    await flushPromises()
    wrapper.findComponent({ name: 'Button' }).vm.$emit('click')
    await flushPromises()
    const stop = wrapper.findAllComponents({ name: 'Button' })
      .find((b) => String(b.props('label') ?? '').includes('停止'))
    expect(stop).toBeTruthy()
    await stop!.vm.$emit('click')
    await flushPromises()
    expect(mockStopPipelineRun).toHaveBeenCalled()
    resolveQuery({ stats: { found: 0, downloadable: 0 }, results: [] })
    await flushPromises()
  })

  it('中断任务点击继续会调用 resumePipelineRun（P2-08 覆盖）', async () => {
    vi.mocked(resolveActiveRun).mockResolvedValue({
      runId: 'run-restored',
      run: { run_id: 'run-restored', status: 'interrupted', current_step: 'download', progress: 50, step_results: {} },
    } as any)
    vi.mocked(restoreResultsFromStepResults).mockReturnValue({ scan: { total: 1 }, query: null, download: null, normalize: null, archive: null } as any)
    const wrapper = mountTaskView()
    await flushPromises()
    const cont = wrapper.findAllComponents({ name: 'Button' })
      .find((b) => String(b.props('label') ?? '').includes('继续'))
    expect(cont).toBeTruthy()
    await cont!.vm.$emit('click')
    await flushPromises()
    expect(mockResumePipelineRun).toHaveBeenCalledWith('run-restored')
  })

  it('历史分页事件更新分页状态（P2-08 覆盖）', async () => {
    localStorage.clear()
    const wrapper = mountTaskView()
    await flushPromises()
    const list = wrapper.findComponent({ name: 'TaskHistoryList' })
    await list.vm.$emit('page', { page: 2, rows: 20 })
    await flushPromises()
    expect(list.props('page')).toBe(2)
  })
})
