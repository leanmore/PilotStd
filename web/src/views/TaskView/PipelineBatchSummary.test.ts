// views/TaskView/PipelineBatchSummary.test.ts — 批级 partial 提示 + 逐条明细弹窗（D-05/D-06）
//
// 锁定的用户可见行为：
// - 部分成功批次显示「N 成功 / M 失败」warning 徽标（不全失败时）；
// - 全失败批次显示 danger「本批全部失败」；
// - 无失败批次不显示提示（避免正常任务多一条噪声）；
// - 点击「查看逐条明细」打开弹窗并按状态筛选重新请求接口（只读端点契约）。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import en from '@/locales/en.json'
import zhTW from '@/locales/zh-TW.json'
import PipelineBatchSummary from './PipelineBatchSummary.vue'
import { getPipelineItems } from '@/api/tasks'

vi.mock('@/api/tasks', () => ({
  getPipelineItems: vi.fn(),
}))
const mockedGetItems = vi.mocked(getPipelineItems)

const BY_STATUS = {
  pending: 0,
  querying: 0,
  found: 0,
  not_found: 0,
  downloading: 0,
  downloaded: 0,
  normalizing: 0,
  normalized: 0,
  archiving: 0,
  archived: 2,
  failed: 1,
  skipped: 0,
}

function response(byStatus: Record<string, number>, items: any[] = []) {
  return {
    run_id: 'run-1',
    total: items.length,
    run_total: Object.values(byStatus).reduce((a, b) => a + b, 0),
    limit: 200,
    offset: 0,
    by_status: byStatus,
    items,
  }
}

const FAILED_ITEM = {
  standard_number: 'GB/T 2-2020',
  standard_name: '乙',
  status: 'failed',
  stage: 'archive',
  reason_code: 'permission',
  reason: '权限不足',
  duration_ms: 12,
  stage_history: [],
  created_at: '',
  updated_at: '',
}

function makeI18n(locale: 'zh-CN' | 'en' | 'zh-TW') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, en, 'zh-TW': zhTW } })
}

function mountSummary(locale: 'zh-CN' | 'en' | 'zh-TW' = 'zh-CN', runStatus = 'partial') {
  return mount(PipelineBatchSummary, {
    props: { runId: 'run-1', runStatus },
    global: { plugins: [PrimeVue, makeI18n(locale)], stubs: { teleport: true } },
  })
}

describe('PipelineBatchSummary', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockedGetItems.mockResolvedValue(response(BY_STATUS) as any)
  })

  it('部分成功批次显示「N 成功 / M 失败」warning 提示', async () => {
    const wrapper = mountSummary()
    await flushPromises()
    const text = wrapper.text()
    expect(text).toContain('2 成功 / 1 失败')
    expect(wrapper.find('.batch-banner').exists()).toBe(true)
    expect(mockedGetItems).toHaveBeenCalledWith('run-1', { limit: 200 })
  })

  it('全失败批次显示 danger「本批全部失败」', async () => {
    mockedGetItems.mockResolvedValue(
      response({ ...BY_STATUS, archived: 0, failed: 3 }, [{ ...FAILED_ITEM, standard_number: 'GB/T 3-2020' }]) as any,
    )
    const wrapper = mountSummary()
    await flushPromises()
    expect(wrapper.text()).toContain('本批全部失败（3 条）')
  })

  it('无失败批次不显示提示（正常任务不加噪声）', async () => {
    mockedGetItems.mockResolvedValue(response({ ...BY_STATUS, archived: 3, failed: 0 }) as any)
    const wrapper = mountSummary()
    await flushPromises()
    expect(wrapper.find('.batch-banner').exists()).toBe(false)
  })

  it('未到终态不请求接口/不显示提示', async () => {
    const wrapper = mountSummary('zh-CN', 'running')
    await flushPromises()
    expect(mockedGetItems).not.toHaveBeenCalled()
    expect(wrapper.find('.batch-banner').exists()).toBe(false)
  })

  it('点击「查看逐条明细」打开弹窗并渲染失败原因', async () => {
    mockedGetItems.mockResolvedValue(
      response(BY_STATUS, [{ ...FAILED_ITEM, standard_number: 'GB/T 1-2020', status: 'archived' }, FAILED_ITEM]) as any,
    )
    const wrapper = mountSummary()
    await flushPromises()
    expect(wrapper.text()).not.toContain('GB/T 2-2020')
    // 点击弹窗打开按钮（AppButton 内部为 PrimeVue Button）
    const buttons = wrapper.findAll('button')
    const open = buttons.find((b) => b.text().includes('查看逐条明细'))
    expect(open).toBeTruthy()
    await open!.trigger('click')
    await flushPromises()
    expect(mockedGetItems).toHaveBeenLastCalledWith('run-1', { status: undefined, limit: 200 })
    expect(wrapper.text()).toContain('GB/T 2-2020')
    expect(wrapper.text()).toContain('权限不足')
  })

  it('英文环境提示为英文', async () => {
    const wrapper = mountSummary('en')
    await flushPromises()
    expect(wrapper.text()).toContain('2 succeeded / 1 failed')
  })
})
