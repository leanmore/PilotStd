<script setup lang="ts">
defineOptions({ name: 'StandardsStatusView' })
import { ref, onMounted, watch, computed } from 'vue'
import { useI18n } from 'vue-i18n'
import Tag from 'primevue/tag'
import Message from 'primevue/message'
import Column from 'primevue/column'
import { getStandardsStats, getStandardsStatus, clearStandardsStatusCache, type StandardStatusItem , type StandardStats } from '@/api/standards'
import { STD_STATUS_FILTER, severityOfStatusKey } from '@/utils/stdStatus'
import { getItem, setItem } from '@/lib/storage'
import { useIncrementalScroll, type PaginatedResult } from '@/composables/useIncrementalScroll'
import TableLoadFooter from '@/components/TableLoadFooter.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppInput from '@/components/ui/AppInput.vue'
import AppSelect from '@/components/ui/AppSelect.vue'
import AppTable from '@/components/ui/AppTable.vue'
import PageContainer from '@/components/ui/PageContainer.vue'
import AppCard from '@/components/ui/AppCard.vue'

const MAX_SIZE = 100

const stats = ref<StandardStats>({ active: 0, inactive: 0, upcoming: 0, unknown: 0 })
const allItems = ref<StandardStatusItem[]>([])
const total = ref(0)
const loading = ref(false)
const errMsg = ref('')

const filterStatus = ref<string | null>(null)
const filterStandardNo = ref('')
const filterName = ref('')

function loadFilters() {
  try {
    const raw = getItem('standards_filters')
    if (raw) {
      const f = JSON.parse(raw)
      filterStatus.value = f.s ?? null
      filterStandardNo.value = f.n ?? ''
      filterName.value = f.m ?? ''
    }
  } catch { /* ignore */ }
}

function saveFilters() {
  setItem('standards_filters', JSON.stringify({
    s: filterStatus.value, n: filterStandardNo.value, m: filterName.value,
  }))
}

// 筛选条件变化时持久化 + 清除缓存 + 重新加载（分页模式重拉第一页；降级模式走全量）
watch([filterStatus, filterStandardNo, filterName], () => {
  saveFilters()
  clearStandardsStatusCache()
  if (usePaginated) {
    reloadRecords()
  } else {
    loadList()
  }
})

const { t } = useI18n()

const statusOptions = computed(() => [
  { label: t('standards.status.all'), value: null },
  // value 是提交给后端的**英文状态键**（后端 resolve_status_filter 兼容历史中文值，
  // 老书签里的中文过滤参数仍有效）；只有 label 走 i18n
  { label: t('standards.status.current'), value: STD_STATUS_FILTER.current },
  { label: t('standards.status.abolished'), value: STD_STATUS_FILTER.abolished },
  { label: t('standards.status.unknown'), value: STD_STATUS_FILTER.unknown },
])

// 状态样式只比较后端给的英文键（status_key），与界面语言无关
function statusSeverity(key: string | undefined): 'success' | 'danger' | 'info' | 'secondary' {
  return severityOfStatusKey(key, 'info') as 'success' | 'danger' | 'info' | 'secondary'
}

async function loadStats() {
  try {
    stats.value = await getStandardsStats('/standards-status')
  } catch { /* 统计失败不影响列表 */ }
}

// 增量滚动控制（方案 C：IntersectionObserver 监听哨兵元素）
// Phase 2 分页化：VITE_USE_PAGINATED_RECORDS_API=true 时走分页端点，否则全量前端分片
const usePaginated = import.meta.env.VITE_USE_PAGINATED_RECORDS_API === 'true'
const sentinel = ref<HTMLElement | null>(null)

/** 分页模式 fetcher：包装 /standards-status 为 PaginatedResult 结构 */
async function fetchStandardsPage(page: number, pageSize: number): Promise<PaginatedResult> {
  const r = await getStandardsStatus({
    page,
    page_size: pageSize,
    status: filterStatus.value || undefined,
    standard_no: filterStandardNo.value || undefined,
    name: filterName.value || undefined,
  }, '/standards-status')
  total.value = r.total // 分页模式同步总条数（降级模式由 loadList 设置）
  return {
    items: r.items,
    total: r.total,
    page,
    pageSize,
    hasMore: page * pageSize < r.total,
  }
}

const {
  displayRecords,
  isLoadingMore,
  showLoadAllButton,
  loadAllRemaining,
  reload: reloadRecords,
} = useIncrementalScroll(usePaginated ? fetchStandardsPage : allItems, sentinel)

async function loadList() {
  if (usePaginated) return // 分页模式：数据由 useIncrementalScroll 的 fetcher 按页拉取
  loading.value = true
  errMsg.value = ''
  try {
    const r = await getStandardsStatus({
      page: 1,
      page_size: MAX_SIZE,
      status: filterStatus.value || undefined,
      standard_no: filterStandardNo.value || undefined,
      name: filterName.value || undefined,
    }, '/standards-status')
    allItems.value = r.items
    total.value = r.total
  } catch (e: any) {
    // FastAPI 422 校验错误在 detail 数组而非 error 字段，需优先解析 detail[0].msg
    errMsg.value = e.response?.data?.detail?.[0]?.msg
      || e.response?.data?.error
      || t('standards.load_failed')
  } finally {
    loading.value = false
  }
}

function onSearch() {
  // 2026-11-25 修复（D-6）：分页模式下 loadList 直接 return，导致「查询」按钮无效；
  // 分页模式应走 useIncrementalScroll 的 reload（用当前筛选重拉第一页）。
  if (usePaginated) {
    reloadRecords()
    return
  }
  loadList()
}

function onRefresh() {
  clearStandardsStatusCache()
  if (usePaginated) {
    reloadRecords()
    return
  }
  loadList()
}

onMounted(() => {
  loadFilters()
  loadStats()
  loadList()
})
</script>

<template>
  <PageContainer class="standards-status-view" :max-width="1000" :title="t('standards.title')">

    <div class="stats-row">
      <AppCard class="stat-card active">
        <template #content>
          <div class="stat-num">{{ stats.active }}</div>
          <div class="stat-label">📗 {{ t('standards.status.current') }}</div>
        </template>
      </AppCard>
      <AppCard class="stat-card inactive">
        <template #content>
          <div class="stat-num">{{ stats.inactive }}</div>
          <div class="stat-label">📕 {{ t('standards.status.abolished') }}</div>
        </template>
      </AppCard>
      <AppCard class="stat-card upcoming">
        <template #content>
          <div class="stat-num">{{ stats.upcoming ?? 0 }}</div>
          <div class="stat-label">📘 {{ t('standards.status.upcoming') }}</div>
        </template>
      </AppCard>
      <AppCard class="stat-card unknown">
        <template #content>
          <div class="stat-num">{{ stats.unknown }}</div>
          <div class="stat-label">⚪ {{ t('standards.status.unknown') }}</div>
        </template>
      </AppCard>
    </div>

    <AppCard class="section">
      <template #content>
        <div class="filter-row">
          <div class="filter-item">
            <label>{{ t('standards.filter_status') }}</label>
            <AppSelect v-model="filterStatus" :options="statusOptions" optionLabel="label" optionValue="value" />
          </div>
          <div class="filter-item">
            <label>{{ t('standards.filter_standard_no') }}</label>
            <AppInput v-model="filterStandardNo" :placeholder="t('standards.filter_standard_no_ph')" />
          </div>
          <div class="filter-item">
            <label>{{ t('standards.filter_name') }}</label>
            <AppInput v-model="filterName" :placeholder="t('standards.filter_name_ph')" />
          </div>
          <div class="filter-actions">
<AppButton
              icon="pi pi-search"
              :label="t('standards.search')"
              @click="onSearch"
              size="s"
              type="secondary"
            />
<AppButton
              icon="pi pi-refresh"
              :label="t('standards.refresh')"
              @click="onRefresh"
              size="s"
              type="secondary"
            />
          </div>
        </div>
      </template>
    </AppCard>

    <AppCard class="section">
      <template #content>
        <Message v-if="errMsg" severity="error" :closable="false">{{ errMsg }}</Message>

        <div class="table-meta">
          <span>{{ t('standards.total', { n: total }) }}</span>
          <span v-if="displayRecords.length > 0 && displayRecords.length < total">
            {{ t('standards.shown', { shown: displayRecords.length, total }) }}
          </span>
        </div>

        <AppTable
          :value="displayRecords"
          :loading="loading"
          stripedRows
          size="small"
          dataKey="id"
        >
          <Column field="standard_number" :header="t('standards.col_standard_number')" style="min-width: 12rem">
            <template #body="{ data }">
              <strong>{{ data.standard_number }}</strong>
            </template>
          </Column>
          <Column field="std_name" :header="t('standards.col_std_name')" style="min-width: 18rem">
            <template #body="{ data }">
              {{ data.std_name || '—' }}
            </template>
          </Column>
          <Column field="status" :header="t('standards.col_status')" style="width: 8rem">
            <template #body="{ data }">
              <Tag :severity="statusSeverity(data.status_key)" :value="data.status" />
            </template>
          </Column>
          <Column field="last_checked_at" :header="t('standards.col_last_checked')" style="width: 10rem">
            <template #body="{ data }">
              {{ data.last_checked_at ? data.last_checked_at.substring(0, 10) : '—' }}
            </template>
          </Column>
          <Column field="check_count" :header="t('standards.col_check_count')" style="width: 6rem; text-align: right" />
        </AppTable>

        <p v-if="!loading && displayRecords.length === 0" class="empty">{{ t('standards.empty') }}</p>

        <TableLoadFooter
          v-if="total > 0"
          :displayed="displayRecords.length"
          :total="usePaginated ? total : Math.min(total, MAX_SIZE)"
          :is-loading="isLoadingMore"
          :show-load-all-button="showLoadAllButton"
          @load-all="loadAllRemaining"
        />
        <!-- 滚动加载哨兵：进入视口前 100px 触发下一批加载（方案 C，不占视觉空间） -->
        <div ref="sentinel" class="scroll-sentinel" style="height: 1px; opacity: 0;" aria-hidden="true" />
      </template>
    </AppCard>
  </PageContainer>
</template>

<style scoped>
.stats-row { display: grid; grid-template-columns: repeat(4, 1fr); gap: var(--space-16); margin-bottom: var(--space-16); }
.stat-card { text-align: center; }
.stat-card.active { border-left: 4px solid var(--success); }
.stat-card.inactive { border-left: 4px solid var(--danger); }
.stat-card.unknown { border-left: 4px solid var(--text-dim); }
.stat-card.upcoming { border-left: 4px solid var(--info); }
.stat-num { font-size: var(--font-size-28); font-weight: var(--font-weight-bold); }
.stat-label { font-size: var(--font-size-13); color: var(--text-dim); margin-top: var(--space-4); }
.section { margin-bottom: var(--space-16); }
.filter-row { display: flex; flex-wrap: wrap; gap: var(--space-12); align-items: flex-end; }
.filter-item { display: flex; flex-direction: column; gap: var(--space-4); min-width: 140px; }
.filter-item label { font-size: var(--font-size-12); font-weight: var(--font-weight-medium); color: var(--text-secondary); }
.filter-actions { display: flex; gap: var(--space-8); align-items: flex-end; padding-bottom: var(--space-1); }
.table-meta { display: flex; justify-content: space-between; font-size: var(--font-size-13); color: var(--text-secondary); margin-bottom: var(--space-10); }
.empty { color: var(--text-dim); font-size: var(--font-size-14); padding: var(--space-20) 0; }
</style>
