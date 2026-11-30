import { describe, it, expect, vi, beforeEach } from 'vitest'
import zhCN from '@/locales/zh-CN.json'
import en from '@/locales/en.json'
import zhTW from '@/locales/zh-TW.json'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import { createI18n } from 'vue-i18n'
import DownloadQueue from './DownloadQueue.vue'
import AppTable from '@/components/ui/AppTable.vue'
import { getTasks } from '@/api/tasks'

vi.mock('@/api/tasks', () => ({
  getTasks: vi.fn(),
}))
const mockedGetTasks = vi.mocked(getTasks)

function makeI18n(locale: 'zh-CN' | 'en' | 'zh-TW') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, en, 'zh-TW': zhTW } })
}

function mountComponent(locale: 'zh-CN' | 'en' | 'zh-TW' = 'zh-CN') {
  return mount(DownloadQueue, {
    global: { plugins: [PrimeVue, makeI18n(locale)] },
  })
}

function failedTask(): any {
  return {
    task_id: 'download:abc',
    task_type: 'download',
    status: 'failed',
    total_items: 1,
    created_at: '2026-11-30T00:00:00Z',
    error_log: '非国标标准（代号=AQ/T），无下载适配器',
    result: {
      standard_number: 'GB/T 1-2020',
      standard_name: '测试标准',
      error_message: '非国标标准（代号=AQ/T），无下载适配器',
      reason_code: 'no_adapter',
      retry_count: 2,
      max_retries: 3,
      next_retry_at: '',
    },
  }
}

async function expandFirstRow(wrapper: ReturnType<typeof mountComponent>) {
  wrapper.findComponent(AppTable).vm.$emit('update:expandedRows', { 'download:abc': true })
  await flushPromises()
}

describe('DownloadQueue', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders page title 下载队列', () => {
    mockedGetTasks.mockResolvedValueOnce({ data: { items: [] } } as any)
    const wrapper = mountComponent()
    expect(wrapper.find('.page-title').text()).toBe('下载队列')
  })

  it('shows empty state when no tasks and not loading', async () => {
    mockedGetTasks.mockResolvedValueOnce({ data: { items: [] } } as any)
    const wrapper = mountComponent()
    await flushPromises()
    expect(wrapper.find('.empty').exists()).toBe(true)
    expect(wrapper.find('.empty').text()).toBe('暂无队列任务')
  })

  it('renders task table rows when API returns tasks', async () => {
    mockedGetTasks.mockResolvedValueOnce({
      data: {
        items: [
          { task_id: 'task-1', task_type: 'download', status: 'running', total_items: 5, created_at: '2026-06-01T10:00:00Z' },
          { task_id: 'task-2', task_type: 'batch', status: 'completed', total_items: 12, created_at: '2026-06-02T08:30:00Z' },
        ],
      },
    } as any)
    const wrapper = mountComponent()
    await flushPromises()
    expect(wrapper.text()).toContain('task-1')
    expect(wrapper.text()).toContain('task-2')
  })

  it('状态徽标显示三语文案而非原始英文机器码', async () => {
    mockedGetTasks.mockResolvedValueOnce({ data: { items: [failedTask()] } } as any)
    const zh = mountComponent('zh-CN')
    await flushPromises()
    const tagText = zh.findAll('.p-tag').map((node) => node.text())
    expect(tagText).toContain('失败')
    expect(tagText.join(' ')).not.toContain('failed')
  })

  it('展开行展示逐条失败原因（D-04：标准号 + 分类 + 原始原因 + 重试）', async () => {
    mockedGetTasks.mockResolvedValueOnce({ data: { items: [failedTask()] } } as any)
    const wrapper = mountComponent()
    await flushPromises()
    // 展开前只渲染一行
    const before = wrapper.findAll('tbody tr').length
    await expandFirstRow(wrapper)
    expect(wrapper.findAll('tbody tr').length).toBeGreaterThan(before)
    const text = wrapper.text()
    expect(text).toContain('GB/T 1-2020')
    expect(text).toContain('测试标准')
    // 失败分类翻译成可读文案，而不是 no_adapter 机器键
    expect(text).toContain('无下载出口')
    expect(text).not.toContain('no_adapter')
    // 原始原因与重试次数
    expect(text).toContain('非国标标准')
    expect(text).toContain('2 / 3')
  })

  it('展开行在英文环境展示英文分类文案', async () => {
    mockedGetTasks.mockResolvedValueOnce({ data: { items: [failedTask()] } } as any)
    const wrapper = mountComponent('en')
    await flushPromises()
    await expandFirstRow(wrapper)
    expect(wrapper.text()).toContain('No download adapter')
  })

  it('无 result 的任务展开显示原始 error_log 或空提示', async () => {
    mockedGetTasks.mockResolvedValueOnce({
      data: {
        items: [
          { task_id: 't-empty', task_type: 'scan', status: 'completed', total_items: 0, created_at: '2026-06-01T00:00:00Z', error_log: '' },
        ],
      },
    } as any)
    const wrapper = mountComponent()
    await flushPromises()
    wrapper.findComponent(AppTable).vm.$emit('update:expandedRows', { 't-empty': true })
    await flushPromises()
    expect(wrapper.text()).toContain('该任务暂无逐条明细')
  })

  it('shows total task count when tasks present', async () => {
    mockedGetTasks.mockResolvedValueOnce({
      data: { items: [{ task_id: 'a', task_type: 'x', status: 'running', total_items: 1, created_at: '2026-06-01T00:00:00Z' }] },
    } as any)
    const wrapper = mountComponent()
    await flushPromises()
    expect(wrapper.text()).toContain('共 1 个任务')
  })

  it('切换语言到 en 后文案随之变化（i18n 生效）', async () => {
    const zh = mountComponent('zh-CN')
    await flushPromises()
    expect(zh.find('.page-title').text()).toBe('下载队列')

    const english = mountComponent('en')
    await flushPromises()
    expect(english.find('.page-title').text()).toBe('Download Queue')
  })
})
