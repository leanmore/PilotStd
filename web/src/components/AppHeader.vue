<script setup lang="ts">
/**
 * AppHeader — 顶部导航栏
 * 默认折叠(40px)，悬停展开(60px)，向下滚动超过80px隐藏，向上滚动恢复。
 *
 * 移动端（≤768px，企微内置浏览器入口）例外：
 * - 不做「悬停展开 / 滚动隐藏」（触屏没有 hover，滚一下就把顶栏藏掉会连铃铛/退出都点不到）；
 * - 左侧汉堡按钮打开全量导航抽屉（emit `toggle-mobile-nav`），替代桌面侧边栏；
 * - 右侧通知/主题/退出常显，标题截断显示，操作区始终可点。
 */
import { ref, onMounted, onUnmounted } from 'vue'
import { useI18n } from 'vue-i18n'
import NotificationBell from '@/components/NotificationBell.vue'
import AppButton from '@/components/ui/AppButton.vue'

defineOptions({ name: 'AppHeader' })

const { t } = useI18n()

withDefaults(
  defineProps<{
    isMobile: boolean
    sidebarCollapsed: boolean
    mobileNavOpen?: boolean
    /** 汉堡按钮 id（useAppLayout 关闭抽屉后按 id 归还焦点） */
    mobileNavTriggerId?: string
    pageTitle: string
    isDark: boolean
    username: string
  }>(),
  { mobileNavOpen: false, mobileNavTriggerId: 'mobile-nav-trigger' },
)

const emit = defineEmits<{
  (e: 'toggle-sidebar'): void
  (e: 'toggle-mobile-nav'): void
  (e: 'toggle-theme'): void
  (e: 'logout'): void
}>()

// ── 悬停展开 / 滚动隐藏 ──
const isHovered = ref(false)
// Popover 打开期间顶栏不能因 mouseleave 收起：否则铃铛被 display:none，弹层会重排到左上角
const notificationOpen = ref(false)
const isScrollHidden = ref(false)
let lastScrollY = 0

function onScroll() {
  const currentScrollY = window.scrollY
  if (currentScrollY > lastScrollY && currentScrollY > 80) {
    isScrollHidden.value = true
  } else {
    isScrollHidden.value = false
  }
  lastScrollY = currentScrollY
}

onMounted(() => {
  lastScrollY = window.scrollY
  window.addEventListener('scroll', onScroll, { passive: true })
})
onUnmounted(() => {
  window.removeEventListener('scroll', onScroll)
})
</script>

<template>
  <header
    class="topbar"
    :class="{ collapsed: !isMobile && !isHovered && !notificationOpen, hidden: !isMobile && isScrollHidden, mobile: isMobile }"
    @mouseenter="isHovered = true"
    @mouseleave="isHovered = false"
  >
    <div class="topbar-left">
      <!-- 桌面：折叠侧边栏；移动端：打开全量导航抽屉（替代侧边栏） -->
      <AppButton
        v-if="isMobile"
        :id="mobileNavTriggerId"
        class="topbar-btn mobile-nav-trigger"
        :aria-label="t('dashboard.mobile.open_nav')"
        aria-haspopup="dialog"
        :aria-expanded="mobileNavOpen"
        aria-controls="mobile-nav-drawer"
        @click="emit('toggle-mobile-nav')"
        size="s"
        type="ghost"
        bare
      >
        <i class="pi pi-bars" />
      </AppButton>
      <AppButton
        v-else
        class="topbar-btn sidebar-toggle"
        @click="emit('toggle-sidebar')"
        :title="sidebarCollapsed ? t('dashboard.header.expand_sidebar') : t('dashboard.header.collapse_sidebar')"
        size="s"
        type="ghost"
        bare
      >
        <i class="pi pi-bars" />
      </AppButton>
      <span class="topbar-brand">PilotStd</span>
      <span class="topbar-title" v-show="isMobile || isHovered">{{ pageTitle }}</span>
    </div>
    <div class="topbar-right" v-show="isMobile || isHovered || notificationOpen">
      <!-- 通知铃铛 -->
      <NotificationBell @popover-show="notificationOpen = true" @popover-hide="notificationOpen = false" />
      <!-- 主题切换 -->
      <AppButton
        class="topbar-btn theme-btn"
        @click="emit('toggle-theme')"
        :title="isDark ? t('dashboard.header.to_light') : t('dashboard.header.to_dark')"
  size="s"
  type="ghost"
  bare
>
        <i :class="isDark ? 'pi pi-sun' : 'pi pi-moon'" />
      </AppButton>
      <!-- 用户信息（移动端隐藏，触屏窄屏下退出/主题/通知已在右侧按钮里） -->
      <span class="user-tag" v-if="username && !isMobile">
        <i class="pi pi-user" />
        <span class="hide-mobile">{{ username }}</span>
      </span>
      <!-- 退出 -->
      <AppButton class="topbar-btn logout-btn" data-testid="user-menu-logout" @click="emit('logout')" :title="t('dashboard.header.logout_title')"
  size="s"
  type="ghost"
  bare
>
        <i class="pi pi-sign-out" />
        <span class="hide-mobile">{{ t('dashboard.header.logout') }}</span>
      </AppButton>
    </div>
  </header>
</template>

<style scoped>
/* ═══════════════════════════════════════════
   顶部导航栏
   ═══════════════════════════════════════════ */
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  /* TODO: [Design Debt] A-52 — 60px 无精确令牌，暂不替换，待定令牌后统一处理 */
  height: 60px;
  padding: 0 var(--space-24);
  /* TODO: [Design Debt] A-52 — rgba(255, 255, 255, 0.8) 无精确令牌，暂不替换，待定令牌后统一处理 */
  background: rgba(255, 255, 255, 0.8);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--border);
  /* TODO: [Design Debt] A-52 — var(--ds-shadow-card) 无精确令牌，暂不替换，待定令牌后统一处理 */
  /* TODO: [Design Debt] 原生阴影与既有 --shadow-* 层级不匹配（半径/扩散/透明度不同），待统一评估（A-52） */
  box-shadow: var(--ds-shadow-card);
  z-index: 100;
  flex-shrink: 0;
  position: sticky;
  top: 0;
}

/* 暗色主题下的顶部导航栏（dark + blue） */
:root[data-theme="dark"] .topbar,
:root[data-theme="blue"] .topbar {
  /* TODO: [Design Debt] A-52 — rgba(30, 41, 59, 0.85) 无精确令牌，暂不替换，待定令牌后统一处理 */
  background: rgba(30, 41, 59, 0.85);
}

.topbar-left {
  display: flex;
  align-items: center;
  gap: var(--space-16);
}

.topbar-right {
  display: flex;
  align-items: center;
  gap: var(--space-8);
}

.topbar-brand {
  font-size: var(--font-size-18);
  font-weight: var(--font-weight-extrabold);
  background: linear-gradient(135deg, var(--primary), var(--primary-hover));
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
  letter-spacing: -0.03em;
}

.topbar-title {
  font-size: var(--font-size-14);
  font-weight: var(--font-weight-medium);
  color: var(--text-secondary);
  padding-left: var(--space-16);
  border-left: 2px solid var(--border);
}

.topbar-btn {
  display: flex;
  align-items: center;
  gap: var(--space-6);
  padding: var(--space-8) var(--space-14);
  background: none;
  border: 1px solid transparent;
  border-radius: var(--radius);
  color: var(--text-secondary);
  cursor: pointer;
  font-size: var(--font-size-13);
  font-weight: var(--font-weight-medium);
  transition: all var(--transition);
  white-space: nowrap;
  position: relative;
  overflow: hidden;
}
.topbar-btn::before {
  content: '';
  position: absolute;
  inset: 0;
  background: var(--selected);
  opacity: 0;
  transition: opacity var(--transition);
}
.topbar-btn:hover::before {
  opacity: 1;
}
.topbar-btn:hover {
  color: var(--text-bright);
  border-color: var(--border);
}
.topbar-btn:active {
  transform: scale(0.96);
}
.topbar-btn i {
  font-size: var(--font-size-16);
  position: relative;
  z-index: 1;
}
.topbar-btn span {
  position: relative;
  z-index: 1;
}

.theme-btn:hover { color: var(--warning); }
.logout-btn:hover { color: var(--danger); }

.user-tag {
  display: flex;
  align-items: center;
  gap: var(--space-8);
  padding: var(--space-6) var(--space-12);
  font-size: var(--font-size-13);
  font-weight: var(--font-weight-medium);
  color: var(--text);
  background: var(--surface-raised);
  border: 1px solid var(--border);
  border-radius: var(--radius);
}
.user-tag i { font-size: var(--font-size-14); color: var(--primary); }

/* 响应式 — 平板/移动端隐藏文字 */
@media (max-width: 1023px) {
  .topbar { padding: 0 var(--space-16); }
  .hide-mobile { display: none; }
}

@media (max-width: 767px) {
  .topbar {
    /* TODO: [Design Debt] A-52 — 56px 无精确令牌，暂不替换，待定令牌后统一处理 */
    height: 56px;
    padding: 0 var(--space-12);
  }
  .topbar-brand { font-size: var(--font-size-16); }
  .topbar-title { font-size: var(--font-size-13); padding-left: var(--space-12); }
  .topbar-btn { padding: var(--space-6) var(--space-10); }
  .topbar-btn i { font-size: var(--font-size-15); }

  /* 移动端顶栏：标题可截断、右侧操作区常显；用户标签已在模板层 !isMobile 隐藏。 */
  .topbar-left { flex: 1; overflow: hidden; gap: var(--space-8); }
  .topbar-title { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
}

/* 触摸设备优化 */
@media (hover: none) and (pointer: coarse) {
  .topbar-btn { padding: var(--space-10) var(--space-14); }
}

/* 顶部栏折叠态：默认收缩至40px */
.topbar.collapsed {
  /* TODO: [Design Debt] A-52 — 40px 无精确令牌，暂不替换，待定令牌后统一处理 */
  height: 40px;
  padding: 0 var(--space-16);
}
.topbar.collapsed .topbar-brand {
  font-size: var(--font-size-15);
}

/* 滚动隐藏：完全滑出视口 */
.topbar.hidden {
  transform: translateY(-100%);
}

.topbar {
  transition: height 0.3s cubic-bezier(0.4, 0, 0.2, 1),
              transform 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}
</style>
