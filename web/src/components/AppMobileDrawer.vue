<script setup lang="ts">
/**
 * AppMobileDrawer — 移动端全量导航抽屉（替代桌面侧边栏；桌面端永不渲染）。
 *
 * 为什么单独拆组件：`AppLayout.vue` 有 G-010 的单文件有效行预算，移动端抽屉的
 * 模板 + 样式（遮罩层/滑入层/关闭按钮/滚动锁）收口在这里，布局文件只负责装配。
 *
 * 状态不在本组件：`open` 由父层 `useAppLayout().mobileNavOpen` 控制；关闭动作
 * （点遮罩 / 关闭按钮 / 点导航项）统一 emit `close`，由父层 `closeMobileNav` 处理
 * 焦点归还与 body 滚动锁。
 */
import { useI18n } from 'vue-i18n'
import type { NavItem } from '@/composables/useAppLayout'
import AppSidebar from '@/components/AppSidebar.vue'
import AppButton from '@/components/ui/AppButton.vue'

defineOptions({ name: 'AppMobileDrawer' })

defineProps<{
  /** 抽屉是否打开（父层 useAppLayout().mobileNavOpen） */
  open: boolean
  /** 全量导航项（抽屉内 AppSidebar 使用，与桌面侧边栏同源） */
  navItems: NavItem[]
  /** 当前路由 path（高亮当前项） */
  routePath: string
}>()

const emit = defineEmits<{ (e: 'close'): void }>()

const { t } = useI18n()
</script>

<template>
  <div
    v-if="open"
    id="mobile-nav-drawer"
    class="mobile-nav-overlay"
    data-testid="mobile-nav-overlay"
    @click.self="emit('close')"
  >
    <div class="mobile-nav-panel" role="dialog" aria-modal="true" :aria-label="t('dashboard.mobile.nav')">
      <!-- 复用桌面侧边栏：全量导航项 / 当前项高亮 / 折叠按钮（在抽屉里同时是关闭按钮） -->
      <AppSidebar
        :sidebar-collapsed="false"
        :nav-items="navItems"
        :route-path="routePath"
        @toggle-collapse="emit('close')"
      />
    </div>
    <AppButton
      class="mobile-nav-close"
      type="ghost"
      size="s"
      :aria-label="t('dashboard.mobile.close_nav')"
      @click="emit('close')"
    >
      <i class="pi pi-times" />
    </AppButton>
  </div>
</template>

<style scoped>
.mobile-nav-overlay {
  position: fixed;
  inset: var(--drawer-overlay-inset);
  z-index: 150;
  display: flex;
  background: var(--ds-overlay-a50);
}
.mobile-nav-panel {
  position: relative;
  display: flex;
}
/* 关闭按钮浮在抽屉右上角（不在 AppSidebar 内，避免与品牌区/折叠按钮叠在一起） */
.mobile-nav-close {
  position: absolute;
  top: var(--space-8);
  right: var(--space-8);
  z-index: 1;
  background: var(--surface);
  box-shadow: var(--ds-shadow-menu);
}
/* 抽屉打开时锁住背景滚动（企微内置浏览器里尤其容易被误触拖动） */
:global(body.mobile-nav-open) {
  overflow: hidden;
}
</style>
