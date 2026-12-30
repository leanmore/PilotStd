# 模块文档：管理模块（Manager）

| 属性 | 值 |
|------|-----|
| 模块路径 | `pilotstd/manager/` |
| G-031 映射 | `pilotstd/manager/` |
| 核心类 | `StandardManager(BaseFacade)` |
| 子模块数 | 44 个文件；facade 7 个处理类/子系统（另为包入口、基类、容器）|
| 总行数 | 8,377（2026-12-13 实测，44 个 .py 换行符计数）|
| 状态 | 活跃 |

## 模块职责

PilotStd 的业务逻辑中枢，作为 CLI / WinUI / Docker 三端的统一后端。所有用户操作（扫描、查询、下载、归档、公告检查、设置管理）均通过 `StandardManager` 门面路由到对应的 Handler 或 Service。三端通用逻辑必须在此层实现，禁止在各端各自实现。

> **名称决策结果落库（2026-10-05，名称解析统一批次二）**：`manager/classifier.py::QueryClassifier.classify()`
> 在 `_dispatch_by_router()`（＝`PipelineRouter.apply_actions` ⇒ `_resolve_names`，即名称决策出口）**之后**调用
> `_persist_final_names()`，把决策产出的 `final_name` 用**单次 `Database.executemany`** 批量写入
> `announcement_record.final_name`（独立短连接＝独立事务、best-effort：失败只记 debug，不影响分类结果与后续归档；
> 标准号在公告表中无对应行时 UPDATE 影响 0 行属正常，静默跳过）。
> **v67-a 解耦（2026-10-05）**：`manager/pending_service.py::record_pending()` 的 INSERT **不再写**
> `pending_lookup.final_name`（③ 权威落点已在 `announcement_record.final_name`）；该旧列自此**运行时零读写**，
> 仅作历史数据保留（物理删除属 v67-b，需先实测迁移链兼容性）。
> 该列由**迁移 v66** 引入（并从 `pending_lookup.final_name` 关联回填、只填空行）；DB 后消费方
> （下载通知族等）经 `pilotstd/core/name_resolution.py::fetch_resolved_name()` 按 **③决策 → ②查询 → ①解析** 读取。

## 架构

```
StandardManager (BaseFacade)
│
├── ManagerCore (@dataclass 依赖容器，30 字段)
│   ├── cfg: ConfigManager
│   ├── db: Database
│   ├── parser: StandardParser
│   ├── scanner: FileScanner
│   ├── query_engine: QueryEngine
│   ├── cache: CacheManager
│   ├── quota_tracker: DailyQuotaTracker
│   ├── download_engine: DownloadEngine
│   ├── session_mgr: SessionManager
│   ├── task_queue: TaskQueue
│   ├── router: PipelineRouter
│   └── ... (共 30 个字段/依赖)
│
├── facade/ (Handler 层)
│   ├── _scan.py      — ScanHandler
│   ├── _query.py     — QueryHandler
│   ├── _download.py  — DownloadHandler
│   ├── _organize.py  — OrganizeHandler
│   ├── _file_index.py — FileIndexHandler
│   ├── _auto.py      — AutoPipeline
│   ├── _base.py      — BaseFacade 依赖组装
│   └── _core.py      — ManagerCore 容器定义
│
└── Service 层
    ├── AnnounceService     — 公告抓取与匹配
    ├── PendingService      — 待处理队列
    ├── ScheduledService    — 定时任务
    ├── OrganizerService    — 文件归档
    ├── ValidityService     — 标准有效性检查 + validity_check_queue 消费
    ├── UserService         — 用户管理
    ├── SettingsManager     — 设置持久化
    ├── AdapterManager      — 适配器注册
    ├── ExportService       — 导出
    ├── QualityService      — 质量检查
    ├── MonitorService      — 监控
    ├── SystemService       — 系统信息（`_init_services` 接线，供 `/api/system/health` 使用）
    └── WechatIPService     — 企业微信 IP
```

> 变更记录（2026-09）：原 `ArchiveRetryService`（`archive_retry_service.py`）为死代码——自 v54 起
> `auto_archive_retry` 由 `favorite_chain_processor.process_chain()` 承担，该服务无任何调度方，
> 已删除；其 `archive_abandoned` 通知职责迁入收藏下载链。`SystemService` 由
> `BaseFacade._init_services()` 实例化后暴露为 `mgr.system_service`。
>
> **V4-17（2026-12-13）**：`ExportService` 同批在 `_init_services()` 接线为
> `mgr.export_service`，`GET /api/export/standards` 走真实 `standard_validity`；
> 本批只保证接口层可用，Web 导出入口仍缺（并入 C24，不写“已闭环”）。

- **适配器状态读取的失败可见性（2026-10-17，体检 D-8/D-9）**：`AdapterManager.get_adapter_status` 读 `adapter_state` 失败、`frozen_until` 解析失败、`get_all_health` 读失败原先 `except: pass`（状态会误报 `normal`、全量健康返回空列表）；现统一记 warning 后再回退，**接口语义不变**。契约由 `tests/test_silent_error_observability_batch2.py` 锁定。

- **归档/扫描路径的失败可见性（2026-10-17，体检 D-8 第 6 批）**：`expire`/`mirror`/`organizer` 的文件清理 `OSError`、`_backfill_std_name` 的缓存查询与 `result_json` 解析失败、`scan_directory(_stream)` 的缓存失效失败，均由 `pass` 改为 debug（行为不变）；契约由 `tests/test_silent_error_observability_batch6.py` 锁定。

- **抓取失败历史读侧（2026-11-09，P1-03）**：`AnnounceService.get_fetch_failures(limit, unresolved_only)` 读 `fetch_failures`，返回 `total/unresolved/items`；`GET /api/announce/fetch-failures` 供公告页/诊断读取；`AnnounceView` 显示“抓取失败 N 条未解决”面板。此前该表只写不读，失败只有即时通知、没有历史/恢复状态出口。
- **公告失败三路径统一 + Win 抓取 P0（2026-12-09，半套机制 B1）**：`check_filtered`（手动）与 `StandardManager.announce_stream`（Win）失败出口统一写 `fetch_failures`（含 `reason_code`），成功核销历史失败；`announce_stream` 原调用不存在的 `AnnounceService._get_or_create_engine/_get_ocr_provider`，Win「立即抓取」必抛 `AttributeError`，改为 `crawler.engine` + `crawler._get_ocr_provider()`；`AnnounceService.get_task_status` 对运行超时任务读侧收敛 `failed + reason_code=timeout`。删除了 `data/announce_failures.json` 无读侧旁路。回归：`tests/test_half_mechanism_b1_announce.py`、`tests/gui/test_half_mechanism_b1_win.py`。
- **归档核心审计 + 逐条重启终态（2026-12-09，半套机制 B2）**：`archive_standards()` 在调用方未传 `context`（CLI/auto/watch/收藏链）时补写 `ARCHIVE_MOVE` 审计，Web/Win 已有入口审计不重复；`docker/app.py` 启动清理把 `pipeline_items` 的 `querying/downloading/normalizing/archiving` 收敛为 `failed + reason_code=interrupted`，阶段完成态保留给续跑。回归：`tests/test_half_mechanism_b2_archive.py`。
- **公告抓取回看（2026-11-07；2026-11-10 U38 补强）**：`AnnounceService.check_announcements` 读取 `announcement.lookback_days`（默认 7），从 checkpoint 向前多回看；定时入口用 `_missed_gap_hours` 检测超过 `announcement.missed_after_hours`（默认 36）的漏跑，**并按实际 gap 向上取整扩大 lookback**（覆盖版本更新/停机超过 7 天），再写入完成通知。
- **可信 IP 自动更新（2026-11-10 U39）**：升级 CloakBrowser 0.7.2 + 钉 Playwright 1.64.1；`WechatIPUpdater.close()` 同时 stop Playwright driver；Docker 预装 Playwright Chromium（`/ms-playwright`）供回退路径使用；构建期 `RUN python -c "from cloakbrowser import launch, launch_persistent_context"` fail-fast。
- **下载任务持久化（2026-11-07）**：`DownloadEngine` 把任务状态写入 `task_queue`（task_type=download）；启动补跑未完成任务，`retry_count >= max_retries` 停止。
- **默认下载出口装配（2026-12-07 #11）**：`BaseFacade._init_download` 的默认适配器列表由
  「仅 openstd」变为 `[OpenstdDownloadAdapter, CqisDownloadAdapter]`（GB 全文 + 重庆 DB50 全文），
  两者各用 `SessionManager.create_session()` 的**独立 session**——适配器会往 session.headers 写
  各自站点的 `Origin`/`Referer`，共用会把 A 站的头带给 B 站（openstd 对 Referer/Origin 敏感）。
  路由仍由 `capability_service.resolve` 决定（DB50 → `cqis_download`，其余非 GB 不变）；
  调用方显式传入 `download_adapters` 时仍完全覆盖默认装配。回归：
  `tests/test_download_engine_capability.py`、`tests/download/adapters/test_cqis_download.py`。
- **归档预览名与冲突（2026-11-07）**：`FileMover.normalize_filename` 优先使用 `ParsedStdInfo.final_name`；`OrganizerCore` 对同名不同内容写入 `pending_lookup`（reason=archive_conflict），不覆盖、不自动改名。
- **ARCH-01 `final_name` 双语义与 mover 消费端判定（2026-12-19）**：**双语义**——路由名称决策
  `PipelineRouter._resolve_names` 与归档冲突弹窗 `_show_name_conflict_dialog` 把裸决策显示名（如
  `安全色和安全标志`）写入 `ParsedStdInfo.final_name`；规范化预览则可能写入带代号/年份/扩展名的
  完整文件名（如 `GB_T 1-2020 新预览名.pdf`）。**消费端判定**：`FileMover.normalize_filename`
  先取 `final_name` 的 basename；若 `final_name` 非空且原 `parsed.ext` 非空、并以 `parsed.ext`
  结尾（忽略大小写）→ 当完整归档文件名原样使用；否则视作 `std_name`（空则回退 `parsed.std_name`）
  传给 `make_standard_filename`，补回标准号/年份/扩展名（`parsed.ext` 为空时按 `.pdf` 兜底）。
  完整预览名行为由 `tests/test_organizer.py::TestFileMover::test_normalize_filename_uses_final_preview_name`
  锁定；裸名重建与 router→mover 链路由 `test_normalize_filename_rebuilds_bare_final_name`、
  `test_router_final_name_then_mover_rebuilds_archive_name` 锁定。**源头清理 TODO（另批，不动写入点）**：
  router `_resolve_names` 与 `_archive._show_name_conflict_dialog` 仍把裸显示名写入 `final_name`，
  需另批统一两者契约，避免继续依赖 mover 的兼容判定。
- **auto_run 报告（2026-11-07）**：`_auto_run_impl` 增加 `organize_failed`，monitor 据此把主链归档失败计入 `failed`，不再把“解析到但搬不动”记成成功。
- **自动管道链路指标（2026-12-01，0.244.0 T-02）**：`auto_run` / `auto_run_stream` 经
  `pilotstd/task/pipeline_metrics.py` 创建 `pipeline_runs` run 并按 scan/query/download/archive
  记阶段耗时/计数，结束时写 run 终态（success/partial/failed）。此前自动管道**从不创建 run**
  （生产 30 天 `pipeline_runs` 仅 3 行的根因）；观测写失败只记日志、不阻断业务。契约由
  `tests/test_pipeline_run_metrics.py` 锁定。
- **归档通知正文（2026-11-07）**：`archive_standards` 的 payload 增加 `total` / `skipped_exists` / `failed`；`archive_complete` 构建器据此写正文，零搬移也保留可读说明。
- **选中文件检查队列（2026-11-07）**：`ValidityService.enqueue_files` 写 `validity_check_queue`（v75）；`process_pending()` 将 `file_index.file_path` 映射为标准号，调用 `ValidityChecker.check_standard`，并把 success/failed/error 写回队列；调度器每 60 秒 drain 一次并在启动时补跑。前端按钮只负责入队，不再显示“已检查”。
- **入队/状态读取的失败可见性（2026-10-17，体检 D-8 第 10 批）**：`ValidityService.enqueue_files` 单条入队失败、`AnnounceService` 的 `result_data` 非法 JSON、`WechatIPService` 的 cookie 解密/校验失败、`StandardManager` 的缓存 `result_json` 解析失败，均由 `pass` 改为 warning/debug；契约由 `tests/test_silent_error_observability_batch10.py` 锁定。

## 门面模式

- `StandardManager` 是唯一对外暴露的业务入口
- `BaseFacade.__init__()` 执行"依赖组装"：创建空的 `ManagerCore` → 逐一初始化子系统 → 构造 Handler 实例填入 `_core`
- 三端（CLI/WinUI/Docker）通过同一门面调用，确保逻辑一致
- Handler 之间通过 `ManagerCore` 共享依赖，不直接通信

## 废止类状态判定（#32-A / R14-4a，2026-10-01）

本模块内原先**各自硬编码**废止类状态集合的 4 处定义已收敛到权威字典 `pilotstd/core/status.py`
（`ABOLISHED_STATUSES` 4 值 / `ABOLISHED_STATUSES_WITH_EXPIRED` 5 值），**取值集合与重构前逐一等价**：

| 位置 | 原字面量 | 现引用 |
|---|---|---|
| `pilotstd/manager/classifier.py`（`QueryClassifier._EXPIRE_STATUSES`） | `{废止, 已废止, 作废, 被代替}` | `status.ABOLISHED_STATUSES` |
| `pilotstd/manager/facade/_query.py`（`QueryHandler._EXPIRE_STATUSES`） | 同上 4 值 | `status.ABOLISHED_STATUSES` |
| `pilotstd/manager/facade/_query_subsystem.py`（`QuerySubsystem._EXPIRE_STATUSES`） | 同上 4 值 | `status.ABOLISHED_STATUSES` |
| `pilotstd/manager/facade/_organize.py`（`archive_standards` 内局部变量） | 5 值（含 `过期`） | `status.ABOLISHED_STATUSES_WITH_EXPIRED` |

> A 阶段只做"建字典 + 容器收敛"：**不替换**业务逻辑中的状态字面量（B 阶段）、不改 API 返回字符串、
> 不改 DB 迁移脚本。等价性由 `tests/unit/core/test_status.py` 断言（含"容器与命名集合为同一对象"）。
>
> **B 阶段（R14-4b，2026-10-01）**：本模块业务代码中的状态字面量已改引 `Status.*.value`——`standard_service.py`（状态统计聚合）、`facade/_download.py`（下载后状态回写判定）、`facade/_file_index.py`、`facade/_organize.py`、`facade/_query_subsystem.py`、`organize/organizer.py`、`wechat_ip_service.py`，共 32 处，**逐处等价**（`Status.*.value` 与原中文字面量逐字相同，API 返回与 DB 落库行为不变）。**C 阶段补充（R14-4c）**：`wechat_ip_service.get_status()` 新增 `current_ip_known` 布尔键（`bool(now_ip)`），取代前端 `current_ip !== '未知'` 的中文文案比较——该字段属 IP 检测域，与标准状态字典同批收口。

## 关键接口

| 方法 | 说明 |
|------|------|
| `scan(path)` | 触发目录扫描，返回标准条目列表 |
| `query(entries)` | 批量查询标准号，返回查询结果 |
| `download(results)` | 批量下载标准文件 |
| `organize(paths)` | 按标准号归档文件 |
| `check_announcements()` | 检查公告更新 |
| `get_settings()` / `update_settings()` | 设置读写 |

## 依赖关系

- `pilotstd/scan/` — 文件扫描与解析
- `pilotstd/query/` — 查询引擎与适配器
- `pilotstd/download/` — 文件下载引擎
- `pilotstd/organizer/` — 文件归档
- `pilotstd/announcement/` — 公告抓取
- `pilotstd/core/` — 配置、数据库、日志、通知等基础设施
- `pilotstd/task/` — 任务队列与调度

## 相关文档

- [UI 模块](ui.md) — MainWindow 通过 `self._mgr` 调用本模块
- [查询适配器](query.md) — 适配器注册与路由
- [解析器模块](parser.md) — 标准号解析

## 近期变更

- **2026-11-08（失败日志升级 · U34-C2）**：`announce_service.get_task_results` 的 `result_data` 脏 JSON
  由 `debug` 升 `warning`（**行为不变**：仍按 `success` 返回，只是 `data` 为空——文案已明确写出这一点，
  不再让人误以为"本来就没数据"）；**C6 补充**：脏 JSON 时返回体额外带 `message`（"结果数据损坏（invalid
  JSON），已返回空结果"），`status`/`data` 不变——**只增字段、不换语义**，消费方据此可区分"本来没数据"
  与"数据损坏"；端点契约由 `tests/test_announce_results_endpoint.py` 三例锁定；
  **C6 续**：`pending_service.enqueue_download_wait` 由 `-> None` 改为 **`-> bool`**
  （无发布日期 / 日期格式非法 → `False`，幂等命中或插入成功 → `True`）；`facade/_download.py` 两行透传；
  UI 侧改为「入队成功才计入 `too_new_set`」，失败的进 `skipped_set` 并在汇总里**单列**——
  `failed_count = total - success - too_new - skipped`，不再把"没排队"混进失败数；弹窗在 M>0 时追加
  「另有 M 条因发布日期格式异常，未加入等待队列，请手动检查」，M=0 不出这句。
  契约由 `tests/test_c2_log_levels.py` 与 `tests/test_manager_unit.py` 锁定；
  `announce_service._acquire_manual_lock` 的锁写入异常补 `warning`（原为裸 `return False`，被上层
  当成"锁被占用"⇒ 手动抓取静默不执行）；`pending_service.enqueue_download_wait` 的发布日期解析失败补
  `warning`（原静默跳过等待队列，该标准不进队列也无痕）。

- **2026-10-16（查询统计口径单源化 + `force_refresh` 透传）**：`scheduled_service.py::query_by_numbers`
  此前只填 `BatchQueryStats` 的 `total/found`，而 `/api/query` 会**原样透出** `downloadable`/`not_found`
  ⇒ 这两项恒为 0，与逐条 `is_downloadable=true` 自相矛盾（现场实测 `2026-10-16T21:22:27+08:00`：
  `GB 2894-2025` 与 `GB 2894-2008` 两条结果均 `is_downloadable=true`、`is_adopted=false`，
  而 `stats.downloadable=0`）。同一处还把 `force_refresh` **静默丢弃**
  （`query_engine.query_standards` 明确支持该参数）⇒ `POST /api/query?force_refresh=true` 从未生效。
  现改为：统计统一由 `pilotstd/query/models.py::BatchQueryStats.from_results(results)` 产出（**唯一**口径），
  `facade/_query_subsystem.py::_finalize_query` 亦改用它（原先内联同一套计数），`force_refresh` 已透传。
  契约由 `tests/unit/manager/test_scheduled_service_query_stats.py` 四例锁定。

- **2026-10-05（B1 · E1 批次键 + 跨阶段共用）**：批次键改为经 `core/notification/batch.py` 的**上下文**
  取用（`ensure_batch_key(prefix)`）——**导入入口用 `with batch_scope("imp")` 包住整段流程**时，查询/下载/
  规范化/存档四个阶段**自动共用同一个键** ⇒ 一次导入的四类通知被聚合器收敛成**一条**（需求①"一次导入 = 1 条"）；
  没有外层作用域时退化为"一次操作 = 一个批次"（与接线前行为一致，零行为变更）。上下文用 `contextvars`
  实现（线程/异步任务隔离，不串批次）。
  **边界（2026-10-05 已接线，更新）**：**已打开作用域的入口**＝`_auto.py::auto_run` 与 `auto_run_stream`
  （一键处理：扫描→查询→下载→规范化→归档 ⇒ **四阶段合成一条**）、`docker/api/download.py::import_downloads`
  与 `ui/core/handlers/_download.py::on_import_download`（导入 ⇒ 查询+下载合成一条）。
  **未包作用域**的路径（如单独触发归档/规范化、定时任务）仍是"一次操作一个批次"（零行为变更）。
- **2026-10-05（B1 · E1 批次键）**：三条路径的**批次标识**在入口生成并随 payload 透传——
  `facade/_organize.py::archive_standards` ⇒ `arch-<uuid8>`；`facade/_organize.py::normalize_files_stream`
  ⇒ `norm-<uuid8>`；`facade/_query_subsystem.py::_finalize_query` ⇒ `qry-<uuid8>`（一次操作 = 一个批次）。
- **2026-10-24（Q11 管道级终局汇总）**：`_auto.py::_auto_run_impl` 与流式版收尾各调用一次
  `_notify_auto_pipeline_summary(report)`，发 `auto_pipeline_summary`（扫描/查到/下载/归档四行统计）；
  与四阶段通知同处 `batch_scope("imp")`，故仍收敛为一条，不新增消息条数。
  该键经 `notification._dispatcher.send_event` 搬到 `NotificationMessage.correlation_id`，驱动聚合器走
  **①批次键**（`correlation_id × notify_event`）把本次操作的通知收敛成一条；为空则走 **②日常键**。
  **注意**：这三处是"各自操作一个批次"；跨阶段（导入→查询→下载→规范化→存档）共用同一批次键尚未接线。
- **2026-10-05（B1-3 同批）**：把已采集的失败明细**接入各汇总事件的 payload**，满足 G-045 契约（"声明的 key 必须由触发方提供"）。
  - `facade/_organize.py`：`archive_complete` 的 payload 追加 `"failed_items": result.get("failed_items", [])`；
    `normalize_complete` 的 payload 追加 `"failed_items"`（该路径按整批一条发送；逐条采集见 `organize_stream` 失败分支）。
  - `facade/_query_subsystem.py`：`batch_query_summary` 的 payload 追加 `"failed_items"`（查询失败为**整批一条**，明细暂为空列表）。
  - 契约表 `tests/test_notification_e2e.py::TRIGGER_KEYS` 已同批补 4 条；`archive_complete` 按实现对齐为
    `{"category_stats","count","directories","failed_items"}`。
- **2026-11-29（通知内容颗粒度 P0，审计 PR #76）**：归档链路的**逐标准通知**按批收敛，逻辑抽到新模块
  `facade/_organize_notify.py`（`_organize.py` 守 G-010 行数）：
  - `archive_standards(..., notify=True)`：`notify=False` 时**不逐条发** `archive_complete` /
    `standard_first_registered`——批量下载链（`tasks/favorite_download.py::_archive_inbox_file` 逐条
    `[parsed]` 归档）改传 `notify=False`，由 `services/favorite_chain_processor` 的运行汇总
    `batch_download_complete`（1 条）承载；手动/单条路径保持默认 `True`。
  - `register_moved_standards`：本批**新登记**标准只在 `register_new_standard` 返回 True 时收集，
    汇总为 **1 条** `standard_first_registered`（载荷 `standards` 列表 + `count` + 登记耗时）；
    `standard_first_registered` 由"每标准一条"变为"每批一条"（单条归档仍是 1 条）。
  - `notify_archive_complete`：1 条 `archive_complete`，载荷新增 `total` / `success` / `elapsed_ms`；
    构建器正文补"本批 N 个标准：成功/失败/跳过" + 失败标准号 top3 + 耗时（正文 ≤6 行）。
  - 回归：`tests/test_notification_granularity.py::TestBatchArchiveAggregation`（6 例）、
    `TestFavoriteDownloadNotifyPropagation`（2 例）。
- **2026-10-05**：`facade/_organize.py` 的**失败采集**接入通知聚合 B1-1（需求①「批量导入失败要说明标准号 + 标准名」）。
  `organize_stream` 的失败分支由 `except Exception` 改为 `except Exception as exc`，在累加 `result["failed"]` 的同时向
  `result["failed_items"]` 追加 4 列明细（`standard_number` / `standard_name` / `error_type` / `error_message`）；
  同文件新增模块级工具 **`_fmt_std_number(parsed)`**（按 `ParsedStdInfo` 的 `logical_code` / `raw_number` / `number` / `year`
  拼成可读编号，优先 `raw_number` 以保留前导零；年度缺失时不追加 `-年份`）。`standard_name` 走 ADR-016 回退链
  （`final_name → found_name → std_name → "-"`）；`error_message` 截断 120 字符。数据载体与落库列见
  `pilotstd/core/notification/channel.py` 的 `failed_items` 与迁移 `v67`。
- **2026-10-02**：`facade/_base.py` 的通知收件人改为**构造时注入**（通知架构重设计阶段 1a 顺手项）。`BaseFacade.__init__` 新增关键字参数 `user_id: int = 1`，`_init_services()`（`:250` 附近）与 `_init_notification()` 的 `NotificationManager(..., user_id=1)` 硬编码改为 `user_id=self._facade_user_id`。**默认仍为 1，全部调用点（`StandardManager()` 的 12 处生产 + 22 处测试）零改动，`send_event` 签名与 51 个调用点不改**——当前为单用户部署，此举仅为将来多用户留门，属已登记技术债而非阻塞项（裁决 Q6）。背景与边界见 [notification-redesign/00-README.md](../../.local/archive/2026-11-08/docs/plans/notification-redesign/00-README.md) §1.4。
- **2026-09-26**：`facade/_download.py::download_stream` 补齐 `batch_download_complete` 通知接线。此前该流式路径手工累加 `BatchDownloadStats`，从不传 `notification_mgr`（同文件 `download()` 则显式传入），导致 Web `/api/download` 与桌面 `DownloadWorker` 的批量下载结束零通知，而收藏链经 `download_engine.run_paced_batches()` 自建汇总——两条路径行为不一致。修复含两处细节：`stats.total` 在循环内累加（`_notify_download_complete` 读该字段，原为 0）；通知口径的 `skipped` 映射自本方法的 `skipped_exists`（引擎侧读 `skipped_adopted`，两字段不同）。通知失败仅 `logger.warning`，不阻断下载。契约由 `tests/unit/manager/facade/test_download_handler.py::TestDownloadStream` 四例锁定（成功/失败/跳过/零任务）。设计方案见 [通知重构设计](../../.local/archive/2026-11-08/docs/plans/notification-refactor-design.md)。

**时效性/归档配置（2026-10-24）**：归档目录使用 `storage.expire_folder` 配置作为“过期作废”目录名；时效性到期查询联查 `file_index.file_path`，排除该目录下的标准。

**归档/时效性（2026-10-24）**：storage.expire_folder 同时用于归档路径与时效性排除；过期状态自动移动。

**通知标准名（2026-10-24）**：替代关系补查、查询失败、废止移动等事件同时携带 standard_name，通知构建器统一拼接标准号与名称。

**通知标准名（2026-10-24）**：分类器/查询失败/归档移动事件补齐 standard_name，避免只发标准号。

> **A-21 3b-2（2026-11-01）**：ScanHandler.scan_directory/stream 支持 NotificationContext；API /api/scan 以 admin 身份传入，定时 scan_and_index 固定 system。


> **A-21 3b-2 query（2026-11-01）**：QueryHandler.query/query_stream 支持 NotificationContext；UI 查询 worker 传 desktop user=1（单用户注释）。


> **A-21 3b-2 download/auto/UI（2026-11-01）**：DownloadHandler/AutoHandler 接收 context 并透传；桌面 scan/query/download/auto worker 固定 user=1（单用户注释）；收藏通知抽 _notify_favorite_created。


> **A-21 3b-4（2026-11-01）**：OrganizeHandler.archive_standards 接收 NotificationContext；UI 归档 worker 固定 user=1；渠道缓存按 user_id，system 投递所有 admin。

> **2026-11-03 `/api/standards/status` JOIN 补年份**：`StandardService.get_list` 与 `standard_validity` 的连接条件由 `代号 + 顺序号` 改为带年份（`year>0` 拼 `-year`，否则退回无年份），修复 `last_checked_at` / `check_count` 恒为空（实测 100 条采样全空）。契约见 `tests/test_batch3_validity_wiring.py::test_join_with_year_returns_last_checked`。


> **A-21 3b-2 修正（2026-11-01）**：QueryHandler.query/query_stream 透传 context（此前 UI 传 context 被 facade 丢弃，GUI 查询测试暴露）。


> **2026-11-04 通知归属（D5-3）**：`StandardManager` 的 `user_id` 默认改为 `0`（系统级）；
> `NotificationManager.send_event` 在无 `NotificationContext` 时按**系统广播**投递给全部管理员
> （旧实现固定投 user 1），用户主动操作仍显式传 `scope="user"`。

> **2026-11-04 归档计数（D1-1）**：`OrganizeHandler.organize_files` 返回 `unparsed`
> 字段并记录 WARNING；无法解析的文件不再静默消失。

> **2026-11-06 时间规范（阶段 6）**：manager 侧任务/待办/公告时间统一用
> `pilotstd.core.time_utils.iso_now()` 写入带偏移量的 ISO 8601；v73 迁移规范化历史裸时间。

> **2026-11-09 归档/索引日志升级（U-3/U-4 批 1）**：6 处 `except` 内 `debug` 升 `warning`——
> `classifier._persist_final_names`（final_name 落库失败，分类/归档主流程不受影响）、
> `facade/_scan` 的 `scan_directory` / `scan_directory_stream`（扫描后 FILE_INDEX 缓存失效失败，
> 调用方可能读到旧索引）、`organize/expire.merge_expire_from_source`（过期目录合并失败，
> 有效性信息可能未入库）、`organize/organizer` 的去重删源（源目录残留重复件）与删旧重复件失败。
> 文案均带失败后果，**控制流与返回值不变**；配合 core.md 的 5 处，G-050 debug 基线 90 → 79。

> **2026-11-13 替代关系补查属性修复（远程实测）**：`classifier.resolve_replaces` 读
> `self._query_engine._use_cache` / `._cache`，而 `QueryEngine` 只暴露 `use_cache` / `cache`
> 属性 → 每次补查都 `AttributeError`（被 `except` 吞成「替代标准查找失败」），远程 825 文件
> 批量时集中暴露。改为正确属性；测试改用 `MagicMock(spec=QueryEngine)`，旧写法会直接失败。

- **零调用清理（2026-11-13，P2-03 批 1）**：删除 AdapterManager.execute_request_interval（零调用）；get_request_interval 保留。

## 归档登记标准号（2026-11-15，P2-11 根因）

`OrganizeHandler.archive_standards` 不再直接拼接 `logical_code + number`：
- 用 `std_utils.build_standard_number` 生成规范键；
- 代号为空时从 `raw_filename` 用 `parse_std_number` 补解析（TSG 等可解析）；
- 仍无法确定 → 跳过 `register_new_standard` 并 WARNING，不写畸形键。
回归：`tests/test_p211_root_cause.py`（含归档从文件名补代号、无代号跳过）。

## pending 核销与归档明细（2026-11-15，P1/P3）

- `OrganizeHandler.archive_standards`：`moved>0` 后调用 `_resolve_archived_pending`，按
  `std_utils.build_standard_number` 同键把 `pending_lookup` 置 `resolved`（源文件仍在则不核销），
  避免“已归档仍待确认”；回归 `tests/test_p211_root_cause.py`（+2 例）。
- `AutoPipeline._auto_run_impl`：归档后打印
  `归档明细: moved/failed/skipped_exists/conflict_pending/skipped_source/dedup_skipped`，
  用于区分“查到但没搬”是目标同名同内容还是同名冲突。

## M1 工具补充（2026-11-15，续）

- `OrganizeHandler._register_moved_standards` 的键构造带 `num_prefix`；`_resolve_archived_pending`
  对“同键 + 带前缀变体”双试（Z 前缀 pending 可核销）。
- `AutoPipeline` 归档明细日志（moved/failed/skipped_exists/conflict_pending/skipped_source/
  dedup_skipped）见上节；本批未再改 manager 逻辑。
## 可信 IP 配置掩码（2026-11-19）

- update_config 对 cookiecloud_key/password 的 *** 掩码值跳过写入，避免 GET→PUT 覆盖真实凭据；get_config 在 CookieCloud 模式下按 key 显示“已配置 (CookieCloud)/未配置 CookieCloud Key”，不再误报“未配置密钥”。

## 注释语言规范化（2026-11-19）

- G-012 [LANG] 改为按词判定后，本模块注释里的英文普通词改为中文、裸标识符加反引号；
  仅注释与 docstring 变更，AST 比对无代码变化（全仓 504 行，见 27 日志 #81）。

## 公告起始日期偏好（2026-11-20）

- nnounce_service._get_user_since_date() 读 pp_preferences.announce_since_date，定时任务只用它做**一次性**回填并清空；
- 清空改为 upsert（原 UPDATE 在行缺失时静默无效，会导致每周期重复回填）；
- 注意：Web 端存的 nnounce_since_date 走 user_preferences 表，与定时任务读的 pp_preferences 不是同一张表（已知差异，未接线，见 27 #89）。

## 待确认清单的“文件缺失”判定（A-46，2026-11-21）

- `pending_service.resolve_reason(record, exists)`：空路径 → `no_file`；有路径但不存在 → `file_missing`；
  存在则保留原 reason（纯函数，便于用临时目录测试）。
- `pending_service.mark_missing_files(db, limit)`：幂等扫描 pending 行，只把 reason 改成 `file_missing`，
  不删行、不移动文件；默认不接任何定时任务或 API，调用点后续单独评审。
- 背景：生产 33 条 `file_missing` 的路径全在 `/inbox` 且文件已不存在；此前代码里没有任何写入点。

- 入口：定时任务 `pending_missing_check`（每日 03:30 UTC）与 `POST /api/pending/mark-missing`（admin）都调用
  `mark_missing_files()`；命中挂载异常（≥50 行且缺失 ≥90%）时整轮跳过并返回 `skipped=true`。

## pending_service 写入：批量查重替代逐条 SELECT（2026-11-23，NEW-04）

`PendingService.record_pending` 原对每条 item 先
`SELECT id FROM pending_lookup WHERE standard_number=?` 再决定是否 INSERT。
批量 500 条 = **500 次 SELECT** + 最多 500 次 INSERT。

**修法**：新增 `_existing_pending_numbers(numbers)`，分批
`SELECT standard_number FROM pending_lookup WHERE status='pending' AND standard_number IN (...)`
一次拿到已存在集合，再只对不在集合里的 INSERT。按 500 一批
（SQLite 单语句变量上限 999，留余量给其它占位符）。500 条从 500 次 SELECT 降到 **1 次**。

**兼容性**：若注入的 db 没有 `fetchall`（部分测试替身只实现 `fetchone`），
自动回退到逐条 `fetchone` —— 正确性一致，只是失去批量收益。

**守护**：`tests/test_pending_record_no_n_plus_one.py`（4 例）——
SELECT 次数与批次相关（不是 N）/ 已存在跳过 / 空列表零查询 / 1200 条分 3 批。

## scan_and_index 的跳过原因分类（2026-11-24，G-27）

生产实测 `indexed=0 / skipped=825 / failed=0`。原实现把三种**完全不同**的跳过原因
都记进同一个 `skipped`：

1. 文件名解析失败（`parse()` 返回 None）
2. 四要素（`sha256` / `code` / `name` / `size`）查询无命中
3. 命中但 `scan_status != 'pending'`（已索引过）

汇总日志只有 `skipped=825`，**无法判断是哪一类**，排查只能靠猜。

**修法**：三类分别计数（`skip_parse_failed` / `skip_no_match` / `skip_not_pending`），
汇总日志打出细分，并记录**第一条**未匹配样本的四要素值 —— 下次生产复跑即可
直接定位断在哪一环。

**已证伪的假设**（避免下次重复排查）：曾怀疑「归档重命名后 `std_name` 漂移导致
四要素永不匹配」。用 5 个真实文件名做 `normalize_filename` → 重新解析的往返实测，
`std_name` **漂移 0/5**，该假设不成立。

**G-010 拆分**：`scan_and_index` 由 58 涨到 98 逻辑行（超 80 阻断线），
已拆出 `_index_one_file()` 与 `_log_scan_summary()`。

**守护**：`tests/test_scan_and_index_diagnostics.py`（5 例）。

## scan_and_index：四要素命中后的补行 / 路径修复（2026-12-08，归档管道 v2 C）

**背景**（GB/T 713.7-2023 索引漂移根因）：旧 `scan_and_index` 只 UPDATE `standards`
（且仅 `scan_status='pending'`），**从不写 `file_index`** ⇒ 库内文件即使四要素命中也不会进
标准索引；已 `indexed` 但 `local_path` 失效的行又被统一记成 `skip_not_pending`，永远修不好。

**新行为**（`pilotstd/manager/scheduled_service.py::_index_one_file` / `_apply_scan_match`）：

- 四要素（sha256/code/name/size）命中但无 `file_index` 行 → **补行**
  （`_insert_file_index` 走 `FileIndexRepository.upsert`），并回写 `standards.scan_status='indexed'`/`local_path`；
- 已 `indexed` 但 `local_path` 不存在 → **修 `local_path`**（不覆盖 `standards.sha256`；hash 不一致仍归
  `skip_no_match`，由 legacy/人工定性，避免用错误版本覆盖登记）；
- 已 indexed 且 `local_path` 有效（含指向另一份副本）→ 不改登记（`skip_not_pending`）；副本由对账重复组报告；
- 统计新增 `inserted / repaired / still_missing`；旧 `indexed/skipped/failed` 与三类 skip 细分保留兼容，
  且 `skipped == skip_parse_failed + skip_no_match + skip_not_pending` 恒成立。

**安全边界**：补行只在四要素全命中时发生；不移动文件、不删行、不改 `standards.sha256`。
**守护**：`tests/test_archive_pipeline_v2_reconcile.py::TestScanAndIndexRepair`（4 例）+
`tests/test_scan_and_index_diagnostics.py`（5 例，旧口径回归）。

## scan_and_index：先廉价排除再算全文哈希（2026-11-24，NEW-23）

**原流程**（顺序反了）：
```
hash_file_content(path)      ← 读全文（数 MB）
  → SELECT ... WHERE sha256/code/name/size
  → parse(basename)          ← 廉价
```
文件名解析失败的文件**白读一次全文**；三要素本就不可能命中的文件同样白读。

**新流程**（先廉价后昂贵）：
```
getsize → parse(basename)                              ← 都廉价
  → SELECT id, sha256 WHERE code/name/size（fetchall）  ← 不读全文
     ├─ 无候选 → 直接判 skip_no_match，**不算哈希**
     └─ 有候选 → hash_file_content() → 在候选中精确比对 sha256
```

**语义等价性**：四要素（sha256/code/name/size）的匹配条件未变 ——
只是把「sha256 参与 SQL 过滤」改成「在 code/name/size 的候选集里比对 sha256」。
候选集由 `(code, name, size)` 限定，通常只有 0~2 行。

**守护**：`tests/test_scan_and_index_diagnostics.py`（5 例）。

## 注释中的代码标识符用反引号包裹（2026-11-24，NEW-46）

`scan_and_index` 相关注释里的英文词（`px` 类单位、方法名等）统一用反引号包裹，
以通过 G-012 的 `[LANG]` 检查。属注释规范化，无行为变更。

## 标准状态统计与筛选口径：作废计入废止族（2026-11-24，P1-5）

`Status.VOIDED`（作废）在 `core/status.py` 的 `ABOLISHED_STATUSES` 中已属废止族，
但 `standard_service` 的聚合与筛选只认「废止 + 被代替」，导致生产状态页出现
**「未知 88」= 作废 58 + 即将实施 20 + 未生效 10** 的假象（数据/解析问题为 0）。

修法（`pilotstd/manager/standard_service.py`）：
- `_map_filter_status(已废止)` 的 `IN` 增加 `Status.VOIDED.value`；
- `_map_filter_status(未知)` 的 `NOT IN` 增加 `Status.VOIDED.value`（列表与卡片口径互补）；
- `get_stats()` 的「已废止」加 `s.get(Status.VOIDED.value, 0)`。

效果：`inactive 116 → 174`、`unknown 88 → 30`、`?status=voided` 仍单独返回 58 条、总数守恒 776。
**口径修正非数据变化**，发布说明需注明。回归：`tests/test_standard_service.py`。

## 状态口径收口：`unknown` 显式分桶 + 写入端归一（2026-11-25，批次 11）

A1（上节）只修了 `作废` 这个**具体值**，没有修「四值之外即未知」的**补集机制**（P1-5 §5.2）。
本批把口径收敛成显式枚举，并把洞堵在写入端：

| 项 | 修前 | 修后 |
|---|---|---|
| `get_stats()` 分桶 | 四值之外全部计入「未知」（静默、无告警） | `_STATUS_BUCKETS` 显式枚举三桶（现行 / 已废止 / 未知；废止族含双拼写）；枚举外值仍计入「未知」但 **`logger.warning` 一次**（带取值计数 + 最多 3 条样本标准号，按服务实例去重） |
| `_map_filter_status()` | 手写四值 `IN`/`NOT IN` | 由 `_STATUS_BUCKETS` 派生 `_STATUS_FILTER_VALUES`（排除展示拼写 `已废止`）；「未知」筛选 = 非未知桶的补集 |
| 写入端 `file_index.status` | `organizer.py` 原样写 `effect_status`（`未生效` 透传） | `normalize_status_for_write()` 统一归一：`未生效 → 即将实施`、`已废止 → 废止`；枚举外且无别名的值原样保留（存量治理属批次 12） |
| 新增枚举值 | 会被静默吞进「未知」 | 必须显式进 `_STATUS_BUCKETS`，否则 `TestExplicitStatusBuckets` 红 + 生产告警 |

**不变**：`unknown` 卡片数字仍含 `即将实施`（20）+ 存量 `未生效`（10）= 30，直到批次 12 清洗；
本次修的是「机制可见性」与「不再再生」，不是立刻归零。

**回归**：`tests/test_standard_service.py::TestExplicitStatusBuckets`（枚举归桶守卫 / 分桶口径 /
筛选同源 / 枚举外告警一次带样本 / 合法值不告警）、
`tests/unit/manager/organize/test_organizer_status_normalize.py`（写入端归一 11 例）。

## 通知事件补对象（2026-11-24，P1-6 P1-5）

5 个事件此前只说「失败/未命中/没新增」，缺少可定位的对象，已补 payload 与渲染：
`scan_empty`（扫描根路径）、`query_empty`（查询标准号清单，正文列前 10 条）、
`archive_failed`（单条给标准号 / 多条给失败明细，二选一）、`normalize_failed`（失败明细）、
`auto_pipeline_summary`（批次键 `task_id` + 处理范围 `path`）。
生产者侧只新增字段采集，不改变控制流与计数；`event_spec_data.payload_keys` 同批同步
（e2e 的 `builder_keys` 由 spec 派生，不同步会让新契约不可见）。
回归：`tests/unit/core/notification/test_message_builders_snapshot.py::TestObjectInMessage`、
`tests/integration/test_notification_high_value_events.py`。

## 本地缓存离线查询：批量化（2026-11-25，方向 C 深度扫描）

`PendingService.query_local_cache`（GUI 离线查询）原实现**逐标准**点查 1~2 次 DB
（`standard_info_cache` → 未命中再查 `announcement_match`）——典型 N+1。
**修法**：新增 `_fetch_result_json_map`，按批 `IN (...)`（批 500）**预取**到
`standard_number → result_json` 字典，循环内全内存查找；语义不变（先网络缓存、后公告缓存、
未命中仍返回「本地数据库未找到」）。

**回归**：`tests/unit/core/test_n_plus_one_batching.py::TestQueryLocalCacheBatched`
（结果等价 + 查询次数为常数 2，而不是 2N）。

## 归档键/查询元组补 `num_suffix`（2026-11-25，批次10 / P1-7.1 B-11~B-12）

已查阅：`docs/plans/2026-11-25-p1-api-refresh.md` §3.2 R1/R2。

- `facade/_organize.py`：归档成功登记 `standard_validity` 键、核销 `pending_lookup` 时补
  `num_suffix`（`API 6D` 的 `D`、BPVC 册篇字母），键构造抽到新增
  `facade/_organize_keys.py`（`standard_number_for_item` / `standard_number_from_parsed`），
  避免在 G-010 警告档文件里重复长参数调用。
- `facade/_query_subsystem.py`：进入 `QueryEngine` 的条目元组由六元组扩展为七元组
  （末位 `num_suffix`），查询 target 构造与编号表示层同口径；`_batch` 对旧六元组保持兼容。
- 边界：`num_suffix` 属既有字段语义扩展（不新增 DB 列），归档键/索引键会随之后缀更精确。

**回归**：`tests/test_p211_root_cause.py`、`tests/unit/core/test_std_number_format.py`、
`tests/unit/query/test_query_target_construction.py`。

## 标准状态统计拆 4 桶（2026-11-26）

`StandardService.get_stats()` 在 `{"total", "by_status"}` 之外**新增 `upcoming`**（即将实施计数）。
原因：`by_status["未知"]` 桶按既有口径同时收纳 即将实施/过期/待确认/未知/枚举外脏值，
`/api/standards/status/stats` 直接回传该桶会让前端把「即将实施 30」显示成「未知 30」。

API 侧改为 4 桶互斥：`active / inactive / upcoming / unknown(=未知桶-upcoming)`；
`file_index` 与既有 `by_status` 口径**不变**（向后兼容），仅展示层拆桶。

回归：`tests/test_standard_service.py::TestGetStatsUpcoming`、前端
`StandardsStatusView.test.ts`（4 张统计卡）。

## 备份可恢复性演练（2026-11-29）

把「每周有备份」升级为「备份可恢复」：`pilotstd/manager/backup_paths.py` 收敛备份目录/命名/保留策略
（原先散在 `docker/scheduler.py` 的 `_prune_old_backups`，现由定时备份与演练共用同一约定），
`pilotstd/manager/backup_drill.py` 做可恢复性演练——**只读**最近一个 `pilotstd_*.bak`，在
`tempfile.mkdtemp()` 的临时目录用 SQLite 在线备份 API 恢复，再校验：`PRAGMA integrity_check` 为 `ok`、
`file_index`/`standards`/`notification_log` 三张关键表存在、恢复库的表数/版本号/关键表行数/页数与
备份文件元数据一致、关键表抽样字段非空。失败原因以机器可读码（`no_backup`/`corrupted`/
`restore_failed`/`integrity_check_failed`/`missing_tables`/`metadata_mismatch`/`sample_invalid`/`unexpected_error`）
写入 JSON 报告（默认与数据库同级 `backup_drill_report.json`）。

接入面：调度器 `docker/scheduler.py` 的 `backup_drill` cron（配置 `monitor.backup_drill.enabled` /
`monitor.backup_drill.cron`，默认每月 1 日 05:00，默认开启可关）；结果通知复用 `auto_backup`
事件（载荷 `mode="drill"`，构建器见 `pilotstd/core/notification/_builders_backup_drill.py`）；
管理接口为 `GET /api/maintenance/backup-drill/report`（只读）与 `POST /api/maintenance/backup-drill/run`
（admin + 审计 `BACKUP_DRILL_RUN`）；离线入口 `scripts/ops/backup_drill.py --dry-run`（临时假备份，零网络、零生产库）。

安全边界：演练不打开生产数据库（`db_path` 只用于推算目录），临时目录在校验后删除，任何代码路径都**不修改
`data/` 生产库、不删除备份**。回归：`tests/test_backup_drill.py`、`tests/test_api_backup_drill.py`、
`tests/ops/test_backup_drill_script.py`。

> **0.274.21（P2-24 演练修复）**：抽样非空校验只覆盖结构上必须非空的
> `file_index.file_path` 与 `notification_log.event_type`；`standards.code/name` 在生产可合法为空
> （2026-12-14 只读实测：空 code 714 行、空 name 14 行），不得判为备份损坏。此前按
> `CRITICAL_TABLES` 全表抽样导致 12-01 生产报告 `sample_invalid`；回归
> `tests/test_backup_drill.py::test_empty_standards_code_or_name_is_not_corruption`。

## 生产备份恢复（0.274.21，P2-24）

- `pilotstd/manager/backup_restore.py`：`preflight`（备份可读/完整性/关键表/版本一致/空间）→
  `restore_backup`（强制安全备份 `pilotstd_prerestore_<时间>.bak` → 先恢复到临时文件并校验 →
  SQLite 在线备份 API 写入当前库 → 再校验 → 写恢复审计）；任一失败用安全备份回滚旧库。
- 入口：`POST /api/backup/restore/dry-run`（admin，只读预检 + 一次性令牌）→
  `POST /api/backup/restore/apply`（admin + `confirm=true` + 令牌，重新预检防 stale）。
- 审计写在**恢复后的库**（`BACKUP_RESTORE`；失败/回滚写 `BACKUP_RESTORE_FAILED` /
  `BACKUP_RESTORE_ROLLBACK`），避免旧库审计被覆盖；审计写失败视为恢复失败并回滚。
- 边界：只接受 `backups/` 内单层 `.bak`/`.db`；**应用 schema（`_schema_version` 最大值）必须一致**
  （`PRAGMA user_version` 在生产恒为 0，不能当版本判据）；恢复为热恢复，
  恢复期间仍应避免其他写入。回归：`tests/test_backup_restore_p224.py`（7 例）、
  `tests/test_api_backup_restore_p224.py`（2 例：真实路由 dry-run→apply、非 admin 403）。
- 2026-12-18 UR-01：**不放开**跨 schema 校验；`schema_version_mismatch` 的 preflight 明细
  指向 `docs/ops/release-rollback.md` §四。跨 schema 回滚只能停写 + 覆盖 pre_migration 备份 +
  旧镜像；v91→v92 副本验证手动回滚 0.047s、关键行数不变。

> **0.274.22（P2-24 副本库实跑 + schema 修复）**：2026-12-15 用生产只读副本（当前库）跑通
> `apply → rollback`：恢复旧备份 03:00 后 root 0→900、`attachment_url` 401→0，安全备份回滚后
> 业务计数回到 0/401；schema 91 一致。实跑同时发现旧实现只比较 `PRAGMA user_version`（生产为 0），
> 不能识别真正 schema 不一致；0.274.22 改为比较 `_schema_version` 最大值（`probe_metadata`
> 增加 `schema_version`，备份演练、恢复预检与恢复校验共用），并新增版本不匹配拒绝回归。
> 证据见 `docs/records/2026-12-15-p2-24-restore-copy-evidence.md`；生产 restore apply 未执行。

**备份保留策略（2026-12-07 起）**：定时/手动 DB 备份保留数量由 4 调整为 **`BACKUP_KEEP=5`**
（`pilotstd/manager/backup_paths.py` 唯一常量；第 6 个出现时删 mtime 最旧，`pre_migration_*`
迁移快照不参与裁剪；判据仍是 mtime 而非文件名字典序）。能力书 `.bak` 同批纳入最近 5 份，
裁剪点在 `docker/bootstrap_capabilities.py::_prune_capability_backups`（见
`docs/ops/capability-measurements.md`「能力书备份保留」）。回归：`tests/test_backup_retention.py`
（默认 5 / 第 6 个删最旧 / 迁移快照存活）、`tests/test_bootstrap_capabilities.py::TestCapabilityBackupRetention`。

> **0.274.17 保留期收口（PR3）**：`prune_old_backups` **不再直接删除**备份，改为逐文件
> 先写 `BACKUP_RETENTION` 审计（detail 含 file/size/mtime），再经
> `core.retire.retire_path` 移入 `<backup_dir>/_quarantine/retention/<YYYYMMDD>/`；
> 审计写失败则整组停止（该文件及后续文件都不移动）。新增
> `prune_old_backups_report(..., dry_run=True)` 返回 `would_delete` + mtime 时间范围，
> 旧 `prune_old_backups()` 仍返回被移走文件名列表。回归：`tests/test_retention_027417.py`。

## 查询输入容错与四分类通知（0.240.0，fix/query-input-classification）

- `scheduled_service.py::query_by_numbers`（`POST /api/query` / 收藏下载共用）：
  输入先经 `core/query_input.parse_query_input` 统一识别，名称+编号混输可容错提取编号；
  **不可解析输入不再静默丢弃**（旧 `if p:` 会让结果数组比入参短），而是按原顺序回填
  `result_kind=unrecognized` + `input_kind` + `raw_input`。引擎条目元组修正为
  `(code, number, year, std_name, part, num_prefix, num_suffix)` 且 `code` 用 `raw_code`
  （保留 `GB/T` 斜杠，旧实现传去斜杠的 `GBT` 会让站点检索词与结果不匹配、且丢失 TSG 分类字母）。
- `facade/_query_subsystem.py::_finalize_query`：分类逻辑外移到新增
  `facade/_query_notify.py`（`build_query_failed_payloads` / `build_query_summary_plan`），
  本文件只保留 `send_event("query_failed"/"batch_query_summary"/"query_empty")` 字面量
  （e2e 互斥断言依赖它们留在本文件）；未识别结果不参与 `classifier.classify` 路由。
- 语义：只有 `site_failed` 发 `query_failed`(error)；`not_found` 进批量汇总明细；
  `unrecognized` 汇总为引导（全未识别 → `query_empty` 引导形态）。详见
  `docs/architecture/modules/query.md`「查询结果四分类」「查询通知矩阵」。
- 回归：`tests/unit/manager/facade/test_query_finalize_notifications.py`、
  `tests/unit/manager/test_query_result_classification.py`、
  `tests/unit/manager/test_scheduled_service_query_stats.py`。

## 归档逐条结果与失败分类（2026-12-01，v0.243.0，颗粒度审计 D-01/D-06）

- **D-01 失败类型不再恒 `unknown`**：`pilotstd/manager/organize/result_items.py` 统一
  「失败分类 → 4 列失败明细」口径；`_record_failed_item` 按异常类型/文案归类
  （`file_missing / permission / parse_error / move_error / timeout / conflict / network /
  adopted / other`），`failed_items[].error_type` 映射到通知构建器已登记的 5 值闭合集，
  细分类写扩展键 `reason_code`；`_organize_payloads.build_failed_item` 与
  `_organize.normalize_files_stream` 的失败出口同步改造。
- **D-06 逐条结果结构化**：`organizer.organize()` 返回值新增 `result["items"]`
  （`number/name/from/to/outcome/status/reason_code/reason/duration_ms/at`），
  `details` 字符串保留兼容；`POST /api/archive` 响应同步透出 `items`。
- **归档器拆分（守 G-010）**：原 `_record_archive_conflict / _register_standard /
  _log_organize_summary / _dedup_standard` 迁到 `pilotstd/manager/organize/persist_ops.py`；
  Word/非 Word 逐条处理拆成"入口 + 落盘"两级函数（单函数 ≤80 行）。
- **通知载荷已就绪、构建器接线待后续**：`archive_complete` 载荷已带
  `failed_items`（扩展 `number/reason_code/reason`）、`items`、`partial`；本 lane 不改
  `pilotstd/core/notification/`，0.242 主线已合入的 N-02 级别矩阵 / N-04 参数化标题 /
  N-05 脱敏保持原样，构建器仍按 5 值枚举渲染；`reason_code` 直出展示的扩展接线留待后续批次。

## 收藏下载链阶段细化（2026-12-01，v0.243.0，颗粒度审计 D-02）

- 迁移 v80 给 `favorite_downloads` 补 `stage` / `stage_started_at` / `stage_finished_at`；
  阶段枚举：`download`（status=downloading）→ `archive`（status=archiving）→
  `index`（等待 file_index 登记）→ `done`。
- `pilotstd/tasks/favorite_download.download_to_inbox` 在各状态更新处一并写阶段与时间；
  失败出口用 `CASE WHEN status=…` 保留"最后阶段"并写 `stage_finished_at`，
  从而能回答"卡在下载还是归档/索引"。
- 读侧：`GET /api/favorites` 与批量状态接口在既有四字段外补
  `download_stage / stage_started_at / stage_finished_at`（旧客户端忽略即可）；
  前端收藏页可据此展示阶段徽标。存量行迁移时按 status 回填
  （downloading→download、archiving→archive、done→done，failed/pending 留空由读侧回退）。

## 查询/下载输入契约收口（2026-12-01，v0.245.0，颗粒度审计 Q-02/Q-08）

- **Q-02 `download_by_numbers` 对齐缺陷修复**：旧实现先 `if p:` 丢弃不可解析行、再
  `zip(numbers, query_results)` 对齐 ⇒ 含 1 行不可解析时第 2..N 条的查询结果/下载目标**整体错位**
  （P0 数据面事故）。现改为：不可解析行按**原下标占位**、引擎只收可解析项且条目统一为
  7 元组 `(code, number, year, std_name, part, num_prefix, num_suffix)`（代号用 `raw_code`，
  与 `query_by_numbers` 同口径）；结果按原下标回填，采标跳过只影响自身。
  回归：`tests/unit/manager/test_query_input_contract.py`（3 例：错位防护/采标跳过/全不可解析）。
- **Q-08 多行重查逐行状态**：`/api/pending/requery` 复用 `query_by_numbers` 的"输入 N 行 ⇒
  输出 N 条"契约（不可解析行回填 `result_kind=unrecognized`），接口层逐条透出
  `line_no/raw_input/result_kind/input_kind`；前端待确认页逐行显示行号与「无法识别」。
  回归：`tests/test_pending_requery_lines.py`、`web/src/views/PendingView.test.ts`。

## 查询结果输入元数据回填（2026-12-01，v0.246.0，生产 v0.245 缺陷）

- **现象**：`POST /api/query` 输入 `TSG 气瓶安全技术规程 23-2021` → 命中行
  `standard_number=TSG 23-2021`、`result_kind=matched`，但 `input_kind=""`、`raw_input=""`；
  只有 unrecognized 占位行有值。
- **根因**：`query_by_numbers` 只在**自建**占位行上写输入元数据，命中/未收录/站点失败行
  直接返回查询引擎对象，从未按输入下标回填。
- **修法**（唯一实现在 `pilotstd/query/result_meta.py`）：
  - `query_by_numbers` 按原输入下标回填 `input_kind`/`raw_input`（就地修改、对象同一性不变）；
    未识别行补 `guidance` + `guidance_url`（聚合页 `?q=` 深链，Q-07）；
  - `_finalize_query` 对管道查询按条目下标回填（长度不等时跳过，宁缺不串号）；
  - API 边界（`docker/api/query.py`）兜底补 `guidance`，保证替身/旧实现也满足契约。
- 回归：`tests/unit/manager/test_scheduled_service_query_stats.py::TestQueryInputMeta`、
  `tests/integration/test_query_input_e2e.py`、`tests/test_docker_api.py`（四分类行字段断言）。

## 逐条回执契约与归档/下载统计口径（2026-12-01，v0.249.0，Win B0）

**背景**：Win 端归档/下载都以 `on_result(idx, status)` **文本回执**驱动表格与汇总；
生产方（`facade/_organize.py` / `facade/_download.py`）与消费方（`ui/workers`、`ui/core/handlers`）
各自写字面量。归档门面曾声明并接收 `on_result` 却从未调用（BUG-1），下载门面把
「文件已存在跳过」与「采标受限」都写成「采标受限」（BUG-5）⇒ 界面上「已归档 0 个」、
「把跳过算失败」这类静默错位。

**契约（单一来源 `pilotstd/manager/facade/_receipts.py`）**：

| 链路 | 回执常量 | 取值 | 含义 |
|---|---|---|---|
| 归档 | `ARCHIVE_MOVED` / `ARCHIVE_FAILED` / `ARCHIVE_SKIPPED` | 已归档 / 归档失败 / 跳过 | organizer `result["items"]` 的 `outcome` 映射（moved/word_mirrored→已归档；failed→归档失败；其余→跳过） |
| 下载 | `DOWNLOAD_SUCCESS` / `DOWNLOAD_FAILED` / `DOWNLOAD_SKIPPED_EXISTS` / `DOWNLOAD_SKIPPED_ADOPTED` | 已下载 / 下载失败 / 已存在跳过 / 采标受限 | `DownloadStatus` + 引擎 `error_message`（`ADOPTED_SKIP_MESSAGE` 判定采标） |

- 这些文本是**机器契约**（消费方按它分类统计），不是展示文案，故不接 i18n；要本地化须先把回执改成机器键。
- `archive_standards()` 在 organizer 结束后**按输入下标回放**回执（源路径优先、标准号次之匹配；
  入口去重的重复项回执「跳过」），保证「每条输入一个回执」且 `已归档+失败+跳过 == 输入总数`。
- 自动管线（`_auto_stage_archive_and_fallback`）先过滤 pending 条目再归档，故把回执下标映射回
  原始 `parsed` 下标后才交给 UI（否则表格更新错行）。
- `BatchDownloadStats` 口径：`skipped_exists`（文件已存在）/ `skipped_adopted`（采标版权受限）分开计；
  `batch_download_complete` 载荷的 `skipped` 为两者之和（既有载荷契约不变）。
- 归档/下载完成后 UI 的三态统计与任务中心计数以回执为准；`TaskInfo` 无 skipped 字段，
  任务中心「跳过」= 总数 - 成功 - 失败（含过新/未排队等"未下载"）。
- 回归：`tests/unit/manager/facade/test_archive_receipt_contract.py`（真实 `OrganizerService`）、
  `tests/unit/manager/facade/test_download_handler.py`、`tests/gui/test_archive_receipt_ui.py`、
  `tests/gui/test_download_summary_three_states.py`。

## 扫描未识别原因分类接入（2026-12-02，v0.254.0，Defect-2）

`ScanHandler.scan_directory` 与 `scan_directory_stream` 两条路径此前各自把未识别文件的
`reason` 硬编码为"文件格式无法识别"（生产 804 文件/29 未识别中 PDF/DOC/DOCX 实为标准号识别
失败）。现统一经新增的 `ScanHandler._failed_files_with_reasons()` 调用
`pilotstd/scan/filename_classifier.py`（纯函数，业务规则不在 manager 层实现）：

- 原因分类：格式不支持 / 公告·文号 / 非标准资料 / 缺年份 / 标准号无法识别；
- `failed_files` 只保留 `{path, reason}` 契约，`reason` 为三语 i18n 文案；
- 去重文件不再误入 `failed_files`（按"是否解析成功"判定，而非"是否在去重后列表"）。

**回归**：`tests/test_scan_failure_classifier.py`、`tests/unit/manager/facade/test_scan_handler.py`。


## 待确认行的读侧富化与只读统计（0.255.0，生产 434/811 漂移）

**背景**：生产只读 1467 行 `pending_lookup`（811 pending / 656 resolved），其中 688/811
`source_site` 为空、434/811 在 `file_index` 已有同号文件。卡片前端曾把空来源兜底成 `STD`，
且看不到「本地已有」；`/api/pending` 返回全部 811 行而卡片只显示 6 条。分析与策略见
[docs/ops/2026-12-02-pending-linkage-analysis.md](../../ops/2026-12-02-pending-linkage-analysis.md)。

**读侧计算字段契约**（`PendingService.get_pending_items()` 返回行新增键；**不落库、不改数据、
不自动 resolve**）：

| 字段 | 类型 | 含义 | 实现/判据 |
|------|------|------|-----------|
| `in_local_index` | bool | 该标准号在 `file_index` 是否已有文件 | 归一化代号 + 编号键空间命中；**复用** `monitor/reconcile_checks.py::_index_match_keys`（索引键空间）与 `_announce_match_key`（单行键），与 `data_reconcile` 组 4 / `matcher._find_in_file_index` 同口径；**不做** `LIKE` 前缀粗匹配 |
| `source_known` | bool | `source_site` 非空即来源已知 | 空串表示「未知来源」；文案由各端本地化（manager 只给机器值，不返回中文 `source_label`） |
| `reason_key` | str | `reason` 的机器键归一 | `file_missing` / `no_file` / `archive_conflict` 原样保留；否则 `in_local_index=True` 时补 `already_local`，其余返回原值；**原 `reason` 列不变** |
| `age_days` | int | 距 `created_at` 天数 | ISO 8601 解析，空值/坏值 0 |

- 实现位置：`pending_service.py::enrich_pending_items()`（就地补充）+ `derive_reason_key()`
  （纯函数）+ `_index_standard_keys()`（索引键空间，读失败留 warning 并降级为空集合，
  不因展示辅助让列表 500）。
- **无 N+1**：索引键空间**一次批量**读取，N 条 pending 只产生 1 次 `file_index` 查询
  （`tests/test_pending_enrich.py::test_index_keys_read_once_not_per_row`）。
- **只读统计**：`summarize_pending(items)` 返回 `total / in_local_index / source_unknown /
  file_missing`；接口 `GET /api/pending/stats`（admin 只读）直接透出这四个计数，供卡片副标题
  与运维排查。
- **接口兼容扩展**（`docker/api/pending.py`）：`GET /api/pending?limit=N` 只裁剪 `items`
  （`0`=全部，旧调用行为不变），响应新增 `total`（始终是全表 pending 数）；名称回退链
  `fetch_resolved_names()` 只对**返回行**批量查询（limit 生效时不再为全表取名称）。
- **不自动核销 434 行**：同号文件可能属于被代替版本/分部标准/inbox 待确认副本，
  自动改 `status=resolved` 会丢待办；批量标记/核销策略（B/C）待独立维护 op 审批。
- 回归：`tests/test_pending_enrich.py`（富化字段/判据/只读/无 N+1/stats 权限）、
  `tests/test_pending_resolved_name.py`（`total` 兼容），前端
  `web/src/components/dashboard/widgets/PendingItemsCard.test.ts`（14 例）。

## 查询/扫描接入标准代号归一层（2026-12-04，v0.265.0）

共享 Core 的归一层 `pilotstd/core/std_code_alias.py` 在 manager 侧有 **3 个接线点**（Web 服务端与
Win 共用同一 Manager/QueryEngine，无第二套实现）：

| 接线点 | 变化 |
|------|------|
| `ScheduledService.query_by_numbers` / `download_by_numbers` | 引擎条目统一由 `core.validity_checker_support.build_l2_query_item(parsed)` 构造（`raw_code` 优先 + 7 元组 + **canonical 别名归一**）；原始输入仍作回显/DB 键，`items` 与 `inputs` 的下标对齐契约不变 |
| `ManagerFacade._init_query_subsystem` | 新增 `part_lookup=make_part_lookup(db)` 注入 `QueryEngine`：分部回退数据源（`file_index`/`standard_validity` 已知分部）只在这一处接线；测试/未接线时 `None` ⇒ 分部回退整段不启用 |
| `ScheduledService._index_one_file` | 扫描四要素匹配改用 `_scan_code_candidates(parsed)`（归一后 logical_code + `raw_logical_code` + canonical），兼容 `standards.code` 里的 `NBSHT`/`ANSI API` 存量键，避免别名归一后扫描静默 skip |

- 无 schema 变更（保持 83）；无新配置键；不新增迁移。
- 回归：`tests/unit/core/test_l2_query_candidates.py`、`tests/unit/scan/parser/test_alias_canonical.py`、
  `tests/test_scan_failure_classifier.py`（扫描链路）。

## Win 文件监听落盘自动归档（2026-12-07，#9）

**背景**：`pilotstd/scan/watcher.py` 过去只写 `file_index`（08 #3）；Win 门面 `start_watching()`
没有归档出口。本批给监听链补上归档接线，**不新写归档/搬移/去重算法**——全部复用
`archive_standards()`（CLI/Web/Win 的统一归档入口）。

**接线**

- `BaseFacade.start_watching(root_paths=None)`（`facade/_base.py`）：不再直接绑
  `ScanHandler.start_watching`，改为门面方法，注入 `OrganizeHandler.archive_watched_file` 作为
  watcher 的 `archive_callback`；`ScanHandler.start_watching(..., archive_callback=None)` 透传给
  `FileWatcher`。
- `OrganizeHandler.target_path(parsed)`：委托 `OrganizerCore.target_path()`（`organizer.py`）——
  与 `organize()` 同一个 `FileMover.normalize_filename()`，供 watcher 环终止判据使用。
- `OrganizeHandler.archive_watched_file(path)`：2 行委托到
  `pilotstd/manager/facade/_watch_archive.py::archive_watched_file()`（主体放新文件守 G-010）：
  解析文件名 → 目标路径 == 源路径 / 目标已存在同内容 ⇒ 视为已归档跳过（防止「归档 move 事件 →
  再归档」环）→ 否则 `archive_standards([parsed], notify=False)`（单文件不刷批次通知）→
  逐条按 `outcome` 分级记日志：`moved/word_mirrored` INFO 成功、`dedup_skipped` 等 INFO 跳过、
  其余（含 `failed` + `reason_code`）WARNING，**不静默**。
- 开关：`watchdog.auto_archive`（`FACTORY_DEFAULTS` 默认 true）；false 时 `FileWatcher` 不注入回调，
  退回「只更新索引」。

**回归**：`tests/unit/manager/facade/test_watch_archive.py`（环终止/notify=False/逐条 reason/异常降级）、
`tests/unit/manager/facade/test_scan_handler.py`（回调透传 + 门面注入）、`tests/test_scan_watcher.py`
（去抖/异常隔离/取消）。

## 跳过目录/兜底镜像收窄与去重（归档管道 v2，2026-12-08）

**归属**：`pilotstd/manager/organize/mirror.py`（入口）+ `pilotstd/manager/organize/mirror_helpers.py`
（规则/路径纯函数，G-010 拆分）；`OrganizerService.__init__` 注入 `db`（`organize/__init__.py` 一行接线，
镜像成功才能登记 doc_index）；`facade/_auto.py` 在跳过目录镜像与兜底镜像两阶段接线并回报
`fallback_skipped_dup` / `fallback_quarantined`。

**A 收窄（只镜像 settings 规则命中的文件）**

- 命中 `scan.skip_folders`（路径目录段）/ `scan.exclude_patterns`（文件名关键词）/ 扩展名不在
  `scan.extensions` 才允许镜像；规则一律从配置读取，不写死。
- **受支持扩展名但解析失败/归档失败/待确认的文件不再兜底镜像**，留在 inbox；只跳过不搬。
- `organize_skipped_dirs` 由「整目录 `shutil.move`」改为逐文件镜像（保留相对目录与行业代号解析），
  与 `organize_fallback` 共用同一判定/落盘/登记链路；同轮 fallback 不再重复处理已尝试过的源文件。

**B 去重/隔离**

- 镜像前按 `hash_file_content()` 查 `file_index.file_hash`、`doc_index.sha256`（active）与本批次集合；
  命中 → 源文件移入隔离区（`storage.quarantine_dir`，缺省 `<data_dir>/_quarantine/<日期>/<相对路径>`），
  审计 `action=QUARANTINE_DUP`、`detail.dup_of=<已有路径>`，不重复写库。
- 镜像成功必须登记 `doc_index`（`source=fallback`，
  `reason=skip_folder|exclude_pattern|unsupported_ext`）。

**D4 先落盘后登记 + 补偿**：登记失败 → 回滚文件到 inbox + 清理可能写入的 `doc_index` 行 + ERROR，
不留半状态（移动回滚失败也记 ERROR 留痕）。

**D8 外部循环切断**：`inbox/_external` 是终态，两处扫描（skip 目录 / fallback）都以 `is_external_inbox`
剪枝；镜像写入库根前 `mark_self_write` 供 watcher 忽略自写事件（**只作加速**）；目标路径已有持久
`SENT_TO_INBOX` 审计（`was_sent_to_inbox`）时不再镜像回来（跨重启有效）；`_auto` 对以 `_external` 为根的
`auto_run` 零阶段提前返回。

**回归**：`tests/test_archive_pipeline_v2_mirror.py`（默认配置跳过目录→镜像 + doc_index / 规则矩阵 /
hash 去重隔离 dup_of / 登记失败补偿 / `_external` 终态 / 持久 sent 审计跨重启 / watcher 自写与
`_external` / auto_run 拒绝 `_external` 根）、`tests/unit/manager/organize/test_mirror.py`
（规则/路径纯函数与错误分支）。

## 镜像判重：登记三分判活（0.274.9 / Q5，2026-12-10）

- `mirror._find_duplicate` 改走 `find_live_duplicate`（跨 `file_index`/`doc_index`）：
  active+存在=重复；missing+存在=复活仍重复；路径不存在=死账标 missing、不算重复。
- 去重命中仍按原规则移隔离区并写 `QUARANTINE_DUP`；死账不进入 `dup_of`。

## 归档去重隔离（0.274.15，V2-11）

`persist_ops.dedup_standard` 不再 `os.remove`：旧文件移入
`_quarantine/dedup/<日期>/<原相对路径>`，写 `DEDUP_QUARANTINE`（带 `dup_of`），
再删 `file_index` 行；隔离/审计失败保留索引。

## 扫描排除统一（0.274.15，0.274.15 阻塞修）

`scheduled_service.scan_and_index` 改用 `path_rules.is_skipped_dir`，`_quarantine`/`_external`/
回收站目录不再被扫描；回归 `test_scan_and_index_skips_quarantine`。

## 233 漂移定点修复（0.274.17，PR6）

`pilotstd/manager/repair_233.py` 把 2026-12-09 部署对账的 233 漂移（`pending_missing_unmarked=232`
+ `favorite_stale_non_terminal=1`）收敛到 0，判据**复用周巡检同一实现**（`reconcile_checks`），
不另造口径：

- 待确认组：`status='pending'`、`file_path` 非空、文件不存在且 `reason` 不是 `file_missing`
  的行 → 只 `UPDATE reason='file_missing'`，不改 `status`、不改路径、不删行、不动索引；
- 收藏组：仅目标编号（默认 123）→ `status='abandoned'`、`reason_code='no_adapter_for_type'`、
  `updated_at=datetime('now')`；不新增枚举/界面/统计/通知，不批量改其它非终态行；
- 严格审计：每组先写 `audit_logs`（`PENDING_MISSING_CONFIRMED` / `FAVORITE_UNSUPPORTED`），
  写入失败抛 `AuditWriteError` 且该组不更新；UPDATE 行数与计划不符抛 `RepairConflictError`；
- 幂等：第二次应用两组计划数均为 0、不写审计；`preview_233` 只读，返回修复前（实测）与
  修复后（预测）漂移，`apply_233` 返回修复后实测漂移。

**入口**：`python scripts/ops/repair_233.py [--db PATH] [--favorite-id ID] [--stale-days N] [--json]`，
默认干跑，`--apply` 才写库；缺件判定用 `os.path.exists`，须与周巡检同容器/同挂载执行。
**API 入口（0.274.20）**：`pilotstd/monitor/repair_233_op.py` 把同一 `preview_233` /
`apply_233` 注册为维护操作 `repair_233`，走通用
`POST /api/maintenance/ops/repair_233/dry-run|apply`（admin + 令牌 + 自动备份 + 审计），
无需容器 shell；判据/域审计仍在本模块，op 层零复制（见 `maintenance.md`）。
**回归**：`tests/test_repair_233_027417.py`（干跑零变更 / 应用 232+1 / 行不删 / 审计内容 /
二次应用幂等 / 审计失败不更新 / 只碰目标收藏行 / 命令行干跑）+
`tests/test_repair_233_op_027417.py`（op 注册 / 令牌 / API dry-run+apply / 漂移 0 / 行不删）。

## 公告缓存本地查询与聚合本地源（2026-12-15）

- `AnnounceService.lookup_announcement` 返回公告字段（announcement_no/publish_date/abolition_date/
  title/record_id 等），新增 `search_announcements` 供聚合搜索并入；公告表按
  `source_site + TRIM(announce_no)` 兜底关联（`announcement_id` 可能为空）。
- `QuerySubsystem._query_announcement_match`：服务端非冻结进程直接读本地 `announce_svc`，
  不再 HTTP 调自己、不需要 announcement_url/api_key；Win 冻结 exe 保留对端 HTTP 缓存路径。
- `ScheduledService.query_by_numbers`（API 批量查询主路径）同样在服务端优先本地公告缓存；
  指定 `preferred_site` 或 Win 冻结进程跳过缓存，缓存命中时不调用实时引擎。
- `pilotstd/manager/announce_cache_query.py` 统一缓存 QueryResult 构造口径，供 QuerySubsystem 与
  ScheduledService 共用（来源标签 `web端公告缓存` / `web_announcement_match` 不变）。
- 回归：`tests/test_announcement_local_aggregate_20261215.py`、`tests/test_facade_query_full.py`、
  `tests/unit/manager/facade/test_query_subsystem_snapshot.py`。

## PF-01：公告本地搜索 FTS5（2026-12-16）

- `AnnounceService.search_announcements` 改为查询迁移 v92 的 `announcement_search_fts`
  （FTS5 trigram，按 `announcement_record.id` 关联），不再执行 4 列前导 `LIKE` + 相关子查询；
  记录增删改由触发器同步，标题为空时写入回退 `announcements.title`。
- 本地源由 `pilotstd/query/aggregation_local.py::LocalSourceRunner` 从聚合查询开始时并行执行；
  `query.aggregate.local_timeout`（默认 2.0s）独立于外部站点 `per_site_timeout`/`total_budget`，
  本地超时只产生 `公告缓存` 站点 `timeout` 摘要，外部结果照常合并。
- 回归：`tests/test_announcement_local_aggregate_20261215.py`（FTS 增删改、标题回退、本地超时）。

## 2026-12-19 Stage B PR1（Win 流程类）

- **扫描失败元数据回传（UNREC-01）**：`ScanHandler.scan_directory_stream` / `scan_stream` 新增可选
  `on_failed` 回调，在算出 `failed_files` 后回传；`ScanWorker` 用其填充 `unrecognized` 路径并把
  `failed_count` 设为 `len(unrecognized)`，UI 汇总不再报 0/0/0。全成功/非流式路径不变。
- **导入下载状态整体替换（GUI-03）**：`DownloadHandler.adopt_import_download_results(tasks)` 清空并
  重建 `parsed_results` / `queried_items` / `query_results` / `download_list` / `expire_list` /
  `pending_list` / `download_tasks`；仅保留 `saved_path` 非空的成功（或已存在）任务，用
  `parse_standard_number(task.standard_number)` + `query_result` 补 `ext`（取自 saved_path）、
  `std_name/found_name`、`effect_status`、日期/部门/来源等字段，并设 `next_action=archive`、
  `stage_status=archive_ready`。`DownloadUIHandler` 通过新增可选 `parsed_results/clear_table/
  update_button_states` 同步工作台，旧查询行不再被归档。
- **AUTO-01 汇总口径**：`AutoFlowEngine.build_summary_stats(results, available_numbers=...)`
  按“库内已有（file_index 命中现存路径 / 标准库目标存在）∪ 本轮已归档”排除不待处理的条目；
  `adopted_count`、`manual_all`、`found_count`、`not_found_count` 同口径，router `manual_download`
  桶的条目标为 `manual_download` 原因。`AutoUIHandler` 记录本轮 `ARCHIVE_MOVED` 编号，并从
  `file_index.find_by_standard` 或 `organizer.target_path` 探测库内已有。新增 i18n
  `auto_run_manual_row_manual_download` 三语。
- 回归：`tests/gui/test_stageb_pr1_regressions.py`、`tests/gui/test_auto_flow_engine.py`、
  `tests/test_scanner.py`。

## 2026-12-19 注释治理阶段 B B4：分支意图注释

- 范围：manager/docker/scripts/run_batch_tests，本轮给 **130 条 triage A** 补 why 注释（触发范围/正常路径为何不走/后果与代价）；不写 B/C，未改逻辑。
- 仅注释改动：逐文件 Python AST before==after；Web 仅新增/改 `//`；相关测试与独立抽检通过后合批。

## Win 收尾同步（2026-12-19）

- `facade/announcement_source.py` + `_win_announcement_query.py`：WIN-ANN 两功能开关独立（A=`announcement.enabled` 本机采集/使用，B=`query.use_announcement_match` Web实时 HTTP），一次查询整批单源；Web命中不写本地公告表，Web未命中/中途断不读本机（中途断丢弃部分Web整批转本机，本机不可用整批失败）。`facade/__init__.py announce_stream` 普通增量 `since=max(起始日,checkpoint.last_notice_date)`，显式改早回填一次。

### WG-01..04 Win 本机公告管理（2026-12-20，v0.277.0）

- `facade/__init__.py` 新增 `list_local_announcements/get_local_announcement/list_announcement_failures/resolve_announcement_failure/list_local_favorites/add_local_favorite/remove_local_favorite/run_local_reparse` 委托纯本地模块；列表始终读本机 `announcements` 头，不因 Web 开关/可达性改单端双端取数。
- `pilotstd/announce/local_management.py`：公告头分页/有效状态、同号多来源必须带来源的详情、`fetch_failures` 分页/筛选/仅置resolved、标准号主键收藏幂等；失败表无announce_no故不做公告级归因。`local_tasks.py` 只承载 Win reparse任务体，直接复用已有 `AnnounceCrawler.reparse_from_source`（导出+审计+失败不替换）；不扩大附件触发解析。UI worker持进程级公告单飞锁。

### WG-06 本机查询历史（v0.278+，进行中）

- `facade/__init__.py` 新增 `record_local_query_history/list_local_query_history/get_local_query_history` 委托 `pilotstd/query/local_history.py`；仅 `ui/workers/query.py:QueryWorker` 用户主动查询成功后调用，异常只告警不回滚查询结果；列表头分页、详情读输入与结果JSON快照，最多保最近200批。当前已落数据层/记录钩子；Win历史页面待批2余项一并验收。

### WG-08 受管备份/恢复（v0.279.0）

- `pilotstd/manager/backup_admin.py`：`managed_backup_dir=<data>/backups`；手动`pilotstd_manual_*`、退出`pilotstd_exit_*`唯一命名进入同目录；旧根`pilotstd.db.bak`只读列出`restorable=False`且恢复函数拒绝，不删不改名；`restore_managed_backup`仅受管项→`preflight`→一次性token→既有`restore_backup`（安全备份/失败回滚/审计）。本轮不调用`prune_old_backups`，保留策略另批。

### WG批3本机总览读服务（v0.280.0）
- `pilotstd/manager/standard_stats.py:four_status_counts` 从WG-07 UI移到服务侧，WG-09与`StandardStatusDialog`共用，未知=未知桶-upcoming口径不变。
- `pilotstd/manager/dashboard_snapshot.py:get_dashboard_snapshot` 纯只读聚合WG-11公告概览/对账、WG-10下载摘要、WG-07标准四桶、WG-06查询历史/收藏；facade `get_local_dashboard_snapshot`，不访问网络/不缓存/异常不吞。`announcement_overview/announcement_reconcile`与`download_queue_summary/list_download_queue`由facade委托纯读模块。

- **2026-12-27 B 异步索引入队（v1.20）**：`archive_standards` 的 moved>0 路径在 `register_moved_standards` 末尾调用 `_archive_pdf_hook.enqueue_archived_pdfs`，只对移动成功的 PDF（`outcome∈{moved,word_mirrored}` 且 `.pdf`）做哈希+血缘/PENDING 作业入队（不 OCR、不建 attempt）；钩子异常只告警，不回滚归档/通知/审计；配置来自 `FACTORY_DEFAULTS`（`archive_pdf.*`），不写真实配置。


### 2026-12-30 合并后 CI 修复（注释同步）

- `pilotstd/manager/facade/_archive_pdf_hook.py` 仅补充 G-064 意图注释（队列关闭/无 PDF 移动项时提前返回，避免无谓入队写入），无逻辑/行为变更。
