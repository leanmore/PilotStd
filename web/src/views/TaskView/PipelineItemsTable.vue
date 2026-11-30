<script setup lang="ts">
/**
 * PipelineItemsTable — 管道逐条处理明细表（颗粒度审计批次3 D-01~D-06 前端出口）。
 *
 * 展示：每条标准的状态徽标（三语）+ 失败原因（机器键翻译成可读文案）+ 阶段耗时。
 * 数据来自只读端点 `GET /api/pipeline/{run_id}/items`；本组件不取数（由父级注入），
 * 便于在 TaskView 弹窗内复用与独立测试。
 *
 * 口径：
 *   - 状态/原因一律走 i18n（`task.items.status.*` / `download.failure_reason.*`），
 *     不把后端机器键直接展示给用户；
 *   - 状态徽标 severity 按"成功/进行中/失败/中性"四档映射，不新增视觉字面量。
 */
import { useI18n } from 'vue-i18n'
import Column from 'primevue/column'
import Tag from 'primevue/tag'
import AppTable from '@/components/ui/AppTable.vue'
import AppLoading from '@/components/ui/AppLoading.vue'
import { failureReasonKey } from '@/utils/failureReason'
import type { PipelineItem } from '@/types/task'

defineOptions({ name: 'PipelineItemsTable' })

withDefaults(
  defineProps<{
    /** 逐条状态列表 */
    items: PipelineItem[]
    /** 加载中（内嵌小字加载态，不打断弹窗布局） */
    loading?: boolean
  }>(),
  { loading: false },
)

const { t } = useI18n()

// 显式 key 映射：禁止动态拼 key（G-040 静态扫描看不到，漏翻时无从发现）
const STATUS_KEYS: Record<string, string> = {
  pending: 'task.items.status.pending',
  querying: 'task.items.status.querying',
  found: 'task.items.status.found',
  not_found: 'task.items.status.not_found',
  downloading: 'task.items.status.downloading',
  downloaded: 'task.items.status.downloaded',
  normalizing: 'task.items.status.normalizing',
  normalized: 'task.items.status.normalized',
  archiving: 'task.items.status.archiving',
  archived: 'task.items.status.archived',
  failed: 'task.items.status.failed',
  skipped: 'task.items.status.skipped',
}

const STATUS_SEVERITY: Record<string, string> = {
  archived: 'success',
  normalized: 'success',
  downloaded: 'success',
  found: 'success',
  failed: 'danger',
  skipped: 'warn',
  not_found: 'secondary',
  pending: 'secondary',
  querying: 'info',
  downloading: 'info',
  normalizing: 'info',
  archiving: 'info',
}

function statusLabel(status: string): string {
  return t(STATUS_KEYS[status] || STATUS_KEYS.pending)
}

function statusSeverity(status: string): string {
  return STATUS_SEVERITY[status] || 'secondary'
}

function reasonLabel(item: PipelineItem): string {
  return item.reason_code ? t(failureReasonKey(item.reason_code)) : ''
}

function durationText(ms: number): string {
  return t('task.items.duration_ms', { n: Math.max(0, Number(ms) || 0) })
}
</script>

<template>
  <AppLoading v-if="loading" variant="inline" size="s" :label="t('task.items.loading')" />
  <AppTable v-else :value="items" size="small" data-key="standard_number">
    <Column field="standard_number" :header="t('task.items.col_number')" />
    <Column field="standard_name" :header="t('task.items.col_name')" />
    <Column :header="t('task.items.col_status')">
      <template #body="{ data }">
        <Tag :value="statusLabel(data.status)" :severity="statusSeverity(data.status)" />
      </template>
    </Column>
    <Column :header="t('task.items.col_reason')">
      <template #body="{ data }">
        <div v-if="data.reason_code" class="reason">
          <span class="reason-label">{{ reasonLabel(data) }}</span>
          <span v-if="data.reason" class="reason-raw">{{ data.reason }}</span>
        </div>
        <span v-else class="reason-empty">-</span>
      </template>
    </Column>
    <Column :header="t('task.items.col_duration')">
      <template #body="{ data }">{{ durationText(data.duration_ms) }}</template>
    </Column>
  </AppTable>
</template>

<style scoped>
.reason {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}
.reason-label {
  color: var(--danger);
  font-size: var(--font-size-12);
}
.reason-raw {
  color: var(--text-dim);
  font-size: var(--font-size-11);
}
.reason-empty {
  color: var(--text-dim);
}
</style>
