<script setup lang="ts">
// web/src/components/AggregateRankReason.vue
// 排序理由文本（R7）—— 后端 `rank_reason` 是稳定机器键，本组件只做「键 → 三语文案」。
// 语法：`<status_key>[/<N>sites][/downloadable]`（见 docs/architecture/modules/query.md）。
// 未知键原样回显：后端新增排序因子时前端不白屏，也不需要同批发版。
// G-027：显式声明组件名，防止生产构建压缩掉组件名。
defineOptions({ name: 'AggregateRankReason' })

import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

/** 已知状态键（与后端 `status_key` 对齐）；命中才走 `aggregate_search.status.*` i18n */
const STATUS_KEYS = new Set([
  'active',
  'upcoming',
  'withdrawn',
  'superseded',
  'voided',
  'expired',
  'pending',
  'unknown',
])

const props = withDefaults(
  defineProps<{
    /** 排序理由机器键；空串/旧后端未返回时不渲染 */
    reason?: string
    /** 排序分（仅用于 title 提示，辅助排查，不占视觉层级） */
    score?: number
  }>(),
  { reason: '', score: 0 },
)

const { t } = useI18n()

/** 单段机器键 → 本地化文案：`Nsites` 带计数，其余为固定词；未知键原样回显 */
function tokenText(token: string): string {
  const sites = /^(\d+)sites$/.exec(token)
  if (sites) return t('aggregate_search.rank_reason.sites', { n: Number(sites[1]) })
  if (token === 'downloadable') return t('aggregate_search.rank_reason.downloadable')
  if (STATUS_KEYS.has(token)) return t(`aggregate_search.status.${token}`)
  return token
}

const view = computed<string>(() => {
  const reason = (props.reason ?? '').trim()
  if (!reason) return ''
  return reason.split('/').filter(Boolean).map(tokenText).join(' / ')
})

/** title 提示排序分（两位小数）：排查「为什么这条在前面」时的辅助信息 */
const scoreTitle = computed<string>(() =>
  props.score > 0 ? t('aggregate_search.rank_reason.score', { score: props.score.toFixed(2) }) : '',
)
</script>

<template>
  <span v-if="view" class="agg-rank-reason" role="note" tabindex="0" :title="scoreTitle || undefined">{{ view }}</span>
</template>

<style scoped>
.agg-rank-reason {
  color: var(--text-dim);
  font-size: var(--font-size-12);
  line-height: var(--line-height-snug);
  white-space: nowrap;
}
.agg-rank-reason:focus-visible {
  box-shadow: var(--focus-ring);
  border-radius: var(--ds-radius-sm);
}
</style>
