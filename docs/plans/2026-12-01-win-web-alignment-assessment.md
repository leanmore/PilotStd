# Win 端与 Web 端能力及体验对齐评估报告（2026-12-01）


> **已被取代**：2026-12-01-win-crossplatform-alignment-whitepaper.md（v1，2026-12-01）是总纲；本文保留为首版四轴评估与 7 BUG 详单。

> **权限轴补充（2026-12-01）**：本报告的四轴对比未单列权限/安全审计；该轴单独成文：
> [2026-12-01-win-permission-model-assessment.md](2026-12-01-win-permission-model-assessment.md)
> （权限矩阵、文件系统回退链缺口、危险操作确认/审计矩阵、B0/B1 增补项与验收方式）。

> **评估 lane**：`docs/win-web-alignment`（worktree `C:\Temp\wt-align`，基于 `origin/main` = **v0.247.0**，
> 分支 `docs/win-web-alignment`）。
> **性质**：**只读评估 + 只写文档**——未修改任何 `pilotstd/`、`docker/`、`web/` 产品代码。
> **用途**：作为「Win 端现代化小战役」的立项依据（范围、优先级、批次拆分、复用边界）。
> **对照基线**：Web 端 0.236~0.246 颗粒度战役（W-1 维护框架 / D-01~D-06 逐条状态 / N-01~N-05 通知 /
> T-01~T-05 任务链路 / Q-01~Q-10 查询四分类 / 批次 5 收口），逐批见 `CHANGELOG.md` 的
> v0.236.0（:490）~ v0.246.0（:35）与 `docs/plans/2026-12-01-granularity-acceptance-matrix.md`。
> **行号口径**：全部行号来自本 worktree HEAD（`4084ad24`）；引用的文件路径均经 `git grep`/`read` 实地确认，
> 不凭记忆。

## 〇、执行摘要（一页）

### 0.1 总体代差判断

Win 与 Web 共享同一套后端业务层（`pilotstd/core`、`pilotstd/manager`、`pilotstd/query`、
`pilotstd/download`、`pilotstd/task`），因此**契约类能力（通知级别/正文/脱敏、状态字典、
12 态状态机、四分类结果字段、聚合服务、维护框架）在 Win 进程内其实已经存在**。
差距不在"后端有没有"，而在三层：

| 层 | 代差 | 说明 |
|---|---|---|
| **能力层（入口）** | 🔴 大 | Win 只有"扫描文件/CSV → 编号查询 → 下载 → 归档"一条编号主链；**没有名称查询、没有聚合搜索、没有通知日志、没有下载队列页、没有任务链路视图、没有维护 ops 入口** |
| **颗粒度层（结果可解释性）** | 🔴 大 | Web 0.241~0.246 的"四分类 / 逐条状态 / reason_code / 批级 partial / 计数 / 失败原因"在 Win UI **几乎全部未消费**；Win 表格仍只有"已查询/已下载/下载失败"等文本与一个分桶汇总弹窗 |
| **表现层（DS/微交互/可观测）** | 🟡 中 | 令牌已跨端生成（`tokens_generated.py` 与 Web 同源，`gen_win_tokens.py --check` 实测 PASS），46 处按钮已换 `BaseButton`；但**全局 QSS 仍是第二份色值真相**（`themes.py`），四主题已实测漂移，DS 控件切换主题不跟随（真实 bug），且缺 Toast/骨架屏/空状态等微交互组件 |

**一句话结论**：Web 已经把"一条事实在各层说法一致"做完了，Win 还停在"结果只有成功/失败两句话"。
Win 现代化不需要重写业务，**应该按"复用共享后端 + 补 Win 消费/展示层"的路线**，分 3~5 批补齐，
其中 P0 是"查询四分类可见"与"逐条状态可见"——这两件事直接对应颗粒度战役的核心用户价值。

### 0.2 Top 10 高价值差距排序

| # | 差距 | 优先级 | Win 证据 | Web 对照 | 用户价值 |
|---|---|---|---|---|---|
| 1 | **查询结果四分类不可见**：Win 结果行只显示「已查询(站点)」+ 生效状态；`result_kind/input_kind/raw_input/guidance` 一个都不消费；`site_failed`（网络失败）经路由落进「待确认」桶且无原因，与真正待确认不可区分 | **P0** | `pilotstd/ui/core/handlers/_query.py:199-233`、`pilotstd/ui/core/handlers/query_flow_engine.py:76-97`、`pilotstd/pipeline/router.py:166-169`、`pilotstd/ui/core/handlers/query_summary_flow_engine.py:19-49` | `docs/architecture/modules/query.md:703-751`；`web/src/components/NameSearchGuidance.vue:16-42`；`web/src/views/PendingView.vue:149-150` | "用户看不到自己被丢了什么/为什么失败"的原问题在 Win 原样存在 |
| 2 | **归档逐条状态/汇总失效（真实 bug）**：`archive_standards()` 忽略 `on_result` 回调 ⇒ Win 归档后表格「工作状态」不更新、汇总恒显示「已归档 0 个」、任务中心记 0/0；自动管线逐条归档信号同样不发射 | **P0** | `pilotstd/manager/facade/_organize.py:159-210`（无 on_result 调用）vs `pilotstd/ui/workers/archive.py:107-115`、`pilotstd/ui/core/handlers/_archive.py:266-272`、`pilotstd/manager/facade/_auto.py:224` | `web/src/views/TaskView/PipelineBatchSummary.vue`、`pilotstd/manager/organize/organizer.py:142-150`（`result["items"]` 已就绪） | Win 归档"看起来没生效"，是当前最伤信任的体验 |
| 3 | **下载/归档逐条 12 态 + `reason_code` + 批级 `partial` 不可见**：Win 下载只有「已下载/下载失败/采标受限」3 种文本，失败原因被丢弃；无下载队列页、无逐条明细、无 partial | **P0** | `pilotstd/manager/facade/_download.py:148-158`、`pilotstd/ui/core/handlers/_download.py:287-321`；`pilotstd/ui/pages/` 只有 rules/settings/task 3 个 page 模块（无 download_queue 页） | `pilotstd/task/item_status.py:22-47`（12 态）、`docker/api/tasks.py:17-37`（TaskItem.result）、`web/src/views/DownloadQueue.vue:126-144`、`web/src/views/TaskView/PipelineItemsTable.vue` | 批次 3 D-01~D-06 的目标用户群就是 Win 用户，但 Win 侧零收益 |
| 4 | **聚合搜索完全无入口**：Win 无 `/aggregate` 等价窗口；`AggregationService` 在共享包但 Win UI 零引用；纯名称/关键词输入在 Win 无任何查询路径 | **P1** | `git grep AggregationService -- pilotstd/ui` 零命中；`pilotstd/ui` 无 `query_aggregate` 调用；`pilotstd/ui/main_window/parts/_ui_setup_ops.py:185-241` 工具栏仅编号链 | `pilotstd/query/aggregation.py:102-115`、`docker/api/query_aggregate.py:117-146`、`web/src/views/AggregateSearchView.vue:78-85,266-335`、`web/src/components/AggregateEmptyState.vue` | 名称查询是 Web 0.245/0.246 的"唯一入口"；Win 用户没有 |
| 5 | **输入容错未覆盖 Win 扫描/CSV 链路**：0.241 的"NFKC/去中文/内嵌编号"三级容错只进 `std_utils.parse_std_number`/`query_input`；Win 走 `parser.parse(filename)` 独立匹配链，实测混合输入仍返回 None | **P1** | `pilotstd/manager/facade/_file_index.py:58-60`、`pilotstd/scan/parser/__init__.py:227-256`、`pilotstd/core/std_utils.py:416-428`（容错实现） | `pilotstd/core/query_input.py:42-47`、`pilotstd/query/result_meta.py:37-68` | 用户把"名称+编号"当文件名/CSV 输入时，Win 仍静默丢 |
| 6 | **任务执行历史/链路指标不可见**：Win 任务中心只读本地 `task_queue`（5 列、无 counts/reason/partial）；`pipeline_runs.stage_metrics` 其实已由共享 `_auto.py` 写入本地 DB，但 Win 不展示 | **P1** | `pilotstd/ui/pages/task_page.py:66-77,155-198`、`pilotstd/ui/main_window/parts/_actions_ops.py:178-185`；`pilotstd/manager/facade/_auto.py:66-115`（写 run/阶段指标） | `pilotstd/monitor/task_runs.py:25-69`、`docker/api/monitor.py:384-405`、`docker/api/_monitor_pipeline.py:242/266`、`web/src/views/MonitorTasksView.vue:49-63`、`web/src/components/monitor/PipelineRunsPanel.vue:28-55` | "任务全绿假象"在 Win 同样存在且无修 |
| 7 | **通知展示侧颗粒度不足**：通知级别/标题/正文/脱敏契约两端共享（一致），但 Win 只弹托盘气泡：正文被截断 120 字符、blocks 丢弃、无详情页/无通知日志/无未读/无失败明细 | **P1** | `pilotstd/core/notification/desktop_formatter.py:18-20,48-70`、`pilotstd/ui/main_window/parts/_ui_setup_ops.py:56-115`、`pilotstd/platform/notify.py:94-115` | `web/src/views/NotificationLogsView.vue:149-162,323`、`docker/api/notification_logs.py:182`、`pilotstd/core/notification/_manager_ops.py:220-240`（Win 可复用但未接） | 颗粒度战役的通知收益 Win 用户只拿到"标题" |
| 8 | **Design System 未收口 + 主题切换不跟随**：令牌产物与 Web 同源、Base* 已替换 46 处；但全局 QSS 仍手写（`COLOR_SCHEMES`），四主题色值实测漂移；Base* 控件 `theme` 默认 `light` 且无调用点传参 ⇒ 暗夜黑/护眼绿/科技蓝下控件仍是浅色 | **P1** | `pilotstd/ui/themes.py:14-103,111-269`、`pilotstd/ui/widgets/base_button.py:42,52`、`base_table.py:182,189`、`base_dialog.py:110,116`、`base_input.py:90,183,190`、`pilotstd/ui/main_window/parts/_theme_ops.py:40-46` | `web/src/config/themes.ts:67-241`、`web/src/styles/design-tokens.css`、`pilotstd/ui/tokens_generated.py:1-6,87-90` | 四主题是 Win 的卖点功能之一，现在视觉割裂 |
| 9 | **维护框架 ops（dry-run token/apply）无 Win 入口**：共享 `pilotstd/monitor/maintenance_ops.py` 已具备完整安全包络，Win 无 UI/无调用 | **P1** | `git grep maintenance -- pilotstd/ui` 零命中 | `pilotstd/monitor/maintenance_ops.py:82-458`、`docker/api/maintenance.py:288-308`、`web/src/components/MaintenanceOpsCard.vue:5-9,98-113` | Win 单机同样会积累脏数据，现在只能手工 SQL |
| 10 | **微交互 / a11y / i18n 债**：Win 有进度条/状态栏/托盘气泡/QMessageBox/禁用态，缺 in-app Toast/骨架屏/空状态组件/内联错误条；无 `setAccessibleName`/对比度测试；338 处硬编码中文（基线允许但三语不完整）；两端 i18n 键不共用（Win 1016×3 / Web 1225×3） | **P2** | `pilotstd/ui/core/unified_progress.py:18-31`、`pilotstd/ui/errors.py:9-23`、`scripts/i18n_hardcoded_python_baseline.json`（`pilotstd/ui/*` 50 文件 338 处）、`pilotstd/i18n/*.json` | `web/src/components/ui/{AppToast,AppLoading,AppConfirmDialog}.vue`、`web/src/a11y-contrast.test.ts`、`web/src/locales/*.json` | 观感与可访问性是"现代化"的显性指标 |

> 排序口径：**P0 = 用户已经在为此受损失灵/看不到事实（含真实 bug）**；P1 = 战役核心能力的"可解释性/可观测性"缺位；
> P2 = 一致性、可访问性、维护性。P 只表示先后，不表示做不做（沿用 2026-12-01 矩阵 §0.2 口径）。

---

## 一、评估口径与证据方法

### 1.1 已查阅文档（AGENTS §0 要求）

| 文档 | 用途 |
|---|---|
| `docs/plans/2026-12-01-granularity-acceptance-matrix.md`（§〇/§二/§九） | Web 颗粒度战役的 31 条缺口与收口状态 |
| `CHANGELOG.md` v0.236.0~v0.247.0 | 逐批交付事实（0.240 四分类、0.241 输入容错、0.242 通知脱敏/级别、0.243 逐条状态、0.244 任务链路、0.245/0.246 收口） |
| `docs/architecture/modules/query.md`（§聚合搜索/§四分类/§名称入口矩阵/§通知矩阵） | Web 查询契约 |
| `docs/reference/download-pipeline.md`（§十一 逐条状态模型） | 12 态/reason_code/partial/写入点 |
| `docs/architecture/modules/core.md`（§任务执行历史/§管道链路指标） | v81 schema 与共享模块 |
| `docs/architecture/modules/ui.md`（§Windows 端事件分流/§状态值引用/§i18n 约定） | Win 现状与既定边界 |
| `docs/onboarding/03-architecture.md`（§运行时拓扑/§哪些没有统一） | Win 单机 vs Web FastAPI 架构事实 |
| `docs/onboarding/08-known-boundaries.md`（#3/#15/#30/#31） | 已知边界（DS 对比度棘轮、Win watcher、状态口径） |
| `docs/onboarding/19-web-win-inventory.md` | 既有两端能力清单（本报告在其基础上补 0.236~0.246 增量） |
| `docs/reference/ui-system.md`（§五 跨端令牌/§十 Win 46 处替换/§10.6 遗留） | DS 产物与替换范围 |
| `docs/onboarding/26-fix-dossiers.md` / `27-implementation-log.md`（抽查 Win/UI 相关条目） | 历史修复口径 |

### 1.2 证据等级与限制

- **强证据**：代码路径 + 行号（本报告全部引用为此级）；关键结论另有只读实测（见 §1.3）。
- **未做运行时 UI 手测**（本 lane 只读、无桌面会话）；涉及"用户看到什么"的结论均由代码路径推导，
  并在 §九 给出可复现的手测步骤。
- **生产数据未取**：Win 端没有生产只读接口（单机 SQLite），本报告不引用 Win 生产统计；
  Web 侧生产证据沿用 `docs/ops/2026-12-01-production-notification-30d-evidence.md`（不重复取证）。

### 1.3 只读检查记录（2026-12-01，本 worktree 实测）

| 检查 | 命令 | 结果 |
|---|---|---|
| GUI 测试可收集 | `python -m pytest tests/gui -q --collect-only` | **1129 tests collected**（3.55s） |
| 令牌产物与 Web 源一致 | `python scripts/gen_win_tokens.py --check` | **PASS**：70 个尺度令牌 / 4 套主题一致（exit 0） |
| 归档/查询相关 GUI 测试 | `python -m pytest tests/gui/test_archive_worker.py tests/gui/test_archive_flow_engine.py tests/gui/test_query_flow_engine.py tests/gui/test_query.py -q` | **93 passed**（11.69s）——注意归档测试用 mock 掩盖了 §六 BUG-1 |
| 文档 API 漂移自检 | `python -m pytest tests/test_check_docs_drift.py -q` | **6 passed**（本报告新增 `/api/...` 引用后需重跑） |
| Win 解析链容错实测 | 见 附录 B 第 5 项 | `StandardParser(...).parse("TSG 气瓶安全技术规程 23-2021.pdf")` → `None`；`parse_std_number("TSG 气瓶安全技术规程 23-2021")` → 命中 `TSG 23-2021` |

---

## 二、轴 1：核心能力对齐

### 2.1 查询链路：Win 走"编号流式查询"，但四分类语义在 UI 层全部丢失

**Win 现状（调用链）**

1. 主窗口 `_on_query` → `_delegate_ops.py:52-56` → `QueryUIHandler.on_query()`（`_query.py:125-197`）。
2. Worker 调 `manager.query_stream(parsed_list, on_progress, on_result, ...)`（`pilotstd/ui/workers/query.py:96-104`）。
3. 门面 `_query_subsystem.query_stream → query → _finalize_query`（`pilotstd/manager/facade/_query_subsystem.py:218-315`）：
   共享层**已经**做了四分类通知（`site_failed` 逐条 `query_failed`、`batch_query_summary` 四计数）、
   `apply_pipeline_input_meta()` 回填 `input_kind/raw_input`（`:226-228`），并计算 `BatchQueryStats`（`:235`）。
4. UI 回调 `QueryUIHandler.on_query_result_ready`（`_query.py:199-233`）只写 9 个表格单元格 + 状态颜色，
   **不读 `result_kind`/`input_kind`/`raw_input`/`guidance`**。

**Win 表格与汇总的分桶口径**

- 表格列固定 10 列（序号/工作状态/标准编号/标准名称/生效状态/替代/发布/实施/发布部门/采标），
  无"结果分类/失败原因/输入原文"列：`pilotstd/ui/table_constants.py:4-27`。
- 结果行文本 = `已查询({source_site or "未知"})`（`_query.py:204` + `query_flow_engine.py:88-89`）；
  站点失败时 `result.status` 为空 ⇒ 状态列空、颜色回退（`_query.py:220-232`）。
- 查询完成汇总弹窗按 `next_action` 分 7 桶（organize/normalize/expire/pending/manual_download/download/not_found）：
  `pilotstd/ui/core/handlers/query_summary_flow_engine.py:19-49,56-74`，汇总标题只聚合"归档/待确认/过期"：
  `:114-130`；弹窗构建见 `pilotstd/ui/core/handlers/_query_summary.py:315-345`。
- 分类回写只写 `effect_status/match_status/found_*`（`pilotstd/manager/classifier.py:93-106`），
  **不写 `result_kind`/`input_kind`/`raw_input`**。
- 路由按 `effect_status` 判定：空状态（站点失败/未执行）进 `pending`（`pilotstd/pipeline/router.py:166-169`），
  最终 fallback 才 `not_found`（`:198-205,258-259`）⇒ **网络失败在 Win 汇总里显示为「待确认」且无原因**。

**Web 对照（0.241/0.246 已落地）**

- 四分类契约与语义：`docs/architecture/modules/query.md:703-751`；
  `BatchQueryStats` 唯一口径 `pilotstd/query/models.py:91-136`，`total = found + not_found + unrecognized + failed`。
- 名称引导内联：`web/src/components/NameSearchGuidance.vue:16-42`（`input_kind∈{name_only,unrecognized}` 渲染
  `/aggregate?q=` 深链），查询页挂载 `web/src/views/TaskView.vue:443`。
- 待确认逐行状态：`web/src/views/PendingView.vue:149-150`（unrecognized/not_found 标签）。
- 通知区分（级别/正文）：`docs/architecture/modules/query.md:754-767`。

**差距判定**：Win **完全没有**消费 0.241/0.246 的四分类语义。共享层把事实算出来了，UI 层没有展示；
且 `site_failed` 被 Win 自己的 7 桶汇总折叠进「待确认」，比"没展示"更糟（误导）。

> **公平性注记**：Web 查询页自身也只展示 `found/downloadable` 两个计数（`web/src/views/TaskView.vue:425-443`），
> 四分类主要落在通知正文、待确认页与名称引导；Win 要做的是"同一层级的消费"，不需要复制 Web 页面布局。

### 2.2 输入形态：Win 的入口只有"文件名/CSV 编号"，且容错未覆盖

| 输入形态 | Win 路径 | 现状 | Web 路径 |
|---|---|---|---|
| 扫描文件名（编号） | `_scan.py:161-164` → `manager.parse_standard_number` → `parser.parse` | 可解析；**无 0.241 三级容错** | Web 扫描在 API 侧同样解析文件名 |
| 待确认 CSV（编号列） | `_query_summary.py`/`_query_ops.py` `_parse_pending_csv` → `parse_standard_number` | 同上；不可解析行仅弹窗列前 5 条（`_query_ops.py:95-100`） | `POST /api/pending/requery` 逐行返回 `line_no/raw_input/result_kind`（0.245 Q-08） |
| 名称+编号混输 | **无入口** | 无 | 0.241 输入容错：`TSG 气瓶安全技术规程 23-2021` → `TSG 23-2021` |
| 纯名称/关键词 | **无入口** | 无 | `/aggregate`（名称查询唯一入口，0.245 Q-07） |
| 粘贴多行文本 | **无查询输入框**（表格只做展示/复制/导出，无"粘贴多行标准号查询"入口） | 无 | Web 查询页粘贴多行；`split_query_inputs` |

**关键证据**

- Win 解析入口：`pilotstd/manager/facade/_file_index.py:58-60`（`return self._core.parser.parse(filename)`）。
- 独立匹配链（不调用 `extract_std_number_candidates`）：`pilotstd/scan/parser/__init__.py:227-256`。
- 0.241 容错实现（只在 std_utils/query_input 链）：`pilotstd/core/std_utils.py:416-428`、
  `pilotstd/core/query_input.py`（`kind` 闭集 `:42-47`）、`pilotstd/query/result_meta.py:37-68`。
- 实测：`StandardParser(build_code_mapping()).parse("TSG 气瓶安全技术规程 23-2021.pdf")` → `None`；
  `pilotstd.core.std_utils.parse_std_number("TSG 气瓶安全技术规程 23-2021")` → `{'raw_code':'TSG','number':23,'year':2021,...}`。
  ⇒ 同一用户输入，Web 查询链路能命中，Win 扫描/CSV 链路解析失败（且 Win 无名称查询兜底）。

### 2.3 聚合搜索：Web 已形成完整产品，Win 零入口

| 能力 | Web 实现 | Win |
|---|---|---|
| 页面/入口 | `/aggregate`（`web/src/router.ts:21`），查询页名称引导深链 `/aggregate?q=` | **无**（`git grep AggregationService/query_aggregate -- pilotstd/ui` 零命中） |
| 输入形态识别 | 后端 `detect_query_input`（`pilotstd/query/aggregation_input.py:102-116`）→ 响应 `query_kind`；Web 搜索框提示 `AggregateSearchView.vue:73-75` | 无 |
| 逐站明细 | `stats.sites_detail[]`（`aggregation_input.py:153-164`）渲染 `AggregateSearchView.vue:78-85,284-287` | 无 |
| 空结果归因 | `empty_reason`（`aggregation_input.py:119-126`）+ `AggregateEmptyState.vue`（`not_found_any/all_sites_failed`） | Win 汇总只有"未找到" |
| 条目内联下载能力 | `items[].downloadable/download_type/requires_hcno`（0.245 C-03，`docker/api/query_aggregate.py:59-62,176-178`）；前端 `AggregateSearchView.vue:124-126` | 无 |
| 排序可解释 | `rank_score/rank_reason`（0.230/0.239） | 无 |
| 硬预算 | 12s（`AggregationService`/聚合 API） | 无（若 Win 自建需沿用预算） |

**可复用性（重要）**：`AggregationService` 在共享包 `pilotstd/query/aggregation.py:102-115`；构造逻辑目前只在
`docker/api/query_aggregate.py:117-146`（`_build_service`，依赖 `mgr.query_engine` 的站点列表 + 能力解析器）。
⇒ Win 侧不需要重写聚合算法，**把 `_build_service` 上提为共享 factory（或 `manager` 门面方法）即可复用**。

### 2.4 通知：级别/标题/正文/脱敏契约**两端一致**，Win 差在展示侧

**一致性（已对齐，不需要重做）**

- Win 托盘事件来自共享 `NotificationManager` 的本地信号出口：`_dispatcher.send_event` 在 `_enabled` 早退
  之前调 `_local_sink`（`pilotstd/core/notification/_dispatcher.py:98-103`）；接线在
  `pilotstd/ui/main_window/parts/_ui_setup_ops.py:56-115`（`_TrayEventBridge` 跨线程 + `show_event` 分档节流）。
- 消息构建出口统一 `ensure_body`（`pilotstd/core/notification/manager.py:418-432`）⇒ 0.240 的"正文不得重复
  标题/级别前缀"契约对 Win 自动生效；0.242 的级别矩阵/参数化标题同样在共享构建器里。
- 脱敏在构建器/发送/落库三处共享：`pilotstd/core/notification/_redact.py:74`（`redact_secrets`）、
  `_manager_ops.py:80-106`（落库 body/error_msg）、`_dispatcher.py:324-341`（渠道失败）。Win 托盘正文即
  `_build_message` 产物 ⇒ **脱敏覆盖 Win 显示侧成立**。
- 桌面端额外格式约束：`desktop_formatter.py` 去 Emoji、把 `⏱️/✅/❌` 转三语标签、标题≤40/正文≤120
  （`:18-20,48-70`）。

**差距（展示侧颗粒度）**

| 项 | Win | Web |
|---|---|---|
| 通知历史 | **无页面**（`git grep "get_logs\|notification_logs" -- pilotstd/ui` 零命中，仅设置页有聚合开关 `_settings.py:278-314`） | `/notification-logs`（`web/src/router.ts:86`）+ `NotificationLogsView.vue` |
| 级别/正文可见性 | 托盘气泡：正文 120 字截断、blocks 丢弃、点不开详情 | 列表 + 详情弹窗；0.233 起列表有「内容摘要」列（首行≤40 字、悬浮全文，`NotificationLogsView.vue:155-162,323`） |
| 失败明细 | 不可见 | 详情弹窗失败明细（`/api/notification/logs/{id}/failed-items`，`docker/api/notification_logs.py:263`） |
| 未读/筛选 | 无 | 未读、渠道/状态/日期筛选（`NotificationLogsView.vue:68-86`） |
| 渠道配置/测试发送 | 无（仅 `notification.auto_pause` 开关） | `SettingsTabNotification.vue` + `/api/notification/test` |

> **可复用性**：Win 本地 DB 有 `notification_log` 表（共享迁移），`mgr.notification_mgr` 在门面白名单内
> （`pilotstd/manager/facade/_base.py:46-57`），`ops.get_logs(..., level=...)` 是共享只读接口
> （`pilotstd/core/notification/_manager_ops.py:220-240`）⇒ **Win 通知日志页可以纯本地实现，零后端改动**。

---

## 三、轴 2：状态与数据映射

### 3.1 状态字典：Win 用 `Status` 单一来源，但有"缺 2 态 + 重复映射"的同类缺陷

**一致面（已对齐）**

- Win UI 的状态判定绝大多数走 `pilotstd.core.status.Status` 枚举，而非硬编码旧枚举：
  `pilotstd/ui/core/handlers/_query.py:25,204,220-232`、`query_flow_engine.py:24-34`、
  `_query_ops.py:47-63`、`archive_flow_engine.py:18-48`、`workers/archive.py:147-154`。
- 归档落库状态用共享归一：`pilotstd/manager/organize/organizer.py:374-387`
  （`normalize_status_for_write`，`pilotstd/core/status.py:106-119`）——**单一来源**，Win 侧也走这条。
- 状态值全集与别名：`pilotstd/core/status.py:42-50`（9 值：现行/即将实施/废止/已废止/被代替/作废/过期/待确认/未知）。

**差距/缺陷**

1. **着色映射缺 2 态**：`query_flow_engine.py:24-34` 的 `_STATUS_COLOR_MAP` 只有 6 键，
   不含 `Status.SUPERSEDED`（被代替）与 `Status.EXPIRED`（过期）⇒ 这两类行不着红；
   `_query_ops.py:47-63` 的重复实现同样缺（Web 的 `web/src/utils/stdStatus.ts:24-41` 覆盖 8 键、
   `superseded/expired → danger`）。**同类问题**：`archive_flow_engine.determine_status_label:37-48`
   把 `UPCOMING/EXPIRED/UNKNOWN` 一律归"现行"（当前因 BUG-1 不可达，见 §九）。
2. **"即将实施/未知"统计桶问题在 Win 无镜像**：Web 0.209.3（`CHANGELOG.md:972`）拆出「即将实施」桶、
   2026-11-25 状态口径批次又修了 `unknown` 显式分桶（`docs/onboarding/08-known-boundaries.md:765-775`）；
   Win **没有统计/仪表盘页面**（无 stats 视图，`get_pipeline_stats` 仅测试用：`_actions_ops.py:20-37`），
   因此该缺陷在 Win 表现为"根本没有状态分布可看"，而不是"桶分错"。
3. **重复中文映射表**：`query_summary_flow_engine.py:19-28` 的 `STATUS_LABEL_MAP` 是 `stage_status/match_status`
   的中文硬编码（非 `Status` 值），与 i18n 体系割裂。

### 3.2 下载/归档 12 态 + `reason_code` + 批级 `partial`：Win 全链路未接线

**Web（0.243 批次 3，已落地）**

- 12 态状态机：`pilotstd/task/item_status.py:22-47`（pending/querying/found/not_found/downloading/downloaded/
  normalizing/normalized/archiving/archived/failed/skipped）；18 类失败机器键同文件。
- 存储与 API：`pilotstd/task/pipeline_items.py:83+`（`PipelineItemStore`）、`GET /api/pipeline/{run_id}/items`
  （`docker/api/tasks.py:306`）；写入点 5 处：`docker/api/scan.py:145`、`docker/api/query.py:110,123`、
  `docker/api/download.py:212,219`、`docker/api/normalize.py:111,128,146`、`docker/api/archive.py:117,166,187`
  （统一经 `docker/api/_pipeline.py:43-58`）。
- 批级 partial：`docker/api/_pipeline.py:75-90`（`completed/partial/failed`）+
  `docs/reference/download-pipeline.md:825-836`。
- 前端：`web/src/views/DownloadQueue.vue:126-144`（展开行逐条：标准号/名称/状态/`reason_code`/错误原文）；
  `web/src/views/TaskView/PipelineItemsTable.vue`、`PipelineBatchSummary.vue`。

**Win（现状）**

- 下载：`manager.download_stream`（`pilotstd/manager/facade/_download.py:100-191`）逐条回调只映射 3 种文本
  （`已下载/下载失败/采标受限`，`:148-156`），**丢弃 `DownloadTask.reason_code`**（该字段由共享
  `pilotstd/download/failures.py:38-58,163-165` 打标并持久化到 task_store）。UI 汇总用总数减法推失败数
  （`pilotstd/ui/core/handlers/_download.py:287-321`），无逐条原因、无 partial。
- 归档：`ArchiveWorker` 只收 `(idx,status)` 文本（`pilotstd/ui/workers/archive.py:85-95`），
  且 `archive_standards()` 已不再回调（BUG-1）；`organizer.organize()` 产出的结构化 `result["items"]`
  （`pilotstd/manager/organize/organizer.py:142-150`，含 `outcome/status/reason_code/reason`）Win 完全不消费。
- 下载队列页：**不存在**（`pilotstd/ui/pages/` 仅 rules/settings/task 三个 page 模块）。
- 本地 DB 实际有数据：下载 task 持久化经 `pilotstd/download/task_store.py:50`（含 `reason_code`）；
  v80/v81 迁移随共享 core 在 Win 启动时执行（`pilotstd/core/db/database.py:36,200` 的 `_run_migrations`），
  `pipeline_items`/`pipeline_runs` 表在本地存在但 Win 业务链从不写入（写入点全在 `docker/api/`）
  ⇒ **表空、UI 无入口**。
- Win 有一键管线：`AutoWorker.auto_run_stream`（`pilotstd/ui/workers/auto.py:56-68`）→ 共享
  `_auto.py:66-115` **已写 `pipeline_runs` + `stage_metrics`**（T-02 收益 Win 实际拿到了数据），
  但 Win 无一页读它。

### 3.3 任务执行历史（0.244 新列）：Win 任务中心只读本地 `task_queue`

| 维度 | Win | Web |
|---|---|---|
| 数据源 | 本地 `task_queue`（`pilotstd/task/queue.py`，`TaskInfo` 仅 total/completed/failed + error_log，`pilotstd/task/models.py:66-85`） | `task_execution_history`（v78/v81，counts/reason_code/summary/partial）+ 管道 `pipeline_runs` |
| 页面 | 任务中心 5 列（业务/状态/结果/时间/提示）+ 明细文本框（`pilotstd/ui/pages/task_page.py:96-198`） | `/monitor/tasks`（`web/src/router.ts:113`）+ `MonitorTasksView.vue` + `PipelineRunsPanel.vue` |
| 结果语义 | `result_summary` 用 `total - completed - failed` 推 skipped（`task_page.py:66-77`）；查询任务 `_register_task("查询", total, total)` 恒"全成功"（`_query_summary.py:328`） | `success/partial/failed/skipped/unknown` 归一（`pilotstd/monitor/task_runs.py:25-69`），计数/原因/摘要逐行 |
| 失败原因 | 只有 `error_log` 原文 | `reason_code` + `message_key` + 脱敏 `error_summary`（`docker/api/monitor.py:384-405`，0.244 脱敏） |
| 链路 | 无 | 最近批处理 run 终态/来源/总耗时/阶段链 + 每阶段耗时/计数（`PipelineRunsPanel.vue:28-55`） |
| 历史写入 | 无（`task_execution_history` 只在 Docker 调度器/维护 ops 写入，`pilotstd/core/task_history.py`） | 已有 |

> 注：Win 的 `task_queue` 与 Web 的 `task_execution_history` 是**两套模型**（本地 UI 任务 vs 服务端调度历史），
> 不要求合并；但 Win 需要"可比"的 counts/reason/partial 语义，可复用 `pilotstd/core/task_reason.py`
> 与 `pilotstd/core/task_status.py:56-145`（`mark_task_counts/partial/failed`）。

---

## 四、轴 3：UI/UX 一致性

### 4.1 Design System：令牌同源已达成，但**全局 QSS 仍是第二份色值真相 + 四主题漂移**

**已达成（阶段一~三）**

- 唯一数据源：`web/src/styles/design-tokens.css`（尺度/圆角/字重/行高）+ `web/src/config/themes.ts`（四主题色）；
  Win 产物 `pilotstd/ui/tokens_generated.py:1-6` 由 `scripts/gen_win_tokens.py` 生成，
  实测 `--check` PASS（70 令牌 / 4 主题逐字节一致）。
- 组件封装：`BaseButton/BaseTable/BaseDialog/BaseInput` 样式全部取令牌（`base_button.py:7,57-109`、
  `base_table.py:57,194-269` 等）；Web 侧 App* 组件同名语义（`web/src/components/ui/App*.vue`）。
- 替换面：`docs/reference/ui-system.md:239-251` 记录 Win `QPushButton` 46 处 → `BaseButton` 0。

**未收口（差距）**

1. **全局 QSS 是手写第二真相**：`pilotstd/ui/themes.py:14-103` 的 `COLOR_SCHEMES`（经典白/暗夜黑/护眼绿/科技蓝）
   与 `tokens_generated.THEME_COLORS`（light/dark/green/blue）**不是同一份数据**，且已实测漂移：

   | 键 | Win `themes.py`（经典白） | Web `themes.ts` light | 漂移 |
   |---|---|---|---|
   | primary | `#6366f1`（:25） | `#5c5ef2`（:78） | 是 |
   | primaryFill | 无（用渐变 `#818cf8→#6366f1`，:141-142） | `#4f46e5`（:80） | 是 |
   | 暗夜黑 primary | `#6366f1`（:47） | dark `#818cf8`（:128） | 是 |
   | 护眼绿 primary | `#22c55e`（:69） | green `#15803d`（:178） | 是 |
   | 护眼绿 disabled | bg `#bbf7d0` / text `#86efac`（:75-76） | `#dcfce7` / `#4d7c5f` | 是 |
   | 科技蓝 border | `#1e293b`（:89） | blue `#334155` | 是 |

   `docs/reference/ui-system.md:17` 与 `docs/onboarding/08-known-boundaries.md:736-748` 都已明确记录
   "`themes.py COLOR_SCHEMES` 是第二份色值真相、有漂移风险"，但阶段一未迁移。
2. **DS 控件不跟随主题（真实 bug，见 §九 BUG-2）**：`Base*` 的 `theme` 参数默认 `"light"`
   （`base_button.py:42`、`base_table.py:182`、`base_dialog.py:110`、`base_input.py:90,183`），
   全仓 `pilotstd/ui` 内 **零调用点** 传 `theme=`（`grep -n "theme=" -- pilotstd/ui` 无命中）；
   `_apply_theme()` 只应用全局 QSS（`_theme_ops.py:40-46`）。
   ⇒ 切到暗夜黑/护眼绿/科技蓝后，窗口是深色、但按钮/表格/弹窗/输入框仍是浅色（控件级 QSS 优先于应用级）。
3. **对比度棘轮**：08 #30 已登记 Win 禁用态对比度 light 2.08 / dark 2.96 / blue 1.93，均 < 3:1，
   属已登记例外（`DISABLED_CONTRAST_EXEMPT`），本次不要求 Win 单独改进（要改须四主题 + 重生成令牌）。
4. **样式值未全部令牌化**：全局 QSS 用 `pt` 字号（`themes.py:114,194,207,222`）与 Web 令牌 `px` 混用；
   菜单/工具栏 padding、圆角仍是手写字面量（`:119-160`），与 UI 规范 §三/§四的"禁止字面量"目标不一致。

### 4.2 微交互：Win 有"基础三件套"，缺"组件化反馈"

| 微交互 | Win 现状（文件证据） | Web 对照 |
|---|---|---|
| 加载/进度 | 统一进度管道（缓动+防抖）：`pilotstd/ui/core/unified_progress.py:18-31`；主窗口进度条 | `AppLoading`（含 skeleton 变体，`RecentAnnounceCard.vue:82`） |
| 骨架屏 | **无**（grep `skeleton` in `pilotstd/ui` 零命中） | `web/src/components/ui/AppLoading.vue` + StatsCard 骨架 |
| In-app Toast | **无**（只有系统托盘 `QSystemTrayIcon.showMessage`，`platform/notify.py:58-92`） | `web/src/components/ui/AppToast.vue` |
| 确认/错误弹窗 | `QMessageBox` 直调 + `BaseDialog`（`_dialog_ops.py:29-102`）；错误文案 `format_ui_error`（`errors.py:9-23`） | `AppConfirmDialog` / `Message` / `notify.error` |
| 空状态 | **无组件**（表格空=空表格；文件树空=空树） | `AggregateEmptyState.vue`、`RecentAnnounceCard` 空态、`NotificationBell` 空态 |
| 禁用/加载态 | 有（`_set_toolbar_enabled`/`_update_button_states`，`_actions_ops.py:70-114`；`BaseButton:disabled` QSS） | AppButton `loading`/`disabled` |
| 长文本截断 | 表格列宽固定 + Qt 默认省略；**无单元格 tooltip**（grep `setToolTip` 仅菜单/托盘/按钮，无表格项） | CSS ellipsis + `title` 悬浮全文（`NotificationLogsView.vue:323`、`<Column>` 摘要列） |

### 4.3 可访问性 / DPI / 长文本 / i18n

| 维度 | Win | Web |
|---|---|---|
| a11y | **无** `setAccessibleName/Description`（全仓 grep 零命中）；`setToolTip` 只覆盖菜单/按钮/托盘（如 `base_dialog.py:170` 关闭按钮），不覆盖表格内容；无对比度测试 | 组件透传 `aria-*`（`AppButton.vue` 契约，ui-system §6.1）；`web/src/a11y-contrast.test.ts` 锁对比度；focus-ring 令牌 |
| DPI | 无显式缩放策略（`_run_main.py:23-24` 仅 `QApplication(sys.argv)`；无 `HighDpiScaleFactorRoundingPolicy`/缩放属性）；Qt6 默认按系统缩放 | 浏览器/视口自适应 |
| 长文本 | 表格靠列宽省略、无全文回显（见 4.2） | ellipsis + 悬浮全文 + 详情弹窗 |
| i18n | 三语键数一致（1016×3：`pilotstd/i18n/{zh_CN,zh_TW,en}.json`）；但 **338 处硬编码中文**分布在 50 个 UI 文件（`scripts/i18n_hardcoded_python_baseline.json`，属于基线存量、门禁只拦新增）；主题下拉/通知设置/导出对话框等仍写死中文（`_settings.py:230-232,282-310`、`dialogs.py:50-58`、`_export_ops.py:121`、`_actions_ops.py:166`） | 1225×3 键；ESLint/G-055/i18n 门禁更严；**与 Win 的键命名空间不共用**（`pilotstd/i18n` vs `web/src/locales`，两套文件） |

> **顺带事实**：Win 的字体/文案在 en/zh_TW 下会混入中文（上述硬编码点），这是"三语支持"的实际缺口；
> 但按 G-047 基线，属于存量而非本轮新增，建议在 B5 做一次"Win i18n 清账"（逐条补 key 或加 `i18n-allow` 理由）。

---

## 五、轴 4：可观测与维护

### 5.1 Web 已有 / Win 缺口一览

| 能力 | Web 证据 | Win |
|---|---|---|
| 任务监控（含链路） | `/monitor/tasks`（`web/src/router.ts:113`）；`MonitorTasksView.vue`；`PipelineRunsPanel.vue:28-55`；API `GET /api/monitor/task-runs`（`docker/api/monitor.py:384`）、`GET /api/monitor/pipeline-runs`（`docker/api/_monitor_pipeline.py:242/266`） | 无（任务中心只读 `task_queue`） |
| 通知日志摘要列 | 0.233：`CHANGELOG.md:595-598`；`NotificationLogsView.vue:155-162` | 无 |
| 维护 ops（dry-run token/apply） | `pilotstd/monitor/maintenance_ops.py:82-458`；`docker/api/maintenance.py:288-308`；`MaintenanceOpsCard.vue:5-9,98-113,150-190` | 无（`git grep maintenance -- pilotstd/ui` 零命中） |
| 下载队列逐条 | `DownloadQueue.vue:126-144` | 无页面 |
| 查询历史 | `/query-history`（`web/src/router.ts:120`） | 无 |
| 审计日志 | 后端 `pilotstd/core/audit.py:26-54`（`write_audit/read_audit`）；维护 apply 落审计 | Win **不写审计**（`git grep write_audit -- pilotstd/ui` 零命中） |
| 应用日志 | `/api/logs`（`docker/api/logs.py:89`）、`/api/admin/logs/app`（`:149`）、轮转（`:358-367`）；前端 `web/src/components/LogBar.vue` | 有：`logs/app.log`（`pilotstd/core/logger.py:131` 轮转）+ 右侧日志面板（`_ui_setup_ops.py:311-331`） |
| 诊断导出 | 无统一"诊断包"入口（日志靠 admin API） | 有：`_on_export_diag`（`_export_ops.py:115-147`）：配置 7 键 + 工作区状态 + 内存日志 → 单个 `.log` |
| 数据修复（dry-run/apply） | 维护框架 + Web 卡片 | 无（只能手写 SQL） |

### 5.2 Win 日志/诊断 vs Web 审计的差距

- Win 的诊断导出是**进程内快照**：只有配置白名单 7 键 + 工作区行数/隐藏列 + 当前日志面板文本
  （`_export_ops.py:126-147`），**不含**通知日志、任务历史、失败原因统计、DB schema 版本、审计。
- Web 的可观测分布在：`/api/logs`（应用日志流）、`/api/notification/logs`（业务事件 + 级别 + 失败明细）、
  `/api/monitor/*`（任务/链路/健康）、`audit_logs`（写操作审计）。
- 结论：**不是"Win 没有日志"**，而是"Win 的诊断不覆盖业务事实"；一旦用户报"归档失败/查询失败"，
  现有诊断包无法回答"哪一条、为什么、现在什么状态"（这正是 B3/B4 要补的）。
- 可复用：`notification_mgr.ops.get_logs`（`_manager_ops.py:220-240`）、`pilotstd/core/audit.read_audit:54`、
  `pilotstd/core/task_history.get_task_history:171`、`pilotstd/monitor/task_runs.py:25-69` 均可直接读本地 DB。

### 5.3 现成可复用接口清单（Win 现代化"不复刻"依据）

| 需求 | 共享实现（Win 可直接引用） | 备注 |
|---|---|---|
| 聚合搜索 | `pilotstd/query/aggregation.py:102-115,346-360`；输入/统计/明细 `aggregation_input.py` | 需把 `docker/api/query_aggregate.py:117-146` 的构造上提为共享 factory |
| 查询结果四分类 | `pilotstd/query/models.py:15-23,53-61,69-88,91-136`；元数据回填 `pilotstd/query/result_meta.py` | 数据已到 Win，只差 UI 消费 |
| 逐条 12 态 | `pilotstd/task/item_status.py:22-47`；`PipelineItemStore`（`pilotstd/task/pipeline_items.py:83+`） | 需要 Win 侧新增写点（best-effort、不阻断主链） |
| 管道链路 | `PipelineRunStore`（`pilotstd/task/pipeline_store.py:50+`，含 `list_runs:298`）；指标封装 `pilotstd/task/pipeline_metrics.py:27-147` | Win `auto_run_stream` **已在写**；缺"读 + 展示"；`pipeline_store` 未进门面白名单（`facade/_base.py:46-57`），需加门面方法 |
| 任务历史/原因/脱敏 | `pilotstd/core/task_status.py:56-145,318`；`pilotstd/core/task_reason.py:157-177`；`pilotstd/monitor/task_runs.py:25-69` | 可用于 Win 任务中心"计数/原因/partial" |
| 下载失败原因 | `pilotstd/download/failures.py:38-58,163-165`、`pilotstd/download/task_store.py:50` | Win 本地 `task_queue/task_store` 已有 `reason_code` |
| 通知日志/详情 | `notification_mgr.ops.get_logs`（`_manager_ops.py:220-240`）、`get_log_diagnostics`（`:272`） | 纯本地可做 |
| 维护 ops | `pilotstd/monitor/maintenance_ops.py:127-458`（注册表/dry_run/apply/审计/备份/任务历史） | 传本地 `db_path` 即可；已在包内注册 `data_repair`（`:454`） |
| 本地库信息 | `Database`/`pilotstd/core/db`（v81 迁移随 Win 启动执行） | 表结构已具备 |

---

## 六、能力矩阵（功能 × Win 状态 × Web 状态 × 差距）

> ✅ 有且对齐（同源/同语义）；🟡 部分/降级；🔴 缺失；⚙️ 共享层已具备但 Win 未消费。
> 差距等级：`P0/P1/P2` 同 §0.2。

| # | 功能 | Win 状态 | Web 状态 | 差距 |
|---|---|---|---|---|
| 1 | 标准号批量查询（扫描/CSV 输入） | ✅ 有（单机链路） | ✅ 五段式 `/task` | — |
| 2 | 查询结果四分类（matched/not_found/unrecognized/site_failed） | 🔴 不展示；site_failed 混入待确认 | ✅ 契约+通知+待确认页+名称引导 | **P0** |
| 3 | 输入容错（名称+编号/噪声/全角） | 🔴 解析链未接 0.241 容错 | ✅ 0.240/0.241 | **P1** |
| 4 | 纯名称/关键词查询 | 🔴 无入口 | ✅ `/aggregate`（唯一入口） | **P1** |
| 5 | 聚合搜索（形态/逐站明细/空归因/内联下载） | 🔴 无入口（共享服务可用） | ✅ 全量 | **P1** |
| 6 | 名称搜索引导深链 | 🔴 无 | ✅ `NameSearchGuidance` + `/aggregate?q=` | **P1** |
| 7 | 待确认查询（站点选择/逐行状态） | 🟡 有对话框与站点选择；无逐行 line_no/result_kind | ✅ Q-08 逐行 | **P1** |
| 8 | 通知级别/标题/正文契约 | ✅ 共享构建器（自动一致） | ✅ | — |
| 9 | 通知错误脱敏 | ✅ 共享 `_redact` 出口 | ✅ | — |
| 10 | 通知历史/详情/未读/失败明细 | 🔴 只有托盘气泡（120 字截断） | ✅ 通知日志页 + 摘要列 + 详情 | **P1** |
| 11 | 通知渠道配置/测试发送 | 🔴 仅本地聚合开关 | ✅ 设置页 + test API | **P2** |
| 12 | 状态字典单一来源 | 🟡 用 `Status`，但着色缺 2 态、重复映射 | ✅ `stdStatus.ts` 8 键 + `status_key` | **P2** |
| 13 | 状态统计/仪表盘（即将实施/未知桶） | 🔴 无统计页 | ✅ 首页/StatsCard（0.209.3/11-25 修） | **P1**（能力缺口非缺陷） |
| 14 | 下载逐条 12 态 | 🔴 3 种文本 | ✅ `pipeline_items` | **P0** |
| 15 | `reason_code` 失败分类 | 🟡 数据层有（task_store）、UI 不显示 | ✅ 前端 `failureReason.ts` | **P1** |
| 16 | 批级 `partial` | 🔴 无（恒成功/失败） | ✅ | **P0** |
| 17 | 归档逐条结构（items/outcome/reason） | 🔴 且 on_result 失效（BUG-1） | ✅ D-06 | **P0** |
| 18 | 下载队列页 | 🔴 无页面 | ✅ `/download-queue` | **P1** |
| 19 | 任务执行历史 counts/reason/partial | 🔴 无（自建 `task_queue` 5 列） | ✅ 0.244 | **P1** |
| 20 | 管道链路指标（stage_metrics） | 🔴 数据已写、UI 不读 | ✅ `PipelineRunsPanel` | **P1** |
| 21 | 维护 ops（dry-run/apply/审计/备份） | 🔴 无入口（共享框架可用） | ✅ 0.236 | **P1** |
| 22 | 审计日志 | 🔴 Win 不写不读 | ✅ 后端 `audit_logs` | **P2** |
| 23 | 应用日志 + 诊断导出 | ✅ 日志面板 + 诊断导出（不含业务事实） | ✅ `/api/logs` + 轮转 + `LogBar` | **P2** |
| 24 | 查询历史 | 🔴 无（仅项目文件保存） | ✅ `/query-history` | **P2** |
| 25 | 收藏/公告/质量/备份/系统资源/调度器视图 | 🔴 无独立视图（Win 有公告抓取/对账按钮，`_announce.py`；无收藏/质量/备份/调度器/资源页） | ✅ 各自视图 | **P2**（按需） |
| 26 | DS 令牌同源 | ✅ `tokens_generated.py` 已同源 | ✅ 唯一源 | — |
| 27 | 全局 QSS/四主题一致 | 🔴 第二份色值真相 + 漂移 | ✅ themes.ts + 对比度测试 | **P1** |
| 28 | 四主题下 DS 控件跟随 | 🔴 恒 light（BUG-2） | ✅ `applyThemeToDom` | **P1** |
| 29 | 微交互（Toast/骨架/空态/内联错误） | 🟡 进度条/弹窗/托盘，缺组件化 | ✅ App* 组件 | **P2** |
| 30 | a11y（无障碍名/对比度） | 🔴 无 | ✅ aria/对比度测试 | **P2** |
| 31 | i18n 三语完整 | 🟡 键数一致，338 处硬编码中文存量 | ✅ 1225×3 | **P2** |
| 32 | 取消/中断 | 🟡 有协作式中断（`check_stop → WorkerAborted`，`docs/onboarding/08-known-boundaries.md:544`）；但停止入口/阶段边界语义未与 Web 对齐 | ✅ `/task` 停止按钮 + 阶段边界协作式停止（08 #15） | 各有短长（Win 不是"没有"，但未产品化到与 Web 同级） |

---

## 七、建议的 Win 现代化"小战役"拆分

**总原则（约束）**

1. **复用共享后端优先**：所有语义/契约/状态机/聚合/维护框架都已在 `pilotstd/` 共享包，Win 只做
   "入口 + 展示 + 接线"，**不重复实现**（禁止第二条状态字典、第二套原因映射、第二套聚合算法）。
2. **单机架构不破**：Win 进程内 `StandardManager` + 本地 SQLite 的定位不变（`docs/onboarding/03-architecture.md:307-316`）；
   不为了对齐 Web 而引入 Win→FastAPI 客户端（除非用户另立决策，见 §八）。
3. **每批独立可发布、可回滚**：小 PR、每批单独验收，不一次性大改 UI。
4. **测试先于接线**：涉及四分类/逐条状态/任务指标的新 UI 消费，须先加契约测试（GUI 单测用 mock manager 时
   **不得用"替身自己回调"掩盖真实契约**——BUG-1 就是这样漏的，见 `tests/gui/test_archive_worker.py:29-50`）。

### 批次 B0（先修真实 bug，1~2 天，独立小 PR）

- **范围**：§九 的 BUG-1（归档 on_result 失效）、BUG-2（DS 控件主题不跟随）、BUG-3（着色缺 2 态）、
  BUG-4（任务中心归档标签错）、BUG-5（下载汇总把跳过当失败）。
- **依赖**：无（可立即做）。
- **风险**：BUG-1 修复点选在 `archive_standards`（回放 `result["items"]` → `on_result(i,status)`）或 Win 侧改读
  `result` 返回值；前者对所有端（CLI/Win）契约更一致，建议前者 + 补测试。
- **验收**：`pytest tests/gui/test_archive_worker.py tests/unit/manager/organize/ -q` 新增"真实 facade 契约"用例；
  手工：Win 归档 1 个文件，表格状态变"已归档"、汇总显示 1/0；切暗夜黑后按钮/表格为深色。

### 批次 B1（查询语义对齐：四分类 + 输入容错 + 名称引导提示）「P0」

- **范围**：
  1. Win 结果表增加"结果分类/失败原因"展示（新增列或工作状态文本分级：命中/未收录/未识别/站点失败），
     数据源 `QueryResult.resolved_kind()` + `input_kind/raw_input`（共享已回填）；
  2. 查询汇总弹窗 7 桶改为"四分类计数 + 可点明细"：成功 M / 未收录 U / 未识别 K / 站点失败 F；
     站点失败单列并附原因（`error_message` 经 `format_ui_error` 脱敏）；
  3. 纯名称/未识别输入的处理：Win 无输入框入口时，先做"扫描/CSV 不可解析行的名称引导提示"
     （复制 Web `query.result.guidance.name_search` i18n 文案 + 建议"使用聚合搜索"，B2 前作为文字提示）；
  4. 把 0.241 三级容错接入 Win 解析链：`StandardParser.parse` 失败后调用
     `pilotstd.core.query_input.extract_std_number_candidates`（唯一实现）再走 `parser`，或在
     `parse_standard_number` 门面内做同样兜底；★ 注意这是**共享层改动**，需按 G-031 同步
     `docs/architecture/modules/manager.md`（`pilotstd/manager/`）+ `parser` 映射文档
     （`pilotstd/scan/parser/`；CI 两套映射表 `check_g_031_docs_sync.py` 与
     `check_module_doc_mappings.py` 都要满足）并跑 parser/scan/announce 回归。
- **依赖**：无（共享字段已就绪）。
- **风险**：G-010（`_query.py` 396 行、`_query_summary.py` 345 行，均在警告档，新增代码宜落新组件文件）；
  i18n 新键三语（G-047）；不要改动 `pilotstd/query/` 契约。
- **验收**：GUI 新用例覆盖四分类 4 行展示 + 站点失败不落待确认 + 混合输入解析成功；
  `pytest tests/gui -q` 全绿；手工用 `TSG 气瓶安全技术规程 23-2021` 文件名扫描 → 命中。

### 批次 B2（聚合搜索 Win 窗口 + 名称查询入口）「P1」

- **范围**：
  1. 把 `docker/api/query_aggregate.py:117-146` 的 `_build_service` 上提为共享
     `pilotstd/query/aggregate_service_factory.py`（或 `StandardManager` 门面方法），Win 直接复用；
  2. 新增 Win 聚合搜索对话框（PyQt6，QThread 执行 `AggregationService.search`，沿用 12s 预算）：
     搜索框 + 形态提示、合并列表/按站点分组、逐站 `sites_detail` 展开（失败分类/脱敏错误）、
     空结果归因（`reason`：not_found_any / all_sites_failed / partial_sites_failed）、条目标记
     可下载/需 hcno（复用 `pilotstd/download/capability_service`）；
  3. 名称引导打通：B1 的文字提示升级为"打开聚合搜索并用原文预填"（等价 Web `/aggregate?q=`）。
- **依赖**：B1 的结果语义；共享 factory 需 `docker/api/query_aggregate.py` 使用新 factory（否则两份构造逻辑）。
- **风险**：并发/超时/站点失败隔离（沿用 `AggregationService` 既有预算与隔离，不自建）；
  Web 的 `GET /api/query/aggregate` 契约不变；Win 端网络异常弹窗须脱敏。
- **验收**：Win 新 GUI 用例（mock `AggregationService`：形态/分组/失败归因/空态/内联能力字段）；
  手工对 2~3 个真实站点检索 + 关配置时提示（对齐 Web 409 语义：Win 本地配置关闭则禁用入口）。

### 批次 B3（逐条状态 + 任务中心/链路 + 下载队列）「P0/P1」

- **范围**：
  1. Win 写入链接线（best-effort，失败只记日志、不阻断）：`ScanWorker/QueryWorker/DownloadWorker/ArchiveWorker`
     在阶段前后调用共享 `PipelineItemStore.mark`（12 态 + `reason_code`）与 `PipelineRunStore`
     （手动批次可建 run；`auto_run_stream` 已有 run 直接读）；先落"下载/归档"两段高频链路，再补 scan/query；
  2. 任务中心重做：显示 counts（processed/succeeded/failed/skipped）、`result` 归一
     （success/partial/failed/skipped）、`reason_code` 三语文案 + 脱敏摘要；新增"最近批处理链路"页签，
     数据源 `mgr._core.pipeline_store.list_runs()`（需在门面加方法/白名单，`facade/_base.py:46-57`）；
  3. 新增 Win 下载队列页（工作区右侧页签或对话框）：逐条状态、失败原因、批级 partial 提示、展开明细，
     对齐 `DownloadQueue.vue:126-144` 的信息密度。
- **依赖**：B0（归档契约修复）；共享 store 暴露；v80/v81 迁移已在本地库执行。
- **风险**：G-010（`task_page.py` 目前 227 行，未到 400 警告档；建议新增 `pages/download_queue_page.py` 并用新组件承接）；
  写入性能（batch mark 一次事务，沿用 `mark_many`）；本地 DB 无并发压力（单用户）。
- **验收**：Win 本地跑一次 auto + 一次手动下载/归档后，`pipeline_items` 有行且 12 态分布正确、
  任务中心显示 partial/原因、下载队列页可见逐条失败原因；守卫用例保证"store 不可用不阻断主链"。

### 批次 B4（通知日志 + 维护 ops + 诊断增强）「P1」

- **范围**：
  1. Win 通知日志窗口：`notification_mgr.ops.get_logs(...)` 分页/级别/状态/时间筛选 + 详情（blocks/失败明细），
     对齐 `NotificationLogsView.vue` 的信息密度；未读角标可后续；
  2. Win 维护 ops 窗口：复用 `pilotstd/monitor/maintenance_ops.py`（`list_op_views/dry_run/apply`），
     展示计划计数 + 二次确认 + `plan_token` 回传；apply 前自动备份/审计/任务历史由共享框架完成；
  3. 诊断导出增强：追加最近 N 条通知日志、任务历史/链路摘要、DB schema 版本/健康信息（只读）。
- **依赖**：B3（任务历史写入）建议先于本批；通知日志不依赖。
- **风险**：维护 apply 是写操作——Win 单机也必须保留"备份 + 审计 + 计划重算"包络（共享框架已实现，
  Win 不得绕过）；UI 需二次确认。
- **验收**：dry-run 不改库（对比 apply 前后计数）；apply 产生 `MAINTENANCE_OP_APPLY` 审计 + 任务历史行；
  通知日志窗口可查到 B1~B3 产生的事件（含 level/正文摘要）。

### 批次 B5（DS 收口 + 微交互 + i18n/a11y）「P1/P2」

- **范围**：
  1. 全局 QSS 由 `tokens_generated.THEME_COLORS` 生成（消灭 `themes.py COLOR_SCHEMES` 第二真相）；
     `apply_theme` 同时把当前主题下发给所有 `Base*` 控件（或引入 `ThemeManager` 订阅）；
  2. 微交互组件：`Toast`（替代部分托盘气泡）、`Skeleton`/`EmptyState`（表格/文件树空态）、
     内联错误条（任务/查询失败原因）；长文本 toast/单元格 `setToolTip` 全量全文；
  3. i18n 清账：338 处硬编码中文逐条补键或登记 `# i18n-allow` 理由（含主题下拉、通知设置、导出对话框）；
  4. a11y：关键控件 `setAccessibleName`、表格可访问描述、对比度测试（复用 `design-tokens.test.ts` 口径，
     在 GUI 侧新增静态断言）；DPI：显式 `HighDpiScaleFactorRoundingPolicy`（四主题截图验收）。
- **依赖**：B0（主题跟随 bug 先修）；四主题对比度属 08 #30 已登记例外，若要改进需与 Web 令牌同批（跨端）。
- **风险**：G-055/令牌同步（`test_win_tokens_sync.py`、`gen_win_tokens.py --check` 会红）；视觉回归面广，
  需要四主题截图对比；不要改 Web 令牌取值（会连带 8 项契约）。
- **验收**：`python scripts/gen_win_tokens.py --check` PASS；四主题手测截图无割裂；新 GUI 用例覆盖
  Toast/EmptyState/主题跟随；i18n 基线不新增。

### 批次依赖图（文字版）

```
B0（bug 热修）──▶ B5（DS/微交互/a11y）
   │
   ├──▶ B1（查询四分类/容错）──▶ B2（聚合搜索/名称入口）
   │
   └──▶ B3（逐条状态/任务链路/下载队列）──▶ B4（通知日志/维护 ops/诊断）
```

关键路径：`B0 → B1 → B2` 与 `B0 → B3 → B4` 两条并行；B5 可与 B1/B3 并行（改的是表现层，冲突面在
`pilotstd/ui/themes.py`/`widgets/`，需在任务卡里标注写范围）。

---

## 八、明确"不做 / 暂缓"项与理由

| 项 | 决定 | 理由 |
|---|---|---|
| 把 Win 改成内嵌 WebView / Electron 壳 | **不做** | Win 的定位是离线单机（本地 SQLite + 本地文件库），Web 依赖 FastAPI/鉴权/多用户；融合会把部署复杂度转嫁给桌面用户（`docs/onboarding/03-architecture.md:307-316`） |
| Win 增加 HTTP API 客户端连远端 Docker | **暂缓（需用户决策）** | 当前 Win 无任何 API 客户端；若做，要新增鉴权/离线降级/数据一致策略，属架构决策（建议另立 ADR，而不是塞进"对齐"战役） |
| 把 Web 23 个视图全部搬到 Win | **不做** | 收藏/公告详情/质量/备份/系统资源/调度器/查询历史等在 Win 使用频次低；Win 优先补"查询/下载/归档/任务/通知"5 个高频面即可覆盖 80% 价值 |
| 重写通知构建器/聚合器/级别矩阵 | **不做** | 共享 `core/notification/` 已两端一致（§2.4）；Win 只补展示层 |
| 新建 Win 专用状态字典/原因映射 | **不做** | 必须复用 `status.py`/`item_status.py`/`failures.py`/`task_reason.py`（单一事实源） |
| 在 Win 复刻 Web 的四主题对比度改造 | **暂缓** | 08 #30 已登记 Win 禁用态对比度棘轮；改令牌需四主题 + 两岸同批，属"令牌决策"而非本战役范围 |
| Win 多用户/权限/账号 | **不做** | 桌面单用户模式（代码注释多处 `user_id 固定 1`，如 `workers/query.py:102-103`） |
| Web 通知日志 `level` 筛选 UI 接线 | **暂缓（Web 自身遗留）** | 0.245 C-01 只做了 API（`docker/api/notification_logs.py:182` + `level` 参数），Web UI 未消费；不属 Win 对齐范围，另开小修 |
| Win 端 i18n 硬编码"一次性清零" | **改为分批** | 338 处存量，风险大；B5 按"用户可见高频"逐批清 |

---

## 九、顺带发现（真实 bug，建议主线另开修复）

> 判定标准：**不是"Win 比 Web 少了某能力"，而是 Win 现有功能行为不正确/契约错位**。
> 每条给出文件:行 + 复现方式 + 建议修法（供主线另开 `fix:` 单，需按 G-013 带测试）。

### BUG-1（P0，Win UI + 共享门面契约）：Win 归档逐条状态与汇总恒为 0/0

- **证据**：
  - `pilotstd/ui/workers/archive.py:107-115` 向 `archive_standards(..., on_result=on_result)` 传逐条回调；
  - `pilotstd/manager/facade/_organize.py:159-210` 的 `archive_standards()` **接收 `on_result` 参数但从不调用**
    （仅有 `organize_stream()` 这个已废弃方法在 `:90-99` 调用）；
  - `pilotstd/ui/core/handlers/_archive.py:266-272` 的 `_handle_archive_completed()` 从 `self._archive_results`
    计算 saved/skipped，而该列表只由 `on_result` 填充（`_archive.py:226-235`）⇒ 恒为空 ⇒
    `count_archive_results([])` 返回 `(0,0)`（`archive_flow_engine.py:98-104`），归档汇总显示
    "已归档 0 个文件，跳过 0 个"（i18n `msg_save_done`），任务中心记 0/0；
  - 自动管线同样传 `on_result`：`pilotstd/manager/facade/_auto.py:224`；
  - `tests/gui/test_archive_worker.py:29-50` 的 mock manager **自己调用 `on_result`**，掩盖了真实契约（所以 93 例全绿）。
- **复现**：Windows 启动 → 扫描/查询若干标准 → 点「保存到文件夹」→ 选择目标库 → 观察工作表格「工作状态」列
  不变、完成弹窗显示"已归档 0 个文件"（实际文件已移动）；打开任务中心，保存任务显示 0/0。
- **建议修法**：在 `archive_standards()` 内用 `result["items"]`（`organizer.py:142-150` 已产出
  `outcome/status/reason_code`）按下标/标准号回放 `on_result(i, status)`；或让 Win 侧改读返回值并填充结果。
  前者对 CLI/自动管线同样生效，优先。补一个"真实门面契约"用例（不用自回调 mock）。
- **备注**：修复后 `_handle_archive_completed` 里的重复 `upsert_file_index` 与 `determine_status_label`
  状态映射会变成可达代码（见 BUG-6），建议同批删除重复 upsert（organizer 已用 `normalize_status_for_write` 写库）。

### BUG-2（P1，Win UI）：四主题切换后 `Base*` 控件不跟随（暗色主题下仍是浅色）

- **证据**：`pilotstd/ui/widgets/base_button.py:42`、`base_table.py:182`、`base_dialog.py:110`、
  `base_input.py:90,183` 的 `theme` 参数默认 `"light"`，`pilotstd/ui` 全仓无任何调用点传 `theme=`
  （`grep -n "theme=" -- pilotstd/ui` 零命中）；`_apply_theme()` 只 `apply_theme(QApplication.instance(), theme)`
  应用全局 QSS（`_theme_ops.py:40-46`），未回填控件主题；控件级 QSS 优先于应用级 ⇒ 暗夜黑/护眼绿/科技蓝下
  按钮/表格/弹窗/输入框仍用 light 令牌配色。
- **复现**：设置 → 外观 → 切「暗夜黑」→ 主窗口背景变深，但工具栏按钮、中央表格、任务中心表格仍是浅色
  （且浅色表格与深色背景对比强烈）。
- **建议修法**：引入 `theme` 传播（`apply_theme` 遍历 `Base*` 控件重设主题，或控件订阅主题信号）；
  与 B5 同批做全局 QSS 令牌化。

### BUG-3（P2，Win UI）：状态着色映射缺「被代替/过期」两态

- **证据**：`pilotstd/ui/core/handlers/query_flow_engine.py:24-34` 的 `_STATUS_COLOR_MAP` 仅 6 键，
  缺 `Status.SUPERSEDED`（`status.py:46`）与 `Status.EXPIRED`（`:48`）；`_query_ops.py:47-63` 的重复实现同样缺。
  Web 侧 `web/src/utils/stdStatus.ts:24-41` 把 `superseded/expired` 标为 `danger`（红）。
- **复现**：查询一个"被代替/过期"标准，Win 表格"生效状态"列不着红（其他废止类着红）。
- **建议修法**：补齐 2 键（复用 `Status`）；建议顺手把 `_query_ops.py` 的重复映射收敛到 `query_flow_engine`
  （文档 `ui.md:94` 已说明该函数仅供测试）。

### BUG-4（P2，Win UI）：归档任务在任务中心被标成「扫描」

- **证据**：`pilotstd/ui/core/handlers/_archive.py:272` 调 `_register_task("保存", ...)`；`_dialog_ops.py:114-120`
  的 `type_map` 只有 扫描/查询/下载/规范化/过期处理，`"保存"` 不在其中 ⇒ `type_map.get(label, TaskType.SCAN)`
  落为 `SCAN`，任务中心业务名显示"扫描"（`task_page.py:32-38,56-58`）。
- **复现**：归档完成后打开任务中心，最新一条业务名是"扫描"。
- **建议修法**：`type_map` 补 `"保存": TaskType.ORGANIZE`（或把标签统一成"归档"）；顺带把 BUG-1 修复后的
  `total/saved/skipped` 语义对齐 `TaskInfo` 字段。

### BUG-5（P2，Win UI 统计口径）：下载汇总把"已存在跳过/采标"计为失败

- **证据**：`pilotstd/manager/facade/_download.py:148-156` 对 `SKIPPED` 统一返回文本"采标受限"（不区分
  "文件已存在"）；`pilotstd/ui/core/handlers/_download.py:300-317` 只用 `已下载` 判成功、其余全进失败明细，
  `failed_count = total - success_count - too_new_count - skipped_count`（`skipped_set` 只含"入队失败"，
  `_download.py:231-246`），文件已存在被跳过 ⇒ 计入失败；`_register_task` 还把 too_new/skipped 计入 failed
  （`:321`）。Web 侧 0.243 用 `pipeline_items` 的 `skipped/partial` 语义区分。
- **复现**：对已存在于库中的标准再下载一次 → 完成汇总显示"失败 1"（实际是已存在跳过）。
- **建议修法**：`download_stream` 返回结构化结果（或携带 `result.reason_code/status`）而不是纯文本；
  汇总按 success/failed/skipped/partial 分列（与 B3 同批做）。

### BUG-6（P2，潜在/修复 BUG-1 后可达）：Win UI 归档 file_index 状态映射把「即将实施/过期」归为「现行」

- **证据**：`pilotstd/ui/core/handlers/archive_flow_engine.py:37-48` 的 `determine_status_label` 仅处理
  被代替/废止族，其余（含 `UPCOMING/EXPIRED/UNKNOWN`）→ `ACTIVE`；`_archive.py:277-289` 用它写
  `upsert_file_index`。当前因 BUG-1 该分支不可达；且 organizer 自己已用
  `normalize_status_for_write` 正确写库（`organizer.py:374-387`）。
- **建议修法**：修复 BUG-1 时**删除 UI 侧重复 upsert 与 `determine_status_label`**（单一写点归 organizer），
  避免"同一事实两套状态映射"。

### BUG-7（P3，数据口径风险）：Win 单文件扫描即把索引状态写成「现行」

- **证据**：`pilotstd/ui/core/handlers/_scan.py:166-188` 单文件导入成功后立即
  `mgr.upsert_file_index(..., status=Status.ACTIVE.value)`，此时尚未查询有效性；Web 扫描端点不写
  `file_index`（`docker/api/scan.py` 无 `upsert_file_index` 调用）。
- **影响**：扫描了但未查询的文件在索引里被标"现行"；后续归档会以真实状态覆盖，但查询失败/未归档时留下错误状态。
- **建议修法**：扫描阶段只登记路径/编号，不写状态（或写 `UNKNOWN`），待查询/归档回填；需确认 file_index
  消费方是否依赖扫描即写（改前 grep 调用方）。

---

## 十、遗留与下一步

1. **本报告是评估，不是设计定稿**：B1~B5 的范围/风险已给，但具体控件布局、Win 聚合窗口交互、任务中心信息架构
   仍需在批次启动时出《任务包分析》（AGENTS §0.0 六项）。
2. **跨端契约边界**：B1 的解析容错会改共享 `parse_standard_number`/`StandardParser` 入口，属"共享后端"变更，
   必须按 G-031 同步 `docs/architecture/modules/manager.md`/`parser` 相关文档，并跑 CLI/scan/announce 回归。
3. **令牌一致性**：B5 若调整四主题色值，必须 Web + Win 同批（`gen_win_tokens.py --check` +
   `design-tokens.test.ts` + `test_win_tokens_sync.py` 三方锁）。
4. **生产验证**：Win 无生产只读通道，验收以"本地真实批次 + GUI 手工步骤"为准；建议 B3 起步时在
   `docs/onboarding/27-implementation-log.md` 记录可复现的手工矩阵（输入形态 × 状态 × 失败原因）。
5. **Web 侧小遗留**（不计入本战役）：通知日志 `level` 筛选仅 API 未接 UI（0.245 C-01）；
   查询页四分类计数仅在通知/待确认页可见（`TaskView.vue:425-443`）。

---

## 十一、报告收口摘要（一页）

- **文档结构**：§〇 执行摘要/Top10 → §一 口径与证据 → §二~§五 四轴逐项 → §六 能力矩阵（32 行）→
  §七 战役拆分 B0~B5（含依赖图）→ §八 不做/暂缓 → §九 真实 bug 清单（7 条）→ §十 遗留 → 附录 A/B。
- **Top 差距摘要**：①查询四分类不可见（P0）②归档逐条状态/汇总失效（P0，真实 bug）③逐条 12 态/
  reason_code/partial 不可见（P0）④聚合搜索与名称查询无入口（P1）⑤输入容错未覆盖 Win 解析链（P1）
  ⑥任务执行历史/链路指标不可见（P1）⑦通知展示侧颗粒度不足（P1）⑧DS 未收口 + 主题不跟随（P1）
  ⑨维护 ops 无入口（P1）⑩微交互/a11y/i18n 债（P2）。
- **建议首批范围（B0 + B1）**：先修 5 个真实 bug（尤其归档 on_result），再把查询结果四分类与输入容错
  接到 Win UI；这两批不改后端契约（B1 解析容错为共享层小改，需 G-031 文档联动），独立可发布。
- **顺带发现的真实 bug 清单**：BUG-1 归档 on_result 失效（P0）；BUG-2 四主题下 Base* 不跟随（P1）；
  BUG-3 状态着色缺「被代替/过期」（P2）；BUG-4 归档任务被标成「扫描」（P2）；BUG-5 下载汇总把
  跳过当失败（P2）；BUG-6 归档 file_index 状态映射把 即将实施/过期 归为「现行」（P2，修复 BUG-1 后可达）；
  BUG-7 单文件扫描即写 file_index=现行（P3）。

---

## 附录 A：本报告结构索引

| 章节 | 内容 |
|---|---|
| §〇 | 执行摘要 + Top 10 高价值差距 |
| §一 | 评估口径、已查阅文档、只读检查记录 |
| §二 | 轴 1 核心能力（查询四分类/输入形态/聚合/通知） |
| §三 | 轴 2 状态与数据映射（状态字典/12 态/任务历史） |
| §四 | 轴 3 UI/UX（DS/微交互/a11y/DPI/i18n） |
| §五 | 轴 4 可观测与维护（监控/日志/维护 ops/可复用接口） |
| §六 | 能力矩阵（32 行） |
| §七 | 建议战役拆分 B0~B5 + 依赖图 |
| §八 | 不做/暂缓项与理由 |
| §九 | 顺带发现的 7 个真实 bug（含复现） |
| §十 | 遗留与下一步 |
| §十一 | 报告收口摘要（结构/Top 差距/首批范围/bug 清单） |
| 附录 B | 关键实测命令与结果 |

## 附录 B：关键实测命令与结果

```text
# 1) GUI 测试收集（只读）
python -m pytest tests/gui -q --collect-only
=> 1129 tests collected in 3.55s

# 2) 跨端令牌一致性（只读；B5 前置门禁）
python scripts/gen_win_tokens.py --check
=> [PASS] Win 令牌与 Web 源一致（70 个尺度令牌 / 4 个主题）  exit=0

# 3) 归档/查询相关 GUI 套件（只读；注意其 mock 掩盖 BUG-1）
python -m pytest tests/gui/test_archive_worker.py tests/gui/test_archive_flow_engine.py \
                 tests/gui/test_query_flow_engine.py tests/gui/test_query.py -q
=> 93 passed, 2 warnings in 11.69s

# 4) 文档 API 漂移自检（本报告写入后需重跑）
python -m pytest tests/test_check_docs_drift.py -q
=> 6 passed, 2 warnings in 2.72s

# 5) Win 解析链容错实测（只读，关键差距 #5 的证据）
python -c "
from pilotstd.scan.parser import StandardParser
from pilotstd.organizer.industry_lookup import build_code_mapping
from pilotstd.core.std_utils import parse_std_number
p = StandardParser(build_code_mapping())
print(p.parse('TSG 气瓶安全技术规程 23-2021.pdf'))   # => None
print(parse_std_number('TSG 气瓶安全技术规程 23-2021'))  # => {'raw_code': 'TSG', 'number': 23, 'year': 2021, ...}
"
```
