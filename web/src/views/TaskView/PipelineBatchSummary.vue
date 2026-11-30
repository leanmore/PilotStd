<script setup lang="ts">
/**
 * PipelineBatchSummary — 批级 partial 提示 + 逐条处理明细（颗粒度审计批次3 D-05/D-06 前端）。
 *
 * 数据来源：
 *   - 汇总（成功/失败计数）来自 `GET /api/pipeline/{run_id}/items` 的 `by_status`
 *     （整次运行口径，固定含全部状态键）；
 *   - 明细表按状态过滤时再次请求同端点（只读，G-051）。
 *
 * 展示规则（批级语义）：
 *   - 全部成功 / 无失败 → 不显示（避免正常批次多一条噪声提示）；
 *   - 有成功且有失败 → warning 徽标 "N 成功 / M 失败"（= partial）；
 *   - 失败且无成功 → danger 徽标 "本批全部失败（F 条）"。
 *
 * 为什么独立组件：TaskView.vue 已处 G-010 警告档基线（不允许增长），
 * 把"取数 + 弹窗 + 明细表"整块拆出，TaskView 只留一行标签。
 */
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Tag from 'primevue/tag'
import { getPipelineItems } from '@/api/tasks'
import { isTerminalRunStatus } from '@/utils/pipelineRunView'
import type { PipelineItem, PipelineItemsResponse } from '@/types/task'
import AppButton from '@/components/ui/AppButton.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppSelect from '@/components/ui/AppSelect.vue'
import PipelineItemsTable from './PipelineItemsTable.vue'

defineOptions({ name: 'PipelineBatchSummary' })

const props = withDefaults(
  defineProps<{
    runId: string | null
    runStatus: string
    /** 明细一次最多拉取条数（后端上限 200） */
    pageSize?: number
  }>(),
  { pageSize: 200 },
)

const { t } = useI18n()

const summary = ref<PipelineItemsResponse | null>(null)
const items = ref<PipelineItem[]>([])
const loading = ref(false)
const dialogVisible = ref(false)
const statusFilter = ref('')

const succeeded = computed(() => {
  const by = summary.value?.by_status || {}
  return (by.archived || 0) + (by.normalized || 0) + (by.downloaded || 0)
})
const failed = computed(() => summary.value?.by_status?.failed || 0)
const total = computed(() => summary.value?.run_total || 0)
const allFailed = computed(() => failed.value > 0 && succeeded.value === 0)

/** 状态筛选项：全部 + 本批出现过的状态（无出现的状态不占位） */
const filterOptions = computed(() => {
  const by = summary.value?.by_status || {}
  const options = [{ label: t('task.items.filter_all'), value: '' }]
  for (const [status, count] of Object.entries(by)) {
    if (!count) continue
    options.push({ label: `${t(`task.items.status.${status}`)} (${count})`, value: status })
  }
  return options
})

async function loadSummary(): Promise<void> {
  if (!props.runId || !isTerminalRunStatus(props.runStatus)) return
  loading.value = true
  try {
    const resp = await getPipelineItems(props.runId, { limit: props.pageSize })
    summary.value = resp
    items.value = resp.items || []
  } catch {
    summary.value = null
    items.value = []
  } finally {
    loading.value = false
  }
}

async function reloadItems(): Promise<void> {
  if (!props.runId) return
  loading.value = true
  try {
    const resp = await getPipelineItems(props.runId, {
      status: statusFilter.value || undefined,
      limit: props.pageSize,
    })
    summary.value = resp
    items.value = resp.items || []
  } catch {
    items.value = []
  } finally {
    loading.value = false
  }
}

function openDialog(): void {
  dialogVisible.value = true
  void reloadItems()
}

watch(
  () => [props.runId, props.runStatus],
  () => {
    statusFilter.value = ''
    void loadSummary()
  },
  { immediate: true },
)
</script>

<template>
  <div v-if="summary && total > 0 && failed > 0" class="batch-banner">
    <Tag
      :severity="allFailed ? 'danger' : 'warn'"
      :value="allFailed
        ? t('task.items.batch_failed', { f: failed })
        : t('task.items.batch_partial', { s: succeeded, f: failed })"
    />
    <AppButton size="s" type="ghost" icon="pi pi-list" :label="t('task.items.view_detail')" @click="openDialog" />
  </div>

  <AppDialog v-model:visible="dialogVisible" :header="t('task.items.title')" modal>
    <div class="items-toolbar">
      <AppSelect v-model="statusFilter" :options="filterOptions" size="s" @change="reloadItems" />
      <span class="items-total">{{ t('task.items.total', { n: summary?.total || 0 }) }}</span>
    </div>
    <PipelineItemsTable :items="items" :loading="loading" />
  </AppDialog>
</template>

<style scoped>
.batch-banner {
  display: flex;
  align-items: center;
  gap: var(--space-12);
  padding: var(--space-10) var(--space-14);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface);
}
.items-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-12);
  margin-bottom: var(--space-12);
}
.items-total {
  color: var(--text-secondary);
  font-size: var(--font-size-12);
}
</style>
