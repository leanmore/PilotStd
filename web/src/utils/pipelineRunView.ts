// web/src/utils/pipelineRunView.ts — 管道运行 → 步骤视图的纯映射
//
// 从 TaskView.vue 抽出（G-010 行数上限：TaskView 已处于警告档基线，不允许增长）：
// 步骤状态/严重度映射是纯函数，放这里还能被单测直接覆盖，不必挂载整页。

import type { PipelineRun } from '@/types/task'

/** 管道五步顺序（后端 current_step 以此推进） */
export const PIPELINE_STEP_ORDER = ['scan', 'query', 'download', 'normalize', 'archive'] as const

type StepStatus = 'wait' | 'running' | 'done' | 'fail'

export interface StepLike {
  status: StepStatus
  summary: string
}

/**
 * 把后端运行状态映射到本地步骤视图。
 *
 * - 已完成阶段补 done；当前阶段按 run.status 落 running/done/fail；
 * - `partial`（D-05 批级派生状态）视为**终态成功侧**：步骤显示完成，不显示失败；
 * - `interrupted`/`stopping` 等中间态保持 running，由调用方决定后续动作。
 */
export function applyRunToSteps(steps: StepLike[], run: PipelineRun, t: (key: string) => string): void {
  const currentIdx = PIPELINE_STEP_ORDER.indexOf(run.current_step as (typeof PIPELINE_STEP_ORDER)[number])
  for (let i = 0; i < PIPELINE_STEP_ORDER.length; i++) {
    const step = steps[i]
    if (!step) continue
    if (i < currentIdx && step.status !== 'done' && step.status !== 'fail') {
      step.status = 'done'
    } else if (i === currentIdx) {
      if (run.status === 'failed') {
        step.status = 'fail'
        step.summary = run.error_message || t('task.run_failed')
      } else if (run.status === 'completed' || run.status === 'partial') {
        step.status = 'done'
      } else {
        step.status = 'running'
      }
    }
  }
}

/** 步骤徽标 severity（done/running/fail/其他四档，与 Tag 的 severity 枚举对齐） */
export function stepSeverity(status: string): string {
  if (status === 'done') return 'success'
  if (status === 'running') return 'info'
  if (status === 'fail') return 'danger'
  return 'secondary'
}

/** 运行是否已到终态（前端据此停止轮询/允许查看明细） */
export function isTerminalRunStatus(status: string): boolean {
  return status === 'completed' || status === 'partial' || status === 'failed' || status === 'stopped'
}
