// web/src/composables/useViewport.ts
/**
 * useViewport — 移动端视口断点组合式工具。
 *
 * **为什么单独抽出来**：
 * - `AppLayout` 的 `isMobile` 由 `useAppLayout` 维护（还带侧栏折叠偏好持久化等布局副作用），
 *   非布局组件（如 `HomeView` 仪表盘要切成卡片堆叠）不该为了一个断点引入整套布局副作用；
 * - 断点值必须有唯一真相源（`MOBILE_BREAKPOINT`），否则 767/768 会散落到各处漂移
 *   （`.content-inner`/`PageContainer` 的媒体查询口径是 `max-width: 767px`，即 **< 768 为移动端**）。
 *
 * **生命周期**：`onMounted` 注册 `resize`、`onUnmounted` **成对**注销（无泄漏）。
 * 初始值在 `setup()` 同步读取 `window.innerWidth`，因此首帧就是正确布局（不闪桌面网格）。
 */
import { onMounted, onUnmounted, ref } from 'vue'

/** 移动端断点：与 AppLayout / PageContainer 的 `@media (max-width: 767px)` 对齐 */
export const MOBILE_BREAKPOINT = 768

/** 当前是否移动端视口（`innerWidth < MOBILE_BREAKPOINT`） */
export function useIsMobile() {
  const isMobile = ref(window.innerWidth < MOBILE_BREAKPOINT)

  function update() {
    isMobile.value = window.innerWidth < MOBILE_BREAKPOINT
  }

  onMounted(() => window.addEventListener('resize', update))
  onUnmounted(() => window.removeEventListener('resize', update))

  return isMobile
}
