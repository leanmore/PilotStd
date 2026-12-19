<script setup lang="ts">
defineOptions({ name: 'QueryHistory' })
import { ref, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import Tag from 'primevue/tag'
import { getQueryResults } from '@/api'
import { isActiveStatusKey } from '@/utils/stdStatus'
import type { RouteTag } from '@/types/route-tag'
import AppTable from '@/components/ui/AppTable.vue'
import Column from 'primevue/column'
import AppButton from '@/components/ui/AppButton.vue'
import PageContainer from '@/components/ui/PageContainer.vue'
import AppCard from '@/components/ui/AppCard.vue'

const { t } = useI18n()

interface QueryResult {
  standard_number: string
  status: string
  /** 后端 status_key 契约：稳定英文键（active/withdrawn/…），前端只比较它 */
  status_key?: string
  found_name?: string
  source_site?: string
}
const results = ref<QueryResult[]>([])
const loading = ref(false)

const fetchHistory = async (routeTag?: RouteTag) => {
  loading.value = true
  try {
    const resp = await getQueryResults(routeTag ? { routeTag } : undefined)
    results.value = resp.data.results || []
  // 查询历史加载失败只吞掉、不提示；loading 在 finally 复位，results 保留初始空表或上次结果，用户分不清没有记录与请求失败。
  // 进入时自动拉取，页面刷新按钮可手动重试（fetchHistory）；失败仍静默。
  } catch { /* ignore */ } finally { loading.value = false }
}

onMounted(() => fetchHistory('/query-history'))
</script>

<template>
  <PageContainer :max-width="900" :title="t('query_history.title')">
    <AppCard>
      <template #content>
        <div class="header-row">
          <span class="text-sm" v-if="results.length">{{ t('query_history.total', { n: results.length }) }}</span>
          <AppButton
            icon="pi pi-refresh"
            @click="fetchHistory()"
            size="s"
            type="ghost"
          />
        </div>
        <AppTable v-if="results.length" :value="results" size="small">
          <Column field="standard_number" :header="t('standard_table.col_standard_number')" />
          <!-- 只比较后端给的英文键 status_key（#32-C / R14-4c），与界面语言无关 -->
          <Column :header="t('standard_table.col_status')">
            <template #body="{ data }">
              <Tag :value="data.status" :severity="isActiveStatusKey(data.status_key) ? 'success' : 'warn'" />
            </template>
          </Column>
          <Column :header="t('standard_table.col_name')">
            <template #body="{ data }">{{ data.found_name || '-' }}</template>
          </Column>
          <Column :header="t('standard_table.col_source')">
            <template #body="{ data }">{{ data.source_site || '-' }}</template>
          </Column>
        </AppTable>
        <p v-else-if="!loading" class="empty">{{ t('query_history.empty') }}</p>
      </template>
    </AppCard>
  </PageContainer>
</template>

<style scoped>
.header-row { display: flex; justify-content: space-between; align-items: center; margin-bottom: var(--space-12); }
.text-sm { font-size: var(--font-size-13); color: var(--text-secondary); }
.empty { padding: var(--space-32) 0; text-align: center; color: var(--text-secondary); }
</style>
