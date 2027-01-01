<script setup lang="ts">
defineOptions({ name: 'TaskView' })
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'
import { getSettings } from '@/api'
import { getPipelineRun, stopPipelineRun, resumePipelineRun } from '@/api/tasks'
import type { PipelineRun } from '@/types/task'
import { getItem, setItem, removeItem } from '@/lib/storage'
import { restoreResultsFromStepResults, resolveActiveRun, resumeStartFrom } from '@/utils/taskRestore'
import { useUserPreferences } from '@/composables/useUserPreferences'
import Tag from 'primevue/tag'
import ProgressBar from 'primevue/progressbar'
import { TASK_HISTORY_PAGE_SIZES, resolveRows } from '@/utils/pagination'
import { applyRunToSteps, isTerminalRunStatus, stepSeverity } from '@/utils/pipelineRunView'
import LogBar from '@/components/LogBar.vue'
import TaskHistoryList from './TaskView/TaskHistoryList.vue'
import { formatHistoryTime } from './TaskView/historyTime'
import PipelineBatchSummary from './TaskView/PipelineBatchSummary.vue'
import NameSearchGuidance from '@/components/NameSearchGuidance.vue'
import type { StepState, TaskRecord } from './TaskView/types'
import AppButton from '@/components/ui/AppButton.vue'
import AppSelect from '@/components/ui/AppSelect.vue'
import { useTaskRun } from './TaskView/useTaskRun'

const { t, locale } = useI18n()
const paths = ref<string[]>(['/inbox', '/standards'])
const { taskPath: selectedPath } = useUserPreferences()
const running = ref(false)
const currentStep = ref(-1)

// 步骤名存 key、渲染期翻译；旧版 localStorage 记录只有 label（中文），模板做回退
const steps = ref<StepState[]>([
  { labelKey: 'task.step.scan', icon: 'pi pi-search', status: 'wait', summary: '' },
  { labelKey: 'task.step.query', icon: 'pi pi-globe', status: 'wait', summary: '' },
  { labelKey: 'task.step.download', icon: 'pi pi-download', status: 'wait', summary: '' },
  { labelKey: 'task.step.normalize', icon: 'pi pi-pencil', status: 'wait', summary: '' },
  { labelKey: 'task.step.archive', icon: 'pi pi-folder-open', status: 'wait', summary: '' },
])

const scanResult = ref<any>(null)
const queryResult = ref<any>(null)
const downloadResult = ref<any>(null)
const normalizeResult = ref<any>(null)
const archiveResult = ref<any>(null)
const error = ref('')
const progress = ref(0)

// 管道运行追踪
const runId = ref<string | null>(null)
const runStatus = ref('')
const stopping = ref(false)
const stopRequested = ref(false)
const interruptedRun = ref(false)
const resumeStart = ref(0)
let pollTimer: ReturnType<typeof setInterval> | null = null
let pollFailCount = 0

/** 将后端 PipelineRun 状态映射到本地 steps（纯映射见 utils/pipelineRunView） */
function updateStepsFromRun(run: PipelineRun) {
  applyRunToSteps(steps.value, run, t)
  progress.value = run.progress
  if (run.status === 'failed' && !error.value) {
    error.value = run.error_message || t('task.pipeline_failed')
  }
}

function startPolling() {
  if (!runId.value) return
  pollFailCount = 0
  pollTimer = setInterval(async () => {
    try {
      const run = await getPipelineRun(runId.value!)
      pollFailCount = 0
      runStatus.value = run.status
      updateStepsFromRun(run)
      if (isTerminalRunStatus(run.status)) {
        stopPolling()
        // 终态清除持久化的 runId，避免重进时误恢复旧任务
        removeItem('task_active_run')
      }
    } catch {
      pollFailCount++
      if (pollFailCount >= 3) {
        stopPolling()
        if (!error.value) error.value = t('task.sync_failed')
      }
    }
  }, 2000)
}

function stopPolling() {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null }
}

onBeforeUnmount(() => { stopPolling() })

// ── 进度恢复：页面重进时从后端重建进行中的任务状态 ──
async function restoreActiveRun() {
  const resolved = await resolveActiveRun()
  if (!resolved) return
  runId.value = resolved.runId
  runStatus.value = resolved.run.status
  const restored = restoreResultsFromStepResults(resolved.run.step_results)
  scanResult.value = restored.scan
  queryResult.value = restored.query
  downloadResult.value = restored.download
  normalizeResult.value = restored.normalize
  archiveResult.value = restored.archive
  if (resolved.run.status === 'interrupted') {
    // Web B：阶段级续跑。已完成阶段用 step_results 恢复，下一阶段继续。
    interruptedRun.value = true
    resumeStart.value = resumeStartFrom(restored)
    running.value = false
    updateStepsFromRun(resolved.run)
    steps.value.forEach(s => { if (s.status === 'running') s.status = 'wait' })
    return
  }
  running.value = true
  updateStepsFromRun(resolved.run)
  startPolling()
}

// 任务历史 —— localStorage 持久化
const history = ref<TaskRecord[]>([])
const selectedRecord = ref<TaskRecord | null>(null)

onMounted(() => {
  try {
    history.value = JSON.parse(localStorage.getItem('pilotstd_tasks') || '[]')
  } catch { history.value = [] }
  loadPaths()
  restoreActiveRun()
})

const historyPage = ref(Number(getItem('task_history_page')) || 0)
const historyRows = ref(10)

function onHistoryPage(e: any) {
  historyPage.value = e.page
  setItem('task_history_page', String(e.page))
  const next = resolveRows(e.rows, historyRows.value, TASK_HISTORY_PAGE_SIZES)
  if (next !== historyRows.value) {
    historyRows.value = next
    historyPage.value = 0
  }
}

function saveHistory(status: 'success'|'partial'|'fail'|'stopped') {
  const record: TaskRecord = {
    id: Date.now().toString(36),
    // 存时间点而非格式化文本：列表/详情在显示期按当前语言格式化，切语言后可重绘。
    time: new Date().toISOString(),
    path: selectedPath.value,
    scanCount: scanResult.value?.total || 0,
    queryFound: queryResult.value?.stats?.found || 0,
    dlSuccess: downloadResult.value?.stats?.success || 0,
    normCount: normalizeResult.value?.results?.length || 0,
    status,
    steps: JSON.parse(JSON.stringify(steps.value)),
  }
  history.value.unshift(record)
  // 本地任务历史只保留最近 50 条，unshift 后超过就截掉最旧记录再写 localStorage。
  // 更早的本地历史被永久丢弃，界面只能回看最近 50 条；取 50 的依据待作者确认。
  if (history.value.length > 50) history.value = history.value.slice(0, 50)
  localStorage.setItem('pilotstd_tasks', JSON.stringify(history.value))
}

function viewRecord(r: TaskRecord) { selectedRecord.value = r }
function rerun(r: TaskRecord) { selectedPath.value = r.path; selectedRecord.value = null; runPipeline() }

function deleteRecord(r: TaskRecord) {
  if (!confirm(t('task.delete_confirm'))) return
  history.value = history.value.filter(item => item.id !== r.id)
  localStorage.setItem('pilotstd_tasks', JSON.stringify(history.value))
  if (selectedRecord.value?.id === r.id) selectedRecord.value = null
}

async function loadPaths() {
  try { const r = await getSettings(); paths.value = r.storage?.scan_paths || paths.value } catch (e) { console.warn('读取扫描路径失败，沿用默认值', e) } // i18n-allow: 开发者日志：非关键路径读取失败
}

function setStep(i: number, status: 'wait'|'running'|'done'|'fail', summary = '') {
  steps.value[i].status = status
  steps.value[i].summary = summary
  progress.value = status === 'done' ? ((i + 1) / 5 * 100) : progress.value
}

async function continueRun() {
  if (!runId.value || !interruptedRun.value) return
  try {
    const r = await resumePipelineRun(runId.value)
    if (!r.ok) throw new Error(t('task.resume_failed'))
    interruptedRun.value = false
    await runPipeline(true)
  } catch (e: any) {
    error.value = e.response?.data?.error || e.message || t('task.resume_failed')
  }
}

async function requestStop() {
  if (!runId.value || !running.value || stopping.value) return
  stopping.value = true
  try {
    await stopPipelineRun(runId.value)
    stopRequested.value = true
  } catch (e: any) {
    error.value = e.response?.data?.error || e.message || t('task.stop_failed')
    stopping.value = false
  }
}

function abortIfStopped(): boolean {
  if (!stopRequested.value) return false
  setStep(currentStep.value, 'done', t('task.stopped'))
  error.value = t('task.stopped')
  return true
}

const { runPipeline } = useTaskRun({
  t, running, currentStep, steps, scanResult, queryResult, downloadResult, normalizeResult, archiveResult,
  error, progress, runId, runStatus, stopping, stopRequested, interruptedRun, resumeStart, selectedPath,
  setStep, abortIfStopped, startPolling, stopPolling, saveHistory,
})

</script>

<template>
  <div class="page-header">
    <div>
      <h1>{{ t('task.title') }}</h1>
      <p class="hint">{{ t('task.hint') }}</p>
    </div>
  </div>

  <!-- 路径选择 + 启动 -->
  <div class="card mb-3">
    <div class="controls">
      <AppSelect v-model="selectedPath" :options="paths" size="m" class="fi" />
<AppButton
        :label="t('task.start')"
        icon="pi pi-play"
        :loading="running"
        :disabled="running"
        @click="runPipeline()"
        size="m"
        type="secondary"
      />
<AppButton
        v-if="interruptedRun"
        :label="t('task.continue')"
        icon="pi pi-refresh"
        @click="continueRun"
        size="m"
        type="secondary"
      />
      <AppButton
        :label="stopping ? t('task.stopping') : t('task.stop')"
        icon="pi pi-stop"
        type="danger"
        outlined
        :loading="stopping"
        :disabled="!running || stopping"
        @click="requestStop"
      />
    </div>
  </div>

  <!-- 进度条 -->
  <ProgressBar v-if="running || progress > 0" :value="progress" class="mb-3" />

  <p v-if="error" class="err-msg mb-2">{{ error }}</p>

  <!-- 流水线步骤 -->
  <div class="pipeline">
    <div v-for="(step, i) in steps" :key="i" class="step" :class="step.status">
      <div class="step-indicator">
        <i v-if="step.status === 'done'" class="pi pi-check" />
        <i v-else-if="step.status === 'running'" class="pi pi-spin pi-spinner" />
        <i v-else-if="step.status === 'fail'" class="pi pi-times" />
        <span v-else class="step-num">{{ i + 1 }}</span>
      </div>
      <div class="step-info">
        <div class="step-label">{{ step.labelKey ? t(step.labelKey) : step.label }}</div>
        <div v-if="step.summary" class="step-summary">{{ step.summary }}</div>
      </div>
      <Tag :value="step.status === 'done' ? t('task.status.done') : step.status === 'running' ? t('task.status.running') : step.status === 'fail' ? t('task.status.failed') : t('task.status.pending')" :severity="stepSeverity(step.status)" />
    </div>
  </div>

  <!-- 批级结果（D-05 partial 提示 + D-06 逐条明细）：有失败才出现，正常批次不加噪声 -->
  <PipelineBatchSummary class="mt-3" :run-id="runId" :run-status="runStatus" />

  <!-- 扫描结果 -->
  <div v-if="scanResult" class="card mt-3">
    <div class="card-header">{{ t('task.scan_result') }}</div>
    <div class="stats-row">
      <Tag severity="success" :value="'PDF: ' + (scanResult.pdf_count || 0)" />
      <Tag severity="info" :value="'Word: ' + (scanResult.word_count || 0)" />
      <Tag severity="warn" :value="t('task.dup_skipped', { n: scanResult.dup_skipped || 0 })" />
      <Tag :value="t('task.total_files', { n: scanResult.total || 0 })" />
    </div>
  </div>

  <!-- 查询/下载/归档汇总 -->
  <div v-if="queryResult" class="card mt-3">
    <div class="card-header">{{ t('task.summary_title') }}</div>
    <div class="summary-grid">
      <div class="sum-item"><span class="sum-label">{{ t('task.step.query') }}</span><span class="sum-val">{{ t('task.count_items', { n: queryResult.stats?.found || 0 }) }}</span></div>
      <div class="sum-item"><span class="sum-label">{{ t('task.downloadable') }}</span><span class="sum-val">{{ t('task.count_items', { n: queryResult.stats?.downloadable || 0 }) }}</span></div>
      <div class="sum-item"><span class="sum-label">{{ t('task.download_success') }}</span><span class="sum-val">{{ t('task.count_items', { n: downloadResult?.stats?.success || 0 }) }}</span></div>
      <div class="sum-item"><span class="sum-label">{{ t('task.step.normalize') }}</span><span class="sum-val">{{ t('task.count_files', { n: normalizeResult?.results?.length || 0 }) }}</span></div>
    </div>
    <!-- Q-07：未识别输入的可点击引导 → `/aggregate?q=<原文>`（文案/编码/行数在子组件内） -->
    <NameSearchGuidance :results="queryResult.results || []" />
  </div>

  <!-- 任务历史 -->
  <TaskHistoryList
    :history="history"
    :page="historyPage"
    :rows="historyRows"
    @page="onHistoryPage"
    @view="viewRecord"
    @rerun="rerun"
    @delete="deleteRecord"
  />

  <!-- 历史详情弹窗 -->
  <div v-if="selectedRecord" class="card mt-3">
    <div class="card-header" style="display:flex;justify-content:space-between;align-items:center">
      <span>{{ t('task.detail_title', { time: formatHistoryTime(selectedRecord.time, locale) }) }}</span>
      <AppButton
        icon="pi pi-times"
        @click="selectedRecord = null"
        size="s"
        type="ghost"
      />
    </div>
    <div class="pipeline">
      <div v-for="(step, i) in selectedRecord.steps" :key="i" class="step" :class="step.status">
        <div class="step-indicator">
          <i v-if="step.status === 'done'" class="pi pi-check" />
          <i v-else-if="step.status === 'fail'" class="pi pi-times" />
          <span v-else class="step-num">{{ i + 1 }}</span>
        </div>
        <div class="step-info">
          <div class="step-label">{{ step.labelKey ? t(step.labelKey) : step.label }}</div>
          <div v-if="step.summary" class="step-summary">{{ step.summary }}</div>
        </div>
        <Tag :value="step.status === 'done' ? t('task.status.done') : step.status === 'fail' ? t('task.status.failed') : t('task.status.pending')" :severity="stepSeverity(step.status)" />
      </div>
    </div>
  </div>

  <LogBar />
</template>

<style scoped>
.page-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: var(--space-20); }
.controls { display: flex; gap: var(--space-12); align-items: center; }
/* 布局只留最小宽度；边框/底色/四态由 <AppSelect size="m"> 承担（ui-system.md §11.4） */
.fi { min-width: 220px; }
.err-msg { color: var(--danger); font-size: var(--font-size-12); }
.mb-2 { margin-bottom: var(--space-12); }
.mb-3 { margin-bottom: var(--space-16); }
.mt-3 { margin-top: var(--space-16); }

/* 流水线步骤 */
.pipeline {
  display: flex; flex-direction: column; gap: 0;
  border: 1px solid var(--border); border-radius: var(--radius);
  overflow: hidden;
  box-shadow: var(--shadow-xs);
}
.step {
  display: flex; align-items: center; gap: var(--space-14);
  padding: var(--space-14) var(--space-18);
  background: var(--surface);
  border-bottom: 1px solid var(--border-light);
  transition: background 0.15s ease;
}
.step:last-child { border-bottom: none; }
.step.running { background: var(--primary-bg); }
/* TODO: [Design Debt] A-52 — rgba(239,68,68,0.06) 无精确令牌，暂不替换，待定令牌后统一处理 */
.step.fail { background: rgba(239,68,68,0.06); }

.step-indicator {
  width: 32px; height: var(--icon-tile-sm);
  border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  background: var(--border);
  color: var(--text);
  font-size: var(--font-size-13); font-weight: var(--font-weight-semibold);
  flex-shrink: 0;
}
/* TODO: [Design Debt] A-52 — #fff 无精确令牌，暂不替换，待定令牌后统一处理 */
.step.done .step-indicator { background: var(--success); color: #fff; }
/* TODO: [Design Debt] A-52 — #fff 无精确令牌，暂不替换，待定令牌后统一处理 */
.step.running .step-indicator { background: var(--primary-fill); color: var(--text-on-primary); }
/* TODO: [Design Debt] A-52 — #fff 无精确令牌，暂不替换，待定令牌后统一处理 */
.step.fail .step-indicator { background: var(--danger); color: #fff; }

.step-info { flex: 1; min-width: 0; }
.step-label { font-size: var(--font-size-14); font-weight: var(--font-weight-medium); color: var(--text-heading); }
.step-summary { font-size: var(--font-size-12); color: var(--text-dim); margin-top: var(--space-2); }

.stats-row { display: flex; gap: var(--space-8); flex-wrap: wrap; }

.summary-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: var(--space-12); }
.sum-item { display: flex; flex-direction: column; gap: var(--space-4); padding: var(--space-10); background: var(--bg); border-radius: var(--radius-sm); }
.sum-label { font-size: var(--font-size-12); color: var(--text-dim); }
.sum-val { font-size: var(--font-size-18); font-weight: var(--font-weight-semibold); color: var(--text-heading); font-family: var(--mono); }
.border-bottom { border-bottom: 1px solid var(--border-light); }
.text-dim { color: var(--text-dim); }
.text-mono { font-family: var(--mono); }
.mt-2 { margin-top: var(--space-12); }
</style>
