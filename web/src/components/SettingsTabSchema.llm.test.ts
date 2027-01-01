// SettingsTabSchema（LLM 布局）：声明式布局驱动的渐进披露、条件显隐与三语切换
// 用真实 DynamicSettingField + 真实 locale，确保标签/帮助/选项不是后端中文元数据回退。
import { describe, expect, it } from 'vitest'
import { nextTick, ref } from 'vue'
import { mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import { createI18n } from 'vue-i18n'
import SettingsTabSchema from './SettingsTabSchema.vue'
import zhCN from '@/locales/zh-CN.json'
import en from '@/locales/en.json'
import zhTW from '@/locales/zh-TW.json'

type Locale = 'zh-CN' | 'zh-TW' | 'en'
type Provider = 'mock' | 'openai_compatible'

const SCHEMA = {
  'llm.enabled': { key: 'llm.enabled', tab: 'llm', field_type: 'toggle', default: false },
  'llm.provider': {
    key: 'llm.provider', tab: 'llm', field_type: 'select', default: 'mock',
    options: [
      { label: '后端选项甲', value: 'mock' },
      { label: '后端选项乙', value: 'openai_compatible' },
    ],
  },
  'llm.base_url': { key: 'llm.base_url', tab: 'llm', field_type: 'input', default: '' },
  'llm.model': { key: 'llm.model', tab: 'llm', field_type: 'input', default: '' },
  'llm.api_key': { key: 'llm.api_key', tab: 'llm', field_type: 'password', default: '' },
  'llm.temperature': { key: 'llm.temperature', tab: 'llm', field_type: 'number', default: 0 },
  'llm.max_tokens': { key: 'llm.max_tokens', tab: 'llm', field_type: 'number', default: 4096 },
  'llm.max_calls_per_day': { key: 'llm.max_calls_per_day', tab: 'llm', field_type: 'number', default: 200 },
  'llm.max_tokens_per_day': { key: 'llm.max_tokens_per_day', tab: 'llm', field_type: 'number', default: 2000000 },
}

// schema tabs 的后端形状是「tab → 字段数组」，顺序与 schema 定义一致。
const LLM_TABS = Object.values(SCHEMA)

function mountTabWithI18n(
  locale: Locale,
  provider: Provider = 'mock',
  options: { omitProvider?: boolean } = {},
) {
  const i18n = createI18n({
    legacy: false,
    locale,
    fallbackLocale: 'zh-CN',
    messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en },
  })
  const cfg = ref({
    llm: {
      enabled: false,
      provider,
      // 这些值用来证明隐藏/收起只是 UI 显隐，不会清空用户原有配置。
      base_url: 'https://api.example.com/v1',
      model: 'deepseek-chat',
      api_key: '***abcd',
      temperature: 0,
      max_tokens: 4096,
      max_calls_per_day: 200,
      max_tokens_per_day: 2000000,
    },
  })
  if (options.omitProvider) delete (cfg.value.llm as Record<string, unknown>).provider
  const wrapper = mount(SettingsTabSchema, {
    props: { tabKey: 'llm' },
    global: {
      plugins: [PrimeVue, i18n],
      provide: {
        settingsSchemaTabs: { llm: LLM_TABS },
        settingsSchema: SCHEMA,
        settingsConfig: cfg,
      },
    },
  })
  return { wrapper, i18n, cfg }
}

function mountTab(locale: Locale, provider: Provider = 'mock') {
  return mountTabWithI18n(locale, provider).wrapper
}

function labels(wrapper: ReturnType<typeof mountTab>): string[] {
  return wrapper.findAll('.field-label').map(node => node.text().trim())
}

describe('SettingsTabSchema（LLM 声明式布局）', () => {
  it('Mock 模式只显示启用与运行方式，连接参数和高级项不占首屏', () => {
    const wrapper = mountTab('zh-CN')
    expect(wrapper.find('.card-header').text()).toBe('LLM 接口设置')
    expect(labels(wrapper)).toEqual(['启用 LLM 审查', '运行方式'])
    expect(wrapper.text()).toContain('Mock（离线自检，不联网）')
    expect(wrapper.find('.layout-note').text()).toContain('不会连接任何模型服务')
    expect(wrapper.find('.fieldset-label').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('服务地址')
    expect(wrapper.text()).not.toContain('每日调用上限')
  })

  it('OpenAI 兼容模式按需显示连接参数；高级项点击后才出现', async () => {
    const wrapper = mountTab('zh-CN', 'openai_compatible')
    expect(labels(wrapper)).toEqual(['启用 LLM 审查', '运行方式', '服务地址', '模型名称', 'API Key'])
    expect(wrapper.find('.fieldset-label').text()).toBe('连接参数')
    expect(wrapper.text()).not.toContain('采样温度')

    const toggle = wrapper.find('[data-testid="llm-advanced-toggle"]')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    await toggle.trigger('click')
    await nextTick()

    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(labels(wrapper)).toEqual([
      '启用 LLM 审查', '运行方式', '服务地址', '模型名称', 'API Key',
      '采样温度', '单次输出上限（tokens）', '每日调用上限', '每日 token 上限',
    ])
  })

  it('切换 provider 只改变显隐，不清空已有配置值；再次切回后字段与值仍在', async () => {
    const { wrapper, cfg } = mountTabWithI18n('zh-CN', 'openai_compatible')
    expect(labels(wrapper)).toContain('服务地址')

    cfg.value.llm.provider = 'mock'
    await nextTick()
    expect(labels(wrapper)).toEqual(['启用 LLM 审查', '运行方式'])
    expect(cfg.value.llm).toMatchObject({
      base_url: 'https://api.example.com/v1',
      model: 'deepseek-chat',
      api_key: '***abcd',
      temperature: 0,
      max_tokens: 4096,
    })

    // 折叠高级项同样只是视图状态：关闭后预算字段的值不应被改写或清空。
    cfg.value.llm.provider = 'openai_compatible'
    await nextTick()
    const toggle = wrapper.find('[data-testid="llm-advanced-toggle"]')
    await toggle.trigger('click')
    await nextTick()
    expect(cfg.value.llm).toMatchObject({ max_calls_per_day: 200, max_tokens_per_day: 2000000 })
    await toggle.trigger('click')
    await nextTick()
    expect(cfg.value.llm).toMatchObject({ max_calls_per_day: 200, max_tokens_per_day: 2000000 })
  })

  it('配置缺少 provider 时按 schema 默认值显示（默认 mock）', () => {
    const { wrapper } = mountTabWithI18n('zh-CN', 'mock', { omitProvider: true })
    expect(labels(wrapper)).toEqual(['启用 LLM 审查', '运行方式'])
    expect(wrapper.find('.layout-note').text()).toContain('不会连接任何模型服务')
    expect(wrapper.find('.fieldset-label').exists()).toBe(false)
  })

  it('同一实例切换语言后，标签与帮助立即更新（不依赖重新挂载）', async () => {
    const { wrapper, i18n } = mountTabWithI18n('zh-CN', 'openai_compatible')
    expect(wrapper.find('.card-header').text()).toBe('LLM 接口设置')
    expect(wrapper.find('.help-text').text()).toContain('关闭时不调用模型')

    i18n.global.locale.value = 'en'
    await nextTick()

    expect(wrapper.find('.card-header').text()).toBe('LLM Settings')
    expect(labels(wrapper)).toEqual(['Enable LLM review', 'How it runs', 'Service URL', 'Model name', 'API Key'])
    expect(wrapper.find('.help-text').text()).toContain('When off, no model is called')
  })

  it.each([
    ['en', 'LLM Settings', 'Enable LLM review', 'Service URL', 'Advanced settings', 'How it runs', 'Model name'],
    ['zh-TW', 'LLM 介面設定', '啟用 LLM 審查', '服務位址', '進階設定', '執行方式', '模型名稱'],
  ] as const)('%s 可见文案走语言包', (locale, title, enabled, url, advanced, provider, model) => {
    const wrapper = mountTab(locale, 'openai_compatible')
    expect(wrapper.find('.card-header').text()).toBe(title)
    expect(labels(wrapper)).toEqual([enabled, provider, url, model, 'API Key'])
    expect(wrapper.find('[data-testid="llm-advanced-toggle"]').text()).toContain(advanced)
    expect(wrapper.text()).not.toContain('后端选项')
    expect(wrapper.text()).not.toContain('启用 LLM 审查')
  })
})
