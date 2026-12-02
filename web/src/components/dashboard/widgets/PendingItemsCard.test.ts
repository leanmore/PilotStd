// PendingItemsCard：抓取待处理卡片 —— limit/total、来源标签（未知来源）、本地已有徽标、
// 点击跳转待确认页、30s 活数据轮询（页面不可见暂停 / 卸载清理）、失败保留上次数据。
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { createRouter, createMemoryHistory } from 'vue-router'
import PendingItemsCard from './PendingItemsCard.vue'
import zhCN from '@/locales/zh-CN.json'

const mocks = vi.hoisted(() => ({ get: vi.fn() }))
vi.mock('@/api/http', () => ({ default: { get: mocks.get } }))

const Dummy = { template: '<div />' }

function items(n: number) {
  return Array.from({ length: n }, (_, i) => ({
    id: i + 1,
    standard_number: `GB/T ${1000 + i}-2020`,
    standard_name: `标准 ${i + 1}`,
    source_site: i === 0 ? 'hbba' : '',
  }))
}

const okResponse = (rows: unknown[], total?: number) => ({
  data: total === undefined ? { items: rows } : { items: rows, total },
})

async function mountCard() {
  const i18n = createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zhCN } })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: Dummy }, { path: '/pending', component: Dummy }],
  })
  await router.push('/')
  await router.isReady()
  const wrapper = mount(PendingItemsCard, { global: { plugins: [i18n, router] } })
  return { wrapper, router }
}

describe('PendingItemsCard', () => {
  beforeEach(() => {
    mocks.get.mockReset()
  })

  afterEach(() => {
    vi.useRealTimers()
    delete (document as unknown as { visibilityState?: string }).visibilityState
  })

  it('加载中：不显示"全部处理完毕"空态（避免误报）', async () => {
    mocks.get.mockReturnValue(new Promise(() => {}))
    const { wrapper } = await mountCard()
    expect(wrapper.find('.empty').exists()).toBe(false)
    expect(wrapper.find('.row').exists()).toBe(false)
    wrapper.unmount()
  })

  it('成功：?limit=6 + total，只渲染前 6 条并显示 "还有 N 项..."', async () => {
    mocks.get.mockResolvedValueOnce(okResponse(items(9), 9))
    const { wrapper } = await mountCard()
    await flushPromises()

    expect(mocks.get).toHaveBeenCalledWith('/pending', { params: { limit: 6 }, routeTag: '/' })
    expect(wrapper.findAll('.row')).toHaveLength(6)
    expect(wrapper.text()).toContain('9 项待处理')
    expect(wrapper.find('.more').text()).toContain('还有 3 项...')
    wrapper.unmount()
  })

  it('total 不超过已显示条数时不显示"还有更多"', async () => {
    mocks.get.mockResolvedValueOnce(okResponse(items(6), 6))
    const { wrapper } = await mountCard()
    await flushPromises()
    expect(wrapper.find('.more').exists()).toBe(false)
    wrapper.unmount()
  })

  it('空列表：显示"全部处理完毕"，总数为 0', async () => {
    mocks.get.mockResolvedValueOnce(okResponse([], 0))
    const { wrapper } = await mountCard()
    await flushPromises()

    expect(wrapper.find('.empty').exists()).toBe(true)
    expect(wrapper.text()).toContain('全部处理完毕')
    expect(wrapper.text()).toContain('0 项待处理')
    wrapper.unmount()
  })

  it('来源为空显示「未知来源」而非 STD；来源已知显示站点名', async () => {
    mocks.get.mockResolvedValueOnce(
      okResponse([
        { id: 1, standard_number: 'HB 1', source_site: '' },
        { id: 2, standard_number: 'DB 2', source_site: 'csres' },
        // 旧后端没有 source_known：按 source_site 兜底判定
        { id: 3, standard_number: 'GB 3' },
      ], 3),
    )
    const { wrapper } = await mountCard()
    await flushPromises()

    const tags = wrapper.findAll('.row-tag')
    expect(tags[0].text()).toBe('未知来源')
    expect(tags[0].classes()).toContain('unknown')
    expect(tags[1].text()).toBe('csres')
    expect(tags[2].text()).toBe('未知来源')
    expect(wrapper.text()).not.toContain('STD')
    wrapper.unmount()
  })

  it('source_known=false 优先于非空 source_site（后端机器值权威）', async () => {
    mocks.get.mockResolvedValueOnce(
      okResponse([{ id: 1, standard_number: 'HB 1', source_site: 'x', source_known: false }], 1),
    )
    const { wrapper } = await mountCard()
    await flushPromises()
    expect(wrapper.find('.row-tag').text()).toBe('未知来源')
    wrapper.unmount()
  })

  it('in_local_index=true 显示「本地已有」徽标；缺省不显示', async () => {
    mocks.get.mockResolvedValueOnce(
      okResponse([
        { id: 1, standard_number: 'GB/T 1-2020', in_local_index: true },
        { id: 2, standard_number: 'GB/T 2-2020', in_local_index: false },
      ], 2),
    )
    const { wrapper } = await mountCard()
    await flushPromises()

    const rows = wrapper.findAll('.row')
    expect(rows[0].find('.row-badge').text()).toBe('本地已有')
    expect(rows[1].find('.row-badge').exists()).toBe(false)
    wrapper.unmount()
  })

  it('点击行跳转待确认页 /pending', async () => {
    mocks.get.mockResolvedValueOnce(okResponse(items(2), 2))
    const { wrapper, router } = await mountCard()
    await flushPromises()
    const pushSpy = vi.spyOn(router, 'push')

    await wrapper.find('.row').trigger('click')
    expect(pushSpy).toHaveBeenCalledWith('/pending')
    wrapper.unmount()
  })

  it('键盘 Enter 也能跳转（可点击行需可聚焦）', async () => {
    mocks.get.mockResolvedValueOnce(okResponse(items(1), 1))
    const { wrapper, router } = await mountCard()
    await flushPromises()
    const pushSpy = vi.spyOn(router, 'push')

    await wrapper.find('.row').trigger('keydown', { key: 'Enter' })
    expect(pushSpy).toHaveBeenCalledWith('/pending')
    wrapper.unmount()
  })

  it('接口失败：显示「加载失败」+ 重试，不得渲染「全部处理完毕」假空态（D-1 回归）', async () => {
    mocks.get.mockRejectedValueOnce(new Error('500'))
    const { wrapper } = await mountCard()
    await flushPromises()

    expect(wrapper.text()).toContain('加载失败')
    expect(wrapper.text()).not.toContain('全部处理完毕')

    // 重试：再次调用接口，成功则恢复列表
    mocks.get.mockResolvedValueOnce(okResponse(items(2), 2))
    await wrapper.find('.retry-link').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.row')).toHaveLength(2)
    wrapper.unmount()
  })

  it('轮询：30s 后自动刷新（活数据）', async () => {
    vi.useFakeTimers()
    mocks.get.mockResolvedValue(okResponse(items(2), 2))
    const { wrapper } = await mountCard()
    await vi.advanceTimersByTimeAsync(1)
    expect(mocks.get).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(30000)
    expect(mocks.get).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('页面不可见时暂停轮询，回到可见立即刷新并恢复', async () => {
    vi.useFakeTimers()
    mocks.get.mockResolvedValue(okResponse(items(2), 2))
    const { wrapper } = await mountCard()
    await vi.advanceTimersByTimeAsync(1)
    expect(mocks.get).toHaveBeenCalledTimes(1)

    // 隐藏：定时器到点也不发请求
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' })
    document.dispatchEvent(new Event('visibilitychange'))
    await vi.advanceTimersByTimeAsync(30000)
    expect(mocks.get).toHaveBeenCalledTimes(1)

    // 回到前台：立即刷新，并恢复周期轮询
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' })
    document.dispatchEvent(new Event('visibilitychange'))
    await vi.advanceTimersByTimeAsync(1)
    expect(mocks.get).toHaveBeenCalledTimes(2)

    await vi.advanceTimersByTimeAsync(30000)
    expect(mocks.get).toHaveBeenCalledTimes(3)
    wrapper.unmount()
  })

  it('卸载后停止轮询（无泄漏定时器）', async () => {
    vi.useFakeTimers()
    mocks.get.mockResolvedValue(okResponse(items(2), 2))
    const { wrapper } = await mountCard()
    await vi.advanceTimersByTimeAsync(1)
    wrapper.unmount()

    await vi.advanceTimersByTimeAsync(120000)
    expect(mocks.get).toHaveBeenCalledTimes(1)
  })

  it('轮询失败：保留上次数据 + 错误提示（不误报空态）', async () => {
    vi.useFakeTimers()
    mocks.get.mockResolvedValueOnce(okResponse(items(3), 3))
    const { wrapper } = await mountCard()
    await vi.advanceTimersByTimeAsync(1)
    expect(wrapper.findAll('.row')).toHaveLength(3)

    mocks.get.mockRejectedValueOnce(new Error('timeout'))
    await vi.advanceTimersByTimeAsync(30000)
    expect(wrapper.findAll('.row')).toHaveLength(3)
    expect(wrapper.text()).toContain('刷新失败，显示上次数据')
    expect(wrapper.text()).not.toContain('全部处理完毕')
    wrapper.unmount()
  })
})
