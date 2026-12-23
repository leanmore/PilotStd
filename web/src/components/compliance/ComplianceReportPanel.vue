<script setup lang="ts">
defineOptions({ name: 'ComplianceReportPanel' })
import { useI18n } from 'vue-i18n'
import type { ComplianceReport, FindingAction } from '@/api/compliance'
import { complianceErrorKey } from '@/utils/complianceErrors'
import ComplianceFindingCard from './ComplianceFindingCard.vue'
import AppButton from '@/components/ui/AppButton.vue'

const props = defineProps<{ report: ComplianceReport; busy: boolean }>()
const emit = defineEmits<{
  (e: 'retry'): void
  (e: 'rereview'): void
  (e: 'finding-action', payload: { findingId: number; action: FindingAction; note: string }): void
}>()
const { t } = useI18n()

const coverageKeys = ['reviewed_ok', 'finding', 'unverifiable', 'invalid_output', 'failed', 'pending', 'terminal', 'incomplete'] as const
const reviewKeys = ['pending', 'confirmed', 'rejected', 'fixed'] as const
// 未知 reason 统一落 nonterminal；不能把未映射原因原样显示成乱码/对象。
const reasonKey = (reason: string) => (reason.startsWith('nonterminal_') ? 'compliance.reasons.nonterminal' : `compliance.reasons.${reason}`)
const canRetry = () => props.report.review.status !== 'completed' && !props.report.review.basis_outdated_at
</script>

<template>
  <section class="report-panel">
    <div class="panel-title">
      <h3>{{ t('compliance.report.title') }} #{{ report.review.id }}</h3>
      <span class="badge" :class="`st-${report.review.status}`">{{ t(`compliance.review_state.${report.review.status}`) }}</span>
    </div>
    <p class="disclaimer">{{ t('compliance.disclaimer') }}</p>
    <p class="meta">
      {{ t('compliance.report.status_label') }}={{ report.review.status }} ·
      {{ t('compliance.report.trigger') }}={{ report.review.trigger_type }} ·
      {{ t('compliance.report.created') }}={{ report.review.created_at || '-' }} ·
      {{ t('compliance.report.completed') }}={{ report.review.completed_at || '-' }}
      <template v-if="report.review.supersedes_review_id"> · supersedes=#{{ report.review.supersedes_review_id }}</template>
    </p>
    <div v-if="report.review.basis_outdated_at" class="banner danger">
      <strong>{{ t('compliance.report.basis_outdated') }}</strong> ({{ report.review.basis_outdated_at }})
      <p>{{ t('compliance.report.basis_outdated_hint') }}</p>
      <p class="meta">{{ report.review.basis_outdated_reason }}</p>
    </div>
    <div v-if="report.review.needs_rereview" class="banner warn">{{ t('compliance.report.needs_rereview') }}</div>
    <div v-if="report.quality.gold_set_status === 'missing'" class="banner warn">
      <strong>{{ t('compliance.report.quality_unverified_title') }}</strong>
      <p>{{ t('compliance.report.quality_unverified_text') }}</p>
    </div>
    <div v-if="!report.review.completed" class="banner danger">
      <strong>{{ t('compliance.report.incomplete_title') }}</strong>
      <ul>
        <li v-for="reason in report.review.incomplete_reasons" :key="reason">{{ t(reasonKey(reason)) }}</li>
      </ul>
    </div>
    <p class="closed-note">{{ t('compliance.report.closed_note') }}</p>
    <div class="actions">
      <AppButton v-if="canRetry()" type="secondary" size="s" :loading="busy" :label="t('compliance.report.retry')" data-testid="retry-review-btn" @click="emit('retry')" />
      <AppButton v-if="report.review.basis_outdated_at || report.review.needs_rereview" type="primary" size="s" :loading="busy" :label="t('compliance.report.re_review')" data-testid="rereview-btn" @click="emit('rereview')" />
      <span class="meta">{{ canRetry() ? t('compliance.report.retry_hint') : t('compliance.report.re_review_hint') }}</span>
    </div>

    <h4>{{ t('compliance.coverage.title') }}</h4>
    <div class="coverage-grid">
      <div class="cov total"><span>{{ t('compliance.coverage.total') }}</span><strong>{{ report.coverage.total_items }}</strong></div>
      <div v-for="key in coverageKeys" :key="key" class="cov" :class="`cov-${key}`">
        <span>{{ t(`compliance.coverage.${key}`) }}</span><strong>{{ report.coverage[key] }}</strong>
      </div>
      <div class="cov"><span>{{ t('compliance.coverage.findings') }}</span><strong>{{ report.coverage.findings }}</strong></div>
      <div v-for="key in reviewKeys" :key="key" class="cov"><span>{{ t(`compliance.coverage.review_${key}`) }}</span><strong>{{ report.coverage.finding_review_status[key] }}</strong></div>
    </div>
    <p class="meta">{{ t('compliance.coverage.obligations') }}: {{ t('compliance.health.obligations_grey') }} · counted={{ report.coverage.obligations.counted_in_coverage }}</p>

    <h4>{{ t('compliance.item.title') }}</h4>
    <p v-if="!report.items.length" class="meta">{{ t('compliance.report.no_items') }}</p>
    <article v-for="item in report.items" :key="item.item_id" class="item" :class="`item-${item.state}`">
      <div class="item-head">
        <strong>{{ item.clause_no || t('compliance.item.clause') }}</strong>
        <span v-if="item.path && item.path !== item.clause_no" class="meta">{{ item.path }}</span>
        <span class="badge" :class="`st-${item.state}`">{{ t(`compliance.state.${item.state}`) }}</span>
        <span v-if="item.verdict" class="badge">{{ t(`compliance.verdict.${item.verdict}`) }}</span>
        <span class="meta">{{ t('compliance.item.attempts') }}={{ item.attempt_count }}</span>
      </div>
      <div class="label">{{ t('compliance.item.policy_text') }}</div>
      <pre class="clause-text">{{ item.policy_text }}</pre>
      <p v-if="item.error_code" class="error-line">{{ t('compliance.error_label') }}: {{ item.error_code }} · {{ t(complianceErrorKey(item.error_code)) }}</p>
      <div v-if="item.basis.length" class="basis-list">
        <div class="label">{{ t('compliance.item.basis_title') }}</div>
        <div v-for="b in item.basis" :key="b.snapshot_id" class="basis-row">
          <div>
            <span class="badge">{{ t(`compliance.basis.kind.${b.basis_kind}`) }}</span>
            <span v-if="b.partial_coverage" class="badge warn">{{ t('compliance.basis.partial') }}</span>
            <span class="meta">#{{ b.snapshot_id }} · {{ b.status_at_review }} · {{ b.adopted_witness }} · {{ b.usable_until_at_review }} · gen={{ b.based_on_generation_at_review }}</span>
            <span v-if="b.coverage_annotation" class="meta"> · {{ b.coverage_annotation }}</span>
            <span v-if="b.live_checked_at" class="meta"> · live={{ b.live_checked_at }}</span>
          </div>
          <a :href="b.source_url" target="_blank" rel="noopener noreferrer">{{ b.source_url }}</a>
          <p class="meta">{{ t('compliance.finding.text_hash') }}={{ b.text_hash }}</p>
        </div>
      </div>
      <p v-else class="meta">{{ t('compliance.item.no_basis') }}</p>
      <div v-if="item.llm_calls.length" class="llm-list">
        <span class="label">{{ t('compliance.item.llm_calls') }}:</span>
        <span v-for="c in item.llm_calls" :key="c.id" class="meta">
          [{{ c.provider }}/{{ c.status }} attempt={{ c.attempt }} {{ t('compliance.item.tokens') }}={{ c.input_tokens + c.output_tokens }} {{ t('compliance.item.cached') }}={{ c.cached }} {{ t('compliance.item.latency') }}={{ c.latency_ms }}<template v-if="c.error_code"> err={{ c.error_code }}</template>]
        </span>
      </div>
      <ComplianceFindingCard
        v-for="f in item.findings"
        :key="f.finding_id"
        :finding="f"
        :busy="busy"
        @action="(payload) => emit('finding-action', payload)"
      />
      <p v-if="!item.findings.length" class="meta">{{ t('compliance.item.empty_findings') }}</p>
    </article>
  </section>
</template>

<style scoped>
.report-panel{margin-top: var(--space-16)}
.panel-title{display:flex;gap: var(--space-10);align-items:center;flex-wrap:wrap}
.disclaimer{padding: var(--space-8) var(--space-12);background:var(--warning-bg);border-left: var(--space-4) solid #d97706;white-space:normal}
.banner{padding: var(--space-8) var(--space-12);border-radius: var(--ds-radius-sm);margin: var(--space-8) 0}
.banner.warn{background:var(--warning-bg);border:1px solid var(--warning);color:var(--warn-text)}
.banner.danger{background:var(--danger-bg);border:1px solid var(--danger);color:var(--danger-text)}
.actions{display:flex;gap: var(--space-8);align-items:center;flex-wrap:wrap;margin: var(--space-10) 0}
.btn{padding: 5px var(--space-12);border-radius: var(--ds-radius-sm);border:1px solid var(--border);cursor:pointer;background:var(--surface)}
.btn.primary{background:var(--primary);color:var(--surface);border-color:var(--primary)}.btn:disabled{opacity:.55;cursor:not-allowed}
.coverage-grid{display:flex;flex-wrap:wrap;gap: var(--space-8)}
.cov{border:1px solid var(--border);border-radius: var(--ds-radius-md);padding: var(--space-8);display:flex;flex-direction:column;gap: var(--space-2)}
.cov strong{font-size: var(--font-size-20)}.cov-finding{border-color:var(--warning)}.cov-failed,.cov-invalid_output,.cov-pending{border-color:var(--danger)}
.item{border:1px solid var(--border);border-radius: var(--ds-radius-md);padding: var(--space-12);margin: var(--space-10) 0}
.item-head{display:flex;gap: var(--space-8);align-items:center;flex-wrap:wrap;margin-bottom: var(--space-6)}
.badge{display:inline-block;padding: var(--space-1) var(--space-8);border-radius: var(--ds-radius-lg);background:var(--border-light);font-size: var(--font-size-12)}
.badge.warn{background:var(--warning-bg);color:var(--warn-text)}
.st-reviewed_ok{background:var(--info-bg);color:var(--info-text)}.st-finding{background:var(--warning-bg);color:var(--warn-text)}
.st-unverifiable{background:var(--primary-bg);color:var(--primary)}.st-invalid_output,.st-failed,.st-pending{background:var(--danger-bg);color:var(--danger-text)}
.clause-text{white-space:pre-wrap;background:var(--surface-raised);padding: var(--space-8);border-radius: var(--ds-radius-sm);margin: var(--space-4) 0}
.label{font-weight: var(--font-weight-semibold);font-size: var(--font-size-13)}.meta{font-size: var(--font-size-12);color:var(--text-secondary);margin: var(--space-4) 0}
.error-line{color:var(--danger-text);font-size: var(--font-size-13)}.closed-note{font-weight: var(--font-weight-semibold);color:var(--warn-text)}
.basis-row{border-left: var(--space-3) solid var(--info);padding: var(--space-4) var(--space-8);margin: var(--space-4) 0;font-size: var(--font-size-13)}
.llm-list{font-size: var(--font-size-12);margin: var(--space-6) 0}
a{word-break:break-all}
</style>
