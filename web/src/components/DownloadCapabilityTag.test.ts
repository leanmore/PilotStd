// DownloadCapabilityTag.test.ts — 下载能力徽标（type → 三语文案 + 语义色）
//
// 覆盖：四种 type 的文案/颜色；未知 type 回退「无适配器」；空能力不渲染；
// 三语（zh-CN / zh-TW / en）均来自 locale、不出现裸 key。
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import PrimeVue from 'primevue/config'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import DownloadCapabilityTag from './DownloadCapabilityTag.vue'
import type { DownloadCapability } from '@/types/api'

function makeI18n(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

function mountTag(capability: DownloadCapability | null, locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  return mount(DownloadCapabilityTag, {
    props: { capability },
    global: { plugins: [PrimeVue, makeI18n(locale)] },
  })
}

function cap(partial: Partial<DownloadCapability>): DownloadCapability {
  return { downloadable: true, type: 'full_text', adapter: 'openstd_download', reason: '', ...partial }
}

describe('DownloadCapabilityTag 下载能力徽标', () => {
  it('full_text → 「可下载」+ success 语义色', () => {
    const wrapper = mountTag(cap({ downloadable: true, type: 'full_text' }))
    expect(wrapper.text()).toBe('可下载')
    expect(wrapper.find('.p-tag-success').exists()).toBe(true)
  })

  it('metadata_only → 「仅元数据」+ info 语义色', () => {
    const wrapper = mountTag(cap({ downloadable: false, type: 'metadata_only', adapter: '' }))
    expect(wrapper.text()).toBe('仅元数据')
    expect(wrapper.find('.p-tag-info').exists()).toBe(true)
  })

  it('requires_login → 「需登录」+ warn 语义色', () => {
    const wrapper = mountTag(cap({ downloadable: true, type: 'requires_login' }))
    expect(wrapper.text()).toBe('需登录')
    expect(wrapper.find('.p-tag-warn').exists()).toBe(true)
  })

  it('unsupported → 「无适配器」+ secondary 语义色', () => {
    const wrapper = mountTag(cap({ downloadable: false, type: 'unsupported', adapter: '' }))
    expect(wrapper.text()).toBe('无适配器')
    expect(wrapper.find('.p-tag-secondary').exists()).toBe(true)
  })

  it('未知 type 回退「无适配器」，不显示原始机器键', () => {
    const wrapper = mountTag(cap({ downloadable: false, type: 'brand_new_type', adapter: '' }))
    expect(wrapper.text()).toBe('无适配器')
    expect(wrapper.text()).not.toContain('brand_new_type')
  })

  it('能力为空（接口未返回/失败降级）时不渲染任何内容', () => {
    const wrapper = mountTag(null)
    expect(wrapper.find('.agg-capability').exists()).toBe(false)
  })

  it.each([
    ['zh-TW', '可下載'],
    ['en', 'Downloadable'],
  ] as const)('%s 文案来自 locale，不出现裸 key', (locale, expected) => {
    const wrapper = mountTag(cap({}), locale)
    expect(wrapper.text()).toBe(expected)
    expect(wrapper.html()).not.toContain('aggregate_search.capability')
  })
})
