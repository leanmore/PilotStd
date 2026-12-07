# 2026-12-07 本批未结事项任务包分析（测量全链路 / 能力书陈旧告警 / 备份保留）

> lane：`ops-hardening`；worktree `C:\Temp\wt-ops-hardening`；分支 `feat/open-items-ops`；
> 基线 `origin/main=914b3f4c`（0.272.0）。**不 push、不写生产、不改 `VERSION`、不改 schema**。
> 本文件是开工前《任务包分析》（AGENTS L1 六项）与**本批设计裁决**的唯一入口；
> 实现完成后回写 `docs/onboarding/27-implementation-log.md`。

## 0. 本批范围（5 条，全部本批受理，无「暂缓/后续观察」）

| 编号 | 事项 | 受理结论 |
|---|---|---|
| #1 | 下一轮测量全链路：测量 → 转换 → upload → dry-run →（显式模式）自动写回（`book_version` +1，health 可查） | 本批实现，顺序 lane |
| #1a | 测量脚本原生写 `started_at`/`finished_at` → artifact 自带；转换优先原生、缺省才 fallback inferred | 本批实现（P1 待办闭环） |
| #1b | 自动写回的审批边界三档（自动 dry-run / 人工 confirm / 自动 apply），不静默绕过 confirm | 本批实现并在 runner 固化 |
| #2 | 能力书 30 天陈旧告警（造旧版本能触发；至少 health 可查；通知事件见裁决） | 本批实现（health 只读字段） |
| #3 | 备份文件只留最近 5 份：**DB 定时备份 + 能力书 `.bak` 都纳入**；第 6 个出现时删最旧；迁移前快照不删 | 本批实现 |

## 1. 归属（模块 / 目录 / 端点）

| 项 | 代码归属 | 端点 / 入口 | 文档归属 |
|---|---|---|---|
| #1a | `scripts/ops/measure_adapter_capabilities.py`（raw 产出）、`scripts/ops/convert_capability_measurements.py`（时间戳解析） | CLI（零网络/`--live`） | `docs/ops/capability-measurements.md` |
| #1/#1b | 新增 `scripts/ops/run_capability_measurement_round.py`（唯一新入口） | `POST /api/maintenance/uploads/{run_id}`、`POST /api/maintenance/ops/capability_book_apply/{dry-run,apply}`、`GET /api/health` | `docs/ops/capability-measurements.md`、`docs/governance/gates.md` |
| #2 | `docker/api/health.py`（只读附加字段） | `GET /api/health` 的 `capability_book` | `docs/reference/health-check.md` |
| #3 | `pilotstd/manager/backup_paths.py`（`BACKUP_KEEP`）、`docker/scheduler.py`（docstring）、`docker/bootstrap_capabilities.py`（能力书备份 prune） | 周 `auto_backup` cron、容器启动 bootstrap | `docs/architecture/modules/manager.md`、`docs/architecture/modules/maintenance.md`、`docs/onboarding/08/27` |

## 2. 同类聚合（扫全类，不只修样本）

- **artifact 时间戳（#1a）**：`adapter_capability_*.json` raw 的**唯一生产点**是
  `measure_adapter_capabilities.py::run_live`（`scripts/ops/` 其余探针不产出 measurement 契约）。
  时间戳**唯一解析点**是 `convert_capability_measurements.py::resolve_timestamps`。
  故改两个文件即为全类闭环，不需要动其他 ops 脚本。
- **审批边界（#1b）**：维护 op 框架的一次性 `plan_token` + `confirm=true` 已有唯一实现
  （`docker/api/maintenance.py`）；文件型 op 只有 `capability_book_apply` 一个。
  runner 只**复用**该语义，不新增第二套令牌/确认协议；默认无 `--apply` 时不可能走到 apply。
- **陈旧告警（#2）**：health 已有 `capability_book` 只读块（v0.272.0）；本批只**扩字段**，
  不改服务状态码、不写库、不新增表。同类阈值（`DISK_THRESHOLD_MB=500`、
  `SCHEDULER_TIMEOUT_SECONDS=180`）延续"常量 + 文档写清 + 只读标注"口径。
- **保留策略（#3）**：DB 备份 prune 的**唯一实现**是 `backup_paths.prune_old_backups`
  （`test_backup_retention` 锁定 mtime 判据与迁移快照豁免）。能力书 `.bak.<ts>` 有三个生产点：
  `docker/bootstrap_capabilities.py::_make_backup`（启动覆盖）、
  `capability_book_writer.backup`（op apply）、`scripts/backfill_capabilities.py`（一次性脚本）——
  三者命名一致，**统一纳入同一条 mtime 最近 5 份裁剪**；裁剪只放在 bootstrap 生成备份之后，
  其余两处不各自实现保留，避免第三套规则。
  迁移前快照：DB 侧 `pre_migration_*` 已被现有 `prune_old_backups` 排除（回归测试锁定）；
  能力书侧无迁移快照语义，但**任何不匹配 `site_capabilities.yaml.bak.*` 的文件一律不删**。

## 3. 改动面与冲突点（最小 diff）

| 文件 | 改动 | 冲突/风险 |
|---|---|---|
| `scripts/ops/measure_adapter_capabilities.py` | `run_live` 在 try/finally 里写顶层 `started_at`/`finished_at`（ISO 8601 带 +08:00）；失败也写；返回/输出路径不变 | 现有 raw 消费方只有 converter + 人工；`tests/test_measure_adapter_capabilities_artifact.py` 不受影响 |
| `scripts/ops/convert_capability_measurements.py` | 迭代 raw 站点时跳过元数据键（`started_at`/`finished_at`/`inferred`/`timestamp_source`/`run_id`）；原生时间戳 → `inferred=false`（既有逻辑已优先，补元数据键过滤） | 现有 24 站校验不能把 `started_at` 当站点计数；old raw（无元数据）行为不变 |
| `scripts/ops/run_capability_measurement_round.py`（新） | 全链路 CLI；transport 注入便于受控测试；默认 dry-run-only | 新增文件 < 500 有效行；G-050 无吞错 |
| `docker/api/health.py` | `capability_book` 增 `measured_at`/`age_days`/`stale`（只读；阈值常量 30） | `tests/test_api_health_cache_endpoints.py` 现有"字段集合精确相等"断言需同批更新（本 lane 内） |
| `pilotstd/manager/backup_paths.py` | `BACKUP_KEEP=4 → 5` + 注释/docstring | `test_backup_retention.py::test_keep_constant_is_four` 必须同批改（否则红） |
| `docker/scheduler.py` | docstring「最近 4 个」→ 5 | 无逻辑改动 |
| `docker/bootstrap_capabilities.py` | 新增 `_prune_capability_backups`（mtime 倒序留 5，仅匹配 `<卷名>.bak.*`）；每次 `_make_backup` 后调用 | 纯 stdlib；不 import pilotstd（既有约束） |
| docs | 见 §5 验收的文档回写 | G-031 联动：`scripts/` → `docs/governance/gates.md` → `docs/governance/README.md`；`pilotstd/manager/` → `docs/architecture/modules/manager.md` |

**跨 lane 冲突**：本 lane 独占 worktree；`config/site_capabilities.yaml`、`VERSION`、DB schema、
Win/desktop **零改动**，故与发版主控无同文件冲突。文档仅**追加**（08/27 新增节、gates.md
版本历史追加行），不改历史行。

## 4. 串行 / 并行与关键路径

- 串行 lane（单 lane 顺序实现）：**#1a → #1 → #1b**（runner 依赖 converter 的原生时间戳与
  转换结果）；#2、#3 与本链无共享文件，可在 #1a 之后任意顺序落。
- 关键路径 = #1a（converter 元数据键过滤是 raw 新增顶层键的前置，顺序反了会把
  `started_at` 当站点计数 → 24 站校验红）。
- 门禁窗口串行：全部实现完成后一次性跑 `check_all --fast --ci` + 相关 pytest，避免
  同一门禁窗口重复跑。

## 5. 本批设计裁决（写死，实现与测试以此为准）

### 5.1 时间戳口径 v2（#1a）

1. raw 顶层自带 `started_at` + `finished_at`（ISO 8601 带时区）→ **原样使用，`inferred=false`**；
2. 缺任一侧 → 按 v0.272.0 既有推导（artifact 文件名启动时间 + `elapsed_ms` 求和 /
   `--started-at`），`inferred=true`，`timestamp_source` 写明；
3. 两侧都没有运行记录 → 转换失败（禁止文件 mtime / 转换时刻兜底）。
   **P1 待办关闭**：下一轮实测产物自带原生时间戳后，不再依赖文件名+elapsed 推算。

### 5.2 审批边界三档（#1b）

| 档 | 触发 | 行为 | 硬约束 |
|---|---|---|---|
| ① 自动 dry-run（默认） | 不传 `--apply` | 测量/转换/upload/dry-run，打印 `plan_hash`/`sites_changed`/`diff` | **绝不 apply**；不打印任何凭证 |
| ② 人工 confirm | 传 `--apply` 但**不传** `--confirm` | 打印"需人工确认"与下一步命令，**exit 2** | 不存在静默 apply 路径 |
| ③ 自动 apply | `--apply --confirm` | 复用 dry-run 的 `plan_token` → `POST .../apply {"plan_token", "confirm": true}` | admin 凭证只从环境变量读取（不回显）；备份/回滚/审计由 op 负责 |

runner 的 `--live` 只负责"跑测量"，与是否 apply 正交；`--raw` 与 `--live` 二选一。

### 5.3 陈旧口径（#2，阈值 30 天）

- `book_date` = `book_version`（`YYYYMMDD.N`）的日期部分（非法则视为缺失）；
- `measured_at` = 能力书 `sites[].status.measured_at` 中**最新**的日期（非法/缺失忽略）；
- `reference` = 两者中**较旧者**（`min`）；`age_days = max(0, today - reference)`；
- `stale = age_days > 30`；两者都缺失 → `stale=null`、`age_days=null`（不可判定，不伪装成 false）；
- **依据**：能力书是路由事实源，月度（30 天）未刷新「版本/测量证据」即可能反爬/命中率漂移；
  `measured_at` 是两轮实测聚合写入的现场日期，`book_version` 是账本更新日期——**任一陈旧即告警**
  （较旧者口径，保守）。30 天 = 主控 2026-12-07 拍板值，改阈值只改
  `health.CAPABILITY_STALE_DAYS` 一处并同批改文档；
- 只在 `GET /api/health` **只读**暴露，不改变 200/207/500 判定，不写库、不新增表/迁移；
- **通知事件裁决：本批不新增**（关闭，非暂缓）。依据：通知事件层由 `EventSpec` 白名单 +
  G-045（i18n/e2e/审计/术语四件套）强制，且 `D-45` 裁定"不新增、不重命名、不删除"事件；
  现有 `system_health` 无通用"能力书陈旧"位（`data_reconcile_alert` 语义不覆盖）。
  可执行替代：health 字段可被外部监控轮询；**不得**用 health 读路径发事件（健康检查会被
  高频调用，必然刷屏）。

### 5.4 保留口径（#3）

- DB 定时/手动备份：`BACKUP_KEEP=5`（第 6 个出现时删 mtime 最旧；`pre_migration_*` 不参与）；
- 能力书 `.bak.<YYYYMMDDHHMMSS>`：bootstrap **每次成功生成备份后**按 mtime 倒序保留最近 5 份，
  删除第 6 份及更旧；只匹配 `Path(volume).name + ".bak."` 前缀，**其他文件（迁移快照/未知文件/
  `.tmp`）一律不删**；目录缺失/不可读 → 记录 warning 并返回空（不抛、不影响启动）；
- op apply 产生的 `.bak` 与 bootstrap 同命名，下次容器启动时纳入同一裁剪（文档写清
  "bootstrap 是能力书备份的唯一 prune 点"）；
- 不满足条件（无备份/少于 6 份）→ 零删除、零报错。

## 6. 验收方式（谁 / 何时 / 怎么算完）

| 项 | 谁 | 何时 | 怎么算完（证据） |
|---|---|---|---|
| #1a | 本 lane | 本批合入 + 下一轮实测 | `pytest tests/test_measure_adapter_capabilities_artifact.py tests/test_convert_capability_measurements.py` 全绿；新测试断言 `resolve_timestamps` 对原生 raw 返回 `inferred=false`；文档 P1 待办改为"已闭环" |
| #1 | 本 lane（受控测试）/ 运维（下一轮） | 本批合入 + 下一轮测量窗口 | `pytest tests/test_run_capability_measurement_round.py` 全绿（no-change/changes/upload conflict/apply 后 `book_version` +1 + health 可查）；文档给出**下一轮一条命令** |
| #1b | 本 lane | 本批合入 | 测试覆盖三档：默认无 apply、`--apply` 无 `--confirm` exit 2、`--apply --confirm` 成功；不打印凭证（捕获 stdout 断言无密码串） |
| #2 | 本 lane | 本批合入后任意时刻 | 造 `book_version=20200101.1` 的临时能力书 → `_check_capability_book()["stale"] is True`、`age_days > 30`；字段只读且 health 状态码不变；文档写清 30 天依据 |
| #3 | 本 lane / 运维 | 本批合入 + 第 6 次备份出现时 | 测试：6 个备份 → 删最旧留 5；5 个 → 不删；0 个/目录缺失 → 不报错；迁移快照/未知文件存活；`BACKUP_KEEP == 5`；`pytest tests/test_backup_retention.py tests/test_bootstrap_capabilities.py` 全绿 |
| 全批 | 本 lane | 提交前 | `bash scripts/check_all.sh --fast --ci` EXIT=0；`pytest` 相关套件全绿；`python -m ruff check` / `python -m mypy` 全绿；G-059/G-060 不受影响（`config/site_capabilities.yaml` 未改）；G-031 文档联动已回写 |

## 7. 门禁预检（开工前核对，提交前复跑）

- **G-010**：`health.py` 306→预计 ~360、`bootstrap_capabilities.py` 343→~380、
  `convert_capability_measurements.py` 347→~370，均 < 400/500；新 runner 每个函数 < 80 有效行，
  文件 < 500。
- **G-031**：改 `scripts/` → 必须同批改 `docs/governance/gates.md`；改 `docs/governance/` →
  必须同批改 `docs/governance/README.md`；改 `pilotstd/manager/` → 必须同批改
  `docs/architecture/modules/manager.md`。已列入 §3 文档清单。
- **G-012**：新代码注释/docstring 用中文（`# i18n-allow` 仅用于 docker 侧日志字面量豁免）。
- **G-047（docker 侧）**：`docker/api/health.py` / `docker/bootstrap_capabilities.py` 新增中文
  日志字面量逐行加 `# i18n-allow`，不超 per-file 基线。
- **G-050**：新代码禁止 `except: pass`（目录不可读等必须 warning 留痕）。
- **G-059/G-060**：不动 `config/site_capabilities.yaml` 与生成的能力矩阵文档，预期 PASS。
- **G-062**：新脚本名不是 `check_*.py`，且不 import 被测业务代码（runner 只用 stdlib + requests）。
- **ruff / mypy**：`python -m ruff check pilotstd/ docker/ tests/ scripts/`；
  `python -m mypy pilotstd/ docker/ --follow-imports=skip --ignore-missing-imports`。
- **相关 pytest**：`tests/test_measure_adapter_capabilities_artifact.py`、
  `tests/test_convert_capability_measurements.py`、`tests/test_backup_retention.py`、
  `tests/test_bootstrap_capabilities.py`、`tests/test_api_health_cache_endpoints.py`、
  `tests/test_health_endpoint.py`、新增 `tests/test_run_capability_measurement_round.py`，
  外加 capability_book 相关回归（apply/writer/measurement/upload）。
- **G-052 计数声明**：本文件与 27 回写中的测试计数须与实测一致（不写估算值）。
