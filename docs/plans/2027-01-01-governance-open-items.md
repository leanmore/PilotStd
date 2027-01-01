# 治理开放项台账（2027-01-01）

> 用途：治理规则不能停在文档里。已发现但本轮不扩大范围的历史问题在这里有状态、触发条件和下一步，不写“后续观察”。
> 使用方式：每个批次收口时读本页；有触发就处理或升级为有窗口的任务；关闭时写证据和日期。新问题先补台账，再决定是否进入本轮。

## 一、本轮已清（历史问题闭环）

| 项 | 历史问题 | 本轮处理 | 证据 |
|---|---|---|---|
| 维护操作三语 | 后端注册 12 个维护操作，只有 `data_repair` 有 title/desc；其余 11 个会直接显示英文 `op_id` | 补齐 Web `zh-CN` / `zh-TW` / `en` 的 title/desc；新增注册表 ↔ 三语覆盖测试，未来新增 op 缺文案会被测试拦住 | `tests/test_maintenance_ops.py::test_every_registered_op_has_title_and_description_in_three_locales` |
| Web 日期本地化 | 备份/质量/下载队列/任务历史/通知铃铛/任务监控/管道历史/调度器固定 `zh-CN` 或浏览器默认 locale | 全部改为当前 `vue-i18n locale`；维护页测试加中英文日期断言；规范写入“日期/时间也是文案” | `MonitorTasksView.test.ts` 与 2027-01-01 PR #287 |
| 入口重复 | 设置系统页任务队列/维护操作、侧栏调度器、任务监控、TaskManager 管道历史重复 | Web 入口合并为 `/monitor/tasks` 四标签；设置系统只留缓存；旧 `/scheduler` 兼容跳转；TaskManager 只留任务队列 | PR #286 |
| 入口地图不全 | 能力地图漏了整理、待处理、收藏、设置、质量、系统资源、认证等侧栏能力 | 补齐地图；增加路由测试：所有 `showInSidebar` 路由必须在入口地图出现 | `web/src/router.test.ts::侧栏入口都在 Web/Win 能力入口地图登记` |
| 废弃 i18n key | 删除 TaskManager 子 Tab 后留下 `tab_tasks`/`tab_runs`/`col_stage`/`col_error`/`settings.system.tasks_title`/`nav.scheduler` 等未引用键 | 三种语言包同步清理 | 三语 key 对齐检查 |
| **GOV-08** 设置 Schema 布局专用组件 | LLM 设置（`/settings?tab=llm`）用专用 `SettingsTabLlm.vue` 承载字段分组、条件显示与高级折叠；虽然复用字段渲染器，但布局能力没有进入通用 `SettingsTabSchema`，形成“为单个 Tab 另起专用组件”的设计债 | 把分组/条件/折叠升级为 `SettingsTabSchema` 的声明式布局（`web/src/config/settingsTabLayouts.ts`）；LLM 收回通用渲染器并删除 `SettingsTabLlm.vue` 及专用测试；迁移 LLM 行为用例并新增通用 fallback、无布局平铺、条件显隐保值测试；补登 GOV-08 并关闭 | `web/src/config/settingsTabLayouts.ts`、`web/src/components/SettingsTabSchema.vue`、`web/src/components/SettingsTabSchema.llm.test.ts`、PR #292 |
| **GOV-01** 本地任务历史时间 | `TaskView` 的本地任务历史把创建时的格式化时间存进 localStorage；切换语言后旧记录不重绘，且存格式化字符串 | 新记录改存 `new Date().toISOString()`；新增 `historyTime.ts` 只在显示期按当前 locale 格式化；旧格式化字符串/非法值原样显示，不迁移、不猜测；列表与详情标题统一接入；补 8 例助手测试、列表切换语言用例、保存 ISO 与详情重绘用例 | `web/src/views/TaskView/historyTime.ts`、`TaskView.vue`、`TaskView/TaskHistoryList.vue`、`TaskView/historyTime.test.ts`、`TaskView.test.ts`、`TaskHistoryList.test.ts`、PR #293 |
| **GOV-02** 运行维护标签 query | `MonitorTasksView` 用 `history.replaceState` 写 URL，不响应后续 router query 变化，出现“地址无 tab、页面仍停旧标签” | 标签改为从 `route.query.tab` 派生的 computed；点击用 `router.replace`（保留其它 query/hash）；非法值回退健康；旧 `/scheduler` 重定向保持；测试迁移到 memory router，新增初始读取、深链、响应式 query、侧栏同路径回默认、保留 query/hash 用例 | `web/src/views/MonitorTasksView.vue`、`web/src/views/MonitorTasksView.test.ts`、PR #293 |

## 二、开放项

| ID | 问题 | 当前证据/边界 | 触发条件与下一步 | 状态 |
|---|---|---|---|---|
| GOV-03 | Win 端日期/时间本地化未做全量审计，只登记了 Web 的 8 处 | 本轮修复范围是 Web `web/src`；Win 使用 Qt/本地 i18n，不能假定一致 | 下一次 Win UI/i18n 任务：审计 `pilotstd/ui` 用户可见日期/时间格式并补三语验证 | 开放（范围待审） |
| GOV-04 | 设置 → 系统仍保留“缓存管理”；它同时含容量/自动清理配置与立即清理操作，未按“设置只放配置”完全拆分 | `settings/system` Tab 与 `CacheManager`；入口地图已标暂留 | 下一次设置/运维信息架构评审：要么拆分配置与操作，要么明确记录“保留原因” | 开放（待决策） |
| GOV-05 | Win 端没有调度器、任务监控、受控维护操作界面；Web 已有对应能力 | GPU/Win 任务中心/本地任务框架与 Web 后端队列不是同一实现；地图已登记缺失 | 用户要求 Win 具备该能力时：复用 Win 任务中心/本地任务框架，不在设置里另起对话框或复制 Web API 语义 | 开放（能力缺口，不伪造对齐） |
| GOV-06 | 生产历史 PDF 回填没有 Web 控制面，只有 CLI；若要加按钮，安全/监控/断点需重新设计 | 入口地图与 2027-01-01 试点记录；当前只有 `archive-pdf-backfill`、覆盖率只读接口 | 用户要求 Web 化时：先填 `feature-intake.md`，接入运行与维护的任务/维护框架，不新开页面；仍需生产窗口与执行通道 | 开放（产品决策） |
| GOV-07 | 生命周期框架本身可能僵化：新增规则容易，复核、降级、合并、删除没有固定触发 | 生命周期文档“动态性”一节；治理 README 变更登记；开放项台账 | 每次版本/季度或同类问题重复出现时，复核规则来源/阶段/载体，决定前移、保留、降级、合并或删除；记录证据 | 持续复核 |
| REL-01 | Release Record 自动记录的真实 Release 端到端尚未验证（当前只完成单测与对 `v0.284.0` 的真实 GitHub API dry-run；不能把 dry-run 写成“自动 PR 已验证”） | 本轮合入 workflow/脚本；自动 PR/auto-merge 路径不能在本地冒充真实 Release | 下一次正式 Release 后核对：`workflow_run` 触发、记录文件生成、GitHub App 创建 PR、必需检查通过、auto-merge 合并；若失败按 `docs/reference/release-record-automation.md` 排查并重跑 `workflow_dispatch` | 待验证（下一次正式 Release） |

## 三、执行约束

- 任何新 UI 入口、卡片、对话框或路由：先填 `docs/templates/feature-intake.md`，再查并更新 `docs/reference/ui-surface-map.md`；侧栏入口由路由测试兜底。
- 任何后端注册、前端展示的枚举/操作 id：三语 title/desc/label + 注册表覆盖测试；不能退回显示英文 id。
- 任何用户可见日期/时间：用当前应用 locale；新增页面至少验证中英文。
- 每次 batch 收口读本页；有明确触发条件的项必须处理或更新状态，不能用“后面再看”代替。
- 规则不是永久资产：复核时要同时检查新增、前移、降级、合并和删除；框架本身也有触发条件。
- 只有稳定、客观、机械的规则才进入门禁/测试；设计判断类问题留在事前模板和评审，不伪装成自动检查。

## 四、关联入口

- [任务生命周期与承载物](../governance/task-lifecycle.md)
- [Web 与 Win 能力/入口地图](../reference/ui-surface-map.md)
- [事前设计说明模板](../templates/feature-intake.md)
