// utils/pipelineRunView.test.ts — 管道运行状态 → 步骤视图纯映射（含 D-05 partial）
import { describe, expect, it } from 'vitest'
import { PIPELINE_STEP_ORDER, applyRunToSteps, isTerminalRunStatus, stepSeverity } from './pipelineRunView'
import type { PipelineRun } from '@/types/task'

const t = (key: string) => key

function steps() {
  return [
    { status: 'wait' as const, summary: '' },
    { status: 'wait' as const, summary: '' },
    { status: 'wait' as const, summary: '' },
    { status: 'wait' as const, summary: '' },
    { status: 'wait' as const, summary: '' },
  ]
}

function run(overrides: Partial<PipelineRun> = {}): PipelineRun {
  return {
    run_id: 'r1',
    current_step: 'archive',
    status: 'running',
    progress: 80,
    step_results: {},
    error_message: '',
    created_at: '',
    updated_at: '',
    ...overrides,
  }
}

describe('pipelineRunView', () => {
  it('五步顺序与后端一致', () => {
    expect([...PIPELINE_STEP_ORDER]).toEqual(['scan', 'query', 'download', 'normalize', 'archive'])
  })

  it('当前阶段 running、之前的阶段补 done', () => {
    const list = steps()
    applyRunToSteps(list, run({ current_step: 'download', status: 'running' }), t)
    expect(list.map((s) => s.status)).toEqual(['done', 'done', 'running', 'wait', 'wait'])
  })

  it('completed 时当前阶段 done', () => {
    const list = steps()
    applyRunToSteps(list, run({ status: 'completed' }), t)
    expect(list[4].status).toBe('done')
  })

  it('partial（D-05）视为终态成功侧：步骤显示完成，不显示失败', () => {
    const list = steps()
    applyRunToSteps(list, run({ status: 'partial' }), t)
    expect(list[4].status).toBe('done')
    expect(list.some((s) => s.status === 'fail')).toBe(false)
  })

  it('failed 时当前阶段 fail 并带错误摘要', () => {
    const list = steps()
    applyRunToSteps(list, run({ current_step: 'query', status: 'failed', error_message: 'boom' }), t)
    expect(list[1].status).toBe('fail')
    expect(list[1].summary).toBe('boom')
  })

  it('终态判定包含 partial（前端据此停止轮询）', () => {
    expect(isTerminalRunStatus('partial')).toBe(true)
    expect(isTerminalRunStatus('completed')).toBe(true)
    expect(isTerminalRunStatus('failed')).toBe(true)
    expect(isTerminalRunStatus('running')).toBe(false)
    expect(isTerminalRunStatus('interrupted')).toBe(false)
  })

  it('步骤严重度四档映射', () => {
    expect(stepSeverity('done')).toBe('success')
    expect(stepSeverity('running')).toBe('info')
    expect(stepSeverity('fail')).toBe('danger')
    expect(stepSeverity('wait')).toBe('secondary')
  })
})
