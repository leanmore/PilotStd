<script setup lang="ts">
defineOptions({ name: 'ComplianceUploadCard' })
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  createReview,
  uploadPolicy,
  type ComplianceReport,
  type PolicyUploadResponse,
  type ScopePayload,
  type StandardAdoptionInput,
} from '@/api/compliance'
import { extractComplianceError, type ComplianceErrorInfo } from '@/utils/complianceErrors'
import AppButton from '@/components/ui/AppButton.vue'
import AppInput from '@/components/ui/AppInput.vue'
import AppSelect from '@/components/ui/AppSelect.vue'

const emit = defineEmits<{ (e: 'review-created', report: ComplianceReport): void }>()
const { t } = useI18n()
const file = ref<File | null>(null)
const title = ref('')
const busy = ref(false)
const uploaded = ref<PolicyUploadResponse | null>(null)
const error = ref<ComplianceErrorInfo | null>(null)
const scope = reactive({ industry: '', region: '', enterprise_type: '', product: '', business: '' })
const adoptions = ref<StandardAdoptionInput[]>([])
const basisOptions = ['law_reference', 'mandatory_standard_reference', 'enterprise_declaration', 'contract', 'enterprise_document']
const basisSelectOptions = computed(() =>
  basisOptions.map((value) => ({ value, label: t(`compliance.scope.adoption_basis_${value}`) })),
)

const splitList = (value: string) => value.split(/[,\uFF0C]/).map((v) => v.trim()).filter(Boolean)
const onFile = (event: Event) => {
  const input = event.target as HTMLInputElement
  // 文件选择变化即清空旧上传结果，避免拿旧制度开始新范围审查。
  file.value = input.files && input.files[0] ? input.files[0] : null
  uploaded.value = null
  error.value = null
}
const addAdoption = () => {
  adoptions.value.push({ standard_number: '', adoption_basis: 'enterprise_document', adoption_evidence: '' })
}
const removeAdoption = (index: number) => {
  adoptions.value.splice(index, 1)
}
const doUpload = async () => {
  // 未选文件不能发请求；错误以可读短码显示。
  if (!file.value) {
    error.value = { code: 'no_file', messageKey: 'compliance.upload.upload_failed' }
    return
  }
  busy.value = true
  error.value = null
  try {
    uploaded.value = await uploadPolicy(file.value, title.value)
  // 失败转可读短码，避免把响应体或 [object Object] 展示给用户。
  } catch (e) {
    error.value = extractComplianceError(e)
  } finally {
    busy.value = false
  }
}
const buildScope = (): ScopePayload | null => {
  const result: ScopePayload = {}
  for (const key of ['industry', 'region', 'enterprise_type', 'product', 'business'] as const) {
    const values = splitList(scope[key])
    // 空维度不下发；至少一项非空才允许开始审查。
    if (values.length) result[key] = values
  }
  const hasBase = Object.keys(result).length > 0
  const rows: StandardAdoptionInput[] = []
  for (const row of adoptions.value) {
    // 完全空行忽略；半填行明确报 scope_adoption_invalid，不能静默丢证据。
    if (!row.standard_number && !row.adoption_basis && !row.adoption_evidence) continue
    // 半填的采标证据不能静默丢弃，避免把无证据标准当强制。
    if (!row.standard_number.trim() || !row.adoption_evidence.trim()) {
      error.value = { code: 'scope_adoption_invalid', messageKey: 'compliance.errors.scope_adoption_invalid' }
      return null
    }
    rows.push({ ...row, standard_number: row.standard_number.trim(), adoption_evidence: row.adoption_evidence.trim() })
  }
  if (rows.length) result.standard_adoptions = rows
  // 无适用范围/证据时不能发起审查，避免空 scope 被误当全部适用。
  if (!hasBase) {
    error.value = { code: 'scope_required', messageKey: 'compliance.errors.scope_required' }
    return null
  }
  return result
}
const doStart = async () => {
  // 未解析/0 条款不能开审，避免拿空制度生成通过报告。
  if (!uploaded.value || uploaded.value.parse_status !== 'parsed' || uploaded.value.clause_count < 1) return
  const payload = buildScope()
  // scope 校验失败已显示错误，不能继续发请求。
  if (!payload) return
  busy.value = true
  error.value = null
  try {
    const report = await createReview({ policy_document_id: uploaded.value.policy_document_id, scope: payload })
    emit('review-created', report)
  // 失败转可读短码，避免把响应体或 [object Object] 展示给用户。
  } catch (e) {
    error.value = extractComplianceError(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="card">
    <h3>{{ t('compliance.upload.title') }}</h3>
    <div class="row">
      <label>{{ t('compliance.upload.file_label') }}</label>
      <AppInput type="file" bare accept=".docx,.pdf,.txt" data-testid="policy-file" @change="onFile" />
      <span class="meta">{{ file ? file.name : t('compliance.upload.no_file') }}</span>
    </div>
    <div class="row">
      <label>{{ t('compliance.upload.title_label') }}</label>
      <AppInput v-model="title" :placeholder="t('compliance.upload.title_placeholder')" data-testid="policy-title" size="m" />
      <AppButton type="secondary" size="s" :loading="busy" :disabled="busy || !file" :label="t('compliance.upload.submit')" data-testid="upload-btn" @click="doUpload" />
      <AppButton type="primary" size="s" :loading="busy" :disabled="busy || !uploaded || uploaded.parse_status !== 'parsed' || uploaded.clause_count < 1" :label="t('compliance.scope.start')" data-testid="start-review-btn" @click="doStart" />
    </div>
    <div v-if="uploaded" class="upload-result" data-testid="upload-result">
      <span class="badge" :class="uploaded.parse_status === 'parsed' ? 'ok' : 'bad'">{{ t(uploaded.parse_status === 'parsed' ? 'compliance.upload.parsed' : 'compliance.upload.parse_failed') }}</span>
      <span class="meta">{{ t('compliance.upload.policy_title') }}: {{ uploaded.title }} · {{ t('compliance.upload.clause_count') }}={{ uploaded.clause_count }}</span>
      <span v-if="uploaded.parse_error" class="meta"> ({{ uploaded.parse_error }})</span>
    </div>
    <div v-if="error" class="banner danger" data-testid="upload-error">
      {{ t(error.messageKey) }} <span class="meta">{{ t('compliance.error_label') }}: {{ error.code }}</span>
    </div>

    <div class="scope-block">
      <h4>{{ t('compliance.scope.title') }}</h4>
      <p class="meta">{{ t('compliance.scope.hint') }}</p>
      <div class="scope-grid">
        <label v-for="field in (['industry','region','enterprise_type','product','business'] as const)" :key="field">
          <span>{{ t(`compliance.scope.${field}`) }}</span>
          <AppInput v-model="scope[field]" :data-testid="`scope-${field}`" :placeholder="t('compliance.scope.hint')" size="m" />
        </label>
      </div>
      <details>
        <summary>{{ t('compliance.scope.adoption_title') }}</summary>
        <div v-for="(row, index) in adoptions" :key="index" class="adoption-row">
          <AppInput v-model="row.standard_number" :placeholder="t('compliance.scope.standard_number')" size="s" />
          <AppSelect v-model="row.adoption_basis" :options="basisSelectOptions" option-label="label" option-value="value" size="s" />
          <AppInput v-model="row.adoption_evidence" :placeholder="t('compliance.scope.adoption_evidence')" size="s" />
          <AppButton type="ghost" size="s" :label="t('compliance.scope.remove')" @click="removeAdoption(index)" />
        </div>
        <AppButton type="secondary" size="s" :label="t('compliance.scope.add_adoption')" @click="addAdoption" />
      </details>
    </div>
  </section>
</template>

<style scoped>
.card{border:1px solid var(--border);border-radius: var(--ds-radius-md);padding: var(--space-12);background:var(--surface)}
.row{display:flex;gap: var(--space-8);align-items:center;flex-wrap:wrap;margin: var(--space-6) 0}

.meta{font-size: var(--font-size-12);color:var(--text-secondary)}
.btn{padding: 5px var(--space-12);border-radius: var(--ds-radius-sm);border:1px solid var(--border);cursor:pointer;background:var(--surface)}
.btn:disabled{opacity:.55;cursor:not-allowed}
.upload-result{margin: var(--space-8) 0;display:flex;gap: var(--space-8);align-items:center;flex-wrap:wrap}
.badge{padding: var(--space-1) var(--space-8);border-radius: var(--ds-radius-lg);font-size: var(--font-size-12)}.badge.ok{background:var(--success-bg);color:var(--success-text)}.badge.bad{background:var(--danger-bg);color:var(--danger-text)}
.banner.danger{padding: var(--space-8) var(--space-12);border-radius: var(--ds-radius-sm);background:var(--danger-bg);border:1px solid var(--danger);color:var(--danger-text);margin: var(--space-8) 0}
.scope-block{margin-top: var(--space-12);border-top:1px dashed var(--border);padding-top:var(--space-8)}
.scope-grid{display:flex;flex-wrap:wrap;gap: var(--space-8)}
.scope-grid label{display:flex;flex-direction:column;gap: var(--space-2);font-size: var(--font-size-13)}
.scope-grid input{padding: var(--space-4) var(--space-6);border:1px solid var(--border);border-radius: var(--ds-radius-sm)}
.adoption-row{display:flex;gap: var(--space-6);flex-wrap:wrap;margin: var(--space-6) 0}

details{margin-top: var(--space-8)}
</style>
