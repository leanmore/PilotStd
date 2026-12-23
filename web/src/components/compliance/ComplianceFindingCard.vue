<script setup lang="ts">
defineOptions({ name: 'ComplianceFindingCard' })
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { ComplianceFinding, FindingAction } from '@/api/compliance'
import AppButton from '@/components/ui/AppButton.vue'
import AppInput from '@/components/ui/AppInput.vue'

const props = defineProps<{ finding: ComplianceFinding; busy: boolean }>()
const emit = defineEmits<{ (e: 'action', payload: { findingId: number; action: FindingAction; note: string }): void }>()
const { t } = useI18n()
const note = ref('')

const act = (action: FindingAction) => {
  // 只有 pending 才允许人工动作；终态禁用，避免重复/越权复核。
  if (props.finding.review_status !== 'pending' || props.busy) return
  emit('action', { findingId: props.finding.finding_id, action, note: note.value })
}
</script>

<template>
  <div class="finding-card" :class="{ partial: finding.partial_coverage }">
    <div class="finding-head">
      <strong>{{ t('compliance.finding.title') }} #{{ finding.finding_id }}</strong>
      <span class="badge">{{ t(`compliance.issue.${finding.issue_type}`) }}</span>
      <span class="badge">{{ t(`compliance.severity.${finding.severity}`) }}</span>
      <span v-if="finding.partial_coverage" class="badge warn">{{ t('compliance.finding.partial') }}</span>
      <span class="badge" :class="`rv-${finding.review_status}`">{{ t(`compliance.finding.status_${finding.review_status}`) }}</span>
    </div>
    <div class="quotes">
      <div><span class="label">{{ t('compliance.finding.quote_policy') }}</span><blockquote>{{ finding.quote_policy }}</blockquote></div>
      <div><span class="label">{{ t('compliance.finding.quote_legal') }}</span><blockquote>{{ finding.quote_legal }}</blockquote></div>
    </div>
    <p><span class="label">{{ t('compliance.finding.reason') }}:</span> {{ finding.reason }}</p>
    <p><span class="label">{{ t('compliance.finding.suggestion') }}:</span> {{ finding.suggestion }}</p>
    <p class="meta">
      {{ t('compliance.finding.confidence') }}={{ finding.confidence_raw }} ·
      {{ t('compliance.finding.effective') }}={{ finding.confidence_effective }} ·
      penalty={{ finding.confidence_penalty }}
    </p>
    <div v-if="finding.basis_snapshot" class="basis-block">
      <div class="basis-head">{{ t('compliance.basis.kind.' + finding.basis_snapshot.basis_kind) }} · #{{ finding.basis_snapshot.snapshot_id }}</div>
      <p class="meta">
        {{ t('compliance.finding.basis_status') }}={{ finding.basis_snapshot.status_at_review }} ·
        {{ t('compliance.finding.witness') }}={{ finding.basis_snapshot.adopted_witness }} ·
        {{ t('compliance.finding.usable_until') }}={{ finding.basis_snapshot.usable_until_at_review }} ·
        {{ t('compliance.finding.generation') }}={{ finding.basis_snapshot.based_on_generation_at_review }}
      </p>
      <p v-if="finding.basis_snapshot.coverage_annotation" class="warn-text">
        {{ t('compliance.finding.coverage_annotation') }}: {{ finding.basis_snapshot.coverage_annotation }}
      </p>
      <p v-if="finding.basis_snapshot.live_checked_at" class="meta">{{ t('compliance.finding.live_checked') }}={{ finding.basis_snapshot.live_checked_at }}</p>
      <blockquote>{{ finding.basis_snapshot.text }}</blockquote>
      <a :href="finding.source_url" target="_blank" rel="noopener noreferrer">{{ finding.source_url }}</a>
      <p class="meta">{{ t('compliance.finding.text_hash') }}={{ finding.basis_snapshot.text_hash }}</p>
    </div>
    <div v-if="finding.review_status !== 'pending'" class="reviewed">
      {{ t('compliance.finding.review_status') }}={{ t(`compliance.finding.status_${finding.review_status}`) }} ·
      {{ t('compliance.finding.reviewer') }}={{ finding.reviewer || '-' }} ·
      {{ t('compliance.finding.reviewed_at') }}={{ finding.reviewed_at || '-' }}
      <span v-if="finding.review_note"> · {{ t('compliance.finding.note') }}: {{ finding.review_note }}</span>
    </div>
    <div v-else class="review-actions">
      <p class="meta">{{ t('compliance.finding.pending_hint') }}</p>
      <AppInput v-model="note" :placeholder="t('compliance.finding.note_placeholder')" :disabled="busy" size="s" />
      <AppButton type="primary" size="s" :disabled="busy" :label="t('compliance.finding.confirm')" data-testid="confirm-finding-btn" @click="act('confirmed')" />
      <AppButton type="danger" size="s" :disabled="busy" :label="t('compliance.finding.reject')" data-testid="reject-finding-btn" @click="act('rejected')" />
      <AppButton type="secondary" size="s" :disabled="busy" :label="t('compliance.finding.fixed')" data-testid="fixed-finding-btn" @click="act('fixed')" />
      <span v-if="busy" class="meta">{{ t('compliance.finding.action_busy') }}</span>
    </div>
  </div>
</template>

<style scoped>
.finding-card{border:1px solid var(--border);border-radius: var(--ds-radius-md);padding: var(--space-12);margin: var(--space-10) 0;background:var(--surface)}
.finding-card.partial{border-left: var(--space-4) solid #d97706}
.finding-head{display:flex;gap: var(--space-8);align-items:center;flex-wrap:wrap;margin-bottom: var(--space-8)}
.badge{display:inline-block;padding: var(--space-1) var(--space-8);border-radius: var(--ds-radius-lg);background:var(--border-light);font-size: var(--font-size-12)}
.badge.warn{background:var(--warning-bg);color:var(--warn-text)}
.rv-confirmed{background:var(--success-bg);color:var(--success-text)}.rv-rejected{background:var(--danger-bg);color:var(--danger-text)}.rv-fixed{background:var(--info-bg);color:var(--info-text)}
.label{font-weight: var(--font-weight-semibold);margin-right: var(--space-4)}.meta{font-size: var(--font-size-12);color:var(--text-secondary);margin: var(--space-4) 0}
.quotes{display:flex;flex-wrap:wrap;gap: var(--space-8)}
blockquote{margin: var(--space-4) 0;padding: var(--space-6) var(--space-10);border-left: var(--space-3) solid var(--info);background:var(--surface-raised);white-space:pre-wrap}
.basis-block{margin-top: var(--space-8);border-top:1px dashed var(--border);padding-top:var(--space-8)}
.basis-head{font-weight: var(--font-weight-semibold)}.warn-text{color:var(--warn-text)}
.review-actions{display:flex;gap: var(--space-8);align-items:center;flex-wrap:wrap;margin-top: var(--space-8)}
.reviewed{margin-top: var(--space-8);font-size: var(--font-size-13)}
.btn{padding: var(--space-4) var(--space-10);border-radius: var(--ds-radius-sm);border:1px solid var(--border);cursor:pointer;background:var(--surface)}
.btn:disabled{opacity:.55;cursor:not-allowed}
</style>
