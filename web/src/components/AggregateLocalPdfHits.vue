<script setup lang="ts">
// web/src/components/AggregateLocalPdfHits.vue — 聚合搜索「本地归档 PDF 正文命中」区
//
// 后端契约：GET /api/query/aggregate 的 `local_pdf_hits[]`（字段见 types/api.ts）。
// 设计约束：
//   - 本地命中与外部站点结果分开展示，不混入 items，不影响合并/按站点分组视图；
//   - 打开本地 PDF 走同源 `/api/query/local-pdf/{encodeURIComponent(lineage_id)}#page=N`，
//     新窗口/新标签打开（会话 cookie 同源自动携带，不用 API key、不拼绝对路径）；
//   - `snippet` 是纯文本：只用插值渲染，禁止 v-html；
//   - 覆盖范围提示与命中区同显（含 0 命中）：第一版只覆盖已处理文件，历史文件未索引，
//     避免用户把「搜不到」当成「没有」。
defineOptions({ name: 'AggregateLocalPdfHits' })

import { useI18n } from 'vue-i18n'
import Tag from 'primevue/tag'
import AppCard from '@/components/ui/AppCard.vue'
import type { LocalPdfHit } from '@/types/api'

withDefaults(
  defineProps<{
    /** 本地正文命中（保持后端顺序；缺失/空数组时仍渲染覆盖范围提示与 0 命中说明） */
    hits?: LocalPdfHit[]
  }>(),
  { hits: () => [] },
)

const { t } = useI18n()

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
      <h3 class="agg-local-title">{{ t('aggregate_search.local.title') }}</h3>
      <Tag
        class="agg-local-count"
        severity="secondary"
        :value="t('aggregate_search.local.count', { n: hits.length })"
      />
    </div>
    <!-- 覆盖范围提示：入口常驻（有命中/0 命中都显示），避免「搜不到 = 没有」 -->
    <p class="agg-local-scope">{{ t('aggregate_search.local.scope_hint') }}</p>
    <p v-if="!hits.length" class="agg-local-empty">{{ t('aggregate_search.local.empty') }}</p>
    <div v-else class="agg-local-list">
      <AppCard
        v-for="(hit, index) in hits"
        :key="`${hit.lineage_id}-${hit.page_no}-${index}`"
        class="agg-local-item"
      >
        <template #content>
          <div class="agg-local-item-head">
            <strong class="agg-local-number">{{ hitTitle(hit) }}</strong>
            <Tag v-if="hit.status" class="agg-local-status" severity="secondary" :value="hit.status" />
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
