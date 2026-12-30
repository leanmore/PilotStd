<script setup lang="ts">
// web/src/components/AggregateExternalResults.vue — 聚合搜索「外部查询结果」主标签内容
//
// P3-02 信息架构（2026-12-29）：外部查询结果与本地查询结果为主标签；本组件只负责外部部分：
//   - 结果摘要 + 合并列表 / 按站点分组切换；
//   - 站点信息（AggregateSitesStatus）作为外部结果内的二级信息（小标签 + 摘要 + 可展开失败明细），
//     不与「外部查询结果 / 本地查询结果」两个主标签同级；
//   - 外部结果与本地命中不合并、不统一排序、不做关键词高亮（同一标准可在两个主标签各出现一次）；
//   - 空状态语义不变：外部与本地都无命中才显示 AggregateEmptyState（reason 只表示外部归因）；
//     外部无结果但本地有命中时，外部标签内只提示「本地有 N 条命中」并可切到本地主标签。
// 数据/排序/归因全部来自后端响应；本组件不发起请求、不做分类判定。
defineOptions({ name: 'AggregateExternalResults' })

import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Tag from 'primevue/tag'
import type { AggregateItem, AggregateResponse, DownloadCapability } from '@/types/api'
import { severityOfStatusKey } from '@/utils/stdStatus'
import AppButton from '@/components/ui/AppButton.vue'
import AppCard from '@/components/ui/AppCard.vue'
import AppSelectButton from '@/components/ui/AppSelectButton.vue'
import DownloadCapabilityTag from '@/components/DownloadCapabilityTag.vue'
import AggregateRankReason from '@/components/AggregateRankReason.vue'
import AggregateSitesStatus from '@/components/AggregateSitesStatus.vue'
import AggregateEmptyState from '@/components/AggregateEmptyState.vue'
import AggregateItemActions from '@/components/AggregateItemActions.vue'

/** 视图模式：合并列表（默认）/ 按站点分组 */
type ViewMode = 'merged' | 'grouped'
/** Tag 支持的语义色（与 severityOfStatusKey 的返回口径一致） */
type TagSeverity = 'success' | 'info' | 'warn' | 'danger' | 'secondary'
/** 行操作状态（由父级 useAggregateActions 计算后传入，保持收藏/下载单一实现） */
interface ItemActionProps {
  favorited: boolean
  favoriteLoading: boolean
  canFavorite: boolean
  downloadable: boolean
  downloading: boolean
}

const props = withDefaults(
  defineProps<{
    /** 聚合响应（外部 items / sites / stats 与归因 reason） */
    result: AggregateResponse
    /** 标准号 → 下载能力（内联字段优先；缺失项由父级批量回退） */
    capabilities?: Record<string, DownloadCapability>
    /** 父级 useAggregateActions 的行操作状态映射 */
    itemActionProps: (item: AggregateItem) => ItemActionProps
    /** 本地命中数：外部无结果时提示可切到本地主标签；不参与外部合并/排序 */
    localHitsCount?: number
  }>(),
  { capabilities: () => ({}), localHitsCount: 0 },
)

const emit = defineEmits<{
  favorite: [item: AggregateItem]
  download: [item: AggregateItem]
  'view-local': []
}>()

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
const viewMode = ref<ViewMode>('merged')

const viewOptions = computed(() => [
  { label: t('aggregate_search.view_merged'), value: 'merged' },
  { label: t('aggregate_search.view_grouped'), value: 'grouped' },
])

const items = computed<AggregateItem[]>(() => props.result.items ?? [])
const sites = computed(() => props.result.sites ?? [])
/** 站点级明细（新后端 `stats.sites_detail`；旧后端为空时子组件回退 sites[]） */
const siteDetails = computed(() => props.result.stats.sites_detail ?? [])
/** 按站点分组：同一标准可命中多站，会在每个命中站点的分组里各出现一次 */
const groupedSites = computed(() =>
  sites.value.map(site => ({
    site,
    items: items.value.filter(item => item.sources.includes(site.site)),
  })),
)

/**
 * 空状态条件保持既有语义：外部与本地都无命中才显示 AggregateEmptyState。
 * 外部无结果但本地有命中时，只在外部标签内提示本地命中数并提供切换入口（不误报全局无结果）。
 */
const showEmpty = computed(() => !items.value.length && !props.localHitsCount)
const showLocalHint = computed(() => !items.value.length && props.localHitsCount > 0)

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
</script>

<template>
  <div class="agg-external">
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

    <!-- 站点信息（二级信息）：N/M 站点成功 + 失败站点摘要（可展开脱敏错误），partial 时提示结果不完整 -->
    <AggregateSitesStatus
      :sites="sites"
      :details="siteDetails"
      :sites-ok="result.stats.sites_ok"
      :sites-total="result.stats.sites_total"
      :reason="result.reason ?? ''"
    />

    <!-- 默认视图：合并去重后的列表（仅外部 items，不与本地命中合并） -->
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
            <AggregateItemActions
              v-bind="itemActionProps(item)"
              @favorite="emit('favorite', item)"
              @download="emit('download', item)"
            />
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
              <AggregateItemActions
                v-bind="itemActionProps(item)"
                @favorite="emit('favorite', item)"
                @download="emit('download', item)"
              />
            </div>
            <div v-if="!group.items.length" class="agg-group-empty">{{ t('aggregate_search.group_empty') }}</div>
          </template>
        </template>
      </AppCard>
    </div>

    <!-- 空状态：外部与本地都无命中才显示；外部站点失败提示仍保留（reason 只表示外部归因） -->
    <AggregateEmptyState
      v-if="showEmpty"
      :reason="result.reason ?? ''"
      :sites="sites"
      :details="siteDetails"
    />

    <!-- 外部无结果但本地有命中：不显示「没有结果」空状态，只提示本地命中数并提供主标签切换 -->
    <div v-else-if="showLocalHint" class="agg-external-local-hint">
      <span class="agg-external-local-text">
        {{ t('aggregate_search.external_empty_local', { n: localHitsCount }) }}
      </span>
      <AppButton
        class="agg-view-local"
        icon="pi pi-arrow-right"
        :label="t('aggregate_search.view_local')"
        size="s"
        type="secondary"
        @click="emit('view-local')"
      />
    </div>
  </div>
</template>

<style scoped>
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
.agg-external-local-hint {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: var(--space-12);
  padding: var(--space-24) 0;
}
.agg-external-local-text {
  color: var(--text-secondary);
  font-size: var(--font-size-13);
}
</style>
