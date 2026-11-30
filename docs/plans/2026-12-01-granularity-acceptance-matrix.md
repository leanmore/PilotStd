# 颗粒度验收矩阵与缺陷清单（2026-12-01）

> **收口状态（2026-12-01，v0.245.0，批次5 C-04）**：31 条缺陷逐条状态/证据/下一步见 **§九**。
> 结论：**代码侧 31/31 闭环**（21 条已修复无待办 / 9 条待生产复核 / 1 条含门禁性遗留）；
> 批次1~4 分别随 0.239~0.243 与 0.244 lane 落地，批次5 随本分支（0.245.0）收口。
> 本文档其余章节保留 2026-12-01 审计当时的**历史快照口径**（缺陷证据/建议修法），不逐句改写。

> 审计 lane：`docs/granularity-audit`（worktree `C:\Temp\wt-granularity`，基于 origin/main=v0.235.0）
> 审计性质：**只读审计 + 只改文档**；不改业务代码（审计期间未改任何 `.py`/前端实现）。
> 数据源：仓库代码（行号基于 v0.235 工作树 HEAD）+ 生产只读日志（`http://192.168.1.18:9028`，
> `notification_log` 近 30 天 + admin 只读 SQL + 只读 API）。
> 生产证据附录：`docs/ops/2026-12-01-production-notification-30d-evidence.md`。

## 〇、口径与约束（先读）

### 0.1 用户判断（本次审计的出发点）

用户的判断不是"缺功能"，而是：**系统各功能都有了，但每个功能的颗粒度/细致程度不够**——
输入形态、状态阶段、结果/失败分类、通知文案细节、测试矩阵覆盖不足。因此本次审计的判据不是
"功能是否 200"，而是：**同一条链路在每类输入/每个阶段/每种结果下，是否都能给出可行动、可统计、
可回归的最小信息单元**。

### 0.2 排期约束（用户 2026-12-01 指示，必须遵守）

> **「优先级只是干事的前后顺序，不是干或不干的评价标准。」**

本文档据此执行：

1. **全量缺陷清单**：每个被确认的缺口都列为**必做项**；不存在"可选/不做/降级/接受现状"分类，
   不以"低优先级"作为不修理由。
2. **P0/P1/P2 只表示排期顺序**（谁先修/谁后修），不代表做或不做。
3. 每条缺陷都必须有：**证据（代码:行 + 生产样本）**、**影响**、**建议修法**、
   **验收标准（可量化）**、**所属批次（顺序）**、**文件冲突点**。
4. 「不修」栏只允许两类：① 证据不足（待验证，列入取证子项后仍需闭环）② 需要用户决策
   （产品取舍）。除此之外一律进修复排期。
5. 批次设计以**最终清零**为目标（见 §四：批次依赖图 + 预计批次数），不是"挑一部分修"。

### 0.3 背景：0.237 / 0.238 lane 已/正在修的项

- **0.237 lane（已合并：PR #98 / commit `cc679ace`，v0.237.0）**：通知级别/文案。
  已修：`batch_query_summary` 级别按失败语义判定（failed>0→warning、全失败→∞/error、正常→info，
  `pending` 不再升级级别）、聚合单条 body 不再用含标题/级别前缀的全渲染、企微文本标题/级别行去重；
  新增 `tests/test_notification_query_level_text.py`（级别矩阵 + 企微精确文本 + 聚合正文）。
  **仍残留**：`failed_items` 仍由生产方硬编码为空列表、正文仍只有 total/pending 无
  found/not_found/failed 计数（本表 Q-04 保留为剩余缺口）、`notification_log` 仍无 level 列（N-01）。
- **0.238 lane（进行中）**：`parse_std_number` 对「名称 + 编号」混输输入返回 `None` 的解析修复。

本文档对相关缺陷**不重复标"未修"**：已被 0.237 修复的条目（N-03）标注 `已修（0.237/PR #98）`
并保留**生产复核**验收子项；仍残留的部分（Q-04）标注 `部分已修（0.237）`，剩余缺口继续排期；
0.238 相关项标注 `已知在修（0.238）`，修完后按本表验收标准复核。

### 0.4 证据等级

| 等级 | 含义 |
|---|---|
| **已确认** | 代码路径可静态定位 + 生产数据有对应样本（或代码字段可直接推出生产可观测结果） |
| **已确认（代码）** | 代码缺陷确定；生产侧因果链尚需一次受控复现（列入批次1取证子项） |
| **待验证** | 生产现象存在，但根因/口径未闭环（列入对应批次的取证子项，验证后按结论修） |
| **已知在修** | 0.237/0.238 lane 已覆盖，本表保留复核验收 |

### 0.5 已查阅文档（AGENTS §0 要求）

`docs/reference/notification-user-guide.md` §一/§五（颗粒度 vs 防打扰）、
`docs/ops/2026-11-29-notification-granularity-audit.md`（近 7 日通知审计）、
`docs/ops/2026-11-30-production-acceptance-v232-v235.md` §3（正文颗粒度前后基线）、
`docs/architecture/modules/core.md`（通知正文 body 颗粒度契约）、
`docs/architecture/modules/query.md`（§全局聚合搜索 / §排序模型与可解释性）、
`docs/onboarding/08-known-boundaries.md` #27/#28、`docs/onboarding/26-fix-dossiers.md` D-04/D-10、
`docs/DECISIONS.md` D-60、`docs/onboarding/25-fix-readiness.md` §一（颗粒度分级）。

---

## 一、总体结论（各功能缺口数）

| 功能域 | 审计输入形态/状态阶段数 | 已确认缺口 | 其中 P0（先修） | 批次 |
|---|---:|---:|---:|---|
| 查询输入/结果分类（批处理入口 + 聚合搜索 + 名称入口） | 12 | **11**（Q-01~Q-10、W-01） | 8 | 批次1 |
| 通知级别/文案/正文 | 9 | **5**（N-01~N-05） | 4 | 批次2 |
| 下载/归档/规范化逐条状态 | 8 | **6**（D-01~D-06） | 1 | 批次3 |
| 任务/调度链路指标 | 6 | **5**（T-01~T-05） | 1 | 批次4 |
| 数据口径/文档/契约收口 | 4 | **4**（C-01~C-04） | 0 | 批次5 |
| **合计** | **39** | **31** | **14** | 5 批（4 修复 + 1 收口） |

**一句话结论**：链路不是"没有功能"，而是**同一条事实在不同层各有各的说法**——
输入层把不可识别静默丢弃、查询层统计维度不全、通知层级别/正文口径不一致、任务层只记
success/error、页面层只展示计数不展示逐条。31 条缺陷中 14 条 P0 都集中在"用户看不到自己被
丢了什么/为什么失败"，这是"颗粒度不够"的最直接来源。

---

## 二、验收矩阵（功能 × 输入形态/状态阶段 × 结果分类 × 通知文案 × 现有测试 × 缺口 × 排期）

> 优先级列仅表示排期顺序（见 §0.2）。"现有测试"= 当前能覆盖该行的测试文件（`tests/` 与 `web/src/**/*.test.ts`）。

### 2.1 查询输入 / 结果分类

| # | 功能 | 输入形态/状态阶段 | 结果分类现状 | 通知文案现状 | 现有测试 | 缺口 | 排期 | 批次 |
|---|---|---|---|---|---|---|---|---|
| 1 | `/api/query` 批处理 | 多行粘贴标准号（可解析） | 仅 `total/found/downloadable/not_found`；`failed/pending/exact/unrecognized` 无 | `batch_query_summary` 正文只有"查询完成，共 N 条结果"（N=总数不是命中）；级别已由 0.237 按失败语义修正 | `test_query.py`、`test_facade_query_full.py`、`test_notification_body_granularity.py`、`test_notification_query_level_text.py` | Q-03/Q-04（级别已修，计数/明细仍缺） | P0 | 批次1 |
| 2 | `/api/query` 批处理 | 名称+编号混输（`GB 名称 24536-2025`） | `parse_std_number` 返回 None → **整行被静默丢弃**，总数变小但无提示 | 无「无法识别」通知；`query_empty` 只覆盖"全部未命中" | 无（`test_std_utils_asme.py` 仅覆盖代号/系列词） | Q-01/Q-09，**已知在修（0.238 解析侧）** | P0 | 批次1 |
| 3 | `/api/query` 批处理 | 纯名称（`压力容器`） | 同上丢弃；名称查询不在本入口 | 无 | 无 | Q-01/Q-05/W-01 | P0 | 批次1 |
| 4 | `/api/query` 批处理 | 带前缀噪声（`1.`、`【】`、`（现行）`、全角破折号、TSG 子类 `TSG Z8002`） | 无形态分类/清洗规则；部分形态靠各解析器偶然命中 | 无 | `test_query.py` 零散单例 | Q-09，**已知在修（0.238 解析侧）** | P0 | 批次1 |
| 5 | `/api/query` 批处理 | 单条/批量元组 | 统计口径 | — | `tests/unit/manager/facade/test_*` | Q-02（元组契约错位）/Q-10（三入口判定口径不一） | P0 | 批次1 |
| 6 | `/api/pending/requery` 多行粘贴 | 逐行 → 解析；不可解析行丢弃 | 响应 `results` 无逐行状态（丢弃行无占位） | 无逐行结果通知 | `web/src/views/PendingView.test.ts`（仅 UI） | Q-08 | P0 | 批次1 |
| 7 | `/api/query/aggregate` | 标准号（exact） | `items[].confidence=exact/keyword`；统计仅 `sites_total/ok/failed/items`；无「未收录/部分失败」 | 不发通知（纯读） | `test_query_aggregation.py`（13 例）、`test_query_aggregate_api.py` | Q-06 | P1 | 批次1 |
| 8 | `/api/query/aggregate` | 纯名称/关键词 | keyword 档；站点支持度不同（`keyword_sites`） | 不发通知 | 同上 + `scripts/query_aggregate_matrix.py` | Q-05/Q-06/Q-07 | P1 | 批次1 |
| 9 | `/api/query/aggregate` | 输入无法识别（噪声串/超长） | 无「无法识别」分类（≥200 字符截断在 `aggregation.py:405`） | 空结果统一文案"未找到匹配的标准" | `test_query_aggregation.py` | Q-05/Q-06 | P1 | 批次1 |
| 10 | `/api/query/aggregate` | 部分站点超时/异常 | `sites[].ok=false,error=<ExceptionType>`（如 `timeout`、`ConnectionError`） | UI "N 个站点暂不可用"，error 原样类名 | `AggregateSearchView.test.ts` | Q-06（失败原因无稳定 reason key） | P1 | 批次1 |
| 11 | 查询页（TaskView 管道） | 扫描目录 → 取 `files[].standard_number` → 查询 | 前端只把 `match_status==='exact'` 送下载；页面只显示 found/downloadable | 同 #1 | `TaskView.test.ts` | Q-10/W-01 | P1 | 批次1 |
| 12 | 标准状态页（StandardsStatusView） | 标准号过滤 + **名称过滤**（`name` 参数） | 列表查询（非有效性查询链路） | 不发通知 | `StandardsStatusView.test.ts`、`standards.test.ts` | W-01（名称查询能力分散、无统一入口/说明） | P2 | 批次5 |

### 2.2 通知（级别 / 文案 / 正文 / 投递）

| # | 功能 | 状态阶段 | 结果分类现状 | 通知文案现状 | 现有测试 | 缺口 | 排期 | 批次 |
|---|---|---|---|---|---|---|---|---|
| 1 | 通知级别语义 | 成功 / 部分成功 / 失败 | 级别由构建器 `level=` 决定；日志表**无 level 列**，API 用 `_business_level()` 反推 | 生产 30 天 info 2072 / warning 295 / error 71（API 派生）；200 条抽样中 59 条 info 正文含失败措辞 | `test_notification_level_mapping.py`（1.5K，仅映射）、`test_notification_query_level_text.py`（级别矩阵 8 例） | N-01 | P0 | 批次2 |
| 2 | 批级完成类事件 | 有失败 | `archive_complete`/`normalize_complete`/`announcement_fetch_complete` 声明级别仅 info，构建器恒 info | 有失败也发"信息"级别 | `test_notification_granularity.py` | N-02 | P0 | 批次2 |
| 3 | 聚合发送（单条） | 5 秒窗口内仅 1 条 | 0.237 前：聚合器单条摘要用**全文渲染**当 body（含标题+级别前缀）；0.237 已改为 `msg.body or text_body(msg)` | 修复前生产 id 4815 body=`⚠️ 警告 / 标准查询完成 / 查询完成，共 367 条结果`；30 天 `body LIKE '%title%'` 1945/2438=79.8% | `test_notification_aggregator.py`、`test_notification_body_granularity.py`、`test_notification_query_level_text.py`（契约断言仍缺） | N-03（**已修 0.237，保留生产复核 + 契约测试补强**） | P0 | 批次2 |
| 4 | 聚合发送（多条） | 同窗多条 | 多条目摘要按首行拼接（`… 等 N 条`），明细在 blocks | 生产 `📦 聚合通知（N 条）` 正文可读 | 同上 | 依赖 N-03/N-04 | P1 | 批次2 |
| 5 | 标题 | 单条/批级 | 标题固定无对象（"归档完成""标准查询完成"）；30 天"归档完成"1242 行 | 列表无法区分批次/对象 | `test_notification_granularity.py` | N-04 | P1 | 批次2 |
| 6 | 投递失败 | 渠道失败 | `error_msg` 存原始异常文本 | 生产 telegram 失败 577 行；`error_msg` 含 bot token 明文片段 | `test_notification_retry_paths.py`、`test_notification_core.py` | N-05（安全） | P0 | 批次2 |
| 7 | 通知日志 | 历史行 | 无 level 列；历史行 `event_type` 存在类别名（30 天 `batch_summary` 1360 行） | 历史行无法按真实事件统计/回放 | `test_notification_logs_a30.py` | C-01 | P2 | 批次5 |
| 8 | 正文空率 | 历史行 | 部署前 30 天空 body 437 条（15 事件）；部署后 60 条 0 空 | 历史日志 UI 显示空白正文，无"空正文"标记 | `test_notification_body_granularity.py` | C-01（展示回退/标注） | P2 | 批次5 |
| 9 | 颗粒度契约防线 | 测试 | 现有 `test_notification_body_granularity.py` 覆盖 14 事件非空+计数；0.237 新增 `test_notification_query_level_text.py` 覆盖查询级别/企微文本 | 未在**落库出口**断言"body 不含标题/前缀"；失败态级别矩阵仅覆盖查询事件 | 同上 | N-03 验收子项 + C-04 | P1 | 批次2/5 |

### 2.3 下载 / 归档 / 规范化逐条状态

| # | 功能 | 状态阶段 | 结果分类现状 | 通知文案现状 | 现有测试 | 缺口 | 排期 | 批次 |
|---|---|---|---|---|---|---|---|---|
| 1 | 单条下载 | 失败 | `reason_code` 7 类（`no_adapter/requires_hcno/adopted/network/auth/not_found/other`） | `download_failed` 带标准号+名称+翻译后错误；`batch_download_complete` 带失败分组+样本 | `test_download_failure_classification.py`（13K 强覆盖） | D-03（生产 task_queue 失败行 reason_code 覆盖率 0%，待验证） | P1 | 批次3 |
| 2 | 批量下载 | 全部成功/部分失败 | `BatchDownloadStats` success/failed/skipped，无 `partial` 持久化 | `batch_download_complete` failed>0 → warning（本项达标） | `test_download.py`、`test_facade_download_full.py` | D-05 | P2 | 批次3 |
| 3 | 下载队列页 | 运行中/失败 | API 返回 failed_items/error_log/失败分类 | 页面只显示 task_id/type/status/total_items | `DownloadQueue.test.ts`（5K） | D-04 | P1 | 批次3 |
| 4 | 收藏下载链 | 状态机 | `pending/downloading/archiving/done/failed/abandoned`（v44）；失败仅 `error_message` 文本；生产 abandoned 45 条 retry_count=7 | `favorite_abandoned_summary` 有原因分类+建议（达标） | `test_favorite_download.py`、`test_notification_favorite_chain.py` | D-02 | P1 | 批次3 |
| 5 | 归档 | 单条异常/失败 | `failed_items[].error_type` **恒为 `unknown`** | 归档完成通知的失败明细表"错误类型"列无信息 | `test_download.py` 归档部分、`test_notification_granularity.py` | D-01 | P0 | 批次3 |
| 6 | 规范化 | 单条失败 | 同上，`build_failed_item` 固定 `unknown` | `normalize_failed` 明细表错误类型无信息 | `test_facade_query_full.py` 部分 | D-01 | P0 | 批次3 |
| 7 | 归档批级 | 有失败 | 结果有 `moved/failed/skipped_exists/failed_items`，但 `details` 是 `"a -> b"` 字符串 | `archive_complete` 正文含 counts/失败号 top3/耗时（达标），级别 info（见 N-02） | `test_notification_granularity.py` | D-06 | P2 | 批次3 |
| 8 | 归档回执 | 用户可见 | 归档失败明细只能从通知/日志看，页面无逐条归档结果视图 | — | 无 | D-01/D-06 影响面 | P2 | 批次3 |

### 2.4 任务 / 调度（链路级可观测性）

| # | 功能 | 状态阶段 | 结果分类现状 | 通知文案现状 | 现有测试 | 缺口 | 排期 | 批次 |
|---|---|---|---|---|---|---|---|---|
| 1 | 后台任务执行 | 成功/异常/跳过 | `task_execution_history.status` 仅 `success/error/skipped`（v78 CHECK） | 任务失败通知带原始异常文本 | `test_scheduler_extra.py`、`test_monitor_task_runs.py`（20K） | T-01（无 partial/计数/error_code） | P0 | 批次4 |
| 2 | 任务历史 | 生产 30 天 | **全部 success，0 error/skipped**（15 任务），同期通知投递失败 577 行、扫描 451 不可识别 | — | 同上 + `test_monitor.py` | T-01（全绿假象） | P0 | 批次4 |
| 3 | 管道 run（扫描→查询→下载→规范化→归档） | 每阶段 | `pipeline_runs` 仅当前 step 状态；无阶段开始/结束/耗时；无 run 终态字段 | 无链路级通知（只有各阶段单事件） | `test_task_scheduler.py`、`test_monitor_task_runs.py` | T-02 | P1 | 批次4 |
| 4 | 管道 run 生产覆盖 | 30 天 | **仅 3 行**（2×completed scan、1×failed query），无 download/normalize/archive 阶段记录 | — | 无生产覆盖测试 | T-02（取证子项：为何只 3 行） | P1 | 批次4 |
| 5 | 任务失败/停滞原因 | 失败/停滞 | 失败原因=原始 `error_message`；停滞原因仅 `never_run/overdue/consecutive_failures` | 页面"停滞原因"3 类，"错误摘要"原样文本 | `task_health` 单测（`test_monitor_db_health` 等） | T-03 | P1 | 批次4 |
| 6 | 任务监控页 | 列表/展开 | 任务级 9 列（含成功率/停滞），有最近 5 次执行 | — | `MonitorTasksView.test.ts`（6K） | T-04（无链路级视图） | P1 | 批次4 |
| 7 | 两个历史入口 | — | `/api/scheduler/history`（原状态）vs `/api/monitor/task-runs`（归一 result） | 两页口径可能不一致 | `SchedulerStatus.test.ts` | T-05 | P2 | 批次4 |

---

## 三、缺陷清单（全量，按批次分组）

> 每条均为**必做项**（§0.2）。"不修"不存在；证据不足的只允许先列取证子项并闭环。
> **优先级（P0/P1/P2）以 §二矩阵对应行为准**（只表排期顺序）；本节按批次分组，
> 同批内顺序≈执行顺序。生产样本统一脱敏（标准号/事件/id 可引用，凭据/令牌不复制）。

### 批次1 · 查询输入形态与结果分类（P0，先修）

#### Q-01 `/api/query` 静默丢弃不可识别输入，无「无法识别」分类【已确认】

- **证据（代码）**：`pilotstd/manager/scheduled_service.py:217-246` —— `parse_std_number(n)` 失败的
  行直接不进 `parsed` 列表且不计数；`total` 只等于解析成功条数。`docker/api/query.py:116-124`
  原样返回该 `stats`。前端 `web/src/views/TaskView.vue:261-267` 只显示 found/downloadable。
  `pilotstd/core/std_utils.py:416-464`（`parse_std_number` 对「名称 + 编号」返回 None，本地实测：
  `GB 防护服装 化学防护服的选择、使用和维护 24536-2025` → `None`）。
- **生产样本**：`notification_log` id=4812/4813/4808/4809（`query_failed` 聚合通知，正文含
  `GB 防护服装 化学防护服的选择、使用和维护 24536-2025 查询失败：未找到匹配结果` 等 5 条/批）。
  30 天 `query_failed` 16 行、`query_empty` 4 行——通知里从未出现"本次有 N 行无法识别"。
- **影响**：用户粘贴 10 行、3 行名称混输时，系统返回 7 条结果且不告知丢了 3 条；用户会误以为
  "系统查过了"。这是"颗粒度"最核心的缺口：**输入侧没有最小信息单元（逐行状态）**。
- **建议修法**：在 `query_by_numbers`（及所有按字符串入参的入口）建立**统一输入解析层**：
  `parse(n) -> {raw, normalized, shape, parse_ok, reason}`；解析失败也生成一条结果（
  `match_status="unrecognized"`, `error_message="无法识别的标准号/名称格式"`），使
  `len(results) == len(numbers)`；`BatchQueryStats` 增 `unrecognized`。
- **验收标准**：输入 N 行（含 ≥1 行不可识别）⇒ 响应 `len(results)==N`、`stats.total==N`、
  `stats.unrecognized==m`、逐条含 `match_status`；新增表驱动测试 ≥12 形态（含名称前置/后置/
  全角/TSG 子类/纯名称/噪声前缀/空行）全绿。
- **冲突点**：`scheduled_service.py` 同时被 Q-02 修改；`docker/api/query.py` 契约扩展需与前端
  `types/api.ts` 同批；`std_utils.py` 若改解析规则必须与 0.238 lane 对齐（**0.238 先合并**）。

#### Q-02 查询入口元组契约不一致（含 download_by_numbers 错位）【已确认（代码）】

- **证据（代码）**：引擎消费 7 元组 `(code, number, year, std_name, part, num_prefix, num_suffix)`
  （`pilotstd/query/engine/_batch.py:102-138`、`_query_subsystem.py:195-206`）；
  而 `scheduled_service.query_by_numbers` 构造 **6 元组**且顺序不同
  `(code, number, year, num_prefix, part, n)`（`scheduled_service.py:228-238`）⇒ 引擎把
  `num_prefix` 当 `std_name`、把原始输入串当 `num_prefix`（`build_query_target` 会把它拼进 target）。
  更严重：`download_by_numbers` 用 `zip(numbers, query_results)`（`scheduled_service.py:268-282`），
  而 `query_results` 只含解析成功项 ⇒ 一旦有输入被丢弃，后续**采标判断/下载任务标准号整体错位**。
- **生产样本**：`query_failed` 16 行中正文出现无法被 `parse_std_number` 回读的标识（同上 5 条/批），
  与"target 被原始输入污染"的现象一致；`notification_log` 落库的 `standard_number` 列可进一步比对。
- **影响**：`/api/query`（Web 查询页主入口）与 `/api/download/import` 可能把 A 标准的查询结果
  配到 B 标准上；错误下载/错误采标跳过是数据面事故。
- **建议修法**：定义唯一 `QueryInput` dataclass（code/number/year/part/prefix/suffix/std_name/raw），
  所有入口只构造它，引擎只消费它；`download_by_numbers` 改为按索引对齐（`dict[raw]->result`）。
- **验收标准**：单测锁定"输入含 1 条不可解析时，第 2..N 条的查询/下载目标不变"；新增
  `test_query_input_contract.py`；`/api/query` 与 `/api/download` 对同一输入的 target 完全一致。
- **冲突点**：`scheduled_service.py`（与 Q-01 同文件，串行）；`_query_subsystem.py`（批次1/2 共用）。

#### Q-03 查询统计维度缺失（errors/pending/exact 未赋值/未透出）【已确认】

- **证据（代码）**：`pilotstd/query/models.py:40-77` 定义 `errors/exact/pending` 但
  `from_results` 从不赋值 `errors`（只有 `found/not_found/downloadable/exact/adopted`）；
  `docker/api/query.py:28-35` 响应模型仅 `total/found/downloadable/not_found`，无 `failed`、
  `pending`、`exact`、`unrecognized`。`_query_subsystem.py:231-239` 明明算了 `failed_items`
  却不进 stats。
- **生产样本**：`batch_query_summary` 30 天 26 行，正文只出现"共 N 条结果"（N=总数）；
  `query_empty` 只在 `found==0` 时发，无法表达"部分未收录 + 部分站点失败"。
- **影响**：页面与通知都无法回答"命中多少 / 未收录多少 / 站点失败多少 / 待确认多少"；
  用户只能看总数，属于"结果分类颗粒度不够"。
- **建议修法**：`BatchQueryStats` 由单一出口填全（`found/not_found/unrecognized/failed/pending/
  exact/downloadable/errors`）；API 响应与 `batch_query_summary` 载荷同源。
- **验收标准**：构造 1 批含 命中/未收录/站点异常/不可识别/待确认 的输入 ⇒ `stats` 五类之和
  == total；通知正文出现全部计数；`tests/test_query_stats_contract.py` 表驱动。
- **冲突点**：`models.py`、`docker/api/query.py`；与 Q-04 通知载荷同批。

#### Q-04 `batch_query_summary` 正文缺计数、失败明细恒空【部分已修（0.237/PR #98），剩余缺口排批次1】

- **证据（代码）**：`_query_subsystem.py:270-281` 发送载荷 `failed_items: []` **硬编码空列表**
  （同一函数上文 `failed_items` 已算出，却不用）；`_builders_batch.py:223-282`（0.237 后）正文
  仍只读 `total` 与 `results`（生产载荷无 `results` 键）、`pending` 明细行，**未渲染
  `found/not_found/failed` 计数**。级别语义已由 0.237 修复（`:261-266`：failed>0→warning、
  found==0→error、否则 info；`pending` 不再升级级别）。
- **生产样本**：id 4815/4814/4811/4810/4803/4802（body=`⚠️ 警告 / 标准查询完成 / 查询完成，共
  367 条结果`，367 为总数；该 body 由旧版聚合逻辑产生，0.237 已修聚合正文，但计数字段仍缺）；
  30 天 `batch_query_summary` 26 行。
- **影响**：用户看到"367 条结果"会误读为"367 条命中"；失败明细永远不会出现在批量查询汇总里。
- **建议修法**：载荷补 `found/not_found/unrecognized/failed/failed_items`；正文首行改
  "查询 N 条：命中 X，未收录 Y，无法识别 Z，失败 W，待确认 V"；级别沿用 0.237 的失败语义口径。
- **验收标准**：表驱动断言 5 种结果组合的 (level, 正文计数) 全部正确；`failed_items` 非空时
  正文/明细块含失败号；生产新样本重放一致。
- **冲突点**：`_builders_batch.py`（0.237 已改，**基于 0.237 之上改**）、`event_spec_data.py`、
  `_query_subsystem.py`（与 Q-01/Q-02 同文件）。

#### Q-05 聚合搜索输入形态分类缺失（纯名称/名称+编号/多行/噪声）【已确认，部分已知在修（0.238）】

- **证据（代码）**：`pilotstd/query/aggregation.py:217-270,308-318` 仅用 `parse_std_number(query)`
  二分为"编号查询（路由链）/关键词查询（keyword_sites）"；无输入形态枚举、无多行、
  无"名称+编号"混合形态；`:405` 直接 `query[:200]` 截断。前端 `AggregateSearchView.vue:159-177`
  单输入框、单值。
- **生产样本**：`query_failed` 5 条/批（lead 独立采集同源），名称+编号混输在同一批中被逐个当
  标准号原文查询。
- **影响**：同一句"GB 防护服装 24536-2025"在聚合页走关键词（可能命中一堆无关项）、
  在查询页被丢弃（Q-01）；没有"系统识别成了什么"的反馈。
- **建议修法**：`AggregationService` 先输出 `input_shape`（number/name/mixed/multiline/
  unrecognized），mixed 优先拆"编号段 + 名称段"分别检索并合并；API 返回 `input` 解析结果；
  聚合页在结果上方显示识别结论。**0.238 修 parse 侧后本项仍要做"输入形态分类"这一层**
  （解析成功 ≠ 形态分类/多行支持）。
- **验收标准**：表驱动 8 形态 × 聚合入口，断言 `input_shape` 与 `confidence`；多行输入返回
  逐行聚合结果；噪声前缀（`1.`/`【】`/全角破折号）不降低命中率（对固定 fixture）。
- **冲突点**：`aggregation.py`、`query_aggregate.py`、`AggregateSearchView.vue`、
  `std_utils.py`（与 0.238 串行）。

#### Q-06 聚合搜索结果分类缺失 + 逐站失败原因不可分类【已确认】

- **证据（代码）**：`aggregation.py:401-470` `stats` 仅 `sites_total/sites_ok/sites_failed/items/
  rank_moved/rank_top_changed`；`:300-303` 失败原因 `error=type(exc).__name__`，
  `:429-439` 超时 `error="timeout"`；`docker/api/query_aggregate.py:126-144` 直接透传。前端
  `AggregateSearchView.vue:263-266` 空结果只有一句"未找到匹配的标准/换个再试"。
- **生产样本**：30 天聚合 API 无对应日志（纯读不落库）；但 `notification_log` 中查询类事件
  （`query_failed` 16 行、`query_empty` 4 行）只有"未找到/均未查询到"，无"站点侧失败"分类。
- **影响**：用户无法区分"没搜到（未收录）"→"某站 429/403（可重试）"→"输入没被识别（改输入）"，
  三种处置方向完全不同。
- **建议修法**：结果分类枚举 `found / not_found / unrecognized / site_failed / partial_failed`；
  逐站 `error` 归一为稳定 reason key（复用 `defense_probe_classify` 的 `locked_403/locked_429/
  captcha/timeout/parse_error/unreachable`），UI 三语本地化；`stats` 增分类计数。
- **验收标准**：聚合响应含 `result_status` + `stats.by_status`；注入 1 站异常/1 站命中场景断言
  `partial_failed`；前端空状态按 3 类展示不同文案。
- **冲突点**：`aggregation.py`（与 Q-05 同文件）、`docker/api/query_aggregate.py`、
  `web/src/views/AggregateSearchView.vue`、`web/src/locales/*.json`（G-055 字面量流程）。

#### Q-07 名称查询入口分裂，查询页无名称入口【已确认】

- **证据（代码）**：名称查询只在聚合搜索（keyword）与标准状态页（`StandardsStatusView.vue:94-95,
  203-208` 的 `name` 过滤）存在；查询页/管道页（`TaskView.vue:244-267`）只能从扫描文件取标准号；
  待确认页（`PendingView.vue:42-49`）只做逐行 requery。三处对"名称"的支持/口径互不一致。
- **影响**：用户想"按名称查一个标准"没有统一入口；同一输入在不同页行为不同，是颗粒度/一致性缺口。
- **建议修法**：明确入口矩阵（文档 + 页面跳转）：名称查询 → 聚合搜索；批量标准号 → 查询页；
  名称+编号混输 → 聚合搜索（Q-05 改造后）或查询页（Q-01 改造后）。查询页增加"按名称查询"入口
  （跳转聚合页并带入参数）。
- **验收标准**：`docs/architecture/modules/query.md` 增"名称查询入口矩阵"；三入口对同一输入
  给出可解释的一致结论（或明确说明差异）；前端测试锁定跳转参数。
- **冲突点**：`web/src/views/TaskView.vue`、`AggregateSearchView.vue`、`PendingView.vue`、
  `docs/architecture/modules/query.md`。

#### Q-08 多行粘贴无逐行结果状态【已确认】

- **证据（代码）**：`web/src/views/PendingView.vue:42-49` 只 `split('\n')` → 请求；后端
  `docker/api/pending.py:85-111` 返回的 `results` 长度等于解析成功数，无逐行占位；失败行既无
  行号也无状态。
- **影响**：批量粘贴场景（本系统高频输入形态）无法知道"第几行没被处理"。
- **建议修法**：前后端契约改为"输入 N 行 ⇒ 输出 N 条"，每条含 `line_no/raw/status`；
  UI 用表格逐行显示。
- **验收标准**：粘贴 10 行含 2 行非法 ⇒ UI 显示 10 行、2 行标"无法识别"；测试覆盖空行/重复行。
- **冲突点**：`PendingView.vue`、`docker/api/pending.py`、`scheduled_service.py`（与 Q-01 同源）。

#### Q-09 输入形态矩阵无测试锁定【已确认，部分已知在修（0.238）】

- **证据（代码/实测）**：`std_utils.parse_std_number` 不支持名称前置/后置/噪声前缀
  （本地实测 `GB 建筑设计防火规范 50016-2018`、`TSG 特种设备安全技术规范制定导则 1-2014` → None）；
  扫描解析器对「代号 + 名称 + 编号-年份」能取号但 `std_name` 丢失
  （`StandardParser.parse('GB 防护服装 化学防护服的选择、使用和维护 24536-2025.pdf')`
  → `('GB', 24536, 2025, '')`）。现有 `tests/test_query.py`/`test_std_utils_asme.py` 无形态矩阵。
- **影响**：解析能力靠"偶然命中"，改一个正则可能悄悄回退一类输入（无回归锚点）。
- **建议修法**：建立**输入形态矩阵测试**（≥12 形态 × 2 入口：`parse_std_number` 与
  `scan.StandardParser`），每形态断言 `(shape, code, number, year, name, canonical_key)`。
  **0.238 修 parse 侧后，本矩阵作为其验收防线补进仓库。**
- **验收标准**：`tests/test_std_input_shape_matrix.py` 全绿且形态清单与本文档 §2.1 一致；
  0.238 修复的每种形态都有对应用例。
- **冲突点**：`tests/` 新增（无实现改动）；与 0.238 的测试文件避免同名。

#### Q-10 三个入口的结果判定口径不一致【已确认】

- **证据（代码）**：查询管道下载选择用 `r.match_status === 'exact'`（`TaskView.vue:279-281`）；
  待确认确认用 `if r.standard_name`（`docker/api/pending.py:91-97`）；聚合排序用
  `confidence`（`aggregation.py:308-318`）。三处对"什么算查到"判定不同。
- **生产样本**：`pending_lookup` 中既有 `found_name` 非空仍 pending 的行（`pending_24536` 样本：
  `GB 24539-2025` found_name 空、`GB 24536-2025` found_name 非空但 reason=archive_conflict），
  说明"查到"不等于"可确认"。
- **影响**：同一条结果在三个页面/链路被当作不同状态处理，用户看到"查到了但下载没动"。
- **建议修法**：定义唯一结果状态枚举（found_exact/found_fuzzy/not_found/site_failed/
  unrecognized/pending_confirm）并在 API 层统一输出；各入口只消费该枚举。
- **验收标准**：同一批 20 条结果在查询页/待确认页/聚合页的状态映射表一致；测试锁定三入口。
- **冲突点**：`docker/api/query.py`、`docker/api/pending.py`、`aggregation.py`、前端 3 页。

#### W-01 名称查询能力分散、无信息架构定义【已确认】

- 见 Q-07；本条聚焦**文档/信息架构**：`docs/architecture/modules/query.md` 只写聚合搜索的
  "标准号 or 关键词"，未定义"名称查询入口矩阵"；用户指南/页面提示也无。
  归入批次5 文档收口（与 Q-07 实现同批验收）。

### 批次2 · 通知级别 / 文案 / 正文契约（P0/P1）

#### N-01 通知 level 未落库，API 派生不可靠【已确认】

- **证据（代码）**：`notification_log` 建表无 level 列（`pilotstd/core/db/_migrate_v16_v49.py:25-33`，
  v62~v67 只加身份/task/failed_items 列）；`docker/api/notification_logs.py:137-164`
  `_business_level()` 按"事件声明唯一级别 → 类别名映射 → 默认 info"反推，注释自认
  "多级别事件的真实级别未落库，彻底修复需加列迁移"。
- **生产样本**：API 抽样最近 200 条：id=4801 `scan_complete`（body=扫描完成 28 个无法识别）
  `level=info`（builder 实际 `warning`）；id=4815 `batch_query_summary` `level=info` 而正文含
  `⚠️ 警告`；200 条中 59 条 info 正文含失败措辞；30 天分布 info 2072 / warning 295 / error 71。
- **影响**：通知日志页/导出/告警统计按级别着色错误；"失败却 info"无法被发现——这是通知颗粒度
  在"状态阶段"维度的根本缺口。
- **建议修法**：新增迁移 `v79` 给 `notification_log` 加 `level TEXT NOT NULL DEFAULT ''`，
  `NotificationOps.log` 写入 `msg.level`；旧行保持空并回退现有 `_business_level`；分布/列表优先读列。
- **验收标准**：新数据 `level` 列非空率 100%；与 builder 实际级别一致率 100%（200 条抽样 0 偏差）；
  旧行回退逻辑单测；`schema_version` 递增并同步 `docs/architecture.md`。
- **冲突点**：`pilotstd/core/db/_migrate_v79_*.py`（新文件，唯一迁移号）、`notification_logs.py`、
  `_manager_ops.py`；**0.237 可能已改 `notification_logs.py`，需 rebase**；`docs/architecture/modules/core.md`。

#### N-02 有失败仍发 info：`archive_complete` / `normalize_complete` / `announcement_fetch_complete`【已确认】

- **证据（代码+规格）**：
  - `archive_complete`：`event_spec_data.py:217-231` `levels=("info",)`；
    `_builders_system.py:83-95` `level="info"`（与载荷 `failed/failed_items` 无关）；
  - `normalize_complete`：`event_spec_data.py:194-204` `levels=("info",)`；
    `_builders_batch.py:373-397` `level="info"`；
  - `announcement_fetch_complete`：`event_spec_data.py:280-292` `levels=("info",)`；
    `_builders_batch.py:83-143` `level="info"`（即使 `failed_sites` 非空）。
- **生产样本**：30 天 `archive_complete` 44 行全部 info；`failed_items_coverage` 显示 44/44 行
  `failed_items` 为空（同时 D-01 说明失败类型恒 unknown）；`announcement_fetch_complete` 60 行
  全部 info（含失败站点时同样 info）。
- **影响**：用户看到"归档完成"蓝色信息，而本批其实有失败；失败被"完成"语义吞掉。
- **建议修法**：三事件构建器按载荷分支：`failed>0` 或 `failed_sites` 非空 → warning；
  全部失败 → error；`event_spec_data.levels` 同步声明 `("info","warning","error")`。
- **验收标准**：表驱动 3 事件 × (0 失败/部分失败/全失败) 的 `(level, title_key)` 正确；
  生产回放（本批 id 对应载荷）级别与内容一致；`test_notification_level_matrix.py`。
- **冲突点**：`_builders_batch.py`、`_builders_system.py`、`event_spec_data.py`
  （均被 0.237 触碰，**0.237 合并后串行**）。

#### N-03 聚合单条消息 body = 全文渲染，覆盖 ensure_body（正文含标题/级别前缀）【已修（0.237/PR #98），保留生产复核】

- **证据（修复前代码）**：旧 `aggregate_buffer.py:512-523` 单条摘要
  `rendered = self._renderer.render(msg)`（含标题与级别前缀的完整渲染），`:458-460` 把它写成
  `merged.body`；而 `renderer_base.ensure_body`（`:388-397`）本应从 blocks 生成**不含标题/级别**
  的正文（`_BodyRenderer` `:329-340` 显式返回空）。只要消息经过聚合（默认开启），构建出口的
  契约 body 就被覆盖。
- **0.237 修复**：`aggregate_buffer.py:512-523` 改为 `content = msg.body or text_body(msg)`
  （优先构建出口 body，否则 blocks 渲染，均不含标题/级别）；企微侧再加一层 heading/级别行去重
  （`channels/wechat.py::_format_app_text`）。新增回归
  `tests/test_notification_query_level_text.py`。
- **生产样本（修复前）**：id 4815/4814/4801（body 首行 `⚠️ 警告`、第二行=标题列内容）；30 天
  `body LIKE '%'||title||'%'` = **1945/2438（79.8%）**；lead 独立统计首行=title：
  batch_summary 1238、security_alert 253、daily 39、task_result 24、anomaly_alert 14、
  favorite_created 2、scan_empty 2。**修复后生产尚无足量新样本**（部署在 11-30 晚），
  按下方验收标准复核。
- **影响**：通知日志/导出/摘要列出现"标题重复 + 级别前缀"，正文信息密度下降；用户指南 §2/§3.4
  承诺的"正文=摘要+明细"在单条聚合路径失效。
- **剩余治理（独立于 0.237 的契约层，批次2 保留）**：在 `ensure_body`/落库出口增加**契约断言
  与测试防线**：任何 body 不得以 `title` 开头、不以级别前缀开头（fallback 除外且需标注）。
- **验收标准（生产复核）**：部署后新数据 `body LIKE '%'||title||'%'` 比例 <1%；`body` 不以
  `⚠️/✅/❌/警告/错误` 开头；`tests/test_notification_body_granularity.py` 新增"聚合单条 body
  不含 title/prefix"用例（0.237 已有企微文本用例，需补"落库 body 本身"断言）；导出/摘要列人工
  抽检 20 条合格。
- **冲突点**：`aggregate_buffer.py`（0.237 已改，**基于 0.237 之上只加契约测试**）、
  `renderer_base.py`、`tests/test_notification_body_granularity.py`。

#### N-04 通知标题无对象/批次标识【已确认】

- **证据（代码）**：`_builders_system.py:84` 标题 `notification.archive.archive_complete.title`
  为固定文案；`_builders_batch.py:268` 查询汇总标题固定；`aggregate_buffer.py:459` 聚合标题取
  首条（同批多条标题相同）。
- **生产样本**：30 天标题分布 top1 **"归档完成" 1242 行**、top2 "IP 更新失败" 138、
  "废止标准已移入过期作废" 128、"标准查询完成" 126；同一标题下无批次号/对象。
- **影响**：列表/搜索/导出无法区分"哪一批"，用户只能点开逐条看正文。
- **建议修法**：标题模板加对象（批次标识/标准数/来源）或新增 `subtitle` 字段落库并展示；
  聚合条目标题按"事件 + 数量"生成（如"归档完成（本批 4 个，失败 1）"）。
- **验收标准**：同类事件同一时段多条标题 90% 以上可区分（含批次/数量）；日志列表展示 subtitle；
  表驱动测试。
- **冲突点**：`_builders_system.py`、`_builders_batch.py`、`aggregate_buffer.py`、
  `docker/api/notification_logs.py`（展示字段）、前端 `NotificationLogsView.vue`。

#### N-05 投递失败 `error_msg` 含渠道 bot token 明文【已确认（安全，P0 批内最优先）】

- **证据（代码）**：`pilotstd/core/notification/channels/telegram.py:178-181` 网络异常时
  `last_error = t(...).format(error=e)`，`requests` 异常字符串包含完整请求 URL
  （`https://api.telegram.org/bot<token>/sendMessage`）；`_manager_ops.py:59-125` 原样落库
  `error_msg`，无脱敏；`_redact.py` 仅用于失败明细展示。
- **生产样本**：30 天 `notification_log.error_msg` 中 Telegram 失败行含 `bot<数字>:AA...` 片段
  （本审计**不复制 token**；该样本已在采集时脱敏，仅确认存在）。
- **影响**：凭据以明文长期存于 DB/日志/导出/通知失败告警正文，泄漏面覆盖所有能看日志的角色。
- **建议修法**：落库出口（`NotificationOps.log`）与渠道错误文案统一经 `_redact` 脱敏
  （`bot[0-9]+:[A-Za-z0-9_-]+`、`key=`、`token=`、Bearer）；已泄漏 token 需轮换（用户决策项：
  轮换时机与影响面）。
- **验收标准**：`error_msg` 脱敏单测覆盖 telegram/wechat/feishu/dingtalk；生产新失败行
  token 片段命中数 0（SQL 抽查 `LIKE '%bot%:'`）；轮换记录写入 ops 文档。
- **冲突点**：`channels/*.py`、`_manager_ops.py`、`_redact.py`；**与安全 lane 需协调**；
  0.237 若改渠道错误文案需同批。

### 批次3 · 下载 / 归档 / 规范化逐条状态（P0/P1）

#### D-01 归档/规范化失败类型恒 `unknown`【已确认】

- **证据（代码）**：`pilotstd/manager/facade/_organize_payloads.py:36-43`
  `build_failed_item(..., error_type="unknown")`；`_organize.py:96-103`
  `error_type="unknown"`；`pilotstd/manager/organize/organizer.py:109-123`
  `_record_failed_item(..., "error_type": "unknown")`。而下载侧已有 7 类 `reason_code`
  （`pilotstd/download/failures.py:37-70`）可参照。
- **生产样本**：30 天 `notification_log.failed_items` 覆盖率统计：`archive_complete` 44 行
  `with_items=0`、`normalize_complete` 0 行明细；`favorite_downloads.error_message` 有可读原因
  （"归档超时：文件未被归档器登记进索引（标准号无法解析: …）"、"采标标准，版权受限，自动跳过"）
  但未映射为失败明细的 `error_type`。
- **影响**：归档失败明细表"错误类型"列无信息，用户无法按类型分流处理（可重试/需人工/版权）。
- **建议修法**：复用/扩展 `failures.classify_message` 为归档错误分类器
  （`permission/not_found/parse/conflict/timeout/network/adopted/unknown`），四处失败出口统一打标；
  通知失败明细 4 列表格渲染真实类型。
- **验收标准**：生产 new 行 `failed_items.error_type != 'unknown'` 占比 ≥80%（抽样 50）；
  表驱动 8 类错误文案映射单测；归档失败通知明细表类型列可读。
- **冲突点**：`_organize_payloads.py`、`_organize.py`、`organizer.py`、`_builders_archive.py`
  （i18n 键新增）、`failures.py`（复用分类器）；与批次2 的 `_builders_archive.py` 不冲突（批次2 改系统构建器）。

#### D-02 收藏下载链状态机无阶段细分/阶段时间【已确认】

- **证据（代码）**：`pilotstd/core/db/_migrate_v44.py:25-41` 表结构仅
  `status/local_path/error_message/retry_count/last_attempt`；状态集合
  `pending/downloading/archiving/done/failed/abandoned` 中 `downloading/archiving` 无子阶段
  （下载→校验→落盘→登记索引），无每阶段进入/结束时间。
- **生产样本**：`favorite_downloads`：done 93 / abandoned 45 / pending 2；abandoned 全部
  `retry_count=7`；错误文本含"归档超时：文件未被扫描器处理""归档超时：文件未被归档器登记进索引"，
  说明失败发生在**归档/登记**阶段，但表无阶段字段可区分。
- **影响**：用户只能看到"失败"文本，无法判断卡在哪一步、是否只是超时；任务监控/告警也无法按阶段统计。
- **建议修法**：加 `stage`（fetch/verify/archive/index）与 `stage_started_at/stage_finished_at`
  （或 `stage_history` JSON）；失败出口记录当前阶段；API/UI 展示阶段。
- **验收标准**：新任务每个阶段有记录（覆盖率 100%）；abandoned 行能给出"最后阶段"；
  `favorite_downloads` API 增字段且前端展示。
- **冲突点**：新迁移号（与 N-01/T-01/T-02 的迁移**串行排号**）、`favorite_chain_processor.py`、
  `docker/api/favorites.py`、前端 `FavoritesView.vue`。

#### D-03 下载失败分类生产覆盖率 0%（待验证）【待验证】

- **证据（代码）**：`pilotstd/download/task_store.py:39-56` 持久化 `reason_code/retryable/
  next_retry_at/queue_attempts` 到 `task_queue.result_json`；`failures.py:126-166` 分类器存在。
- **生产样本**：`task_queue` `task_type='download' AND status='failed'` 仅 6 行，
  `json_extract(result_json,'$.reason_code')` **全部为空串**，但 `error_log` 有原文
  （"非国标标准…无下载适配器"、"无法获取下载标识(hcno)…"）。6 行 last_at=2026-11-29T13:06，
  可能是分类功能上线前的旧行。
- **影响**：若新失败行仍不落分类，则失败统计/重试队列/通知分组都失真。
- **取证子项**：制造 1 条下载失败（或读取 11-29 之后新失败行）确认 `reason_code` 是否非空；
  若为空，定位 `prepare_task_for_persist`/`finalize_task` 与 `persist` 的调用顺序。
- **建议修法**：失败出口统一 `finalize_task()` 后再 `persist()`；API 失败列表展示 reason_code。
- **验收标准**：新失败行 `reason_code` 非空率 100%；`/api/download/failures` 返回分类计数。
- **冲突点**：`task_store.py`、`download/engine.py`、`docker/api/download.py`。

#### D-04 下载队列页不展示逐条失败/原因【已确认】

- **证据（代码）**：`web/src/views/DownloadQueue.vue:14,50-75` 列仅 task_id/task_type/status/
  total_items/created_at；API `docker/api/tasks.py:17-34` 的 `TaskItem` 已含
  `failed_items/retry_count/error_log/result_json`，前端未消费。
- **生产样本**：`task_queue` 6 条失败下载行、`error_log` 有可读原因，但页面无入口查看。
- **影响**：用户只能通过通知知道失败，回到页面看不到"哪条失败、为什么、重试几次"。
- **建议修法**：队列行展开显示 failed_items（标准号/名称/reason_code/error_log）与重试状态；
  或直接复用 `/api/download/failures` 独立失败列表页。
- **验收标准**：页面能看到每条失败的标准号+分类+原始原因；前端测试覆盖展开渲染。
- **冲突点**：`DownloadQueue.vue`、`web/src/api/tasks.ts`、`docker/api/tasks.py`（只读字段已够）。

#### D-05 批级 `partial` 状态缺失【已确认】

- **证据（代码）**：`pilotstd/download/models.py:16-24` `DownloadStatus` 无 `partial`；
  `BatchDownloadStats`（`:56-72`）只有 success/failed/skipped 计数；`favorite_downloads`
  状态同样无 partial。
- **影响**：部分成功的批次在状态机上只能落 success 或 failed 之一，页面标签与实际不符；
  与 T-01（任务历史无 partial）同源。
- **建议修法**：批级结果增加派生状态 `partial`（failed>0 且 success>0），持久化到任务/运行记录，
  UI 用独立标签；不改单条状态语义。
- **验收标准**：构造 success=2/failed=2 批次 ⇒ 运行记录/通知/页面均显示 partial；表驱动测试。
- **冲突点**：`download/models.py`、`pilotstd/core/task_status.py`（与 T-01 共用，**串行**）、
  `pipeline_store.py`（与 T-02 共用）。

#### D-06 归档逐条结果非结构化【已确认】

- **证据（代码）**：`pilotstd/manager/organize/organizer.py:96-101` 把跳过原因写成
  `result["details"].append(f"跳过（无源文件）: {p.get_full_number()}")`；
  `_organize_notify.py:80-85` 用 `d.split(" -> ", 1)[1]` 反解析目录 ⇒ 下游只能靠字符串约定。
- **影响**：逐条归档结果无法被 API/UI 结构化消费（目前只有通知里一段文本）。
- **建议修法**：`result["items"] = [{number,name,from,to,outcome,reason}]`，保留 details 兼容；
  归档完成通知/页面从结构化条目取数。
- **验收标准**：归档 API 返回结构化逐条结果；通知失败明细/成功样本来自同源；测试锁定。
- **冲突点**：`organizer.py`、`_organize_notify.py`、`_builders_archive.py`（批次2/3 边界）。

### 批次4 · 任务 / 调度链路指标（P0/P1）

#### T-01 任务执行历史无 partial/计数/原因码，产生"全绿假象"【已确认】

- **证据（代码）**：`pilotstd/core/task_status.py:14-18` 仅 `success/error/skipped`；
  `pilotstd/core/db/_migrate_v78_task_run_observability.py:26-38` CHECK 约束；
  `_record()`（`task_status.py:97-119`）只写 status/error_message；`write_execution_record`
  （`task_history.py:45-80`）无计数字段。
- **生产样本**：`task_execution_history` 30 天 **全部 success（0 error/skipped）**，同时
  同期 `notification_log` 投递失败 577 行、`scan_complete` 出现"451 个无法识别"、
  查询失败 16 行——任务层看不到任何部分失败。
- **影响**：任务监控/停滞判定/成功率全部建立在"success"上，"部分成功"被算作成功；
  用户判断"系统健康"的结论不可信。
- **建议修法**：`status` 增 `partial`；执行记录增 `total/succeeded/failed/skipped` 计数与
  `error_code`（复用失败分类枚举）；装饰器/业务函数在收尾时回传计数（`mark_task_*` 扩展）。
- **验收标准**：扫描/下载/归档任务在部分失败时落 `partial` 且计数正确；生产 30 天分布能出现
  partial；`test_task_history_partial.py` 表驱动。
- **冲突点**：`task_status.py`、`task_history.py`、新迁移号（与 D-02/N-01/T-02 串行）、
  `docker/scheduler.py`（装饰器接线）、`docker/api/monitor.py`。

#### T-02 管道链路指标不可用（`pipeline_runs`）【已确认，生产覆盖原因待验证】

- **证据（代码）**：`pilotstd/task/pipeline_store.py:55-82` `update_step` 用**当前 step 状态**
  覆盖 `status` 列（无 run 终态字段）、`step_results` 只合并传入字典、无阶段 started/finished/
  duration；`docker/api/tasks.py:224-245` 透传。
- **生产样本**：`pipeline_runs` 30 天**仅 3 行**（2 行 `completed/scan`、1 行 `failed/query`），
  `step_results` keys 只有 `scan`（total/pdf/word/dup/files）与 `query`（count）；
  最近 11-30 的多批 Web 管道（scan_complete 42 行）未留下 download/normalize/archive 阶段记录。
- **影响**：无法回答"这一批从扫描到归档各阶段耗时/数量/失败"，链路级可观测性缺失；
  前端 TaskView 的阶段摘要只存在浏览器内存（刷新即丢）。
- **取证子项**：确认自动管道（`pilotstd/manager/facade/_auto.py` 路径）是否创建 `pipeline_runs`；
  为何 11-30 的多批运行未落录（是否走了不同入口/未传 run_id）。
- **建议修法**：run 级字段 `outcome(success/partial/failed/stopped)` + `finished_at`；
  每 step 记录 `started_at/finished_at/duration_ms/counts/failed_count`；所有管道入口统一创建 run。
- **验收标准**：连续 3 次 Web 一键处理与 1 次自动管道在 `pipeline_runs` 可见 5 阶段记录；
  每阶段耗时非空；`/api/tasks/runs/{run_id}` 返回链路指标；覆盖测试。
- **冲突点**：`pipeline_store.py`、`docker/api/tasks.py`、`docker/api/scan.py`、`_pipeline.py`、
  新迁移号（与 T-01 共用 schema 窗口，串行）。

#### T-03 任务失败/停滞原因无分类【已确认】

- **证据（代码）**：`task_history.py:63` 只截断 `error_message`；`docker/api/monitor.py:354-386`
  `error_summary = error_message`；`pilotstd/monitor/task_health.py:178-190` 停滞原因仅
  `never_run/overdue/consecutive_failures`。
- **影响**："错误摘要"是原始异常文本（可能含路径/URL/英文栈），无法按原因统计；停滞只有 3 类，
  无法表达"任务卡在下载阶段/外部站点不可达"。
- **建议修法**：任务失败增加 `error_code`（复用 `failures`/`defense_probe_classify` 枚举 +
  `external`/`config`/`data`/`unknown`）；停滞原因扩展 `stage_stuck`（结合 D-02 阶段）。
- **验收标准**：任务历史/监控页展示 error_code + 可读文案；30 天回放能分类；测试覆盖。
- **冲突点**：`task_history.py`、`monitor.py`、`task_health.py`（与 T-01 同窗口，串行）。

#### T-04 任务监控页无链路级视图【已确认】

- **证据（代码）**：`web/src/views/MonitorTasksView.vue` 全页仅任务级（最近状态/成功率/停滞/
  最近 5 次执行），无"管道运行"维度；i18n 键（`web/src/locales/zh-CN.json` `monitor_tasks.*`）
  也只有任务级列。
- **影响**：用户看不到"查询→下载→归档"整链哪一段掉队，只能分别看通知。
- **建议修法**：新增"管道运行"区块（或任务行展开显示阶段链），数据来自 T-02；停滞原因链接到阶段。
- **验收标准**：页面可见 5 阶段 + 每阶段耗时/计数；有一个失败阶段的运行能定位到阶段；前端测试。
- **冲突点**：`MonitorTasksView.vue`、`web/src/api/monitorTasks.ts`、`TaskView.vue`（批次1 改过，
  注意 worktree 合并顺序）。

#### T-05 两个历史入口口径不一致【已确认】

- **证据（代码）**：`docker/api/scheduler.py:84-102`（`/api/scheduler/history` 返回 DB 原始
  `status`）vs `docker/api/monitor.py:354-386`（`/api/monitor/task-runs` 返回归一 `result`）；
  `SchedulerStatus.vue` 与 `MonitorTasksView.vue` 各自消费。
- **影响**：同一任务在两页显示不同状态名（`error` vs `failed`），排障时对不上账。
- **建议修法**：统一为一个任务运行历史接口（或明确文档化两个口径的适用场景），前端复用。
- **验收标准**：两页对同一 run 显示一致；API 契约测试；`docs/architecture/modules/core.md` 记录。
- **冲突点**：两个 API 文件 + 两个 Vue 文件；与 T-04 同批。

### 批次5 · 数据口径 / 文档 / 契约收口（P2，清零验收）

#### C-01 历史通知数据口径不可回溯（event_type 类别化、body 空、level 缺失）【已确认】

- **证据**：30 天 `notification_log` 中 `event_type='batch_summary'` 1360 行（历史聚合行用类别名，
  真实事件已丢；当前代码 `aggregate_buffer.py:459-468` 已改为取首条真实事件名，属**历史数据**）；
  `notify_event=''` 8 行（`test` 事件）；部署前 body 空 437 行（15 事件，附录表）。
- **影响**：历史通知无法按真实事件/级别统计；审计/验收做基线对比时口径混杂。
- **建议修法**：① API/导出对历史行标注 `legacy=true` 或按 `notify_event` 回填可回填部分；
  ② 新行强制 `level` 列（N-01）+ 真实 `event_type`（已有）+ 契约测试；③ 运维文档写明
  "2026-11-30 前数据不可按事件/级别回溯"。
- **验收标准**：新数据 `event_type` 为真实事件的覆盖率 100%（聚合行可下钻）；历史行在文档中
  有明确口径说明；API 抽样 `level` 非空率 100%。
- **冲突点**：`notification_logs.py`（与 N-01 同文件，**串行**）、`docs/ops/` 附录。

#### C-02 `query_aggregate.py` 文档漂移（POST/默认关闭）【已确认】

- **证据（代码）**：`docker/api/query_aggregate.py:1-8` 模块 docstring 写"`POST /api/query/aggregate`"
  与"默认关闭（`query.aggregate.enabled=false`）⇒ 返回 409"；实际是 `GET`
  （`:126`），默认开启（`pilotstd/query/aggregation.py:50-52` `CONFIG_ENABLED: True`）；
  `:28,137` 注释同旧口径。
- **影响**：开发/联调按文档会调错方法；409 说明误导（默认不会 409）。
- **建议修法**：改 docstring/注释与实际一致；`docs/architecture/modules/query.md` 已有正确口径，
  以代码为准同步。
- **验收标准**：docstring 与路由/默认值一致；`python -m pytest tests/test_check_docs_drift.py -q` 绿。
- **冲突点**：`docker/api/query_aggregate.py`（与批次1 的 Q-06 同文件，**串行**）。

#### C-03 聚合 item 级可下载性字段缺失【已确认】

- **证据（代码/文档）**：`docker/api/query_aggregate.py:35-46` `AggregateItemView` 无
  `downloadable`；UI 靠 `getDownloadCapabilities` 二次请求补齐
  （`AggregateSearchView.vue:112-120`）；生产验收记录 §4 亦记为遗留
  （`docs/ops/2026-11-30-production-acceptance-v232-v235.md:59`）。
- **影响**：聚合页每条结果需要额外请求/徽标可能为空；结果条目字段不完整（颗粒度：单条结果的可
  行动信息应一次给全）。
- **建议修法**：聚合服务在 `_rank` 已算出 `downloadable`，直接进 `AggregateItem`/响应模型；
  前端移除二次请求（保留能力接口给详情页）。
- **验收标准**：聚合响应每条含 `downloadable` 且与 `/api/download/capabilities` 一致率 100%；
  前端不再发批量能力请求（或仅对缺失项）；契约测试。
- **冲突点**：`aggregation.py`、`query_aggregate.py`、`AggregateSearchView.vue`（与 Q-05/Q-06 同文件，串行）。

#### C-04 测试矩阵 / 门禁收口（清零验收）【已确认】

- **证据**：本次缺口对应测试现状——输入形态无矩阵（Q-09）、通知级别矩阵仅 1.5K 映射测试
  （N-01/N-02）、正文契约未测 title/prefix（N-03）、链路指标无生产覆盖（T-02）、
  归档失败类型无断言（D-01）。
- **建议修法**：按 §五测试矩阵补齐；门禁侧不新增 gate，复用 G-013（`fix:` 带测试）/
  G-031（文档同步）/G-052（docs drift）约束每个批次。
- **验收标准**：批次1~4 合并后，§五矩阵每行至少 1 个自动化用例；`scripts/check_all.sh --ci` 绿；
  生产回归（只读）抽检指标达标（body title 重复 <1%、level 一致率 100%、失败明细类型 unknown<20%）。
- **冲突点**：`tests/` 全局（各批次按文件分属，不同批次不并行改同一测试文件）。

---

## 四、修复批次设计（依赖图 / 文件冲突 / 清零路径）

### 4.1 批次与依赖图

```
批次0（本次审计，已完成）
   └─ 交付：本文档 + 生产证据附录 + index 索引
        │
0.237 lane（通知级别/文案，先合并）──┐
0.238 lane（parse_std_number 修）───┤ 外部前置：先于批次1/2 合并
                                     ▼
批次1（P0）查询输入形态/结果分类 ──┬─→ 批次2（P0/P1）通知级别/正文契约
   Q-01..Q-10, W-01                │      N-01..N-05
                                   │        │
                                   └────────┴─→ 批次3（P1）下载/归档逐条状态
                                                    D-01..D-06
                                                         │
                                                         ▼
                                              批次4（P1）任务链路指标
                                               T-01..T-05
                                                         │
                                                         ▼
                                              批次5（P2）收口/清零验收
                                               C-01..C-04
```

**为什么这样排**：
1. 批次1 最后（在 0.238 后）——它依赖 `parse_std_number` 的形态能力；批次1 的"输入分类层"要在
   解析器稳定后定契约。
2. 批次2 紧跟 0.237——同一批文件（`_builders_batch.py`/`event_spec_data.py`/`aggregate_buffer.py`）
   必须等 0.237 合并后改，否则冲突。
3. 批次3 依赖批次2 的"失败态级别/错误分类"基础设施（i18n 键、失败明细块），且两者都动
   `_builders_archive.py` 边界，需串行。
4. 批次4 依赖批次3 的 `partial`/阶段枚举（D-05 与 T-01 共模型），且迁移号需串行。
5. 批次5 是清零验收（数据口径/文档/契约测试），必须在 1~4 全绿后做，避免返工。

### 4.2 文件冲突点（同文件多批次 ⇒ 串行/同 owner）

| 文件 | 涉及缺陷 | 处理 |
|---|---|---|
| `pilotstd/manager/scheduled_service.py` | Q-01, Q-02, Q-03 | 批次1 内串行（建议同一个 PR，按 Q-02→Q-01→Q-03 顺序） |
| `pilotstd/manager/facade/_query_subsystem.py` | Q-01, Q-03, Q-04 | 批次1/2 共用；Q-04 在 0.237 后由批次2 owner 改 |
| `pilotstd/core/notification/_builders_batch.py` | Q-04, N-02, N-03 | **0.237 已合并**；批次1/2 基于 0.237 之上改（Q-04 计数载荷、N-02 级别） |
| `pilotstd/core/notification/aggregate_buffer.py` | N-03 | 0.237 已修主体；批次2 只补契约测试，避免重复改 |
| `pilotstd/core/notification/event_spec_data.py` | Q-04, N-02 | 批次1/2 串联（同一 owner 或先后 PR） |
| `pilotstd/query/aggregation.py` | Q-05, Q-06, C-03 | 批次1 内串行；C-03 放批次5 前完成（同文件） |
| `docker/api/query_aggregate.py` | Q-06, C-02, C-03 | 批次1 改响应契约，C 项在批次5 收口 |
| `pilotstd/core/db/_migrate_v79_*.py`（新） | N-01 | 迁移号第一位（schema 窗口），批次2 先占 |
| 后续迁移 v80/v81（新） | D-02, T-01, T-02 | 按批次3→4 顺序排号；**禁止并行建迁移** |
| `pilotstd/core/task_status.py` / `task_history.py` | D-05, T-01, T-03 | 批次3/4 共用；D-05 与 T-01 合并成同一次模型改造（建议同 PR） |
| `pilotstd/task/pipeline_store.py` | T-02 | 批次4 独占 |
| `docker/api/notification_logs.py` | N-01, C-01 | 批次2 改列，批次5 历史口径（同文件串行） |
| `web/src/views/TaskView.vue` | Q-10, Q-07（跳转）、T-04（若加链路区） | 批次1/5 分先后 |
| `web/src/views/MonitorTasksView.vue` | T-04 | 批次4 |
| `docs/architecture/modules/query.md` | Q-07, Q-10 | 批次1 文档同批 |
| `docs/architecture/modules/core.md` | N-01, T-01, D-02 | 各批次同批（G-031） |
| `docs/architecture/`（schema） | N-01/D-02/T-01 迁移 | 每次迁移同批更新 |

### 4.3 预计批次数与清零判据

- **批次数量**：4 个修复批次 + 1 个收口批次 = **5 批**（外加 0.237/0.238 两个外部前置）。
- **清零判据**（全部满足才算"颗粒度清零"，缺一不算）：
  1. 31 条缺陷全部 `completed`（无"不修"，证据不足项已完成取证并给出结论）；
  2. 生产只读抽检：body 含 title 比例 <1%、level 与 builder 一致率 100%、归档失败 `unknown`
     占比 <20%、新任务 partial 可观测、pipeline 5 阶段覆盖 ≥95%；
  3. 每个缺陷至少 1 个自动化用例（§五矩阵），`check_all.sh --ci` 绿；
  4. 文档：`query.md`/`core.md`/`architecture.md`（schema）与本文档状态同步，`docs/index.md` 更新。
- **2026-12-01 收口结论（v0.245.0）**：判据 1/3/4 已满足（31 条代码侧闭环、本次收口测试补齐、
  文档同步）；**判据 2（生产抽检）尚待生产部署 0.242~0.245 后按 §九「待生产复核」行执行**——
  当前生产仍为旧版本（审计时 schema 78），属外部证据缺口，不是代码遗留。

---

## 五、测试矩阵建议（按缺陷类型）

| 测试文件（建议新增/扩展） | 覆盖缺陷 | 用例形态 |
|---|---|---|
| `tests/test_std_input_shape_matrix.py` | Q-01/Q-05/Q-09 | ≥12 输入形态 × 2 解析入口（`parse_std_number`/`scan.StandardParser`）表驱动 |
| `tests/test_query_input_contract.py` | Q-02/Q-10 | 混入不可解析行时 target/下载对齐、三入口状态映射 |
| `tests/test_query_stats_contract.py` | Q-03/Q-04 | 结果组合 → stats 五类之和 == total；通知载荷计数 |
| `tests/test_query_aggregate_input_shape.py` | Q-05/Q-06 | 8 形态 × 逐站失败分类 → `input_shape/result_status/error reason` |
| `tests/test_pending_requery_lines.py` | Q-08 | N 行输入 ⇒ N 条逐行结果（含非法行） |
| `tests/test_notification_level_column.py`（新迁移） | N-01/C-01 | 新行 level 落库；旧行回退；分布一致 |
| `tests/test_notification_level_matrix.py` | N-02 | 3 事件 × (0/部分/全失败) × level/title |
| `tests/test_notification_body_granularity.py`（扩展） | N-03/N-04 | 单条聚合 body 不含 title/prefix；标题含对象 |
| `tests/test_notification_error_redaction.py` | N-05 | 4 渠道异常文本脱敏；`bot<id>:` 不透出 |
| `tests/test_archive_failure_types.py` | D-01 | 8 类归档错误 → error_type 映射；通知明细 |
| `tests/test_favorite_stage_machine.py` | D-02/D-05 | 阶段流转/时间戳/partial 判定 |
| `tests/test_download_failure_persist.py` | D-03 | 失败行 reason_code 落库率 100% |
| `tests/test_task_history_partial.py` | T-01/T-03 | 部分失败 → partial + 计数 + error_code |
| `tests/test_pipeline_run_metrics.py` | T-02 | 5 阶段记录/耗时/终态；API 契约 |
| 前端：`web/src/views/DownloadQueue.test.ts` 等 | D-04/T-04/Q-08 | 展开逐条失败、链路视图、逐行结果 |

---

## 六、验证方式与门禁预检

- **本审计提交（docs-only）**：
  - `python -m pytest tests/test_check_docs_drift.py -q`（文档 API 路径/交叉引用合法性）；
  - `bash scripts/check_all.sh --fast --guards --local` 与 `--ci` 全绿；
  - G-031：本次只改 `docs/`，不触发模块文档映射；`docs/index.md` 同批加索引；
  - 版本：纯文档 PR（`docs(...)`）默认**免 VERSION bump**（门禁要求时按规范）。
- **后续修复批次**（供执行者预检）：
  - 迁移：`docs/architecture.md` + `schema_version` 断言同批；新迁移号串行；
  - G-013：`fix:` 必须带测试（每缺陷 ≥1 用例）；
  - G-047：新增中文日志/文案走 i18n 或 `# i18n-allow`；
  - G-055：新增 UI 字面量走基线流程（前端改动四件套）；
  - G-031/docs_sync：`pilotstd/core|manager/` 改动同批模块文档；
  - `python -m pytest tests/test_check_docs_drift.py -q` 防 dead_api。

---

## 七、已确认 vs 待验证（诚实分级）

> 本节的「已确认/待验证」是 **2026-12-01 审计当时**的分级快照；**收口后的权威状态见 §九**
> （逐条 已修复版本 / 测试证据 / 生产复核下一步），本节保留历史口径用于追溯。

**已确认（代码 + 生产证据）**：Q-01（代码+生产样本）、Q-03、Q-04（级别 0.237 已修、计数仍缺）、
Q-05（代码+生产）、Q-08、Q-10、N-01（代码+API 抽样）、N-02、N-04、N-05（安全）、
D-01、D-02（代码+生产表数据）、D-04、D-05、D-06、T-01（代码+30 天全 success）、
T-02（代码+3 行生产）、T-03、T-04、T-05、C-01、C-02、C-03、C-04。

**已修待生产复核**：N-03（0.237/PR #98 已把聚合单条 body 改为取 `ensure_body` 结果；
生产新样本 body 含 title 比例 <1% 的复核列入批次2）。

**已确认（代码）/生产因果待验证**：Q-02（元组错位确定；生产 query_failed 标识变形为强相关，
需一次受控复现闭环）、Q-06（分类缺失确定；"未收录 vs 站点失败"生产分布需聚合 API 取样）。

**待验证（证据不足，列为批次内取证子项，不是"不修"）**：D-03（生产 reason_code 覆盖率 0%，
需确认是否旧行）、T-02 的"为何 30 天仅 3 行"（入口/run_id 链路需复核）。

**需要用户决策**：N-05 中"已泄漏 token 的轮换时机与影响面"（安全处置，需用户/运维窗口）。

---

## 八、生产证据索引

- `docs/ops/2026-12-01-production-notification-30d-evidence.md`：近 30 天 `notification_log`
  全量统计（body 空率/标题重复/级别分布/error_msg/事件计数）、部署前后基线、任务/管道/下载表证据、
  只读自证与敏感信息处置。
- 既有基线：`docs/ops/2026-11-29-notification-granularity-audit.md`（近 7 日）、
  `docs/ops/2026-11-30-production-acceptance-v232-v235.md` §3（正文颗粒度前后对比）。

---

## 九、收口状态（2026-12-01，v0.245.0，批次5 C-04）

> 权威状态表：31 条逐条给出「已修复版本 / 自动化证据 / 生产复核或遗留」。
> 状态口径：`✅` = 代码 + 自动化测试闭环；`🟡` = 代码已修复、**生产侧证据待补**；
> `⚠️` = 已修复主体但含门禁性遗留（需后续拆分，非用户决策）。
>
> **统计**：31/31 代码侧闭环。`✅` 21 条；`🟡` 9 条（待生产复核，均因生产尚未部署
> 0.242~0.245，属外部证据缺口）；`⚠️` 1 条（Q-07：查询页内联按钮受 G-010 行数门禁）。
> 另有 1 条**用户决策项**（N-05 历史 token 轮换）已并入 🟡 行说明。

### 9.1 批次1 · 查询输入/结果分类（0.239/0.241 + 本批补口）

| # | 缺陷 | 状态 | 已修复版本 | 自动化证据 | 生产复核 / 遗留下一步 |
|---|---|---|---|---|---|
| Q-01 | `/api/query` 静默丢弃不可识别输入 | 🟡 | 0.241.0（PR #103） | `tests/unit/core/test_query_input_parse.py`（29）、`tests/unit/manager/test_query_result_classification.py`、`tests/integration/test_query_input_e2e.py`、`test_docker_api.py` 四分类契约 | 部署 0.241+ 后抽 1 批含非法行：断言 `len(results)==len(inputs)`、`stats.unrecognized>0` |
| Q-02 | 入口元组契约错位（含 `download_by_numbers`） | ✅ | 0.241.0（`query_by_numbers`）+ **0.245.0（本批补 `download_by_numbers` 按原下标对齐）** | `tests/unit/manager/test_query_input_contract.py`（3：错位防护/采标跳过/全不可解析）、`test_query_input_e2e.py` | 无（纯代码契约，测试锁定） |
| Q-03 | 统计维度缺失（errors/pending/exact） | 🟡 | 0.241.0 | `test_query_result_classification.py`（`total=found+not_found+unrecognized+failed`）、`test_docker_api.py` | 部署后抽样 `POST /api/query` 的 stats 五类之和==total |
| Q-04 | 批量汇总正文缺计数 / `failed_items` 恒空 | 🟡 | 0.241.0（载荷补计数/failed_items）+ 0.242（级别矩阵） | `tests/unit/core/notification/test_query_notification_classification.py`、`tests/unit/manager/facade/test_query_finalize_notifications.py` | 部署后抽样 `batch_query_summary` 正文出现「命中/未收录/未识别/失败」四计数 |
| Q-05 | 聚合输入形态分类缺失 | ✅ | 0.239.0（PR #101） | `tests/test_query_aggregation.py`（形态矩阵/归因）、`web/src/utils/queryKind.test.ts`、`AggregateSearchView.granularity.test.ts` | 无 |
| Q-06 | 聚合结果分类 / 逐站失败原因不可分类 | ✅ | 0.239.0 | `tests/test_query_aggregation.py`（`sites_detail`/`error_kind`/四种 `reason`）、`AggregateSitesStatus.test.ts`、`AggregateEmptyState.test.ts` | 无 |
| Q-07 | 名称查询入口分裂、查询页无名称入口 | ⚠️ | **0.245.0（本批：`query.md` 名称查询入口矩阵 + `/aggregate?q=` 深链）** | `web/src/views/AggregateSearchView.test.ts`（深链带入并检索 / 无参数不检索）、`docs/architecture/modules/query.md`「名称查询入口矩阵」 | **遗留 1 项**：查询页内联「按名称查询」按钮——`TaskView.vue` 有效行 463/警告档基线 472，加按钮即触发 G-010「警告档不允许增长」；需先拆 TaskView 再补（门禁性约束，非用户决策） |
| Q-08 | 多行粘贴无逐行结果状态 | ✅ | **0.245.0（本批）** | `tests/test_pending_requery_lines.py`（N 行⇒N 条/line_no/只确认 matched）、`web/src/views/PendingView.test.ts`（逐行状态+「无法识别」标签） | 无 |
| Q-09 | 输入形态矩阵无测试锁定 | ✅ | 0.241.0 + **0.245.0（跨层矩阵断言）** | `tests/unit/core/test_query_input_parse.py`（29 形态）、`tests/test_granularity_batch5_closure.py::test_input_shape_matrix_across_layers` | 无 |
| Q-10 | 三入口结果判定口径不一致 | ✅ | 0.241.0（四分类）+ **0.245.0（待确认接口透出 `result_kind` + `query.md` 三入口映射表 + 跨入口断言）** | `test_query_result_classification.py`、`tests/test_pending_requery_lines.py`、`tests/test_granularity_batch5_closure.py::test_four_classification_total_equals_sum_of_parts` | 无（聚合页按 `confidence` 映射固定：exact/keyword→matched，文档锁定） |
| W-01 | 名称查询能力分散、无信息架构定义 | ✅ | **0.245.0（本批）** | `docs/architecture/modules/query.md`「名称查询入口矩阵」（6 类输入 × 入口 × 行为） | 无（纯文档，关系图见 Q-07） |

### 9.2 批次2 · 通知级别/文案/正文（0.237/0.240/0.242）

| # | 缺陷 | 状态 | 已修复版本 | 自动化证据 | 生产复核 / 遗留下一步 |
|---|---|---|---|---|---|
| N-01 | 通知 level 未落库、API 派生不可靠 | ✅ | 0.242.0（迁移 v79） | `tests/test_notification_level_column.py`（补列/回填/幂等/写路径/API 列优先） | 无（历史回填口径见 §九.6 / ops §11） |
| N-02 | 有失败仍发 info（3 类完成事件） | ✅ | 0.242.0 | `tests/test_notification_level_matrix.py`（4 事件 × 0/部分/全失败） | 无 |
| N-03 | 聚合单条 body=全文渲染（含标题/级别前缀） | 🟡 | 0.237.0（产生点）+ 0.240.0（`ensure_body` 契约，三出口） | `tests/test_notification_query_level_text.py`、`tests/test_notification_body_contract.py`（47 构建器遍历 + 落库/发送出口）、`tests/test_granularity_batch5_closure.py::test_body_contract_and_failure_level` | 部署后按 ops 附录 §11 SQL 抽样：`body` 含 title 占比 <1%、空 body=0 |
| N-04 | 通知标题无对象/批次标识 | ✅ | 0.242.0 | `tests/test_notification_level_matrix.py`（标题参数化）、`test_notification_query_level_text.py` | 无（历史标题不可区分，已声明） |
| N-05 | `error_msg` 含渠道凭据明文（安全） | 🟡 | 0.242.0 | `tests/test_notification_error_redaction.py`（4 渠道/落库/日志出口/函数矩阵） | 生产新失败行 `error_msg LIKE '%bot%:%'`=0 待抽样；**历史已泄漏 token 需轮换（用户决策/运维窗口）** |

### 9.3 批次3 · 下载/归档/规范化逐条状态（0.243.0）

| # | 缺陷 | 状态 | 已修复版本 | 自动化证据 | 生产复核 / 遗留下一步 |
|---|---|---|---|---|---|
| D-01 | 归档/规范化失败类型恒 `unknown` | ✅ | 0.243.0 | `tests/test_archive_failure_types.py`（13：分类矩阵/结构化 items） | 无（细分 `reason_code`；通知 4 列映射闭合） |
| D-02 | 收藏下载链无阶段细分/时间 | ✅ | 0.243.0（迁移 v80 三列） | `tests/test_favorite_stage_machine.py` | 无 |
| D-03 | 下载失败 `reason_code` 生产覆盖率 0% | 🟡 | 0.243.0（落库顺序修正） | `tests/test_download_failure_persist.py`（11：失败行 reason_code 非空率 100%） | 部署后取新失败行：`reason_code` 非空率 100%、`/api/download/failures` 有分类计数（旧 6 行为分类上线前数据） |
| D-04 | 下载队列页不展示逐条失败/原因 | ✅ | 0.243.0 | `web/src/views/DownloadQueue.test.ts`、`GET /api/tasks` `TaskItem.result` | 无 |
| D-05 | 批级 `partial` 状态缺失 | ✅ | 0.243.0 | `tests/test_pipeline_item_status.py`（partial 判定）、`tests/test_pipeline_items_store.py`、`tests/test_granularity_batch5_closure.py::test_item_status_partial_through_store` | 无 |
| D-06 | 归档逐条结果非结构化 | ✅ | 0.243.0 | `tests/test_archive_failure_types.py::test_organize_emits_structured_items`、载荷透出 | 无 |

### 9.4 批次4 · 任务/调度链路指标（0.244.0 lane）

> 本分支基于 0.243 主线，0.244 在 `feat/task-chain-metrics` lane（合并顺序 0.244→0.245）。
> 证据取自该 lane 的测试与 CHANGELOG（合并后即在 main）。

| # | 缺陷 | 状态 | 已修复版本 | 自动化证据 | 生产复核 / 遗留下一步 |
|---|---|---|---|---|---|
| T-01 | 任务历史无 partial/计数/原因、全绿假象 | 🟡 | 0.244.0 lane（迁移 v81） | `tests/test_task_history_partial.py`（partial/计数矩阵/历史行不伪造） | 合并+部署后：`task_execution_history` 30 天出现 partial/error 分布 |
| T-02 | `pipeline_runs` 链路指标不可用（30 天仅 3 行） | 🟡 | 0.244.0 lane（v81 阶段指标 + 自动管道接线） | `tests/test_pipeline_run_metrics.py`（5 阶段/终态/API） | 合并+部署后：连续 3 次 Web 一键处理 + 1 次自动管道可见 5 阶段记录 |
| T-03 | 任务失败/停滞原因无分类 | ✅ | 0.244.0 lane | `tests/test_task_history_partial.py`（结构化 reasons/last_failure_reason_code） | 无（合并后生效） |
| T-04 | 任务监控页无链路级视图 | ✅ | 0.244.0 lane | `web/src/components/monitor/PipelineRunsPanel.test.ts`、`MonitorTasksView.test.ts` | 无 |
| T-05 | 两个历史入口口径不一致 | ✅ | 0.244.0 lane | `tests/test_task_history_partial.py`（两入口共用 `monitor/task_runs.py` 映射） | 无 |

### 9.5 批次5 · 数据口径/文档/契约收口（0.245.0，本分支）

| # | 缺陷 | 状态 | 已修复版本 | 自动化证据 | 生产复核 / 遗留下一步 |
|---|---|---|---|---|---|
| C-01 | 历史通知数据口径不可回溯 | 🟡 | 0.245.0 | `tests/test_notification_log_level_filter.py`（level 只读筛选/非法值 422）、`docs/ops/...evidence.md` §11（分界版本/字段矩阵/只读 SQL）、`docs/onboarding/08-known-boundaries.md` #31、`core.md` 已知边界 | 部署 0.242+ 后按 §11 SQL 取「分界后」样本统计（历史不回填） |
| C-02 | `query_aggregate.py` 文档漂移（POST/默认关闭） | ✅ | 0.245.0 | 代码 docstring/注释修正（`docker/api/query_aggregate.py`、`pilotstd/query/aggregation.py`、`defaults.py`）、`gates.md`/`governance-principles.md`/`core.md`/计划存档注记；`check_docs_drift.py` 0 违规 | 无 |
| C-03 | 聚合 item 级可下载性字段缺失 | ✅ | 0.245.0 | `tests/test_query_aggregate_api.py::TestAggregateItemCapability`（5：GB/非国标/异常降级/批量一次/旧字段兼容）、`tests/test_granularity_batch5_closure.py::test_aggregate_item_capability_matches_capability_service`、`web/src/views/AggregateSearchView.test.ts`（内联优先/仅缺失项回退） | 无（12s 硬预算既有用例继续锁定，能力解析在检索后批量一次） |
| C-04 | 测试矩阵/门禁收口 | ✅ | 0.245.0 | 本节状态表 + `tests/test_granularity_batch5_closure.py`（10 例跨模块）+ `tests/unit/manager/test_query_input_contract.py`（3）+ `tests/test_pending_requery_lines.py`（3）+ `tests/test_notification_log_level_filter.py`（8）+ `tests/test_query_aggregate_api.py` 能力 5 例；`check_all.sh --fast --guards --local` 与 `--ci` 全绿；`check_docs_drift.py` 0 违规 | 生产复核项见各 🟡 行（外部证据） |

### 9.6 收口统计与遗留清单

| 分类 | 条数 | 说明 |
|---|---:|---|
| `✅` 已修复（代码+自动化测试，无待办） | 21 | Q-02/05/06/08/09/10、W-01、N-01/02/04、D-01/02/04/05/06、T-03/04/05、C-02/03/04 |
| `🟡` 已修复（代码）+ 待生产复核 | 9 | Q-01/03/04、N-03、N-05、D-03、T-01/02、C-01 |
| `⚠️` 已修复主体 + 门禁性遗留 | 1 | Q-07（查询页内联按钮，G-010 行数门禁） |
| **合计** | **31** | 代码侧 31/31 闭环 |

**遗留清单（均附原因与下一步）**：

1. **生产复核（9 条 🟡）**：需生产部署 0.242~0.245 后按各行「生产复核」列抽样。
   这属**外部证据缺口**（生产红线：不写库、不重启；由运维在维护窗口升级），不是代码遗留。
2. **Q-07 查询页内联「按名称查询」按钮**：`TaskView.vue` 有效代码行 463 / G-010 警告档基线 472，
   新增按钮会触发「警告档不允许增长」。下一步：拆分 TaskView（如把查询/下载面板抽子组件）后
   再补按钮；当前名称查询入口已由聚合页 `?q=` 深链 + 入口矩阵覆盖，不阻塞使用。
   **需用户/架构决策**：是否接受"按名称查询统一走聚合页（不回流查询页）"的信息架构。
3. **N-05 历史已泄漏 token 轮换**：**需用户决策**（安全处置时机与影响面；本批不改生产凭据）。
4. **G-010 长期**：`TaskView.vue`（463）/`aggregation.py`（350+）等文件应继续拆分，避免后续批次
   无法在目标文件上做增量；本批通过 API 层注入能力字段避免 query 模块膨胀。

