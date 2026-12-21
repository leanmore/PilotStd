# 任务包分析：法规合规扩展 P1-B（同步运行台账、续抓、增量与真实入口）

> 2026-12-21 12:04（Asia/Shanghai）｜ 状态：**已审通过（用户 2026-12-21 六项已决）；按 B0→B1→…→B7 串行实施**
> 依据：方案 v5.1；`AGENTS.md`；P1-A 已收提交 `01338f4e`（分支 `feat/legal-compliance-p1`，worktree `D:\PilotStd-wt\legal-compliance-p1`）
> 基线：`origin/main@04105a65`（本地 `origin/main` 仍为该 commit；网络 `ls-remote` 本次 fails，以用户确认“main 仍 04105a65”和本地 ref 为准；开工前再取最新）
> P1-A 的 `CURRENT_SCHEMA_VERSION=95` 是分支基线临时分配值；合并前仍须 rebase 最新 main 后重分。

## 0. 范围一句话

P1-B 把 P1-A 的“逐条可采”变成“可中断、可续跑、可按发布日期定时增量、能从真实用户入口驱动”的法规采集批次：新增同步台账/任务台账（`legal_sync_run` / `legal_ingest_job`）、flk 全量分页枚举与去重入队、断点续抓、按 `gbrq` 窗口的定时增量、CLI 入口与 Docker 调度接线。**本批只做 flk 核心，不写代码，先审方案。**

## 1. 现状（P1-A 已实测，可直接复用）

- `pilotstd/legal/flk_client.py::FlkClient`：列表/详情/签名链接/官方文件下载，`qps` 节流门、响应留痕事件、瞬态/协议错分类；`list_page` 已接受 `filters`（可传 `gbrq`/`sxx` 等）但当前 `FlkCollector.list_page` **没有把 filters 传下去**（P1-B 小改）。
- `pilotstd/legal/collector.py::FlkCollector`：`list_page`、`collect_document`（详情→下载→解析→落库）、`collect_rows`；`build_flk_collector` 绑定 `legal_source_snapshot` 留痕和日配额（每响应计数，达 cap 抛 `DailyCapReached`）。
- `pilotstd/legal/repository.py`：文档/版本/条款/有效性/快照的幂等写；`update_document_content` 以 COALESCE 保留旧哈希。
- `legal_document.content_status`：`pending/parsed/unparsed/failed`；`DocumentSyncResult.status`：`ok/unchanged/content_failed/empty_content/failed`。
- 已有 `pilotstd/core/task_single_flight.py`（进程级单飞锁，**不跨进程**）；`docker/scheduler.py` + `docker/app.py::_start_all_schedulers` 既有 APScheduler 注册模式；`pilotstd/cli/commands/__init__.py` 既有 argparse 子命令注册和 `CLI` 静态转发。
- P1-A 真实 HTTP：1 篇《安全生产法》4 次请求/4.72s、119 条条款；**不代表全量抓取可持续**（见 §8 挂账）。

## 2. 是否改 schema：**是**（新增迁移，不改旧表）

P1-B 必须持久化运行与逐条任务状态；不把状态塞进 `adapter_state`（标准适配器域）或 `task_queue`（下载任务域），避免跨域污染。新增迁移文件 `pilotstd/core/db/_migrate_legal_sync.py`（文件名不带版本号），在**整合时**按最新 `CURRENT_SCHEMA_VERSION`/`MIGRATIONS` 的下一个可用号注册；在 P1-A 提交 `01338f4e` 的分支基线（95）上暂按 **96** 准备，绝不写进测试断言；只 `CREATE TABLE/INDEX IF NOT EXISTS`，不改 `legal_*` 既有五表，不改 v1..旧版本迁移（P-106）。

### 2.1 `legal_sync_run`（运行级台账）

| 列 | 用途 |
|---|---|
| `id INTEGER PRIMARY KEY AUTOINCREMENT` | run id |
| `source_site TEXT NOT NULL` | 来源（本期 `flk`；P2 的其他来源可复用） |
| `mode TEXT NOT NULL` | `full` / `incremental` / `reconcile`（reconcile 见 B6） |
| `status TEXT NOT NULL` | `listing` / `ingesting` / `paused` / `completed` / `completed_with_failures` / `failed` |
| `started_at TEXT NOT NULL` | 开始时间（本地 ISO） |
| `updated_at TEXT NOT NULL` | 最近状态/进度更新时间 |
| `finished_at TEXT NOT NULL DEFAULT ''` | 终态时间（paused 空） |
| `window_start TEXT NOT NULL DEFAULT ''` | 增量起始日期 `YYYY-MM-DD`（full/reconcile 空） |
| `window_end TEXT NOT NULL DEFAULT ''` | 增量结束日期 |
| `total_at_start INTEGER NOT NULL DEFAULT 0` | 列表首响应的当次 `total` 快照（对账基准，不追动态变化） |
| `page_size INTEGER NOT NULL DEFAULT 50` | 当次列表页大小 |
| `next_page INTEGER NOT NULL DEFAULT 1` | 列表下一页游标（续抓用） |
| `list_complete INTEGER NOT NULL DEFAULT 0` | 列表是否枚举完 |
| `notes_json TEXT NOT NULL DEFAULT '{}'` | 运行中 total 变化、无效行、恢复 running 等可审计备注 |
| `last_error TEXT NOT NULL DEFAULT ''` | 最近错误（列表对账失败/不可恢复等） |

索引：`idx_legal_sync_run_source_status ON legal_sync_run(source_site, status)`。

### 2.2 `legal_ingest_job`（逐文档任务台账）

| 列 | 用途 |
|---|---|
| `id INTEGER PRIMARY KEY AUTOINCREMENT` | job id |
| `run_id INTEGER NOT NULL REFERENCES legal_sync_run(id) ON DELETE CASCADE` | 所属 run |
| `source_site TEXT NOT NULL` | 来源 |
| `source_doc_id TEXT NOT NULL` | 文档 bbbs（入队去重身份） |
| `row_json TEXT NOT NULL` | 入队时的原始列表行快照（续抓时重建 `collect_document` 入参；不重新列表） |
| `status TEXT NOT NULL DEFAULT 'pending'` | `pending` / `running` / `done` / `failed` |
| `attempts INTEGER NOT NULL DEFAULT 0` | 已开始执行次数（重试审计，不自动无限重试） |
| `last_error TEXT NOT NULL DEFAULT ''` | 最近失败/暂停原因（截断） |
| `created_at TEXT NOT NULL` / `updated_at TEXT NOT NULL` | 时间 |
| `UNIQUE(run_id, source_doc_id)` | 同 run 入队幂等（翻页重放/重复行不重复任务） |

索引：`idx_legal_ingest_job_run_status ON legal_ingest_job(run_id, status)`。
不存原文/密钥；`row_json` 仅公开列表元数据，正文只进 `legal_clause` 及其哈希。

### 2.3 不新增的字段/表

- 不新增第 3 张 `legal_sync_state`（增量水位用 `legal_sync_run` 的 `window_end` + 配置口径推导，见 §3.4；若实现中发现必须独立 per-source 水位再另案，不在本批偷偷加）。
- 不改 `legal_source_snapshot`、`legal_document` 列；`legal_document.content_status` 已够用。

## 3. 流程与状态机（P1-B 要写成可测试的行为）

### 3.1 全量 run（`mode=full`）

1. `run_full_sync(source_site='flk', page_size, ...)`：先检查同来源是否存在未完成 run（`listing/ingesting/paused`）；存在则拒绝新建并提示用 `--resume <id>`（见 §3.6 并发边界）。
2. 插入 `legal_sync_run(status='listing', mode='full', started_at, page_size)`；`total_at_start` 初始 0（首响应后写）。
3. **列表枚举**：`next_page` 从 1 开始，调用 `collector.list_page(page_num=N, page_size, filters=None)`（P1-B 需把 `filters` 透传加进 `FlkCollector.list_page`）；第一次响应写 `total_at_start`；期望页数 `ceil(total_at_start/page_size)`；逐页：
   - 对每行 `bbbs` 用 `INSERT OR IGNORE` 写 `legal_ingest_job(row_json=原始行)`；空/无效 bbbs 写 `notes_json.invalid_rows`，不让其静默占号；
   - 先入 jobs，再推进 `next_page=N+1`（每页级幂等：崩溃重放最多重做该页，唯一键不重复）；
   - 达到期望页数后 `list_complete=1`；若提前得到空页/短页导致去重 jobs 数 < `total_at_start`，run=`failed` 并记 `last_error`/notes，**不把不全说成抓满**；
   - 运行中官方 `total` 变化只写 notes（可追加 `total_after`），不追着它跑；变化/新增交给下一轮增量或全量对账。
4. 列表完成后 `status='ingesting'`，逐批取 `pending` jobs 串行执行（见 §3.3），直到没有 pending 或日配额停。
5. 终态：所有 job 均 `done` → `completed`；有 `failed` → `completed_with_failures`（不掩盖）；列表失败 → `failed`；`DailyCapReached` → `paused`。
6. 计数器不另存冗余列：读取时 `COUNT(*)` job 状态汇总（`list_seen`、`done`、`failed`、`pending`），避免双写漂移；`list_complete`/`total_at_start` 为对账骨架。

### 3.2 全量分页具体边界

- `total_at_start` 为 2026-12-19 实测 dynamic 值（例如 31869，数字不写死）；按页数停而不是硬编码 638 页。实测 `pageNum=600` 可用，但全量枚举 638 页本身约 638 次 HTTP（1 QPS 约 10.6 分钟，不含详情）。
- `page_size` 默认 50（配置可改但受 API 实际接受范围约束；实现时以现网测试为准，不当常量）。
- 跨页重复 bbbs：入队唯一约束 + `INSERT OR IGNORE` 去重；`invalid_rows`/重复不计入有效 `list_seen`，完整性判定用 `COUNT(DISTINCT source_doc_id)` jobs 与 `total_at_start` 对账（重复行本身是异常信号，记 notes；若重复导致 distinct < total 且无其他解释则 failed）。
- 网络错误沿 P1-A `FlkClient` 的瞬态/重试语义：`collector.list_page` 内部有界重试后仍失败 → run=`paused`（下一页游标未推进，可 resume）或 `failed`？**约定：列表网络/瞬态错误为可重试 → `paused`，保留 `next_page`；协议/字段错/对账失败 → `failed`**。避免不明确重试状态。
- 列表枚举阶段也消耗日配额（每个响应经 snapshot 计数）；配额在列表中途耗尽时同样是 `paused`，`list_complete=0`，下次从 `next_page` 续。

### 3.3 Job 执行、失败与断点续抓

- 每轮选 `pending` job（`ORDER BY id`，本期单线程串行）：`UPDATE job SET status='running', attempts=attempts+1, updated_at=now`；加载 `row_json`，调 `FlkCollector.collect_document(row)`。
- 结果映射：`DocumentSyncResult.status in ('ok','unchanged')` → job=`done`；`content_failed`/`empty_content`/`failed` 或抛出 `FlkError`/`ValueError`/`OSError`（除 `DailyCapReached`）→ job=`failed`，`last_error` 写类型+消息（不回滚已写元数据/快照；P1-A 已保留原始哈希与状态）；`DailyCapReached` → job 回 `pending`（本次不算失败；若已部分写则幂等重试），run=`paused` 并退出；run 再次可续。
- **恢复**：`--resume <run_id>` / 调度续跑时，先把该 run 的 stale `running` jobs 重置为 `pending` 并记 `notes_json.recovered_running += n`，再按 `list_complete` 决定从列表继续（`/listing`）还是直接进 `ingesting`。`done` jobs 永不重做；`failed` jobs 不自动重试，除非显式 `--retry-failed`。**`--retry-failed` 语义固定**：只把本 run 的 `status='failed'` jobs 复位为 `pending`；`attempts` **不减少、不清零**（后续开始执行时继续 +1），`last_error` **立即置为空串**，并在 `notes_json.retried_failed` 记录本次重试 job 数；旧错误文本不保留在 job 行。
- **崩溃/中断**：进程被 kill 后可能留下 `status=running` 的 job 与 `listing/ingesting` run；`Database` 的每 SQL 自动提交保证台账持久；恢复逻辑只重放一个 job/一页的最坏代价，不重复已 `done` 的正文；写 `legal_clause` 的 `content_hash` 未变时不重写。
- **顺序**：不并发多 job，无多线程写 SQLite；`single_flight` 进程级锁防同进程重入；run 级活跃检查防误开新 run。

### 3.4 按发布日期定时增量（`mode=incremental`）

- 只改 `FlkClient/FlkCollector` 的列表调用参数，不新增抓取协议：`filters={"gbrq": ["YYYY-MM-DD", "YYYY-MM-DD"]}` 传给 `list_page`（P1-A 客户端 `filters` 已存在，只差 collector 透传）；`searchContent=""`、`searchType=1`，日期闭区间。
- **窗口口径**（写入 run 的 `window_start`/`window_end`，并作为调度幂等依据）：
  - 无历史成功增量时：`window_end = 今天（本地日期）`，`window_start = 今天 - lookback_days`（配置默认暂拟 30 天，可按实测改；不写死常量）。
  - 有历史成功增量（**只认 `status='completed'`** 且 `window_end` 非空）时：`window_start = 上次 window_end - overlap_days + 1`（`overlap_days=30`，捕获迟发/修正/状态变化），`window_end = 今天`；若算得 `window_start > window_end` 则钳到 window_end（单日）。
  - 不因“整页 bbbs 已知”提前停；按**窗口首响应 total** 的快照枚举到 `ceil(total_at_start/page_size)`，否则日期排序窗口中的新条目/已知混排会漏。窗口内每行同样写 job/row_json；已存在文档由 P1-A 幂等 upsert 更新 `sxx`/元数据，正文哈希未变不重写。
  - `gbrq` 为 null 的行不在日期窗口：不丢弃不误判；**必须靠 B6 的周期全量 bbbs 对账（无日期过滤）兜底**；本批如实登记此边界，不能把日期增量说成必然抓全。
- 增量水位只取最近一个 `completed` 的 incremental run 的 `window_end`；`completed_with_failures`、`paused`、`failed` 均不推进水位；失败项仍保留失败清单，由显式 retry 或后续窗口覆盖；若找不到 completed 才用 lookback。
- 定时调度：新增 `run_scheduled_incremental()`（纯逻辑，不直接依赖 docker）：检查 `legal.collector.enabled` 与 `legal.incremental.enabled`；进程级单飞锁；若同来源存在 `paused` 未完成 run 则优先续跑（跨天配额停），否则新建 incremental run；不自动启动全量（全量由 CLI 显式触发，避免部署/启动时无提示打 3.2 万次请求——如要改默认行为单独请审）。
- Docker 接线：`docker/app.py::_start_all_schedulers` 注册 job 函数（`register_job_func("legal_flk_incremental", ...)`，函数内懒导入 `pilotstd.legal`，不拖启动依赖）；`docker/scheduler.py::start_scheduler` 在 `cfg.get("legal.incremental.enabled", False)` 时用 `_add_cron_job("legal_flk_incremental", cfg.get("legal.incremental.cron", ...))` 挂载。沿用现有 APScheduler 捕获/任务历史；只加新 job，不改既有 job 触发时间。

### 3.5 CLI / 真实用户入口（最小可用）

新增 `pilotstd/cli/commands/legal.py`（沿用 `_shared`/argparse/`main()` 风格），在 `pilotstd/cli/commands/__init__.py` 的 `_add_*_subparsers` 某组中注册 `legal` 子解析器（建议独立 `_add_legal_subparsers` 并在 `build_parser()` 调用），同时加入 `__all__` 与旧 `CLI` 静态转发。子命令提案：

- `python -m pilotstd.cli.commands legal sync --source flk --mode full [--max-jobs N]`
- `python -m pilotstd.cli.commands legal sync --resume RUN_ID [--retry-failed] [--max-jobs N]`
- `python -m pilotstd.cli.commands legal sync --source flk --mode incremental [--window-start YYYY-MM-DD --window-end YYYY-MM-DD] [--max-jobs N]`
- `python -m pilotstd.cli.commands legal runs [--source flk] [--limit N] [--format json|text]`

约定：
- `--max-jobs N` 仅用于有界运行/冒烟/配额控制：处理 N 个 job 后暂停并保留 pending，后续 `--resume` 继续；缺省由日配额自然停。可按需省略 `--max-jobs`（reviewer 可删）。
- `--mode incremental` 默认窗口按 §3.4；`--window-start/--window-end` 只给人工回填/有界验证用（校验日期、start≤end、不能越过今天），并在 run.filters/notes 留痕；默认调用不接受非法日期。
- 输出：run id、mode、status、total_at_start、counts（done/pending/failed）、是否有未完成原因；`--format json` 给脚本/测试用。
- 退出码：0=`completed`；2=`paused`/仍有 pending（可 resume）；1=`failed`/`completed_with_failures`/参数错误；`runs` 查询 0。**`legal` 子命令的 argparse 解析错误必须显式返回 1（覆盖 argparse 默认 exit 2，避免与 paused=2 冲突）**；其他既有命令的解析错误行为不改。`main()` 派发沿用现有 argparse `args.func(args)`。
- 真实 DB 路径：CLI 走既有 `get_db_path()`/`Database`；**验收必须用临时库**（测试中 `host_paths.configure_static(PathSet(...))` 或等价隔离），不碰仓库 `data/pilotstd.db`/生产。不得给用户入口加隐式生产写入。

### 3.6 并发、配额与边界

- 进程内：`pilotstd.core.task_single_flight.acquire("legal_sync")`（或同名常量）防 CLI 递归/调度线程同进程重入；run 活跃检查（`source_site` 在 `listing/ingesting/paused`）防新建并发 run。**跨进程/横向扩容**的原子互斥：现有 `task_single_flight` 只进程内；单实例/单调度器部署下可接受，但须在边界文档挂账（若将来多副本需 DB lease/unique partial index 另案）。不在 P1-B 引入跨进程强锁以免扩大改动。
- 日配额仍由 P1-A `before_request` 钩子按 `legal_source_snapshot` 计数（含列表/详情/链接/文件/失败）；`DailyCapReached` 统一映射 run=`paused`，不静默跳过。列表页抓完但 job pending 的 run 同样 paused，不 started new。
- `max_jobs`/`--max-jobs` 是人工可选上限，不是替代日配额；两者先到者停。
- 不重试 `failed` 无限次；`attempts` 不做自动上限判断（手动 retry 可多次，重试策略留审）。所有状态转移更新 `updated_at`，终态写 `finished_at`（failed/completed*；paused 不写）。

## 4. 节点 / 依赖 / 改动面 / 验收

| 节点 | 交付 | 依赖 | 写范围（建议） | 验收（先红后绿） |
|---|---|---|---|---|
| **B0** | 最新 main/基线复核、P1-A 未验证账本带入、门禁预检 | — | 只读 + 本文件（如方案有漂移先改任务包，不改代码） | git status / origin main / 当前 schema 实读；确认本文件经审后才开工 |
| **B1** | 新迁移两表+索引；`pilotstd/legal/sync_repository.py`（建 run/取 run/更新状态/cursor/入队/计数/重置 running） | B0 | `pilotstd/core/db/_migrate_legal_sync.py`、`migrations.py`、`_constants.py`；`pilotstd/legal/sync_repository.py`；`tests/unit/legal/` 新迁移测试 | 空库有表/列/索引；`CURRENT_SCHEMA_VERSION`/`MIGRATIONS` 动态推导（不写死 96）；当前迁移幂等；v95 副本 apply→备份恢复回 v95、旧表数据不变；CRUD/UNIQUE/FK/计数断言 |
| **B2** | 全量分页枚举器 + jobs 入队（在 `pilotstd/legal/sync.py`）+ `FlkCollector.list_page` 透传 filters | B1 | `pilotstd/legal/collector.py` 小改；`pilotstd/legal/sync.py`；`tests/unit/legal/test_sync_full.py` | MockTransport：多页/总数为动态快照/跨页重复去重/空短页判 failed 不 completed/运行中 total 变化仅 notes/分页中断 paused 保留 next_page；不写死页数或 total |
| **B3** | 逐 job 执行器、结果映射、失败/暂停状态、stale running 恢复、`resume_run`、`run_full_sync` 编排 | B1,B2 | `pilotstd/legal/sync.py`、`sync_repository.py`（按需）；`tests/unit/legal/test_sync_resume.py` | 首轮 cap/paused 留 pending；resume 不重做 done；stale running→pending 恢复；content_failed/empty → job failed/run completed_with_failures 非 completed；真实 Database 临时库；文档/条款计数幂等 |
| **B4a** | 增量窗口计算 + `run_incremental`：`gbrq` 透传（filters）、窗口快照、水位从 completed incremental 推出、lookback/overlap 配置读取 | B3 | `pilotstd/legal/sync.py`、`collector.py`（已 B2 透传）；`tests/unit/legal/test_incremental.py` | Mock 断言请求 body `gbrq=[start,end]`、无历史用 lookback、有历史用 last completed end-overlap+1、失败 run 不推进水位、窗口按 total 枚举不提前停、null gbrq row 不崩不误判、日期参数校验 |
| **B4b** | 定时 job 函数 + Docker 调度/config 接线 + 单飞 | B4a | `pilotstd/legal/sync.py`（或 `scheduled.py`）、`pilotstd/core/config/defaults.py`、`docker/app.py`、`docker/scheduler.py`；调度测试 | 关闭配置时无网络/不注册；开启时注册 job；同进程重入被 single_flight 拒绝；存在 paused run 时优先续跑不新建；启动不自动跑 full、不会在生产意外触发 3.2 万请求；配置键过 G-052 |
| **B5** | `pilotstd/cli/commands/legal.py`（sync/runs）+ parser 注册 + `CLI.cmd_legal` + 退出码/JSON 输出 | B3（B4a 用于 incremental 参数；可顺序先做 full） | `pilotstd/cli/commands/legal.py`、`commands/__init__.py`；CLI 测试 | parser 识别；`legal runs` 查询返回 0；`legal sync --mode full` 在临时库经真实 `main()` 路径挂起/续跑；`--resume`/`--max-jobs` 行为；输出含计数；不碰既有 CLI 命令测试 |
| **B6（建议纳入，待审）** | 周期全量 bbbs 对账 `mode=reconcile`：无日期过滤列表，本地不存在的 bbbs 才入 job；不重抓已存在文档；配置单独 enabled/cron | B2 | `pilotstd/legal/sync.py`、config/docker scheduler（已 B4b 接线可复用）；测试 | 已知 bbbs 不再入 job、缺失（含 gbrq=null 历史条目）入 job；不增加 schema；完整状态刷新仍按后续能力（不宣称已覆盖） |
| **B7** | 文档回写、测试基线/计数、`generate_capabilities`（若触发）、副本库 apply/rollback 复验、全量目标门禁与提交 | B1–B6 | `docs/architecture.md` 新 schema 节、`docs/architecture/modules/core.md` 计数、`docs/onboarding/27-implementation-log.md`、08 边界、18 schema、testing-baseline、README/索引（按实际 gate）；不修改门禁脚本除非必要并同步 gates/README | `python -m pytest tests/unit/legal` 新增全部通过；迁移/门禁回归；`check_all.sh --fast --guards --local` 与 `--ci` 严格模式 exit 0（在最新 rebase 后）；证据 JSON 存 `docs/audits/evidence/2026-12-21-legal-p1b/` |

**关键路径**：`B0 → B1 → B2 → B3 → B4a → B4b → B5 → B6 → B7`（B5 可在 B3 后与 B4a 部分并行做，但同一审查/门禁窗口、单写者→串行；本批不派并行写手）。**在最新 main rebase 前不得合并**；P1-A commit `01338f4e` 不改写（除非整合 rebase 要求，届时只移动 history 不修改其代码语义），P1-B 新 commit 追加在同一 `feat/legal-compliance-p1` 分支还是新 stack 分支由审阅者定；默认建议同分支追加 docs/feat commit，不 push。

### 4.1 额外改动面/文件清单（P1-B 实施时）

- 新增：`pilotstd/core/db/_migrate_legal_sync.py`、`pilotstd/legal/sync_repository.py`、`pilotstd/legal/sync.py`（若超行拆 `sync_jobs.py`/`sync_windows.py`，单文件≤500 有效行）、`pilotstd/cli/commands/legal.py`、`tests/unit/legal/test_sync_*.py`、`tests/cli/...`（按实际 tests 布局）、证据目录。
- 小改：`pilotstd/core/db/_constants.py`（+1 版本注释/常量，动态）、`migrations.py`（import 排序由 ruff）、`pilotstd/legal/collector.py`（filters 透传）、`pilotstd/cli/commands/__init__.py`（import/__all__/parser/CLI 转发）、`pilotstd/core/config/defaults.py`（如启用 `legal.*` 配置键）、`docker/app.py`、`docker/scheduler.py`（仅 B4b/B6 调度）、相关 docs。
- 不改：`pilotstd/query/adapters/*`、`ALL_ADAPTERS`、`site_capabilities.yaml`、`pilotstd/llm`/`compliance`（后续批）；不改旧迁移；不碰主工作区。

## 5. 配置提案（B4 实现前核对 `FACTORY_DEFAULTS` 现有扁平点号键，具体键名由审阅者定）

```text
legal.collector.enabled = true
legal.flk.qps = 1
legal.flk.daily_cap = 5000
legal.flk.page_size = 50
legal.incremental.enabled = false        # 建议默认 false：先 CLI 手动 full，再开启调度；可由审阅改 true
legal.incremental.cron = "0 2 * * *"      # APScheduler 时区口径按现有 Docker job；不写死实现前核对
legal.incremental.lookback_days = 30
legal.incremental.overlap_days = 30
legal.reconcile.enabled = false           # B6 若纳入；单独 cron（周对账）
legal.reconcile.cron = "0 3 * * 0"
```

- 默认 `incremental.enabled=false` 是保守建议（避免首次部署自动起网络任务）；用户已确认自动采集主线，开启后由调度执行。是否把 `incremental.enabled` 默认 true 或新增 `full_sync_on_init` 启动全量，须审阅者拍板；未定前**不写死**、不自动跑 full。
- 新键需过 G-052 配置键事实校验，scope/默认值按现有设置模式；不改既有键。

## 6. 验收的真实路径（P1-B 要跑）

1. **先红后绿**：P1-B 新增测试在基线（`01338f4e` 未实现同步台账）上先失败，再实现到通过。
2. **副本库**：v95 分支副本库 → `Database` 自动迁移到当时 `CURRENT_SCHEMA_VERSION`（本分支暂 96），断言两表/索引；用迁移前自动备份恢复回 95，旧表（含 P1-A 五表）行/schema 对象不变。新空库全链也过。不写死版本号。
3. **真实 HTTP 小样本**：批准实现后，用临时 DB + 真实 flk `legal sync` 入口做有界验证：建议用 `--mode incremental --window-start/--window-end` 选一个极小日期窗口（或 `--max-jobs 1`），1 QPS、日配额小、真实 CLI `main()` 路径；验证 run/job/快照/文档/条款落库、暂停与 resume。全量 3.2 万条不在本轮实跑（预计 ~96k HTTP/约 20 天，受配额；只做 MockTransport 全流程 + 小样本真实入口），不把“小样本通过”写成“全量已验”。
4. **门禁**：目标测试、ruff、G-010/012/047/050/057/064、G-048/052/G-031 文档计数，最后 `check_all --fast --guards --local` 与 `--ci`（rebase 最新 main 后）；完整后端/前端全量测试按要求到整合点再跑，本轮不宣称已跑。
5. **验收输出留痕**：`docs/audits/evidence/2026-12-21-legal-p1b/`（run/job 计数、请求模式、临时库结果；不含正文/密钥）；实现日志 27、边界 08、architecture 新 schema 节同批回写。

## 7. 批次划分：部门规章/规范性文件、强制性国家标准放哪

| 内容 | 建议批次 | 理由/边界 |
|---|---|---|
| **部门规章 + 部门规范性文件（通知、办法等）** | **P2-A**（P1-B 完成后） | 不是 flk 来源；每个部委需独立 Task 0 真实取证（列表/详情/分页/公布日期），按已知资料分批入库、后续按发布日期增量。P1-B 的 `legal_sync_run.source_site`/`mode` 与 job 表为多来源留位，但 P2-A 需单独方案，不把部委接入塞进 P1-B；不新增法规主表，是否需来源批次表在 P2-A 任务包定。 |
| **强制性国家标准依据** | **P4-A（前置/并入合规审查 P4 的依据层）** | 不是采集：只读既有 `standards` / `standard_validity` / 本地标准文件，按标准属性筛强制性 + 现行/新鲜度，提供 `BasisClause` 与 `compliance_basis_snapshot` 同口径；需先有依据闸门/快照设计（P4）。不复制/改标准主表；可用既有标准文本，无文本不造引用。若审阅者希望提前降风险，可作为独立只读 lane 在 P1-B 后立刻做（不改 P1-B 范围），但默认归 P4-A。 |
| LLM 接口 / 合规审查 / finding 报告 | P3/P4（后续） | 本批不涉及。 |

## 8. P1-A 未验证边界挂账（继承；不得写成已验证）

| 项 | 当前证据/状态 |
|---|---|
| 真实 HTTP 仅 1 篇（《安全生产法》2021） | 4 请求/4.72s/119 条；其他法律、行政法规、地方性法规、司法解释、决定类均未实抓验证；P1-B 也只用小样本入口验证，不宣称全类覆盖 |
| 1 QPS 长跑/持续限流 | 仅短序列实测；约 40 次快速请求后曾遇307/空；1 QPS 长时可持续性、周期是否真为约20天均未验证；P1-B 的 Mock 重试不等于线上长跑 |
| DOCX/PDF 解析覆盖 | 仅《安全生产法》+合成测试；其他类别、条/款/项细分、表格/附件、修改废止决定的真实解析覆盖率未验证（`xgwj` 尚未实现提取） |
| `lsyg`/`xgwj` 语义 | 单样本 `lsyg` 含当前版自身；多类文书语义、当前版判据未全面验证；`xgwj` 只读线索，废止判定未实现 |
| 部委规章/规范性文件来源 | 0 个部委真实接入；P2-A；不得计为覆盖 |
| 强制性国家标准依据 | 未接入、未验证标准属性/条款文本可得性；P4-A |
| P1-A 完整测试 | 仅跑 `tests/unit/legal`、迁移/门禁回归/目标门禁；全量后端/前端测试到整合点再跑，当前不宣称全绿全量 |
| 部署/发布 | 未 push、未 PR、未发版、未写生产；P1-A/ P1-B 均为内部基础批次，按任务包§7 不单独发布 |

## 9. 审阅待定点（请先审再写代码）

1. P1-B 范围是否按 B1–B5 + B7，B6 周期全量对账是否纳入本批（建议纳入）？
2. P1-B 是否继续在 `feat/legal-compliance-p1` 追加提交（默认，不改写 01338f4e）还是新 stack 分支？
3. 调度默认：`legal.incremental.enabled` 默认 false（先 CLI）还是 true；是否要 `full_sync_on_init` 自动首轮全量？本方案默认不自动跑全量。
4. CLI 子命令/参数/退出码约定（§3.5）是否接受；`--max-jobs` 是否保留。
5. `lookback_days`/`overlap_days` 默认 30 天、cron 时间是否可由审阅指定；B4 配置键名是否按 `legal.*` 定。
6. 是否在 P1-B 加入真实小样本的 `gbrq` 增量实测（个位数请求，临时库）作为验收，还是留到整合点。
