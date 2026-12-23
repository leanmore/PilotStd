// views/ComplianceView.test.ts — P5 页面壳：健康/历史/错误映射/上传回调/权限入口
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { AxiosError, AxiosHeaders } from 'axios'
import zhCN from '@/locales/zh-CN.json'
import ComplianceView from './ComplianceView.vue'
import ComplianceUploadCard from '@/components/compliance/ComplianceUploadCard.vue'
import ComplianceReportPanel from '@/components/compliance/ComplianceReportPanel.vue'
import type { ComplianceReport, ComplianceStatus, ReviewSummary } from '@/api/compliance'

const h = vi.hoisted(() => ({
  push: vi.fn(),
  getComplianceStatus: vi.fn(),
  listReviews: vi.fn(),
  getReview: vi.fn(),
  retryReview: vi.fn(),
  reviewFinding: vi.fn(),
  createReview: vi.fn(),
}))
vi.mock('vue-router', async (orig) => ({ ...(await orig()), useRouter: () => ({ push: h.push }) }))
vi.mock('@/api/compliance', async (orig) => ({
  ...(await orig()),
  getComplianceStatus: h.getComplianceStatus,
  listReviews: h.listReviews,
  getReview: h.getReview,
  retryReview: h.retryReview,
  reviewFinding: h.reviewFinding,
  createReview: h.createReview,
}))

const StubPage = {
  name: 'PageContainer',
  props: ['title', 'subtitle'],
  template: '<div><h2 class="page-title">{{ title }}</h2><p class="page-subtitle">{{ subtitle }}</p><slot /></div>',
}
const StubButton = {
  name: 'AppButton',
  props: ['label', 'disabled', 'loading'],
  emits: ['click'],
  template: '<button :disabled="disabled || loading" @click="$emit(\'click\', $event)">{{ label }}<slot /></button>',
}
const status: ComplianceStatus = {
  api_ready: true, schema_version: 100, llm_enabled: false, llm_provider: 'mock', llm_model: '',
  storage_ready: true, obligations_enabled: false, scheduler_registered: false, gold_set_status: 'missing', quality: 'unverified',
}
const summary: ReviewSummary = {
  id: 7, policy_document_id: 1, policy_title: '测试制度', original_filename: 'p.docx', status: 'completed',
  trigger_type: 'manual', supersedes_review_id: null, basis_outdated_at: '', needs_rereview: 0, total_items: 1,
  findings_count: 1, pending_findings: 1, created_at: '2026-12-23T12:00:00+08:00', completed_at: '2026-12-23T12:00:01+08:00',
}
const report = {
  review: {
    id: 7, status: 'completed', stored_status: 'completed', completed: true, complete: true, incomplete_reasons: [],
    trigger_type: 'manual', supersedes_review_id: null, scope: { industry: ['manufacturing'] }, scope_hash: 'h',
    prompt_set_version: '', model_config: {}, basis_snapshot_hash: '', basis_outdated_at: '', basis_outdated_reason: '',
    needs_rereview: false, created_at: '', started_at: '', completed_at: '', updated_at: '',
  },
  policy: null, coverage: {}, items: [], findings: [], llm_calls: [],
  quality: { gold_set_status: 'missing', recall: 'unverified', precision: 'unverified', false_positive_rate: 'unverified', note: '' },
  disclaimer: '',
} as unknown as ComplianceReport

function mountView() {
  return shallowMount(ComplianceView, {
    global: {
      plugins: [createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zhCN } })],
      stubs: { PageContainer: StubPage, AppButton: StubButton },
    },
  })
}

describe('ComplianceView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    h.getComplianceStatus.mockResolvedValue(status)
    h.listReviews.mockResolvedValue({ reviews: [summary] })
    h.getReview.mockResolvedValue(report)
    h.createReview.mockResolvedValue(report)
    h.retryReview.mockResolvedValue(report)
    h.reviewFinding.mockResolvedValue(report)
  })

  it('loads health/history, auto-selects latest, renders admin entry and LLM settings link', async () => {
    const wrapper = mountView()
    await flushPromises()
    expect(wrapper.find('.page-title').text()).toBe('法规合规审查')
    expect(wrapper.text()).toContain('completed 只表示审查流程完整，不代表合规')
    expect(wrapper.text()).toContain('Schema=100')
    expect(wrapper.text()).toContain('LLM=未启用')
    expect(wrapper.find('[data-testid="go-llm-settings"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('审查 #7')
    expect(h.getReview).toHaveBeenCalledWith(7)
    expect(wrapper.findComponent(ComplianceReportPanel).props('report')).toEqual(report)
    await wrapper.find('[data-testid="go-llm-settings"]').trigger('click')
    expect(h.push).toHaveBeenCalledWith({ path: '/settings', query: { tab: 'llm' } })
    wrapper.unmount()
  })

  it('child upload review-created updates current report and refreshes list', async () => {
    const wrapper = mountView()
    await flushPromises()
    wrapper.findComponent(ComplianceUploadCard).vm.$emit('review-created', report)
    await flushPromises()
    expect(wrapper.findComponent(ComplianceReportPanel).props('report')).toEqual(report)
    expect(h.listReviews.mock.calls.length).toBeGreaterThan(1)
    wrapper.unmount()
  })

  it('maps backend error codes to readable text, never [object Object]', async () => {
    const cfg = { headers: new AxiosHeaders() }
    h.listReviews.mockRejectedValue(new AxiosError('conflict', 'ERR_BAD_RESPONSE', cfg as never, undefined, {
      status: 409, statusText: 'x', headers: {}, config: cfg as never, data: { detail: { code: 'basis_outdated_review' } },
    }))
    const wrapper = mountView()
    await flushPromises()
    const text = wrapper.find('[data-testid="compliance-error"]').text()
    expect(text).toContain('旧报告依据可能过期，不能原地重试；请发起重审')
    expect(text).toContain('basis_outdated_review')
    expect(text).not.toContain('[object Object]')
    wrapper.unmount()
  })
})
