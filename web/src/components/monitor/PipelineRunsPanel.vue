<script setup lang="ts">
/**
 * PipelineRunsPanel — 链路（批处理管道运行）只读区块（颗粒度审计批次4 T-04）。
 *
 * 数据来源：`GET /api/monitor/pipeline-runs`（由父页面加载后以 props 传入）。
 * 展示最近批处理的 run 终态 / 来源 / 总耗时 / 阶段列表；展开行看每阶段状态、耗时、计数、错误。
 * 只读：无任何写操作，不提供重跑/停止/重启。
 */
defineOptions({ name: 'PipelineRunsPanel' })

import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Column from 'primevue/column'
import Badge from 'primevue/badge'
import type { PipelineRunItem, PipelineStageItem } from '@/api/monitorTasks'
import AppButton from '@/components/ui/AppButton.vue'
import AppCard from '@/components/ui/AppCard.vue'
import AppLoading from '@/components/ui/AppLoading.vue'
import AppTable from '@/components/ui/AppTable.vue'

defineProps<{ runs: PipelineRunItem[]; loading?: boolean }>()
const emit = defineEmits<{ (e: 'refresh'): void }>()

const { t, locale } = useI18n()
const expandedRows = ref<Record<string, boolean>>({})

// 显式 key 映射（不动态拼 key），三语缺键由语言包对齐脚本兜底
const OUTCOME_KEY: Record<string, string> = {
  success: 'monitor_tasks.outcome.success',
  partial: 'monitor_tasks.outcome.partial',
  failed: 'monitor_tasks.outcome.failed',
  stopped: 'monitor_tasks.outcome.stopped',
  interrupted: 'monitor_tasks.outcome.interrupted',
  unknown: 'monitor_tasks.outcome.unknown',
}
const OUTCOME_SEVERITY: Record<string, string> = {
  success: 'success',
  partial: 'warn',
  failed: 'danger',
  stopped: 'secondary',
  interrupted: 'secondary',
  unknown: 'secondary',
}
const TRIGGER_KEY: Record<string, string> = {
  web: 'monitor_tasks.pipeline.trigger_web',
  auto: 'monitor_tasks.pipeline.trigger_auto',
  manual: 'monitor_tasks.pipeline.trigger_manual',
  unknown: 'monitor_tasks.trigger.unknown',
}
const STAGE_STATUS_KEY: Record<string, string> = {
  running: 'monitor_tasks.pipeline.stage_status.running',
  completed: 'monitor_tasks.pipeline.stage_status.completed',
  failed: 'monitor_tasks.pipeline.stage_status.failed',
  stopped: 'monitor_tasks.pipeline.stage_status.stopped',
  skipped: 'monitor_tasks.pipeline.stage_status.skipped',
  unknown: 'monitor_tasks.pipeline.stage_status.unknown',
}
const STAGE_STATUS_SEVERITY: Record<string, string> = {
  running: 'info',
  completed: 'success',
  failed: 'danger',
  stopped: 'secondary',
  skipped: 'warn',
  unknown: 'secondary',
}

/** 终态文案 */
const outcomeLabel = (outcome?: string | null): string =>
  t(OUTCOME_KEY[outcome ?? ''] ?? 'monitor_tasks.outcome.unknown')
/** 终态徽标颜色 */
const outcomeSeverity = (outcome?: string | null): string =>
  OUTCOME_SEVERITY[outcome ?? ''] ?? 'secondary'
/** 来源文案（web/auto/manual；历史行 trigger 为空） */
const triggerLabel = (trigger?: string | null): string =>
  t(TRIGGER_KEY[trigger ?? ''] ?? 'monitor_tasks.trigger.unknown')
/** 阶段状态文案 */
const stageStatusLabel = (status?: string | null): string =>
  t(STAGE_STATUS_KEY[status ?? ''] ?? 'monitor_tasks.pipeline.stage_status.unknown')
/** 阶段状态徽标颜色 */
const stageStatusSeverity = (status?: string | null): string =>
  STAGE_STATUS_SEVERITY[status ?? ''] ?? 'secondary'
/** 批次号展示：完整值放 title，列表只给短号 */
const shortRunId = (runId: string): string => (runId ? runId.slice(0, 8) : '-')
/** 时间展示：本地化；空值占位 */
const formatTime = (iso?: string | null): string => (iso ? new Date(iso).toLocaleString(locale.value) : '-')
/** 耗时展示：毫秒；空值占位 */
const formatDuration = (ms?: number | null): string => (ms === null || ms === undefined ? '-' : `${ms} ms`)
/** 阶段名列表（链路区块摘要列） */
const stageNames = (run: PipelineRunItem): string =>
  run.stages.map((stage) => stage.step).join(' → ') || t('monitor_tasks.pipeline.no_stages')
/** 阶段计数展示：`k=v` 列表；无计数占位 */
const countsLabel = (stage: PipelineStageItem): string => {
  const entries = Object.entries(stage.counts ?? {})
  return entries.length ? entries.map(([key, value]) => `${key}=${value}`).join(', ') : '-'
}
</script>

<template>
  <AppCard>
    <template #content>
      <div class="panel-title">{{ t('monitor_tasks.pipeline.title') }}</div>
      <div class="toolbar">
        <span class="hint">{{ t('monitor_tasks.pipeline.hint') }}</span>
        <AppButton
          icon="pi pi-refresh"
          :label="t('monitor_tasks.refresh')"
          size="s"
          type="ghost"
          :loading="loading"
          @click="emit('refresh')"
        />
      </div>

      <AppLoading
        v-if="loading && runs.length === 0"
        variant="skeleton"
        :rows="4"
        :label="t('monitor_tasks.loading')"
      />
      <AppTable
        v-else
        v-model:expanded-rows="expandedRows"
        :value="runs"
        data-key="run_id"
        striped-rows
        size="small"
        :loading="loading"
      >
        <Column expander />
        <Column :header="t('monitor_tasks.pipeline.col_run')">
          <template #body="{ data }">
            <span class="run-id" :title="data.run_id">{{ shortRunId(data.run_id) }}</span>
          </template>
        </Column>
        <Column :header="t('monitor_tasks.pipeline.col_outcome')">
          <template #body="{ data }">
            <Badge :value="outcomeLabel(data.outcome)" :severity="outcomeSeverity(data.outcome)" />
          </template>
        </Column>
        <Column :header="t('monitor_tasks.pipeline.col_trigger')">
          <template #body="{ data }">{{ triggerLabel(data.trigger) }}</template>
        </Column>
        <Column :header="t('monitor_tasks.pipeline.col_started')">
          <template #body="{ data }">{{ formatTime(data.created_at) }}</template>
        </Column>
        <Column :header="t('monitor_tasks.pipeline.col_duration')">
          <template #body="{ data }">{{ formatDuration(data.duration_ms) }}</template>
        </Column>
        <Column :header="t('monitor_tasks.pipeline.col_stages')">
          <template #body="{ data }">
            <span class="stages" :title="stageNames(data)">{{ stageNames(data) }}</span>
          </template>
        </Column>
        <Column :header="t('monitor_tasks.col_error')">
          <template #body="{ data }">{{ data.error_summary || '-' }}</template>
        </Column>

        <template #expansion="slotProps">
          <div class="stage-detail">
            <div class="detail-title">
              {{ t('monitor_tasks.pipeline.stage_title', { n: (slotProps.data.stages ?? []).length }) }}
            </div>
            <AppTable v-if="(slotProps.data.stages ?? []).length" :value="slotProps.data.stages" data-key="step" size="small">
              <Column :header="t('monitor_tasks.pipeline.col_stage')">
                <template #body="{ data }">{{ data.step }}</template>
              </Column>
              <Column :header="t('monitor_tasks.pipeline.col_stage_status')">
                <template #body="{ data }">
                  <Badge :value="stageStatusLabel(data.status)" :severity="stageStatusSeverity(data.status)" />
                </template>
              </Column>
              <Column :header="t('monitor_tasks.pipeline.col_stage_duration')">
                <template #body="{ data }">{{ formatDuration(data.duration_ms) }}</template>
              </Column>
              <Column :header="t('monitor_tasks.pipeline.col_stage_counts')">
                <template #body="{ data }">{{ countsLabel(data) }}</template>
              </Column>
              <Column :header="t('monitor_tasks.pipeline.col_stage_error')">
                <template #body="{ data }">{{ data.error || '-' }}</template>
              </Column>
            </AppTable>
            <div v-else class="hint">{{ t('monitor_tasks.pipeline.no_stages') }}</div>
          </div>
        </template>
      </AppTable>
      <div v-if="!loading && runs.length === 0" class="hint">{{ t('monitor_tasks.pipeline.empty') }}</div>
    </template>
  </AppCard>
</template>

<style scoped>
.panel-title {
  font-size: var(--font-size-15);
  font-weight: var(--font-weight-semibold);
  color: var(--text);
  margin-bottom: var(--space-12);
}
.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-8);
  margin-bottom: var(--space-16);
}
.hint {
  color: var(--text-secondary);
  font-size: var(--font-size-13);
}
.run-id {
  font-size: var(--font-size-12);
  color: var(--text-secondary);
}
.stage-detail {
  padding: var(--space-8) var(--space-12);
}
.detail-title {
  color: var(--text-secondary);
  font-size: var(--font-size-12);
  margin-bottom: var(--space-8);
}
</style>
