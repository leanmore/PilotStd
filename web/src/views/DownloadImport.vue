<script setup lang="ts">
/**
 * DownloadImport — Q24: 手动导入下载列表
 * 支持文本域输入标准号（一行一个）或上传 CSV/TXT 文件。
 */
defineOptions({ name: 'DownloadImport' })
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { postDownloadImport } from '@/api/download'
import Column from 'primevue/column'
import Tag from 'primevue/tag'
import AppButton from '@/components/ui/AppButton.vue'
import AppInput from '@/components/ui/AppInput.vue'
import AppTable from '@/components/ui/AppTable.vue'
import AppCard from '@/components/ui/AppCard.vue'

interface ImportResult {
  valid: string[]
  invalid: string[]
  duplicates: string[]
  total: number
  success: number
  failed: number
  skipped: number
  results: Array<{
    standard_number: string
    standard_name: string
    status: string
    saved_path: string
    error: string
  }>
}

const { t } = useI18n()
const textInput = ref('')
const submitting = ref(false)
const result = ref<ImportResult | null>(null)
const showInvalid = ref(false)
/** 已选文件名（原生 file input 被隐藏，文件名必须由受控文案展示） */
const selectedFileName = ref('')
/** 隐藏的原生上传域；由 AppButton 以用户手势触发 click()，键盘用户走按钮 */
const fileInput = ref<InstanceType<typeof AppInput> | null>(null)

function statusSeverity(status: string) {
  const map: Record<string, 'success' | 'danger' | 'warn' | 'info'> = {
    success: 'success', failed: 'danger', skipped: 'warn',
  }
  return map[status] || 'info'
}

// 2026-11-25 修复（D-8）：提交失败原来静默把 result 置 null，用户看不到任何反馈。
const submitError = ref('')

async function handleSubmit() {
  if (!textInput.value.trim()) return
  submitting.value = true
  submitError.value = ''
  try {
    const { data } = await postDownloadImport(textInput.value)
    result.value = data as ImportResult
  } catch (e: any) {
    result.value = null
    submitError.value = e?.response?.data?.detail || e?.response?.data?.error || t('common.error')
  } finally {
    submitting.value = false
  }
}

function handleFileUpload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  selectedFileName.value = file.name
  const reader = new FileReader()
  reader.onload = (e) => {
    const content = e.target?.result as string
    const lines = content.split('\n').map(l => l.trim()).filter(Boolean)
    if (textInput.value) textInput.value += '\n'
    textInput.value += lines.join('\n')
  }
  reader.readAsText(file)
  // 清空 DOM value，允许再次选择同一个文件（否则 change 不触发）
  input.value = ''
}

/**
 * 打开文件选择框。
 *
 * 原生 <input type="file"> 的按钮文案（"Browse…"）与空态提示（"No file selected."）
 * 由浏览器语言决定，无法 i18n；故把它视觉隐藏，改由走 i18n 的 AppButton 触发 click()。
 * 按钮本身是原生 <button>（AppButton），可 Tab 聚焦、Enter/Space 触发，键盘路径不丢。
 */
function openFilePicker() {
  if (submitting.value) return
  const el = fileInput.value?.$el as HTMLInputElement | undefined
  el?.click()
}

/** 清空输入与结果，同时重置已选文件展示（清空后回到 i18n 占位文案） */
function handleClear() {
  textInput.value = ''
  result.value = null
  selectedFileName.value = ''
  const el = fileInput.value?.$el as HTMLInputElement | undefined
  if (el) el.value = ''
}
</script>

<template>
  <div class="download-import">
    <h2>{{ t('download.manual_import.title') }}</h2>

    <AppCard class="mb-3">
      <template #content>
        <div class="input-area">
          <AppInput
            v-model="textInput"
            type="textarea"
            :rows="8"
            :placeholder="t('download.manual_import.placeholder')"
            class="w-full"
            :disabled="submitting"
          />
          <div class="file-upload mt-2">
            <!-- 原生 file input 的可见文案由浏览器语言决定，无法 i18n；
                 故用 hidden 属性视觉隐藏（UA 样式 display:none），由下方 i18n 的 AppButton
                 以用户手势 click() 唤起，已选文件名/空态提示全部走 t()，
                 不再出现 "Browse…/No file selected."。 -->
            <AppInput
              ref="fileInput"
              type="file"
              bare
              accept=".csv,.txt"
              tabindex="-1"
              hidden
              @change="handleFileUpload"
              :disabled="submitting"
            />
            <AppButton
              :label="t('download.manual_import.choose_file')"
              icon="pi pi-upload"
              size="s"
              type="secondary"
              :disabled="submitting"
              @click="openFilePicker"
            />
            <span class="file-name text-sm text-color-secondary" aria-live="polite">
              {{ selectedFileName
                ? t('download.manual_import.selected_file', { name: selectedFileName })
                : t('download.manual_import.no_file_selected') }}
            </span>
            <span class="hint text-sm text-color-secondary">
              {{ t('download.manual_import.upload_hint') }}
            </span>
          </div>
        </div>
      </template>
    </AppCard>

    <div class="actions mb-3">
<AppButton
        :label="t('download.manual_import.submit')"
        icon="pi pi-download"
        @click="handleSubmit"
        :loading="submitting"
        :disabled="!textInput.trim()"
        size="m"
        type="secondary"
      />
      <AppButton
        :label="t('download.manual_import.clear')"
        icon="pi pi-times"
        @click="handleClear"
        class="ml-2"
        size="m"
        type="ghost"
      />
    </div>

    <p v-if="submitError" class="error mb-3">{{ submitError }}</p>

    <div v-if="result" class="result-area">
      <!-- 统计卡片 -->
      <div class="stats flex gap-3 mb-3">
        <AppCard class="flex-1">
          <template #content>
            <div class="text-center">
              <div class="text-2xl font-bold text-primary">{{ result.valid.length }}</div>
              <div class="text-sm text-color-secondary">{{ t('download.manual_import.valid') }}</div>
            </div>
          </template>
        </AppCard>
        <AppCard class="flex-1">
          <template #content>
            <div class="text-center">
              <div class="text-2xl font-bold" :class="result.invalid.length ? 'text-red-500' : 'text-color'">
                {{ result.invalid.length }}
              </div>
              <div class="text-sm text-color-secondary">{{ t('download.manual_import.invalid') }}</div>
            </div>
          </template>
        </AppCard>
        <AppCard class="flex-1">
          <template #content>
            <div class="text-center">
              <div class="text-2xl font-bold text-orange-500">{{ result.duplicates.length }}</div>
              <div class="text-sm text-color-secondary">{{ t('download.manual_import.duplicate') }}</div>
            </div>
          </template>
        </AppCard>
      </div>

      <!-- 无效条目 -->
      <div v-if="result.invalid.length" class="mb-3">
        <AppButton
          :label="showInvalid ? t('download.manual_import.hide_invalid') : t('download.manual_import.show_invalid', { n: result.invalid.length })"
          icon="pi pi-exclamation-triangle"
          @click="showInvalid = !showInvalid"
          size="s"
          type="ghost"
        />
        <AppCard v-if="showInvalid" class="mt-2">
          <template #content>
            <ul class="invalid-list pl-3">
              <li v-for="item in result.invalid" :key="item" class="text-sm">{{ item }}</li>
            </ul>
          </template>
        </AppCard>
      </div>

      <!-- 下载结果 -->
      <AppCard v-if="result.results.length">
        <template #title>{{ t('download.manual_import.result_title') }}</template>
        <template #content>
          <AppTable :value="result.results" stripedRows size="small">
            <Column field="standard_number" :header="t('download.manual_import.col_standard_number')" style="min-width:12rem" />
            <Column field="standard_name" :header="t('download.manual_import.col_standard_name')" style="min-width:14rem">
              <template #body="{ data }">
                {{ data.standard_name || '-' }}
              </template>
            </Column>
            <Column field="status" :header="t('download.manual_import.col_status')" style="width:8rem">
              <template #body="{ data }">
                <Tag :value="data.status" :severity="statusSeverity(data.status)" />
              </template>
            </Column>
            <Column field="saved_path" :header="t('download.manual_import.col_saved_path')" style="min-width:14rem">
              <template #body="{ data }">
                <span class="text-sm">{{ data.saved_path || '-' }}</span>
              </template>
            </Column>
            <Column field="error" :header="t('download.manual_import.col_error')" style="min-width:10rem">
              <template #body="{ data }">
                <span class="text-sm text-red-500">{{ data.error || '-' }}</span>
              </template>
            </Column>
          </AppTable>
        </template>
      </AppCard>
    </div>
  </div>
</template>

<style scoped>
.download-import {
  max-width: 1000px;
  /* TODO: [Design Debt] A-52 — 0 auto 无精确令牌，暂不替换，待定令牌后统一处理 */
  margin: 0 auto;
  padding: 1rem;
}
.input-area {
  display: flex;
  flex-direction: column;
}
.file-upload {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem;
}
.stats {
  display: flex;
  gap: 1rem;
}
.actions {
  display: flex;
  align-items: center;
}
.invalid-list {
  max-height: 200px;
  overflow-y: auto;
}

@media (max-width: 768px) {
  .stats {
    flex-direction: column;
  }
}
</style>
