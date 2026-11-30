<script setup lang="ts">
// web/src/components/AggregateEmptyState.vue — 聚合空结果按归因展示（2026-11-30）
//
// 背景：0 命中可能有两种完全不同的原因，不能统一说「未找到」——
//   - `not_found_any`：站点都正常，只是没收录（换个词再试）；
//   - `all_sites_failed`：站点异常导致没搜到（不是「没收录」，需看失败原因/稍后重试）。
// 后端在 `reason` 里给出机器键，本组件只做「键 → 三语文案 + 失败站点原因列表」。
defineOptions({ name: 'AggregateEmptyState' })

import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { AggregateSite, AggregateSiteDetail } from '@/types/api'

const props = withDefaults(
  defineProps<{
    /** 后端归因机器键：not_found_any / all_sites_failed / partial_sites_failed / '' */
    reason?: string
    /** 旧 `sites[]` 摘要（没有 sites_detail 时的回退数据源） */
    sites?: AggregateSite[]
    /** `stats.sites_detail[]`（带失败分类与脱敏错误） */
    details?: AggregateSiteDetail[]
  }>(),
  { reason: '', sites: () => [], details: () => [] },
)

const { t } = useI18n()

const allFailed = computed(() => props.reason === 'all_sites_failed')

/** 明细优先；旧后端只有 sites[] 时回退，失败站点原因同样可展示 */
const failedRows = computed<AggregateSiteDetail[]>(() => {
  const rows: AggregateSiteDetail[] = props.details.length
    ? props.details
    : props.sites.map(site => ({
        site: site.site,
        ok: site.ok,
        elapsed_ms: site.elapsed_ms,
        count: site.count,
        error_kind: site.error_kind ?? '',
        error: site.error,
      }))
  return rows.filter(row => !row.ok)
})

/** 失败分类 → 三语标签（未知键兜底为「未知错误」，不出现裸机器键） */
function errorKindText(kind: string): string {
  if (!kind) return t('aggregate_search.error_kind.unknown')
  const key = `aggregate_search.error_kind.${kind}`
  const text = t(key)
  return text === key ? t('aggregate_search.error_kind.unknown') : text
}

function failureText(row: AggregateSiteDetail): string {
  const kind = errorKindText(row.error_kind)
  return row.error ? `${row.site} · ${kind} · ${row.error}` : `${row.site} · ${kind}`
}
</script>

<template>
  <div class="agg-empty">
    <p class="state-title">
      {{ allFailed ? t('aggregate_search.empty_all_failed') : t('aggregate_search.empty') }}
    </p>
    <p class="state-hint">
      {{ allFailed ? t('aggregate_search.empty_all_failed_hint') : t('aggregate_search.empty_hint') }}
    </p>
    <div v-if="allFailed && failedRows.length" class="agg-empty-failures" role="list">
      <div v-for="row in failedRows" :key="row.site" class="agg-empty-failure" role="listitem">
        {{ failureText(row) }}
      </div>
    </div>
  </div>
</template>

<style scoped>
.agg-empty {
  padding: var(--space-24) 0;
  text-align: center;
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
.agg-empty-failures {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}
.agg-empty-failure {
  color: var(--danger);
  font-size: var(--font-size-12);
}
</style>
