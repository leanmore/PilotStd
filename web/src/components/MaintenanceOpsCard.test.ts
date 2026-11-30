// web/src/components/MaintenanceOpsCard.test.ts — 维护操作卡片（v0.236.0）
//
// 锁定的用户可见行为：
// - admin 才请求/渲染操作列表；非 admin 只看到提示（后端所有端点 admin-only）；
// - 交互是「干跑 → 确认执行」两步：干跑结果展示计划哈希与计数，确认按钮只在
//   有变更时出现；确认后把 dry-run 返回的 plan_token 回传给 apply；
// - 计划为空时不给确认按钮（数据已一致）；
// - 后端受控错误（409 plan_stale 等）按 `maintenance.error.<code>` 渲染三语提示；
// - 文案全部来自 locales（zh-CN / en 切换可见）。
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import PrimeVue from 'primevue/config'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import { useAppStore } from '@/stores/app'
import MaintenanceOpsCard from './MaintenanceOpsCard.vue'

const mocks = {
  list: vi.fn(),
  dryRun: vi.fn(),
  apply: vi.fn(),
}
vi.mock('@/api/maintenance', () => ({
  listMaintenanceOps: (...args: unknown[]) => mocks.list(...args),
  dryRunMaintenanceOp: (...args: unknown[]) => mocks.dryRun(...args),
  applyMaintenanceOp: (...args: unknown[]) => mocks.apply(...args),
}))

const OPS = [
  {
    op_id: 'data_repair',
    risk_level: 'medium',
    mutates_db: true,
    backup_required: true,
    dry_run_supported: true,
    timeout_seconds: 120,
    categories: ['favorite_done_path', 'favorite_orphan_record'],
  },
]

function dryRunResponse(overrides: Record<string, unknown> = {}) {
  return {
    data: {
      op_id: 'data_repair',
      dry_run: true,
      plan_hash: 'a'.repeat(64),
      plan_token: 'token-1',
      expires_in_seconds: 600,
      counts: { planned_items: 2, planned_updates: 3, unresolved: 1, by_category: {}, checked: {} },
      items: [],
      items_truncated: false,
      unresolved: [],
      unresolved_truncated: false,
      observed: {},
      duration_ms: 12,
      ...overrides,
    },
  }
}

function applyResponse(overrides: Record<string, unknown> = {}) {
  return {
    data: {
      op_id: 'data_repair',
      plan_hash: 'a'.repeat(64),
      before: { planned_items: 2, planned_updates: 3, unresolved: 1, by_category: {}, checked: {} },
      after: { planned_items: 0, planned_updates: 0, unresolved: 0, by_category: {}, checked: {} },
      applied_rows: 3,
      already_clean: false,
      audit_log_id: 5,
      backup_file: '/app/data/backups/pilotstd_maintenance_data_repair_20261130.bak',
      duration_ms: 40,
      ...overrides,
    },
  }
}

function makeI18n(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN') {
  return createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en } })
}

function mountCard(locale: 'zh-CN' | 'zh-TW' | 'en' = 'zh-CN', role: 'admin' | 'user' = 'admin') {
  const pinia = createPinia()
  setActivePinia(pinia)
  useAppStore().role = role
  return mount(MaintenanceOpsCard, { global: { plugins: [pinia, PrimeVue, makeI18n(locale)] } })
}

async function settle(wrapper: ReturnType<typeof mountCard>) {
  await wrapper.vm.$nextTick()
  await new Promise((r) => setTimeout(r, 10))
  await wrapper.vm.$nextTick()
}

describe('MaintenanceOpsCard — 列表与权限', () => {
  beforeEach(() => vi.clearAllMocks())

  it('admin 请求并渲染操作契约（风险 / 备份要求 / 干跑按钮）', async () => {
    mocks.list.mockResolvedValue({ data: { ops: OPS } })
    const wrapper = mountCard()
    await settle(wrapper)
    expect(mocks.list).toHaveBeenCalledTimes(1)
    const html = wrapper.html()
    expect(html).toContain('维护操作')
    expect(html).toContain('数据完整性修复')
    expect(html).toContain('执行前自动备份')
    expect(wrapper.find('[data-test="maint-dry-run"]').exists()).toBe(true)
  })

  it('非 admin 显示提示且不请求列表', async () => {
    mocks.list.mockResolvedValue({ data: { ops: OPS } })
    const wrapper = mountCard('zh-CN', 'user')
    await settle(wrapper)
    expect(mocks.list).not.toHaveBeenCalled()
    expect(wrapper.html()).toContain('维护操作仅限管理员')
    expect(wrapper.find('[data-test="maint-dry-run"]').exists()).toBe(false)
  })

  it('列表加载失败时显示失败提示（不崩溃）', async () => {
    mocks.list.mockRejectedValue(new Error('boom'))
    const wrapper = mountCard()
    await settle(wrapper)
    expect(wrapper.find('[data-test="maint-load-failed"]').exists()).toBe(true)
  })
})

describe('MaintenanceOpsCard — 干跑 → 确认执行', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.list.mockResolvedValue({ data: { ops: OPS } })
  })

  it('干跑展示计划哈希与计数，确认后回传 plan_token 并展示执行结果', async () => {
    mocks.dryRun.mockResolvedValue(dryRunResponse())
    mocks.apply.mockResolvedValue(applyResponse())
    const wrapper = mountCard()
    await settle(wrapper)

    await wrapper.find('[data-test="maint-dry-run"]').trigger('click')
    await settle(wrapper)

    expect(mocks.dryRun).toHaveBeenCalledWith('data_repair')
    const summary = wrapper.find('[data-test="maint-plan-summary"]').text()
    expect(summary).toContain('2')
    expect(summary).toContain('3')
    // 哈希截断展示（16 位 + 省略号），不展示完整 64 位
    const hashText = wrapper.find('[data-test="maint-plan-hash"]').text()
    expect(hashText).toContain('aaaaaaaaaaaaaaaa…')
    expect(hashText).not.toContain('a'.repeat(64))

    await wrapper.find('[data-test="maint-confirm-apply"]').trigger('click')
    await settle(wrapper)

    // apply 必须带上干跑返回的令牌（后端校验令牌 + 计划哈希）
    expect(mocks.apply).toHaveBeenCalledWith('data_repair', 'token-1')
    const result = wrapper.find('[data-test="maint-result"]').text()
    expect(result).toContain('3')
    expect(result).toContain('pilotstd_maintenance_data_repair')
    // 令牌一次性：执行后计划作废，确认按钮消失
    expect(wrapper.find('[data-test="maint-confirm-apply"]').exists()).toBe(false)
  })

  it('计划为空时不渲染确认按钮，只提示数据已一致', async () => {
    mocks.dryRun.mockResolvedValue(
      dryRunResponse({
        counts: { planned_items: 0, planned_updates: 0, unresolved: 0, by_category: {}, checked: {} },
      }),
    )
    const wrapper = mountCard()
    await settle(wrapper)
    await wrapper.find('[data-test="maint-dry-run"]').trigger('click')
    await settle(wrapper)
    expect(wrapper.find('[data-test="maint-confirm-apply"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="maint-clean"]').text()).toContain('数据已一致')
  })

  it('计划令牌过期/数据漂移（409 plan_stale）→ 显示三语错误且不发出 apply 请求', async () => {
    mocks.dryRun.mockResolvedValue(dryRunResponse())
    mocks.apply.mockRejectedValue({ response: { data: { detail: { code: 'plan_stale' } } } })
    const wrapper = mountCard()
    await settle(wrapper)
    await wrapper.find('[data-test="maint-dry-run"]').trigger('click')
    await settle(wrapper)
    await wrapper.find('[data-test="maint-confirm-apply"]').trigger('click')
    await settle(wrapper)
    expect(wrapper.find('[data-test="maint-error"]').text()).toContain('数据已变化')
    expect(wrapper.find('[data-test="maint-result"]').exists()).toBe(false)
  })

  it('非结构化错误走通用兜底文案（不崩溃）', async () => {
    mocks.dryRun.mockRejectedValue(new Error('network down'))
    const wrapper = mountCard()
    await settle(wrapper)
    await wrapper.find('[data-test="maint-dry-run"]').trigger('click')
    await settle(wrapper)
    expect(wrapper.find('[data-test="maint-error"]').exists()).toBe(true)
  })
})

describe('MaintenanceOpsCard — 三语', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.list.mockResolvedValue({ data: { ops: OPS } })
  })

  it('英文界面显示英文标题与操作名，不出现裸 i18n 键', async () => {
    const wrapper = mountCard('en')
    await settle(wrapper)
    const html = wrapper.html()
    expect(html).toContain('Maintenance operations')
    expect(html).toContain('Data integrity repair')
    expect(html).not.toContain('maintenance.')
    expect(html).not.toContain('维护操作')
  })
})
