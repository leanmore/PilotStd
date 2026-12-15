// 聚合搜索本地公告行的收藏/下载动作测试（与主视图测试分文件守 G-010 行数）
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import PrimeVue from 'primevue/config'
import zhCN from '@/locales/zh-CN.json'
import en from '@/locales/en.json'
import AggregateSearchView from './AggregateSearchView.vue'
import { getAggregateSearch } from '@/api/queryAggregate'
import { getDownloadCapabilities } from '@/api/downloadCapabilities'
import { postDownload } from '@/api'
import { addFavorite, getBatchFavoriteStatus, removeFavorite } from '@/api/announce'
import type { AggregateResponse } from '@/types/api'

const toast = vi.hoisted(() => ({
  success: vi.fn(),
  info: vi.fn(),
  warn: vi.fn(),
  error: vi.fn(),
  removeGroup: vi.fn(),
}))
vi.mock('@/composables/useAppToast', () => ({ useAppToast: () => toast }))
vi.mock('@/api/queryAggregate', () => ({ getAggregateSearch: vi.fn() }))
vi.mock('@/api/downloadCapabilities', () => ({ getDownloadCapabilities: vi.fn() }))
vi.mock('@/api/announce', () => ({
  addFavorite: vi.fn(),
  removeFavorite: vi.fn(),
  getBatchFavoriteStatus: vi.fn(),
}))
vi.mock('@/api/download', () => ({ postDownload: vi.fn() }))

const mockedSearch = vi.mocked(getAggregateSearch)
const mockedCapabilities = vi.mocked(getDownloadCapabilities)
const mockedAddFavorite = vi.mocked(addFavorite)
const mockedRemoveFavorite = vi.mocked(removeFavorite)
const mockedBatchFavorite = vi.mocked(getBatchFavoriteStatus)
const mockedPostDownload = vi.mocked(postDownload)

const RESPONSE: AggregateResponse = {
  enabled: true,
  query: 'GB/T 1.1-2020',
  elapsed_ms: 12,
  items: [{
    standard_number: 'GB/T 1.1-2020',
    standard_name: '标准化工作导则',
    status: '现行',
    status_key: 'active',
    confidence: 'exact',
    sources: ['公告缓存'],
    rank_score: 1,
    rank_reason: 'active',
    record_id: 101,
    announcement_record_id: 101,
    announcement_no: '2026年第49号',
    publish_date: '2026-11-30',
    abolition_date: '2026-11-30',
  }],
  sites: [{ site: '公告缓存', ok: true, elapsed_ms: 0, count: 1, error: '' }],
  stats: { sites_total: 1, sites_ok: 1, sites_failed: 0, items: 1 },
}

function mountView() {
  const i18n = createI18n({
    legacy: false,
    locale: 'zh-CN',
    messages: { 'zh-CN': zhCN, en },
  })
  return mount(AggregateSearchView, { global: { plugins: [PrimeVue, i18n] } })
}

async function doSearch(wrapper: ReturnType<typeof mountView>) {
  await wrapper.find('input').setValue('GB/T 1.1-2020')
  await wrapper.find('.search-row button').trigger('click')
  await flushPromises()
  await flushPromises()
}

describe('AggregateSearchView 行操作', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockedCapabilities.mockResolvedValue({ capabilities: {} })
    mockedBatchFavorite.mockResolvedValue({ statuses: {} })
    mockedAddFavorite.mockResolvedValue({} as never)
    mockedRemoveFavorite.mockResolvedValue({} as never)
    mockedPostDownload.mockResolvedValue({} as never)
  })

  it('本地公告行有收藏/下载动作，收藏可点可取消，下载走 postDownload', async () => {
    mockedSearch.mockResolvedValueOnce(RESPONSE)
    const wrapper = mountView()
    await doSearch(wrapper)

    let buttons = wrapper.find('.agg-item').findAll('.agg-actions button')
    expect(buttons).toHaveLength(2)
    expect(buttons[0].html()).not.toContain('pi-star-fill')

    await buttons[0].trigger('click')
    await flushPromises()
    expect(mockedAddFavorite).toHaveBeenCalledWith(101)
    buttons = wrapper.find('.agg-item').findAll('.agg-actions button')
    expect(buttons[0].html()).toContain('pi-star-fill')

    await buttons[0].trigger('click')
    await flushPromises()
    expect(mockedRemoveFavorite).toHaveBeenCalledWith(101)

    await buttons[1].trigger('click')
    await flushPromises()
    expect(mockedPostDownload).toHaveBeenCalledWith(['GB/T 1.1-2020'], expect.any(String))
  })
})
