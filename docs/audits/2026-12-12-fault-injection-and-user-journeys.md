# 暴露盘点 v4：故障注入 × 用户旅程（2026-12-12，只读 + 副本库）

> 目标：在结构盘点之外补两个视角——**A 故障注入**（打出来的行为缺陷）与
> **B 用户旅程**（走出来的功能不完善），断点全部编号并并入总账。
>
> 边界：只读源码 + 副本库 + 本机；**未改业务代码、未发版、未碰生产**。
> 所有结论均带命令输出或 `文件:行`；无“未查”。

## 0. 任务包分析（接包七项）

| 项 | 结论 |
|---|---|
| 归属 | 分析岗交付；落盘 `docs/audits/`，编号进 `docs/governance/ISSUE_LEDGER.md`；不触碰 `pilotstd/`、`docker/`、`web/`。 |
| 类别聚合 | 注入 5 条（4 条必做 + 1 条追加）；旅程 13 任务 × 5 检查点 = 65 格；同类缺陷按“文件已动/账未落”“入口缺失”“原因不可见”聚合，不逐样本重复开号。 |
| 改动面与冲突 | 仅新增本文 + 台账追加；无代码 diff、无 schema 变更、无并发写生产。 |
| 并行/串行 | 注入共用一份副本库与一个 127.0.0.1 服务，**串行**；旅程以只读 GET 为主，串行复核关键写路径。 |
| 验收 | 每条注入在副本库 + 真实 HTTP 路由跑通；每条旅程走真实入口/真实或代码同源路径；四个数自洽（见 §2、§3.2）。 |
| 门禁预检 | 不改源码，不触 G-010/四件套；文档新增不引入 API 路径声明；不跑发版门禁。 |
| 发版口径 | **本批无发版**。2026-12-12 用户裁定按“坏没坏”重排：0.274.16 先做 V4-01/03、V4-10、V4-06、V4-17、P2-26；P2-24/P2-25 与 retire/三条 AST 门禁移到 0.274.17（见 §5.1）。 |

**已查阅**：`AGENTS.md`（L0/L1/L2）、`docs/audits/2026-12-12-inventory-v2.md`、
`docs/audits/2026-12-12-inventory-layer2.md`、`docs/audits/2026-12-12-entrypoints.md`、
`docs/governance/ISSUE_LEDGER.md` §十/§十一、`docs/plans/2026-12-13-027416-retire-and-gates.md`。

## 1. 环境与可复现基线

| 项 | 值 |
|---|---|
| OS / Python | Windows（本机）；Python 3.14.2；SQLite `journal_mode=wal` |
| 副本库 | `C:\Temp\v4audit\data\pilotstd.db`（从 `data/pilotstd.db` 复制，schema 91） |
| 库根 | `C:\Temp\v4audit\library`（配置副本，不动仓库 `data/`） |
| 服务 | `127.0.0.1:18080`，`docker.app:app` 真实 uvicorn；副本 admin 账号仅存在于副本库 |
| 外部 | query/download 用真实站点（openstd 可达；cqis 下载成功）；未使用生产凭证 |
| 源码状态 | 业务代码区 `git status --short -- pilotstd docker web` 为空；仅有本文与 `ISSUE_LEDGER.md` 的 docs 变更 |

**注入实现说明**（不改业务代码，只在测试进程内挂延迟/错误）：

- `kill -9`：Windows 下 `Stop-Process -Force` = `TerminateProcess`，无信号处理、无 `finally`、无落盘清理，等价于崩溃；
- 只读库：先测真实文件 `attrib +R`（启动即失败），再在运行期让 `Database.execute` 对写语句抛
  `sqlite3.OperationalError("attempt to write a readonly database")`，保留同一错误语义；
- 磁盘满：本机无管理员权限造小分区/配额，改用写盘边界抛 `OSError(28, "No space left on device")`；
  另以 DB 写边界抛 `database or disk is full` 复测；这是**等价错误注入**，不是真实分区；
- 并发 apply：在 `_execute_apply` 前加 6s 窗口，确保两个请求真正重叠。

## 2. A 故障注入表（5 条）

| # | 注入方式 | 期望行为 | 实际 | 结论 |
|---|---|---|---|---|
| A1 | 归档第 4 次 `upsert` 前挂起，`TerminateProcess` 强杀 | 重启后 items/index/文件一致，可对账/续跑 | items 8 failed、index 3、磁盘 4（1 孤儿）；对账 0 孤儿；调度器跳过 | **断 V4-01/V4-02** |
| A2 | 运行期库只读（写语句抛 readonly） | 失败可见、无半截、可恢复 | 500 可见；1 文件已搬、index 0、items 仍 pending；登录也 500 | **断 V4-03** |
| A3 | 写盘抛 `ENOSPC` | 报磁盘满、DB 不坏、不丢源 | 200 failed=8，`move_error/归档移动失败`；源 8 个保留、DB ok | **断 V4-04** |
| A3b | 写库抛 `database or disk is full` | 原因可见、DB 不坏、无半截 | 500 原因清晰；1 文件已搬、index 0、items pending；DB ok | **断 V4-03** |
| A4 | 两 token 并发 apply + 同 token 并发 + 重放 | 有互斥、第二个被拒、token 一次性 | 200/409 `op_locked`；重放/同 token 409；16 行去重 | **通**（观察 V4-05） |

### A1 归档中 kill -9（进程强杀）

**注入方式**：8 个 PDF 走真实 `/api/scan` → `/api/archive`；在 `file_index.upsert` 第 4 次调用前挂起，
`Stop-Process -Force` 杀服务进程（归档进行到一半，4 个已搬、第 4 个已搬但未登记）。
重启同一副本库，观察 `pipeline_items` / `file_index` / 磁盘。

**期望行为**：重启后三方一致；至少能识别“文件已搬、账未落”的孤儿并给出可续跑/可对账路径。

**实际（杀前 → 杀后重启）**：

```text
# 杀前：pipeline_items=8 archiving；file_index=3；磁盘=4 归档 + 4 源文件
# 杀后重启：
pipeline_runs  : status=interrupted, outcome=''（未写 outcome）
pipeline_items : failed=8（其中 3 条实际已归档成功）
file_index     : 3 行（Alpha/Bravo/Charlie）
磁盘           : 4 个已归档（Delta 为孤儿：已搬、无 index）；4 个仍在 _incoming
启动对账日志   : 归档对账完成: {'checked': 3, 'repaired': 0, 'missing': 0, 'orphans': 0}
调度器日志     : 调度器已在 PID=15004 运行，本 worker 跳过
```

证据：`docker/app.py:101-107` 只把 4 个瞬态状态改成 `failed/interrupted`；
另有 `pipeline_store.mark_interrupted()`（`:249-257`，会写 `outcome='interrupted'`）**零调用**，
启动路径用内联 SQL 只改 `status`，所以 `outcome` 留空；
`pilotstd/core/archive_reconcile.py:49-96` 只处理 `file_index→磁盘` 的悬空与“过期作废”孤儿，
**不扫描正常归档目录里“磁盘有、index 无”的文件**；`pilotstd/manager/organize/organizer.py:363-402`
是“先搬文件、后 upsert/standards”，两步非原子。

**结论：断**。三方不一致（items 8 失败 / index 3 / 磁盘 4），Delta 孤儿不被发现，无续跑。
编号 **V4-01**；附带 **V4-02**（重启后调度器锁不接管：`docker/scheduler.py:30-31,226-265`，
心跳 90s 内新进程直接跳过，且无重试）。

### A2 库只读时归档

**注入方式**：先登录，再把副本库置为只读（写语句抛 `attempt to write a readonly database`），
对 8 个已扫描 PDF 调 `/api/archive`；另单独验证真实文件只读时启动行为。

**期望行为**：失败可见；不留下“文件已搬、账未落”的半截登记；可恢复。

**实际**：

```text
archive : HTTP 500 {"detail":"attempt to write a readonly database"}
磁盘    : 1 个已搬（Alpha），7 个仍在 _incoming
file_index / standards : 0 行
pipeline_items : 8 条仍为 pending（归档前 “archiving” 标记写入也失败并被吞）
pipeline_runs  : current_step=scan, status=completed（归档阶段进度未落）
真实文件 +R 启动 : Application startup failed；root cause 日志可见 readonly，但 API 不可用
只读时登录 : HTTP 500（login 内的写失败）
```

证据：`docker/api/_pipeline.py:54-58` 对逐条状态写入异常只 `logger.info`，不阻断也不标记；
`pilotstd/manager/organize/organizer.py:385-396` 在 `safe_move` 成功后才 upsert；
`docker/api/archive.py:162-167` 的进度/archiving 写入失败同样被吞。

**结论：断**。错误对 API 调用者可见（500 + 原因），但半截状态不可见、不可回滚；
`pipeline_items` 仍是 `pending`，后续无法从台账判断“Alpha 已搬走”。
编号 **V4-03**（与 A3b 同一根因，合并）。

### A3 磁盘满时入库（归档搬文件）

**注入方式**：`shutil.copy2` 抛 `OSError(28, "No space left on device")`，8 个文件归档。

**期望行为**：失败报“磁盘满”这一原因；DB 不损坏；不丢源文件。

**实际**：

```text
POST /api/archive -> HTTP 200
{"moved":0,"failed":8,...,"items":[{...,"outcome":"failed","reason_code":"move_error","reason":"归档移动失败"}]}
pipeline_runs : failed；pipeline_items : failed=8
file_index / standards : 0 行
源文件 : 8 个全部保留；.tmp 残留 : 0
DB : PRAGMA integrity_check -> ok
```

证据：`pilotstd/core/file_utils.py:268-275` 捕获 OSError 后只返回 False；
`pilotstd/manager/organize/organizer.py:364-373` 统一记“归档移动失败”；
`pilotstd/task/item_status.py:81-93` 的归档原因枚举**没有 disk_full/no_space**，ENOSPC 只能落到
`other`/`move_error`。

**结论：断**。源文件与 DB 完好（这两点通过），但用户看到的是“移动失败”，
无法区分磁盘满、权限、路径问题；排障只能翻日志。编号 **V4-04**。

### A3b 磁盘满时入库（DB 写入）

**注入方式**：DB 写语句抛 `sqlite3.OperationalError("database or disk is full")`，4 个文件归档。

**期望行为**：原因可见；DB 不损坏；不出现半截。

**实际**：

```text
POST /api/archive -> HTTP 500 {"detail":"database or disk is full"}
磁盘 : 1 个已搬（Alpha），7 个仍在 _incoming
file_index/standards : 0；pipeline_items : 8 pending；pipeline_runs : scan/completed
PRAGMA integrity_check -> ok
```

**结论：断**。原因清晰、DB 完好，但仍是“文件已搬、账未落”，且 `pipeline_items` 停在 pending；
与 A2 合并 **V4-03**。

### A4 两 op 并发 apply（plan_token）

**注入方式**：同一 op（`archive_baseline_backfill`）连续两次 dry-run 得 token1/token2；
两个 Session 同时 POST apply；再对同一 token 并发提交；最后重放已用 token。

**期望行为**：有互斥；第二个被拒；token 一次性。

**实际**：

```text
dry-run#1 counts {planned_updates: 8}; dry-run#2 token differ: True
t0 -> 200（applied_rows=8）
t1 -> 409 {"code":"op_locked","detail":"another apply is running for op: archive_baseline_backfill"}
replay token1 -> 409 {"code":"plan_token_invalid"}
same token 并发: s1 200 / s0 409 plan_token_invalid
file_index 16 行 / distinct 16；MAINTENANCE_OP_APPLY 审计 2 条；APPLY_FAILED 0 条
```

证据：`pilotstd/monitor/maintenance_ops.py:219-247`（一次性 token + 非阻塞 op 锁）、
`:346-419`（先 peek token、再取锁、再 pop token）。

**结论：通**（互斥与一次性成立）。**观察（低）**：两次 409 拒绝**没有**审计/任务历史
（`APPLY_FAILED=0`），并发冲突不可追溯；编号 **V4-05**，不改变 A4 的“通”。

### 注入合计

| 结论 | 条数 |
|---|---:|
| 通 | 1（A4） |
| 断 | 4（A1/A2/A3/A3b） |
| 不适用 | 0 |
| 合计 | 5 |

> A3 与 A3b 是同一“入库写盘 vs 写库”故障面的两个边界；保留两行是为了区分
> “原因不可见”（A3）与“半截不可见”（A3b）。

## 3. B 用户旅程表（13 × 5 = 65 检查点）

> 判定口径：**通**＝入口存在且该步可达、结果可见；**断**＝缺入口/断链/结果或原因不可见/
> 不能回滚；**不适用**＝该步对该任务无对象或无副作用，后附理由。
> 每个“断/通”后的 `E#` 见 §3.1 证据表；断点编号见 §4。
>
> 入口列回答“产品入口在哪”：本批以 Web 为主；Win 桌面端需 GUI 会话，且与 Web 共用
> `manager` 引擎，本批不把它单列为独立检查点；CLI 只有 `scripts/ops`/`main.py --cli` 开发入口，
> 不替代产品入口。表中“没有”即四类入口均无产品级路径。

| 任务 | ① 入口（Web/Win/CLI/没有） | ② 执行（几步走完） | ③ 结果可见 | ④ 原因可见 | ⑤ 可回滚 |
|---|---|---|---|---|---|
| 1 导入一批标准 | **通** Web `/task`（扫描；路径来自 `storage.scan_paths`）E1 | **通** 选路径→`POST /api/scan` 一次返回 8/8 解析 E1 | **通** 返回 total/pdf/dup/skipped + UI 摘要 E1 | **断 V4-07** 未解析文件只进通知，响应/页面无逐条原因 E2 | **不适用**：扫描只读，仅写一条 `pipeline_runs`；无业务对象可回滚 |
| 2 查有没有 | **通** Web `/task` 步骤 2、`/aggregate`、`/query-history` | **通** 2 个号 12.2s 返回 found=2 E3 | **通** stats + 逐条 17 字段 E3 | **通** `not_found`/`unrecognized` 有 `error_message`/`guidance` E4 | **不适用**：查询只读（仅缓存） |
| 3 查有没有新版 | **通** `/aggregate` 名称/编号搜索 + `/task` | **通** 编号搜索返回 20~29 条，含 exact/各版本 E5 | **通** 列表带 status/status_key/sources E5 | **断 V4-08** 只给“现行/废止”，不给“你持有的版本→新版”差异；`replaces` 实测为空 E5 | **不适用**：查询只读 |
| 4 下载一个标准 | **通** `/task` 步骤 3、`/download-queue`、`/download/import` | **通** DB50/T 950-2026 真实下载 6.7s，1 成功 E6 | **通** `saved_path` + 逐条 status E6 | **断 V4-09** 请求 2 条，不可下载的 GB/T 1.1-2020 静默消失（total=1，无 skipped/原因）E6 | **断 V4-09** 已下载文件无删除/撤销入口（仅取消队列任务）E6 |
| 5 看任务进度 | **通** `/task` 管道页、`/download-queue`、`/monitor/tasks`、`/scheduler` | **断 V4-10** `GET /api/tasks` 500（NULL `started_at/finished_at`）；`/tasks/runs` 正常，TaskView 管道页仍可用 E7/E8 | **断 V4-10** 下载队列/任务管理卡 500 无数据；TaskView 管道页可看 run E7/E8 | **断 V4-10** 返回 Pydantic 校验内部错误，非用户可读原因 E7 | **不适用**：查看进度只读；停止任务另属任务管理 |
| 6 处理待确认 | **通** `/pending`（导入清单 + 选站点） | **断 V4-11** 只能重查；无核销/改判/批准按钮；`mark-missing` 仅 API 无 UI E9 | **通** 清单与 requery 结果可见 E9/E10 | **断 V4-11** 页面只显示标准号/状态，不显示 `reason_key`（archive_conflict/file_missing 等）E9 | **不适用**：本任务未发生实际核销，无变更可回滚 |
| 7 归档错了怎么办 | **通** 设置→系统→维护操作卡（replace/rename/backfill/repair 等 op）E12 | **断 V4-06** Web 扫描→归档在 Windows 断链：`full_path=\\?\...` 被 `/api/archive` 判“越界”400；Linux 无此前缀 E11 | **通** 维护 op 有 dry-run 计数/计划项 E12 | **通** dry-run 计划含 old/new/理由 E12 | **断 V4-12** 普通归档无撤销；仅 root-relocation 有 rollback API，Web 无入口 E12/E13 |
| 8 误删怎么恢复 | **断 V4-13** 没有回收站/恢复页；无 `/api/*restore*` 路由 E13 | **断 V4-13** 只能手工从 `_quarantine`/备份拷回；`retire` 原语未实现 E13 | **断 V4-13** 只有 quarantine 统计，无“可恢复项”列表 E13 | **断 V4-13** 删除/去重后不告诉用户可恢复路径 E13 | **断 V4-13** 无恢复/回滚入口 E13 |
| 9 换机器迁移 | **通** `/backup`（创建/列表/下载）E14 | **断 V4-13** 只有备份导出，无导入/恢复；新机器只能手工复制 DB+目录 E13/E14 | **通** 备份列表/大小/时间可见 E14 | **断 V4-13** 无“怎么迁移/缺什么/目标库校验”的说明或预检 E13 | **断 V4-13** 无恢复点/回滚 E13 |
| 10 看系统健康 | **断 V4-14** 无统一健康页；只有 Dashboard 适配器卡、`/monitor/tasks`、`/scheduler`、`/resources` 分散入口 E15 | **通** `/api/health`、`/api/system/health`、`/monitor/db-health`、`/monitor/task-health` 均 200 E15 | **断 V4-14** 无统一汇总；未注入 `APP_VERSION` 时 `/api/health` 的 `version="unknown"`，而 `/api/system/version`=0.274.14 E15 | **通** health checks 给出 disk/scheduler/database 分项与阈值 E15 | **不适用**：健康检查只读 |
| 11 管站点适配器 | **通** 设置→站点（24 个站点）E16 | **通** GET `/settings/sites` + PUT 限额成功；健康检查无 UI 手动触发 E16 | **通** 列表/限额/健康点（last_health_check=null）E16 | **断 V4-15** 无手动触发，观测时 `last_health_check=null`、`/api/adapters/health` 为空；无失败原因 E16 | **断 V4-15** 改错只能再 PUT 一次；无版本对比/恢复按钮；站点 PUT 只有通用 API_WRITE，无域审计 E16 |
| 12 改配置并生效 | **通** `/settings` 各 Tab E17 | **通** PUT `/api/settings` 后回读生效（auto_clean_source False→True→False）E17 | **通** “已保存”提示 + 回读 E17 | **断 V4-16** 不提示哪些键需重启；只返回 `{"ok":true}` E17 | **断 V4-16** 无恢复默认/版本对比/一键回滚；只有 `config.json.bak` 手工回滚 E17 |
| 13 导出/交付 | **断 V4-17** Web 路由表无导出页/按钮 E18 | **断 V4-17** `GET /api/export/standards` 200 但 `{"ok":false,"error":"'StandardManager' object has no attribute 'export_service'"}` E18 | **断 V4-17** 无文件产出；favorites CSV 可用但非标准交付 E18 | **断 V4-17** 返回内部 AttributeError 文案，非用户可解 E18 | **不适用**：导出只读，无副作用 |

### 3.1 证据表（E1–E18）

| E | 命令/输出或文件:行 |
|---|---|
| E1 | `POST /api/scan?path=<library>\\_incoming` → `200 {"total":8,"pdf_count":8,...,"files":[8 条]}`；`docker/api/scan.py:44-53`（响应模型无 failed_files） |
| E2 | `docker/api/scan.py:90-103`：`failed_files` 只进 `notification_mgr.send_event("scan_complete")`；`_failed_files_with_reasons` 未被响应/页面消费 |
| E3 | `POST /api/query`（GB/T 1.1-2020、GB/T 713-2014）→ `200`，12.2s，`stats.found=2`，逐条 17 字段 |
| E4 | 同批 `GB/T 999999-2099` → `result_kind=not_found,error_message=未找到匹配项`；`XYZ-abc` → `unrecognized,guidance=...` |
| E5 | `GET /api/query/aggregate?query=GB/T 700-2006` → 20 条，首条 exact，其后为 GB/T 7000.x keyword；`replaces=""`；`web/src/views/AggregateSearchView.vue` |
| E6 | `POST /api/download`（DB50/T 950-2026 + GB/T 1.1-2020）→ `200 {"stats":{"total":1,"success":1,...},"results":[DB50]}`；GB/T 1.1-2020 无条目；`docker/api/download.py:200-253` |
| E7 | `GET /api/tasks` → `500`：`started_at Input should be a valid string, input None`；`TaskItem.started_at/finished_at` 声明为 `str`；`docker/api/tasks.py:39-40,155-156`（`row.get(..., "")` 对 NULL 返回 None） |
| E8 | `GET /api/tasks/runs` → `200`，1 条 `run_id=v4j4`；`docker/api/tasks.py:190-208` |
| E9 | `GET /api/pending` → 1 条，含 `reason=archive_conflict/reason_key=archive_conflict`；`web/src/views/PendingView.vue:57-60` 只取 `standard_number`；按钮仅“导入/重查”（`:74-83,122-131`）；`docker/api/pending.py:201` 的 mark-missing 无前端调用 |
| E10 | `POST /api/pending/requery`（裸数组 + `?site=std_gov`）→ `200`，1 条 matched |
| E11 | A1 首次 `POST /api/archive` → `400 {"detail":"source_path outside allowed roots: \\\\?\\C:\\Temp\\..."}`；`pilotstd/core/file_utils.py:293-297` 加 `\\?\`；`docker/api/archive.py:87-100` 用 `realpath` 比对；`web/src/utils/taskPipeline.ts:45`、`web/src/views/TaskView.vue:302` 直接回传 `full_path` |
| E12 | `GET /api/maintenance/ops` → 7 个 op（含 `root_consistency`/`root_relocation`/`root_consistency_repair`）；`GET /api/tasks/runs` 可见（E8）；`web/src/components/MaintenanceOpsCard.vue:92-196` 只有 dry-run/apply；`web/src` 无 rollback 调用 |
| E13 | 与恢复相关的路由只有 `/api/system/quarantine-stats` 与 root-relocation rollback 两条；`Test-Path pilotstd/core/retire.py` → False；`docker/api/backup.py:62,98,141` 只有 list/create/download |
| E14 | `POST /api/backup/create` → `200 {"ok":true}`；`GET /api/backup/list` → 3 条备份；`web/src/views/BackupView.vue:7` 只 import list/create |
| E15 | `GET /api/health` → `version:"unknown"`（未注入 `APP_VERSION`）；`GET /api/system/version` → `0.274.14`；`GET /api/system/health` → `200 ok`；`/monitor/db-health`、`/monitor/task-health` → 200；`docker/api/health.py:390`（`APP_VERSION`），`docker/api/system.py:178`（`pilotstd.__version__`） |
| E16 | `GET /api/settings/sites` → 24 条；`PUT /api/settings/sites/api_webstore` → `200 success`；`last_health_check:null`；`docker/api/settings.py:413-464` 无 `write_audit`（仅中间件 API_WRITE） |
| E17 | `PUT /api/settings {"organize":{"auto_clean_source":true}}` → `200`，回读 True，恢复 False；`docker/api/settings.py:305-344`；`pilotstd/core/config/manager.py:76,102-104`（`.bak`） |
| E18 | `GET /api/export/standards` → `{"ok":false,"error":"'StandardManager' object has no attribute 'export_service'"}`；`docker/api/export.py:23`；`pilotstd/manager/export_service.py:7` 存在但未挂到 manager；`web/src/router.ts:8-140` 无导出路由 |

### 3.2 65 格自洽

| 任务 | 通 | 断 | 不适用 | 小计 |
|---|---:|---:|---:|---:|
| 1 导入一批标准 | 3 | 1 | 1 | 5 |
| 2 查有没有 | 4 | 0 | 1 | 5 |
| 3 查有没有新版 | 3 | 1 | 1 | 5 |
| 4 下载一个标准 | 3 | 2 | 0 | 5 |
| 5 看任务进度 | 1 | 3 | 1 | 5 |
| 6 处理待确认 | 2 | 2 | 1 | 5 |
| 7 归档错了怎么办 | 3 | 2 | 0 | 5 |
| 8 误删怎么恢复 | 0 | 5 | 0 | 5 |
| 9 换机器迁移 | 2 | 3 | 0 | 5 |
| 10 看系统健康 | 2 | 2 | 1 | 5 |
| 11 管站点适配器 | 3 | 2 | 0 | 5 |
| 12 改配置并生效 | 3 | 2 | 0 | 5 |
| 13 导出/交付 | 0 | 4 | 1 | 5 |
| **合计** | **29** | **29** | **7** | **65** |

**29 + 29 + 7 = 65**。7 个不适用的理由已逐格写明（只读/无变更对象/无副作用），不是“未查”。

## 4. 断点汇总（V4 编号）

> 规则：每个“断”至少归一个 V4 号；同一根因合并，不按检查点重复开号。
> “并入已有”指该断点不是新问题，并入既有 V2/V3/P2/C 号。

| 编号 | 断点（一句话） | 来源 | 证据 | 新/并入 | 命中检查点 |
|---|---|---|---|---|---|
| **V4-01** | 归档中 kill -9：文件已搬、`file_index` 未落；重启只把 items 全标 failed，孤儿不检测、无续跑 | 注入 A1 | A1；`app.py:101-107`；`archive_reconcile.py:49-96`；`organizer.py:363-402` | **新缺口** | A1；J5 相关 |
| **V4-02** | kill -9 后 90s 内重启，调度器锁被死 PID 占用，新进程跳过且不重试 | 注入 A1 | `scheduler.py:30-31,226-265`；“调度器已在 PID=15004 运行，本 worker 跳过” | **新缺口** | A1 |
| **V4-03** | 库只读/写满时归档：文件已搬、DB 未落；`pipeline_items` 仍 pending；无补偿/回滚 | 注入 A2/A3b | A2/A3b；`_pipeline.py:54-58`；`organizer.py:385-396` | **新缺口** | A2/A3b |
| **V4-04** | 磁盘满报“归档移动失败”（`move_error`），不区分 disk_full/no_space；排障需翻日志 | 注入 A3 | A3；`item_status.py:81-93`；`organizer.py:364-373` | **新缺口** | A3 |
| **V4-05** | 并发 apply 被 409 拒绝时无审计/任务历史（成功 2 条、失败 0 条） | 注入 A4 | A4；`maintenance_ops.py:346-361` | **新缺口（低）** | A4 观察 |
| **V4-06** | Windows 扫描返回 `\\?\...`，Web 原样回传 `/api/archive` 被判越界 400，扫描→归档断链 | 旅程 J7 | E11；`file_utils.py:293-297`；`archive.py:87-100`；`taskPipeline.ts:45` | **新缺口（平台）** | J7-②（J1 链路同源） |
| **V4-07** | 扫描未解析文件的原因只在通知里，`/api/scan` 响应与页面无逐条原因 | 旅程 J1 | E2；`scan.py:44-53,90-103` | **新缺口** | J1-④ |
| **V4-08** | “查有没有新版”只给状态，不给“持有版本→新版”的差异/替代关系；`replaces` 实测为空 | 旅程 J3 | E5；`query/models.py`、`AggregateSearchView.vue` | **新缺口** | J3-④ |
| **V4-09** | 下载请求中的不可下载项静默消失（total=1/2，无 skipped/原因）；下载件无删除/撤销 | 旅程 J4 | E6；`download.py:200-253` | **新缺口** | J4-④/J4-⑤ |
| **V4-10** | `GET /api/tasks` 在任务时间戳为 NULL 时 500（Pydantic `str` 拒绝 None），任务列表/下载队列不可用 | 旅程 J5 | E7；`tasks.py:39-40,155-156`；复现：插 1 条 NULL 时间戳任务即 500 | **新缺口（P0 级）** | J5-②/③/④ |
| **V4-11** | 待确认只能重查；无核销/改判/批准入口；页面不展示 `reason_key` | 旅程 J6 | E9；`PendingView.vue:57-60,74-131`；`pending.py:201` | **新缺口** | J6-②/④ |
| **V4-12** | 普通归档无撤销；只有 root-relocation rollback API，Web 无入口 | 旅程 J7 | E12/E13；`MaintenanceOpsCard.vue`；路由表 | **新缺口** | J7-⑤ |
| **V4-13** | 误删/隔离区/备份恢复无入口：无 recycle/restore 路由，`retire` 未实现，备份只能导出不能恢复 | 旅程 J8/J9 | E13/E14；`backup.py:62,98,141`；`Test-Path retire.py=False` | **并入已有** P2-24、V2-11 | J8-①~⑤；J9-②/④/⑤ |
| **V4-14** | 健康入口分裂；未注入 `APP_VERSION` 时 `/api/health` 的 `version=unknown`，与 `/api/system/version=0.274.14` 口径不一致 | 旅程 J10 | E15；`health.py:390`；`system.py:178` | **新缺口** | J10-①/③ |
| **V4-15** | 适配器健康无 UI 手动触发，观测时 `last_health_check=null`/`/api/adapters/health` 为空；站点保存无域审计、无恢复/对比 | 旅程 J11 | E16；`settings.py:413-464`；`GET /api/adapters/health` 空 | **新缺口** | J11-④/⑤ |
| **V4-16** | 配置保存只返回 `ok`，不提示哪些键需重启；无恢复默认/版本对比/一键回滚 | 旅程 J12 | E17；`settings.py:305-344`；`manager.py:76,102-104` | **并入已有** V2-15、V2-16 | J12-④/⑤ |
| **V4-17** | 标准导出 API 恒失败（`mgr.export_service` 未接线）+ Web 无导出入口；favorites CSV 是唯一可用导出 | 旅程 J13 | E18；`export.py:23`；`export_service.py:7`；`router.ts:8-140` | **并入已有 C24**（历史导出项；非 V2/V3） | J13-①~④ |

**台账状态复核（只挂证据，不擅改状态）**：V2-15 台账写“仅站点配置 audit=True”，
但本次 `PUT /api/settings/sites/api_webstore` 只产生 `API_WRITE`（`settings.py:413-464` 无
`write_audit`，`cfg.save()` 默认 `audit=False`），未见 `SETTINGS_WRITE`。V2-15 应按“部分”
复核；本文不直接改状态，挂 V4-15/V4-16 同批处理。

## 5. 合并后的真缺口总表

### 5.1 0.274.16 批次（按“坏没坏”重排，2026-12-12 用户裁定）

| 顺位 | 编号 | 事项 | 为什么先做 |
|---:|---|---|---|
| 1 | **V4-01 + V4-03** | 崩溃补偿与续跑（kill -9 / 库只读/写满后的三方一致性） | 数据一致性最重；已出现“文件已搬、账未落” |
| 2 | **V4-10** | `/api/tasks` NULL 时间戳 500 | 改动最小、用户最疼；任务列表/下载队列直接不可用 |
| 3 | **V4-06** | Windows 扫描 `\\?\` → 归档 400 | 平台性断链，Web 一键链路走不通 |
| 4 | **V4-17** | 标准导出恒失败（`export_service` 未接线） | 无交付出口；并入 C24 |
| 5 | **P2-26 / V2-19** | 附件落盘失败进 `fetch_failures` | 失败不可计数，证据链断裂 |
| — | **0.274.17** | P2-24 备份恢复、P2-25 retention、V2-20、retire 原语 + 三条 AST 门禁 | 用户裁定后移；不删除、不降级 |

> 未列入 5.1 的 P2（V2-02/03/07/08/09/12/13/16/17/18 等）不删除、不降级，
> 按 0.274.16 剩余容量顺延；P2-24/P2-25 与 retire/门禁明确移 0.274.17。

### 5.2 全量真缺口总表

> “来源”只取结构/注入/旅程；“建议排期”只排序，不代替决策，不写“后续观察”。
> 既有台账的状态沿用 `ISSUE_LEDGER.md` §十/§十一；本文不改其状态，只并号。

| 编号 | 来源 | 影响（一句话） | 建议排期 |
|---|---|---|---|
| V4-01 | 注入 | 归档强杀后 items/index/磁盘三方不一致，孤儿不检测、无续跑 | **0.274.16（P0，第 1）** |
| V4-03 | 注入 | 库只读/写满时文件已搬、账未落，items 仍 pending | **0.274.16（P0，第 1）** |
| V4-10 | 旅程 | 任务时间戳 NULL 时任务列表 500，下载队列/任务进度不可用 | **0.274.16（P0，第 2）** |
| V4-06 | 旅程 | Windows 扫描→归档 400，Web 一键链路断 | **0.274.16（P0，第 3）** |
| V4-17 | 旅程 | 标准导出恒失败（`export_service` 未接线），无交付出口 | **0.274.16（P0，第 4）** |
| V4-02 | 注入 | kill -9 后调度器 90s 不接管，备份/健康/对账停摆 | 0.274.17（P1） |
| V4-07 | 旅程 | 扫描未解析原因不可见，导入“少了文件”无法解释 | 0.274.17（P1） |
| V4-09 | 旅程 | 不可下载项静默消失；下载件无删除/撤销 | 0.274.17（P1） |
| V4-11 | 旅程 | 待确认只能重查，不能核销/改判；原因不展示 | 0.274.17（P1） |
| V4-12 | 旅程 | 普通归档无撤销；只有 root-relocation rollback API | 0.274.17（P1） |
| V4-14 | 旅程 | 健康入口分裂、version 口径不一致 | 0.274.17（P1） |
| V4-15 | 旅程 | 适配器健康无 UI 触发/无失败原因；站点保存无域审计 | 0.274.17（P1） |
| V4-13 | 旅程 | 误删/隔离区/备份恢复无入口，迁移只能手工 | 0.274.17 P2-24 同批（P1） |
| V4-16 | 旅程 | 配置保存不提示重启、无回滚/对比 | 0.274.17（P2） |
| V4-04 | 注入 | 磁盘满报“移动失败”，不区分原因 | 0.274.17（P2） |
| V4-08 | 旅程 | 新版判定无差异/替代关系 | 0.275（P2） |
| V4-05 | 注入 | 并发 apply 被拒不落审计 | 0.275（P3） |
| V2-01 | 结构 | 公告创建三次独立写，无事务（已实现待合并） | 随 PR #200 |
| V2-02 | 结构 | 公告创建无撤销 | 0.274.16 剩余容量（P2） |
| V2-03 | 结构 | 公告重解析无审计 | 0.274.16 剩余容量（P2） |
| V2-04 | 结构 | 公告 stale 清理无审计/回滚 | 0.274.17 P2-25 同批 |
| V2-05 | 结构 | 缓存清理审计已补，跨表对账不适用（部分） | 已部分修复 |
| V2-07 | 结构 | 下载 `saved_path` 写前不校验存在性/哈希 | 0.274.16 剩余容量（P2） |
| V2-08 | 结构 | 下载失败/取消无补偿写回 | 0.274.16 剩余容量（P2） |
| V2-09 | 结构 | `clear_finished` 后 `download_attempts` 孤儿 | 0.274.16 剩余容量（P2） |
| V2-11 | 结构 | 去重删除无隔离/审计（已实现待合并） | 随 PR #200 |
| V2-12 | 结构 | 收藏无通用回滚，删除硬删 | 0.274.17（P2） |
| V2-13 | 结构 | 任务创建无审计，更新/删除无回滚 | 0.274.17（P2） |
| V2-14 | 结构 | `cleanup_missing_registrations` 硬删无审计/回滚（已实现待合并） | 随 PR #200 |
| V2-15 | 结构 | 配置保存默认不审计；站点保存仅 API_WRITE | 0.274.17 V4-16 同批 |
| V2-16 | 结构 | 配置迁移无独立审计/回滚 | 0.274.17 V4-16 同批 |
| V2-17 | 结构 | 会话在内存；登录失败清理缺审计（部分） | 0.275（P2） |
| V2-18 | 结构 | 通知日志清理无审计/回滚（已实现待合并） | 随 PR #200 |
| V2-19 | 结构 | 附件落盘失败不进 `fetch_failures` | **0.274.16（第 5，P2-26）** |
| V2-20 | 结构 | stale 清理不同步 retire 附件 | 0.274.17 P2-25 |
| V2-21 | 结构 | 配置迁移审计缺失 | 0.274.17 |
| P2-22 | 结构 | replace 根行/standards 未同步（生产 repair 待执行） | 0.274.16 数据窗口 |
| P2-23 | 结构 | 按磁盘重算 hash 路径缺失（生产 3 条） | 0.274.16 数据窗口 |
| P2-24（V3-F09） | 结构 | 备份无生产恢复入口 | **0.274.17**（与 V4-13 同批） |
| P2-25（V3-T0901/T1001/F02/F04/F06） | 结构 | retention 缺失（隔离区/附件/指标/批次/stale） | **0.274.17** |
| P2-26（V3-F05） | 结构 | 附件失败不可计数 | **0.274.16（第 5）** |

**归并说明**：

- V4-13 并入 **P2-24**（备份恢复）与 **V2-11**（去重隔离）——J8/J9 的 8 个断点不再另开结构号；
- V4-16 并入 **V2-15/V2-16**（配置审计/迁移）——J12 的 2 个断点不另开；
- V4-17 并入 **C24**（`/api/export/standards` 恒失败）——本次是同一路由的**未完成修复/回归**；
- V3-T1301/T1601 仍按台账并入 V2-09，不因本次重开。

## 6. 判据自检与停止条件

**四个数**：注入 5 = 1 通 + 4 断 + 0 不适用；旅程 65 = 29 通 + 29 断 + 7 不适用。
**无“未查”**：每个检查点均有结论；7 个不适用均给了“只读/无变更对象/无副作用”理由。
**断点编号**：29 个旅程断点全部映射到 V4-06~V4-17（V4-13/16/17 为并入号）；5 条注入均有
V4 号（A4 的观察为 V4-05）。
**未触发的停止条件**：

- 注入均能在副本构造（A3 用等价 ENOSPC，未造真实小分区；已明示局限，未把“等价注入”写成“真实分区”）；
- 旅程未使用生产数据/生产凭证；query/download 走公网站点，下载样本 1 个、查询 2 批；
- 未发现“必须立即修复才能继续暴露”的阻断项；发现的问题均在暴露范围，修复另批。

## 7. 局限（不影响上述结论）

1. 只在 Windows + 本机副本走查；Linux/Docker 的 `\\?\` 行为不同（E11 是平台性断点，Docker 不复现）。
2. 只读库采用运行期同语义错误注入；真实文件 `+R` 只验证到“启动失败”，未在运行中改真实 ACL。
3. 磁盘满为写盘/写库边界注入，不是真实小分区；`PRAGMA integrity_check` 已证明 DB 未损坏。
4. 下载只抽 1 个真实样本（DB50/T 950-2026，cqis），查询抽 2 批（5 个号）；外站限流/结果差异未扩大样本。
5. A1 的 file_index 3 行对应 3 个已登记文件；第 4 个 Delta 是“已搬未登记”的孤儿，未在第 5 个文件上重复验证。

## 8. 交付自审

**假设 vs 实测（差异表）**：

| # | 动手前的假设 | 实测 | 差异 |
|---|---|---|---|
| 1 | “先搬文件、后写 index”在强杀时最多丢一条，启动对账能补 | 3 条已成功却被标 failed；Delta 孤儿不被对账发现 | 假设过乐观；跨资源无原子性，对账只覆盖“过期作废” |
| 2 | 库只读时归档会整体失败、不搬文件 | 已搬 1 个、DB 0 行、items 仍 pending | 失败不是原子的，半截不可见 |
| 3 | 磁盘满会报“磁盘满” | 报“归档移动失败/ move_error” | 原因分类无 ENOSPC |
| 4 | 两 token 并发会互斥 | 是；第二个 409 `op_locked` | 与假设一致；但拒绝不落审计 |
| 5 | Web 扫描→归档在 Windows 可走通 | `\\?\` 前缀被 400 拒绝 | 平台性断链 |

**改动文件清单**：

- 新增 `docs/audits/2026-12-12-fault-injection-and-user-journeys.md`（本文）；
- 追加 `docs/governance/ISSUE_LEDGER.md` §十二（V4-01~V4-17、批次重排、P2-12 轮换范围）；
- 更新 `docs/plans/2026-12-13-027416-retire-and-gates.md` §5（0.274.16/0.274.17 顺序）；
- 业务代码区 `git status --short -- pilotstd docker web` 为空；未 push、未发版、未写生产。

**验证**：注入 5 条均有结论；旅程 13×5 表结构 13 行 × 6 列、29+29+7=65；
V4-01~V4-17 全部在 §4 定义并在台账登记；0.274.16 顺序见 §5.1（5 项），
P2-24/P2-25 与 retire/门禁已标 0.274.17；`/api/export/standards`、`/api/tasks`、
`/api/health` 三处关键输出已在 E7/E15/E18 留证。

**自审**：未使用生产凭证；请求只用副本环境测试账号与测试静态令牌，`.env` 的值未进入本交付物；
副本库/临时目录均在 `C:\Temp\v4audit`；未改业务代码；未运行发版/门禁；
未把“等价错误注入”写成“真实分区/真实只读 ACL”。

## 9. 凭证核查与 P2-12 轮换安排（2026-12-12 核查 / 2026-12-13 收窄）

**核查方法**：读取 `.env` 中的敏感键值到内存（不打印、不落盘），扫描仓库 `docs/`、`logs/`、
`ci.tmp/`、`config/`、`data/`、`.github/`、`scripts/`、临时服务日志 `C:\Temp\v4audit`、
DSH 会话/存储/日志（含 zstd 解压后的 JSONL 帧）与 PowerShell 历史；只输出命中文件路径与键名。

| 位置 | 结果 |
|---|---|
| 仓库 `docs/`、`logs/`、`ci.tmp/`、服务日志 `C:\Temp\v4audit` | **0 命中** |
| PowerShell 命令历史 | **0 命中** |
| `config/docker_creds.json` | **2 个值命中（token/password），与 `.env` 同值**；既有设计、gitignored、2026-08-22 创建；**不计本轮问题**，轮换两值时同步副本 |
| DSH 会话日志（`D:\DS Harness\.dsh\sessions\...session.v4.jsonl.zstd`） | **5 个会话文件 / 8 个键-文件命中**，含当前会话；工具输出副产物；**用户裁定接受本地风险，不手改、不整批删历史** |
| 云/Docker 独立凭证 | **未发现**：本地 `data/config.json` 的 OCR 云密钥为空；`docker.password` 与 `PILOTSTD_PASSWORD` 相同，`web_api.api_token` 与 `PILOTSTD_API_TOKEN` 相同 |
| 本交付物（本文 + `ISSUE_LEDGER.md`） | **0 命中** |

**结论**：本轮 `.env` 输出没有进入仓库日志、应用日志或交付物；它进入了 DSH 会话日志，
按用户 2026-12-13 裁定接受本地风险，不手改、不整批删历史。`config/docker_creds.json`
是既有设计，不单列问题。**轮换范围收窄为两个值：`PILOTSTD_API_TOKEN` 与 `PILOTSTD_PASSWORD`**；
Docker 登录口令/API token 与这两项同值，不另开轮换项。

**P2-12 轮换安排（待执行，不写成已完成）**：

1. **时机与执行人**：P0 收口后、P1 合并前，同一个重启窗口完成；不挤占明早 P0。
   由凭据持有人执行；本轮无生产写权限，不代为轮换。
2. `PILOTSTD_API_TOKEN`：用 `POST /api/settings/token/refresh` 或设置新 env 后重启；
   更新 `.env`、`config/docker_creds.json`（同值副本）、所有调用方；验证旧 token 401/403、新 token 可读。
3. `PILOTSTD_PASSWORD`：通过 `/api/users/password`（或超级用户重置）改密；更新 `.env` 与
   `config/docker_creds.json` 的同值副本；验证登录成功、旧密码失败。
4. **云/Docker 独立凭证：先核实、不盲轮换**。本地核查结果：OCR 云密钥为空，`docker.password`
   与 `PILOTSTD_PASSWORD` 同值（会话日志命中，随第 3 步失效）、`web_api.api_token` 与
   `PILOTSTD_API_TOKEN` 同值（会话日志命中，随第 2 步失效），**没有独立凭证需要轮换**。
   若生产环境另有云端凭证，仅在证明其曾进入工具输出时才轮换；没进过工具输出就不动，
   避免为安全动作制造新的停机风险。
5. `config/docker_creds.json`：按既有设计保留，不删除；轮换两值时同步更新其同值副本，
   保持 gitignored、不提交。
6. DSH 会话日志：**不手改、不整批删历史**；接受本地风险。轮换完成后旧值失效，
   留存降为历史字符串。
7. 复扫：用本轮同一脚本（`C:\Temp\v4audit\scan_secrets.py` + `scan_sessions2.js`）复扫，
   目标为新值 0 命中、旧值仅存在于已接受的历史会话且已失效。
