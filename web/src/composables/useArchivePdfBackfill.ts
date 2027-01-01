// web/src/composables/useArchivePdfBackfill.ts — 历史 PDF 回填（GOV-06）Web 控制/监控状态与动作
//
// 从 ArchivePdfBackfillCard 拆出以守 G-010（单文件有效代码行 ≤400），并让状态/轮询/确认逻辑可独立复用：
// - 后端契约见 `docker/api/archive_pdf_backfill.py`（全部 admin；POST 走全局 CSRF）；
// - status/dry-run 只读；start 需前端二次确认 + 后端 `confirm=true`；stop 仅置停止事件；
// - 响应不含路径/items/PDF 正文，本 composable 只消费白名单字段，不拼接任何服务端路径；
// - 运行中每 5 秒轮询，组件卸载时停表，避免离开页面后定时器继续请求。
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { appToast } from '@/composables/useAppToast'
import type { RouteTag } from '@/types/route-tag'
import {
  dryRunArchivePdfBackfill,
  getArchivePdfBackfillStatus,
  startArchivePdfBackfill,
  stopArchivePdfBackfill,
  type ArchivePdfBackfillDryRun,
  type ArchivePdfBackfillStatus,
} from '@/api/archivePdfBackfill'

// 运行中每 5 秒刷新一次：取值避免过短导致请求过多、过长延迟完成/停止的可见反馈。
const POLL_MS = 5000

/** 运行状态 → 三语 key（显式映射，避免动态拼接漏翻）；stopping 由前端按 running+stop_requested 派生。 */
const RUN_STATUS_KEYS: Record<string, string> = {
  idle: 'monitor_tasks.backfill.status.idle',
  running: 'monitor_tasks.backfill.status.running',
  stopping: 'monitor_tasks.backfill.status.stopping',
  completed: 'monitor_tasks.backfill.status.completed',
  failed: 'monitor_tasks.backfill.status.failed',
  stopped: 'monitor_tasks.backfill.status.stopped',
  interrupted: 'monitor_tasks.backfill.status.interrupted',
}
const RUN_SEVERITY: Record<string, string> = {
  idle: 'secondary',
  running: 'info',
  stopping: 'warn',
  completed: 'success',
  failed: 'danger',
  stopped: 'warn',
  interrupted: 'warn',
}

/** 后端安全错误码 → 三语 key；未登记 code 走调用方兜底，不直接展示服务端原文。 */
const ERROR_KEYS: Record<string, string> = {
  already_running: 'monitor_tasks.backfill.error.already_running',
  confirmation_required: 'monitor_tasks.backfill.error.confirmation_required',
  db_not_found: 'monitor_tasks.backfill.error.db_not_found',
  library_root_missing: 'monitor_tasks.backfill.error.library_root_missing',
  config_invalid: 'monitor_tasks.backfill.error.config_invalid',
  dry_run_failed: 'monitor_tasks.backfill.error.dry_run_failed',
  start_failed: 'monitor_tasks.backfill.error.start_failed',
  stop_failed: 'monitor_tasks.backfill.error.stop_failed',
  status_failed: 'monitor_tasks.backfill.error.status_failed',
  backfill_failed: 'monitor_tasks.backfill.error.backfill_failed',
  generic: 'monitor_tasks.backfill.error.generic',
}

/** 从后端 `{detail:{code}}` 取已登记错误码；未知 code/网络异常走调用方兜底 key。 */
function errorKeyOf(err: unknown, fallbackKey: string): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (detail && typeof detail === 'object') {
    const code = (detail as { code?: unknown }).code
    // 只翻译已登记机器码；未知 code 不拼接 key，避免漏翻时界面显示裸 key。
    if (typeof code === 'string' && code in ERROR_KEYS) return ERROR_KEYS[code]
  }
  return fallbackKey
}

export function useArchivePdfBackfill(routeTag: () => RouteTag) {
  const { t, locale } = useI18n()

  const status = ref<ArchivePdfBackfillStatus | null>(null)
  const loading = ref(false)
  const loadFailed = ref(false)
  const refreshing = ref(false)
  const errorText = ref('')
  const confirmingStart = ref(false)
  const dryRun = ref<ArchivePdfBackfillDryRun | null>(null)
  const dryRunning = ref(false)
  const starting = ref(false)
  const stopping = ref(false)

  let pollTimer: ReturnType<typeof setInterval> | null = null
  let disposed = false

  const running = computed(() => status.value?.running === true)

  /** 时间展示：与 MonitorTasksView 同口径按当前 locale 本地化；空值显示占位符。 */
  const formatTime = (iso?: string | null): string =>
    iso ? new Date(iso).toLocaleString(locale.value) : '-'

  /** 运行状态：运行中已请求停止时展示“正在停止”（后端不再单独返回 stopping）。 */
  const runState = computed(() => {
    const run = status.value?.run
    // 首屏尚无状态时按空闲展示，避免把未知误报成运行中。
    if (!run) return 'idle'
    if (run.running && run.stop_requested) return 'stopping'
    return run.status in RUN_STATUS_KEYS ? run.status : 'idle'
  })
  const runLabel = computed(() => t(RUN_STATUS_KEYS[runState.value] ?? 'monitor_tasks.backfill.status.idle'))
  const runSeverity = computed(() => RUN_SEVERITY[runState.value] ?? 'secondary')

  /** 最近运行失败原因：仅映射已登记机器码，未知码走通用兜底，避免展示原始异常文本。 */
  const runErrorKey = computed(() => {
    const code = status.value?.run.error_code
    // 仅把已登记机器码翻译为文案；未知/缺失兜底到通用错误，不展示后端原文。
    if (!code || !(code in ERROR_KEYS)) return 'monitor_tasks.backfill.error.generic'
    return ERROR_KEYS[code]
  })

  /** 停止/中断后提示断点已保留可续跑；其它状态不重复说明。 */
  const resumeHint = computed(() => {
    // 仅 stopped/interrupted 需要提示断点可续跑，其余状态不增加噪音。
    if (runState.value === 'stopped' || runState.value === 'interrupted') return t('monitor_tasks.backfill.resume_hint')
    return ''
  })

  const coverageSummary = computed(() => {
    const coverage = status.value?.coverage
    // 覆盖率不可用时明确显示占位，避免把缺失误报成 0 篇。
    if (!coverage) return t('monitor_tasks.backfill.coverage_unavailable')
    return t('monitor_tasks.backfill.coverage_summary', {
      indexed: coverage.indexed_active_pdfs,
      total: coverage.total_active_pdfs,
      unindexed: coverage.unindexed_active_pdfs,
    })
  })

  const coverageDetail = computed(() => {
    const coverage = status.value?.coverage
    // 覆盖率缺失时不渲染页/字符与作业数，避免显示 0 条误导操作。
    if (!coverage) return ''
    const jobCount = Object.values(coverage.jobs ?? {}).reduce((sum, count) => sum + count, 0)
    return `${t('monitor_tasks.backfill.coverage_pages', {
      pages: coverage.indexed_pages,
      chars: coverage.indexed_chars,
    })} · ${t('monitor_tasks.backfill.coverage_jobs', { n: jobCount })}`
  })

  const stateSummary = computed(() => {
    const state = status.value?.state
    // 未找到断点状态时显示空态，避免把缺失误报成已处理 0 条。
    if (!state?.found) return t('monitor_tasks.backfill.state_empty')
    const overall = state.overall
    // 历史 state 可能缺少 overall 汇总；只显示保存时间，不伪造计数。
    if (!overall) return t('monitor_tasks.backfill.state_saved', { time: formatTime(state.updated_at) })
    return t('monitor_tasks.backfill.state_summary', {
      runId: state.run_id || '-',
      attempted: overall.attempted,
      known: overall.known_candidates,
      time: formatTime(state.updated_at),
    })
  })

  const reportSummary = computed(() => {
    const report = status.value?.report
    // 未找到报告时显示空态，避免把历史缺失误报成已运行。
    if (!report?.found) return t('monitor_tasks.backfill.report_empty')
    const run = report.run
    // 报告可能只有生成时间而无 run 计数；只显示生成时间，不编造 0 计数。
    if (!run) return t('monitor_tasks.backfill.report_saved', { time: formatTime(report.generated_at) })
    return t('monitor_tasks.backfill.report_summary', {
      time: formatTime(report.generated_at),
      processed: run.processed,
      completed: run.completed,
      partial: run.partial,
      skipped: run.skipped,
      failed: run.failed,
    })
  })

  const dryRunSummary = computed(() => {
    const result = dryRun.value
    // 未执行候选检查时不渲染摘要，避免残留文案被误认为本次结果。
    if (!result) return ''
    const excluded = Object.values(result.selection.excluded ?? {}).reduce((sum, count) => sum + count, 0)
    return t('monitor_tasks.backfill.dry_run_done', {
      candidates: result.selection.candidates,
      selected: result.selection.selected,
      resumed: result.selection.resumed,
      excluded,
    })
  })

  function stopPolling() {
    // 清掉定时器并把句柄归零，避免重复注册多个轮询；卸载/进入非运行态都走这里。
    if (pollTimer !== null) {
      clearInterval(pollTimer)
      pollTimer = null
    }
  }

  function ensurePolling() {
    // 已卸载后不再排程，避免离开页面后定时器继续发请求并泄漏。
    if (disposed) {
      stopPolling()
      return
    }
    if (status.value?.running) {
      // 运行中才轮询（5 秒约定）；非运行态不轮询，减少无意义请求。
      if (pollTimer === null) pollTimer = setInterval(() => { void loadStatus(true) }, POLL_MS)
    } else {
      stopPolling()
    }
  }

  async function loadStatus(background = false) {
    // 请求在途时跳过重复触发，避免手动刷新与轮询并发导致状态回退。
    if (refreshing.value) return
    refreshing.value = true
    // 已有状态时刷新不显示整块骨架，避免界面闪烁；首屏无状态时才展示加载态。
    if (!status.value) loading.value = true
    try {
      status.value = await getArchivePdfBackfillStatus(routeTag())
      loadFailed.value = false
      // 手动/首屏刷新成功才清旧错误；后台轮询成功不覆盖尚未处理的提示。
      if (!background) errorText.value = ''
    } catch (err) {
      // 加载失败保留旧状态并可重试；后台轮询失败不弹提示，避免每 5 秒打扰用户。
      const key = errorKeyOf(err, 'monitor_tasks.backfill.error.status_failed')
      if (!status.value) loadFailed.value = true
      if (!background) {
        errorText.value = t(key)
        appToast.error({ key })
      }
    } finally {
      loading.value = false
      refreshing.value = false
      ensurePolling()
    }
  }

  async function runDryRun() {
    // 运行/在途操作时不允许并发候选检查，避免与写操作交错造成误读。
    if (dryRunning.value || running.value || starting.value || stopping.value) return
    dryRunning.value = true
    errorText.value = ''
    dryRun.value = null
    try {
      dryRun.value = await dryRunArchivePdfBackfill(routeTag())
      appToast.success({ key: 'monitor_tasks.backfill.dry_run_success' })
    } catch (err) {
      // 候选检查失败只提示并可重试；不改变已有状态/报告，避免误清监控信息。
      const key = errorKeyOf(err, 'monitor_tasks.backfill.error.dry_run_failed')
      errorText.value = t(key)
      appToast.error({ key })
    } finally {
      dryRunning.value = false
    }
  }

  function askStart() {
    // 运行中/在途操作时不允许进入确认，避免启动请求与停止/检查交叉。
    if (running.value || starting.value || dryRunning.value || stopping.value) return
    confirmingStart.value = true
  }

  function cancelStart() {
    // 取消确认不发送请求；二次确认必须由用户显式点击，避免误触启动。
    confirmingStart.value = false
  }

  async function startBackfill() {
    // 确认期间状态可能已被轮询更新为运行中；再次检查避免重复提交启动。
    if (starting.value || running.value) return
    starting.value = true
    errorText.value = ''
    try {
      await startArchivePdfBackfill(routeTag())
      confirmingStart.value = false
      appToast.success({ key: 'monitor_tasks.backfill.started' })
      // 启动后立即刷新：若运行很快结束也能反映真实终态，并据此决定是否轮询。
      await loadStatus(true)
    } catch (err) {
      // 启动失败（含 409 已在运行）关闭确认并提示，并刷新状态以展示真实运行信息，避免停留在过期空闲态。
      confirmingStart.value = false
      const key = errorKeyOf(err, 'monitor_tasks.backfill.error.start_failed')
      errorText.value = t(key)
      appToast.error({ key })
      await loadStatus(true)
    } finally {
      starting.value = false
    }
  }

  async function requestStop() {
    // 停止请求在途时重复点击只发一次，避免重复请求与重复审计。
    if (stopping.value) return
    stopping.value = true
    errorText.value = ''
    try {
      const result = await stopArchivePdfBackfill(routeTag())
      // 幂等语义：没有运行中的回填时 stop_requested=false，明确提示而非假装已停止。
      if (result.stop_requested) appToast.info({ key: 'monitor_tasks.backfill.stop_success' })
      else appToast.info({ key: 'monitor_tasks.backfill.stop_noop' })
      // 停止只是置事件；刷新一次状态以展示 stop_requested，随后由轮询等待终态。
      await loadStatus(true)
    } catch (err) {
      // 停止请求失败保留当前运行状态并提示；不假定已停止，后续可重试或等待轮询。
      const key = errorKeyOf(err, 'monitor_tasks.backfill.error.stop_failed')
      errorText.value = t(key)
      appToast.error({ key })
    } finally {
      stopping.value = false
    }
  }

  onMounted(() => {
    // 进入页面即拉取状态；首屏请求不显示后台轮询样式（由 loading 控制骨架）。
    void loadStatus()
  })

  onBeforeUnmount(() => {
    // 组件卸载后必须停掉轮询并标记废弃，避免定时器继续请求已离开的页面。
    disposed = true
    stopPolling()
  })

  return {
    status, loading, loadFailed, refreshing, errorText, confirmingStart,
    dryRun, dryRunSummary, dryRunning, starting, stopping, running,
    runLabel, runSeverity, runErrorKey, resumeHint,
    coverageSummary, coverageDetail, stateSummary, reportSummary,
    formatTime, loadStatus, runDryRun, askStart, cancelStart, startBackfill, requestStop,
  }
}
