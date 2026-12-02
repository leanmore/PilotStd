<script setup lang="ts">
defineOptions({ name: 'PendingItemsCard' })
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import http from '@/api/http'
import AppButton from '@/components/ui/AppButton.vue'

const { t } = useI18n()
const router = useRouter()

/** 行内唯一需要的字段；`in_local_index` / `source_known` 是 0.255.0 起后端读侧计算字段。 */
interface PendingItem {
  id: number
  standard_number: string
  standard_name?: string
  status?: string
  source_site?: string
  /** 来源站点是否已知（后端按 `source_site` 是否为空计算，旧后端缺省时本地兜底） */
  source_known?: boolean
  /** 该标准号在 `file_index` 是否已有同号文件（后端按 data_reconcile 同口径计算） */
  in_local_index?: boolean
  reason_key?: string
  age_days?: number
}

/** 卡片只显示前 6 条；总数由后端 `total` 给出（不能拿 items.length 当总数）。 */
const PAGE_SIZE = 6
/** 活数据轮询周期（页面不可见时暂停，卸载时清理）。 */
const POLL_MS = 30000

const items = ref<PendingItem[]>([])
const total = ref(0)
const loading = ref(true)
// 2026-11-25 修复（D-1）：原实现只有 `finally` 没有 `catch`，接口失败时 items 为空 +
// loading=false → 渲染「全部处理完毕」，把网络/后端故障谎报成"没有待办"。
// 0.255.0：失败时**保留上次数据**并给错误提示（首次失败才显示整卡错误态）。
const error = ref(false)
const hasLoaded = ref(false)

let timer: ReturnType<typeof setInterval> | null = null

/** 来源标签：未知来源不再兜底成 `STD`（`STD` 会被误读成来源站），改走三语文案。 */
function sourceLabel(item: PendingItem): string {
  const known = item.source_known ?? !!item.source_site
  return known && item.source_site ? item.source_site : t('dashboard.pending.source_unknown')
}

function openPending() {
  router.push('/pending')
}

async function load() {
  error.value = false
  // 首屏才显示 loading；轮询刷新静默进行，避免列表闪烁
  if (!hasLoaded.value) loading.value = true
  try {
    const r = await http.get('/pending', { params: { limit: PAGE_SIZE }, routeTag: '/' })
    // 路由切换时在途请求被 AbortController 取消 → 响应拦截器 resolve(null)，静默忽略
    if (!r) return
    const rows: PendingItem[] = r.data.items || []
    // 后端已按 limit 裁剪；这里再兜底一次，防止旧后端忽略 limit 时把整表塞进卡片。
    // `total` 用旧后端时的全量条数兜底（不能拿裁剪后的 items.length 当总数）。
    items.value = rows.slice(0, PAGE_SIZE)
    total.value = r.data.total ?? rows.length
    hasLoaded.value = true
  } catch {
    error.value = true
  } finally {
    loading.value = false
  }
}

function stopPolling() {
  if (timer) { clearInterval(timer); timer = null }
}

function startPolling() {
  if (timer) return
  timer = setInterval(() => {
    if (document.visibilityState === 'visible') load()
  }, POLL_MS)
}

/** 页面隐藏时暂停轮询（省流量/后端压力），回到前台立即刷新并恢复轮询。 */
function onVisibilityChange() {
  if (document.visibilityState === 'visible') {
    load()
    startPolling()
  } else {
    stopPolling()
  }
}

onMounted(() => {
  load()
  startPolling()
  document.addEventListener('visibilitychange', onVisibilityChange)
})

onBeforeUnmount(() => {
  stopPolling()
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
</script>

<template>
  <div class="root">
    <div class="header">
      <div class="header-left">
        <div class="header-icon"><i class="pi pi-clock" /></div>
        <div>
          <div class="header-title">{{ t('dashboard.card.pending') }}</div>
          <div class="header-sub">{{ t('dashboard.pending.total', { n: total }) }}</div>
        </div>
      </div>
    </div>

    <div v-if="error && !items.length" class="empty">
      <i class="pi pi-exclamation-triangle" style="font-size: var(--font-size-24); color: var(--danger); margin-bottom: var(--space-8);" />
      <span>{{ t('dashboard.common.load_failed') }}</span>
      <AppButton :label="t('common.retry')" size="s" type="ghost" class="retry-link" @click="load" />
    </div>

    <div v-else-if="!items.length && !loading" class="empty">
      <i class="pi pi-check-circle" style="font-size: var(--font-size-24); color: var(--success); margin-bottom: var(--space-8);" />
      <span>{{ t('dashboard.pending.all_done') }}</span>
    </div>

    <div v-else class="list">
      <!-- 刷新失败但仍有上次数据：保留列表 + 顶部提示（不把故障渲染成空态） -->
      <div v-if="error" class="refresh-error">
        <i class="pi pi-exclamation-triangle refresh-error-icon" />
        <span>{{ t('dashboard.pending.refresh_failed') }}</span>
        <AppButton :label="t('common.retry')" size="s" type="ghost" class="retry-link" @click="load" />
      </div>
      <div
        v-for="item in items"
        :key="item.id"
        class="row"
        role="button"
        tabindex="0"
        @click="openPending"
        @keydown.enter="openPending"
        @keydown.space.prevent="openPending"
      >
        <div class="row-tags">
          <div class="row-tag" :class="{ unknown: !(item.source_known ?? !!item.source_site) }">{{ sourceLabel(item) }}</div>
          <div v-if="item.in_local_index" class="row-badge">{{ t('dashboard.pending.local_exists') }}</div>
        </div>
        <div class="row-info">
          <div class="row-name">{{ item.standard_number }}</div>
          <div class="row-date">{{ item.standard_name || '' }}</div>
        </div>
        <i class="pi pi-chevron-right row-arrow" />
      </div>
      <div v-if="total > items.length" class="more">{{ t('dashboard.pending.more', { n: total - items.length }) }}</div>
    </div>
  </div>
</template>

<style scoped>
.root {
  height: 100%; box-sizing: border-box; padding: var(--space-14);
  background: linear-gradient(135deg, var(--surface), var(--surface-raised));
  border: 1px solid var(--border); border-radius: var(--radius-lg);
  display: flex; flex-direction: column; gap: var(--space-10);
}
.header { display: flex; align-items: center; justify-content: space-between; }
.header-left { display: flex; align-items: center; gap: var(--space-10); }
.header-icon {
  width: 34px; height: var(--icon-tile-md); border-radius: var(--radius-sm); background: var(--danger-bg);
  display: flex; align-items: center; justify-content: center; color: var(--danger); font-size: var(--font-size-16);
}
.header-title { font-size: var(--font-size-13); font-weight: var(--font-weight-bold); color: var(--text-heading); }
.header-sub { font-size: var(--font-size-10); color: var(--text-dim); }

.list { flex: 1; display: flex; flex-direction: column; gap: var(--space-6); overflow-y: auto; }
.row {
  display: flex; align-items: center; gap: var(--space-10); padding: var(--space-10) var(--space-12);
  background: var(--surface); border: 1px solid var(--border-light); border-radius: var(--radius);
  transition: all var(--transition); cursor: pointer;
}
.row:hover { border-color: var(--primary-border); background: var(--primary-bg); }
.row:focus-visible { outline: 2px solid var(--primary); outline-offset: var(--space-2); }
.row-tags { display: flex; flex-direction: column; gap: var(--space-2); align-items: flex-start; }
.row-tag {
  padding: var(--space-2) var(--space-6); border-radius: var(--ds-radius-xs); font-size: var(--font-size-9); font-weight: var(--font-weight-bold); font-family: var(--mono);
  background: var(--warning-bg); color: var(--warning); flex-shrink: 0;
}
/* 来源未知 ≠ 来源站：用中性色，避免与「站点标签」混淆 */
.row-tag.unknown { background: var(--surface-raised); color: var(--text-dim); }
/* 「本地已有」：只读计算字段（in_local_index），不是数据变更 */
.row-badge {
  padding: var(--space-2) var(--space-6); border-radius: var(--ds-radius-xs); font-size: var(--font-size-9);
  font-weight: var(--font-weight-bold); background: var(--success-bg); color: var(--success);
}
.row-info { flex: 1; min-width: 0; }
.row-name { font-size: var(--font-size-12); font-weight: var(--font-weight-semibold); color: var(--text-heading); font-family: var(--mono); display: block; }
.row-date {
  font-size: var(--font-size-11); color: var(--text-dim); margin-top: var(--space-2);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.row-arrow { font-size: var(--font-size-10); color: var(--text-dim); flex-shrink: 0; }
.more { font-size: var(--font-size-11); color: var(--text-dim); text-align: center; padding-top: var(--space-4); }
.refresh-error {
  display: flex; align-items: center; gap: var(--space-6); padding: var(--space-4) var(--space-8);
  background: var(--danger-bg); border-radius: var(--radius-sm); font-size: var(--font-size-11); color: var(--danger);
}
.refresh-error-icon { font-size: var(--font-size-10); }
.empty { color: var(--text-dim); font-size: var(--font-size-12); text-align: center; padding: var(--space-30) 0; flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; }
</style>
