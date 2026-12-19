<script setup lang="ts">
defineOptions({ name: 'TaskManager' })
// TaskManager.vue — 任务队列管理界面
import { useI18n } from 'vue-i18n'
import { ref, computed, onMounted, onUnmounted } from 'vue'
import http from '@/api/http'
import { getItem, setItem } from '@/lib/storage'
import Column from 'primevue/column'
import Tag from 'primevue/tag'
import ProgressBar from 'primevue/progressbar'
import AppTable from '@/components/ui/AppTable.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppSelectButton from '@/components/ui/AppSelectButton.vue'
import { appToast } from '@/composables/useAppToast'

interface TaskItem {
  task_id: string
  task_type: string
  status: string
  total_items: number
  completed_items: number
  failed_items: number
  retry_count: number
  max_retries: number
  queue_name: string
  error_log: string
  result_json: string
  created_at: string
  started_at: string
  finished_at: string
}

const { t } = useI18n()

const tasks = ref<TaskItem[]>([])
const total = ref(0)
const page = ref(Number(getItem('taskmgr_page')) || 0)
const filter = ref('')

function onPage(e: { page: number }) {
  page.value = e.page
  setItem('taskmgr_page', String(e.page))
  loadTasks()
}
const loading = ref(false)
const detailTask = ref<TaskItem | null>(null)

const statusOptions = computed(() => [
  { label: t('task.manager.filter_all'), value: '' },
  { label: t('task.manager.status.pending'), value: 'pending' },
  { label: t('task.manager.status.running'), value: 'running' },
  { label: t('task.manager.status.completed'), value: 'completed' },
  { label: t('task.manager.filter_failed'), value: 'failed' },
])

async function loadTasks() {
  loading.value = true
  try {
    const params: Record<string, unknown> = { page: page.value + 1, page_size: 30 }
    if (filter.value) params.status = filter.value
    const r = await http.get('/tasks', { params, routeTag: '/settings' })
    tasks.value = r.data.items
    total.value = r.data.total
  // 任务列表加载失败只吞掉不提示，loading 复位后表格保留初始空表或上一次列表。
  // 管理员会把请求失败误当成没有任务，pending/running/failed 条目都看不见，只能刷新页面重试。
  } catch { /* ignore */ }
  finally { loading.value = false }
}

function getStatusSeverity(s: string): 'success' | 'danger' | 'info' | 'warn' | 'secondary' {
  const map: Record<string, 'success' | 'danger' | 'info' | 'warn' | 'secondary'> = {
    completed: 'success', failed: 'danger', running: 'info',
    pending: 'warn', cancelled: 'secondary', paused: 'warn',
  }
  return map[s] || 'secondary'
}

function statusLabel(s: string): string {
  const map: Record<string, string> = {
    pending: t('task.manager.status.pending'), running: t('task.manager.status.running'),
    completed: t('task.manager.status.completed'), failed: t('task.manager.status.failed'),
    cancelled: t('task.manager.status.cancelled'), paused: t('task.manager.status.paused'),
  }
  return map[s] || s
}

function progress(task: TaskItem): number {
  if (task.total_items === 0) return task.status === 'completed' ? 100 : 0
  return Math.round((task.completed_items / task.total_items) * 100)
}

async function retryTask(taskId: string) {
  try { await http.post(`/tasks/${taskId}/retry`); await loadTasks() }
  // NEW-16：重试失败必须提示
  catch (e) { appToast.error({ key: 'task.manager.retry_failed', detail: String((e as Error)?.message ?? e) }) }
}

async function cancelTask(taskId: string) {
  try { await http.post(`/tasks/${taskId}/cancel`); await loadTasks() }
  // NEW-16：取消失败必须提示
  catch (e) { appToast.error({ key: 'task.manager.cancel_failed', detail: String((e as Error)?.message ?? e) }) }
}

function showDetail(task: TaskItem) { detailTask.value = task }

onMounted(loadTasks)

// ── 管道历史 ──
const subTab = ref<'tasks' | 'runs'>('tasks')
interface PipelineRunItem {
  run_id: string; current_step: string; status: string; progress: number
  error_message: string; created_at: string; updated_at: string
}
const runs = ref<PipelineRunItem[]>([])
const runsTotal = ref(0)
const runsPage = ref(0)
const runsLoading = ref(false)

async function loadPipelineRuns() {
  runsLoading.value = true
  try {
    const r = await http.get('/tasks/runs', { params: { page: runsPage.value + 1, page_size: 20 } })
    runs.value = r.data.items; runsTotal.value = r.data.total
  } catch { /* ignore */ }
  finally { runsLoading.value = false }
}

function onRunsPage(e: { page: number }) { runsPage.value = e.page; loadPipelineRuns() }

// D-2：任务/管道进度每 30 秒自动刷新，让周期汇报与页面进度保持同步
let refreshTimer: ReturnType<typeof setInterval> | null = null
onMounted(() => {
  refreshTimer = setInterval(() => {
    if (subTab.value === 'tasks') loadTasks()
    else loadPipelineRuns()
  }, 30_000)
})
onUnmounted(() => {
  if (refreshTimer) clearInterval(refreshTimer)
})

function stepLabel(s: string) {
  const map: Record<string, string> = { scan: t('task.step.scan'), query: t('task.step.query'), download: t('task.step.download'), normalize: t('task.step.normalize'), archive: t('task.step.archive') }
  return map[s] || s
}
</script>

<template>
  <div>
    <!-- 子Tab切换 -->
    <div style="display:flex;gap:0;margin-bottom:var(--space-8);border:1px solid var(--border);border-radius:var(--radius);overflow:hidden;width:fit-content">
      <AppButton :class="['subtab', { active: subTab === 'tasks' }]" @click="subTab = 'tasks'; loadTasks()"
  size="s"
  type="ghost"
  bare
>{{ t('task.manager.tab_tasks') }}</AppButton>
      <AppButton :class="['subtab', { active: subTab === 'runs' }]" @click="subTab = 'runs'; loadPipelineRuns()"
  size="s"
  type="ghost"
  bare
>{{ t('task.manager.tab_runs') }}</AppButton>
    </div>

    <!-- 后台任务 -->
    <template v-if="subTab === 'tasks'">
    <div class="toolbar">
      <!-- 状态筛选：分段单选（不是下拉，交互形态保持不变）。
           C3 批次已产出 AppSelectButton（components/ui/AppSelectButton.vue），直接复用；
           size 由 PrimeVue 的 small 改为 DS 三档的 s（AppSelectButton 内部映射到 small）。 -->
      <AppSelectButton v-model="filter" :options="statusOptions" option-label="label" option-value="value" size="s" @change="loadTasks" />
<AppButton
        :label="t('task.manager.refresh')"
        icon="pi pi-refresh"
        :loading="loading"
        @click="loadTasks"
        size="s"
        type="secondary"
        outlined
      />
      <span style="font-size:var(--font-size-12);color:var(--text-dim);margin-left:auto">{{ t('task.manager.total', { n: total }) }}</span>
    </div>

    <AppTable :value="tasks" striped-rows size="small" class="mt-2" paginator :rows="30" :total-records="total" @page="onPage">
      <Column field="task_id" :header="t('task.manager.col_task_id')" style="min-width:130px">
        <template #body="{ data }"><code style="font-size:var(--font-size-11)">{{ data.task_id.slice(0, 12) }}</code></template>
      </Column>
      <Column field="task_type" :header="t('task.manager.col_type')" style="min-width:80px">
        <template #body="{ data }">
          <Tag severity="info" :value="data.task_type" />
        </template>
      </Column>
      <Column :header="t('task.manager.col_status')" style="min-width:70px">
        <template #body="{ data }">
          <Tag :severity="getStatusSeverity(data.status)" :value="statusLabel(data.status)" />
        </template>
      </Column>
      <Column :header="t('task.manager.col_progress')" style="min-width:120px">
        <template #body="{ data }">
          <ProgressBar :value="progress(data)" :style="{ height: '6px' }" v-if="data.total_items > 0" />
          <span v-else style="font-size:var(--font-size-12);color:var(--text-dim)">--</span>
        </template>
      </Column>
      <Column field="queue_name" :header="t('task.manager.col_queue')" style="min-width:60px">
        <template #body="{ data }"><span style="font-size:var(--font-size-12)">{{ data.queue_name }}</span></template>
      </Column>
      <Column field="created_at" :header="t('task.manager.col_created')" style="min-width:130px">
        <template #body="{ data }"><span style="font-size:var(--font-size-11)">{{ data.created_at.slice(0, 19) }}</span></template>
      </Column>
      <Column :header="t('task.manager.col_action')" style="min-width:90px">
        <template #body="{ data }">
          <div style="display:flex;gap:var(--space-4)">
            <AppButton
              icon="pi pi-refresh"
              v-if="data.status === 'failed'"
              @click="retryTask(data.task_id)"
              size="s"
              type="ghost"
              rounded
            />
            <AppButton
        icon="pi pi-times"
        v-if="data.status === 'running'"
        size="s"
        text
        type="danger"
        :title="t('task.stop')"
        @click="cancelTask(data.task_id)"
      />
            <AppButton
              icon="pi pi-info-circle"
              @click="showDetail(data)"
              size="s"
              type="ghost"
              rounded
            />
          </div>
        </template>
      </Column>
    </AppTable>

    <AppDialog :visible="!!detailTask" :header="t('task.manager.detail_title')" :modal="true" :style="{ width: '500px' }" @hide="detailTask = null">
      <div v-if="detailTask" style="font-size:var(--font-size-13)">
        <p><strong>{{ t('task.manager.field_task_id') }}</strong> {{ detailTask.task_id }}</p>
        <p><strong>{{ t('task.manager.field_type') }}</strong> {{ detailTask.task_type }}</p>
        <p><strong>{{ t('task.manager.field_status') }}</strong> {{ statusLabel(detailTask.status) }}</p>
        <p><strong>{{ t('task.manager.field_retry') }}</strong> {{ detailTask.retry_count }}/{{ detailTask.max_retries }}</p>
        <p><strong>{{ t('task.manager.field_created') }}</strong> {{ detailTask.created_at }}</p>
        <p v-if="detailTask.started_at"><strong>{{ t('task.manager.field_started') }}</strong> {{ detailTask.started_at }}</p>
        <p v-if="detailTask.finished_at"><strong>{{ t('task.manager.field_finished') }}</strong> {{ detailTask.finished_at }}</p>
        <div v-if="detailTask.error_log" style="margin-top:var(--space-8);padding:var(--space-8);background:var(--surface);border-radius:var(--ds-radius-xs)">
          <strong style="color:var(--danger)">{{ t('task.manager.field_error') }}</strong>
          <pre style="font-size:var(--font-size-11);white-space:pre-wrap;margin:var(--space-4) 0">{{ detailTask.error_log }}</pre>
        </div>
      </div>
    </AppDialog>
    </template>

    <!-- 管道历史 -->
    <template v-if="subTab === 'runs'">
      <div class="toolbar">
<AppButton
          :label="t('task.manager.refresh')"
          icon="pi pi-refresh"
          :loading="runsLoading"
          @click="loadPipelineRuns"
          size="s"
          type="secondary"
          outlined
        />
        <span style="font-size:var(--font-size-12);color:var(--text-dim);margin-left:auto">{{ t('task.manager.total', { n: runsTotal }) }}</span>
      </div>
      <AppTable :value="runs" striped-rows size="small" class="mt-2" paginator :rows="20" :total-records="runsTotal" @page="onRunsPage">
        <Column field="run_id" header="Run ID" style="min-width:130px">
          <template #body="{ data }"><code style="font-size:var(--font-size-11)">{{ data.run_id.slice(0, 12) }}</code></template>
        </Column>
        <Column :header="t('task.manager.col_stage')" style="min-width:80px">
          <template #body="{ data }"><Tag severity="info" :value="stepLabel(data.current_step)" /></template>
        </Column>
        <Column :header="t('task.manager.col_status')" style="min-width:70px">
          <template #body="{ data }">
            <Tag :severity="getStatusSeverity(data.status)" :value="statusLabel(data.status)" />
          </template>
        </Column>
        <Column :header="t('task.manager.col_progress')" style="min-width:100px">
          <template #body="{ data }">
            <ProgressBar :value="data.progress" :style="{ height: '6px' }" />
          </template>
        </Column>
        <Column field="created_at" :header="t('task.manager.col_created')" style="min-width:130px">
          <template #body="{ data }"><span style="font-size:var(--font-size-11)">{{ (data.created_at || '').slice(0, 19) }}</span></template>
        </Column>
        <Column field="error_message" :header="t('task.manager.col_error')" style="min-width:100px">
          <template #body="{ data }">
            <span v-if="data.error_message" style="font-size:var(--font-size-11);color:var(--danger)">{{ data.error_message.slice(0, 50) }}</span>
            <span v-else style="font-size:var(--font-size-11);color:var(--text-dim)">--</span>
          </template>
        </Column>
      </AppTable>
    </template>
  </div>
</template>

<style scoped>
.toolbar { display: flex; align-items: center; gap: var(--space-8); flex-wrap: wrap; }
.subtab { padding: var(--space-6) var(--space-14); border: none; background: none; color: var(--text-dim); cursor: pointer; font-size: var(--font-size-12); border-right: 1px solid var(--border); }
.subtab:last-child { border-right: none; }
.subtab.active { background: var(--primary-bg); color: var(--primary); font-weight: var(--font-weight-semibold); }
</style>
