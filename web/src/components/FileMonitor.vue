<script lang="ts">
import { defineComponent, ref, onMounted, onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'
import http from '@/api/http'
import Tag from 'primevue/tag'
import Message from 'primevue/message'
import AppButton from '@/components/ui/AppButton.vue'
import AppInput from '@/components/ui/AppInput.vue'
import AppToggle from '@/components/ui/AppToggle.vue'
import { appToast } from '@/composables/useAppToast'

interface MonitorConfig {
  enabled: boolean
  watch_path: string
  delay_seconds: number
  recursive: boolean
  file_patterns: string[]
  ignore_patterns: string[]
  auto_archive: boolean
}

interface MonitorStatus {
  running: boolean
  enabled: boolean
  watch_path: string
  delay_seconds: number
  last_processed: string
  processed_today: number
  success_today: number
  failed_today: number
}

interface MonitorStats {
  date: string
  processed: number
  success: number
  failed: number
}

export default defineComponent({
  name: 'FileMonitor',
  // Options API 不会自动注册 <script> 里 import 的组件（SFC 自动注册只对 <script setup> 生效），
  // 故 App* 必须显式登记；Tag / Message 走 main.ts 的全局注册，无需在此重复。
  components: { AppButton, AppInput, AppToggle },
  setup() {
    const { t } = useI18n()
    const config = ref<MonitorConfig>({
      enabled: true, watch_path: '/inbox', delay_seconds: 5,
      recursive: true, file_patterns: ['.pdf', '.docx', '.doc'],
      ignore_patterns: ['~$', '.tmp', '.swp'], auto_archive: true,
    })

    const status = ref<MonitorStatus>({
      running: false, enabled: true, watch_path: '/inbox',
      delay_seconds: 5, last_processed: '',
      processed_today: 0, success_today: 0, failed_today: 0,
    })

    const saving = ref(false)
    const saved = ref(false)
    const errMsg = ref('')
    const startLoading = ref(false)
    const stopLoading = ref(false)
    let pollTimer: ReturnType<typeof setInterval> | null = null

    async function loadConfig() {
      try {
        const r = await http.get('/monitor/config', { routeTag: '/settings' })
        config.value = {
          enabled: r.data.enabled, watch_path: r.data.watch_path,
          delay_seconds: r.data.delay_seconds, recursive: r.data.recursive,
          file_patterns: Array.isArray(r.data.file_patterns) ? r.data.file_patterns : [],
          ignore_patterns: Array.isArray(r.data.ignore_patterns) ? r.data.ignore_patterns : [],
          auto_archive: r.data.auto_archive,
        }
      // 监控配置加载失败只吞掉不提示，表单保留初始默认配置（enabled=true、watch_path 等）。
      // 此时保存会把这套默认值整份 PUT 覆盖服务端真实监控配置，先刷新重试加载再改更安全。
      } catch { /* ignore */ }
    }

    async function loadStatus() {
      try {
        const r = await http.get('/monitor/status', { routeTag: '/settings' })
        status.value = r.data
      // 监控状态拉取失败只吞掉不提示：status 保留上一次值（首次即 running=false、计数 0），看起来像监控停了，可能诱导用户重复点启动。
      // 下一次轮询成功会更新为真实状态。
      } catch { /* ignore */ }
    }

    async function loadStats() {
      try {
        const r = await http.get('/monitor/stats', { routeTag: '/settings' })
        const s: MonitorStats = r.data
        status.value.processed_today = s.processed
        status.value.success_today = s.success
        status.value.failed_today = s.failed
      } catch { /* ignore */ }
    }

    async function saveConfig() {
      saving.value = true; saved.value = false
      try {
        await http.put('/monitor/config', {
          ...config.value,
          file_patterns: config.value.file_patterns,
          ignore_patterns: config.value.ignore_patterns,
        })
        saved.value = true
        setTimeout(() => saved.value = false, 2000)
      } catch (e: unknown) { errMsg.value = e instanceof Error ? e.message : String(e) } finally { saving.value = false }
    }

    async function startMonitor() {
      startLoading.value = true
      try { await http.post('/monitor/start'); await loadStatus() }
      catch (e) {
        // NEW-16：用户主动操作失败必须提示，否则界面无变化、用户以为成功
        appToast.error({ key: 'settings.file_monitor.start_failed', detail: String((e as Error)?.message ?? e) })
      } finally { startLoading.value = false }
    }

    async function stopMonitor() {
      stopLoading.value = true
      try { await http.post('/monitor/stop'); await loadStatus() }
      catch (e) {
        appToast.error({ key: 'settings.file_monitor.stop_failed', detail: String((e as Error)?.message ?? e) })
      } finally { stopLoading.value = false }
    }

    onMounted(() => { loadConfig(); loadStatus(); loadStats(); pollTimer = setInterval(() => { loadStatus(); loadStats() }, 5000) })
    onBeforeUnmount(() => { if (pollTimer) clearInterval(pollTimer) })

    return {
      t,
      config,
      status,
      saving,
      saved,
      errMsg,
      startLoading,
      stopLoading,
      saveConfig,
      startMonitor,
      stopMonitor,
    }
  },
})
</script>

<template>
  <div>
    <Message v-if="errMsg" severity="error" :closable="false">{{ errMsg }}</Message>
    <Message v-if="saved" severity="success" :closable="false">{{ t('settings.saved') }}</Message>

    <!-- 状态栏 -->
    <div class="monitor-status-bar">
      <div class="status-item">
        <span class="status-label">{{ t('settings.file_monitor.status') }}</span>
        <Tag :severity="status.running ? 'success' : 'secondary'"
             :value="status.running ? t('settings.file_monitor.running') : t('settings.file_monitor.stopped')" />
      </div>
      <div class="status-item">
        <span class="status-label">{{ t('settings.file_monitor.path') }}</span>
        <code>{{ status.watch_path }}</code>
      </div>
      <div class="status-item">
        <span class="status-label">{{ t('settings.file_monitor.today') }}</span>
        <span>{{ t('settings.file_monitor.today_detail', { n: status.processed_today, ok: status.success_today, fail: status.failed_today }) }}</span>
      </div>
      <div class="status-item" v-if="status.last_processed">
        <span class="status-label">{{ t('settings.file_monitor.last') }}</span>
        <span style="font-size:var(--font-size-11)">{{ status.last_processed.split('|')[1] || '' }}</span>
      </div>
      <div style="display:flex;gap:var(--space-6);flex-wrap:wrap;margin-left:auto">
<AppButton
          :label="t('settings.file_monitor.start')"
          :loading="startLoading"
          @click="startMonitor"
          :disabled="status.running"
          size="s"
          type="primary"
        />
        <AppButton
        :label="t('settings.file_monitor.stop')"
        size="s"
        type="danger"
        :loading="stopLoading"
        :disabled="!status.running"
        @click="stopMonitor"
      />
      </div>
    </div>

    <!-- 配置 -->
    <div class="monitor-config">
      <div class="field">
        <div style="display:flex;align-items:center;gap:var(--space-8)">
          <AppToggle v-model="config.enabled" />
          <label>{{ t('settings.file_monitor.enabled') }}</label>
        </div>
      </div>
      <div class="field-row">
        <div class="field field-path">
          <label>{{ t('settings.file_monitor.path') }}</label>
          <AppInput v-model="config.watch_path" placeholder="/inbox" class="full-width" />
        </div>
        <div class="field field-delay">
          <label>{{ t('settings.file_monitor.delay') }}</label>
          <AppInput v-model="config.delay_seconds" type="number" :min="1" :max="60" class="full-width" />
        </div>
      </div>
      <div class="field-row" style="align-items:center">
        <div style="display:flex;align-items:center;gap:var(--space-8)">
          <AppToggle v-model="config.recursive" />
          <label>{{ t('settings.file_monitor.subdirs') }}</label>
        </div>
        <div style="display:flex;align-items:center;gap:var(--space-8)">
          <AppToggle v-model="config.auto_archive" />
          <label>{{ t('settings.file_monitor.auto_archive') }}</label>
        </div>
      </div>
      <div class="field">
        <label>{{ t('settings.file_monitor.types') }}</label>
        <AppInput :model-value="config.file_patterns.join(',')"
                   @update:model-value="v => config.file_patterns = (v as string).split(',').map(s => s.trim()).filter(Boolean)"
                   placeholder=".pdf,.docx,.doc" />
      </div>
      <div class="field">
        <label>{{ t('settings.file_monitor.ignore') }}</label>
        <AppInput :model-value="config.ignore_patterns.join(',')"
                   @update:model-value="v => config.ignore_patterns = (v as string).split(',').map(s => s.trim()).filter(Boolean)"
                   placeholder="~$,.tmp,.swp" />
      </div>
      <div style="margin-top:var(--space-12)">
<AppButton
          :label="t('settings.save_config')"
          icon="pi pi-check"
          :loading="saving"
          @click="saveConfig"
          size="s"
          type="secondary"
        />
      </div>
    </div>
  </div>
</template>

<style scoped>
.monitor-status-bar { display: flex; flex-wrap: wrap; gap: var(--space-16); align-items: center; padding: var(--space-12) var(--space-16); background: var(--surface-raised); border-radius: var(--radius); border: 1px solid var(--border); margin-bottom: var(--space-16); }
.status-item { display: flex; flex-direction: column; gap: var(--space-4); }
.status-label { font-size: var(--font-size-10); color: var(--text-dim); text-transform: uppercase; letter-spacing: 0.03em; }
.status-item code { font-size: var(--font-size-12); background: var(--surface); padding: var(--space-1) var(--space-6); border-radius: 3px; }
.monitor-config { border: 1px solid var(--border); border-radius: var(--radius); padding: var(--space-18); }
.field { margin-bottom: var(--space-12); }
.field label { display: block; font-size: var(--font-size-12); color: var(--text-secondary); margin-bottom: var(--space-6); }
.field-row { display: flex; gap: var(--space-16); margin-bottom: var(--space-12); align-items: flex-end; }
.field-path { flex: 1; max-width: 400px; }
.field-delay { width: 140px; flex-shrink: 0; }
.full-width { width: 100%; box-sizing: border-box; }
</style>
