<script setup lang="ts">
/**
 * SettingsTabSchema.vue — Schema 驱动的通用设置 Tab 渲染器。
 *
 * 布局由 `SETTINGS_TAB_LAYOUTS` 声明（字段组、条件显示、折叠高级项），字段值/默认值
 * 仍来自后端 settingsSchema 并通过 DynamicSettingField 读写。没有登记布局的 Tab
 * 保持原来的平铺渲染；layout 漏写的字段自动追加为普通字段，避免新增字段消失。
 */
import { computed, inject, reactive, unref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '@/components/ui/AppButton.vue'
import DynamicSettingField from '@/components/DynamicSettingField.vue'
import {
  SETTINGS_TAB_LAYOUTS,
  type SettingsLayoutBlock,
  type SettingsLayoutCondition,
} from '@/config/settingsTabLayouts'

defineOptions({ name: 'SettingsTabSchema' })

const { t } = useI18n()

const props = defineProps<{
  tabKey: string
}>()

type SchemaFieldLike = { key: string; default?: unknown }
type SchemaTabList = SchemaFieldLike[]
type ResolvedBlock = SettingsLayoutBlock & { fields: string[] }

const schemaTabsRaw = inject<Record<string, SchemaTabList>>('settingsSchemaTabs', {})
const schemaMapRaw = inject<Record<string, { default?: unknown }>>('settingsSchema', {})
const cfgRaw = inject<Record<string, unknown>>('settingsConfig', {})
const schemaTabs = computed(() => unref(schemaTabsRaw) as Record<string, SchemaTabList>)
const schemaMap = computed(() => unref(schemaMapRaw) as Record<string, { default?: unknown }>)
const cfg = computed(() => unref(cfgRaw) as Record<string, unknown>)

const LABEL_KEYS: Record<string, string> = {
  storage: 'settings.schema.storage',
  network: 'settings.schema.network',
  query: 'settings.schema.query',
  scan: 'settings.schema.scan',
  ocr: 'settings.schema.ocr',
  llm: 'settings.schema.llm',
}

const fields = computed<SchemaFieldLike[]>(() => schemaTabs.value[props.tabKey] || [])
const headerLabel = computed(() => {
  const key = LABEL_KEYS[props.tabKey]
  return key ? t(key) : props.tabKey
})
const layout = computed(() => SETTINGS_TAB_LAYOUTS[props.tabKey])

const resolvedBlocks = computed<ResolvedBlock[]>(() => {
  const present = new Set(fields.value.map(field => field.key))
  // 未登记布局的 Tab 继续走平铺，避免要求所有 Tab 都补布局配置。
  if (!layout.value) {
    return [{ id: 'default', kind: 'fields', fields: fields.value.map(field => field.key) }]
  }
  const blocks: ResolvedBlock[] = layout.value.blocks
    .map(block => ({
      ...block,
      fields: (block.fields || []).filter(key => present.has(key)),
    }))
    .filter(block => block.kind !== 'fields' || block.fields.length > 0)

  const placed = new Set(layout.value.blocks.flatMap(block => block.fields || []))
  const unplaced = fields.value.map(field => field.key).filter(key => !placed.has(key))
  if (unplaced.length) blocks.push({ id: 'unplaced', kind: 'fields', fields: unplaced })
  return blocks
})
const formBlocks = computed(() => resolvedBlocks.value.filter(block => block.kind !== 'advanced'))
const advancedBlocks = computed(() => resolvedBlocks.value.filter(block => block.kind === 'advanced'))

/** 折叠状态只存视图层；字段值在 settingsConfig，折叠不会清空。 */
const advancedOpen = reactive<Record<string, boolean>>({})
function stateKey(block: SettingsLayoutBlock): string {
  return `${props.tabKey}:${block.id}`
}
function advancedControlId(block: SettingsLayoutBlock): string {
  return `${props.tabKey}-${block.id}-fields`
}
function toggleAdvanced(block: SettingsLayoutBlock): void {
  advancedOpen[stateKey(block)] = !advancedOpen[stateKey(block)]
}

function nestedValue(path: string): unknown {
  let current: unknown = cfg.value
  for (const part of path.split('.')) {
    // 配置缺少父级分组时按未设置处理，让调用方回退 schema 默认值，避免读取抛错。
    if (current == null || typeof current !== 'object') return undefined
    current = (current as Record<string, unknown>)[part]
  }
  return current
}

function fieldValue(key: string): unknown {
  const value = nestedValue(key)
  return value !== undefined ? value : schemaMap.value[key]?.default
}

function conditionMet(condition?: SettingsLayoutCondition): boolean {
  // 无条件块默认显示；缺少条件时也按显示处理，避免因配置不完整而隐藏字段。
  if (!condition) return true
  const value = fieldValue(condition.field)
  if ('equals' in condition) return value === condition.equals
  if ('notEquals' in condition) return value !== condition.notEquals
  return true
}

function isVisible(block: SettingsLayoutBlock): boolean {
  return conditionMet(block.visibleWhen)
}
</script>

<template>
  <div v-if="fields.length" class="card mt-2">
    <div class="card-header">{{ headerLabel }}</div>
    <p v-if="layout?.descriptionKey" class="layout-description">{{ t(layout.descriptionKey) }}</p>
    <div class="form-grid">
      <template v-for="block in formBlocks" :key="stateKey(block)">
        <template v-if="isVisible(block) && block.kind === 'fields'">
          <div v-if="block.labelKey" class="fieldset-label">{{ t(block.labelKey) }}</div>
          <DynamicSettingField
            v-for="field in block.fields"
            :key="field"
            :field-key="field"
          />
          <div v-if="block.noteKey" class="layout-note">{{ t(block.noteKey) }}</div>
        </template>
        <template v-else-if="isVisible(block) && block.kind === 'text'">
          <div v-if="block.textKey" class="layout-note">{{ t(block.textKey) }}</div>
        </template>
      </template>
    </div>

    <template v-for="block in advancedBlocks" :key="stateKey(block)">
      <template v-if="isVisible(block)">
        <div class="layout-advanced-bar">
          <AppButton
            type="ghost"
            size="s"
            :icon="advancedOpen[stateKey(block)] ? 'pi pi-chevron-up' : 'pi pi-chevron-down'"
            :label="block.advancedLabelKey ? t(block.advancedLabelKey) : block.id"
            :aria-expanded="!!advancedOpen[stateKey(block)]"
            :aria-controls="advancedOpen[stateKey(block)] ? advancedControlId(block) : undefined"
            :data-testid="`${props.tabKey}-${block.id}-toggle`"
            @click="toggleAdvanced(block)"
          />
          <span v-if="block.advancedHintKey" class="layout-advanced-hint">{{ t(block.advancedHintKey) }}</span>
        </div>

        <!-- v-if：收起时不渲染高级输入，减少首次配置的可见项和键盘停留点。 -->
        <div
          v-if="advancedOpen[stateKey(block)]"
          :id="advancedControlId(block)"
          class="form-grid layout-advanced-grid"
        >
          <DynamicSettingField
            v-for="field in block.fields"
            :key="field"
            :field-key="field"
          />
        </div>
      </template>
    </template>
  </div>
</template>

<style scoped>
@import '@/views/settings/shared.css';

.layout-description {
  margin: 0 0 var(--space-18);
  color: var(--text-dim);
  font-size: var(--font-size-13);
  line-height: var(--line-height-relaxed);
}
.layout-note {
  grid-column: 1 / -1;
  color: var(--text-dim);
  font-size: var(--font-size-12);
  line-height: var(--line-height-relaxed);
}
.layout-advanced-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-8);
  margin-top: var(--space-18);
  padding-top: var(--space-14);
  border-top: 1px solid var(--border);
}
.layout-advanced-hint {
  color: var(--text-dim);
  font-size: var(--font-size-12);
}
.layout-advanced-grid {
  margin-top: var(--space-14);
}
</style>
