# 名称回填运维收口：手动历史 / 分部族名 / 脏数据清洗（v0.267.0 / 迁移 v84）

> 适用：生产 `v0.267.0`（schema **84**）。本批只做用户拍板三件事：
> **A 手动触发任务历史必须落库**、**B 分部族名回填（不写「第1部分…」到基号行）**、
> **C `standard_validity` 3 条脏数据清洗（先 dry-run，用户批准后 apply）**。
> **执行状态（2026-12-06 09:37）**：C 已签字执行（`planned_deletes=3`、`applied_rows=3`、1196→1193；备份 `pilotstd_maintenance_standard_validity_dirty_cleanup_20261206_093735.bak`；`audit_log_id=12668`；复验 planned=0、三 id 查无），见 `docs/ops/2026-12-06-nas-recovery-verification.md` §三。本 runbook 其余步骤保留为复验/回滚依据。
> 关联文档：`docs/architecture.md`「名称回填运维收口」、`docs/architecture/modules/core.md`、
> `docs/architecture/modules/maintenance.md`、`docs/onboarding/08-known-boundaries.md`、
> `docs/onboarding/26-fix-dossiers.md` D-22/D-23、`docs/onboarding/27-implementation-log.md`。
>
> **红线**：不手工 UPDATE 生产库；C 的 apply 只在用户批准 dry-run 计划后、维护窗口内执行
> （带 `plan_token` + `confirm=true`，框架自动备份 + 审计）。

## 0. 上线后版本与 schema 校验（只读）

```bash
curl -s http://<host>:9028/api/health
# 期望：version=0.267.0、schema_version=84
docker exec <container> sh -lc "sqlite3 -readonly /app/data/pilotstd.db \
  \"SELECT MAX(version) FROM _schema_version;\""
# 期望：84
```

## 1. A 项：手动触发必须落 `task_execution_history`

### 验证步骤

1. 触发一轮（admin + CSRF；后台单飞，立即返回）：

```bash
curl -s -X POST http://<host>:9028/api/validity/name-backfill/run \
  -b cookies.txt -H "X-CSRF-Token: <token>" -H 'Content-Type: application/json' -d '{}'
# 期望：{"started": true, "reason": ""}；已有一轮在跑时 {"started": false, "reason": "already_running"}
```

2. 等一轮跑完（按空名行数约 1~8 分钟），查任务历史：

```bash
docker exec <container> sh -lc "sqlite3 -readonly /app/data/pilotstd.db \
  \"SELECT id, started_at, status, trigger, processed_count, succeeded_count, failed_count, skipped_count, summary
      FROM task_execution_history WHERE task_name='validity_name_backfill'
      ORDER BY id DESC LIMIT 3;\""
```

**判据**：
- 出现 `trigger='manual'` 的新行；counts/summary 与 cron 行同口径（`processed == succeeded+failed+skipped`）；
- 若写库失败，容器日志必须有 `ERROR ... task_execution_history write FAILED` 或
  `task execution history NOT persisted in db`，且 `<data_dir>/task_history_spool.jsonl` 出现记录
  （spool 会在下一次成功写入/手动触发时自动补写回库，不丢行）。

```bash
docker exec <container> sh -lc "tail -5 /app/data/task_history_spool.jsonl 2>/dev/null || true"
docker logs <container> 2>&1 | grep -E "task_execution_history write FAILED|NOT persisted" | tail -5
```

### 回滚

回退 `pilotstd/core/task_status.py`、`pilotstd/core/task_history.py`、新增
`task_history_fallback.py`、`docker/name_backfill_trigger.py` 即可；`task_history_spool.jsonl`
只含待补写的执行历史行（不是业务数据），可人工删除；无 schema 变更。

## 2. B 项：分部族名回填（迁移 v84）

### 行为契约

- 空名行基号查询 not_found 后，**仅当**「基号无 part + 代号属语义白名单
  （GB/GB/T/GB/Z/HG/T/SH/T/JB/T/SY/T/NB/SH/T/YB/T/AQ/T）」时，试**唯一** `.1` 候选
  （如 `GB/T 713-2023` → `GB/T 713.1-2023`）；不试 `.2/.3/...`，非白名单代号不发请求。
- 命中后从返回名称剥离尾部「第N部分…」得**族名**，写 `std_name` 并写
  `std_name_source='sub_part_inferred'`；**绝不**把「第1部分…」名称写到基号行。
- 命中但名称无部分后缀 ⇒ 不写，任务统计 `reason_codes.sub_part_name_unresolvable`；
  候选未命中 ⇒ 任务统计 `reason_codes.index_missing_part`；两者进任务摘要
  （`task_run.summary.name_backfill_reasons`），日志 `有效性名称回填完成 ... part_inferred=.. reason_codes=..`。

### 验证

```bash
# ① 族名 + 来源标记（知识：只应有族名，不含「第1部分」）
docker exec <container> sh -lc "sqlite3 -readonly /app/data/pilotstd.db \
  \"SELECT standard_number, std_name, std_name_source FROM standard_validity
     WHERE std_name_source='sub_part_inferred' ORDER BY standard_number;\""
# ② 任务统计里的原因码（摘要/日志）
docker exec <container> sh -lc "sqlite3 -readonly /app/data/pilotstd.db \
  \"SELECT started_at, summary FROM task_execution_history
     WHERE task_name='validity_name_backfill' ORDER BY id DESC LIMIT 3;\""
docker logs <container> 2>&1 | grep "有效性名称回填完成" | tail -3
```

**判据**：`GB/T 713-2023`/`GB/T 985-2008` 类行 `std_name` 为族名（非「第1部分…」）、
`std_name_source='sub_part_inferred'`；`GB/T 713-2025`（站点未收录 `.1-2025`）不写并计入
`index_missing_part`；没有后缀的命中行不写并计入 `sub_part_name_unresolvable`。

### 回滚（只回滚本机制写入的族名，不动人工/其它来源）

```sql
UPDATE standard_validity
   SET std_name='', std_name_source=''
 WHERE std_name_source='sub_part_inferred';
```

代码回退：`pilotstd/core/validity_part_family.py`、`validity_name_backfill.py`、
`validity_checker_support.py`（source 参数）、迁移 v84（保留列无副作用，SQLite 旧版本不支持
`DROP COLUMN`，不回退列）。

## 3. C 项：`standard_validity` 脏数据清洗（维护 op，先 dry-run 后批准）

### 3.1 已知目标（生产 3 条）

| id（生产需以 dry-run 返回为准） | 原值 | 模式 | 动作 |
|---|---|---|---|
| — | `" 19001-2020"`（前导空格 + 代号缺失） | `dirty_whitespace` | `delete_row` |
| — | `WORD 3503-2017` | `dirty_word_prefix` | `delete_row` |
| — | `WORD 3543-2017` | `dirty_word_prefix` | `delete_row` |

> 本仓本地 dry-run（真实迁移库 + 生产同值样本，id 为本地夹具 id，生产 id 以线上 dry-run 为准）：

```json
{
  "plan_hash": "c39c37a78ccf50be11dc373d903d2b3d03ce9783f45ceeeee74dabe37bdbb9d6",
  "counts": {
    "planned_deletes": 3, "planned_updates": 3, "scanned": 8, "clean": 5,
    "by_pattern": {"dirty_whitespace": 1, "dirty_word_prefix": 2}
  },
  "items": [
    {"id": 1, "standard_number": " 19001-2020", "pattern": "dirty_whitespace", "action": "delete_row"},
    {"id": 2, "standard_number": "WORD 3503-2017", "pattern": "dirty_word_prefix", "action": "delete_row"},
    {"id": 3, "standard_number": "WORD 3543-2017", "pattern": "dirty_word_prefix", "action": "delete_row"}
  ],
  "items_truncated": false
}
```

### 3.2 dry-run（只读，不写库；**必须先把此结果给用户批准**）

```bash
curl -s -X POST http://<host>:9028/api/maintenance/ops/standard_validity_dirty_cleanup/dry-run \
  -b cookies.txt -H "X-CSRF-Token: <token>" -H 'Content-Type: application/json' -d '{}' > dryrun.json
```

响应含：`op_id`、`plan_hash`、`plan_token`（一次性 + TTL 600s）、`counts`（`planned_deletes` /
`scanned` / `clean` / `by_pattern`）、`items[]`（`id/原值/模式/动作`）。

**批准判据**（逐条核对）：
- `items[]` 恰为上述 3 条脏值，`action` 均为 `delete_row`；
- `counts.clean == scanned - 3`（正常标准号零命中，证明不误伤）；
- 任何非预期行出现 ⇒ **不 apply**，回报用户。

### 3.3 apply（用户批准后，维护窗口内执行）

```bash
curl -s -X POST http://<host>:9028/api/maintenance/ops/standard_validity_dirty_cleanup/apply \
  -b cookies.txt -H "X-CSRF-Token: <token>" -H 'Content-Type: application/json' \
  -d '{"plan_token": "<dryrun 返回的 plan_token>", "confirm": true}' > apply.json
```

框架行为：重算计划比对 `plan_hash`（不一致 → 409 `plan_stale`，需重新 dry-run）→ 单飞锁 →
`Database.backup()` 自动备份 → 单事务 `BEGIN IMMEDIATE` 内**再重算一次计划**并逐行
`DELETE ... WHERE id=? AND standard_number=?`（`rowcount==1`，否则整体回滚）→ 域审计
`STANDARD_VALIDITY_DIRTY_CLEANUP` 与 DELETE 同事务 → 包络审计 `MAINTENANCE_OP_APPLY`。
返回 `applied_rows=3`、`audit_log_id`、`backup_file`、`after.counts.planned_deletes=0`。

### 3.4 验证 / 幂等

```bash
curl -s -X POST http://<host>:9028/api/maintenance/ops/standard_validity_dirty_cleanup/dry-run \
  -b cookies.txt -H "X-CSRF-Token: <token>" -d '{}'
# 期望：planned_deletes=0（已收敛）
docker exec <container> sh -lc "sqlite3 -readonly /app/data/pilotstd.db \
  \"SELECT COUNT(*) FROM standard_validity WHERE standard_number IN
     (' 19001-2020','WORD 3503-2017','WORD 3543-2017');\""
# 期望：0
docker exec <container> sh -lc "sqlite3 -readonly /app/data/pilotstd.db \
  \"SELECT action, resource, datetime(created_at) FROM audit_logs
     WHERE action='STANDARD_VALIDITY_DIRTY_CLEANUP' ORDER BY id DESC LIMIT 1;\""
```

### 3.5 回滚

- **首选**：用 apply 响应 `backup_file`（`<data>/backups/...`）在维护窗口停服替换库文件
  （同框架既有流程，替换前再备份一次当前库）；
- **单行级**：域审计 detail 只存 `plan_hash`/`counts`，不含行明细；3 行原值见本文档 §3.1 表格，
  如需恢复可在维护窗口内单事务 `INSERT` 回 `standard_validity`（`status='未知'`、`std_name=''`），
  同批写审计；**不手工改其它表**。

## 4. 验收清单

- [ ] `/api/health`：version=`0.267.0`、schema_version=`84`
- [ ] 手动触发后 `task_execution_history` 出现 `trigger='manual'` 行（A）
- [ ] 分部族名行 `std_name` 无「第N部分」后缀且有 `std_name_source='sub_part_inferred'`（B）
- [ ] 回填任务摘要含 `index_missing_part` / `sub_part_name_unresolvable` 计数（B，非静默）
- [ ] C dry-run 只列 3 条已知脏值、`clean` 计数证明不误伤；**用户批准后**才 apply
- [ ] apply 返回 `backup_file` + `audit_log_id`；再 dry-run 为 0（幂等）
