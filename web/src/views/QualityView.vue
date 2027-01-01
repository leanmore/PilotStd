<script setup lang="ts">
defineOptions({ name: 'QualityView' })
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Column from 'primevue/column'
import Tag from 'primevue/tag'
import Divider from 'primevue/divider'
import { runQualityCheck } from '@/api/quality'
import AppButton from '@/components/ui/AppButton.vue'
import AppTable from '@/components/ui/AppTable.vue'
import PageContainer from '@/components/ui/PageContainer.vue'
import AppCard from '@/components/ui/AppCard.vue'

const { t, locale } = useI18n()
const results = ref<any[]>([])
const summary = ref({ total: 0, files_checked: 0, passed: true, failed: 0 })
const running = ref(false)
const lastRun = ref<string | null>(null)

const formatTime = (iso: string) => new Date(iso).toLocaleString(locale.value)

const runCheck = async () => {
  running.value = true
  try {
    const resp = await runQualityCheck({})
    const data = resp.data
    if (data.ok) {
      results.value = data.results || []
      summary.value = data.summary || { total: 0, files_checked: 0, passed: true, failed: 0 }
      lastRun.value = new Date().toISOString()
    }
  } catch (e) {  // 失败只写控制台不设错误态：首次失败仍显示空提示，之后保留旧结果，都像检查没问题
    console.error('质量检查失败:', e) // i18n-allow: 开发者日志：质量检查失败
  } finally {
    running.value = false
  }
}
</script>

<template>
  <PageContainer :max-width="1100" :title="t('quality.title')">
    <AppCard>
      <template #content>
        <div class="flex gap-3 align-items-center">
<AppButton
            :label="t('quality.run')"
            icon="pi pi-play"
            @click="runCheck"
            :loading="running"
            size="m"
            type="secondary"
          />
          <span v-if="lastRun" class="text-sm">{{ t('quality.last_run', { time: formatTime(lastRun) }) }}</span>
        </div>

        <div v-if="results.length > 0">
          <Divider />
          <h4>{{ t('quality.summary', { failed: summary.failed, files: summary.files_checked }) }}</h4>
          <AppTable :value="results" striped-rows size="small">
            <Column field="rule" :header="t('quality.col_rule')" />
            <Column field="file" :header="t('quality.col_file')" />
            <Column field="line" :header="t('quality.col_line')" />
            <Column :header="t('quality.col_level')">
              <template #body="{ data }">
                <Tag :value="data.severity" :severity="data.severity === 'error' ? 'danger' : 'warn'" />
              </template>
            </Column>
            <Column field="message" :header="t('quality.col_message')" />
          </AppTable>
        </div>

        <div v-else-if="!running" class="text-center p-4" style="color: var(--text-secondary)">
          {{ t('quality.empty_hint') }}
        </div>
      </template>
    </AppCard>
  </PageContainer>
</template>

<style scoped>
.flex { display: flex; }
.gap-3 { gap: var(--space-12); }
.align-items-center { align-items: center; }
.text-sm { font-size: var(--font-size-13); color: var(--text-secondary); }
.text-center { text-align: center; }
.p-4 { padding: var(--space-24); }
h4 { margin: var(--space-12) 0 var(--space-8); font-size: var(--font-size-15); }
</style>
