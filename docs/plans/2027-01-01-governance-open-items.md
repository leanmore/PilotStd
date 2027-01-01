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
| **GOV-03** Win 用户可见日期/时间本地化（显示层） | 原仅审计/修复 Web 8 处；Win 任务中心、查询历史、通知日志、公告统计、标准状态、下载队列、备份、首页仪表盘、状态栏、离线查看、tooltip 等 20+ 处显示原始时间，且存在 `updated_at[:19]` 截断、UTC/本地混用、硬编码中文标签与状态栏不重绘 | 新增共享 `pilotstd/i18n/datetime_format.py` 与三语 `datetime.datetime`/`datetime.date`；显示期本地化 A1–A5、A7–A15（不含 A6）；A9 UTC→本地；A7 读取时按 UTC 解释；A14 改用三语 key；A13 纳入 `_retranslate_ui` 重绘；新增 23 例 helper 单测并更新 GUI 测试；剩余项拆为 GOV-09..GOV-12，未静默带过 | `pilotstd/i18n/datetime_format.py`、`tests/unit/test_datetime_format.py`、`tests/gui/test_task_center_dialog.py` 等、`docs/plans/2027-01-01-win-datetime-display.md`、本 PR（`refactor(win): localize Win UI date and time display`） |
| **GOV-04** 缓存管理归属与设置/运维 IA 收口 | 设置 → 系统仍保留“缓存管理”；它同时含容量/自动清理配置与立即清理操作，未按“设置只放配置”完全拆分 | 拆分 `CacheManager.vue` 为 `CacheConfig.vue`（设置 → 系统：仅 50/100/200 MB 容量上限单选，`GET/PUT /api/cache/config`）与 `CacheMaintenance.vue`（运行与维护 → 维护操作：使用量/上限、valid/stale/refresh_pending、各表明细、立即清理、刷新统计，保留清理成功提示/错误 toast）；删除旧组件；缓存统计/清理不再留在设置页；同步入口地图、三语与测试/基线 | `web/src/components/CacheConfig.vue`、`CacheMaintenance.vue`、`SettingsTabSystem.vue`、`MonitorTasksView.vue`、`CacheConfig.test.ts`、`CacheMaintenance.test.ts`、`SettingsTabSystem.test.ts`、`SettingsView.test.ts`、`SettingsTabsI18n.test.ts`、`MonitorTasksView.test.ts`、`components/__new16_17.test.ts`、`docs/reference/ui-surface-map.md`、本 PR |
| **GOV-05** Win 服务端调度/监控/维护界面（平台边界决策） | Win 没有与 Web 对应的服务端调度器、任务健康、受控维护操作界面 | 决策：Win 是本地独立应用，服务端调度/健康/维护依赖服务端 DB/APScheduler 与 Web 管理员会话，Win 无远程连接/认证模型；**不在 Win 复制服务端运维面**。Win 本地对应能力为任务中心/本地 TaskScheduler、备份管理、工具菜单清理；若未来要远程运维，需另立“远程连接+管理员认证”新能力 intake | 本决策 + `docs/reference/ui-surface-map.md` 更新；核对证据：`pilotstd/task/scheduler.py`（本地轮询）、`docker/scheduler.py`（服务端 APScheduler）、`pilotstd/ui/main_window/parts/_ui_setup_ops.py`（工具菜单本地入口）、`docs/plans/2027-01-01-governance-review-03.md` |
| **GOV-06** 历史 PDF 回填 Web 控制/监控 | 生产历史 PDF 回填只有服务器 CLI，Web 无控制/监控；覆盖率只在 aggregate 只读返回且需 admin | 在 `/monitor/tasks?tab=maintenance` 维护标签内新增 `ArchivePdfBackfillCard` + 4 个 admin 端点（`GET status`、`POST dry-run/start/stop`；CSRF；start/stop 审计；进程内单飞）；dry-run 只读不写 DB/state；start 需 `confirm` 且默认断点续跑，stop 在文件边界生效；DB/库根/state 均由服务端派生，响应只含脱敏计数/状态/安全错误码；不新开页面/路由，不改 CLI/DB/schema/权限中间件，不执行生产回填 | `docker/api/archive_pdf_backfill.py`、`pilotstd/archive_pdf/b_web_backfill.py`/`b_web_summary.py`、`web/src/components/ArchivePdfBackfillCard.vue`、`web/src/composables/useArchivePdfBackfill.ts`、`tests/test_api_archive_pdf_backfill.py`、`tests/unit/archive_pdf/test_archive_pdf_b_web_backfill.py`、`docs/plans/2027-01-01-archive-pdf-backfill-web.md`、本 PR（branch `refactor/web-backfill-control`，commit `e1fcd35b`）；**未验证**：真实生产回填/部署、真实后端浏览器路径、多 worker/CLI 并发、Web 长期运行；本地缺原生 pypdfium2 未复验部分真实 B 索引回归（CI 后端作业会安装依赖） |
| **REL-01** Release 自动记录真实端到端 | Release Record 自动记录的真实 Release 端到端尚未验证（仅单测 + v0.284.0 dry-run + 非 bump 跳过） | v0.285.0 真实发布：main CI run `53166356404` success → tag `v0.285.0` → Release 资产 247,873,519 bytes/digest `sha256:a9880aa79dc591bda1f920915663179b01a63da99abc40477225406aeaeb21ff`；Release Record run `53169628774` success，GitHub App 创建 PR #301（仅新增 `docs/audits/evidence/2027-01-02-release-v0.285.0.md` 50 行），auto-merge 在必需检查通过后于 2027-01-01T17:02:13Z 合并（merge commit `856407c1`）；记录内容与 Release/CI 事实核对一致 | PR #301、run `53169628774`、`docs/audits/evidence/2027-01-02-release-v0.285.0.md`、Release v0.285.0 |
| **GOV-13** Win 表格/弹窗守护既有失败 | `pending_list_panel.py` 仍直接构造 `QTableWidget`；`pending_query_dialog.py` 最小尺寸在 B3 已改为 760×520，但守护测试仍写 540×320 | `pending_list_panel` 改用 `BaseTable(0, 4)`（保留 4 列/只读/整行选择/斑马纹）；守护测试期望更新为当前 B3 公开表面 `760×520`；`tests/test_ui/test_win_table_dialog_unification.py` + `tests/gui/test_pending_list_panel.py` 共 25 passed | `pilotstd/ui/pending_list_panel.py`、`tests/test_ui/test_win_table_dialog_unification.py`、`docs/architecture/modules/ui.md`、本 PR |

| **GOV-14** PR fast 分层缺口 | PR fast 未包含 GOV-06 新增测试文件，CI 全局 env 隔离问题在 main full 才暴露（PR #299 的 fast 绿、main 失败） | 新增 `release-archive-ops` fast 分组：`tests/test_api_archive_pdf_backfill.py`、`tests/unit/archive_pdf/test_archive_pdf_b_web_backfill.py`、`tests/cli/test_archive_pdf_backfill_cli.py`、`tests/test_release_record.py`（本地实测累计 38.6s：22.5+8.1+6.4+1.6）；4 文件加入 `REQUIRED_FAST_FILES`（22→26）；fast 309→313、`--check` PASS | `scripts/ci_test_tiers.py`、`docs/ci-lessons.md`、`docs/governance/gates.md`、review-05、本 PR |
| **GOV-10** Win 业务日期显示/导出 raw 边界 | 公布/实施日期、公告发布日期原样显示；工作台导出与项目保存读单元格显示文本，直接格式化会污染 CSV/TXT/项目文件 | 新增 `pilotstd/ui/date_cells.py`：仅可解析 ISO 按当前语言显示、失败/仅年份/中文原文回退；`UserRole` 存 raw，`_table_to_list` 导出/项目保存与 `_retranslate_ui` 重绘都读 raw；接入工作台（B1）、查询结果（B2 两路径）、公告列表（B3）、项目恢复；`tests/gui/test_win_business_dates.py` 14 passed + 受影响回归 127 passed；更新 `test_e2e_query` 日期期望并断言 raw | `pilotstd/ui/date_cells.py`、`table_constants.py`、`_table_ops.py`、`_table_io.py`、`_theme_ops.py`、`_query.py`、`_query_ops.py`、`announcement_center.py`、`main_window/__init__.py`、`docs/architecture/modules/ui.md`、`docs/plans/2027-01-01-win-datetime-display.md`、review-06、本 PR |
| **GOV-11** Win QDateEdit 显示格式/日历 locale | 输入显示依赖系统 locale 或写死 `yyyy-MM-dd`，不随应用语言；日历弹窗 locale 未显式设置 | 新增 `pilotstd/ui/date_inputs.py`：显示格式从 `datetime.date` 语言模板推导（zh `yyyy/MM/dd`、en `MM/dd/yyyy`），显式 QLocale `zh_CN`/`zh_TW`/`en_US`（含 `calendarWidget`）；接入 `_announce.py` 公告检查起始日期与 `_settings.py` 设置起始日期；`_settings_io.py`/`_announce.py` 读写仍 `yyyy-MM-dd`；新用例 10 passed + 相关回归 152 passed | `pilotstd/ui/date_inputs.py`、`_announce.py`、`_settings.py`、`docs/architecture/modules/ui.md`、`docs/plans/2027-01-01-win-datetime-display.md`、review-07、本 PR |

| **GOV-12** `fetch_failures.created_at` 显式 UTC 与历史修复方案 | 新行由 SQLite `CURRENT_TIMESTAMP` 写 UTC naive；v73 迁移按本地时区补偏移导致历史误标；显示层仅对 naive 按 UTC 解释，未改写入/历史 | 新增 `time_utils.iso_now_utc()`；三个写入点（服务端 persistence、Win 附件归档、Docker 后台解析）显式写 `created_at` `+00:00`；新增 `scripts/repair_fetch_failure_timestamps.py`（dry-run 默认；`--v73-offset` 显式确认；`--apply` 备份+manifest；`--rollback` 精确恢复）；副本库 CLI 实测（dry-run 2 planned → apply 2 rows → 幂等 0 → rollback 2 rows 还原）；新用例 8 passed + 相关回归 93+11 passed；**生产历史修复未执行**（DEP-02 待窗口） | `pilotstd/core/time_utils.py`、`pilotstd/announce/persistence.py`、`pilotstd/announcement/_raw_archive.py`、`docker/api/_announce_detail_parse.py`、`scripts/repair_fetch_failure_timestamps.py`、`docs/ops/repair-fetch-failure-timestamps.md`、`docs/architecture/modules/core.md`、`docs/reference/announcement-pipeline.md`、`docs/architecture.md`、`docs/governance/gates.md`、review-08、本 PR |

## 二、开放项

| ID | 问题 | 当前证据/边界 | 触发条件与下一步 | 状态 |
|---|---|---|---|---|
| GOV-07 | 生命周期框架本身可能僵化：新增规则容易，复核、降级、合并、删除没有固定触发 | 生命周期文档“动态性”一节；治理 README 变更登记；开放项台账 | 每次版本/季度或同类问题重复出现时，复核规则来源/阶段/载体，决定前移、保留、降级、合并或删除；记录证据 | 持续复核 |
| GOV-09 | Win 通知构建器/通知日志历史正文仍是创建时语言与原始日期；worker 线程的 i18n 语言上下文未传播 | `pilotstd/core/notification/_builders_*.py`、`_format_utils.py`、`_dispatcher.py`；通知日志 `body` 为已渲染文本（A6/C1–C6）；GOV-03 审计已登记 | 下一次通知/i18n 任务：显式向 worker 传播当前 UI 语言；通知日期用 `datetime_format`（不可解析保留原文）；历史 body 决定结构化存储或明确“快照不重绘”；补三语与 worker 测试 | 开放（拆自 GOV-03） |
| DEP-01 | v0.285.0 生产部署与部署后验证未执行：生产仍为 v0.284.0（commit `6d17740d…`，schema 101，status ok）；本机无 docker CLI、NAS 共享不可达、无生产执行通道 | Release v0.285.0 已成功（Release/资产/记录 PR），但不能写“已部署”；部署需另窗口/授权 | 用户提供生产窗口/执行通道后：按 `docs/ops/deploy-selfcheck.md` / `docs/ops/release-rollback.md` 部署、`/api/health` 核对 version/schema、只读探针、记录证据；失败按回滚 runbook | 待窗口 |
| DEP-02 | `fetch_failures.created_at` 历史 v73 误标与 UTC naive 行的生产修复未执行：GOV-12 已交付写入修正、修复脚本与副本库 apply+rollback 验证，但未对生产库做只读盘点/修复 | 生产 DB 无执行通道；不能写“已修复生产历史数据”；脚本不自动运行、无默认库路径 | 用户提供生产窗口/执行通道后：按 `docs/ops/repair-fetch-failure-timestamps.md` 先只读盘点 → 核对 `--v73-offset` → 备份+apply → 验证并保留回滚 manifest；可与 DEP-01 同窗口 | 待窗口 |
## 三、执行约束

- 任何新 UI 入口、卡片、对话框或路由：先填 `docs/templates/feature-intake.md`，再查并更新 `docs/reference/ui-surface-map.md`；侧栏入口由路由测试兜底。
- 任何后端注册、前端展示的枚举/操作 id：三语 title/desc/label + 注册表覆盖测试；不能退回显示英文 id。
- 任何用户可见日期/时间：用当前应用 locale；新增页面至少验证中英文。
- Win 用户可见日期/时间统一走 `pilotstd/i18n/datetime_format.py`（显示期按当前语言；存储保持 ISO/原始值；日志、文件名、审计、诊断 JSON、导出等机器格式不本地化）。
- 每次 batch 收口读本页；有明确触发条件的项必须处理或更新状态，不能用“后面再看”代替。
- 规则不是永久资产：复核时要同时检查新增、前移、降级、合并和删除；框架本身也有触发条件。
- 只有稳定、客观、机械的规则才进入门禁/测试；设计判断类问题留在事前模板和评审，不伪装成自动检查。

## 四、关联入口

- [任务生命周期与承载物](../governance/task-lifecycle.md)
- [Web 与 Win 能力/入口地图](../reference/ui-surface-map.md)
- [事前设计说明模板](../templates/feature-intake.md)
