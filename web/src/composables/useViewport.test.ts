// web/src/composables/useViewport.test.ts — 移动端断点 composable 单测（移动端可用性）
//
// 锁定的是「断点口径」而不是 CSS：`MOBILE_BREAKPOINT = 768` 必须与
// AppLayout / PageContainer 的 `max-width: 767px` 媒体查询一致（< 768 即移动端），
// 且 resize 监听必须成对注销（不留全局监听）。
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { mount } from '@vue/test-utils'
import { MOBILE_BREAKPOINT, useIsMobile } from './useViewport'

function setViewport(width: number) {
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: width })
}

function mountViewport() {
  let isMobile: ReturnType<typeof useIsMobile> | undefined
  const wrapper = mount(
    defineComponent({
      setup() {
        isMobile = useIsMobile()
        return () => h('div')
      },
    }),
  )
  return { wrapper, isMobile: isMobile! }
}

describe('useViewport / useIsMobile', () => {
  afterEach(() => {
    setViewport(1024)
    vi.restoreAllMocks()
  })

  it('断点常量与媒体查询口径一致（< 768 为移动端）', () => {
    expect(MOBILE_BREAKPOINT).toBe(768)
  })

  it('初始值同步读取 innerWidth：桌面 1024 → false', () => {
    setViewport(1024)
    const { wrapper, isMobile } = mountViewport()
    expect(isMobile.value).toBe(false)
    wrapper.unmount()
  })

  it('首帧即移动端（390）→ true，无需等 resize（避免先闪一下桌面栅格）', () => {
    setViewport(390)
    const { wrapper, isMobile } = mountViewport()
    expect(isMobile.value).toBe(true)
    wrapper.unmount()
  })

  it('resize 跨断点（767/768）实时更新', () => {
    setViewport(1024)
    const { wrapper, isMobile } = mountViewport()

    setViewport(767)
    window.dispatchEvent(new Event('resize'))
    expect(isMobile.value).toBe(true)

    setViewport(768)
    window.dispatchEvent(new Event('resize'))
    expect(isMobile.value).toBe(false)

    setViewport(390)
    window.dispatchEvent(new Event('resize'))
    expect(isMobile.value).toBe(true)
    wrapper.unmount()
  })

  it('卸载后移除 resize 监听（无泄漏）', () => {
    const removeSpy = vi.spyOn(window, 'removeEventListener')
    const { wrapper, isMobile } = mountViewport()
    wrapper.unmount()

    expect(removeSpy).toHaveBeenCalledWith('resize', expect.any(Function))
    setViewport(320)
    window.dispatchEvent(new Event('resize'))
    // 监听已摘除：实例值不再变化
    expect(isMobile.value).toBe(false)
  })
})
