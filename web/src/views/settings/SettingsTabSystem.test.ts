// SettingsTabSystem 测试
//
// 契约：系统设置 Tab 仅保留缓存管理配置；任务队列、调度、任务健康与维护操作
// 已收敛到“运行与维护”页（/monitor/tasks）。折叠显隐由父组件 sections 决定。
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import SettingsTabSystem from './SettingsTabSystem.vue'

const stubs = {
  CacheManager: { name: 'CacheManager', template: '<div class="cache-stub" />' },
}

function mountTab(sections = { cacheManager: true }) {
  return mount(SettingsTabSystem, {
    props: { sections },
    global: {
      plugins: [createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zhCN } })],
      stubs,
    },
  })
}

describe('SettingsTabSystem 折叠区域', () => {
  it('只渲染缓存管理区域，不再重复挂任务管理与维护操作', () => {
    const wrapper = mountTab()
    const headers = wrapper.findAll('.collapsible-header')
    expect(headers.map((h) => h.text())).toEqual(['缓存管理'])
    expect(wrapper.find('.cache-stub').exists()).toBe(true)
    expect(wrapper.find('.task-stub').exists()).toBe(false)
    expect(wrapper.find('.maintenance-stub').exists()).toBe(false)
  })

  it('sections 为 false 时缓存子组件隐藏但保留在 DOM（v-show，不重新挂载）', () => {
    const collapsed = mountTab({ cacheManager: false })
    expect(collapsed.find('.cache-stub').exists()).toBe(true)
    expect(collapsed.findComponent({ name: 'CacheManager' }).isVisible()).toBe(false)

    const expanded = mountTab({ cacheManager: true })
    expect(expanded.findComponent({ name: 'CacheManager' }).isVisible()).toBe(true)
  })

  it('点击缓存区折叠头只翻转 cacheManager', async () => {
    const wrapper = mountTab({ cacheManager: true })
    await wrapper.find('.collapsible-header').trigger('click')
    expect(wrapper.emitted('update:sections')![0][0]).toEqual({ cacheManager: false })
  })

  it('折叠图标随 sections 变化（pi-chevron-up ↔ pi-chevron-down）', async () => {
    const wrapper = mountTab({ cacheManager: true })
    const icon = () => wrapper.find('.collapsible-icon').classes()
    expect(icon()).toContain('pi-chevron-up')
    await wrapper.setProps({ sections: { cacheManager: false } })
    expect(icon()).toContain('pi-chevron-down')
  })
})
