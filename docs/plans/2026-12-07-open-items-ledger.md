# 未结事项总账（2026-12-07，按“谁/何时/怎么算完”）

> 规则：每项必须写清 **谁做、什么时候做、怎么算完**；只有两类允许暂时不动：
> ① 证据不足——写清缺什么证据；② 需要用户拍板——写清拍什么。**没有“等需求/后续观察/暂缓”这一档。**
> 本文件是唯一总账；完成项不删除，移入「已结案留档」。

## A. 本批（现在做）

| # | 事项 | 谁 | 时机 | 怎么算完 |
|---|---|---|---|---|
| 1 | 下一轮测量全链路：测量 → 转换 → upload → dry-run → 自动写回 | DSH | 本批 | 能力书 `book_version` +1；`/api/health` 能查；写回审计/备份/热加载完成 |
| 1a | **遗漏补充**：测量脚本原生写 `started_at/finished_at`（P1 待办，不阻塞本轮） | DSH | 本批同 lane（若来不及则本轮内补） | artifact 自带两字段，不再靠 filename+elapsed 推算；`inferred` 可缺省 |
| 1b | **遗漏补充**：自动写回的审批边界写清“自动 dry-run / 人工 confirm / 自动 apply”三档，生产按用户已授权档执行 | DSH | 本批 | 文档 + 代码行为一致；不得静默绕过 confirm |
| 2 | 能力书 30 天陈旧告警 | DSH | 本批 | 造一个旧 `book_version`/`measured_at` 能触发告警（health 或通知至少一条可查） |
| 3 | 备份文件只留最近 5 份 | DSH | 本批 | 第 6 个出现时最旧的被删；**范围**：DB 定时备份 + 能力书 `.bak` 均纳入；迁移前快照不删 |

## B. 已完成（0.273.0；逐项证据见 I 节）

> 原“下一批”计划项已全部在 0.273.0 完成；本表状态与 I 节一致，不再保留“下一批”状态。

| # | 事项 | 谁 | 状态 | 怎么算完 |
|---|---|---|---|---|
| 4 | GB/T 713.7-2023 文件去向 | DSH | 已完成（只读取证） | 在盘；未入 file_index（根因见 `docs/ops/2026-12-08-gb7137-index-rootcause.md`） |
| 5 | Win 主题令牌（`COLOR_SCHEMES` 手写那套） | DSH | 已完成 | 生成器产出；G-058 A=0；证据见 I 节 |
| 6 | Win 路由日志写死在程序目录 | DSH | 已完成 | 写数据目录；只读 U 盘回退 `%APPDATA%`；证据见 I 节 |
| 7 | Win 能力书版本比对 | DSH | 已完成 | 与 Docker 同规则；35 例矩阵；证据见 I 节 |
| 8 | 硬编码：语义色漂移 + 布局尺寸 | DSH | 已完成 | 四主题×20 键=Web 令牌；QSS_DIMS；证据见 I 节 |
| 9 | Win 文件监听只更新索引 | DSH | 已完成 | 落盘自动归档；watchdog.auto_archive；证据见 I 节 |
| 10 | `/api/auto` 没传根路径 | DSH | 已完成 | 反代子路径；24 例 + 构建；证据见 I 节 |
| 11 | 非 GB 标准无下载适配器 | DSH | 已完成 | cqis DB50 真实下载；证据见 I 节 |
## C. 需要用户拍板

| # | 事项 | 谁 | 时机 | 怎么算完 |
|---|---|---|---|---|
| 12 | 待确认 421 条要不要继续清 | **用户拍板：只清安全子集** | 已拍板（2026-12-07） | 用户已选安全子集；`pending_resolve_local` dry-run 实测 **0 条可清**，421 条分解见 H 节；按“说明保留理由”结案，不 apply |

## D. 触发即做（不提前造数据）

| # | 事项 | 谁 | 时机 | 怎么算完 |
|---|---|---|---|---|
| 13 | D-03 新失败样本 | DSH | 下一次真实下载失败出现后 48h 内 | 抽样有 `reason_code` |
| 14 | T-02 自动管道阶段数据 | DSH | **已完成（历史取证）** | `pipeline_runs id=118` 的 `stage_metrics` 非空（scan/query/download/normalize 全阶段，2026-12-02 自动管道）；证据在总账创建前已存在，直接满足“stage_metrics 非空”，不再等下一次触发 |
| 15 | cron↔cron 真重叠 | DSH | 自然出现时 | 贴两行历史；后到者 `skipped` |
| 16 | 单飞锁多副本边界 | DSH | 一旦跑多副本 | 锁能跨进程 |

## E. 已结案留档（不删）

- 托盘冻结；
- 飞书/钉钉冻结；
- 福建站放弃；
- 丢失文件确认找不回；
- Telegram 33 行明文不回填；
- 4 条致命项永不核销。

## F. 遗漏复核（本次补充进账）

1. **1a**：测量脚本原生时间戳（此前 P1 待办），归入 #1；
2. **1b**：自动写回审批档位必须写清，归入 #1；
3. **#3 范围**：DB 备份与能力书 `.bak` 都按最近 5 份保留，迁移快照不删；
4. **#2 告警通道**：至少 health 可查；若走通知，需明确事件与阈值（30 天按 `measured_at` 还是 `book_version` 日期，取较旧者）；
5. **Win 主题双层真相（#5/#8）**：除 `COLOR_SCHEMES` 外，`QSS_COLOR_SCHEMES`/legacy QSS 回滚路径也要纳入生成器校验；
6. **Win 路由日志（#6）**：除 `router_v2_decisions.jsonl` 外，检查其它模块级日志路径是否也写程序目录；
7. **`/api/auto`（#10）**：不只后端入参，前端反代 base path 与 `root_path` 也要验证；
8. **待确认（#12）**：当前生产条数以只读查询为准（用户给 421），清理必须走现有安全 op/审批链，不手工改库。

## G. 执行顺序

本批（#1/#1a/#1b/#2/#3）与 #4-#11 均已完成（0.273.0）；#12 已拍板结案；#13/#15/#16 触发即做并留证。

## H. #12 结案证据（2026-12-07）

用户拍板：只清安全子集。生产 `pending_resolve_local` dry-run（只读）：

- `pending_lookup`：pending **421**、resolved 656、resolved_local_index 390；
- dry-run：`checked=421`、`planned_items=0`、`planned_updates=0`；
- 排除分类：`no_index_match=92`、`same_year_diff_part=239`、`local_older_pending_newer=4`、
  `file_missing=77`、`archive_conflict=9`（合计 421）；
- 结论：**当前没有安全子集可核销**，按“说明保留理由”结案；未 apply、未写库。
- 证据文件：`C:\Temp\pending_safe_dryrun.json`（本机只读产物）。

## I. 完成登记（2026-12-07，0.273.0 集成分支）

| # | 状态 | 证据 |
|---|---|---|
| 1 / 1a / 1b | 完成 | `scripts/ops/run_capability_measurement_round.py`（默认 dry-run、`--apply --confirm` 才写、health 版本核对）；测量脚本 artifact 原生 `started_at/finished_at`，converter 优先原生；测试 12+5+27 例 |
| 2 | 完成 | `/api/health.capability_book.stale/age_days/measured_at`；旧 `book_version` 触发 **207/degraded**；30 天口径写入 docs/ops + health-check |
| 3 | 完成 | DB `BACKUP_KEEP=5`；能力书 `.bak` 由 bootstrap 留 5 份；第 6 个删最旧、迁移快照不删；测试 16+33 例 |
| 4 | 完成（只读取证） | `Y:\standards\GBT 713.7-2023 …pdf` 1,547,184B / SHA256 `F1D6B7BC…`，在盘、未入 `file_index`；根因（scan_and_index 不写 file_index + standards 记录 hash/路径不一致）见 `docs/ops/2026-12-08-gb7137-index-rootcause.md`；未写生产 |
| 5 / 8 | 完成 | 主题生成器 legacy 回滚受控校验；四主题×20 键逐键=Web 令牌；布局尺寸走生成 `QSS_DIMS`；测试 17+29 例 |
| 6 | 完成 | 路由日志由 `host_paths.log_dir` 派生；只读 U 盘回退 `%APPDATA%`；4 例 |
| 7 | 完成 | Win 能力书版本比对与 Docker 同规则；跨实现矩阵 35 例 |
| 9 | 完成 | 文件监听落盘自动归档 + 去抖/环终止/逐条 reason；watchdog.auto_archive；31+9 例 |
| 10 | 完成 | 反代子路径 `X-Forwarded-Prefix`/`PILOTSTD_ROOT_PATH` + Web `VITE_BASE_PATH`；24 例 + 子路径构建 |
| 11 | 完成 | `cqis_download`（DB50）真实下载 `DB50/T 950-2026` 218,475B/%PDF；24 例 + 引擎回归 |
| 12 | 完成（说明保留） | 上述 H 节 |
| 13/15/16 | 触发即做（未触发） | 触发条件与判据见 D 节；不造数据，出现即做并贴证 |
| 14 | 完成（历史取证） | `pipeline_runs id=118` 的 `stage_metrics` 非空（scan/query/download/normalize；2026-12-02 自动管道），见 D 节 |

**集成验证（0.273.0 本地）**：`check_all.sh --fast --ci` exit 0；同一 integration worktree 全量非 GUI pytest
**9462 passed / 23 skipped / 0 failed**（18m56s，线程超时；网络/GUI 按 CI 口径 ignore；最终代码改动后又复跑一次
**9462 passed / 23 skipped / 0 failed**）；Web type-check/lint（0 error）/vitest **1475 passed**/build 成功；
integration GUI **1350 passed**（11m04s）。生产未写、未 push、未部署。

## J. 触发项只读取证（2026-12-07）

- **#13 D-03 新失败样本**：未触发；最近真实下载失败仍为 2026-12-02 的 `pipeline_items`
  （`reason_code=auth` / `no_adapter`），不是创建总账后的新失败。触发条件保持“下一次真实下载失败
  出现后 48h 内抽样 reason_code”，不拿历史样本冒充新样本。
- **#14 T-02 stage_metrics**：已按历史 `pipeline_runs id=118` 结案（见上）。
- **#15 cron↔cron**：未触发；最近 `skipped` 仍为 2026-12-06 单飞锁 manual/cron 场景
  （id=157463，`reason_code=locked`），无 cron↔cron 自然重叠。
- **#16 多副本锁**：未触发；当前单容器，无跨进程锁需求。

触发时只读取证命令与完成判据见 `docs/ops/2026-12-07-open-items-trigger-runbook.md`；
每次触发后把时间/命令/结果补进本节，不把观测写成修复。
