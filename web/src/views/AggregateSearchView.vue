<script setup lang="ts">
defineOptions({ name: 'AggregateSearchView' })
// AggregateSearchView.vue — 全局聚合搜索 P2 前端聚合页
//
// 后端：GET /api/query/aggregate?query=...&max_sites=6（v0.211.0 起存在）。
// 交互（docs/plans/2026-11-26-global-aggregate-search-plan.md §4）：
//   - 搜索框（标准号或关键词）+ 搜索按钮，回车立即检索；
//   - 默认「合并列表」：标准号 / 名称 / 状态标签 / 置信度徽标 / 来源站 chips；
//   - 可切换「按站点分组」；
//   - 失败可见：N 个站点暂不可用，展开逐站 error（不谎报为空）；
//   - 未启用（409）：内联说明，不弹错误提示；加载态用 AppLoading 骨架屏。
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Tag from 'primevue/tag'
import { getAggregateSearch } from '@/api/queryAggregate'
import { getDownloadCapabilities } from '@/api/downloadCapabilities'
import { getApiErrorMessage } from '@/api/http'
import type { AggregateItem, AggregateResponse, DownloadCapability } from '@/types/api'
import { severityOfStatusKey } from '@/utils/stdStatus'
import { useAppToast } from '@/composables/useAppToast'
import AppButton from '@/components/ui/AppButton.vue'
import AppCard from '@/components/ui/AppCard.vue'
import AppInput from '@/components/ui/AppInput.vue'
import AppLoading from '@/components/ui/AppLoading.vue'
import AppSelectButton from '@/components/ui/AppSelectButton.vue'
import PageContainer from '@/components/ui/PageContainer.vue'
import DownloadCapabilityTag from '@/components/DownloadCapabilityTag.vue'
import AggregateRankReason from '@/components/AggregateRankReason.vue'

/** 候选站点上限：与后端 query.aggregate.max_sites 默认一致 */
const MAX_SITES = 6
const ROUTE_TAG = '/aggregate' as const

/** 视图模式：合并列表（默认）/ 按站点分组 */
type ViewMode = 'merged' | 'grouped'
/** Tag 支持的语义色（与 severityOfStatusKey 的返回口径一致） */
type TagSeverity = 'success' | 'info' | 'warn' | 'danger' | 'secondary'

/** status_key → i18n key（bilingual 展示；semantic 颜色仍由 stdStatus 唯一事实源决定） */
const STATUS_LABEL_KEY: Record<string, string> = {
  active: 'aggregate_search.status.active',
  upcoming: 'aggregate_search.status.upcoming',
  withdrawn: 'aggregate_search.status.withdrawn',
  superseded: 'aggregate_search.status.superseded',
  voided: 'aggregate_search.status.voided',
  expired: 'aggregate_search.status.expired',
  pending: 'aggregate_search.status.pending',
  unknown: 'aggregate_search.status.unknown',
}

const { t } = useI18n()
const notify = useAppToast()

const query = ref('')
const loading = ref(false)
const disabled = ref(false)
const failedExpanded = ref(false)
const viewMode = ref<ViewMode>('merged')
const result = ref<AggregateResponse | null>(null)
/** 标准号 → 下载能力（搜索后批量标注；接口失败时为空，不渲染徽标） */
const capabilities = ref<Record<string, DownloadCapability>>({})

const viewOptions = computed(() => [
  { label: t('aggregate_search.view_merged'), value: 'merged' },
  { label: t('aggregate_search.view_grouped'), value: 'grouped' },
])

const items = computed<AggregateItem[]>(() => result.value?.items ?? [])
const sites = computed(() => result.value?.sites ?? [])
const failedSites = computed(() => sites.value.filter(s => !s.ok))
/** 按站点分组：同一标准可命中多站，会在每个命中站点的分组里各出现一次 */
const groupedSites = computed(() =>
  sites.value.map(site => ({
    site,
    items: items.value.filter(item => item.sources.includes(site.site)),
  })),
)

/** 状态展示文案：优先按 status_key 走 i18n，未知键回退后端数据值 */
function statusText(item: AggregateItem): string {
  const key = STATUS_LABEL_KEY[item.status_key]
  if (key) return t(key)
  return item.status || t('aggregate_search.status.unknown')
}

/** 状态颜色：复用 stdStatus 的语义分级（未知键默认灰） */
function statusSeverity(item: AggregateItem): TagSeverity {
  return severityOfStatusKey(item.status_key) as TagSeverity
}

/** 置信度文案：精确 / 关键词；后端若新增其它值则回显原值 */
function confidenceText(item: AggregateItem): string {
  if (item.confidence === 'exact') return t('aggregate_search.confidence.exact')
  if (item.confidence === 'keyword') return t('aggregate_search.confidence.keyword')
  return item.confidence
}

function confidenceSeverity(item: AggregateItem): TagSeverity {
  return item.confidence === 'exact' ? 'success' : 'info'
}

/** 视图切换：AppSelectButton 的 emit 是 unknown，这里显式收窄 */
function onViewModeChange(value: unknown): void {
  if (value === 'merged' || value === 'grouped') viewMode.value = value
}

/** 409 = 聚合搜索未启用（明确提示，不是业务错误弹窗） */
function isDisabledError(err: unknown): boolean {
  return (err as { response?: { status?: number } } | undefined)?.response?.status === 409
}

/** 批量标注结果行的下载能力；失败只清空徽标，绝不打断搜索主流程（辅助信息降级） */
async function loadCapabilities(list: AggregateItem[]): Promise<void> {
  if (!list.length) return
  try {
    const data = await getDownloadCapabilities(
      list.map(item => item.standard_number),
      ROUTE_TAG,
      list.map(item => item.sources[0] ?? ''),
    )
    capabilities.value = data?.capabilities ?? {}
  } catch {
    capabilities.value = {}
  }
}

async function runSearch(): Promise<void> {
  const keyword = query.value.trim()
  if (!keyword || loading.value) return
  loading.value = true
  disabled.value = false
  failedExpanded.value = false
  capabilities.value = {}
  try {
    const data = await getAggregateSearch(keyword, MAX_SITES, ROUTE_TAG)
    // 请求被路由切换取消时拦截器返回 null：直接忽略，不当作结果/错误
    if (!data) return
    result.value = data
    void loadCapabilities(data.items)
  } catch (err) {
    if (isDisabledError(err)) {
      disabled.value = true
      result.value = null
      return
    }
    result.value = null
    notify.error({ key: 'aggregate_search.search_failed', detail: getApiErrorMessage(err) })
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <PageContainer :max-width="1000" :title="t('aggregate_search.title')" :subtitle="t('aggregate_search.subtitle')">
    <AppCard class="search-card">
      <template #content>
        <div class="search-row agg-search-row">
          <AppInput
            v-model="query"
            class="search-input"
            :placeholder="t('aggregate_search.placeholder')"
            :disabled="loading"
            enterkeyhint="search"
            autocomplete="off"
            @keyup.enter="runSearch"
          />
          <AppButton
            icon="pi pi-search"
            :label="t('aggregate_search.search')"
            size="m"
            type="primary"
            :loading="loading"
            :disabled="!query.trim()"
            @click="runSearch"
          />
        </div>
      </template>
    </AppCard>

    <!-- 加载态：列表首屏用骨架屏（DS 统一 AppLoading，禁止 ProgressSpinner） -->
    <AppLoading
      v-if="loading"
      class="section"
      variant="skeleton"
      :rows="4"
      :label="t('aggregate_search.searching')"
    />

    <!-- 409：后端默认关闭聚合搜索（query.aggregate.enabled=false） -->
    <AppCard v-else-if="disabled" class="section agg-disabled">
      <template #content>
        <h3 class="state-title">{{ t('aggregate_search.disabled_title') }}</h3>
        <p class="state-hint">{{ t('aggregate_search.disabled_hint') }}</p>
        <AppButton
          icon="pi pi-refresh"
          :label="t('aggregate_search.search')"
          size="s"
          type="secondary"
          @click="runSearch"
        />
      </template>
    </AppCard>

    <template v-else-if="result">
      <div class="toolbar">
        <div class="agg-summary">
          {{
            t('aggregate_search.summary', {
              items: result.stats.items,
              ok: result.stats.sites_ok,
              total: result.stats.sites_total,
              ms: result.elapsed_ms,
            })
          }}
        </div>
        <AppSelectButton
          :model-value="viewMode"
          :options="viewOptions"
          option-label="label"
          option-value="value"
          size="s"
          @update:model-value="onViewModeChange"
        />
      </div>

      <!-- 失败可见：先给计数，再按需展开逐站 error（不把失败站点藏成「无结果」） -->
      <AppButton
        v-if="failedSites.length"
        class="agg-sites-failed"
        icon="pi pi-exclamation-triangle"
        :label="t('aggregate_search.sites_failed', { n: failedSites.length })"
        size="s"
        type="ghost"
        @click="failedExpanded = !failedExpanded"
      />
      <div v-if="failedSites.length && failedExpanded" class="agg-site-errors">
        <div v-for="site in failedSites" :key="site.site" class="agg-site-error">
          <strong>{{ site.site }}</strong>
          <span class="agg-site-error-text">{{ site.error || '-' }}</span>
          <span class="agg-site-elapsed">{{ t('aggregate_search.site_elapsed', { ms: site.elapsed_ms }) }}</span>
        </div>
      </div>

      <!-- 默认视图：合并去重后的列表 -->
      <div v-if="viewMode === 'merged'" class="agg-list">
        <AppCard v-for="item in items" :key="item.standard_number" class="agg-item">
          <template #content>
            <div class="agg-item-head">
              <strong class="agg-number">{{ item.standard_number }}</strong>
              <Tag class="agg-status" :severity="statusSeverity(item)" :value="statusText(item)" />
              <Tag class="agg-confidence" :severity="confidenceSeverity(item)" :value="confidenceText(item)" />
              <DownloadCapabilityTag :capability="capabilities[item.standard_number]" />
              <AggregateRankReason :reason="item.rank_reason" :score="item.rank_score" />
            </div>
            <p v-if="item.standard_name" class="agg-name">{{ item.standard_name }}</p>
            <div class="agg-sources">
              <span class="agg-sources-label">{{ t('aggregate_search.sources') }}</span>
              <span v-for="source in item.sources" :key="source" class="agg-source">{{ source }}</span>
            </div>
          </template>
        </AppCard>
        <div v-if="!items.length" class="agg-empty">
          <p class="state-title">{{ t('aggregate_search.empty') }}</p>
          <p class="state-hint">{{ t('aggregate_search.empty_hint') }}</p>
        </div>
      </div>

      <!-- 按站点分组视图：保留每站命中明细，方便判断「去哪个站看详情/下载」 -->
      <div v-else class="agg-groups">
        <AppCard v-for="group in groupedSites" :key="group.site.site" class="agg-group">
          <template #title>
            <div class="agg-group-head">
              <strong class="agg-number">{{ group.site.site }}</strong>
              <Tag v-if="!group.site.ok" severity="danger" :value="t('aggregate_search.site_unavailable')" />
              <Tag v-else severity="secondary" :value="t('aggregate_search.site_items', { n: group.items.length })" />
            </div>
          </template>
          <template #content>
            <div v-if="!group.site.ok" class="agg-group-error">{{ group.site.error || '-' }}</div>
            <template v-else>
              <div v-for="item in group.items" :key="item.standard_number" class="agg-group-item">
                <strong class="agg-number">{{ item.standard_number }}</strong>
                <span class="agg-name">{{ item.standard_name }}</span>
                <Tag class="agg-status" :severity="statusSeverity(item)" :value="statusText(item)" />
                <DownloadCapabilityTag :capability="capabilities[item.standard_number]" />
                <AggregateRankReason :reason="item.rank_reason" :score="item.rank_score" />
              </div>
              <div v-if="!group.items.length" class="agg-group-empty">{{ t('aggregate_search.group_empty') }}</div>
            </template>
          </template>
        </AppCard>
      </div>
    </template>
  </PageContainer>
</template>

<style scoped>
.search-card {
  margin-bottom: var(--space-16);
}
.search-row {
  display: flex;
  align-items: center;
  gap: var(--space-12);
}
.search-input {
  flex: 1;
}
.section {
  margin-bottom: var(--space-16);
}
.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-12);
  margin-bottom: var(--space-12);
}
.agg-summary {
  color: var(--text-secondary);
  font-size: var(--font-size-13);
}
.agg-sites-failed {
  margin-bottom: var(--space-12);
}
.agg-site-errors {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
  padding: var(--space-12) var(--space-16);
  margin-bottom: var(--space-12);
  background: var(--surface-raised);
  border: 1px solid var(--border);
  border-radius: var(--ds-radius-md);
}
.agg-site-error {
  color: var(--danger);
  font-size: var(--font-size-12);
}
.agg-site-error strong {
  color: var(--text-heading);
}
.agg-site-error-text {
  margin-left: var(--space-8);
}
.agg-site-elapsed {
  margin-left: var(--space-8);
  color: var(--text-dim);
}
.agg-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-12);
}
.agg-item-head,
.agg-group-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-8);
}
.agg-number {
  color: var(--text-heading);
  font-size: var(--font-size-15);
}
.agg-name {
  margin: var(--space-8) 0 0;
  color: var(--text-secondary);
  font-size: var(--font-size-13);
}
.agg-sources {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-6);
  margin-top: var(--space-10);
}
.agg-sources-label {
  color: var(--text-dim);
  font-size: var(--font-size-12);
}
.agg-source {
  padding: var(--space-2) var(--space-8);
  background: var(--surface-raised);
  border: 1px solid var(--border);
  border-radius: var(--ds-radius-sm);
  color: var(--text-secondary);
  font-size: var(--font-size-12);
}
.agg-groups {
  display: flex;
  flex-direction: column;
  gap: var(--space-12);
}
.agg-group-item {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-8);
  padding: var(--space-8) 0;
}
.agg-group-item + .agg-group-item {
  border-top: 1px solid var(--border);
}
.agg-group-error {
  color: var(--danger);
  font-size: var(--font-size-12);
}
.agg-group-empty {
  color: var(--text-dim);
  font-size: var(--font-size-13);
}
.state-title {
  margin: 0 0 var(--space-8);
  color: var(--text-heading);
  font-size: var(--font-size-15);
  font-weight: var(--font-weight-semibold);
}
.state-hint {
  margin: 0 0 var(--space-12);
  color: var(--text-secondary);
  font-size: var(--font-size-13);
}
.agg-empty {
  padding: var(--space-24) 0;
  text-align: center;
}
</style>
