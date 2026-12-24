<script setup lang="ts">
defineOptions({ name: 'ComplianceAnnualPanel' })
import { onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  createReview,
  getAnnualDue,
  reconcileBasis,
  type AnnualDueItem,
  type ComplianceReport,
  type ScopePayload,
} from '@/api/compliance'
import { extractComplianceError, type ComplianceErrorInfo } from '@/utils/complianceErrors'
import AppButton from '@/components/ui/AppButton.vue'
import AppInput from '@/components/ui/AppInput.vue'

const emit = defineEmits<{ (e: 'review-created', report: ComplianceReport): void }>()
const { t } = useI18n()
const due = ref<AnnualDueItem[]>([])
const loading = ref(false)
const busyKey = ref('')
const error = ref<ComplianceErrorInfo | null>(null)
const notice = ref('')
const fallback = reactive<Record<number, string>>({})

const loadDue = async () => {
  loading.value = true
  error.value = null
  try {
    due.value = (await getAnnualDue()).due
  // 失败转可读短码，避免把响应体或 [object Object] 展示给用户。
  } catch (e) {
    error.value = extractComplianceError(e)
  } finally {
    loading.value = false
  }
}
const splitList = (value: string) => value.split(/[,\uFF0C]/).map((v) => v.trim()).filter(Boolean)
const createAnnual = async (item: AnnualDueItem) => {
  error.value = null
  let scope: ScopePayload
  // 有历史 scope 用建议值；无历史时必须用户填，空 scope 不能假装年审。
  if (item.has_scope) {
    scope = item.suggested_scope as ScopePayload
  } else {
    const industry = splitList(fallback[item.policy_document_id] || '')
    // 无历史 scope 时必须用户填写，避免空 scope 假年审。
    if (!industry.length) {
      error.value = { code: 'scope_required', messageKey: 'compliance.errors.scope_required' }
      return
    }
    scope = { industry }
  }
  busyKey.value = `annual-${item.policy_document_id}`
  try {
    const report = await createReview({
      policy_document_id: item.policy_document_id,
      scope,
      trigger_type: 'annual',
    })
    emit('review-created', report)
    await loadDue()
  // 失败转可读短码，避免把响应体或 [object Object] 展示给用户。
  } catch (e) {
    error.value = extractComplianceError(e)
  } finally {
    busyKey.value = ''
  }
}
const reconcile = async () => {
  error.value = null
  notice.value = ''
  busyKey.value = 'reconcile'
  try {
    const result = await reconcileBasis()
    notice.value = t('compliance.annual.reconciled', { count: result.marked_count })
  // 失败转可读短码，避免把响应体或 [object Object] 展示给用户。
  } catch (e) {
    error.value = extractComplianceError(e)
  } finally {
    busyKey.value = ''
  }
}
onMounted(loadDue)
defineExpose({ reload: loadDue })
</script>

<template>
  <section class="card">
    <div class="head">
      <h3>{{ t('compliance.annual.title') }}</h3>
      <AppButton type="secondary" size="s" :loading="loading" :disabled="loading || !!busyKey" :label="t('compliance.history.refresh')" @click="loadDue" />
      <AppButton type="secondary" size="s" :loading="busyKey === 'reconcile'" :disabled="!!busyKey" :label="t('compliance.annual.reconcile')" data-testid="reconcile-btn" @click="reconcile" />
    </div>
    <p class="meta">{{ t('compliance.annual.hint') }}</p>
    <p v-if="error" class="banner danger">{{ t(error.messageKey) }} <span class="meta">{{ error.code }}</span></p>
    <p v-if="notice" class="banner info">{{ notice }}</p>
    <p v-if="!loading && !due.length" class="meta">{{ t('compliance.annual.empty') }}</p>
    <div v-for="item in due" :key="item.policy_document_id" class="due-row" data-testid="annual-due-item">
      <div>
        <strong>{{ item.title || item.policy_document_id }}</strong>
        <span class="meta"> · {{ t('compliance.annual.reason') }}={{ t(`compliance.annual.${item.reason === 'never_completed' ? 'never' : 'due'}`) }}
          · {{ t('compliance.annual.last_completed') }}={{ item.last_completed_at || t('compliance.annual.never') }}
          · {{ item.has_scope ? t('compliance.annual.scope_from_last') : t('compliance.annual.fill_scope') }}</span>
      </div>
      <AppInput v-if="!item.has_scope" v-model="fallback[item.policy_document_id]" :placeholder="t('compliance.annual.industry_placeholder')" size="s" />
      <AppButton type="primary" size="s" :loading="busyKey === `annual-${item.policy_document_id}`" :disabled="!!busyKey" :label="t('compliance.annual.create')" @click="createAnnual(item)" />
    </div>
  </section>
</template>

<style scoped>
.card{border:1px solid var(--border);border-radius: var(--ds-radius-md);padding: var(--space-12);background:var(--surface);margin-top: var(--space-14)}
.head{display:flex;gap: var(--space-8);align-items:center;flex-wrap:wrap}
.meta{font-size: var(--font-size-12);color:var(--text-secondary)}
.banner{padding: var(--space-8) var(--space-12);border-radius: var(--ds-radius-sm);margin: var(--space-8) 0}.banner.danger{background:var(--danger-bg);border:1px solid var(--danger);color:var(--danger-text)}.banner.info{background:var(--info-bg);border:1px solid var(--info);color:var(--info-text)}
.btn{padding: var(--space-4) var(--space-10);border-radius: var(--ds-radius-sm);border:1px solid var(--border);cursor:pointer;background:var(--surface)}
.btn.primary{background:var(--primary);color:var(--surface);border-color:var(--primary)}.btn:disabled{opacity:.55;cursor:not-allowed}
.due-row{display:flex;gap: var(--space-8);align-items:center;flex-wrap:wrap;border-top:1px dashed var(--border);padding: var(--space-8) 0}
.due-row input{padding: var(--space-4) var(--space-6);border:1px solid var(--border);border-radius: var(--ds-radius-sm)}
</style>
