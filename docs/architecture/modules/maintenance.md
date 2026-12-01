# 模块文档：受控维护操作（Maintenance）

| 属性 | 值 |
|------|-----|
| 模块路径 | `pilotstd/monitor/maintenance_ops.py`、`pilotstd/monitor/data_repair.py`、`pilotstd/monitor/data_repair_match.py` |
| 职责 | 把"运维数据修复"提升为**可注册、可干跑、可审计、可回滚**的维护操作，经 admin API 远程执行 |
| 入口 | `docker/api/maintenance.py`（`/api/maintenance/ops*`）、离线薄壳 `scripts/ops/data_reconcile_repair.py` |
| 状态 | 活跃（v0.236.0 首批） |

> **为什么存在**：0.234 的离线修复脚本只能在容器内执行（`python scripts/ops/data_reconcile_repair.py`）。
> 运维方没有 NAS 的 Docker/SSH 通道时**无法 apply**，而生产已确认有 93 项可修漂移
> （92 `favorite_done_path` + 1 双表改指 `favorite_orphan_record`）。本模块在不放弃
> "干跑默认 / 单事务 / 审计 / 幂等"这四条 0.234 安全语义的前提下，把执行通道搬到 admin API。

## 一、契约：MaintenanceOp

维护操作 = 注册表里的一个 `MaintenanceOp`（`pilotstd/monitor/maintenance_ops.py`），
不是散落的一次性端点。字段即契约：

| 字段 | 含义 | 前端/审计用途 |
|------|------|---------------|
| `op_id` | 稳定标识（如 `data_repair`） | 路径参数、审计 detail、i18n 键后缀 |
| `risk_level` | `low` / `medium` / `high` | 前端风险徽标；`high` 应额外人工复核 |
| `mutates_db` | 是否写库 | 为 `false` 时 apply 直接 422 拒绝 |
| `backup_required` | apply 前是否强制备份 | `true` 时备份失败即中止（不降级） |
| `dry_run_supported` | 是否支持干跑 | 列表展示；`false` 时 dry-run 422 |
| `timeout_seconds` | SQL 执行预算（秒） | 挂 `sqlite3` 进度处理器，超时中止 |
| `categories` | 操作覆盖的数据类别 | 展示/审计辅助 |

回调（框架以关键字调用，便于扩展）：

- `plan_fn(db_path, timeout_seconds) -> dict`：**只读**生成计划；
- `render_fn(plan) -> dict`：计划 → API 视图（`plan_hash` / `counts` / 截断后的明细）；
- `apply_fn(db_path, plan, timeout_seconds, user_id, audit_resource) -> dict`：
  单事务应用 + 同事务域审计，返回 `{applied_rows, audit_log_id}`。

扩展方式：`register_op(MaintenanceOp(...))`（重复 `op_id` 默认拒绝）。**本批只注册
`data_repair` 一个 op**——最小暴露面，框架可扩展。

### 本批 op：data_repair

`pilotstd/monitor/data_repair.py` 是 0.234 修复逻辑的**核心抽取**（脚本与 OP 同源）：

1. `favorite_done_path`：`favorite_downloads.status='done'` 但 `local_path` 悬空
   → 「标准号 + 名称」在 `file_index` 找**唯一**现存文件，改写 `local_path`；
2. `favorite_orphan_record`：`record_id` 指向已删除 `announcement_record`
   → 按归一标准号找**唯一**存活行，`favorite_downloads` + `user_favorites` **同事务**改指；
3. `announcement_matched_without_file`：**只观察不修复**（需人工确认索引行为何消失）。

硬约束：**不删除任何行、不改 `status`、不动 `file_index`**；只做"改指到已存在对象"。

## 二、安全包络（6 层）

| # | 层 | 实现 | 失败语义 |
|---|----|------|---------|
| 1 | 授权 | `@require_role("admin")`（G-051）+ 既有 CSRF 中间件（`X-CSRF-Token`） | 401 / 403 |
| 2 | 干跑计划令牌 | `POST dry-run` 签发一次性 `plan_token`：绑定 `op_id` + `plan_hash`（sha256，只覆盖真实 UPDATE 项）+ TTL 600s | 409 `plan_token_invalid` / `plan_token_expired` / `plan_token_mismatch` |
| 3 | 执行前重算计划 | apply 用当前库**重新生成计划**并与令牌里的 `plan_hash` 比对；不一致即数据已变 | 409 `plan_stale`（要求重新 dry-run） |
| 4 | 单飞锁 | 同一 `op_id` 同时只允许一个 apply（进程内 `threading.Lock`，非阻塞获取） | 409 `op_locked` |
| 5 | apply 前自动备份 | `backup_required` 的 op 先 `Database.backup()` 到 `<data>/backups/pilotstd_maintenance_<op>_<ts>.bak`，失败即中止 | 500 `backup_failed` / `backup_unavailable` |
| 6 | 审计 + 观测 | 包络审计 `MAINTENANCE_OP_APPLY` / `_FAILED`；域审计 `DATA_RECONCILE_REPAIR`（**与 UPDATE 同一事务**）；`task_execution_history` 落 `maintenance_op_dry_run` / `maintenance_op_apply`（`trigger=manual`） | — |

**审计 detail 只放元信息**：`op_id` / `plan_hash` / `before` / `after` 计数 / `applied_rows` /
`duration_ms` / `backup_file` / `from_ip` / `outcome`；**不放**计划明细（路径清单属业务数据）。

**域审计为什么在事务内**：`audit_logs` 行与 UPDATE 同事务提交 ⇒ "审计行存在 ⇔ 修复已提交"，
回滚时不会留下"改了但没记录"或"记录了但没改"。包络审计在框架层（事务外），
记录的是"这次远程请求的处理结果"，两者职责不同、刻意并存。

### 超时

`timeout_seconds` 通过 `sqlite3.Connection.set_progress_handler` 实现：每 1000 条 VM 指令
检查一次 monotonic 截止时刻，超时让 SQLite 中止当前语句（抛 `OperationalError: interrupted`
→ 框架映射 500 `apply_timeout`，事务回滚）。这是**SQL 级**看门狗，不会粗暴杀线程。

## 三、执行流程

### dry-run

```
POST /api/maintenance/ops/{op_id}/dry-run
  → admin + CSRF
  → observe_task_run("maintenance_op_dry_run", trigger=manual)   # 成功/异常都落 task_execution_history
  → op.plan_fn(db_path, timeout)                                 # 只读连接（mode=ro / query_only）
  → op.render_fn(plan)                                           # plan_hash + counts + 明细（截断）
  → 签发 plan_token（进程内存储，600s TTL，最多 128 个，过期淘汰）
  → 200 {plan_hash, plan_token, expires_in_seconds, counts, items, unresolved, observed}
```

dry-run **不写库、不写审计**；计划哈希只覆盖 UPDATE 项（未决/观察项随时间窗口变化，
纳入哈希会让合法令牌因无关数据变动而失效）。

### apply

```
POST /api/maintenance/ops/{op_id}/apply  {plan_token, confirm:true}
  → admin + CSRF；confirm!=true → 422 confirmation_required
  → get_op(op_id) —— 未知 op → 404 op_not_found
  → _peek_token：存在/归属/TTL 校验
  → 单飞锁（非阻塞）—— 占用则 409 op_locked（令牌未被消费，可重试）
  → _pop_token：一次性消费（并发重复提交后到者 409）
  → observe_task_run("maintenance_op_apply")
      → op.plan_fn 重新生成计划 → plan_hash 与令牌不一致 → 409 plan_stale
      → 计划为空 → already_clean=true（不备份、不开事务、不写域审计）
      → backup_required → backup_fn()（失败即中止）
      → op.apply_fn：BEGIN IMMEDIATE → 逐行 UPDATE（rowcount==1 校验）+ 域审计 → COMMIT
      → 应用后重新生成计划 → after 计数（应为 0，证明幂等收敛）
  → 包络审计（成功/失败都写，含 from_ip）
  → 200 {before, after, applied_rows, already_clean, backup_file, audit_log_id, duration_ms}
```

失败路径：令牌校验失败/锁冲突 → 409，**不写包络审计**（请求被执行前拒绝）；
进入执行后的失败（数据漂移、备份失败、单事务回滚、超时）→ 500/409 + `MAINTENANCE_OP_APPLY_FAILED`
审计 + `task_execution_history` 的 `error` 记录。

## 四、API 契约

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/api/maintenance/ops` | admin | 列出 op 契约（只读，无审计） |
| POST | `/api/maintenance/ops/{op_id}/dry-run` | admin + CSRF | 生成计划 + 签发令牌（只读，无审计，落 task history） |
| POST | `/api/maintenance/ops/{op_id}/apply` | admin + CSRF | 执行（写端点：令牌 + 锁 + 备份 + 审计 + task history） |

`apply` 请求体：`{"plan_token": "<dry-run 返回>", "confirm": true}`。

错误响应统一为 `{"detail": {"code", "message_key", "detail"}}`（`message_key` 供前端 i18n）：

| HTTP | `code` | 语义 |
|------|--------|------|
| 401 | — | 未登录（中间件） |
| 403 | — | 非 admin / 缺 CSRF（中间件/鉴权装饰器） |
| 404 | `op_not_found` | 未注册的 `op_id` |
| 409 | `plan_token_invalid` | 令牌不存在/已消费 |
| 409 | `plan_token_expired` | 超过 600s TTL |
| 409 | `plan_token_mismatch` | 令牌属于另一个 op |
| 409 | `plan_stale` | 令牌计划哈希与当前数据不一致（要求重新 dry-run） |
| 409 | `op_locked` | 同一 op 已有 apply 在执行 |
| 409 | `plan_conflict` | 单事务内 `rowcount!=1`（已回滚；并发写导致的计划失效） |
| 422 | `confirmation_required` | `confirm` 不为 true |
| 422 | `dry_run_unsupported` / `apply_not_supported` | op 契约不允许该动作 |
| 500 | `backup_failed` / `backup_unavailable` | 自动备份失败（未改库） |
| 500 | `apply_timeout` | SQL 超时（已回滚） |
| 500 | `apply_failed` / `dry_run_failed` / `database_unavailable` | 其他受控失败 |

## 五、观测

- **审计**（`audit_logs`）：`MAINTENANCE_OP_APPLY`（`outcome` = `applied` / `noop`）、
  `MAINTENANCE_OP_APPLY_FAILED`（`error_code`）；域审计 `DATA_RECONCILE_REPAIR`
  （detail 含完整计划，是回滚依据）。
- **任务执行历史**（`task_execution_history`）：`maintenance_op_dry_run` /
  `maintenance_op_apply`，`trigger=manual`，status `success` / `error`，`error_message` 由
  `task_history` 统一截断到 1000 字符；`/monitor/tasks` 可见（任务名已登记三语映射）。
- **不新增日志表**。

## 六、手动维护操作通知链路（0.247.0 加固）

> 背景：手动操作"结果通知"必须与定时路径同口径，否则生产验收拿不到级别证据
> （`auto_backup` 校验未通过应为 `error`）。演练本体在 `pilotstd/manager/backup_drill.py`，
> 端点包装在 `docker/api/maintenance.py`；本模块文档记录两边的通知契约。

### 取用口径（唯一入口）

`docker/api/maintenance.py::resolve_notification_mgr(mgr)`：公开属性 `mgr.notification_mgr` 优先，
回退 `mgr._core.notification_mgr`，两者皆无返回 None。

**禁止**在手动端点另写 `getattr(mgr, "notification_mgr", None)`：门面（`StandardManager`）靠
`BaseFacade._CORE_PROXY_WHITELIST` 代理该属性，门面重构或换成只暴露 `_core` 的适配层/替身时，
这类写法会**静默**得到 None，下游 `run_backup_drill` 的 `_send_notification` 直接 return，
表现为"报告已落盘、通知行零条"（成功与失败都无线索）。

### 各手动端点语义

| 端点 | 是否通知 | 口径 |
|------|----------|------|
| `POST /api/maintenance/backup-drill/run` | 是 | 复用 `auto_backup` 事件的 `mode=drill` 分支；`ok=false` → `error`、`ok=true` → `info`。与定时演练调用同一 `run_backup_drill`，通知载荷逐字段一致 |
| `POST /api/maintenance/ops/{op_id}/apply` | 否（审计 + 任务历史） | 维护操作框架的观测出口是包络/域审计与 `task_execution_history`；不新增群消息（避免"点一次按钮=一条群消息"） |
| `POST /api/monitor/data-reconcile/run` | 否（产品明确静默） | 端点 docstring 已声明"只返回结果、不额外发通知，避免噪声"；周巡检 cron 才汇总通知 |
| `POST /api/backup/create` | 否（仅审计） | 手动备份写 `BACKUP_CREATE` / `BACKUP_CREATE_FAILED` 审计；定时 `auto_backup` 才走通知链 |

### 验证

- API 层：`tests/test_api_backup_drill.py::TestResolveNotificationMgr`（公开属性优先 / `_core` 兜底 /
  都无返回 None / `StandardManager` 代理形态）与 `test_manual_drill_notifies_via_core_fallback`
  （断言 `send_event` 被调用且载荷 `mode=drill, success=False`）。
- 端到端：`tests/test_backup_drill.py::TestManualTriggerNotificationChain`（手动/定时载荷逐字段一致；
  临时库 + 真实 `NotificationManager` 落 `auto_backup` 且 `level=error` 的通知行）。

## 七、回滚手册（摘要）

1. **未 apply**：无需回滚；重新 dry-run 看计数即可。
2. **apply 失败**：单事务已 `ROLLBACK`，数据未变；按错误码处理（`plan_stale` → 重新 dry-run）。
3. **apply 成功但需回退**：用 `backup_file`（`<data>/backups/pilotstd_maintenance_data_repair_*.bak`）
   恢复；**先停写（维护窗口）**，再 `sqlite3 <db> ".restore '<backup>'"` 或停容器替换文件；
   WAL 模式下必须连 `-wal`/`-shm` 一起处理。逐步操作见
   `docs/ops/2026-11-30-maintenance-ops-runbook.md`。
4. **只回退单行**：按域审计 detail 的 `plans[].updates[]`（`old`/`new`/`row_id`）逐条反向 UPDATE，
   仍走单事务 + 审计。

## 八、遗留风险与后续扩展点

| 风险 | 现状 | 后续 |
|------|------|------|
| 令牌/单飞锁是**进程内**状态 | 单容器部署足够；多副本/多 worker 时令牌可能落到另一进程 → 409 `plan_token_invalid`；锁不跨进程 | 需要时改为 DB 表或文件锁（`<data>/maintenance/`），契约不变 |
| 进程重启丢失令牌 | dry-run 后重启 → apply 409，重新 dry-run 即可 | 同上，可与持久化令牌一起做 |
| `timeout_seconds` 只约束 SQL | Python 侧纯计算（名称归一）不受进度处理器约束 | 大库匹配可加游标分页或预算检查 |
| 备份文件**不自动清理** | 每次 apply 一个 `.bak`，与既有备份目录同策略 | 复用 `backup_retention` 清理规则（需评估是否纳入） |
| dry-run 观察项依赖时间窗口 | `announcement_matched_without_file` 用 30 天窗口/5000 行上限，与周巡检同口径 | 保持同源，改口径时同批改两处 |
| `data_repair` 的匹配规则仍是启发式 | 唯一候选才改指；无候选/多候选进 `unresolved` | 新类别按同一 contract 注册新 op，不动本 op |

**后续候选 op**（不在本批）：`vacuum_db`（已有 `/api/monitor/db-health/vacuum`）、
`backfill_missing_index`（需下载链配合，默认只观察）、`notification_log_purge`（已有 cron）。

## 九、相关文档

- 运行手册：`docs/ops/2026-11-30-maintenance-ops-runbook.md`
- 0.234 修复语义与生产取证：`docs/ops/2026-11-30-data-integrity-remediation.md`
- 周巡检（只报告侧）：`docs/architecture/modules/monitor.md`
- 门禁登记：`docs/governance/gates.md`（v2.67）
