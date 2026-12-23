// components/compliance/ComplianceReportPanel.test.ts — 报告措辞/错误态/复核按钮
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import ComplianceReportPanel from './ComplianceReportPanel.vue'
import type { ComplianceReport } from '@/api/compliance'

const StubButton = {
  name: 'AppButton',
  props: ['label', 'disabled', 'loading'],
  emits: ['click'],
  template: '<button :disabled="disabled || loading" @click="$emit(\'click\', $event)">{{ label }}<slot /></button>',
}
const StubInput = {
  name: 'AppInput',
  props: ['modelValue', 'placeholder'],
  emits: ['update:modelValue'],
  template: '<input :value="modelValue" :placeholder="placeholder" @input="$emit(\'update:modelValue\', $event.target.value)" />',
}
const i18n = () => createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zhCN } })

function baseReport(): ComplianceReport {
  return {
    review: {
      id: 7, status: 'completed', stored_status: 'completed', completed: true, complete: true, incomplete_reasons: [],
      trigger_type: 'manual', supersedes_review_id: null, scope: { industry: ['manufacturing'] }, scope_hash: 'h',
      prompt_set_version: 'review_basis@v1', model_config: {}, basis_snapshot_hash: 'bs', basis_outdated_at: '',
      basis_outdated_reason: '', needs_rereview: false, created_at: '2026-12-23T12:00:00+08:00', started_at: '', completed_at: '2026-12-23T12:00:01+08:00', updated_at: '',
    },
    policy: {
      id: 1, title: '测试制度', original_filename: 'p.docx', file_ext: 'docx', file_sha256: 'sha', size_bytes: 10,
      parse_status: 'parsed', parse_error: '', clause_count: 1, doc_no: '', issuer: '', effective_date: '',
    },
    coverage: {
      total_items: 1, pending: 0, reviewed_ok: 0, finding: 1, unverifiable: 0, invalid_output: 0, failed: 0,
      terminal: 1, incomplete: 0, findings: 1, finding_review_status: { pending: 1, confirmed: 0, rejected: 0, fixed: 0 },
      obligations: { enabled: false, status: 'grey_not_verified', counted_in_coverage: false },
    },
    items: [{
      item_id: 11, policy_clause_id: 21, clause_no: '第一条', path: '第一条', policy_text: '公司应当取得许可。',
      state: 'finding', verdict: 'potential_issue', error_code: '', attempt_count: 1, terminal_at: '2026-12-23T12:00:01+08:00',
      llm_calls: [{ id: 1, review_item_id: 11, attempt: 1, provider: 'mock', model: 'mock', status: 'ok', error_code: '', input_tokens: 5, output_tokens: 5, usage_source: 'provider', cached: false, latency_ms: 1, created_at: '' }],
      basis: [{
        snapshot_id: 31, policy_clause_id: 21, basis_kind: 'legal', source_site: 'flk', source_id: 'doc', legal_clause_id: 41,
        clause_no: '第一条', standard_number: '', text_hash: 'th', text: '禁止未取得许可从事生产活动。', source_url: 'https://example.gov.cn/rule',
        status_at_review: '现行', evidence_level: 'L2', adopted_witness: 'detail', usable_until_at_review: '2027-01-01T00:00:00+08:00',
        based_on_generation_at_review: 3, coverage_annotation: 'partial_coverage_window', partial_coverage: true,
        live_checked_at: '', status_checked_at: '', text_obtained_at: '', frozen_at: '', metadata: {},
      }],
      findings: [{
        finding_id: 51, review_item_id: 11, policy_clause_id: 21, legal_clause_id: 41, basis_snapshot_id: 31,
        basis_snapshot: {
          snapshot_id: 31, policy_clause_id: 21, basis_kind: 'legal', source_site: 'flk', source_id: 'doc', legal_clause_id: 41,
          clause_no: '第一条', standard_number: '', text_hash: 'th', text: '禁止未取得许可从事生产活动。', source_url: 'https://example.gov.cn/rule',
          status_at_review: '现行', evidence_level: 'L2', adopted_witness: 'detail', usable_until_at_review: '2027-01-01T00:00:00+08:00',
          based_on_generation_at_review: 3, coverage_annotation: 'partial_coverage_window', partial_coverage: true,
          live_checked_at: '', status_checked_at: '', text_obtained_at: '', frozen_at: '', metadata: {},
        },
        issue_type: 'conflict', severity: 'medium', quote_policy: '公司应当取得许可。', quote_legal: '禁止未取得许可',
        source_url: 'https://example.gov.cn/rule', reason: '待核实', suggestion: '建议修订', confidence_raw: 0.8,
        confidence_penalty: 1, confidence_effective: 0.7, partial_coverage: true, review_status: 'pending',
        reviewer: '', review_note: '', reviewed_at: '', llm_call_log_id: 1,
      }],
    }],
    findings: [],
    llm_calls: [],
    quality: { gold_set_status: 'missing', recall: 'unverified', precision: 'unverified', false_positive_rate: 'unverified', note: '' },
    disclaimer: 'Assistive output only',
  } as unknown as ComplianceReport
}

function mountPanel(report: ComplianceReport) {
  return mount(ComplianceReportPanel, {
    props: { report, busy: false },
    global: { plugins: [i18n()], stubs: { AppButton: StubButton, AppInput: StubInput } },
  })
}

describe('ComplianceReportPanel', () => {
  it('shows disclaimer/quality unverified/basis/confidence/partial; no "通过/合规" wording', () => {
    const wrapper = mountPanel(baseReport())
    const text = wrapper.text()
    expect(text).toContain('completed 只表示审查流程完整，不代表合规')
    expect(text).toContain('质量未验证（无标注金集）')
    expect(text).toContain('未计算、未宣称召回率或误报率')
    expect(text).toContain('义务反查（标灰）')
    expect(text).toContain('公司应当取得许可。')
    expect(text).toContain('禁止未取得许可')
    expect(text).toContain('生效 confidence=0.7')
    expect(text).toContain('部分覆盖（须人工复核）')
    expect(text).toContain('https://example.gov.cn/rule')
    expect(text).not.toContain('已合规')
    expect(text).not.toContain('审查通过')
    expect(text).toContain('待复核')
    wrapper.unmount()
  })

  it('confirm emits finding-action; pending only', async () => {
    const wrapper = mountPanel(baseReport())
    const btn = wrapper.find('[data-testid="confirm-finding-btn"]')
    expect(btn.exists()).toBe(true)
    await btn.trigger('click')
    const emitted = wrapper.emitted('finding-action')
    expect(emitted && emitted[0][0]).toMatchObject({ findingId: 51, action: 'confirmed' })
    wrapper.unmount()
  })

  it('invalid_output/incomplete visible with retry and mapped error; no "[object Object]"', async () => {
    const r = baseReport() as unknown as Record<string, unknown>
    const rev = r.review as Record<string, unknown>
    rev.status = 'incomplete'; rev.completed = false; rev.complete = false; rev.incomplete_reasons = ['invalid_output_items']
    r.coverage = { ...(r.coverage as object), finding: 0, invalid_output: 1, terminal: 0, incomplete: 1 }
    const item = (r.items as Record<string, unknown>[])[0]
    item.state = 'invalid_output'; item.verdict = ''; item.error_code = 'invalid_verdict'; item.findings = []; item.basis = []
    const wrapper = mountPanel(r as unknown as ComplianceReport)
    const text = wrapper.text()
    expect(text).toContain('流程未完成（incomplete）')
    expect(text).toContain('存在 invalid_output 项')
    expect(text).toContain('模型输出未通过硬校验，未生成 finding，不代表无问题')
    expect(text).toContain('invalid_verdict')
    expect(text).not.toContain('[object Object]')
    expect(wrapper.find('[data-testid="retry-review-btn"]').exists()).toBe(true)
    await wrapper.find('[data-testid="retry-review-btn"]').trigger('click')
    expect(wrapper.emitted('retry')).toBeTruthy()
    wrapper.unmount()
  })

  it('basis_outdated blocks retry and offers re-review', async () => {
    const r = baseReport() as unknown as Record<string, unknown>
    const rev = r.review as Record<string, unknown>
    rev.basis_outdated_at = '2026-12-23T12:30:00+08:00'; rev.basis_outdated_reason = 'legal_status_changed'; rev.needs_rereview = true
    const wrapper = mountPanel(r as unknown as ComplianceReport)
    expect(wrapper.text()).toContain('依据可能过期')
    expect(wrapper.text()).toContain('需要重审')
    expect(wrapper.find('[data-testid="retry-review-btn"]').exists()).toBe(false)
    const re = wrapper.find('[data-testid="rereview-btn"]')
    expect(re.exists()).toBe(true)
    await re.trigger('click')
    expect(wrapper.emitted('rereview')).toBeTruthy()
    wrapper.unmount()
  })
})
