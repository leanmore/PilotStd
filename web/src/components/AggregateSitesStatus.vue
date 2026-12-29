<script setup lang="ts">
// web/src/components/AggregateSitesStatus.vue — 聚合结果「站点状态」摘要（2026-11-30）
//
// 目的：一次查询跨多站，用户需要知道**哪些站成功、哪些失败、为什么失败**，
// 而不是只有一个计数或一条「N 个站点暂不可用」。展示：
//   - `3 / 4 站点成功`；
//   - 失败站点逐站摘要（站点 id + 失败分类，如 `dbba · 超时`），点击展开脱敏错误；
//   - `partial_sites_failed` 时给「结果可能不完整」提示。
// 旧行为保留：`.agg-sites-failed` 仍是可点击的失败入口，`.agg-site-error` 仍是逐站明细行。
defineOptions({ name: 'AggregateSitesStatus' })

import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { AggregateSite, AggregateSiteDetail } from '@/types/api'
import AppButton from '@/components/ui/AppButton.vue'

const props = withDefaults(
  defineProps<{
    /** 旧 `sites[]` 摘要（没有 sites_detail 时的回退数据源） */
    sites?: AggregateSite[]
    /** 新 `stats.sites_detail[]`（带 error_kind + 脱敏摘要） */
    details?: AggregateSiteDetail[]
    /** 后端汇总：成功站数 / 候选站总数 */
    sitesOk?: number
    sitesTotal?: number
    /** 空结果/部分失败归因（partial_sites_failed 时展示「结果可能不完整」） */
    reason?: string
  }>(),
  { sites: () => [], details: () => [], sitesOk: 0, sitesTotal: 0, reason: '' },
)

const { t } = useI18n()
const expanded = ref(false)

/** 明细优先：`sites_detail` 有脱敏错误与分类；旧后端只有 `sites[]` 时自动回退 */
const rows = computed<AggregateSiteDetail[]>(() => {
  if (props.details.length) return props.details
  return props.sites.map(site => ({
    site: site.site,
    ok: site.ok,
    elapsed_ms: site.elapsed_ms,
    count: site.count,
    error_kind: site.error_kind ?? '',
    error: site.error,
  }))
})

const failedRows = computed(() => rows.value.filter(row => !row.ok))
const okCount = computed(() => (props.sitesTotal > 0 ? props.sitesOk : rows.value.filter(row => row.ok).length))

/** 失败分类 → 三语标签；未知键按「未知错误」兜底（不出现裸机器键） */
function errorKindText(kind: string): string {
  if (!kind) return t('aggregate_search.error_kind.unknown')
  const key = `aggregate_search.error_kind.${kind}`
  const text = t(key)
  return text === key ? t('aggregate_search.error_kind.unknown') : text
}

/** 失败站点的单行摘要：`站点 · 失败分类`（脱敏错误在展开区，不挤主视觉） */
function briefText(row: AggregateSiteDetail): string {
  return `${row.site} · ${errorKindText(row.error_kind)}`
}
</script>

<template>
  <div class="agg-sites">
    <div class="agg-sites-bar">
      <!-- 站点信息是外部查询结果内的二级信息（不是主标签）；摘要常驻、失败明细可展开 -->
      <span class="agg-sites-title">{{ t('aggregate_search.view_sites') }}</span>
      <span class="agg-sites-status">
        {{ t('aggregate_search.sites_status', { ok: okCount, total: sitesTotal }) }}
      </span>
      <AppButton
        v-if="failedRows.length"
        class="agg-sites-failed"
        icon="pi pi-exclamation-triangle"
        :label="t('aggregate_search.sites_failed', { n: failedRows.length })"
        size="s"
        type="ghost"
        :aria-expanded="expanded"
        @click="expanded = !expanded"
      />
      <span v-for="row in failedRows" :key="row.site" class="agg-site-brief">{{ briefText(row) }}</span>
    </div>

    <p v-if="reason === 'partial_sites_failed'" class="agg-partial-warning">
      <i class="pi pi-exclamation-circle" aria-hidden="true" />
      {{ t('aggregate_search.partial_failed') }}
    </p>

    <div v-if="failedRows.length && expanded" class="agg-site-errors">
      <div v-for="row in failedRows" :key="row.site" class="agg-site-error">
        <strong>{{ row.site }}</strong>
        <span class="agg-site-error-text">{{ row.error || '-' }}</span>
        <span class="agg-site-elapsed">{{ t('aggregate_search.site_elapsed', { ms: row.elapsed_ms }) }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.agg-sites {
  margin-bottom: var(--space-12);
}
.agg-sites-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-8);
}
.agg-sites-title {
  padding: var(--space-2) var(--space-8);
  border-radius: var(--ds-radius-sm);
  background: var(--surface-raised);
  color: var(--text-secondary);
  font-size: var(--font-size-12);
  font-weight: var(--font-weight-semibold);
}
.agg-sites-status {
  color: var(--text-secondary);
  font-size: var(--font-size-12);
}
.agg-site-brief {
  padding: 0 var(--space-4);
  border-left: 1px solid var(--border);
  color: var(--text-secondary);
  font-size: var(--font-size-12);
}
.agg-partial-warning {
  display: flex;
  align-items: center;
  gap: var(--space-6);
  margin: var(--space-8) 0 0;
  color: var(--danger);
  font-size: var(--font-size-12);
}
.agg-site-errors {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
  padding: var(--space-12) var(--space-16);
  margin-top: var(--space-8);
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
</style>
