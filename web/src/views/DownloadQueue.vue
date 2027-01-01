<script setup lang="ts">
/**
 * DownloadQueue — 下载/任务队列。
 *
 * 颗粒度审计 D-04：列表不再只有 task_id/type/status/items——展开行展示**逐条结果**
 * （标准号/标准名/状态/失败分类/原始原因/重试次数/下次重试时间），
 * 数据来自 `GET /api/tasks` 的 `result`（后端已解析 result_json，前端不再自己解析）。
 * 状态与失败原因一律走 i18n（三语），失败原因机器键 → 可读文案映射见 `utils/failureReason`。
 */
defineOptions({ name: 'DownloadQueue' })
import { ref, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import Column from 'primevue/column'
import Tag from 'primevue/tag'
import { getTasks, cancelTask as cancelTaskApi } from '@/api/tasks'
import type { TaskItem } from '@/api/tasks'
import type { RouteTag } from '@/types/route-tag'
import { failureReasonKey } from '@/utils/failureReason'
import AppTable from '@/components/ui/AppTable.vue'
import AppButton from '@/components/ui/AppButton.vue'
import PageContainer from '@/components/ui/PageContainer.vue'
import AppCard from '@/components/ui/AppCard.vue'

const { t, locale } = useI18n()
const tasks = ref<TaskItem[]>([])
const loading = ref(false)
const expandedRows = ref<Record<string, boolean>>({})
const formatTime = (iso: string) => new Date(iso).toLocaleString(locale.value)

// 显式 key 映射（禁止动态拼 key：G-040 静态扫描看不到，漏翻无从发现）
const STATUS_KEYS: Record<string, string> = {
  pending: 'download.queue.status.pending',
  running: 'download.queue.status.running',
  completed: 'download.queue.status.completed',
  failed: 'download.queue.status.failed',
  cancelled: 'download.queue.status.cancelled',
  paused: 'download.queue.status.paused',
}
const STATUS_SEVERITY: Record<string, string> = {
  running: 'info',
  completed: 'success',
  failed: 'danger',
  pending: 'secondary',
  paused: 'warn',
  cancelled: 'secondary',
}

function statusLabel(status: string): string {
  return t(STATUS_KEYS[status] || 'download.queue.status.unknown')
}

function statusSeverity(status: string): string {
  return STATUS_SEVERITY[status] || 'secondary'
}

function reasonLabel(code: string | undefined): string {
  return code ? t(failureReasonKey(code)) : ''
}

const fetchTasks = async (routeTag?: RouteTag) => {
  loading.value = true
  try {
    const resp = await getTasks(routeTag ? { routeTag } : undefined)
    tasks.value = resp.data.items || []
  // 下载队列加载失败只吞掉，loading 在 finally 复位但 tasks 保留初始空表或旧数据。
  // 用户会把失败当成队列为空、看不到排队任务，而页面只在 onMounted 拉一次，只能刷新或重新进入重试。
  } catch { /* ignore */ } finally { loading.value = false }
}

const cancelTask = async (id: string) => {
  try {
    await cancelTaskApi(id)
    fetchTasks('/download-queue')
  // 取消任务抛异常只吞掉、不提示也不刷新（只有成功才 fetchTasks）：条目还在就说明没取消成功，用户可再点一次；失败不可见，任务其实仍留在后端队列。
  } catch { /* ignore */ }
}

onMounted(() => fetchTasks('/download-queue'))
</script>

<template>
  <PageContainer :max-width="900" :title="t('download.queue.title')">
    <AppCard>
      <template #content>
        <div class="header-row">
          <span class="text-sm" v-if="tasks.length">{{ t('download.queue.total', { n: tasks.length }) }}</span>
          <AppButton
            icon="pi pi-refresh"
            @click="fetchTasks()"
            size="s"
            type="ghost"
          />
        </div>
        <AppTable
          v-if="tasks.length"
          v-model:expanded-rows="expandedRows"
          :value="tasks"
          data-key="task_id"
          size="small"
        >
          <Column expander />
          <Column field="task_id" :header="t('download.queue.col_task_id')" />
          <Column field="task_type" :header="t('download.queue.col_type')" />
          <Column :header="t('download.queue.col_status')">
            <template #body="{ data }">
              <Tag :value="statusLabel(data.status)" :severity="statusSeverity(data.status)" />
            </template>
          </Column>
          <Column field="total_items" :header="t('download.queue.col_items')" />
          <Column :header="t('download.queue.col_created')">
            <template #body="{ data }">{{ formatTime(data.created_at) }}</template>
          </Column>
          <Column :header="t('download.queue.col_action')">
            <template #body="{ data }">
              <AppButton
                v-if="data.status === 'running'"
                icon="pi pi-times"
                text
                size="s"
                type="danger"
                :title="t('task.stop')"
                @click="cancelTask(data.task_id)"
              />
            </template>
          </Column>

          <!-- D-04：展开行 = 逐条结果（失败标准号 + 分类 + 原始原因 + 重试状态） -->
          <template #expansion="{ data }">
            <div class="task-detail">
              <template v-if="data.result && data.result.standard_number">
                <div class="detail-row">
                  <span class="detail-label">{{ t('download.queue.expand.standard_number') }}</span>
                  <span class="detail-value">{{ data.result.standard_number }}</span>
                </div>
                <div class="detail-row" v-if="data.result.standard_name">
                  <span class="detail-label">{{ t('download.queue.expand.standard_name') }}</span>
                  <span class="detail-value">{{ data.result.standard_name }}</span>
                </div>
                <div class="detail-row">
                  <span class="detail-label">{{ t('download.queue.expand.status') }}</span>
                  <Tag :value="statusLabel(data.status)" :severity="statusSeverity(data.status)" />
                </div>
                <div class="detail-row" v-if="data.result.reason_code">
                  <span class="detail-label">{{ t('download.queue.expand.reason') }}</span>
                  <Tag severity="danger" :value="reasonLabel(data.result.reason_code)" />
                </div>
                <div class="detail-row" v-if="data.result.error_message">
                  <span class="detail-label">{{ t('download.queue.expand.error') }}</span>
                  <span class="detail-value detail-error">{{ data.result.error_message }}</span>
                </div>
                <div class="detail-row" v-if="data.result.retry_count != null">
                  <span class="detail-label">{{ t('download.queue.expand.retry') }}</span>
                  <span class="detail-value">{{ data.result.retry_count }} / {{ data.result.max_retries ?? data.max_retries }}</span>
                </div>
                <div class="detail-row" v-if="data.result.next_retry_at">
                  <span class="detail-label">{{ t('download.queue.expand.next_retry') }}</span>
                  <span class="detail-value">{{ data.result.next_retry_at }}</span>
                </div>
              </template>
              <p v-else-if="data.error_log" class="detail-error">{{ data.error_log }}</p>
              <p v-else class="detail-empty">{{ t('download.queue.expand.empty') }}</p>
            </div>
          </template>
        </AppTable>
        <p v-else-if="!loading" class="empty">{{ t('download.queue.empty') }}</p>
      </template>
    </AppCard>
  </PageContainer>
</template>

<style scoped>
.header-row { display: flex; justify-content: space-between; align-items: center; margin-bottom: var(--space-12); }
.text-sm { font-size: var(--font-size-13); color: var(--text-secondary); }
.empty { padding: var(--space-32) 0; text-align: center; color: var(--text-secondary); }
.task-detail { display: flex; flex-direction: column; gap: var(--space-6); padding: var(--space-8) var(--space-12); }
.detail-row { display: flex; align-items: baseline; gap: var(--space-8); }
.detail-label { color: var(--text-secondary); font-size: var(--font-size-12); }
.detail-value { color: var(--text); font-size: var(--font-size-12); word-break: break-all; }
.detail-error { color: var(--danger); }
.detail-empty { color: var(--text-dim); font-size: var(--font-size-12); }
</style>
