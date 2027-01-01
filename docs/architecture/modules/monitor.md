# 模块文档：监控与任务可观测性（Monitor）

| 属性 | 值 |
|------|-----|
| 模块路径 | `pilotstd/monitor/` |
| 职责 | 文件系统监控（`/inbox` 自动扫描归档）与后台任务执行健康度（停滞检测） |
| 入口 | `pilotstd/monitor/__init__.py`、`docker/api/monitor.py`、`docker/scheduler.py` |
| 状态 | 活跃 |

## 模块构成

| 文件 | 职责 |
|------|------|
| `config.py` | 文件监控配置与当日统计（配置存 `cache_config`，统计按天落 `monitor_stats`） |
| `scheduler.py` | 基于 watchdog 的文件监控调度器（外部调用入口 `FileMonitorScheduler`） |
| `handler.py` | 监控事件处理（去抖、去重、归档触发） |
| `task_health.py` | 后台任务健康度与停滞检测（**纯函数、只读**；2026-11-29 新增；0.244.0 增结构化原因/partial/最近失败原因） |
| `task_runs.py` | 执行历史行的对外视图映射（两个历史入口单一事实源；0.244.0 新增） |
| `data_reconcile.py` | 数据完整性周巡检编排（四组八项对账 + 库体积体检 + 单条汇总告警；默认零业务写入） |
| `data_reconcile_ops.py` | 归档管道 v2 对账**动作层**：外部孤儿送回、每日五数报告、D1 缺件软删/30 天清理（2026-12-08 从 `data_reconcile.py` 拆出守 G-010） |
| `reconcile_checks.py` | 对账检查组实现（只读 SELECT + 文件系统探测；2026-11-30 组 4b 口径对齐 matcher；2026-12-08 增重复/资料缺件/磁盘孤儿三组） |
| `guard_checks.py` | 六项巡检守护指标（隔离区增长/附件一致性/目录环比/备份年龄/缓存过期/外部终态；只读出数，0.274.22） |
| `doc_index.py` | 资料索引（非标准文件）唯一 upsert/缺失标记入口；`status=active/missing` 软删，不参与标准命中（2026-12-08） |
| `file_registration.py` | 标准索引/doc_index 唯一登记入口（`FileRegistrationService`），同一 path 跨索引互斥（2026-12-08） |
| `external_writes.py` | 外部写入送回终态 `inbox/_external/<日期>`、自身写入 ignore 加速集、`SENT_TO_INBOX` 持久审计（2026-12-08） |
| `data_repair.py` | 数据完整性漂移修复核心（干跑计划 + 单事务应用 + 同事务域审计；0.236.0 从离线脚本抽出） |
| `data_repair_match.py` | 修复候选匹配（索引/存活公告行唯一候选判定；0.236.0 为守 G-010 从 `data_repair.py` 拆出） |
| `maintenance_ops.py` | 受控维护操作框架（op 注册表 + 干跑计划令牌 + 单飞锁 + 自动备份 + 审计 + 观测；0.236.0 首批 `data_repair`） |
| `repair_233_op.py` | `repair_233` 维护 op（0.274.20）：`db_path` 适配 + 计划哈希 + 单事务包装，核心复用 `pilotstd/manager/repair_233.py`；无 DELETE/文件移动 |
| `capability_book_apply.py` | **文件型**维护 op：两轮实测聚合 → 能力书 YAML 受控回写（dry-run diff + 文件备份 + 原子写 + 热加载 + 回滚；0.271.0；写层/输入层拆到 `capability_book_writer.py`/`capability_measurement.py` 守 G-010） |
| `validity_dirty_cleanup.py` | `standard_validity` 已知损坏模式清洗 op（plan/apply + 域审计 + 幂等；0.267.0） |
| `db_health.py` | SQLite 体积/留存体检与手动 `VACUUM` 守卫（不进 cron） |

> 执行历史的**写入链路**在 `pilotstd/core/task_status.py` / `task_history.py` /
> `task_history_fallback.py`，本模块只负责「读历史 → 算健康度」，不修改任务执行状态。

## 数据完整性周巡检（2026-11-29 起，v0.234.0 口径修正）

- 四组关系：`file_index` ↔ 磁盘；`pending_lookup` ↔ `file_index`；`favorite_downloads` ↔ 终态；
  `announcement_record` ↔ `file_index`（近期 `matched=1` 窗口）。只报告漂移，不删/不改业务数据；
  `fix_safe`（默认关）只把"文件已丢失"的 pending 行标 `reason='file_missing'`。
- 报告落 `cache_config` 状态键 `monitor_state.data_reconcile_report`，按周 cron `data_reconcile`
  （默认周日 03:00）执行；有漂移/超阈值发一条 `data_reconcile_alert` 汇总。
- **组 4b 口径（v0.234.0）**：对齐写入 `matched=1` 的 `announcement/matcher.py`
  （代号归一 + 编号；含 `superseded_by` 被代替号回退；`part`/`year` 不参与）。`matched=1` 语义是
  "同代号同编号的标准在索引里有"，不承诺公告那一版/那个分部已入库——分部命名差异与新版未下载不是
  数据不一致（2026-11-30 生产 450 处 → 1 处）。
- **离线修复**：`scripts/ops/data_reconcile_repair.py` 默认干跑（`--apply` 需 `--yes`，单事务 + 审计 +
  幂等，只改指到已存在对象；公告类 only-observe）。取证与处置见
  `docs/ops/2026-11-30-data-integrity-remediation.md`。
- API：`GET /api/monitor/data-reconcile/report`（只读）、`POST /api/monitor/data-reconcile/run`
  （admin + 审计）、`GET /api/monitor/db-health`、`POST /api/monitor/db-health/vacuum`（admin + 守卫 + 审计）。
- **0.274.22 守护数值**：报告 schema 2 新增 `guard_checks[]`（不改变 drift/severity/告警口径；
  每项 `{name,label,status,value,reason}`）：
  `quarantine_growth`（文件/字节总量、近 7 天增量与上一报告差）、
  `attachment_consistency`（非 HTML 附件数、被引用数、缺失引用、孤儿附件）、
  `directory_wow`（文件/目录/顶层目录、近 7 天新增与上一报告差）、
  `backup_age`（最近 `pilotstd_*` 备份年龄/大小、**8 天（192h）警告线**：与
  `auto_backup` 每周日 03:00 的周期对齐，给周备份留 1 天余量，避免一周 6 天误报 warning）、
  `cache_expiry`（`standard_info_cache` 总数、stale 数、30 天 TTL 过期数）、
  `external_terminal`（`inbox/_external` 文件数/字节、最老年龄、被索引泄漏数）。
  实现 `guard_checks.py`，由 `run_reconcile` 汇总；生产 `data_reconcile` cron 当前在配置中关闭时，
  可用 `GET /api/monitor/data-reconcile/preview` 或 admin `run` 取数。

## 归档管道 v2：对账三查询 / 外部送回 / 每日五数 / D1 缺件生命周期（2026-12-08）

- **三查询**（`reconcile_checks.py`，只读，进周巡检与告警）：
  - 重复 `duplicate_sha256`：`file_index.file_hash` 与 `doc_index.sha256` **各自库内**同 sha 多行；
    同一 sha 跨两张索引各一行不算重复（不做跨索引双写）；`_quarantine` 是移出库的旧版，
    两侧均排除（2026-12-13 实测 target+隔离旧版会形成 3 组假重复）；
  - 资料缺件 `doc_index_missing_on_disk`：`doc_index.status='active'` 但盘上无文件；
    标准侧缺件仍由组 1 报告，且 `file_index.file_status='missing'`（已软删）不再重复计漂移；
  - 磁盘孤儿 `disk_orphan_unregistered`：只扫库根/分类目录，跳过 `.recycle` 与 `_external`；
    未配置库根（`storage.root_dir`）时降级 `skipped/no_library_root`，不误报。
- **外部孤儿送回**（`data_reconcile_ops.send_external_orphans`）：只搬 **库根散件** 到
  `inbox/_external/<日期>/`，写 `audit_logs(action='SENT_TO_INBOX')`，**不写 doc_index**；
  `was_sent_to_inbox` 以审计为持久事实防重复（重启后同一原路径不再搬）。分类目录孤儿只报告
  （891 存量先定性），watcher 侧同步 ignore `_external`/自身写入（见 `scan.md`）。
- **每日五数**（`data_reconcile_ops.run_daily_report`）：`library_files`（库内登记）/ `top_level_files`（**直接位于库根**的文件，不含子目录；目标为 0，非 0 即 G 项未完成）
  （库根直下文件）/ `unregistered_files`（无登记）/ `duplicate_groups`（重复组数）/ `missing_files`
  （未软删 + 已软删缺件）；报告落 `monitor_state.data_reconcile_daily_report`，超 `DAILY_THRESHOLDS`
  复用既有 `data_reconcile_alert` 一条汇总（`build_alert_payload` 载荷结构不变；无「忽略告警」开关）。
  库根不存在（未挂载）时**跳过一切写动作**，避免把挂载失败误判成整库缺件。
- **D1 缺件生命周期**（`data_reconcile_ops.locate_missing_evidence/mark_confirmed_missing/
  cleanup_missing_registrations`）：核实顺序＝隔离区（`{data_dir}/_quarantine`）同 hash → 回收站
  （`{library_root}/.recycle`）同 hash → 其他登记路径；确认缺件 → `file_index.file_status='missing'`+
  `missing_at`（或 `doc_index.status='missing'`）+ `MISSING_CONFIRMED` 审计（证据写进 detail，不删行/不删文件）。
  30 天清理只清**软删登记**：文件回归（挂载恢复）恢复 active，否则删登记行；正常文件与近期软删不动。

**回归**：`tests/test_archive_pipeline_v2_reconcile.py`（19 例：补行/修复/三查询/外部送回/核实/软删/
清理/五数/告警/只读/挂载保护/watcher ignore）、`tests/test_monitor_data_reconcile.py`（既有四组八项不回归）。

## 受控维护操作（2026-11-30 起，v0.236.0）

周巡检只报告、离线脚本只能在容器内跑；**远程 apply** 走受控维护操作框架：

- 契约：`pilotstd/monitor/maintenance_ops.py::MaintenanceOp`（op_id / 风险 / 是否写库 /
  是否需备份 / 是否支持干跑 / 超时），本批只注册 `data_repair`（核心实现
  `pilotstd/monitor/data_repair.py`，与 `scripts/ops/data_reconcile_repair.py` 同源）；
- 安全包络：admin + CSRF、**干跑计划令牌**（`plan_hash` 绑定 + 600s TTL + 一次性）、
  apply 前重算计划比对哈希、单飞锁、apply 前自动备份、包络审计 + 同事务域审计、
  `task_execution_history` 观测；错误码 401/403/404/409/422 语义见模块文档；
- API：`GET /api/maintenance/ops`、`POST /api/maintenance/ops/{op_id}/dry-run`、
  `POST /api/maintenance/ops/{op_id}/apply`（admin；写端点 G-051）+ 前端
  `/monitor/tasks?tab=maintenance` 的维护操作卡片；
- 完整契约/流程/回滚手册：`docs/architecture/modules/maintenance.md`、
  `docs/ops/2026-11-30-maintenance-ops-runbook.md`。
- **0.271.0 文件型 op**：`capability_book_apply`（能力书受控回写）只在 `docker/app.py` 的
  lifespan 注册（失败 logger.error 继续启动、幂等）；框架 DB 备份不适用，op 内做 YAML 文件
  备份/原子写/热加载/失败回滚；详见 `maintenance.md` v0.271.0 节。
- **0.274.20 `repair_233`**：把 PR6 的 233 漂移修复（232 pending 缺件 + 1 收藏停滞）
  经通用 ops 端点暴露；dry-run 给 232/1 与漂移预测，apply 单事务调用
  `pilotstd/manager/repair_233.py::apply_233`（域审计先行），详见 `maintenance.md`。

## 历史 PDF 回填 Web 控制（GOV-06，2027-01-01）

- **入口**：运行与维护 → 维护操作 `/monitor/tasks?tab=maintenance` 的 `ArchivePdfBackfillCard`
  （与维护操作/缓存维护并列，不新开页面/路由/侧栏项）；Win 无界面（GOV-05 另项）；
  CLI `archive-pdf-backfill` 保留且参数/退出码/默认 state 命名不变。
- **API**（`docker/api/archive_pdf_backfill.py`，经 `docker/api/maintenance.py` include；全部
  `@require_role("admin")`，POST 走全局 CSRF）：
  - `GET /api/maintenance/archive-pdf-backfill/status`：只读监控（覆盖率 + 运行信息 + state/report 摘要）；
  - `POST /api/maintenance/archive-pdf-backfill/dry-run`：只读候选检查（`ReadOnlyDatabase` +
    `run_backfill(dry_run=True)`，不写 DB/state/report/status，不写审计）；
  - `POST /api/maintenance/archive-pdf-backfill/start`：请求体 `{"confirm": true}` 且 `extra=forbid`；
    后台 daemon 线程启动，HTTP 立即返回；默认从既有 state 续跑；
  - `POST /api/maintenance/archive-pdf-backfill/stop`：仅置停止事件，当前文件完成后收口并保留断点。
- **核心**：`pilotstd/archive_pdf/b_web_backfill.py::BackfillController`（进程内 threading 单飞）；
  `pilotstd/archive_pdf/b_web_summary.py` 承载白名单摘要/运行文件读取（G-010 拆分，均 ≤400 有效行）。
  dry-run 只读；后台线程用独立 `Database(db_path)` 调用既有 `run_backfill`，不改变回填核心语义。
- **来源与路径**：DB 只取服务端 `mgr.db.path`；库根按 CLI 同口径（`STANDARD_ROOT` →
  `storage.root_dir` → 默认）；B 配置来自 `config_from_settings(mgr.cfg)`；API 不接受任何客户端
  DB/库根/state/report/脚本路径参数。
- **运行文件**（由服务端 `<db>` 派生，客户端不可指定）：state `<db>.backfill-state.json`（与 CLI
  默认同名，支持续跑/交接）、report `<db>.backfill-report.json`（Web 脱敏报告）、
  status `<db>.backfill-web-status.json`（运行状态，供重启后监控）。摘要只返回计数/状态/时间/
  安全错误码，不含路径/items/PDF 正文/片段/凭据；残留 `running` 状态读为 `interrupted`。
- **审计**：`start` 成功写 `ARCHIVE_PDF_BACKFILL_START`；冲突/失败写 `..._START_REJECTED`；
  停止写 `..._STOP`/`..._STOP_FAILED`；detail 只含 `from_ip` 与安全 reason/布尔；`status`/`dry-run`
  不写审计。
- **单飞与并发边界**：`BackfillController` 只保证当前单个 uvicorn 进程内不双跑
  （`docker/entrypoint.sh` 无 `--workers`）；多 worker/多副本，或 CLI 与 Web 同时运行，均不互斥；
  运行期间不要另起 CLI 回填同一 DB。停止在文件边界生效并保留断点（见
  `docs/onboarding/08-known-boundaries.md`「历史 PDF 回填 Web 控制边界」）。
- **错误映射**：`already_running`/`db_not_found`/`library_root_missing`/`config_invalid` → 409；
  `confirmation_required` → 422；`start_failed`/`dry_run_failed`/`stop_failed`/`status_failed` → 500；
  错误体 `{detail:{code,message_key,detail}}`，完整异常仅写服务器日志。
- **前端**：`web/src/api/archivePdfBackfill.ts`（4 端点 + 类型，`routeTag` 默认 `/monitor/tasks`）、
  `web/src/composables/useArchivePdfBackfill.ts`（状态/轮询/二次确认/动作）、
  `web/src/components/ArchivePdfBackfillCard.vue`（展示与绑定）；三语 `monitor_tasks.backfill.*`；
  错误码显式映射三语；日期按当前 locale 本地化；样式走 token；G-051/G-064/G-055/G-010 均纳入门禁。
- **未验证/边界**：真实生产回填、真实后端浏览器路径、多 worker/CLI 并发、Web 启动后的长时间运行与
  真正中断恢复未验证；本轮不执行生产回填。

## 任务可观测性

> **2026-12-16 V4-02**：调度器互斥锁读取 `scheduler_lock.pid` 后先用
> `pilotstd/platform/process_liveness.py::pid_is_alive` 查存活；死 PID 即使 heartbeat
> 新鲜也可接管，PID 存活才按 90s 心跳判断；心跳不可解析且 PID 存活时仍保守跳过。

### 记录来源

`docker/scheduler.py::register_job_func()` 为调度器注册表内全部任务包一层观测装饰器，
把每次执行写入数据表 `task_execution_history`：

- 普通任务：`capture_task_error`（记录 + 失败通知）；
- `validity_check` / `auto_backup`：`observe_task_error`（只记录，沿用各自的异常/通知链路）；
- 手动立即执行入口（如备份可恢复性演练）：`observe_task_run(..., trigger="manual")`。

记录字段：任务 id、触发方式（`cron` / `manual` / `startup`）、开始/结束时间、耗时、结果
（`success` / `partial` / `error` / `skipped`；失败在 DB 中沿用历史值 `error`，读取侧统一归一为
`failed`，保证老调用方与老记录兼容）、错误摘要（≤1000 字符）。**0.244.0（颗粒度批次4）**起
执行历史再补四维：`reason_code`（`network/auth/timeout/data_missing/permission/unknown`）、
`summary`（可读摘要）、`processed/succeeded/failed/skipped` 计数。装饰器统一产出——调度任务
返回计数 dict 时自动摘取（`indexed/skipped/failed` 等），也可显式 `mark_task_counts()` /
`mark_task_partial()`；**有成功也有失败 ⇒ `partial`**，不再把部分成功算作 success。
历史行（v81 之前）新列保持 NULL：只可展示"跑没跑/耗时"，**不可用于成功率/原因分布统计**；
读取历史失败行时按错误文案做只读原因回放（不写库）。对外展示的 `error_summary` 一律脱敏
（复用通知模块 `redact_message`），落库保留原始报文供排障。

**写库可靠性（0.267.0，手动触发丢失 manual 行修复）**：`task_history._get_db()` 改为进程级按库
路径缓存 `Database`（不再每次写库新建实例跑 pragma/迁移 checksum）；`write_execution_record()`
写失败时降级链为「**全新独立 sqlite3 连接直写** → **补偿 spool**
`<data_dir>/task_history_spool.jsonl`（JSONL+fsync）→ `ERROR` 留痕」，返回是否落库；
`task_status._record()` 对未落库记 `NOT persisted` ERROR 并在内存缓存标 `history_write_ok=false`；
`flush_execution_record_spool()` 在下一次成功写入/手动入口把 spool 补写回库；
`observe_task_run(..., db=...)` 可显式注入可用连接。**手动触发不再出现「执行成功但历史无行」**，
cron 行为不变；缺失记录可从 spool 文件人工追溯/补写。

### 停滞判定（`task_health.py`）

```
预期周期 ← APScheduler 触发器真实周期（IntervalTrigger.interval / CronTrigger 采样）
         ← 推导失败回退静态默认表
锚点     ← 最近一次成功结束时间（无成功记录时退化为最近一次执行）
超期     ← now - 锚点 > 预期周期 × 1.5
停滞     ← 超期 或 连续失败 ≥ 3 次
从未执行 ← 任务在注册表内但没有任何执行记录
```

输出每任务：最近状态、成功率（成功 /（成功+partial+失败））、连续失败数、`partial_count`、
平均耗时、下次执行时间、停滞标记与**结构化原因**（`{code, message_key, detail}`）：
连续失败的 detail 是最近失败的脱敏摘要，并附 `last_failure_reason_code/key` 供前端三语展示。
判定**只报告不重启**；多进程部署时没有调度器快照的 worker 把任务标为 `registered=false`，
既不误报停滞，也不隐藏历史记录。

### 任务链路指标（`pipeline_runs`，0.244.0 T-02）

- 生产 30 天 `pipeline_runs` 仅 3 行的根因：只有 Web `/api/scan` 会创建 run，自动管道
  （`pilotstd/manager/facade/_auto.py`）从未接线。0.244.0 起自动管道经
  `pilotstd/task/pipeline_metrics.py` 创建 run 并按 scan/query/download/archive 记阶段指标；
- `PipelineRunStore.update_step()` 签名不变：进入阶段记 `started_at`、完成/失败折算
  `duration_ms` 并摘取 `step_results` 数字计数；`archive` 完成时按 moved/failed 推导 run 终态
  （`success/partial/failed/stopped/interrupted`）；四个 Web 端点零改动即获得链路指标；
- 历史 run 的 `outcome` 为空串（unknown）、`stage_metrics` 为 `{}`——**不把历史成功猜成
  success**，前端显示"历史批次不可统计"。
- **与主线 0.243 `pipeline_items` 的整合**：逐条状态继续由主线 `pipeline_items` 承载，本批
  **不重复建表**；链路只读视图的每个 run 附 `items_summary`（`PipelineItemStore.summary()`
  批级口径），阶段 `items` 计数由 `by_status` 经主线 `item_status.item_stage()` 折算，
  与 `stage_metrics` 的阶段操作计数并存（两种口径，互不覆盖）。

## 只读 API

| 端点 | 说明 |
|------|------|
| `GET /api/monitor/task-runs?task_id=&limit=&offset=` | 执行历史分页（`limit` 1~100、默认 20，`offset` ≥0）；item 同时含原始 `status` 与归一 `result`，以及 `reason_code`/`reason_key`/`summary`/`counts`（历史行 counts=null 表示不可统计） |
| `GET /api/monitor/task-health` | 每任务健康摘要与**结构化停滞原因**（`reasons: [{code, message_key, detail}]`，`reason_codes` 兼容旧前端）；响应含 `overdue_factor` / `failure_threshold` / `window_days` / `partial_count` |
| `GET /api/monitor/pipeline-runs?limit=&offset=` | 最近批处理链路摘要：`outcome`/`trigger`/总耗时/每阶段 `stages`（状态、起止、耗时、计数、逐条 `items`）/`items_summary`（复用主线 `pipeline_items` 批级汇总） |
| `GET /api/monitor/pipeline-runs/{run_id}` | 单次批处理阶段明细（附加原始 `step_results` 与 `items_summary`）；run 不存在 404 |

均沿用监控路由既有的 admin 鉴权，只读无副作用、不写审计、不触发任务。

### 历史入口口径统一（0.244.0 T-05）

`/api/scheduler/history`（旧入口，page/size）与 `/api/monitor/task-runs`（新入口，limit/offset）
是同一张 `task_execution_history` 的两个入口。0.244.0 起：

- **单一事实源**：行 → API item 的唯一映射在 `pilotstd/monitor/task_runs.py`
  （`to_task_run_item`），两个端点共用；排序统一 `finished_at DESC, id DESC`，过滤参数语义一致；
- 同一 run 在两页显示相同 `result`/`reason_code`/`summary`/`counts`，不再出现 `error` vs `failed`
  对不上账；旧字段名（`task_name`/`error_message`）保留但 `error_message` 已是脱敏值；
- `/api/scheduler/history` 标记为**兼容入口**，新代码用 `/api/monitor/task-runs`；
  不删除历史数据、不迁移历史行。

## 前端面板

`/monitor/tasks`（`web/src/views/MonitorTasksView.vue`，仅管理员）：

- 任务列表：任务名（三语）、最近结果、最近执行时间、平均耗时、成功率、连续失败、停滞徽标、原因、下次执行；
- **任务名展示规则**：主字段显示三语任务名（唯一映射表 `web/src/config/taskLabels.ts::TASK_LABEL_KEYS`
  → 语言包 `task_name.*`），副行小字与 `title` 悬浮保留原始 task id 供日志/API 排障；
  未登记的新 id 回退原 id 显示，不出现空白单元格（新增任务须同批补映射与三语文案）；
- 展开行：按需拉取该任务最近 5 次执行记录（触发方式 / 开始 / 结束 / 耗时 / 结果 / 原因 /
  摘要 / 错误摘要）；
- **链路区块**（0.244.0 T-04）：`web/src/components/monitor/PipelineRunsPanel.vue` 展示最近
  10 次批处理的终态（`success/partial/failed/stopped/interrupted/unknown`）、来源
  （web/auto/manual）、总耗时与阶段链；展开行看每阶段状态/耗时/计数/错误，历史批次提示
  "不可统计"；数据来自 `GET /api/monitor/pipeline-runs`；
- 维护操作标签（`/monitor/tasks?tab=maintenance`）：`MaintenanceOpsCard`（受控维护操作）并列
  `CacheMaintenance`（缓存使用量/上限、valid/stale/refresh_pending、各表明细、立即清理与刷新统计；
  数据来自 `GET /api/cache/stats`、`POST /api/cache/cleanup`，清理仍为 admin + `CACHE_CLEANUP` 审计）；
  缓存容量配置在设置 → 系统 `CacheConfig`；
- 历史 PDF 回填卡片（GOV-06，2027-01-01）：`ArchivePdfBackfillCard` 与维护操作/缓存维护并列，展示
  本地正文索引覆盖率、运行状态、断点与报告摘要；先只读检查候选，再经二次确认后台启动（默认续跑，
  运行中可请求停止）；运行中每 5 秒轮询，组件卸载清理定时器；数据来自
  `/api/maintenance/archive-pdf-backfill/*`（见下节与 `docs/architecture/modules/maintenance.md`）；
- 三语文案（`monitor_tasks.*`，含 `monitor_tasks.pipeline.*` / `monitor_tasks.cache.*` / `run_reason.*` / `status.partial`），
  使用 App* 设计系统组件与 `AppLoading` / `AppToast`；
- 与 `/scheduler`（调度器运行态）互补：前者回答「任务健康吗」，后者回答「任务排在哪」。

## 容量与边界

- 执行历史清理沿用 30 天 + 每任务 2000 条上限，高频任务（每分钟）约保留 33 小时；
- 本模块无写端点：不提供手动执行/重启/清理历史操作；历史清理由调度器节流自动完成；
- 记录写入失败只记日志，不影响任务本身；通知与执行记录解耦，避免重复上报。

## 契约测试

- `tests/test_monitor_task_runs.py`：v78 迁移与历史回填、成功/异常/跳过/手动记录、
  停滞规则（超期/连续失败/从未执行/窗口过滤）、API 分页与鉴权；
- `tests/test_task_history_partial.py`：v81 迁移（partial/计数/原因/摘要列，历史行不伪造）、
  partial 判定矩阵、原因分类与脱敏、结构化 reasons/最近失败原因、两个历史入口口径统一；
- `tests/test_pipeline_run_metrics.py`：自动管道创建 run 并记 5 阶段指标、Web 逐阶段
  `update_step` 的耗时/计数/终态推导（含主线批级 `partial` 透传）、链路只读 API 契约与鉴权、
  链路视图复用主线 `pipeline_items` 汇总（`items_summary`/阶段 `items`）；
- 前端：`web/src/views/MonitorTasksView.test.ts`（任务表 + 链路区块 + 三语）、
  `web/src/components/monitor/PipelineRunsPanel.test.ts`（阶段/展开/历史不可统计/刷新事件）、
  `web/src/components/CacheConfig.test.ts` / `CacheMaintenance.test.ts`（缓存配置与维护拆分）、
  `web/src/api/monitorTasks.test.ts`（API 契约）、
  `web/src/components/ArchivePdfBackfillCard.test.ts` / `web/src/api/archivePdfBackfill.test.ts`
  （历史 PDF 回填卡片：加载/三语/空态/候选检查/二次确认/停止/错误/轮询与卸载清理/脱敏）；
- 历史 PDF 回填 Web 控制：`tests/test_api_archive_pdf_backfill.py`（admin/CSRF/审计、服务端来源、
  confirm/extra forbid、错误映射、真实临时 DB dry-run/start、单飞/stop、脱敏）与
  `tests/unit/archive_pdf/test_archive_pdf_b_web_backfill.py`（控制器单飞/失败/摘要/残留 running）；
- 既有回归：`tests/test_monitor*.py`、`tests/test_scheduler*.py`、`tests/test_task_history.py`、
  `tests/test_pipeline_store.py`。

## 归档管道 v2：doc_index / 三查询 / 缺件 / 外部送回（2026-12-08）

- **doc_index**：非标准资料独立登记（`pilotstd/monitor/doc_index.py`），字段
  `path/sha256/size/source/reason/status(active|missing)/created_at/updated_at/missing_at`；
  不参与标准命中；统一登记入口 `file_registration.py` 做跨索引互斥。
- **存量 891**：`pilotstd/monitor/legacy_doc_seed.py` 按 CSV 补登记 `source=legacy`，
  只登记不移动，可 dry-run/幂等；新文件仍走新规则。
- **对账三查询**：`reconcile_checks.py`/`duplicate_checks.py` 提供重复（含跨索引）/
  资料缺件/磁盘孤儿；孤儿只扫库根与分类目录，跳过 `.recycle`/`_external`。
- **隔离区不登记（2026-12-13，0.274.16）**：`root_consistency._replace` 把旧版移入
  `_quarantine` 时删除该路径的 `file_index` 行；启动 `archive_reconcile` 清理历史残留
  （`action=QUARANTINE_INDEX_REMOVED`）；`duplicate_sha256` 两侧都排除 `_quarantine`。
  修后登记数 1127 + doc 1392 = 2519（与盘上跳过隔离区一致）。
- **外部送回**：`data_reconcile_ops.py` 把库根孤儿移到 `inbox/_external/<日期>`，
  持久 `SENT_TO_INBOX` 审计（`external_writes.py`），不写 doc_index；fallback/watcher
  跳过 `_external`，切断送回→镜像循环。
- **缺件 D1**：`file_index.file_status/missing_at` 与 `doc_index.status/missing_at`
  软删；`watcher.on_deleted` 不再硬删登记；30 天清理由 daily 报告/清理任务执行。
- **测试**：`tests/test_archive_pipeline_v2_{migration,registration,external_loop,mirror,reconcile,legacy_seed}.py`。

## 归档管道 v2 单次触发入口（admin，2026-12-09）

- POST /api/monitor/reconcile/daily/run：五数报告，body {apply:false} 默认 dry-run；
- POST /api/monitor/reconcile/external/run：外部写入送回，dry-run 列候选，apply 才移入 inbox/_external/<日期>；
- POST /api/monitor/reconcile/missing/run：缺件软删，dry-run 列候选，apply 才标 missing；
- 写动作复用 data_reconcile_ops，写审计；不新增“忽略告警”开关。
