# GOV-03a Win UI 用户可见“时刻”时间戳本地化（设计说明）

> 依据：GOV-03 只读审计（2027-01-01，审计编号 A1–A15 沿用）与
> `docs/reference/coding-standards.md` §UI 文案与 i18n 第 8 条“日期/时间也是文案”。
> 本页为实施前设计说明；`docs/plans/2027-01-01-governance-open-items.md` 与
> `docs/governance/` 由 root 统一回写，本 PR 不改。

## 基本信息

| 项 | 内容 |
|---|---|
| 任务/问题 | GOV-03a：Win UI 用户可见“时刻”时间戳本地化（A1–A5、A7–A15；A13/A14） |
| 日期/负责人 | 2027-01-01 / 实现代理（基于 GOV-03 审计） |
| 涉及端 | [ ] Web [x] Win [ ] 通知 [ ] API/CLI [ ] 仅文档/治理 |
| 预计发版口径 | 完整小批；Win 显示层改动，可独立合并；预计 1 版；不改 DB/API |

## 1. 目标与非目标

- **要解决的问题**：Win 端把数据库/接口原始 ISO 时间直接显示在任务中心、查询历史、通知日志、
  公告管理、标准状态、下载队列、备份、首页仪表盘、状态栏、离线查看与查询 tooltip 中；
  时间格式不随应用语言变化，且存在 UTC 未转本地、`updated_at[:19]` 截断偏移等显示错误。
- **成功的可观察结果**：
  - 上述位置在 `zh_CN` / `zh_TW` / `en` 下按当前应用语言输出本地时间；
  - 带偏移值转为本地时区；已知 SQLite UTC naive 字段按 UTC 解释；仅日期不跨日换算；
  - 非法/空值原样回退或保持空，不吞源数据；不写回数据库；
  - 语言切换后状态栏公告更新时间重绘。
- **明确不做（由 root 另行登记后续项，不在本 PR 静默带过）**：
  - A6 通知日志正文/历史 `notification_log.body`（已渲染字符串固化）；
  - C1–C6 通知构建器内的日期（`changed_at` / `checked_at` / `rotation` / 预计下载日期等），
    含 worker 语言上下文传播；
  - B1–B3 业务/来源日期（标准发布日期/实施日期、公告发布日期）与导出 raw 边界；
  - D1/D2 QDateEdit 输入显示格式；
  - 不改 `fetch_failures.created_at` 写入语义、不改 v73 历史数据、不迁移历史库；
  - 不动 Web、API、通知投递、导出文件名、日志/审计机器格式。

## 2. 现有能力与入口盘点

| 能力 | Web 现有入口 | Win 现有入口 | 后端 API/CLI | 备注 |
|---|---|---|---|---|
| 任务历史 | `/monitor/tasks` 等（已本地化） | 任务中心 `TaskCenterDialog`/`TaskPage` | 本地 `task_queue` | 本 PR 改 A1/A2 |
| 查询历史 | `/query-history` | `QueryHistoryDialog` | 本地 `win_query_history` | 本 PR 改 A3/A4 |
| 通知日志 | `/notification-logs` | `NotificationLogDialog` | `notification_log` | 本 PR 仅改 `sent_at` 列（A5），正文仍为历史值 |
| 公告管理/统计 | `/announcements` 等 | `AnnouncementCenterDialog` / `AnnouncementStatsPanel` | 本地公告表 | 本 PR 改失败明细 created_at 与统计更新时间（A7/A8） |
| 标准状态 | `/standards-status` | `StandardStatusDialog` | 本地 `standard_validity` 等 | 本 PR 改 `last_checked_at`（A9） |
| 下载队列 | `/download-queue` | `DownloadQueueDialog` | 本地队列 | 本 PR 改 `next_retry_at`/`updated_at`（A10） |
| 备份 | `/backup` | `BackupManagerDialog` | 本地备份 | 本 PR 改备份列 `created_at`（A11） |
| 首页概览 | `/` | `HomeDashboardDialog` | 本地快照 | 本 PR 改三处时间（A12） |
| 状态栏公告更新时间 | 通知/公告区 | 主窗口状态栏标签 | 本地公告状态 | 本 PR 改显示并接入重译（A13） |
| 离线查看/缓存提示 | 查询结果缓存提示 | 离线查看弹窗、结果 tooltip | 本地缓存/索引 | 本 PR 改缓存时间显示与硬编码中文 key（A14/A15） |

- 复用现有入口与对话框，**不新增页面/卡片/路由/配置项**。
- 任务历史、审计、配置入口均沿用既有；本 PR 不改审计与任务队列写入。
- 对端：Web 已在 GOV-03 前序批次完成 8 处日期本地化；本 PR 保持 Win 显示层对齐，不改 Web。

## 3. 入口决策

- [x] **复用**现有入口/组件，不改结构：仅在既有表格/标签/tooltip 渲染处替换日期格式化。
- [ ] 升级/合并/新开：不适用；无新用户入口。
- 唯一主入口不变；旧入口全部保留。
- 设置页不新增项；本 PR 不涉及设置页（D1/D2 另立）。
- Win 与 Web 是同一产品能力的两端实现；命名/入口保持不变，仅日期显示口径对齐。

## 4. 影响面

| 面 | 是否影响 | 具体文件/路由/页面/接口 | 处理 |
|---|---|---|---|
| Web 页面/组件 | 否 | — | 不改 |
| Win 页面/对话框 | 是 | `pilotstd/i18n/datetime_format.py`（新增）；`task_page.py`、`query_history_dialog.py`、`notification_log_dialog.py`、`announcement_center.py`、`announcement_stats_panel.py`、`standard_status_dialog.py`、`download_queue_dialog.py`、`backup_manager_dialog.py`、`home_dashboard_dialog.py`、`_announcement_ops.py`、`_theme_ops.py`、`_table_ops.py`、`query_result_semantics.py` | 仅显示期格式化；A13 接入 `_retranslate_ui` |
| 通知/消息 | 否（本批） | 通知正文/构建器不改 | A6/C1–C6 后续项；日志页仍显示历史 body |
| API/CLI | 否 | — | 不改 |
| 数据/Schema/迁移 | 否 | — | 不写库、不改 schema、不改 `fetch_failures` 写入 |
| 权限/审计/任务历史 | 否 | — | 不改写入与审计；仅改显示 |
| 文档/入口地图 | 是（本设计说明） | `docs/plans/2027-01-01-win-datetime-display.md`（新增） | 不改开放项台账/governance（root 整合） |

## 5. 文案与 i18n

- 新增 key（三语同提交，放 `pilotstd/i18n/{zh_CN,zh_TW,en}.json`）：
  - `datetime.datetime`：`zh_CN`/`zh_TW` = `{y}/{m}/{d} {H}:{M}:{S}`；`en` = `{m}/{d}/{y} {H}:{M}:{S}`
  - `datetime.date`：`zh_CN`/`zh_TW` = `{y}/{m}/{d}`；`en` = `{m}/{d}/{y}`
- 复用 key：`query.result.tooltip.cached_at`（离线查看的“缓存时间”改用该正规三语 key，不再使用中文临时 key）。
- 不新增 Web 语言包；不改通知文案。
- 先定 key 再写模板：是。格式模板只放语言包，`pilotstd/ui` 不写中文日期字面量，满足 G-061；
  模板 key 由 `_("datetime.datetime")` / `_("datetime.date")` 字面量调用，受 i18n 完整性测试守护。

### 格式决定

- 采用数字型语言模板（24 小时制、零填充、保留秒），不依赖系统 locale、`strftime` 本地化月份或 `QLocale`。
  - 中文：`2026/12/19 10:30:45`；英文：`12/19/2026 10:30:45`。
  - 仅日期：中文 `2026/12/19`；英文 `12/19/2026`。
  - 保留秒以维持任务中心/历史/通知日志原有精度；不显示微秒（原 UI 也未稳定展示）。
  - 不在本批引入 `Dec` 等英文月份名，避免新增月份词典与翻译评审面；如后续需要可扩展模板资源。

## 6. 数据、API 与可观测性

- 复用 `pilotstd.core.time_utils.parse_iso` / `local_tz` 解析与时区口径；不新增 API 字段。
- 写库、草稿、备份、审计、任务历史均不变；**没有 DB 写入**，回滚只需 revert 本 PR。
- 进度/失败/重试/覆盖率不受影响；失败显示仍为原错误路径。
- 回滚路径：`git revert <commit>` 即可恢复原始显示；无数据迁移需要回滚。

### 时区决定

| 字段/位置 | 存储口径 | 显示处理 |
|---|---|---|
| A1/A2 `task_queue.updated_at` | `iso_now()` 本地带偏移；旧值可能 naive/空格 | 去掉 `[:19]`；按偏移解析后转本地；naive 按本地 |
| A3/A4 `win_query_history.queried_at` | `iso_now()` 本地带偏移 | 转本地；按当前语言 |
| A5 `notification_log.sent_at` | `iso_now()` 本地带偏移 | 转本地；按当前语言 |
| A7 `fetch_failures.created_at` | 新数据 SQLite `CURRENT_TIMESTAMP`（UTC naive）；历史可能被 v73 补偏移 | 传 `assume_utc=True`：naive 按 UTC 解释后转本地；带偏移按原偏移；不改写入与历史数据 |
| A8/A12 `announcements.updated_at` / `fetched_at` / `last_query_at` / `generated_at` | 多为本地带偏移，存在混合来源 | 按各自偏移解析；naive 按本地；转本地 |
| A9 `standard_validity.last_checked_at` | 显式 UTC（`+00:00`） | 转本地；按当前语言 |
| A10 `next_retry_at`/`updated_at` | 本地带偏移 | 转本地；按当前语言 |
| A11 `backup_admin.created_at` | mtime 转 naive 本地 | 按本地 naive；转本地 |
| A13 `announcement_record.fetched_at` | `iso_now()` 本地带偏移 | 转本地；`_retranslate_ui` 重绘标签 |
| A14/A15 `cached_at` | `iso_now()` 本地带偏移（可能 date-only 旧值） | 带偏移转本地；仅日期按日期模板不换算 |

- 仅日期输入不参与时区换算；非法/占位/空值原样回退（如 `网站无此分类`、`-`、空串），不丢源数据。
- 新增纯 Python 模块零 Qt 依赖，可在后端单测与 Win 主线程共用；不缓存语言或格式化结果。

## 6.5 非功能、安全与无障碍

- 性能：每单元格一次轻量 ISO 解析与字符串格式化，不引入网络/IO/新线程；原 raw 值仍在内存中。
- 安全/隐私：不新增字段、不写库、不打印日期以外的敏感数据；日志/审计格式不变。
- 可观测性：显示异常回退原文，不隐藏历史脏值；不改变现有错误提示。
- 无障碍/键盘/对比度：无控件结构、焦点、配色改动；纯文本内容变化。

## 7. 验收与验证

- 真实路径：通过既有真实 Dialog 集成测试（任务中心、查询历史、通知日志、公告管理、标准状态、备份、下载队列、首页仪表盘、主窗口状态栏）走实际控件渲染；不新增入口。
- 数据类 apply + rollback：本 PR 无数据写入/迁移，不适用。
- Win/Web：仅 Win；Web 不在本 PR 范围。
- i18n 切换验证：helper 三语矩阵；任务中心/查询历史/标准状态三语；状态栏 A13 三语；其余关键路径 zh_CN + 辅助 en/英文 key 测试。
- 失败分支：非法值回退、空值、`assume_utc` 与显式偏移、date-only、本地 naive 均覆盖。
- 时区验证：测试固定 `TZ=Asia/Shanghai` 或注入 `tz`，不依赖运行机时区；CI 环境若时区不同亦稳定。
- 需要更新的测试：
  - 新增 `tests/unit/test_datetime_format.py`；
  - 更新 `tests/gui/test_task_center_dialog.py`（锁定原始串改为本地化）；
  - 更新 `tests/gui/test_main_window_core.py`（状态栏原串、公告失败日期、WG-05/06/07/08/09/10/11 增加本地化断言）；
  - 更新 `tests/gui/test_coverage_table.py`（离线缓存时间三语 key）；
  - 更新 `tests/gui/test_query_result_semantics.py`（stale cache tooltip）。
- 运行命令（工作树根目录，使用 `D:\PilotStd\.venv\Scripts\python.exe -X utf8`）见提交说明；GUI 需 `PILOTSTD_GUI_TEST=1`。

## 8. 事前门禁预检与发版

- 预计触发：G-010 代码规模；G-064 意图注释；G-061 Win UI 中文文案门禁；G-040/G-047 i18n；
  i18n 完整性/三语键集；docs drift（新增文档引用路径）；Ruff/Mypy（若可用）。
- G-010：新逻辑独立成 `pilotstd/i18n/datetime_format.py`，不改大文件结构；目标文件均在阈值内。
- 在途项：本批为 GOV-03 第一批；A6/C1–C6/B1–B3/D1–D2 等为后续项，由 root 登记，不在本 PR 伪称完成。
- 发版口径：完整小批，可独立合并；不单独发版（无生产数据风险，但需 UI 回归）。

## 9. 收口

- 实现与设计差异 / 假设 vs 实测：无范围差异；实际把 A1–A5、A7–A15（含 A13/A14）
  接入共享 helper，新增三语模板 `datetime.datetime` / `datetime.date`，A14 复用
  `query.result.tooltip.cached_at`。`A1/A2` 不再截断 `updated_at`；`A13` 由
  `_retranslate_ui()` 重绘状态栏公告更新时间。
- 验证命令与实际结果（工作树根目录；`PY=D:\PilotStd\.venv\Scripts\python.exe -X utf8`）：
  - `PY -m pytest tests/unit/test_datetime_format.py -q -p no:pytest-qt` → 23 passed。
  - `PILOTSTD_GUI_TEST=1 PY -m pytest tests/gui/test_task_center_dialog.py -q` → 18 passed。
  - `PILOTSTD_GUI_TEST=1 PY -m pytest tests/gui/test_main_window_core.py -q` → 73 passed。
  - `PILOTSTD_GUI_TEST=1 PY -m pytest tests/gui/test_coverage_table.py tests/gui/test_coverage_final.py tests/gui/test_network_banner.py -q` → 49 passed。
  - `PILOTSTD_GUI_TEST=1 PY -m pytest tests/gui/test_coverage_theme.py tests/gui/test_coverage_final2.py tests/gui/test_stageb_pr2_regressions.py tests/gui/test_settings_announce.py -q` → 59 passed。
  - `PY -m pytest tests/unit/test_i18n_completeness.py tests/unit/test_i18n.py tests/test_i18n_thread_safety.py -q -p no:pytest-qt` → 44 passed。
  - `PY -m pytest tests/test_check_win_ui_i18n_literals.py tests/test_check_i18n_hardcoded_python.py -q -p no:pytest-qt` → 43 passed。
  - `PY -m pytest tests/test_check_docs_drift.py -q -p no:pytest-qt` → 9 passed。
  - 受影响模块回归（`test_aggregate_entry_closure.py`、`test_main_window_mixin_types.py`、
    `test_main_window_table.py`、`test_worker_lifecycle.py`、`test_gap_modules_backend.py`、
    `test_regression_architecture.py`、`test_ui/test_win_table_dialog_unification.py`）→
    119 passed，2 failed；失败均在 `test_ui/test_win_table_dialog_unification.py`，是基线已存在的
    无关问题（`pending_list_panel.py` 仍有裸 `QTableWidget`、`pending_query_dialog.py` 最小尺寸
    与测试期望不一致）；相关文件不在本 PR diff 中，本 PR 未扩大范围修复。
  - 门禁：`scripts/check_g_010_code_size.py` PASS；`scripts/check_g_064_intent_comments.py`
    PASS（0 违规；先按规则在 worktree 建 `web/node_modules` junction）；`scripts/check_win_ui_i18n_literals.py`
    PASS；`scripts/check_i18n_hardcoded_python.py` PASS（无新增；存量基线未刷新）；
    `ruff check pilotstd/ docker/ tests/ scripts/` PASS；`mypy pilotstd/ docker/ --follow-imports=skip --ignore-missing-imports`
    PASS（799 files）；`vulture ... --min-confidence=100` 无输出（通过）。
  - `ruff format --check` 对本次新增 helper/多数修改文件通过；`task_page.py` 与
    `test_task_center_dialog.py` 有基线遗留的格式化差异（非本次引入，未做无关全文件重排）。
- 未验证 / 风险：
  - 未跑全量 `tests/gui`、全量后端 pytest、Web 前端测试（本批无 Web 变更）；
  - 未验证 PyInstaller 打包产物是否自动收集新模块（纯 Python 静态 import 预期可收集，但需
    `scripts/verify_win_bundle.py`/打包实测）；
  - 未做人工视觉检查（表格列宽、DPI、主题下的日期长度）；自动化 GUI 测试已真实渲染；
  - 未验证真实历史库中 v73 误标 UTC 数据的显示结果；A7 仅按约定对 naive 值按 UTC 解释，
    历史误标数据需 root 另案处理；
  - 未修改 `fetch_failures` 写入语义、`notification_log` 历史 body、通知构建器与 QDateEdit。
- 未完成/明确边界：
  - 通知构建器与历史 body（A6/C1–C6）不在本 PR；
  - 业务日期源串/导出（B1–B3）不在本 PR；
  - QDateEdit（D1/D2）不在本 PR；
  - `fetch_failures` 写入语义与 v73 历史数据不在本 PR；
  - 建议 root 回写 GOV-03 台账：登记本 PR 已清 A1–A5/A7–A15（显示层），并把 A6/C1–C6、
    B1–B3、D1/D2、`fetch_failures`/v73 数据层作为后续项。

## 10. 后续收口（2027-01-02）

- **GOV-10 已清（B1–B4）**：业务日期（公布/实施日期、公告发布日期）只对可解析 ISO 日期按当前语言显示，
  失败/仅年份/中文原文回退；单元格 `UserRole` 存 raw，导出 CSV/TXT、项目保存与切语言重绘都读 raw。
  实现见 `pilotstd/ui/date_cells.py`，记录见 `docs/architecture/modules/ui.md` 2027-01-02 GOV-10 节。
- **GOV-11 已清（D1/D2）**：QDateEdit 显示格式从 `datetime.date` 模板推导（zh `yyyy/MM/dd`、en
  `MM/dd/yyyy`），日历弹窗显式 QLocale；读写仍固定 ISO `yyyy-MM-dd`。实现见
  `pilotstd/ui/date_inputs.py`，记录见 `docs/architecture/modules/ui.md` 2027-01-02 GOV-11 节。
- **GOV-12 已清（A7 数据层）**：三个写入点显式写 UTC（`iso_now_utc()`）；历史 v73 误标与 UTC
  naive 行有可回滚修复脚本/runbook，副本库 apply+rollback 已验；**生产修复未执行**（DEP-02
  待窗口）。实现见 `pilotstd/core/time_utils.py` 与 `scripts/repair_fetch_failure_timestamps.py`，
  记录见 `docs/ops/repair-fetch-failure-timestamps.md`、review-08。
- **GOV-09 已清（通知 C1–C6 + 构建语言）**：通知构建器日期改用 `datetime_format`（失败/任意串原文
  回退）；Win 显式把 UI 语言交给通知管理器（`set_build_language`，覆盖 worker/定时器聚合）；
  `notification_log.title/body` 明确为创建时语言快照、不重绘（不做结构化改造，理由见
  `docs/architecture/notification-system.md` 第六节）。记录见 `docs/plans/2027-01-02-governance-review-09.md`。
- **本审计项已全部收口**：GOV-10/11/12/09 关闭；查询汇总 CSV（B5）与诊断/文件名/日志保持机器格式；
  GOV-12 历史时钟修复的生产执行仍待窗口（DEP-02）。
