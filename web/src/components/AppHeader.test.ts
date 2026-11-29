// AppHeader：Popover 打开期间顶栏必须保持显示（铃铛弹层锚点不能变 0）；
// 移动端可用性：移动端不做 hover 折叠/滚动隐藏，汉堡入口 + 右侧操作区必须常显可点。
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { defineComponent } from 'vue'
import AppHeader from './AppHeader.vue'
import zhCN from '@/locales/zh-CN.json'

const BellStub = defineComponent({
  name: 'NotificationBell',
  emits: ['popover-show', 'popover-hide'],
  template: '<button class="bell-stub">bell</button>',
})

function mountHeader(over: Record<string, unknown> = {}) {
  const i18n = createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zhCN } })
  return mount(AppHeader, {
    props: {
      isMobile: false,
      sidebarCollapsed: false,
      pageTitle: '首页',
      isDark: false,
      username: 'u',
      ...over,
    },
    global: { plugins: [i18n], stubs: { NotificationBell: BellStub } },
  })
}

describe('AppHeader 顶栏显示条件', () => {
  it('hover 显示、离开隐藏；Popover 打开期间不因 mouseleave 隐藏', async () => {
    const wrapper = mountHeader()
    const right = wrapper.find('.topbar-right')
    expect(right.attributes('style') || '').toContain('display: none')

    await wrapper.find('header').trigger('mouseenter')
    expect(right.attributes('style') || '').not.toContain('display: none')

    const bell = wrapper.findComponent({ name: 'NotificationBell' })
    bell.vm.$emit('popover-show')
    await wrapper.find('header').trigger('mouseleave')
    expect(right.attributes('style') || '').not.toContain('display: none')
    // 顶栏也不能切到 collapsed（height 60→40、padding 24→16 会把铃铛锚点带走 8/10px，
    // 弹层还停在旧坐标 ⇒ 视觉上“弹层偏左”）。2026-11-20 生产复验实测 8px 位移后补的断言
    expect(wrapper.find('header').classes()).not.toContain('collapsed')

    bell.vm.$emit('popover-hide')
    await wrapper.vm.$nextTick()
    expect(right.attributes('style') || '').toContain('display: none')
    expect(wrapper.find('header').classes()).toContain('collapsed')
  })
})

describe('AppHeader 移动端（移动端可用性）', () => {
  it('触屏没有 hover：不做折叠/滚动隐藏，标题与右侧操作区常显', () => {
    const wrapper = mountHeader({ isMobile: true })
    const header = wrapper.find('header')

    expect(header.classes()).toContain('mobile')
    expect(header.classes()).not.toContain('collapsed')
    expect(header.classes()).not.toContain('hidden')

    // 无需 mouseenter 即可看到标题与通知/主题/退出
    expect(wrapper.find('.topbar-title').isVisible()).toBe(true)
    expect(wrapper.find('.topbar-right').attributes('style') || '').not.toContain('display: none')
  })

  it('左侧改为汉堡入口：点击 emit toggle-mobile-nav，aria-expanded 跟随抽屉状态', async () => {
    const wrapper = mountHeader({ isMobile: true })
    expect(wrapper.find('.sidebar-toggle').exists()).toBe(false)

    const trigger = wrapper.find('#mobile-nav-trigger')
    expect(trigger.exists()).toBe(true)
    expect(trigger.attributes('aria-expanded')).toBe('false')
    await trigger.trigger('click')
    expect(wrapper.emitted('toggle-mobile-nav')).toHaveLength(1)

    const opened = mountHeader({ isMobile: true, mobileNavOpen: true })
    expect(opened.find('#mobile-nav-trigger').attributes('aria-expanded')).toBe('true')
  })

  it('桌面端仍保留侧边栏折叠按钮，不出现汉堡入口', () => {
    const wrapper = mountHeader()
    expect(wrapper.find('.sidebar-toggle').exists()).toBe(true)
    expect(wrapper.find('#mobile-nav-trigger').exists()).toBe(false)
  })
})
