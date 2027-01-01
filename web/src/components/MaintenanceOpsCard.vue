<script setup lang="ts">
/**
 * MaintenanceOpsCard — 运行与维护页「维护操作」面板（管理端只读 + 干跑 + 二次确认执行）。
 *
 * 安全语义（与后端 `pilotstd/monitor/maintenance_ops.py` 对齐）：
 * - 前端只是**触发器**，真正的护栏在后端：admin + CSRF + 一次性 `plan_token`
 *   （绑定计划哈希 + 600s TTL）+ 单飞锁 + apply 前自动备份 + 审计 + 任务执行历史；
 * - 交互按「先干跑、再确认」两步：干跑结果展示 `plan_hash`（截断）与
 *   「N 项 / M 行变更」计数，用户确认后才把 `plan_token` 回传 apply；
 * - 计划为空时不渲染「确认执行」按钮（后端也会以 `already_clean` 幂等返回）。
 *
 * 文案全部走 i18n（G-040）；组件不写死中文。
 */
import { ref, computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useAppStore } from '@/stores/app'
import { getApiErrorMessage } from '@/api/http'
import {
  applyMaintenanceOp,
  dryRunMaintenanceOp,
  listMaintenanceOps,
  type MaintenanceApplyResponse,
  type MaintenanceDryRunResponse,
  type MaintenanceOpItem,
} from '@/api/maintenance'
import AppButton from '@/components/ui/AppButton.vue'
import AppCard from '@/components/ui/AppCard.vue'
import AppLoading from '@/components/ui/AppLoading.vue'

defineOptions({ name: 'MaintenanceOpsCard' })

const { t, te } = useI18n()
const store = useAppStore()

// 与 BackupView 同口径：非 admin 不请求、不渲染操作列表（后端必然 403）
const isAdmin = computed(() => store.role === 'admin')

const ops = ref<MaintenanceOpItem[]>([])
const loading = ref(false)
const loadFailed = ref(false)
// 当前展开/干跑的操作 id（一次只处理一个，避免用户交叉确认错令牌）
const activeOpId = ref('')
const busy = ref(false)
const plan = ref<MaintenanceDryRunResponse | null>(null)
const result = ref<MaintenanceApplyResponse | null>(null)
const errorText = ref('')

const shortHash = computed(() => (plan.value ? `${plan.value.plan_hash.slice(0, 16)}…` : ''))

function opTitle(opId: string): string {
  const key = `maintenance.ops.${opId}.title`
  return te(key) ? t(key) : opId
}

function opDesc(opId: string): string {
  const key = `maintenance.ops.${opId}.desc`
  return te(key) ? t(key) : ''
}

function riskLabel(level: string): string {
  const key = `maintenance.risk_${level}`
  return te(key) ? t(key) : level
}

/** 后端错误体：`{detail: {code, message_key, detail}}` → 三语文案优先，其次通用兜底。 */
function errorMessage(err: unknown): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (detail && typeof detail === 'object') {
    const code = (detail as { code?: unknown }).code
    if (typeof code === 'string' && te(`maintenance.error.${code}`)) {
      return t(`maintenance.error.${code}`)
    }
  }
  return getApiErrorMessage(err)
}

async function loadOps() {
  if (!isAdmin.value) return
  loading.value = true
  loadFailed.value = false
  try {
    const resp = await listMaintenanceOps()
    ops.value = resp.data.ops || []
  } catch {
    loadFailed.value = true
  } finally {
    loading.value = false
  }
}

async function runDryRun(op: MaintenanceOpItem) {
  activeOpId.value = op.op_id
  busy.value = true
  plan.value = null
  result.value = null
  errorText.value = ''
  try {
    const resp = await dryRunMaintenanceOp(op.op_id)
    plan.value = resp.data
  } catch (err) {
    errorText.value = errorMessage(err)
  } finally {
    busy.value = false
  }
}

async function runApply() {
  if (!plan.value) return
  busy.value = true
  errorText.value = ''
  result.value = null
  try {
    const resp = await applyMaintenanceOp(plan.value.op_id, plan.value.plan_token)
    result.value = resp.data
    // 令牌一次性：执行后计划作废，必须重新干跑
    plan.value = null
  } catch (err) {
    errorText.value = errorMessage(err)
  } finally {
    busy.value = false
  }
}

onMounted(loadOps)
</script>

<template>
  <AppCard class="maintenance-card" data-test="maintenance-card">
    <template #title>{{ t('maintenance.title') }}</template>
    <template #subtitle>{{ t('maintenance.subtitle') }}</template>
    <template #content>
      <p v-if="!isAdmin" class="maint-hint" data-test="maint-admin-only">{{ t('maintenance.admin_only') }}</p>
      <template v-else>
        <AppLoading v-if="loading" size="s" :label="t('maintenance.loading')" />
        <p v-else-if="loadFailed" class="maint-error" data-test="maint-load-failed">
          {{ t('maintenance.load_failed') }}
        </p>
        <p v-else-if="ops.length === 0" class="maint-hint">{{ t('maintenance.empty') }}</p>
        <div v-for="op in ops" :key="op.op_id" class="maint-op" data-test="maint-op">
          <div class="maint-op__head">
            <div>
              <span class="maint-op__title">{{ opTitle(op.op_id) }}</span>
              <span class="maint-op__meta">
                {{ t('maintenance.risk') }}: {{ riskLabel(op.risk_level) }} ·
                {{ op.backup_required ? t('maintenance.backup_required') : t('maintenance.backup_not_required') }}
              </span>
              <div v-if="opDesc(op.op_id)" class="maint-op__desc">{{ opDesc(op.op_id) }}</div>
            </div>
            <AppButton
              v-if="op.dry_run_supported"
              size="s"
              type="secondary"
              :label="t('maintenance.dry_run')"
              :loading="busy && activeOpId === op.op_id"
              :disabled="busy"
              data-test="maint-dry-run"
              @click="runDryRun(op)"
            />
          </div>

          <div v-if="plan && plan.op_id === op.op_id" class="maint-plan" data-test="maint-plan">
            <p class="maint-plan__summary" data-test="maint-plan-summary">
              {{
                t('maintenance.plan_summary', {
                  items: plan.counts.planned_items,
                  updates: plan.counts.planned_updates,
                  unresolved: plan.counts.unresolved,
                })
              }}
            </p>
            <div class="maint-plan__hash" data-test="maint-plan-hash">
              {{ t('maintenance.plan_hash') }}: <code>{{ shortHash }}</code>
            </div>
            <div class="maint-plan__expires">
              {{ t('maintenance.plan_expires', { seconds: plan.expires_in_seconds }) }}
            </div>
            <p v-if="plan.counts.planned_updates === 0" class="maint-hint" data-test="maint-clean">
              {{ t('maintenance.already_clean') }}
            </p>
            <AppButton
              v-else
              size="s"
              type="danger"
              :label="t('maintenance.confirm_apply')"
              :loading="busy && activeOpId === op.op_id && !result"
              :disabled="busy"
              data-test="maint-confirm-apply"
              @click="runApply"
            />
          </div>

          <p v-if="result && result.op_id === op.op_id" class="maint-result" data-test="maint-result">
            {{
              result.already_clean
                ? t('maintenance.apply_noop')
                : t('maintenance.apply_done', { rows: result.applied_rows, backup: result.backup_file })
            }}
          </p>
          <p v-if="errorText" class="maint-error" data-test="maint-error">{{ errorText }}</p>
        </div>
      </template>
    </template>
  </AppCard>
</template>

<style scoped>
.maintenance-card {
  margin-top: var(--space-12);
}
.maint-op {
  padding: var(--space-12) 0;
  border-bottom: 1px solid var(--border);
}
.maint-op__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-12);
}
.maint-op__title {
  font-size: var(--font-size-14);
  font-weight: var(--font-weight-semibold);
  color: var(--text-heading);
}
.maint-op__meta {
  margin-left: var(--space-8);
  font-size: var(--font-size-12);
  color: var(--text-secondary);
}
.maint-op__desc {
  margin-top: var(--space-4);
  font-size: var(--font-size-12);
  color: var(--text-secondary);
}
.maint-plan {
  margin-top: var(--space-8);
  padding: var(--space-8) var(--space-12);
  border: 1px solid var(--border);
  border-radius: var(--ds-radius-sm);
  font-size: var(--font-size-12);
}
.maint-plan__summary {
  margin: 0 0 var(--space-4);
  color: var(--text-heading);
}
.maint-plan__hash,
.maint-plan__expires {
  color: var(--text-secondary);
}
.maint-hint {
  font-size: var(--font-size-12);
  color: var(--text-secondary);
}
.maint-result {
  margin-top: var(--space-8);
  font-size: var(--font-size-12);
  color: var(--success);
}
.maint-error {
  margin-top: var(--space-8);
  font-size: var(--font-size-12);
  color: var(--danger);
}
</style>
