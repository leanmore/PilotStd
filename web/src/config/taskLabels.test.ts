// web/src/config/taskLabels.test.ts — 任务 id → 三语任务名映射契约
//
// 锁定的用户可见行为（「调度器 / 任务监控显示内部 id」问题的回归网）：
// - 18 个调度器任务 id 全部有映射（漏登记会让界面退化为内部 id）；
// - 未登记 id 回退原 id：主字段永不空白、副行不重复渲染；
// - zh-CN / zh-TW / en 三语逐键对齐，且文案既不是空串也不是原 id。
import { describe, expect, it } from 'vitest'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import { TASK_LABEL_KEYS, taskLabel, taskLabelOrId } from './taskLabels'

/** 与 `docker/scheduler.py` / `docker/app.py` 注册的定时任务一一对应 */
const EXPECTED_TASK_IDS = [
  'auto_scan',
  'auto_announce',
  'auto_backup',
  'auto_health_check',
  'auto_archive_retry',
  'date_reminder',
  'pending_missing_check',
  'validity_check',
  'defense_probe',
  'data_reconcile',
  'backup_drill',
  'task_progress_report',
  'validity_queue_drain',
  'release_suppressed',
  'notification_cleanup',
  'retention_cleanup',
  'adapter_health',
  'download_retry_drain',
  'maintenance_op_dry_run',
  'maintenance_op_apply',
]

/** 产品口径的中文任务名（用户可读；禁止退化成内部 id） */
const EXPECTED_ZH_CN: Record<string, string> = {
  auto_scan: '自动扫描',
  auto_announce: '自动公告抓取',
  auto_backup: '自动备份',
  auto_health_check: '健康检查',
  auto_archive_retry: '归档重试',
  date_reminder: '日期提醒',
  pending_missing_check: '待确认缺失检查',
  validity_check: '有效性检查',
  defense_probe: '站点巡检',
  data_reconcile: '数据完整性对账',
  backup_drill: '备份可恢复演练',
  task_progress_report: '任务进度播报',
  validity_queue_drain: '有效性队列清空',
  release_suppressed: '抑制通知释放',
  notification_cleanup: '通知日志清理',
  retention_cleanup: '数据保留清理',
  adapter_health: '适配器健康检查',
  download_retry_drain: '下载重试',
  maintenance_op_dry_run: '维护操作干跑',
  maintenance_op_apply: '维护操作执行',
}

/** 按点分 key 从语言包取值（测试内最小解析器，不依赖 i18n 实例） */
function resolveKey(messages: unknown, key: string): unknown {
  return key.split('.').reduce<unknown>((node, part) => {
    if (!node || typeof node !== 'object') return undefined
    return (node as Record<string, unknown>)[part]
  }, messages)
}

/** 构造与 vue-i18n `t` 同语义的测试翻译器：缺键原样返回 key */
function makeT(messages: unknown): (key: string) => string {
  return (key: string) => {
    const value = resolveKey(messages, key)
    return typeof value === 'string' ? value : key
  }
}

const zhCNT = makeT(zhCN)
const zhTWT = makeT(zhTW)
const enT = makeT(en)

describe('TASK_LABEL_KEYS 映射完整性', () => {
  it('20 个任务 id 全部登记，且一一对应 task_name.<id> 显式键', () => {
    expect(Object.keys(TASK_LABEL_KEYS).sort()).toEqual([...EXPECTED_TASK_IDS].sort())
    for (const id of EXPECTED_TASK_IDS) {
      expect(TASK_LABEL_KEYS[id], id).toBe(`task_name.${id}`)
    }
    // 显式表：不允许两个 id 指向同一个键（否则文案必然错位）
    expect(new Set(Object.values(TASK_LABEL_KEYS)).size).toBe(EXPECTED_TASK_IDS.length)
  })

  it('每个映射键在 zh-CN 语言包里都能解析（防漏翻成裸键）', () => {
    for (const key of Object.values(TASK_LABEL_KEYS)) {
      expect(resolveKey(zhCN, key), key).toBeTruthy()
    }
  })
})

describe('taskLabel / taskLabelOrId 回退规则', () => {
  it('已登记 id 返回中文任务名，而不是内部 id', () => {
    expect(taskLabel('auto_scan', zhCNT)).toBe('自动扫描')
    expect(taskLabel('download_retry_drain', zhCNT)).toBe('下载重试')
    expect(taskLabelOrId('download_retry_drain', zhCNT)).toBe('下载重试')
  })

  it('未登记 id：taskLabel 返回空串（供视图决定不渲染副行），taskLabelOrId 回退原 id', () => {
    const unknown = 'brand_new_scheduled_job'
    expect(taskLabel(unknown, zhCNT)).toBe('')
    expect(taskLabelOrId(unknown, zhCNT)).toBe(unknown)
    // 主字段永不空白：未知 id 直接显示原 id 便于排障
    expect(taskLabelOrId('', zhCNT)).toBe('')
    expect(taskLabelOrId(null, zhCNT)).toBe('')
    expect(taskLabelOrId(undefined, zhCNT)).toBe('')
    expect(taskLabel(null, zhCNT)).toBe('')
  })

  it('所有登记 id 的 zh-CN 文案与产品口径一致', () => {
    for (const id of EXPECTED_TASK_IDS) {
      expect(taskLabel(id, zhCNT), id).toBe(EXPECTED_ZH_CN[id])
    }
  })
})

describe('三语文案对齐', () => {
  const LOCALES: Array<[string, (key: string) => string]> = [
    ['zh-CN', zhCNT],
    ['zh-TW', zhTWT],
    ['en', enT],
  ]

  it('每个 id 在三种语言下都有非空、且不等于原 id 的任务名', () => {
    for (const [locale, t] of LOCALES) {
      for (const id of EXPECTED_TASK_IDS) {
        const label = taskLabel(id, t)
        expect(label, `${locale} / ${id}`).toBeTruthy()
        expect(label, `${locale} / ${id} 退化成内部 id`).not.toBe(id)
      }
    }
  })

  it('zh-TW 为繁體（示例），en 用自然英文名（示例）', () => {
    expect(taskLabel('auto_scan', zhTWT)).toBe('自動掃描')
    expect(taskLabel('validity_queue_drain', zhTWT)).toBe('有效性佇列清空')
    expect(taskLabel('auto_scan', enT)).toBe('Auto scan')
    expect(taskLabel('auto_announce', enT)).toBe('Announcement fetch')
    expect(taskLabel('defense_probe', enT)).toBe('Defense probe')
  })

  it('未知 id 在三语下同样回退原 id（不出现空白/裸键）', () => {
    for (const [, t] of LOCALES) {
      expect(taskLabelOrId('mystery_job', t)).toBe('mystery_job')
    }
  })
})
