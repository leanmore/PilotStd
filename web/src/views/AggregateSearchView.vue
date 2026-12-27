<script setup lang="ts">
defineOptions({ name: 'AggregateSearchView' })
// AggregateSearchView.vue — 全局聚合搜索 P2 前端聚合页
//
// 后端：GET /api/query/aggregate?query=...&max_sites=6（v0.211.0 起存在）。
// 交互（docs/plans/2026-11-26-global-aggregate-search-plan.md §4）：
//   - 搜索框（标准号或关键词）+ 搜索按钮，回车立即检索；
//   - 输入形态提示：像标准号 →「精确查询」，像名称 →「关键词搜索」（三语）；
//   - 默认「合并列表」：标准号 / 名称 / 状态标签 / 置信度徽标 / 来源站 chips / 命中站点数；
//   - 可切换「按站点分组」；
//   - 站点状态：N / M 站点成功 + 失败站点摘要，可展开逐站 error（不谎报为空）；
//   - 下载能力徽标：优先用 items 内联字段（C-03，新后端一次给全），缺失项才回退批量能力接口；
//   - 空结果按后端 `reason` 分「未收录」与「站点异常」两种文案；
//   - 本地归档 PDF 正文命中（`local_pdf_hits`，旧后端缺失）：独立命中区 + 打开本地 PDF，
//     外部与本地都无命中才显示空状态（`reason` 仍只表示外部站点归因）；
//   - 未启用（409）：内联说明，不弹错误提示；加载态用 AppLoading 骨架屏。
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Tag from 'primevue/tag'
import { getAggregateSearch } from '@/api/queryAggregate'
import { getDownloadCapabilities } from '@/api/downloadCapabilities'
import { getApiErrorMessage } from '@/api/http'
import type { AggregateItem, AggregateResponse, DownloadCapability, LocalPdfHit } from '@/types/api'
import { useAggregateActions } from '@/composables/useAggregateActions'
import { severityOfStatusKey } from '@/utils/stdStatus'
import { detectQueryKind } from '@/utils/queryKind'
import { useAppToast } from '@/composables/useAppToast'
import AppButton from '@/components/ui/AppButton.vue'
import AppCard from '@/components/ui/AppCard.vue'
import AppInput from '@/components/ui/AppInput.vue'
import AppLoading from '@/components/ui/AppLoading.vue'
import AppSelectButton from '@/components/ui/AppSelectButton.vue'
import PageContainer from '@/components/ui/PageContainer.vue'
import DownloadCapabilityTag from '@/components/DownloadCapabilityTag.vue'
import AggregateRankReason from '@/components/AggregateRankReason.vue'
import AggregateSitesStatus from '@/components/AggregateSitesStatus.vue'
import AggregateEmptyState from '@/components/AggregateEmptyState.vue'
import AggregateItemActions from '@/components/AggregateItemActions.vue'
import AggregateLocalPdfHits from '@/components/AggregateLocalPdfHits.vue'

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
const viewMode = ref<ViewMode>('merged')
const result = ref<AggregateResponse | null>(null)
/** 标准号 → 下载能力（搜索后批量标注；接口失败时为空，不渲染徽标） */
const capabilities = ref<Record<string, DownloadCapability>>({})
const { resetFavorites, refreshFavorites, onToggleFavorite, onDownload, itemActionProps } = useAggregateActions()

const viewOptions = computed(() => [
  { label: t('aggregate_search.view_merged'), value: 'merged' },
  { label: t('aggregate_search.view_grouped'), value: 'grouped' },
])

/** 搜索框输入形态提示（仅提示，权威形态以后端响应 query_kind 为准） */
const inputKind = computed(() => detectQueryKind(query.value))
const kindHintKey = computed(() => `aggregate_search.query_kind.${inputKind.value}`)

const items = computed<AggregateItem[]>(() => result.value?.items ?? [])
/** 本地归档 PDF 正文命中（旧后端无该字段 → []，不影响外部结果与空状态） */
const localPdfHits = computed<LocalPdfHit[]>(() => result.value?.local_pdf_hits ?? [])
/** 仅新后端返回 local_pdf_hits（含空数组）时展示本地命中区；旧后端不误标本地能力 */
const showLocalPdfHits = computed(() => Array.isArray(result.value?.local_pdf_hits))
const sites = computed(() => result.value?.sites ?? [])
/** 站点级明细（新后端 `stats.sites_detail`；旧后端为空时子组件回退 sites[]） */
const siteDetails = computed(() => result.value?.stats.sites_detail ?? [])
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

/** 把 items 内联能力（C-03）转成徽标组件消费的结构；缺失/降级返回 null 走回退查询 */
function inlineCapability(item: AggregateItem): DownloadCapability | null {
  if (typeof item.downloadable !== 'boolean' || !item.download_type) return null
  return {
    downloadable: item.downloadable,
    type: item.download_type,
    adapter: '',
    reason: '',
    requires_hcno: item.requires_hcno ?? undefined,
  }
}

/**
 * 结果行下载能力标注（C-03）：**优先 items 内联字段**，只对缺失项回退批量接口。
 *
 * - 新后端：`_attach_capabilities` 一次给全 ⇒ 零额外请求、无二次往返；
 * - 旧后端 / 能力服务降级（字段为 null）⇒ 仅缺失项发一次批量请求，保持旧行为；
 * - 回退请求失败只清空徽标，绝不打断搜索主流程（辅助信息降级）。
 */
async function loadCapabilities(list: AggregateItem[]): Promise<void> {
  if (!list.length) return
  const inline: Record<string, DownloadCapability> = {}
  const missing: AggregateItem[] = []
  for (const item of list) {
    const capability = inlineCapability(item)
    if (capability) inline[item.standard_number] = capability
    else missing.push(item)
  }
  if (!missing.length) {
    capabilities.value = inline
    return
  }
  try {
    const data = await getDownloadCapabilities(
      missing.map(item => item.standard_number),
      ROUTE_TAG,
      missing.map(item => item.sources[0] ?? ''),
    )
    capabilities.value = { ...inline, ...(data?.capabilities ?? {}) }
  } catch {
    capabilities.value = inline
  }
}

async function runSearch(): Promise<void> {
  const keyword = query.value.trim()
  if (!keyword || loading.value) return
  loading.value = true
  disabled.value = false
  capabilities.value = {}
  resetFavorites()
  try {
    const data = await getAggregateSearch(keyword, MAX_SITES, ROUTE_TAG)
    // 请求被路由切换取消时拦截器返回 null：直接忽略，不当作结果/错误
    if (!data) return
    result.value = data
    void loadCapabilities(data.items)
    refreshFavorites(data.items)
  } catch (err) {
    if (isDisabledError(err)) {
      disabled.value = true
      result.value = null
      resetFavorites()
      return
    }
    result.value = null
    resetFavorites()
    notify.error({ key: 'aggregate_search.search_failed', detail: getApiErrorMessage(err) })
  } finally {
    loading.value = false
  }
}

/**
 * Q-07 名称/关键词查询入口：`/aggregate?q=<输入>` 深链直接带入并检索。
 *
 * 入口矩阵（docs/architecture/modules/query.md「名称查询入口矩阵」）：名称查询统一走聚合页；
 * 其它页面/通知/书签以该深链跳入，避免再复制一套名称查询实现。
 */
function applyDeepLink(): void {
  const deepLink = new URLSearchParams(window.location.search).get('q')?.trim() ?? ''
  if (!deepLink) return
  query.value = deepLink
  void runSearch()
}

onMounted(applyDeepLink)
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
        <!-- 输入形态提示：像标准号 → 精确查询；像名称 → 关键词搜索（三语） -->
        <p v-if="query.trim()" class="agg-query-kind">{{ t(kindHintKey) }}</p>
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

      <!-- 站点状态：N/M 站点成功 + 失败站点摘要（可展开脱敏错误），partial 时提示结果不完整 -->
      <AggregateSitesStatus
        :sites="sites"
        :details="siteDetails"
        :sites-ok="result.stats.sites_ok"
        :sites-total="result.stats.sites_total"
        :reason="result.reason ?? ''"
      />

      <!-- 默认视图：合并去重后的列表 -->
      <div v-if="viewMode === 'merged'" class="agg-list">
        <AppCard v-for="item in items" :key="item.standard_number" class="agg-item">
          <template #content>
            <div class="agg-item-head">
              <strong class="agg-number">{{ item.standard_number }}</strong>
              <Tag class="agg-status" :severity="statusSeverity(item)" :value="statusText(item)" />
              <Tag class="agg-confidence" :severity="confidenceSeverity(item)" :value="confidenceText(item)" />
              <span class="agg-hit-sites">{{ t('aggregate_search.hit_sites', { n: item.sources.length }) }}</span>
              <DownloadCapabilityTag :capability="capabilities[item.standard_number]" />
              <AggregateRankReason :reason="item.rank_reason" :score="item.rank_score" />
              <AggregateItemActions v-bind="itemActionProps(item)" @favorite="onToggleFavorite(item)" @download="onDownload(item)" />
            </div>
            <p v-if="item.standard_name" class="agg-name">{{ item.standard_name }}</p>
            <div class="agg-sources">
              <span class="agg-sources-label">{{ t('aggregate_search.sources') }}</span>
              <span v-for="source in item.sources" :key="source" class="agg-source">{{ source }}</span>
            </div>
          </template>
        </AppCard>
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
                <span class="agg-hit-sites">{{ t('aggregate_search.hit_sites', { n: item.sources.length }) }}</span>
                <DownloadCapabilityTag :capability="capabilities[item.standard_number]" />
                <AggregateRankReason :reason="item.rank_reason" :score="item.rank_score" />
                <AggregateItemActions v-bind="itemActionProps(item)" @favorite="onToggleFavorite(item)" @download="onDownload(item)" />
              </div>
              <div v-if="!group.items.length" class="agg-group-empty">{{ t('aggregate_search.group_empty') }}</div>
            </template>
          </template>
        </AppCard>
      </div>

      <!-- 本地归档 PDF 正文命中：与外部站点结果分开展示，合并/分组两种视图都可见 -->
      <AggregateLocalPdfHits v-if="showLocalPdfHits" :hits="localPdfHits" />

      <!-- 空状态：外部与本地都无命中才显示；外部站点失败提示仍保留（reason 只表示外部归因） -->
      <AggregateEmptyState
        v-if="!items.length && !localPdfHits.length"
        :reason="result.reason ?? ''"
        :sites="sites"
        :details="siteDetails"
      />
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
/* 输入形态提示：弱化层级，仅作引导，不抢结果注意力 */
.agg-query-kind {
  margin: var(--space-8) 0 0;
  color: var(--text-dim);
  font-size: var(--font-size-12);
}
/* 每条结果的命中站点数：多站交叉验证的可视化提示 */
.agg-hit-sites {
  color: var(--text-dim);
  font-size: var(--font-size-12);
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
</style>
