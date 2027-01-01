<script setup lang="ts">
/**
 * SettingsTabLlm.vue — LLM 接口设置专用布局。
 *
 * 为什么不用通用 SettingsTabSchema 平铺：9 个字段同时展开时，启用开关、连接参数与
 * 预算参数混在一起，首次配置难以分辨必填与高级项。本组件只重排布局/显隐，读写仍
 * 走注入的 settingsConfig，字段定义仍来自后端 settingsSchema（值、默认值不变）。
 * 所有可见文案必须走 i18n；字段标签/帮助/占位/选项由 DynamicSettingField 按约定解析。
 */
import { computed, inject, ref, unref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '@/components/ui/AppButton.vue'
import DynamicSettingField from '@/components/DynamicSettingField.vue'

defineOptions({ name: 'SettingsTabLlm' })

const { t } = useI18n()

type SchemaFieldLike = { default?: unknown }

const schemaMapRaw = inject<Record<string, SchemaFieldLike>>('settingsSchema', {})
const cfgRaw = inject<Record<string, unknown>>('settingsConfig', {})
const schemaMap = computed(() => unref(schemaMapRaw) as Record<string, SchemaFieldLike>)
const cfg = computed(() => unref(cfgRaw) as Record<string, unknown>)

const llmCfg = computed(() => {
  const section = cfg.value.llm
  return section && typeof section === 'object' ? (section as Record<string, unknown>) : {}
})

/** provider 合法值只有 mock / openai_compatible；缺值时沿用 schema 默认值。 */
const provider = computed(() => {
  const raw = llmCfg.value.provider ?? schemaMap.value['llm.provider']?.default ?? 'mock'
  return raw === 'openai_compatible' ? 'openai_compatible' : 'mock'
})

// 高级项默认收起，避免首次配置被 4 个数值项淹没；展开状态只是本地视图状态，不写配置。
const advancedOpen = ref(false)
</script>

<template>
  <div class="card mt-2 llm-settings">
    <div class="card-header">{{ t('settings.schema.llm') }}</div>
    <p class="llm-description">{{ t('settings.llm.description') }}</p>

    <div class="form-grid">
      <DynamicSettingField field-key="llm.enabled" />
      <DynamicSettingField field-key="llm.provider" />

      <template v-if="provider === 'openai_compatible'">
        <div class="fieldset-label">{{ t('settings.llm.connection') }}</div>
        <DynamicSettingField field-key="llm.base_url" />
        <DynamicSettingField field-key="llm.model" />
        <DynamicSettingField field-key="llm.api_key" />
        <div class="llm-note">{{ t('settings.llm.security_note') }}</div>
      </template>
      <div v-else class="llm-note">{{ t('settings.llm.mock_hint') }}</div>
    </div>

    <div class="llm-advanced-bar">
      <AppButton
        type="ghost"
        size="s"
        :icon="advancedOpen ? 'pi pi-chevron-up' : 'pi pi-chevron-down'"
        :label="t('settings.llm.advanced')"
        :aria-expanded="advancedOpen"
        :aria-controls="advancedOpen ? 'llm-advanced-fields' : undefined"
        data-testid="llm-advanced-toggle"
        @click="advancedOpen = !advancedOpen"
      />
      <span class="llm-advanced-hint">{{ t('settings.llm.advanced_hint') }}</span>
    </div>

    <!-- v-if 而非隐藏：收起时不渲染高级输入，减少首次配置的可见项与键盘 Tab 停靠点。 -->
    <div v-if="advancedOpen" id="llm-advanced-fields" class="form-grid llm-advanced-grid">
      <DynamicSettingField field-key="llm.temperature" />
      <DynamicSettingField field-key="llm.max_tokens" />
      <DynamicSettingField field-key="llm.max_calls_per_day" />
      <DynamicSettingField field-key="llm.max_tokens_per_day" />
    </div>
  </div>
</template>

<style scoped>
@import '@/views/settings/shared.css';

.llm-description {
  margin: 0 0 var(--space-18);
  color: var(--text-dim);
  font-size: var(--font-size-13);
  line-height: var(--line-height-relaxed);
}
.llm-note {
  grid-column: 1 / -1;
  color: var(--text-dim);
  font-size: var(--font-size-12);
  line-height: var(--line-height-relaxed);
}
.llm-advanced-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-8);
  margin-top: var(--space-18);
  padding-top: var(--space-14);
  border-top: 1px solid var(--border);
}
.llm-advanced-hint {
  color: var(--text-dim);
  font-size: var(--font-size-12);
}
.llm-advanced-grid {
  margin-top: var(--space-14);
}
</style>
