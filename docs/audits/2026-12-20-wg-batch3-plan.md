# WG 批3 N0：WG-11 → WG-10 → WG-09 合并只读方案（已获用户批准，按此实施）

> 基线 main `c365183b7a1e1756ef9165e265749407f76e822b`（v0.279.0）。**本文只是 N0 方案，不写码**。三项同为 Win 本地只读消费面，无新表、无迁移（schema 保持 v94）。

## 0. 交付节奏与共享文件

- 顺序固定 **WG-11 → WG-10 → WG-09**，同一 lane 串行，不并行；WG-09 只通过前两项的纯读服务取数。
- 最终一个 feat PR、一次 PR CI、单一版本 **v0.280.0**；PR 全绿后先合并，**等这次 main push CI 整个完成**才做发布相关观察，不并发合并。之后下载该版 exe 做隔离副本冒烟与页面验收。
- 共享文件只在串行尾端/各自顺序内改：`pilotstd/ui/main_window/parts/_ui_setup_ops.py`（追加三项入口，WG-11 只增公告管理 tab 不增工具项）、三语 `pilotstd/i18n/{zh_CN,zh_TW,en}.json`、`CHANGELOG.md`、`VERSION`/`pilotstd/__init__.py`、`docs/testing/testing-baseline.md`、台账/审计/模块文档。
- 三个新增主页面均用现有 `BaseDialog/BaseButton/BaseTable/BaseInput/BaseSelect`，三语；新页面各自独立模块，避免把已完成的公告/查询/通知/状态/备份对话框继续撑大撞 G-010。
- GUI 回归追加到既有 `tests/gui/test_main_window_core.py`（不新增 tests/gui 顶层文件，保持 test-gui-unit 的排序取模分组稳定）。

## 1. WG-11 公告统计 / 对账（并进 WG-01 公告管理面）

### 界面
- 在既有“公告管理（本机）” `QTabWidget` 增加第3页 **统计/对账**（前两页列表、失败明细不变）。独立 `AnnouncementStatsPanel(QWidget)`，公告对话框只增加少量挂载代码。
- 顶部固定四卡/概览：**本机公告数（announcements 头表） / 标准记录数（announcement_record 行）/ 已匹配记录数 / 今日新增记录数**；并显示来源分布 GB/HB/DB、有效解析状态 completed/pending/failed 计数、最近本机更新时间（可由统计接口返回）。
- 下方对账表：来源、公告号、源站声明条数、实际入库条数、差值；只读。上方注明 **已检查组数 / 无声明未检查组数**，避免“0 不一致”被误解为全部公告已对平。无网络、无写入、无修复按钮。

### 数据源/字段
- 新纯本地 `pilotstd/announce/local_stats.py`，由 facade 暴露只读方法：
  - `announcement_overview(db, *, today: date | None = None)`：
    - `total_announcements=COUNT(*) FROM announcements`；
    - `total_records, matched_records` = `announcement_record` 的 `COUNT(*)` 与 `SUM(CASE WHEN matched=1...)`（同 Web `get_announce_stats` 的“已匹配”口径）；
    - `today_new_records` = `announcement_record.fetched_at` 的本地日期等于 today 的行数（today 可注入以测试，缺省本地今天）；
    - `by_source`：每来源的公告头数、标准记录数；`by_parse_status`：按 WG-01 同一 `resolve_parse_status` 从 `announcements.parse_status` + 明细数推导 completed/pending/failed；
    - `latest_updated_at` = announcements 最大 updated_at。
  - `announcement_reconcile(db)`：
    - 直接复用既有 `pilotstd.announcement.reconcile.find_announcement_count_mismatches(db)`，口径不变：按 `source_site + TRIM(announce_no)` 聚合，声明=`MAX(standard_count)`，实际=`COUNT(*)`，仅返回有声明且不等的组，字段 source_site/announce_no/declared/actual/diff；
    - 新增只读覆盖计数查询：`checked_groups`（有非空声明）、`unchecked_groups`（声明为空/无声明）。0 条记录的公告在现有对账口径下没有声明，只计入 WG-01 待解析/失败统计，**不将其伪造成对账差异**。
- 严禁 `SUM(standard_count)`（同公告多行共享会 N² 膨胀）；统计直接 `COUNT(*)`，与 Web `/api/announce/stats` 同口径。无缓存，打开/刷新重新读本机 SQLite。

### 边界
- 只读统计/展示；不抓取、不自动重解析、不自动修复、不写审计/报告表；不调用 Web `/api/announce/*`，不受 A/B 开关或 Web 可达性影响。
- 不新增“公告审计”数据库或后台任务；不改 announcements/record 写入路径。

### 验收
- 合成库含多来源、同号不同来源、多公告同标准号、匹配/未匹配、有声明不一致（如 declared=5 actual=3 diff=-2）、standard_count NULL、0明细pending/failed：
  - 四计数/来源/有效状态与逐行 SQL 对照；today 注入边界正确；同标准跨公告不会被 SUM 膨胀；
  - 对账只列有声明不一致，checked/unchecked 覆盖数正确；调用前后关键表全字段快照不变（只读）；
- 真实 Dialog：切到统计/对账 tab、四卡/覆盖提示/差异表内容/三语标题正确，刷新不丢前两tab。

## 2. WG-10 下载队列独立页

### 界面
- 新工具菜单入口 **下载队列**，`DownloadQueueDialog` 独立只读页（与既有“任务管理”分开，不替换原任务中心）。
- 顶部摘要卡：全部条目数、pending、running、retrying、failed、skipped、success（按实际出现状态兼容展示）；另显示“可重试失败条数”（只读聚合，不触发重试）。
- 筛选：状态下拉（全部+上述状态）、标准号/名称关键词、刷新。表格列：状态、标准号、标准名称、来源、下载重试 `retry_count/max_retries`、队列尝试 `queue_attempts`、失败原因码/错误摘要、下次重试时间、最后更新时间、任务标识（展示截短）。详情区只读显示完整错误/原因/保存路径（本地路径仅显示，不打开、不写）。
- 空库/无下载行明确空态“本机尚无下载队列记录”。只读页面不提供取消/暂停/删除/手动重试按钮；生命周期动作继续走原下载/任务中心既有路径，避免独立页制造第二套写入控制。

### 数据源/字段
- 不新表：读现有 `task_queue`，**仅 `task_type='download'`**，按 `updated_at DESC, task_id` 稳定排序，默认最多200条/分页。
- 新 `pilotstd/download/local_queue_view.py`（纯只读）：
  - `list_download_queue(db, *, status="", keyword="", page=1, page_size=100)` 与 `download_queue_summary(db, *, today?)`；
  - 行公共字段来自列：`task_id,status,total_items,completed_items,failed_items,created_at,updated_at,error_log,reason_code`；
  - `result_json` 由 `DownloadTaskStore.persist` 写入的单条下载负载只读解析：`standard_number,standard_name,source_site,download_url(不展示整段),retry_count,max_retries,saved_path,error_message,reason_code,retryable,next_retry_at,queue_attempts`；缺失用列值/空串兜底；
  - JSON 损坏或非字典行不静默丢弃：保留为“异常队列负载”行（payload_valid=False，显示原 error_log/task_id/status），摘要单独计 bad_payload，避免误导为空；
  - 状态直接显示 DB 原值，i18n 已知映射 pending/running/success/failed/skipped/retrying/paused/completed/cancelled，其他回退原码；**success(成功) 与 skipped(采标等业务跳过) 不混为失败**；
  - “可重试失败”仅用既有 `failure_queue` 的 is_retryable/classify_message 口径读展示，不新建重试计划、不修改 `next_retry_at/queue_attempts/retry_count`。

### 边界
- 只读本机；不联网、不发起下载、不取消/恢复任务、不清空任务、不改重试预算；**不依赖 task_execution_history/query_metrics 或 Web 服务端调度**。
- `task_queue` 若另有同 task_type 的批量汇总行，用列/负载形状原样展示（缺标准号显示为任务摘要），不伪造标准号、不合并成假进度；原始状态和计数以库为准。
- 摘要/筛选全部纯查询，调用前后 task_queue 全字段不变；可选 `download_attempts` 明细仅作详情只读（若列缺失显示无，不作迁移）。

### 验收
- 合成 task_queue 覆盖各状态、retryable 失败/不可重试失败、success/skipped、损坏 result_json、无 result_json 汇总行、非download 行：
  - 只返回 download 类型；排序/分页/状态/关键词正确；摘要各状态数和总一致；可重试失败不重复计数；坏负载保留且标记；非download 不影响摘要；
  - 调用前后 DB 快照完全一致（不重试/不改状态）。
- 真实 Dialog：摘要/筛选/表格/详情与三语映射；切换状态与关键词用 QTest 真键盘/鼠标事件；空态正常。

## 3. WG-09 首页 / 仪表盘（消费 WG-11）

### 界面
- 新工具菜单入口 **首页 / 仪表盘**，`HomeDashboardDialog`（桌面只读总览）。**不替换现有主窗口中心工作区/不改变启动落点**，避免破坏扫描→查询主流程；是 P2 轻量首页而非 Web 可拖拽个人化门户。
- 固定卡片栅格（QGridLayout，不提供拖拽/保存布局/账户偏好，无移动端布局）：
  1. **标准状态**：现行/已废止/即将实施/未知四数，复用 WG-07 的 `StandardService.get_stats()` 与四桶映射（把纯 `four_status_counts` 放到共享服务侧，WG-07 对话框改为引用，零行为变化）。
  2. **本机公告**：直接消费 WG-11 `announcement_overview`：公告数、标准记录数、已匹配、今日新增、待解析/失败数；另有对账差异总数角标（只读；可点击快捷入口看明细）。
  3. **下载队列**：直接消费 WG-10 `download_queue_summary`：running/pending/retrying/failed/可重试失败数；不显示其他任务类型混计。
  4. **本机活动**：查询历史批次数与最近查询时间（WG-06 `list_local_query_history` 读 total/最新头）；收藏标准数（`win_announcement_favorites COUNT`）；本机公告最近更新时间（WG-11）。
  5. **快捷入口**：按钮打开既有公告管理（WG-11 tab）、下载队列、查询历史、通知日志、标准状态、本地备份与恢复；只调用主窗口已有 opener，不自动执行任何写动作。
  6. 页脚：`本机快照时间 generated_at`＋“仅本地数据，不访问Web/不修改数据”＋刷新按钮。打开时刷新，不后台轮询；其他页改数据后本页可能过期，刷新后更新。

### 数据源/字段
- 新 `pilotstd/manager/dashboard_snapshot.py`：`get_dashboard_snapshot(db, *, today=None, now=None)` 纯聚合只读，返回：
  `generated_at, standards{active,inactive,upcoming,unknown,total}, announcements{WG-11 overview + mismatch_total + checked_groups + unchecked_groups}, downloads{WG-10 summary}, activity{query_history_total,last_query_at,favorites_count}`。
- 直接调用 WG-11/WG-10 纯函数及共享标准四桶映射；不复制 SQL 口径。facade 暴露 `get_local_dashboard_snapshot()`；主页只调用该只读接口。
- 无新表/无缓存文件/无用户设置；异常各卡片独立降级显示“读取失败”还是整页失败？方案选择：读取异常向上抛由对话框显示明确错误并保留“刷新”，不把异常显示为0；测试坏表缺失给出明确错误（不制造零统计）。坏 result_json由 WG-10 已保留，不导致仪表盘整页失败。

### 边界
- 只读本机，不访问网络、不检查更新、不调用 Web `/api/stats`（那是远端服务器指标）、不采集/不清理、不触发扫描/查询/下载/备份。
- 不搬 Web 服务端运维/系统资源/适配器监控/SystemLog/SystemInfo/账户或拖拽门户；只展示单机用户可理解的本地业务统计与入口。
- 无新 schema、无 user_id、无配置写入；不改变默认启动页。

### 验收
- 合成库：标准四桶、WG-11 overview/mismatch、WG-10 summary、WG-06 最近/总数、收藏数、generated_at 注入固定时间；逐值与既有单项服务结果一致；整页调用前后 DB 全表快照一致。
- 异常路径：缺表/查询失败显示红色明确错误而非假0；空库正常显示0且无崩溃。
- 真实 Dialog：卡片数字与种子一致、刷新反映外部只读数据变化、快捷按钮能打开对应既有页且不写库；三语；既有 WG-07对话框测试继续通过。

## 4. 测试、文档与发布清单

- 单测（先失败再实现）：WG-11 `tests/test_wg11_announcement_stats.py`；WG-10 `tests/test_wg10_download_queue.py`；WG-09 `tests/test_wg09_dashboard_snapshot.py`。每项包含只读 DB 快照断言/边界/异常数据。
- 真实 Qt GUI 回归（逐项实现后加，顺序不并行）：追加 `tests/gui/test_main_window_core.py`，真实 `QTest.mouseClick`/键盘筛选，统计 tab、队列摘要/详情、仪表盘卡片/刷新/快捷入口。
- 完成三项后才 bump v0.280.0、CHANGELOG 单条汇总、PR 一次；CI 全部实质检查绿并合并；等该次 main push CI 完整结束后才确认 Release，不重复合并取消。下载新 exe 隔离副本做冒烟：selfcheck PASS、真实打开统计 tab/队列/首页、三语主要标签、种子数据对照、关闭后无写入。验收证据存 `docs/audits/evidence/2026-12-20-wg-batch3-exe/`，台账 WG-09..11 改完成、审计页/模块文档/testing-baseline 同步。
- 版本三处一致；新 i18n 三语齐；G-010 新老文件有效行受控、G-012 注释密度/G-064 意图注释过；不做 schema 迁移，故不改 onboarding 表/迁移计数。

## 5. 请审的三点实现取舍

1. WG-11 作为公告管理第三个 tab，统计口径与 Web 对齐但**对账仅复用现有有声明组检查，并显式展示 checked/unchecked 覆盖**；0记录不算差异。
2. WG-10 首版为**独立只读页**（摘要/筛选/详情）；不在此页新增取消/重试写控制，原任务中心与下载流程保持唯一执行入口。
3. WG-09 为工具菜单打开的**固定只读总览对话框**，不替换启动主界面、不做拖拽个人化/服务端资源卡；快捷按钮只打开既有本地页面。
