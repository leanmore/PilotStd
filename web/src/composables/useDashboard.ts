/**
 * useDashboard — 仪表盘布局状态（模块级单例）
 *
 * 遵循 useUserPreferences 模式：ref 在模块顶层声明，
 * 所有调用者共享同一实例。HomeView 负责初始化，
 * AppLayout 的悬浮菜单消费 isLocked / availableCards。
 */
import { ref, computed, type Component, markRaw } from 'vue'
import { useAppStore } from '@/stores/app'
import { usePreferencesStore } from '@/stores/preferences'
import { getUserItem, setUserItem, migrateLegacyPreferences } from '@/lib/userStorage'
import StatsCard from '@/components/dashboard/widgets/StatsCard.vue'
import AdapterStatusAnnounceCard from '@/components/dashboard/widgets/AdapterStatusAnnounceCard.vue'
import AdapterStatusQueryCard from '@/components/dashboard/widgets/AdapterStatusQueryCard.vue'
import RecentAnnounceCard from '@/components/dashboard/widgets/RecentAnnounceCard.vue'
import PendingItemsCard from '@/components/dashboard/widgets/PendingItemsCard.vue'
import SystemInfoCard from '@/components/dashboard/widgets/SystemInfoCard.vue'
import QuickActionsCard from '@/components/dashboard/widgets/QuickActionsCard.vue'
import TaskTrendCard from '@/components/dashboard/widgets/TaskTrendCard.vue'
import SystemLogCard from '@/components/dashboard/widgets/SystemLogCard.vue'

// ── 常量 ──
// 卡片标题一律**存 key、渲染期翻译**（模块级表不能在模块作用域求值一次 t()）
const LAYOUT_STORAGE_KEY = 'dashboard_layout'

const CARD_REGISTRY: Record<string, { labelKey: string; titleKey?: string; w: number; h: number }> = {
  stats: { labelKey: 'dashboard.card.stats', w: 4, h: 6 },
  sysInfo: { labelKey: 'dashboard.card.sysInfo', w: 4, h: 6 },
  quickActions: { labelKey: 'dashboard.card.quickActions', w: 4, h: 6 },
  announceAdapter: { labelKey: 'dashboard.card.announceAdapter', w: 6, h: 8 },
  queryAdapter: { labelKey: 'dashboard.card.queryAdapter', titleKey: 'dashboard.card.queryAdapterTitle', w: 8, h: 10 },
  recentAnnounce: { labelKey: 'dashboard.card.recentAnnounce', w: 6, h: 8 },
  pending: { labelKey: 'dashboard.card.pending', w: 6, h: 8 },
  trend: { labelKey: 'dashboard.card.trend', w: 4, h: 8 },
  sysLog: { labelKey: 'dashboard.card.sysLog', w: 8, h: 8 },
}

const COMPONENT_MAP: Record<string, Component> = {
  stats: markRaw(StatsCard),
  sysInfo: markRaw(SystemInfoCard),
  quickActions: markRaw(QuickActionsCard),
  announceAdapter: markRaw(AdapterStatusAnnounceCard),
  queryAdapter: markRaw(AdapterStatusQueryCard),
  recentAnnounce: markRaw(RecentAnnounceCard),
  pending: markRaw(PendingItemsCard),
  trend: markRaw(TaskTrendCard),
  sysLog: markRaw(SystemLogCard),
}

const DEFAULT_LAYOUT = [
  { i: 'stats', x: 0, y: 0, w: 4, h: 6 },
  { i: 'sysInfo', x: 4, y: 0, w: 4, h: 6 },
  { i: 'quickActions', x: 8, y: 0, w: 4, h: 6 },
  { i: 'announceAdapter', x: 0, y: 6, w: 6, h: 8 },
  { i: 'queryAdapter', x: 6, y: 6, w: 8, h: 10 },
]

// ── 模块级共享状态 ──
const layout = ref<any[]>([])
const isLocked = ref(true)

// ── 私有变量 ──
let saveTimer: ReturnType<typeof setTimeout> | null = null
let fetchVersion = 0  // 竞态防护版本号

// ── 计算属性 ──
const availableCards = computed(() => {
  const currentKeys = new Set(layout.value.map((l: any) => l.i))
  return Object.entries(CARD_REGISTRY)
    .filter(([key]) => !currentKeys.has(key))
    .map(([key, val]) => ({ key, labelKey: val.labelKey }))
})

// ── 方法 ──

function hydrateLayout(rawLayout: any[]) {
  return rawLayout
    .map((item: any) => ({
      ...item,
      component: COMPONENT_MAP[item.i],
      titleKey: CARD_REGISTRY[item.i]?.titleKey,
    }))
    .filter((item: any) => item.component)
}

async function fetchLayout() {
  const version = ++fetchVersion
  const store = useAppStore()
  const uid = store.userId

  // 兜底迁移：覆盖"PR-B 部署前已登录用户刷新"场景，幂等无开销
  if (uid) migrateLegacyPreferences(uid)

  // 1. 优先读本地缓存（用户隔离 key）
  let hasLocal = false
  if (uid) {
    const cached = getUserItem(uid, LAYOUT_STORAGE_KEY)
    if (cached) {
      try {
        const parsed = JSON.parse(cached)
        if (Array.isArray(parsed) && parsed.length > 0) {
          layout.value = hydrateLayout(parsed)
          hasLocal = true
        }
      } catch { /* ignore */ }
    }
  }

  // 2. 异步拉取服务器配置（仅成功且有效时才覆盖本地）
  const raw = await usePreferencesStore().getDashboardLayout('/')
  if (fetchVersion !== version) return  // 期间又发起了新加载时丢弃旧响应，避免旧用户布局覆盖当前界面
  if (Array.isArray(raw) && raw.length > 0) {
    layout.value = hydrateLayout(raw)
    if (uid) setUserItem(uid, LAYOUT_STORAGE_KEY, JSON.stringify(raw))
    return
  }

  // 3. 无任何数据 → 默认布局
  if (!hasLocal) resetLayout()
}

async function saveLayoutToServer(newLayout?: any[]) {
  const source = newLayout || layout.value
  const payload = source.map(({ i, x, y, w, h }: any) => ({ i, x, y, w, h }))

  // 先写本地缓存（用户隔离），server 失败不影响本地持久化
  const store = useAppStore()
  if (store.userId) {
    setUserItem(store.userId, LAYOUT_STORAGE_KEY, JSON.stringify(payload))
  }

  const ok = await usePreferencesStore().setDashboardLayout(payload)
  if (!ok) console.warn('布局保存到服务器失败，已保留本地缓存') // i18n-allow: 开发者日志：布局保存失败后已降级为本地缓存
}

function handleLayoutUpdated(newLayout: any[]) {
  if (saveTimer) clearTimeout(saveTimer)
  saveTimer = setTimeout(() => saveLayoutToServer(newLayout), 500)
}

function toggleLayoutLock() {
  isLocked.value = !isLocked.value
  if (isLocked.value) saveLayoutToServer()
}

function addCard(key: string) {
  const meta = CARD_REGISTRY[key]
  if (!meta) return
  layout.value.push({
    i: key, x: 0, y: 0, w: meta.w, h: meta.h,
    component: COMPONENT_MAP[key],
    titleKey: meta.titleKey,
  })
}

function removeCard(key: string) {
  layout.value = layout.value.filter((item: any) => item.i !== key)
}

function resetLayout() {
  layout.value = hydrateLayout(JSON.parse(JSON.stringify(DEFAULT_LAYOUT)))
}

// ── 导出 ──
export function useDashboard() {
  return {
    layout,
    isLocked,
    availableCards,
    fetchLayout,
    toggleLayoutLock,
    addCard,
    removeCard,
    resetLayout,
    hydrateLayout,
    handleLayoutUpdated,
    saveLayoutToServer,
  }
}
