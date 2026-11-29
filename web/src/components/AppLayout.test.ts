import { afterEach, describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import { createRouter, createMemoryHistory } from 'vue-router'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import AppLayout from './AppLayout.vue'
import PrimeVue from 'primevue/config'
import ToastService from 'primevue/toastservice'
import zhCN from '@/locales/zh-CN.json'
import en from '@/locales/en.json'

// 2026-09-27：路由 fixture 补齐 meta.showInSidebar/titleKey/sidebarOrder——原 fixture 无任何
// showInSidebar 标记，侧边栏项实际来自组件内已删除的"空列表兜底"；现按真实 router.ts 的 meta 形态构造。
const Dummy = { template: '<div />' }
const routes = [
  { path: '/', component: { template: '<div>Home</div>' }, meta: { showInSidebar: true, titleKey: 'nav.home', sidebarOrder: 1 } },
  { path: '/aggregate', component: Dummy, meta: { showInSidebar: true, titleKey: 'nav.aggregate_search', sidebarOrder: 1.5 } },
  { path: '/task', component: Dummy, meta: { showInSidebar: true, titleKey: 'nav.task', sidebarOrder: 2 } },
  { path: '/organize', component: Dummy, meta: { showInSidebar: true, titleKey: 'nav.organize', sidebarOrder: 3 } },
  { path: '/pending', component: Dummy, meta: { showInSidebar: true, titleKey: 'nav.pending', sidebarOrder: 4 } },
  { path: '/favorites', component: Dummy, meta: { showInSidebar: true, titleKey: 'nav.favorites', sidebarOrder: 4.5 } },
  { path: '/announce', component: Dummy, meta: { showInSidebar: true, titleKey: 'nav.announce', sidebarOrder: 6 } },
  { path: '/notification-logs', component: Dummy, meta: { showInSidebar: true, titleKey: 'nav.notification_logs', sidebarOrder: 7 } },
  { path: '/standards-status', component: Dummy, meta: { showInSidebar: true, titleKey: 'nav.standards_status', sidebarOrder: 8 } },
  { path: '/settings', component: Dummy, meta: { showInSidebar: true, permission: 'user', titleKey: 'nav.settings', sidebarOrder: 9 } },
]

/** 设置视口宽度：jsdom 默认 1024，移动端用例切到 390（企微内置浏览器常见宽度） */
function setViewport(width: number) {
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: width })
}

function mountLayout(locale: 'zh-CN' | 'en' = 'zh-CN') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const i18n = createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, en } })
  const router = createRouter({ history: createMemoryHistory(), routes })
  return mount(AppLayout, {
    global: {
      plugins: [pinia, i18n, router, PrimeVue, ToastService],
    },
    slots: { default: '<div class="test-content">测试内容</div>' },
  })
}

afterEach(() => {
  setViewport(1024)
  document.body.classList.remove('mobile-nav-open')
})

describe('AppLayout', () => {
  it('renders sidebar with nav items', () => {
    const wrapper = mountLayout()
    const items = wrapper.findAll('.nav-item')
    expect(items.length).toBeGreaterThanOrEqual(6)
  })

  it('renders slot content', () => {
    const wrapper = mountLayout()
    expect(wrapper.html()).toContain('测试内容')
  })

  it('切换语言到 en 后布局文案随之变化（i18n 生效）', () => {
    const zh = mountLayout('zh-CN')
    expect(zh.html()).toContain('设置')

    const english = mountLayout('en')
    expect(english.html()).toContain('Settings')
  })
})

describe('AppLayout 移动端（移动端可用性）', () => {
  it('390px：侧边栏不渲染，改由底部导航（4 个高频入口 + 「更多」）与顶栏汉堡入口承担', () => {
    setViewport(390)
    const wrapper = mountLayout()

    // 桌面侧边栏在移动端整体不渲染（避免固定 175px 挤占 390px 视口）
    expect(wrapper.find('.sidebar').exists()).toBe(false)
    expect(wrapper.find('.layout').classes()).toContain('mobile')

    const tabs = wrapper.findAll('.bottom-nav .tab')
    // 4 个 router-link 固定入口 + 1 个「更多」按钮
    expect(tabs).toHaveLength(5)
    expect(wrapper.find('.bottom-nav .more-tab').exists()).toBe(true)
    expect(wrapper.find('#mobile-nav-trigger').exists()).toBe(true)

    // 抽屉默认关闭：不占 DOM
    expect(wrapper.find('[data-testid="mobile-nav-overlay"]').exists()).toBe(false)
  })

  it('点击汉堡打开全量导航抽屉（复用 AppSidebar），点遮罩关闭', async () => {
    setViewport(390)
    const wrapper = mountLayout()

    await wrapper.find('#mobile-nav-trigger').trigger('click')

    const overlay = wrapper.find('[data-testid="mobile-nav-overlay"]')
    expect(overlay.exists()).toBe(true)
    // 抽屉里是完整导航（不是只有底部 4 项），并带 dialog 语义
    expect(overlay.find('.sidebar').exists()).toBe(true)
    expect(overlay.findAll('.nav-item').length).toBeGreaterThanOrEqual(6)
    expect(overlay.find('[role="dialog"]').attributes('aria-modal')).toBe('true')
    // 打开时锁背景滚动
    expect(document.body.classList.contains('mobile-nav-open')).toBe(true)
    expect(wrapper.find('#mobile-nav-trigger').attributes('aria-expanded')).toBe('true')

    // 点遮罩（overlay 自身，而非面板内部）关闭
    await overlay.trigger('click')
    expect(wrapper.find('[data-testid="mobile-nav-overlay"]').exists()).toBe(false)
    expect(document.body.classList.contains('mobile-nav-open')).toBe(false)
  })

  it('桌面 1280px：渲染侧边栏，不渲染底部导航 / 汉堡入口 / 抽屉', () => {
    setViewport(1280)
    const wrapper = mountLayout()

    expect(wrapper.find('.sidebar').exists()).toBe(true)
    expect(wrapper.find('.bottom-nav').exists()).toBe(false)
    expect(wrapper.find('#mobile-nav-trigger').exists()).toBe(false)
    expect(wrapper.find('[data-testid="mobile-nav-overlay"]').exists()).toBe(false)
  })
})
