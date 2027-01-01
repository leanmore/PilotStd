<script setup lang="ts">
/**
 * MonitorTasksView — “运行与维护”主入口（/monitor/tasks）。
 *
 * 合并设置系统页与旧调度器页的重复入口：
 * - 任务健康：`/api/monitor/task-health`、`/api/monitor/task-runs`（只读）；
 * - 调度：复用 SchedulerStatus 的 `/api/scheduler/status`；
 * - 任务队列：复用 TaskManager 的 `/api/tasks`；
 * - 维护操作：复用 MaintenanceOpsCard 的 `/api/maintenance/ops`。
 * - 缓存维护：复用 CacheMaintenance 的 `/api/cache/stats`、`/api/cache/cleanup`（admin + 审计不变）。
 * - 历史 PDF 回填：ArchivePdfBackfillCard 的 `/api/maintenance/archive-pdf-backfill/*`（admin + CSRF + 审计）。
 *
 * 健康/调度本身只读，不自动重启任务；队列重试/取消与维护操作仍受各自权限、
 * 干跑/确认与审计约束，不能因为合并入口而绕过。
 */
defineOptions({ name: 'MonitorTasksView' })

import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import Column from 'primevue/column'
import Badge from 'primevue/badge'
import { getPipelineRuns, getTaskHealth, getTaskRuns } from '@/api/monitorTasks'
import type { PipelineRunItem, TaskHealthItem, TaskRunItem } from '@/api/monitorTasks'
import { taskLabel, taskLabelOrId } from '@/config/taskLabels'
import type { RouteTag } from '@/types/route-tag'
import { useAppToast } from '@/composables/useAppToast'
import AppButton from '@/components/ui/AppButton.vue'
import AppCard from '@/components/ui/AppCard.vue'
import AppLoading from '@/components/ui/AppLoading.vue'
import AppTable from '@/components/ui/AppTable.vue'
import PageContainer from '@/components/ui/PageContainer.vue'
import PipelineRunsPanel from '@/components/monitor/PipelineRunsPanel.vue'
import SchedulerStatus from '@/views/SchedulerStatus.vue'
import TaskManager from '@/components/TaskManager.vue'
import MaintenanceOpsCard from '@/components/MaintenanceOpsCard.vue'
import CacheMaintenance from '@/components/CacheMaintenance.vue'
import ArchivePdfBackfillCard from '@/components/ArchivePdfBackfillCard.vue'

/** 路由标签：切换页面时由 http 层精确取消本页未完成请求 */
const ROUTE_TAG = '/monitor/tasks' as RouteTag
/** 展开行展示的最近记录条数 */
const RUNS_LIMIT = 5
/** 链路区块展示的最近批处理条数 */
const PIPELINE_LIMIT = 10

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const notify = useAppToast()

type OpsTab = 'schedule' | 'health' | 'queue' | 'maintenance'
const OPS_TABS: ReadonlyArray<{ key: OpsTab; labelKey: string }> = [
  { key: 'schedule', labelKey: 'monitor_tasks.tabs.schedule' },
  { key: 'health', labelKey: 'monitor_tasks.tabs.health' },
  { key: 'queue', labelKey: 'monitor_tasks.tabs.queue' },
  { key: 'maintenance', labelKey: 'monitor_tasks.tabs.maintenance' },
]

/**
 * 当前标签由 router query 派生（唯一状态源）；缺省/非法值回退健康视图。
 * 旧 /scheduler 重定向到 ?tab=schedule，无需额外初始化逻辑。
 */
const activeTab = computed<OpsTab>(() => {
  const raw = Array.isArray(route.query.tab) ? route.query.tab[0] : route.query.tab
  return OPS_TABS.find(tab => tab.key === raw)?.key ?? 'health'
})

/** 点击标签写入 query；刷新/书签/旧 /scheduler 深链都回到同一视图。 */
function selectTab(tab: OpsTab) {
  // 同值跳过，避免重复导航；非法 tab 下点健康仍会把 URL 归一到合法值。
  if (route.query.tab === tab) return
  void router.replace({ query: { ...route.query, tab }, hash: route.hash })
}

const tasks = ref<TaskHealthItem[]>([])
const loading = ref(false)
const expandedRows = ref<Record<string, boolean>>({})
const runsByTask = ref<Record<string, TaskRunItem[]>>({})
const runsLoading = ref<Record<string, boolean>>({})
const pipelineRuns = ref<PipelineRunItem[]>([])
const pipelineLoading = ref(false)

// 状态 / 触发方式 / 停滞原因一律走显式 key 映射，避免动态拼接 key 无法被 i18n 检查覆盖
const STATUS_KEY: Record<string, string> = {
  success: 'monitor_tasks.status.success',
  partial: 'monitor_tasks.status.partial',
  failed: 'monitor_tasks.status.failed',
  skipped: 'monitor_tasks.status.skipped',
  unknown: 'monitor_tasks.status.unknown',
}
const TRIGGER_KEY: Record<string, string> = {
  cron: 'monitor_tasks.trigger.cron',
  manual: 'monitor_tasks.trigger.manual',
  startup: 'monitor_tasks.trigger.startup',
}
const REASON_KEY: Record<string, string> = {
  overdue: 'monitor_tasks.reason.overdue',
  consecutive_failures: 'monitor_tasks.reason.consecutive_failures',
  never_run: 'monitor_tasks.reason.never_run',
}

/** 状态文案（无历史记录时显示「未执行」） */
const statusLabel = (status?: string | null): string =>
  status ? t(STATUS_KEY[status] ?? 'monitor_tasks.status.unknown') : t('monitor_tasks.status.never')

/** 状态徽标语义色 */
const statusSeverity = (status?: string | null): string => {
  if (status === 'success') return 'success'
  if (status === 'partial') return 'warn'
  if (status === 'failed') return 'danger'
  if (status === 'skipped') return 'warn'
  return 'secondary'
}

/** 触发方式文案 */
const triggerLabel = (trigger?: string | null): string =>
  t(TRIGGER_KEY[trigger ?? ''] ?? 'monitor_tasks.trigger.unknown')

/**
 * 停滞/异常原因文案（T-03 结构化：code + 三语 message_key + detail）。
 * 优先按 message_key 翻译（缺键回退 code 映射），detail 作为悬浮提示给排障信息。
 */
const reasonsLabel = (task: TaskHealthItem): string => {
  const reasons = task.reasons ?? []
  if (!reasons.length) return '-'
  return reasons.map((reason) => t(reason.message_key || REASON_KEY[reason.code] || 'monitor_tasks.reason.unknown')).join(', ')
}

/** 原因 detail（脱敏后的最近失败摘要等），作为 tooltip */
const reasonsDetail = (task: TaskHealthItem): string => {
  const reasons = task.reasons ?? []
  return reasons.map((reason) => reason.detail).filter((detail) => detail && detail !== '-').join(' | ')
}

/** 时间展示：本地化；空值显示占位符 */
const formatTime = (iso?: string | null): string =>
  iso ? new Date(iso).toLocaleString(locale.value) : '-'

/** 耗时展示：毫秒；空值显示占位符 */
const formatDuration = (ms?: number | null): string =>
  ms === null || ms === undefined ? '-' : `${ms} ms`

/** 成功率展示：百分比；无执行记录显示占位符 */
const formatRate = (rate?: number | null): string =>
  rate === null || rate === undefined ? '-' : `${Math.round(rate * 100)}%`

/** 加载健康度（首屏 + 手动刷新） */
const loadHealth = async (): Promise<void> => {
  loading.value = true
  try {
    const resp = await getTaskHealth({ routeTag: ROUTE_TAG })
    tasks.value = resp.data.tasks ?? []
  } catch (e) {
    console.error('load task health failed:', e) // i18n-allow: 开发者日志
    notify.error({ key: 'monitor_tasks.load_failed' })
  } finally {
    loading.value = false
  }
}

/** 加载最近批处理的链路摘要（T-04；只读） */
const loadPipelines = async (): Promise<void> => {
  pipelineLoading.value = true
  try {
    const resp = await getPipelineRuns({ limit: PIPELINE_LIMIT }, { routeTag: ROUTE_TAG })
    pipelineRuns.value = resp.data.items ?? []
  } catch (e) {
    console.error('load pipeline runs failed:', e) // i18n-allow: 开发者日志
    notify.error({ key: 'monitor_tasks.pipeline.load_failed' })
  } finally {
    pipelineLoading.value = false
  }
}

/** 刷新整页（任务健康度 + 链路） */
const refreshAll = (): void => {
  void loadHealth()
  void loadPipelines()
}

/** 展开行时按任务懒加载最近执行记录（同一任务只取一次） */
const loadRuns = async (taskId: string): Promise<void> => {
  if (runsByTask.value[taskId]) return
  runsLoading.value = { ...runsLoading.value, [taskId]: true }
  try {
    const resp = await getTaskRuns({ task_id: taskId, limit: RUNS_LIMIT }, { routeTag: ROUTE_TAG })
    runsByTask.value = { ...runsByTask.value, [taskId]: resp.data.items ?? [] }
  } catch (e) {
    console.error('load task runs failed:', e) // i18n-allow: 开发者日志
    notify.error({ key: 'monitor_tasks.runs_failed' })
  } finally {
    runsLoading.value = { ...runsLoading.value, [taskId]: false }
  }
}

/** DataTable 行展开事件：按需拉取该任务历史 */
const onRowExpand = (event: { data?: TaskHealthItem }): void => {
  const taskId = event?.data?.task_id
  if (taskId) void loadRuns(taskId)
}

onMounted(() => {
  refreshAll()
})
</script>

<template>
  <PageContainer :max-width="1200" :title="t('monitor_tasks.title')">
    <div class="ops-tabs" role="tablist" :aria-label="t('monitor_tasks.title')">
      <AppButton
        v-for="tab in OPS_TABS"
        :key="tab.key"
        class="ops-tab"
        :class="{ active: activeTab === tab.key }"
        :label="t(tab.labelKey)"
        size="s"
        type="ghost"
        bare
        role="tab"
        :aria-selected="activeTab === tab.key"
        :data-testid="`ops-tab-${tab.key}`"
        @click="selectTab(tab.key)"
      />
    </div>

    <template v-if="activeTab === 'health'">
    <AppCard>
      <template #content>
        <div class="toolbar">
          <span class="hint">{{ t('monitor_tasks.hint') }}</span>
          <AppButton
            icon="pi pi-refresh"
            :label="t('monitor_tasks.refresh')"
            size="s"
            type="ghost"
            :loading="loading || pipelineLoading"
            @click="refreshAll"
          />
        </div>

        <AppLoading
          v-if="loading && tasks.length === 0"
          variant="skeleton"
          :rows="6"
          :label="t('monitor_tasks.loading')"
        />
        <AppTable
          v-else
          v-model:expanded-rows="expandedRows"
          :value="tasks"
          data-key="task_id"
          striped-rows
          size="small"
          :loading="loading"
          @row-expand="onRowExpand"
        >
          <Column expander />
          <Column :header="t('monitor_tasks.col_task')">
            <template #body="{ data }">
              <span class="task-label" :title="data.task_id">{{ taskLabelOrId(data.task_id, t) }}</span>
              <span v-if="taskLabel(data.task_id, t)" class="task-id">{{ data.task_id }}</span>
            </template>
          </Column>
          <Column :header="t('monitor_tasks.col_last_status')">
            <template #body="{ data }">
              <Badge :value="statusLabel(data.last_status)" :severity="statusSeverity(data.last_status)" />
            </template>
          </Column>
          <Column :header="t('monitor_tasks.col_last_run')">
            <template #body="{ data }">{{ formatTime(data.last_run_at) }}</template>
          </Column>
          <Column :header="t('monitor_tasks.col_duration')">
            <template #body="{ data }">{{ formatDuration(data.avg_duration_ms) }}</template>
          </Column>
          <Column :header="t('monitor_tasks.col_success_rate')">
            <template #body="{ data }">{{ formatRate(data.success_rate) }}</template>
          </Column>
          <Column field="consecutive_failures" :header="t('monitor_tasks.col_failures')" />
          <Column :header="t('monitor_tasks.col_stalled')">
            <template #body="{ data }">
              <Badge
                :value="data.stalled ? t('monitor_tasks.stalled_yes') : t('monitor_tasks.stalled_no')"
                :severity="data.stalled ? 'danger' : 'success'"
              />
            </template>
          </Column>
          <Column :header="t('monitor_tasks.col_reasons')">
            <template #body="{ data }">
              <span :title="reasonsDetail(data)">{{ reasonsLabel(data) }}</span>
            </template>
          </Column>
          <Column :header="t('monitor_tasks.col_next_run')">
            <template #body="{ data }">{{ formatTime(data.next_run_at) }}</template>
          </Column>

          <template #expansion="slotProps">
            <div class="runs">
              <div class="runs-title">{{ t('monitor_tasks.recent_title', { n: RUNS_LIMIT }) }}</div>
              <AppLoading
                v-if="runsLoading[slotProps.data.task_id]"
                variant="inline"
                size="s"
                :label="t('monitor_tasks.loading')"
              />
              <AppTable
                v-else
                :value="runsByTask[slotProps.data.task_id] ?? []"
                size="small"
              >
                <Column :header="t('monitor_tasks.col_trigger')">
                  <template #body="{ data }">{{ triggerLabel(data.trigger) }}</template>
                </Column>
                <Column :header="t('monitor_tasks.col_started')">
                  <template #body="{ data }">{{ formatTime(data.started_at) }}</template>
                </Column>
                <Column :header="t('monitor_tasks.col_finished')">
                  <template #body="{ data }">{{ formatTime(data.finished_at) }}</template>
                </Column>
                <Column :header="t('monitor_tasks.col_duration')">
                  <template #body="{ data }">{{ formatDuration(data.duration_ms) }}</template>
                </Column>
                <Column :header="t('monitor_tasks.col_result')">
                  <template #body="{ data }">
                    <Badge :value="statusLabel(data.result)" :severity="statusSeverity(data.result)" />
                  </template>
                </Column>
                <Column :header="t('monitor_tasks.col_reason')">
                  <template #body="{ data }">
                    <span v-if="data.reason_key" :title="data.reason_code">{{ t(data.reason_key) }}</span>
                    <span v-else>-</span>
                  </template>
                </Column>
                <Column :header="t('monitor_tasks.col_summary')">
                  <template #body="{ data }">{{ data.summary || '-' }}</template>
                </Column>
                <Column :header="t('monitor_tasks.col_error')">
                  <template #body="{ data }">{{ data.error_summary || '-' }}</template>
                </Column>
              </AppTable>
              <div
                v-if="!runsLoading[slotProps.data.task_id] && !(runsByTask[slotProps.data.task_id] ?? []).length"
                class="hint"
              >
                {{ t('monitor_tasks.no_runs') }}
              </div>
            </div>
          </template>
        </AppTable>
      </template>
    </AppCard>

    <!-- T-04 链路视图：最近批处理的阶段分布（只读，展开看阶段耗时/计数） -->
    <PipelineRunsPanel
      class="pipeline-block"
      :runs="pipelineRuns"
      :loading="pipelineLoading"
      @refresh="loadPipelines"
    />
    </template>
    <SchedulerStatus v-else-if="activeTab === 'schedule'" embedded :route-tag="ROUTE_TAG" />
    <TaskManager v-else-if="activeTab === 'queue'" />
    <template v-else>
      <MaintenanceOpsCard />
      <CacheMaintenance :route-tag="ROUTE_TAG" />
      <ArchivePdfBackfillCard :route-tag="ROUTE_TAG" />
    </template>
  </PageContainer>
</template>

<style scoped>
.ops-tabs {
  display: flex;
  flex-wrap: wrap;
  align-self: flex-start;
  gap: var(--space-4);
  padding: var(--space-4);
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}
.ops-tab {
  color: var(--text-dim);
  border-radius: var(--radius);
}
.ops-tab.active {
  background: var(--primary-bg);
  color: var(--primary);
  font-weight: var(--font-weight-semibold);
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
.runs {
  padding: var(--space-8) var(--space-12);
}
.task-label {
  display: block;
}
.task-id {
  display: block;
  font-size: var(--font-size-11);
  color: var(--text-secondary);
}
.runs-title {
  color: var(--text-secondary);
  font-size: var(--font-size-12);
  margin-bottom: var(--space-8);
}
.pipeline-block {
  display: block;
  margin-top: var(--space-16);
}
</style>
