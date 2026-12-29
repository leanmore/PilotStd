<script setup lang="ts">
// web/src/components/AggregateLocalPdfHits.vue — 聚合搜索「本地归档 PDF 正文命中」区
//
// 后端契约：GET /api/query/aggregate 的 `local_pdf_hits[]`（字段见 types/api.ts）。
// 设计约束：
//   - 本地命中与外部站点结果分开展示，不混入 items，不影响合并/按站点分组视图；
//   - 打开本地 PDF 走同源 `/api/query/local-pdf/{encodeURIComponent(lineage_id)}#page=N`，
//     新窗口/新标签打开（会话 cookie 同源自动携带，不用 API key、不拼绝对路径）；
//   - `snippet` 是纯文本：只用插值渲染，禁止 v-html；
//   - 覆盖范围提示与命中区同显（含 0 命中）：覆盖已处理及已回填文件，未回填的历史文件不会
//     出现在结果中（P2-06 口径），避免用户把「搜不到」当成「没有」；
//   - 状态列本地化（P2-04）：raw `file_index.status`（中文/英文键）→ aggregate_search.status.*，
//     未知值原样回显，空值显示「未知」（与 Win raw_status_text 口径一致）；
//   - 本地检索状态（P3-07/P2-08）：消费 `stats.local_pdf_state`——disabled / unavailable 显示
//     明确说明；timeout / error 显示明确错误并给「重试本地检索」（复用 refresh emit）；
//     这些非 ok 状态不显示「本地正文未命中」；旧后端无 state 时保持既有空态兼容；
//   - 「刷新本地结果」（P2-09）：emit refresh 由父级重新检索（当前只能重跑聚合接口，会同时刷新外部）。
defineOptions({ name: 'AggregateLocalPdfHits' })

import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import Tag from 'primevue/tag'
import AppButton from '@/components/ui/AppButton.vue'
import AppCard from '@/components/ui/AppCard.vue'
import type { LocalPdfCoverage, LocalPdfHit, LocalPdfState } from '@/types/api'
import { localStatusKey } from '@/utils/stdStatus'

/** 本地检索非 ok 状态：messageKey 走三语；timeout/error/未知状态给重试（复用 refresh） */
interface LocalIssue {
  kind: 'disabled' | 'unavailable' | 'timeout' | 'error'
  messageKey: string
  canRetry: boolean
}

const props = withDefaults(
  defineProps<{
    /** 本地正文命中（保持后端顺序；非 ok 状态时后端返回空数组，不显示 0 命中说明） */
    hits?: LocalPdfHit[]
    /** 刷新/重试进行中：按钮转圈并禁用，避免重复并发请求 */
    refreshing?: boolean
    /** 本地索引覆盖率/B 作业状态（P2-05，`stats.local_pdf_coverage`）；旧后端/DB 异常为 null */
    coverage?: LocalPdfCoverage | null
    /** 本地检索状态（P3-07/P2-08，`stats.local_pdf_state`）；旧后端无该字段时为 null */
    state?: LocalPdfState | null
  }>(),
  { hits: () => [], refreshing: false, coverage: null, state: null },
)

const emit = defineEmits<{ refresh: [] }>()

const { t } = useI18n()

/**
 * 本地检索状态 → 可见提示（P3-07/P2-08）。
 *
 * - disabled / unavailable：条件性不可用，仅说明原因，不给重试（刷新入口仍在标题行）；
 * - timeout / error / 未知非 ok 状态：明确错误 + 重试（emit refresh，重跑聚合检索）；
 * - ok / 空 state / 旧后端无 state：null（走既有命中或「本地正文未命中」空态）。
 */
const localIssue = computed<LocalIssue | null>(() => {
  const state = props.state
  // 旧后端无 local_pdf_state（或 status 为空）：按兼容走既有命中/空态逻辑，避免误判为错误
  if (!state || !state.status || state.status === 'ok') return null
  if (state.status === 'disabled') {
    return { kind: 'disabled', messageKey: 'aggregate_search.local.disabled', canRetry: false }
  }
  if (state.status === 'unavailable') {
    return { kind: 'unavailable', messageKey: 'aggregate_search.local.unavailable', canRetry: false }
  }
  if (state.status === 'timeout') {
    return { kind: 'timeout', messageKey: 'aggregate_search.local.timeout', canRetry: true }
  }
  // 兼容未知/未来新增状态：按错误态展示并给重试，不误显示为「本地正文未命中」
  return { kind: 'error', messageKey: 'aggregate_search.local.search_failed', canRetry: true }
})

/**
 * 覆盖率摘要（P2-05）：仅在响应提供 coverage 对象时展示；缺失/为 null（旧后端或 DB 异常）
 * 时为空串 → 不渲染该行，保留静态覆盖范围提示，不谎报 0 覆盖率。
 */
const coverageSummary = computed(() => {
  const coverage = props.coverage
  // 旧后端/DB 异常无覆盖数据：隐藏摘要（降级），保留静态覆盖提示，不谎报 0 覆盖率
  if (!coverage) return ''
  const jobs = coverage.jobs ?? {}
  return t('aggregate_search.local.coverage_summary', {
    indexed: coverage.indexed_active_pdfs ?? 0,
    total: coverage.total_active_pdfs ?? 0,
    pages: coverage.indexed_pages ?? 0,
    completed: jobs.completed ?? 0,
    partial: jobs.partial ?? 0,
    skipped: jobs.skipped ?? 0,
    failed: jobs.failed ?? 0,
    pending: jobs.pending ?? 0,
    processing: jobs.processing ?? 0,
  })
})

function onRefresh(): void {
  emit('refresh')
}

/**
 * 本地命中状态文案：raw 中文/英文键 → `aggregate_search.status.*`（三语）；
 * 未知值原样回显（不猜测），空值显示「未知」——与 Win `raw_status_text` 对齐。
 */
function localStatusText(raw?: string | null): string {
  const text = (raw ?? '').trim()
  // 空值无法映射：显示「未知」兜底（与 Win raw_status_text 一致），避免把空白当有效状态
  if (!text) return t('aggregate_search.status.unknown')
  const key = localStatusKey(text)
  return key ? t(`aggregate_search.status.${key}`) : text
}

/** 标题：标准号优先；标准号为空时回退 PDF 文件名（名称可能为空） */
function hitTitle(hit: LocalPdfHit): string {
  return hit.standard_number || hit.file_name || hit.standard_name || ''
}

/** 标准号已展示时再补一行文件名；标题本身已是文件名时不重复展示 */
function showFileName(hit: LocalPdfHit): boolean {
  return !!hit.file_name && hit.file_name !== hitTitle(hit)
}

/**
 * 本地 PDF 链接：同源相对路径 + encodeURIComponent(lineage_id) + `#page=N`。
 * 只编码路径参数，不拼绝对地址、不带 API key（同源会话 cookie 自动携带）。
 */
function localPdfHref(hit: LocalPdfHit): string {
  const page = Number.isFinite(hit.page_no) && hit.page_no > 0 ? Math.trunc(hit.page_no) : 1
  return `/api/query/local-pdf/${encodeURIComponent(hit.lineage_id ?? '')}#page=${page}`
}
</script>

<template>
  <section class="agg-local-hits" :aria-label="t('aggregate_search.local.title')">
    <div class="agg-local-head">
      <div class="agg-local-heading">
        <h3 class="agg-local-title">{{ t('aggregate_search.local.title') }}</h3>
        <Tag
          class="agg-local-count"
          severity="secondary"
          :value="t('aggregate_search.local.count', { n: hits.length })"
        />
      </div>
      <AppButton
        class="agg-local-refresh"
        icon="pi pi-refresh"
        :label="t('aggregate_search.local.refresh')"
        size="s"
        type="secondary"
        :loading="refreshing"
        :disabled="refreshing"
        @click="onRefresh"
      />
    </div>
    <!-- 覆盖范围提示：入口常驻（有命中/0 命中都显示），避免「搜不到 = 没有」 -->
    <p class="agg-local-scope">{{ t('aggregate_search.local.scope_hint') }}</p>
    <!-- 覆盖率/B 作业摘要：只有响应带 local_pdf_coverage 时才显示；无数据保持静态提示 -->
    <p v-if="coverageSummary" class="agg-local-coverage">{{ coverageSummary }}</p>
    <!-- 本地检索非 ok 状态（P3-07/P2-08）：disabled/unavailable 说明原因；timeout/error 给重试 -->
    <div
      v-if="localIssue"
      class="agg-local-state"
      :class="`agg-local-state--${localIssue.kind}`"
      role="status"
      :data-state="state?.status || ''"
      :data-error="state?.error || ''"
    >
      <span class="agg-local-state-text">{{ t(localIssue.messageKey) }}</span>
      <AppButton
        v-if="localIssue.canRetry"
        class="agg-local-retry"
        icon="pi pi-refresh"
        :label="t('aggregate_search.local.retry')"
        size="s"
        type="secondary"
        :loading="refreshing"
        :disabled="refreshing"
        @click="onRefresh"
      />
    </div>
    <!-- 只有检索正常完成（ok 或旧后端无 state）且 0 命中才显示「本地正文未命中」 -->
    <p v-if="!hits.length && !localIssue" class="agg-local-empty">{{ t('aggregate_search.local.empty') }}</p>
    <div v-else-if="hits.length" class="agg-local-list">
      <AppCard
        v-for="(hit, index) in hits"
        :key="`${hit.lineage_id}-${hit.page_no}-${index}`"
        class="agg-local-item"
      >
        <template #content>
          <div class="agg-local-item-head">
            <strong class="agg-local-number">{{ hitTitle(hit) }}</strong>
            <Tag class="agg-local-status" severity="secondary" :value="localStatusText(hit.status)" />
            <Tag
              class="agg-local-page"
              severity="info"
              :value="t('aggregate_search.local.page', { n: hit.page_no })"
            />
            <a class="btn-link agg-local-open" :href="localPdfHref(hit)" target="_blank" rel="noopener">
              <i class="pi pi-file-pdf" aria-hidden="true" />
              <span>{{ t('aggregate_search.local.open') }}</span>
            </a>
          </div>
          <p v-if="hit.standard_name" class="agg-local-name">{{ hit.standard_name }}</p>
          <p v-if="hit.snippet" class="agg-local-snippet">{{ hit.snippet }}</p>
          <p v-if="showFileName(hit)" class="agg-local-file">{{ hit.file_name }}</p>
        </template>
      </AppCard>
    </div>
  </section>
</template>

<style scoped>
.agg-local-hits {
  margin-top: var(--space-16);
  padding-top: var(--space-16);
  border-top: 1px solid var(--border);
}
.agg-local-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-8);
}
.agg-local-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-8);
}
.agg-local-title {
  margin: var(--space-2) 0 0;
  color: var(--text-heading);
  font-size: var(--font-size-15);
  font-weight: var(--font-weight-semibold);
}
.agg-local-scope {
  margin: var(--space-6) 0 0;
  color: var(--text-dim);
  font-size: var(--font-size-12);
  line-height: var(--line-height-normal);
  overflow-wrap: anywhere;
}
.agg-local-coverage {
  margin: var(--space-4) 0 0;
  color: var(--text-secondary);
  font-size: var(--font-size-12);
  line-height: var(--line-height-normal);
  overflow-wrap: anywhere;
}
.agg-local-state {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-8);
  margin-top: var(--space-12);
  padding: var(--space-12) var(--space-16);
  border: 1px solid var(--border);
  border-radius: var(--ds-radius-md);
  background: var(--surface-raised);
}
.agg-local-state--timeout,
.agg-local-state--error {
  border-color: var(--danger);
}
.agg-local-state-text {
  color: var(--text-secondary);
  font-size: var(--font-size-13);
  line-height: var(--line-height-normal);
}
.agg-local-state--timeout .agg-local-state-text,
.agg-local-state--error .agg-local-state-text {
  color: var(--danger);
}
.agg-local-empty {
  margin: var(--space-12) 0 0;
  color: var(--text-dim);
  font-size: var(--font-size-13);
}
.agg-local-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-12);
  margin-top: var(--space-12);
}
.agg-local-item-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-8);
}
.agg-local-number {
  color: var(--text-heading);
  font-size: var(--font-size-15);
  overflow-wrap: anywhere;
}
.agg-local-open {
  display: inline-flex;
  align-items: center;
  gap: var(--space-6);
  height: var(--btn-height-sm);
  padding: 0 var(--space-12);
  border: 1px solid var(--border);
  border-radius: var(--ds-radius-md);
  background: var(--surface);
  color: var(--text);
  font-size: var(--font-size-12);
  font-weight: var(--font-weight-medium);
  line-height: var(--line-height-none);
  transition: background-color 0.15s ease;
}
.agg-local-open:hover {
  background: var(--surface-raised);
}
.agg-local-open:focus-visible {
  box-shadow: var(--focus-ring);
  border-radius: var(--ds-radius-sm);
}
.agg-local-open .pi {
  font-size: var(--font-size-13);
}
.agg-local-name {
  margin: var(--space-8) 0 0;
  color: var(--text-secondary);
  font-size: var(--font-size-13);
  overflow-wrap: anywhere;
}
.agg-local-snippet {
  margin: var(--space-8) 0 0;
  color: var(--text);
  font-size: var(--font-size-13);
  line-height: var(--line-height-body);
  overflow-wrap: anywhere;
  word-break: break-word;
}
.agg-local-file {
  margin: var(--space-6) 0 0;
  color: var(--text-dim);
  font-size: var(--font-size-12);
  overflow-wrap: anywhere;
}
</style>
