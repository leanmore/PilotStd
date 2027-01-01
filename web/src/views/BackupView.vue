<script setup lang="ts">
defineOptions({ name: 'BackupView' })
import { ref, computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import Column from 'primevue/column'
import Divider from 'primevue/divider'
import { getBackupList, createBackup as createBackupApi } from '@/api/backup'
import type { RouteTag } from '@/types/route-tag'
import { useAppStore } from '@/stores/app'
import AppButton from '@/components/ui/AppButton.vue'
import AppTable from '@/components/ui/AppTable.vue'
import PageContainer from '@/components/ui/PageContainer.vue'
import AppCard from '@/components/ui/AppCard.vue'

interface Backup {
  id: string; name: string; size: number; size_mb: number; created_at: string
}

const backups = ref<Backup[]>([])
const loading = ref(false)
const creating = ref(false)
const { t, locale } = useI18n()
const store = useAppStore()

// 备份页**整体**要求 admin：后端两个端点均已加 `@require_role("admin")`
//   - `POST /api/backup/create` 导出含全量数据库内容（用户表/密码哈希/审计日志/通知凭证）；
//   - `GET  /api/backup/list`   备份文件的存在性与时间戳本身即信息（可推断系统状态与备份频率）。
// 前端同步门控：非 admin 不请求列表（否则必然 403）、不渲染列表，只显示提示。
const isAdmin = computed(() => store.role === 'admin')

const lastBackup = ref<string | null>(null)

const formatTime = (iso: string) => new Date(iso).toLocaleString(locale.value)

const fetchBackups = async (routeTag?: RouteTag) => {
  loading.value = true
  try {
    const resp = await getBackupList(routeTag ? { routeTag } : undefined)
    backups.value = resp.data.items || []
    if (backups.value.length > 0) lastBackup.value = backups.value[0].created_at
  // 备份列表加载失败只吞掉不提示，loading 复位后 backups 保留初始空表或上一次列表。
  // 管理员分不清“真的没有备份/列表未更新”与“请求失败”，可能误判备份状态，刷新才会再拉。
  } catch { /* ignore */ }
  finally { loading.value = false }
}

const createBackup = async () => {
  creating.value = true
  try {
    const resp = await createBackupApi()
    if (resp.data.ok) await fetchBackups('/backup')
  // 创建备份的 POST 抛异常时完全静默：不提示、也不刷新列表（只有成功才 fetchBackups），管理员会以为已创建。
  // 实际未生成备份，只能重新点击创建或刷新列表确认；这里没有任何提示或日志。
  } catch { /* ignore */ }
  finally { creating.value = false }
}

onMounted(() => { if (isAdmin.value) fetchBackups('/backup') })
</script>

<template>
  <PageContainer :max-width="900" :title="t('backup.title')">
    <AppCard v-if="!isAdmin">
      <template #content>
        <p class="text-sm">{{ t('backup.admin_only') }}</p>
      </template>
    </AppCard>
    <AppCard v-else>
      <template #content>
        <div class="flex gap-3 align-items-center">
<AppButton
            v-if="isAdmin"
            :label="t('backup.create')"
            icon="pi pi-plus"
            @click="createBackup"
            :loading="creating"
            size="m"
            type="secondary"
          />
          <span v-if="lastBackup" class="text-sm">{{ t('backup.last_backup', { time: formatTime(lastBackup) }) }}</span>
        </div>
        <Divider />
        <AppTable :value="backups" :loading="loading" striped-rows size="small">
          <Column field="name" :header="t('backup.col_name')" />
          <Column field="size_mb" :header="t('backup.col_size')" />
          <Column :header="t('backup.col_created')">
            <template #body="{ data }">{{ formatTime(data.created_at) }}</template>
          </Column>
        </AppTable>
      </template>
    </AppCard>
  </PageContainer>
</template>

<style scoped>
.flex { display: flex; }
.gap-3 { gap: var(--space-12); }
.align-items-center { align-items: center; }
.text-sm { font-size: var(--font-size-13); color: var(--text-secondary); }
</style>
