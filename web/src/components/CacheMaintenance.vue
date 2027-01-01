<script setup lang="ts">
/**
 * CacheMaintenance — 运行与维护 → 维护操作：缓存使用量/状态/各表明细与立即清理。
 *
 * 统计与清理属于运行状态/受控操作，已从设置 → 系统拆出；清理仍复用后端
 * `/api/cache/cleanup` 的 admin + 审计约束，前端不新增权限或审计旁路。
 */
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import http from '@/api/http'
import ProgressBar from 'primevue/progressbar'
import Tag from 'primevue/tag'
import AppButton from '@/components/ui/AppButton.vue'
import AppCard from '@/components/ui/AppCard.vue'
import { appToast } from '@/composables/useAppToast'
import type { RouteTag } from '@/types/route-tag'

defineOptions({ name: 'CacheMaintenance' })

interface CacheStats {
  total_size_mb: number
  max_size_mb: number
  auto_cleanup: boolean
  cleanup_ratio: number
  tables: Record<string, Record<string, number>>
}

const props = withDefaults(defineProps<{ routeTag?: RouteTag }>(), { routeTag: '/monitor/tasks' })
const { t } = useI18n()

// 三张缓存表是后端统计响应的固定键，沿用拆分前的展示顺序；表标识是排障元数据，不是界面文案。
const CACHE_TABLES = ['standard_info_cache', 'standard_validity', 'announcement_record'] as const

const stats = ref<CacheStats>({
  total_size_mb: 0, max_size_mb: 50, auto_cleanup: true, cleanup_ratio: 0.1,
  tables: {},
})
const loading = ref(false)
const cleaned = ref(false)

async function loadStats() {
  try {
    const r = await http.get('/cache/stats', { routeTag: props.routeTag })
    stats.value = r.data
  // 统计加载失败时保留初始 0.0/50 MB 或上次统计、不弹 toast（沿用拆分前口径）：
  // 失败没有可回滚的用户操作；管理员可用“刷新统计”重试，页面其余内容不中断。
  } catch {
  }
}

async function triggerCleanup() {
  loading.value = true
  try {
    await http.post('/cache/cleanup')
    cleaned.value = true
    setTimeout(() => cleaned.value = false, 3000)
    await loadStats()
  // NEW-16：清理失败必须提示，否则会留下“清理完成”的假象（拆分前既有口径）。
  } catch (e) {
    appToast.error({ key: 'settings.cache.cleanup_failed', detail: String((e as Error)?.message ?? e) })
  } finally {
    loading.value = false
  }
}

/** 汇总各表记录数 */
function tableRows(table: string): number {
  const row = stats.value.tables[table] || {}
  return Object.values(row).reduce((a, b) => a + b, 0)
}

/** 跨表汇总某一状态的行数 */
function stateCount(state: string): number {
  let total = 0
  for (const row of Object.values(stats.value.tables)) {
    total += row[state] || 0
  }
  return total
}

const sizePercentage = () => {
  // max_size_mb 为 0（异常配置/旧数据）时按 0% 显示，避免除零得到 Infinity/NaN 进度值。
  if (stats.value.max_size_mb === 0) return 0
  return Math.round((stats.value.total_size_mb / stats.value.max_size_mb) * 100)
}

onMounted(loadStats)
</script>

<template>
  <AppCard class="cache-maintenance-card" data-test="cache-maintenance-card">
    <template #title>{{ t('monitor_tasks.cache.title') }}</template>
    <template #subtitle>{{ t('monitor_tasks.cache.subtitle') }}</template>
    <template #content>
      <!-- 状态概览 -->
      <div class="cache-stats-bar">
        <div class="stat-block">
          <span class="stat-label">{{ t('settings.cache.usage') }}</span>
          <span class="stat-value" data-test="cache-usage">{{ stats.total_size_mb.toFixed(1) }} / {{ stats.max_size_mb }} MB</span>
          <ProgressBar :value="sizePercentage()" class="cache-progress" />
        </div>
        <div class="stat-block">
          <span class="stat-label">{{ t('settings.cache.status') }}</span>
          <div class="status-tags">
            <Tag severity="success" :value="t('settings.cache.valid', { n: stateCount('valid') })" />
            <Tag severity="warn" :value="t('settings.cache.stale', { n: stateCount('stale') })" />
            <Tag severity="info" :value="t('settings.cache.refreshing', { n: stateCount('refresh_pending') })" />
          </div>
        </div>
      </div>

      <!-- 各表明细 -->
      <div class="table-detail">
        <div v-for="tbl in CACHE_TABLES" :key="tbl" class="table-row">
          <span class="tbl-name">{{ tbl }}</span>
          <Tag severity="info" :value="t('settings.cache.rows', { n: tableRows(tbl) })" />
          <span v-if="(stats.tables[tbl] || {}).stale" class="stale-hint">
            {{ t('settings.cache.stale_rows', { n: (stats.tables[tbl] || {}).stale }) }}
          </span>
        </div>
      </div>

      <div class="actions">
        <AppButton
          :label="t('settings.cache.cleanup_now')"
          icon="pi pi-trash"
          size="s"
          type="danger"
          :loading="loading"
          data-test="cache-cleanup"
          @click="triggerCleanup"
        />
        <AppButton
          :label="t('settings.cache.refresh_stats')"
          icon="pi pi-refresh"
          @click="loadStats"
          size="s"
          type="secondary"
          outlined
          data-test="cache-refresh"
        />
        <span v-if="cleaned" class="cleaned-hint" data-test="cache-cleaned">{{ t('settings.cache.cleaned') }}</span>
      </div>
    </template>
  </AppCard>
</template>

<style scoped>
.cache-maintenance-card {
  margin-top: var(--space-12);
}
.cache-stats-bar {
  display: flex;
  gap: var(--space-20);
  flex-wrap: wrap;
  margin-bottom: var(--space-16);
}
.stat-block {
  flex: 1;
}
.stat-label {
  font-size: var(--font-size-11);
  color: var(--text-dim);
  text-transform: uppercase;
}
.stat-value {
  font-size: var(--font-size-14);
  font-weight: var(--font-weight-semibold);
  display: block;
  margin: var(--space-2) 0 var(--space-4);
}
.cache-progress {
  height: var(--size-6);
}
.status-tags {
  display: flex;
  gap: var(--space-6);
  flex-wrap: wrap;
  margin-top: var(--space-4);
}
.table-detail {
  margin-bottom: var(--space-16);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: var(--space-10) var(--space-14);
}
.table-row {
  display: flex;
  align-items: center;
  gap: var(--space-8);
  padding: var(--space-4) 0;
}
.table-row + .table-row {
  border-top: 1px solid var(--border-light);
}
.tbl-name {
  font-size: var(--font-size-12);
  font-family: var(--mono);
  color: var(--text);
  flex: 1;
}
.stale-hint {
  font-size: var(--font-size-11);
  color: var(--warning);
  margin-left: var(--space-4);
}
.actions {
  display: flex;
  align-items: center;
  gap: var(--space-8);
  margin-top: var(--space-12);
  flex-wrap: wrap;
}
.cleaned-hint {
  color: var(--success);
  font-size: var(--font-size-12);
}
</style>
