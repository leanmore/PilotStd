/**
 * settingsTabLayouts.ts — 设置 Tab 的声明式布局配置。
 *
 * 布局只决定“字段怎么分组/何时显示/何时折叠”，字段定义、默认值、读写语义仍来自
 * 后端 settingsSchema 与 DynamicSettingField。未在本表登记或未放入任何 block 的字段
 * 会自动兜底为普通字段，避免后端新增字段因忘改布局而从界面消失。
 */

/** 字段值条件：当前只支持等值/不等值；provider 等枚举足够用，避免引入表达式求值。 */
export interface SettingsLayoutCondition {
  field: string
  equals?: unknown
  notEquals?: unknown
}

export interface SettingsLayoutBlock {
  id: string
  kind: 'fields' | 'text' | 'advanced'
  /** kind=fields/advanced 时渲染的字段 key；必须与后端 settingsSchema 对应。 */
  fields?: string[]
  /** 字段组标题（i18n key）。 */
  labelKey?: string
  /** kind=text 的文案 key。 */
  textKey?: string
  /** fields 组尾部的说明/警告 key（如密钥安全提示）。 */
  noteKey?: string
  /** kind=advanced 的展开按钮文案 key。 */
  advancedLabelKey?: string
  /** kind=advanced 按钮旁的一句提示。 */
  advancedHintKey?: string
  /** 不满足时不渲染该 block（字段值仍留在 settingsConfig，不会被清空）。 */
  visibleWhen?: SettingsLayoutCondition
}

export interface SettingsTabLayout {
  descriptionKey?: string
  blocks: SettingsLayoutBlock[]
}

/**
 * 当前只有 LLM 需要非平铺布局；其它 Tab 走默认平铺。
 * 新 Tab 如果需要分组/条件/折叠，优先在这里声明，而不是新建专用布局组件。
 */
export const SETTINGS_TAB_LAYOUTS: Record<string, SettingsTabLayout> = {
  llm: {
    descriptionKey: 'settings.llm.description',
    blocks: [
      {
        id: 'basic',
        kind: 'fields',
        fields: ['llm.enabled', 'llm.provider'],
      },
      {
        id: 'connection',
        kind: 'fields',
        labelKey: 'settings.llm.connection',
        fields: ['llm.base_url', 'llm.model', 'llm.api_key'],
        noteKey: 'settings.llm.security_note',
        visibleWhen: { field: 'llm.provider', equals: 'openai_compatible' },
      },
      {
        id: 'mock-hint',
        kind: 'text',
        textKey: 'settings.llm.mock_hint',
        visibleWhen: { field: 'llm.provider', notEquals: 'openai_compatible' },
      },
      {
        id: 'advanced',
        kind: 'advanced',
        fields: ['llm.temperature', 'llm.max_tokens', 'llm.max_calls_per_day', 'llm.max_tokens_per_day'],
        advancedLabelKey: 'settings.llm.advanced',
        advancedHintKey: 'settings.llm.advanced_hint',
      },
    ],
  },
}
