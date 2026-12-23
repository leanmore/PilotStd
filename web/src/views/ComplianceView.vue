<script setup lang="ts">
defineOptions({ name: 'ComplianceView' })
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import PageContainer from '@/components/ui/PageContainer.vue'
import AppButton from '@/components/ui/AppButton.vue'
import ComplianceUploadCard from '@/components/compliance/ComplianceUploadCard.vue'
import ComplianceReportPanel from '@/components/compliance/ComplianceReportPanel.vue'
import ComplianceAnnualPanel from '@/components/compliance/ComplianceAnnualPanel.vue'
import {
  createReview,
  getComplianceStatus,
  getReview,
  listReviews,
  retryReview,
  reviewFinding,
  type ComplianceReport,
  type ComplianceStatus,
  type FindingAction,
  type ReviewSummary,
  type ScopePayload,
} from '@/api/compliance'
import { extractComplianceError, type ComplianceErrorInfo } from '@/utils/complianceErrors'

const { t } = useI18n()
const router = useRouter()
const reports = ref<ReviewSummary[]>([])
const current = ref<ComplianceReport | null>(null)
const health = ref<ComplianceStatus | null>(null)
const busy = ref(false)
const loading = ref(false)
const error = ref<ComplianceErrorInfo | null>(null)

const fail = (e: unknown) => {
  error.value = extractComplianceError(e)
}
const loadHealth = async () => {
  try {
    health.value = await getComplianceStatus()
  // 失败转可读短码，避免把响应体或 [object Object] 展示给用户。
  } catch (e) {
    fail(e)
  }
}
const selectReview = async (id: number) => {
  loading.value = true
  error.value = null
  try {
    current.value = await getReview(id)
  // 失败转可读短码，避免把响应体或 [object Object] 展示给用户。
  } catch (e) {
    fail(e)
  } finally {
    loading.value = false
  }
}
const loadReviews = async (autoSelect = false) => {
  try {
    reports.value = (await listReviews()).reviews
    // 首次进入/刷新后自动打开最新报告；显式上传/重试不在此覆盖当前选择。
    if (autoSelect && reports.value.length) await selectReview(reports.value[0].id)
  // 失败转可读短码，避免把响应体或 [object Object] 展示给用户。
  } catch (e) {
    fail(e)
  }
}
const onReviewCreated = async (report: ComplianceReport) => {
  error.value = null
  current.value = report
  await loadReviews(false)
  await loadHealth()
}
const onRetry = async () => {
  // 无当前报告或正在请求时不能重复 retry，避免并发覆盖状态。
  if (!current.value || busy.value) return
  busy.value = true
  error.value = null
  try {
    current.value = await retryReview(current.value.review.id)
    await loadReviews(false)
  // 失败转可读短码，避免把响应体或 [object Object] 展示给用户。
  } catch (e) {
    fail(e)
  } finally {
    busy.value = false
  }
}
const onRereview = async () => {
  const report = current.value
  // 重审必须有制度+原范围；旧报告只读保留，新建 review 关联 supersedes。
  if (!report || !report.policy || busy.value) return
  busy.value = true
  error.value = null
  try {
    const next = await createReview({
      policy_document_id: report.policy.id,
      scope: report.review.scope as ScopePayload,
      trigger_type: 'basis_outdated',
      supersedes_review_id: report.review.id,
    })
    current.value = next
    await loadReviews(false)
  // 失败转可读短码，避免把响应体或 [object Object] 展示给用户。
  } catch (e) {
    fail(e)
  } finally {
    busy.value = false
  }
}
const onFindingAction = async (payload: { findingId: number; action: FindingAction; note: string }) => {
  if (busy.value) return
  busy.value = true
  error.value = null
  try {
    current.value = await reviewFinding(payload.findingId, payload.action, payload.note)
    await loadReviews(false)
  // 失败转可读短码，避免把响应体或 [object Object] 展示给用户。
  } catch (e) {
    fail(e)
  } finally {
    busy.value = false
  }
}
const goLlmSettings = () => router.push({ path: '/settings', query: { tab: 'llm' } })
onMounted(async () => {
  await loadHealth()
  await loadReviews(true)
})
</script>

<template>
  <PageContainer :max-width="1200" :title="t('compliance.title')" :subtitle="t('compliance.subtitle')">
    <p class="disclaimer-top">{{ t('compliance.disclaimer') }}</p>
    <div v-if="error" class="banner danger" data-testid="compliance-error">
      {{ t(error.messageKey) }} <span class="meta">{{ t('compliance.error_label') }}: {{ error.code }}</span>
      <AppButton type="ghost" size="s" label="×" @click="error = null" />
    </div>
    <section v-if="health" class="health" data-testid="compliance-health">
      <strong>{{ t('compliance.health.title') }}</strong>
      <span class="meta">{{ t('compliance.health.schema') }}={{ health.schema_version }}</span>
      <span class="meta">{{ t('compliance.health.llm') }}={{ health.llm_enabled ? t('compliance.health.llm_on') : t('compliance.health.llm_off') }} ({{ health.llm_provider || '-' }}{{ health.llm_model ? '/' + health.llm_model : '' }})</span>
      <span class="meta">{{ t('compliance.health.storage_ready') }}={{ health.storage_ready ? t('compliance.yes') : t('compliance.no') }}</span>
      <span class="meta">{{ t('compliance.health.gold') }}={{ health.gold_set_status }}</span>
      <span class="meta">{{ t('compliance.health.obligations_grey') }}</span>
      <span class="meta">{{ t('compliance.health.scheduler') }}={{ health.scheduler_registered ? t('compliance.yes') : t('compliance.health.none') }}</span>
      <AppButton v-if="!health.llm_enabled" type="secondary" size="s" :label="t('compliance.go_settings')" data-testid="go-llm-settings" @click="goLlmSettings" />
      <p v-if="!health.llm_enabled" class="meta">{{ t('compliance.health.llm_disabled_hint') }}</p>
    </section>

    <ComplianceUploadCard @review-created="onReviewCreated" />

    <section class="history">
      <div class="history-head">
        <h3>{{ t('compliance.history.title') }}</h3>
        <AppButton type="secondary" size="s" :disabled="loading" :label="t('compliance.history.refresh')" @click="loadReviews(false)" />
      </div>
      <p v-if="!loading && !reports.length" class="meta">{{ t('compliance.history.empty') }}</p>
      <div v-for="r in reports" :key="r.id" class="history-row" :class="{ active: current && current.review.id === r.id }">
        <span><strong>{{ t('compliance.history.review_no') }}{{ r.id }}</strong> · {{ r.policy_title || r.original_filename }} · {{ r.status }}</span>
        <span v-if="r.basis_outdated_at" class="badge warn">{{ t('compliance.history.outdated') }}</span>
        <span v-if="r.pending_findings" class="badge warn">{{ t('compliance.history.pending_findings') }}={{ r.pending_findings }}</span>
        <span class="meta">{{ t('compliance.history.created') }}={{ r.created_at || '-' }} · {{ t('compliance.history.completed') }}={{ r.completed_at || '-' }}</span>
        <AppButton type="secondary" size="s" :disabled="loading" :label="t('compliance.history.select')" data-testid="select-review-btn" @click="selectReview(r.id)" />
      </div>
    </section>

    <p v-if="loading" class="meta">{{ t('compliance.loading') }}</p>
    <p v-if="!current && !loading" class="meta">{{ t('compliance.report.empty') }}</p>
    <ComplianceReportPanel
      v-if="current"
      :report="current"
      :busy="busy"
      @retry="onRetry"
      @rereview="onRereview"
      @finding-action="onFindingAction"
    />
    <ComplianceAnnualPanel @review-created="onReviewCreated" />
  </PageContainer>
</template>

<style scoped>
.disclaimer-top{padding: var(--space-8) var(--space-12);background:var(--warning-bg);border-left: var(--space-4) solid #d97706;border-radius: var(--ds-radius-xs)}
.banner{padding: var(--space-8) var(--space-12);border-radius: var(--ds-radius-sm);margin: var(--space-8) 0}.banner.danger{background:var(--danger-bg);border:1px solid var(--danger);color:var(--danger-text)}
.health{border:1px solid var(--border);border-radius: var(--ds-radius-md);padding: var(--space-8) var(--space-12);margin: var(--space-8) 0;display:flex;gap: var(--space-10);flex-wrap:wrap;align-items:center}
.meta{font-size: var(--font-size-12);color:var(--text-secondary)}
.history{margin-top: var(--space-16)}
.history-head{display:flex;gap: var(--space-8);align-items:center}
.history-row{display:flex;gap: var(--space-8);align-items:center;flex-wrap:wrap;border:1px solid var(--border);border-radius: var(--ds-radius-sm);padding: var(--space-6) var(--space-10);margin: var(--space-6) 0}
.history-row.active{border-color:var(--primary);background:var(--info-bg)}
.badge{padding: var(--space-1) var(--space-8);border-radius: var(--ds-radius-lg);font-size: var(--font-size-12)}.badge.warn{background:var(--warning-bg);color:var(--warn-text)}
.btn{padding: var(--space-4) var(--space-10);border-radius: var(--ds-radius-sm);border:1px solid var(--border);cursor:pointer;background:var(--surface)}
.btn:disabled{opacity:.55;cursor:not-allowed}
</style>
