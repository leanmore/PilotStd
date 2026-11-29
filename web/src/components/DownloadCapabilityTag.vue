<script setup lang="ts">
// web/src/components/DownloadCapabilityTag.vue
// 下载能力徽标 —— 聚合搜索结果行共用（可下载 / 仅元数据 / 需登录 / 无适配器）。
//
// 契约：能力数据来自 `GET /api/download/capabilities`（已判定好的机器键 type），
// 本组件只负责「type → 文案（i18n）+ 语义色」；未知 type 一律按「无适配器」展示。
// G-027：显式声明组件名，防止生产构建压缩掉组件名。
defineOptions({ name: 'DownloadCapabilityTag' })

import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import Tag from 'primevue/tag'
import type { DownloadCapability } from '@/types/api'

type TagSeverity = 'success' | 'info' | 'warn' | 'danger' | 'secondary'

/** type → i18n 文案键（唯一的展示映射；新增下载类型时只改这里 + 三语 locale） */
const LABEL_BY_TYPE: Record<string, string> = {
  full_text: 'aggregate_search.capability.downloadable',
  metadata_only: 'aggregate_search.capability.metadata_only',
  requires_login: 'aggregate_search.capability.requires_login',
  unsupported: 'aggregate_search.capability.unsupported',
}

/** type → 语义色：可下=绿，需登录=黄，仅元数据=蓝，无适配器=灰 */
const SEVERITY_BY_TYPE: Record<string, TagSeverity> = {
  full_text: 'success',
  metadata_only: 'info',
  requires_login: 'warn',
  unsupported: 'secondary',
}

const props = withDefaults(
  defineProps<{
    /** 能力结果；为空（接口未返回/失败降级）时不渲染任何徽标 */
    capability?: DownloadCapability | null
  }>(),
  { capability: null },
)

const { t } = useI18n()

const view = computed<{ label: string; severity: TagSeverity } | null>(() => {
  const cap = props.capability
  if (!cap) return null
  const label = t(LABEL_BY_TYPE[cap.type] ?? 'aggregate_search.capability.unsupported')
  return { label, severity: SEVERITY_BY_TYPE[cap.type] ?? 'secondary' }
})
</script>

<template>
  <!-- 标注接口失败时静默不渲染：辅助信息不得抢占结果行的视觉层级 -->
  <Tag v-if="view" class="agg-capability" :value="view.label" :severity="view.severity" />
</template>
