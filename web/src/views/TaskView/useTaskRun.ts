import type { Ref } from 'vue'
import { postScan, postQuery, postDownload, postNormalize, postArchive } from '@/api'
import { getPipelineRun, stopPipelineRun } from '@/api/tasks'
import { setItem } from '@/lib/storage'
import { buildArchiveItems, resolveScanFields } from '@/utils/taskPipeline'
import type { StepState } from './types'

type StepStatus = 'wait' | 'running' | 'done' | 'fail'
type HistoryStatus = 'success' | 'partial' | 'fail' | 'stopped'

/** TaskView 主流程运行所需的状态与回调（由 TaskView 注入，保持单一状态源）。 */
export interface TaskRunContext {
  t: any
  running: Ref<boolean>
  currentStep: Ref<number>
  steps: Ref<StepState[]>
  scanResult: Ref<any>
  queryResult: Ref<any>
  downloadResult: Ref<any>
  normalizeResult: Ref<any>
  archiveResult: Ref<any>
  error: Ref<string>
  progress: Ref<number>
  runId: Ref<string | null>
  runStatus: Ref<string>
  stopping: Ref<boolean>
  stopRequested: Ref<boolean>
  interruptedRun: Ref<boolean>
  resumeStart: Ref<number>
  selectedPath: Ref<string>
  setStep: (i: number, status: StepStatus, summary?: string) => void
  abortIfStopped: () => boolean
  startPolling: () => void
  stopPolling: () => void
  saveHistory: (status: HistoryStatus) => void
}

/** 把五段流水线执行器从 TaskView 拆出（守 G-010 行数），状态仍由 TaskView 持有。 */
export function useTaskRun(ctx: TaskRunContext) {
  async function runPipeline(resume = false) {
    ctx.running.value = true; ctx.error.value = ''
    ctx.stopping.value = false; ctx.stopRequested.value = false
    if (!resume) {
      ctx.scanResult.value = ctx.queryResult.value = ctx.downloadResult.value = ctx.normalizeResult.value = ctx.archiveResult.value = null
      ctx.steps.value.forEach(s => { s.status = 'wait'; s.summary = '' })
      ctx.progress.value = 0
      ctx.runId.value = null
      ctx.resumeStart.value = 0
    }
    ctx.interruptedRun.value = false
    ctx.stopPolling()
    let finalStatus: HistoryStatus = 'success'

    try {
      // 步骤 0：扫描（发起方，run_id 由后端生成）；续跑时跳过已完成阶段
      let scan: any = ctx.scanResult.value
      if (ctx.resumeStart.value < 1) {
        ctx.currentStep.value = 0; ctx.setStep(0, 'running')
        scan = await postScan(ctx.selectedPath.value)
        ctx.scanResult.value = scan
        ctx.runId.value = scan.run_id
        setItem('task_active_run', ctx.runId.value!)
        ctx.startPolling()
        ctx.setStep(0, 'done', ctx.t('task.scan_summary', { n: scan.total || 0, pdf: scan.pdf_count || 0, word: scan.word_count || 0 }))
      } else {
        ctx.currentStep.value = 0
        ctx.setStep(0, 'done', ctx.t('task.resumed_step'))
      }
      if (!scan?.files?.length) { ctx.error.value = ctx.t('task.scan_no_files'); finalStatus = 'fail'; return }
      if (ctx.abortIfStopped()) { finalStatus = 'stopped'; return }

      // 步骤 1：查询
      let query: any = ctx.queryResult.value
      if (ctx.resumeStart.value < 2) {
        ctx.currentStep.value = 1; ctx.setStep(1, 'running')
        const numbers = (scan.files || []).map((f: any) => f.standard_number).filter(Boolean)
        if (numbers.length === 0) {
          ctx.setStep(1, 'done', ctx.t('task.scan_no_numbers')); ctx.error.value = ctx.t('task.scan_parse_failed'); finalStatus = 'partial'; return
        }
        query = await postQuery(numbers, false, ctx.runId.value!)
        ctx.queryResult.value = query
        ctx.setStep(1, 'done', ctx.t('task.query_summary', { n: query.stats?.found || 0, m: query.stats?.downloadable || 0 }))
      } else {
        ctx.currentStep.value = 1
        ctx.setStep(1, 'done', ctx.t('task.resumed_step'))
      }
      if (ctx.abortIfStopped()) { finalStatus = 'stopped'; return }

      // 步骤 2：下载
      if (ctx.resumeStart.value < 3) {
        ctx.currentStep.value = 2; ctx.setStep(2, 'running')
        // 2026-11-09 P0-01：不再截断为 10 条；下载引擎自己按 download.batch_size 分批限流，
        // 选择阶段截断会让第 11 条起静默不下载（AC-1）。
        const dlNums = (query?.results || [])
          .filter((r: any) => !r.is_adopted && r.match_status === 'exact')
          .map((r: any) => r.standard_number)
        if (dlNums.length > 0) {
          const dl = await postDownload(dlNums, ctx.runId.value!)
          ctx.downloadResult.value = dl
          ctx.setStep(2, 'done', ctx.t('task.download_summary', { s: dl.stats?.success || 0, k: dl.stats?.skipped || 0 }))
        } else { ctx.setStep(2, 'done', ctx.t('task.download_empty')) }
      } else {
        ctx.currentStep.value = 2
        ctx.setStep(2, 'done', ctx.t('task.resumed_step'))
      }
      if (ctx.abortIfStopped()) { finalStatus = 'stopped'; return }

      // 步骤 3：规范化
      let norm: any = ctx.normalizeResult.value
      if (ctx.resumeStart.value >= 4) {
        ctx.currentStep.value = 3
        ctx.setStep(3, 'done', ctx.t('task.resumed_step'))
      } else {
        ctx.currentStep.value = 3; ctx.setStep(3, 'running')
        const normItems = (scan.files || [])
        .filter((f: any) => f.standard_number)
        .map((f: any) => {
          // 后端已解析字段优先（year=0 是合法产物），仅在缺失时回退到前端正则（批次10 B-13）
          const parsed = resolveScanFields(f)

          if (!parsed) {  // 解析不出就 warn 并跳过，单条脏文件名不阻断整批；该文件会漏掉本轮规范化与归档
            console.warn('[Normalize] 跳过无法解析的标准号:', f.standard_number, '| 文件:', f.full_path) // i18n-allow: 开发者日志：跳过无法解析的标准号
            return null
          }

          return {
            source_path: f.full_path,
            new_filename: f.standard_number || f.logical_code || f.name,
            logical_code: parsed.logical_code,
            number: parsed.number,
            year: parsed.year,
          }
        })
        .filter((item: any): item is NonNullable<typeof item> => item != null)
        norm = await postNormalize(normItems, ctx.runId.value!)
        ctx.normalizeResult.value = norm
        ctx.setStep(3, 'done', ctx.t('task.count_files', { n: norm.results?.length || 0 }))
      }
      if (ctx.abortIfStopped()) { finalStatus = 'stopped'; return }

      // 步骤 4：归档
      ctx.currentStep.value = 4; ctx.setStep(4, 'running')
      const archiveItems = buildArchiveItems(
        scan.files || [],
        norm?.results || [],
        ctx.downloadResult.value?.results || [],
      )
      if (archiveItems.length > 0) {
        await postArchive(archiveItems, undefined, ctx.runId.value!)
        ctx.setStep(4, 'done', ctx.t('task.archive_done'))
      } else { ctx.setStep(4, 'done', ctx.t('task.archive_empty')) }
      if (ctx.abortIfStopped()) { finalStatus = 'stopped'; return }

      ctx.progress.value = 100
      // D-05：归档是最后阶段 ⇒ 以**后端批级派生状态**为准（partial = 有成功且有失败）。
      // 后端不可达时保留前端本地判定，不让状态同步失败反过来改坏任务结果。
      try {
        const run = await getPipelineRun(ctx.runId.value!)
        ctx.runStatus.value = run.status
        if (run.status === 'partial') finalStatus = 'partial'
      } catch { /* 同步失败不覆盖本地结果 */ }
    } catch (e: any) {
      ctx.setStep(ctx.currentStep.value, 'fail', e.response?.data?.error || e.message || ctx.t('task.unknown_error'))
      ctx.error.value = e.response?.data?.error || e.message || ctx.t('task.unknown_error')
      finalStatus = 'fail'
    } finally {
      if (ctx.stopRequested.value && ctx.runId.value) {
        try { await stopPipelineRun(ctx.runId.value, true) } catch { /* 停止确认失败不覆盖主状态 */ }
      }
      ctx.running.value = false
      ctx.stopping.value = false
      ctx.stopRequested.value = false
      ctx.saveHistory(finalStatus)
      // 延迟停止轮询：给后端最后一次状态更新留时间
      setTimeout(() => { ctx.stopPolling() }, 5000)
    }
  }

  return { runPipeline }
}
