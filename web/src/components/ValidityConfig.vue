<script setup lang="ts">
defineOptions({ name: 'ValidityConfig' })
// ValidityConfig.vue — 时效性检查配置组件（从 ValidityConfigView 提取）
import { ref, onMounted, computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Tag from 'primevue/tag'
import Column from 'primevue/column'
import Message from 'primevue/message'
import { getValidityConfig, putValidityConfig, runValidityCheck, getValidityHistory, type ValidityConfig, type ValidityHistoryItem } from '@/api/validity'
import { getItem, setItem } from '@/lib/storage'
import AppTable from '@/components/ui/AppTable.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppInput from '@/components/ui/AppInput.vue'
import AppSelect from '@/components/ui/AppSelect.vue'
import AppDatePicker from '@/components/ui/AppDatePicker.vue'

// 兼容旧后端：可能返回 update_interval（天）代替 total_weeks
interface LegacyValidityResponse extends Partial<ValidityConfig> {
  update_interval?: number
}

const { t } = useI18n()

/** 提取 axios 错误消息 */
function getErrorMessage(e: unknown, fallback: string): string {
  const err = e as { response?: { data?: { error?: string; details?: string[] } }; message?: string }
  return err.response?.data?.error
    || (err.response?.data?.details?.join('; '))
    || err.message
    || fallback
}

const config = ref<ValidityConfig>({
  first_weekday: 1, execute_time: '03:00',
  total_weeks: 4, frequency_weeks: 1,
  batch_size: 50, batch_interval: 5, check_ratio: 25,
})

// ====== 周几选项：number (1-7) → i18n 标签 ======
// 复用既有 date.weekday.* 词表（zh: 周一 / zh-TW: 週一 / en: Mon），避免再造一套词
const WEEKDAY_KEYS = [
  'date.weekday.short.mon', 'date.weekday.short.tue', 'date.weekday.short.wed',
  'date.weekday.short.thu', 'date.weekday.short.fri', 'date.weekday.short.sat',
  'date.weekday.short.sun',
] as const

/** 「周一」/「Mon」：前缀（zh 为「周」、en 为空）+ 简称 */
function weekdayLabel(idx: number): string {
  return `${t('date.weekday.prefix')}${t(WEEKDAY_KEYS[idx])}`
}

const weekdayOptions = computed(() => WEEKDAY_KEYS.map((_, i) => ({ label: weekdayLabel(i), value: i + 1 })))

// ====== 时间桥接：DatePicker(Date) ↔ 后端 string('HH:mm') ======
function parseTimeToDate(v: string | undefined): Date {
  const [h, m] = (v || '03:00').split(':').map(Number)
  const d = new Date()
  d.setHours(Number.isFinite(h) ? h : 3, Number.isFinite(m) ? m : 0, 0, 0)
  return d
}

function formatDateToTime(d: Date | null): string {
  if (!d) return '03:00'  // 清空（null）回退 03:00，与后端默认 execute_time 一致，写回的仍是合法 HH:MM
  const h = String(d.getHours()).padStart(2, '0')
  const m = String(d.getMinutes()).padStart(2, '0')
  return `${h}:${m}`
}

const executeTimeDate = computed<Date | null>({
  get: () => parseTimeToDate(config.value.execute_time),
  set: (d: Date | null) => {
    config.value.execute_time = formatDateToTime(d)
  },
})

const loading = ref(false)
const saving = ref(false)
const running = ref(false)
const saved = ref(false)
const runResult = ref('')
const errMsg = ref('')

// ✅ #43: 计算执行次数
const executionCount = computed(() => {
  const { total_weeks, frequency_weeks } = config.value
  if (!total_weeks || !frequency_weeks || frequency_weeks < 1) return 0
  return total_weeks / frequency_weeks
})

// ✅ #43: 计算每次覆盖比例（F / T × 100，联动后 F 可能 ≠ 1，不能再用 100/T 假设）
const checkRatioDisplay = computed(() => {
  const total = config.value.total_weeks
  const freq = config.value.frequency_weeks
  if (!total || total < 4 || !freq || freq < 1) return 0
  return ((freq / total) * 100).toFixed(1)
})

// 首次执行时间（展示用）
const firstExecutionTime = computed(() => {
  const idx = Math.max(0, Math.min((config.value.first_weekday ?? 1) - 1, 6))
  return `${weekdayLabel(idx)} ${config.value.execute_time}`
})

// ✅ #43: 校验是否可保存
const isValid = computed(() => {
  const { total_weeks, frequency_weeks } = config.value
  // 总周期低于 4 周或为空直接判不可保存，后端 /api/validity/config 同样拒绝 total_weeks 4–52。
  // 前端提前禁用保存按钮，避免提交后吃 422；下限取 4 的业务依据文档只写“必须≥4”，具体原因待作者确认。
  if (!total_weeks || total_weeks < 4) return false
  // 检查频率至少 1 周一次且不能超过总周期（后端同样校验）：低于 1 或为空时 executionCount 退化为 0/非法值。
  // 大于总周期也排不出合法调度；前端先让保存按钮保持禁用，避免提交必被拒的配置。
  if (!frequency_weeks || frequency_weeks < 1) return false
  if (frequency_weeks > total_weeks) return false
  // 一个总周期内的执行次数（total_weeks ÷ frequency_weeks）低于 4 就直接不可保存，前后端双重拒绝：前端提前禁用保存按钮。
  // 至少执行 4 次的业务依据文档只写“必须≥4”，具体原因待作者确认。
  if (executionCount.value < 4) return false
  return true
})

// 防循环标志：代码赋值触发组件 @update:modelValue 链路时防止双向联动死循环
let isUpdating = false

/**
 * number 输入的统一写回：AppInput type="number" 的 update:modelValue 回传
 * `number`（清空时回传 `null`），这里先落到 config 再跑联动 —— 与替换前
 * `v-model` 的时序等价（v-model 先赋值，`@update:modelValue` 后触发 handler）。
 *
 * 入参放宽到 `string | number | null`：AppInput 的 update:modelValue 是
 * 「string（文本分叉）/ number|null（数字分叉）」的重载联合，Vue 的类型推导会取并集。
 * 数字分叉实际只会给 number|null，故这里按 typeof 收窄（字符串一律视为清空）。
 *
 * null 按原「方案 A」语义保留：写回后由各 handler 的 Number.isFinite 防御跳过，
 * isValid 也因 `!total_weeks` 判为无效（不会把 null 变成 0 或 NaN）。
 * 类型断言是因为 ValidityConfig 接口把字段声明为 number，而运行期允许 null（清空态）。
 */
function writeNumber(
  key: 'total_weeks' | 'frequency_weeks' | 'check_ratio' | 'batch_size' | 'batch_interval',
  value: string | number | null,
) {
  config.value[key] = (typeof value === 'number' ? value : null) as number
}

/** 总周期变化：写回 T → 重算 P */
function onTotalWeeksInput(value: string | number | null) {
  writeNumber('total_weeks', value)
  onTotalOrFreqChange()
}

/** 执行频率变化：写回 F → 重算 P */
function onFrequencyWeeksInput(value: string | number | null) {
  writeNumber('frequency_weeks', value)
  onTotalOrFreqChange()
}

/** 检查比例变化：写回 P → 反推 F 并回写 P */
function onCheckRatioInput(value: string | number | null) {
  writeNumber('check_ratio', value)
  onCheckRatioChange()
}

/**
 * 正向联动：T 或 F 变化 → 重算 P
 * 边界保护：F 截断到 [1, T]；T 由组件 blur 时 clamp 到 [4, 52]
 * Null 防御（方案 A）：PrimeVue allowEmpty=true，清空输入后 modelValue 为 null，
 * 入口直接跳过，避免 NaN 污染。不用 allow-empty=false 是因为其清空回退值为 0，
 * 0 进入 F/T 会产生 Infinity，比 null 更危险；且组件 blur clamp 已保证合法范围。
 */
function onTotalOrFreqChange() {
  if (isUpdating) return
  isUpdating = true
  try {
    const T = config.value.total_weeks
    let F = config.value.frequency_weeks
    if (T == null || F == null || !Number.isFinite(T) || !Number.isFinite(F)) return

    // 边界保护：F 不能大于 T，不能小于 1
    if (F > T) F = T
    if (F < 1) F = 1
    config.value.frequency_weeks = F

    // 重算 P（Math.round(x*10000)/100 规避 IEEE 754 浮点精度边缘风险）
    const newRatio = Math.round((F / T) * 10000) / 100
    if (config.value.check_ratio !== newRatio) {
      config.value.check_ratio = newRatio
    }
  } finally {
    isUpdating = false
  }
}

/**
 * 反向联动：P 变化 → 反推 F（标准四舍五入，.5 向上取整）→ 用最终 F 回写 P
 */
function onCheckRatioChange() {
  if (isUpdating) return
  isUpdating = true
  try {
    const T = config.value.total_weeks
    const P = config.value.check_ratio
    if (T == null || P == null || !Number.isFinite(T) || !Number.isFinite(P)) return

    // 反推 F（标准四舍五入，.5 向上取整）
    let newF = Math.round((P / 100) * T)

    // 边界保护：F 必须在 [1, T] 区间内
    if (newF < 1) newF = 1
    if (newF > T) newF = T

    config.value.frequency_weeks = newF

    // 用最终的 F 回写 P（保证 F 为整数时 P 严格对应）
    const finalRatio = Math.round((newF / T) * 10000) / 100
    if (config.value.check_ratio !== finalRatio) {
      config.value.check_ratio = finalRatio
    }
  } finally {
    isUpdating = false
  }
}

async function loadConfig() {
  loading.value = true; errMsg.value = ''
  try {
    const raw = await getValidityConfig('/settings')
    config.value = { ...config.value, ...raw }
    // 兼容旧后端：可能只返回 update_interval（天），无 total_weeks
    const legacy = raw as LegacyValidityResponse
    if (!config.value.total_weeks && legacy.update_interval) {
      config.value.total_weeks = Math.max(4, Math.round(legacy.update_interval / 7))
    }
  }
  catch (e: unknown) { errMsg.value = getErrorMessage(e, t('settings.validity.load_failed')) }
  finally { loading.value = false }
}

async function doSave() {
  saving.value = true; saved.value = false; errMsg.value = ''
  try {
    await putValidityConfig(config.value)
    saved.value = true
    setTimeout(() => saved.value = false, 2000)
  } catch (e: unknown) {
    errMsg.value = getErrorMessage(e, t('common.save_failed'))
  }
  finally { saving.value = false }
}

defineExpose({ doSave })

async function doRun() {
  running.value = true; runResult.value = ''
  try {
    const r = await runValidityCheck()
    runResult.value = t('settings.validity.run_done', { checked: r.checked, changed: r.changed })
    loadHistory()
  } catch (e: unknown) {
    runResult.value = t('settings.validity.run_failed', { msg: getErrorMessage(e, t('settings.validity.unknown_error')) })
  }
  finally { running.value = false; setTimeout(() => runResult.value = '', 6000) }
}

// ── 执行记录（扩展版） ──
const history = ref<ValidityHistoryItem[]>([])
const histTotal = ref(0)
const histPage = ref(Number(getItem('validity_hist_page')) || 1)
const histPageSize = 20
const filterStatus = ref<string | null>(null)
const filterStart = ref('')
const filterEnd = ref('')

function loadValidityFilters() {
  try {
    const raw = getItem('validity_filters')
    if (!raw) return
    const f = JSON.parse(raw)
    filterStatus.value = f.st ?? null
    filterStart.value = f.sd ?? ''
    filterEnd.value = f.ed ?? ''
  } catch { /* ignore */ }
}

function saveValidityFilters() {
  setItem('validity_filters', JSON.stringify({
    st: filterStatus.value, sd: filterStart.value, ed: filterEnd.value,
  }))
}

watch([filterStatus, filterStart, filterEnd], saveValidityFilters, { deep: true })
watch(histPage, (v) => setItem('validity_hist_page', String(v)))
const detailItem = ref<ValidityHistoryItem | null>(null)
const detailVisible = ref(false)

const statusOptions = computed(() => [
  { label: t('settings.validity.filter_all'), value: null },
  { label: t('settings.validity.filter_success'), value: 'success' },
  { label: t('settings.validity.filter_failed'), value: 'failed' },
])

async function loadHistory() {
  try {
    const r = await getValidityHistory({ page: histPage.value, page_size: histPageSize }, '/settings')
    history.value = r.items
    histTotal.value = r.total
  } catch { /* 非关键 */ }
}

function onSearch() { histPage.value = 1; loadHistory() }
function onReset() { filterStatus.value = null; filterStart.value = ''; filterEnd.value = ''; histPage.value = 1; loadHistory() }
function showDetail(item: ValidityHistoryItem) { detailItem.value = item; detailVisible.value = true }

const totalPages = computed(() => Math.max(1, Math.ceil(histTotal.value / histPageSize)))
const pages = computed(() => {
  const tp = totalPages.value; const p = histPage.value
  const r: number[] = []
  let s = Math.max(1, p - 2); let e = Math.min(tp, p + 2)
  if (e - s < 4) { if (s === 1) e = Math.min(tp, s + 4); else s = Math.max(1, e - 4) }
  for (let i = s; i <= e; i++) r.push(i)
  return r
})

onMounted(() => { loadValidityFilters(); loadConfig(); loadHistory() })
</script>

<template>
  <div>
    <Message v-if="errMsg" severity="error" :closable="false">{{ errMsg }}</Message>
    <Message v-if="saved" severity="success" :closable="false">{{ t('settings.saved') }}</Message>
    <Message v-if="runResult" severity="info" :closable="false">{{ runResult }}</Message>

    <!-- 检查策略 -->
    <div class="section-title">{{ t('settings.validity.policy_title') }}</div>
    <div class="form-grid">
      <!-- 首次执行周几 -->
      <div class="field">
        <label>{{ t('settings.validity.first_weekday') }}</label>
        <AppSelect v-model="config.first_weekday" :options="weekdayOptions" optionLabel="label" optionValue="value" class="field-control" />
      </div>
      <!-- 首次执行时间 -->
      <div class="field">
        <label>{{ t('settings.validity.first_time') }}</label>
        <!-- 时间选择：timeOnly + hourFormat="24" 必须保留（只选时分、24 小时制，不出现 AM/PM 与日期面板） -->
        <AppDatePicker v-model="executeTimeDate" timeOnly hourFormat="24" class="field-control" />
      </div>
      <!-- ✅ #43: 总周期（联动源：T 变化 → 重算 P） -->
      <div class="field">
        <label>{{ t('settings.validity.total_weeks') }}</label>
        <AppInput
          type="number"
          :model-value="config.total_weeks"
          :min="4"
          :max="52"
          :step="1"
          show-buttons
          @update:model-value="onTotalWeeksInput"
        />
        <small class="field-hint">{{ t('settings.validity.total_weeks_hint') }}</small>
      </div>
      <!-- ✅ #43: 执行频率（联动源：F 变化 → 重算 P） -->
      <div class="field">
        <label>{{ t('settings.validity.interval_weeks') }}</label>
        <AppInput
          type="number"
          :model-value="config.frequency_weeks"
          :min="1"
          :max="config.total_weeks"
          :step="1"
          show-buttons
          @update:model-value="onFrequencyWeeksInput"
        />
        <small class="field-hint">{{ t('settings.validity.interval_weeks_hint') }}</small>
      </div>
      <div class="field">
        <label>{{ t('settings.validity.batch_size') }}</label>
        <AppInput
          type="number"
          :model-value="config.batch_size"
          :min="1"
          show-buttons
          @update:model-value="(v) => writeNumber('batch_size', v)"
        />
      </div>
      <div class="field">
        <label>{{ t('settings.validity.batch_interval') }}</label>
        <AppInput
          type="number"
          :model-value="config.batch_interval"
          :min="1"
          show-buttons
          @update:model-value="(v) => writeNumber('batch_interval', v)"
        />
      </div>
      <!-- ✅ #43: 检查比例（联动源：P 变化 → 反推 F 并回写 P） -->
      <div class="field">
        <label>{{ t('settings.validity.ratio') }}</label>
        <AppInput
          type="number"
          :model-value="config.check_ratio"
          :min="0.01"
          :max="100"
          :step="0.1"
          :min-fraction-digits="2"
          :max-fraction-digits="2"
          show-buttons
          @update:model-value="onCheckRatioInput"
        />
        <small class="field-hint">{{ t('settings.validity.ratio_hint') }}</small>
      </div>
    </div>

    <!-- ✅ #43: 自动计算结果 -->
    <div class="computed-info">
      <div class="info-item">
        <span class="info-label">{{ t('settings.validity.exec_count') }}</span>
        <span class="info-value" :class="{ 'info-error': executionCount < 4 }">
          {{ t('settings.validity.times', { n: executionCount.toFixed(1) }) }}
          <span v-if="executionCount < 4" class="error-msg">{{ t('settings.validity.exec_count_warn') }}</span>
        </span>
      </div>
      <div class="info-item">
        <span class="info-label">{{ t('settings.validity.coverage') }}</span>
        <span class="info-value">{{ t('settings.validity.coverage_value', { v: checkRatioDisplay }) }}</span>
      </div>
      <div class="info-item">
        <span class="info-label">{{ t('settings.validity.first_run_at') }}</span>
        <span class="info-value">{{ firstExecutionTime }}</span>
      </div>
    </div>

    <div class="actions-row">
<AppButton
        :label="t('settings.save_config')"
        icon="pi pi-save"
        :loading="saving"
        :disabled="!isValid"
        @click="doSave"
        size="m"
        type="secondary"
      />
<AppButton
        icon="pi pi-play"
        :label="t('settings.validity.run_now')"
        :loading="running"
        @click="doRun"
        size="m"
        type="secondary"
      />
    </div>

    <!-- 执行记录 -->
    <div class="section-title" style="margin-top:var(--space-24)">{{ t('settings.validity.history_title') }}</div>
    <div class="filter-row">
      <div class="filter-item">
        <label>{{ t('settings.validity.hist_status') }}</label>
        <AppSelect v-model="filterStatus" :options="statusOptions" optionLabel="label" optionValue="value" />
      </div>
      <div class="filter-item">
        <label>{{ t('settings.validity.hist_start') }}</label>
        <AppInput v-model="filterStart" type="date" size="s" />
      </div>
      <div class="filter-item">
        <label>{{ t('settings.validity.hist_end') }}</label>
        <AppInput v-model="filterEnd" type="date" size="s" />
      </div>
      <div class="filter-actions">
<AppButton
          :label="t('settings.validity.filter')"
          icon="pi pi-search"
          @click="onSearch"
          size="s"
          type="primary"
        />
<AppButton
          :label="t('settings.validity.reset')"
          icon="pi pi-refresh"
          @click="onReset"
          size="s"
          type="secondary"
        />
      </div>
    </div>

    <div class="table-meta">
      <span>{{ t('settings.validity.total_records', { n: histTotal }) }}</span>
      <span v-if="histTotal > 0">{{ t('settings.validity.page', { page: histPage, pages: totalPages }) }}</span>
    </div>

    <AppTable v-if="history.length" :value="history" dataKey="check_date" size="small">
      <Column :header="t('settings.validity.col_run_at')" field="check_date" />
      <Column :header="t('settings.validity.col_checked')" field="checked_count" />
      <Column :header="t('settings.validity.col_changed')">
        <template #body="{ data }">{{ t('settings.validity.count_unit', { n: data.changed_count }) }}</template>
      </Column>
      <Column :header="t('settings.validity.col_result')">
        <template #body="{ data }">
          <Tag :severity="data.status === 'success' ? 'success' : 'danger'" :value="data.status === 'success' ? t('settings.validity.done') : t('settings.validity.failed')" />
        </template>
      </Column>
      <Column :header="t('settings.validity.col_action')">
        <template #body="{ data }">
          <AppButton
            :label="t('settings.validity.detail')"
            @click="showDetail(data)"
            size="s"
            type="ghost"
          />
        </template>
      </Column>
    </AppTable>
    <p v-else class="empty">{{ t('settings.validity.history_empty') }}</p>

    <div v-if="totalPages > 1" class="pagination">
      <AppButton
        icon="pi pi-angle-left"
        :disabled="histPage <= 1"
        @click="histPage--; loadHistory()"
        size="s"
        type="ghost"
      />
      <AppButton
        v-for="p in pages"
        :key="p"
        :label="String(p)"
        @click="histPage = p; loadHistory()"
        size="s"
        :type="p === histPage ? 'primary' : 'secondary'"
      />
      <AppButton
        icon="pi pi-angle-right"
        :disabled="histPage >= totalPages"
        @click="histPage++; loadHistory()"
        size="s"
        type="ghost"
      />
    </div>

    <AppDialog v-model:visible="detailVisible" :header="t('settings.validity.detail_title')" :style="{width:'400px'}" modal>
      <div v-if="detailItem" class="detail">
        <div class="detail-row"><span>{{ t('settings.validity.col_date') }}</span><span>{{ detailItem.check_date }}</span></div>
        <div class="detail-row"><span>{{ t('settings.validity.col_checked') }}</span><span>{{ detailItem.checked_count }}</span></div>
        <div class="detail-row"><span>{{ t('settings.validity.col_changed') }}</span><span>{{ t('settings.validity.count_unit', { n: detailItem.changed_count }) }}</span></div>
        <div class="detail-row"><span>{{ t('settings.validity.col_result') }}</span><Tag severity="success" :value="t('settings.validity.done')" /></div>
      </div>
    </AppDialog>
  </div>
</template>

<style scoped>
.section-title { font-weight: var(--font-weight-semibold); color: var(--text-heading); font-size: var(--font-size-14); margin-bottom: var(--space-12); padding-bottom: var(--space-8); border-bottom: 1px solid var(--border); }
.form-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: var(--space-16) var(--space-20); margin-bottom: var(--space-14); align-items: start; }
.field { display: flex; flex-direction: column; gap: var(--space-6); }
.field label { font-size: var(--font-size-12); font-weight: var(--font-weight-medium); color: var(--text-secondary); }
/* TODO: [Design Debt] A-52 — 36px 无精确令牌，暂不替换，待定令牌后统一处理 */
.field-control { width: 100%; height: 36px; }
/* TODO: [Design Debt] A-52 — 36px 无精确令牌，暂不替换，待定令牌后统一处理 */
.form-grid :deep(.p-inputnumber) { height: 36px; }
.field-hint { font-size: var(--font-size-11); color: var(--text-dim); margin-top: var(--space-2); }

/* ✅ #43: 自动计算结果区 */
.computed-info {
  display: flex; gap: var(--space-24); padding: var(--space-12) var(--space-16);
  background: var(--surface-raised); border-radius: var(--radius-sm);
  margin-bottom: var(--space-14); flex-wrap: wrap;
}
.info-item { display: flex; align-items: center; gap: var(--space-4); font-size: var(--font-size-13); }
.info-label { color: var(--text-secondary); }
.info-value { font-weight: var(--font-weight-semibold); color: var(--text-bright); }
.info-error { color: var(--danger); }
.error-msg { font-size: var(--font-size-12); font-weight: var(--font-weight-regular); }

.actions-row { display: flex; gap: var(--space-10); margin-bottom: var(--space-8); }
.filter-row { display: flex; flex-wrap: wrap; gap: var(--space-10); align-items: flex-end; margin-bottom: var(--space-12); }
.filter-item { display: flex; flex-direction: column; gap: var(--space-4); min-width: 120px; }
.filter-item label { font-size: var(--font-size-11); font-weight: var(--font-weight-medium); color: var(--text-secondary); }
.filter-actions { display: flex; gap: var(--space-8); align-items: flex-end; }
.table-meta { display: flex; justify-content: space-between; font-size: var(--font-size-12); color: var(--text-secondary); margin-bottom: var(--space-8); }
.empty { padding: var(--space-32) 0; text-align: center; color: var(--text-secondary); }
.empty { color: var(--text-dim); font-size: var(--font-size-13); padding: var(--space-16) 0; text-align: center; }
.pagination { display: flex; justify-content: center; align-items: center; gap: var(--space-2); margin-top: var(--space-10); }
.detail { display: flex; flex-direction: column; gap: var(--space-10); font-size: var(--font-size-13); }
.detail-row { display: flex; justify-content: space-between; align-items: center; }
.detail-row span:first-child { color: var(--text-dim); }
.time-group { display: flex; align-items: center; gap: 0.25rem; }
.time-input { width: 4.5rem; }
/* TODO: [Design Debt] A-52 — bold 无精确令牌，暂不替换，待定令牌后统一处理 */
.separator { font-weight: bold; padding: 0 0.25rem; }
</style>
