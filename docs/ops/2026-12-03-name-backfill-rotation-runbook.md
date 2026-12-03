# 有效性名称回填轮转上线与运维（v0.261.0 / 迁移 v83）

> 状态：**代码待发布**（本地分支 `fix/name-backfill-rotation`，未建 PR、未合并、未部署）。
> 依据：生产 `task_execution_history` 实证 2026-12-03（v0.259.0）。
> 相关：实施记录 `../onboarding/27-implementation-log.md`、排障手册 `../onboarding/29-ops-troubleshooting-guide.md` §五。

## 1. 修复的问题

v0.259.0 起 `validity_name_backfill` 连续三轮（00:47 / 02:21 / 05:29 UTC）都是
`processed_count=50, succeeded_count=0, failed_count=0, skipped_count=50`、耗时约 7 分钟/轮。
原因是选行只按 `last_checked_at ASC NULLS FIRST, created_at ASC`，**只有查到名称才出队**：
队头 50 条旧行 L2 查不到名称 → 每轮重复同一批，生产 364 条空名行永远轮不到（队头饥饿）。

v0.261.0：`standard_validity` 增 `name_backfill_attempted_at`（迁移 v83），每条尝试后推进；
选行先取「从未尝试」的行，全部试过一轮后才按最久未尝试优先重试。

## 2. 上线后先确认（只读）

```bash
# ① 版本与 schema（期望 version 0.260.x、schema_version 83）
curl -s http://<host>:9028/api/health

# ② 轮转列存在
docker exec <container> sh -lc "sqlite3 -readonly /app/data/pilotstd.db \
  \"PRAGMA table_info(standard_validity);\"" | grep name_backfill_attempted_at
```

## 3. 观察轮转是否生效（每轮 6h）

```bash
# 最近若干轮任务历史：新口径 succeeded=found、failed=failed、skipped=missing（严格守恒）
docker exec <container> sh -lc "sqlite3 -readonly /app/data/pilotstd.db \
  \"SELECT started_at, status, processed_count, succeeded_count, failed_count, skipped_count, summary
      FROM task_execution_history WHERE task_name='validity_name_backfill'
      ORDER BY id DESC LIMIT 8;\""
```

- **生效判据**：连续多轮 `succeeded_count=0` 正常（L2 无名称属预期），但每轮处理的不是同一批、
  `summary` 里「剩余」不再卡在同一个数、且首轮循环内 `never_attempted` 持续下降。
- **未生效判据**：`schema_version` 仍 < 83，或每轮仍是同一批标准号（回滚/部署未生效）。

```bash
# 轮转进度：从未尝试 / 已尝试 / 仍空名
docker exec <container> sh -lc "sqlite3 -readonly /app/data/pilotstd.db \
  \"SELECT COUNT(*) AS empty_total,
          SUM(name_backfill_attempted_at IS NULL) AS never_attempted,
          SUM(name_backfill_attempted_at IS NOT NULL) AS attempted
     FROM standard_validity WHERE COALESCE(std_name,'')='';\""
```

## 4. 预期收敛

生产 364 条空名行按 `validity.name_backfill_limit=50` + `interval_hours=6` 估算：
**≈8 轮 ≈ 2 天**走完首轮循环，之后进入重试轮；补名比例取决于 L2 命中率，属待观察项。
任务历史 `succeeded_count` 为真实补名数，不要再用「全部成功/全是跳过」判断效果。

## 5. 手动触发一轮（需要运维窗口）

```bash
# dry-run：只读，不写 std_name、不推进 attempted_at
docker exec <container> python -c "from docker.scheduler import _get_db; from docker.manager import get_manager; from pilotstd.core.validity_name_backfill import backfill_missing_names as b; m=get_manager(); print(b(_get_db(), query_engine=m.query_engine, limit=50, dry_run=True))"

# 真跑：只补名 + 推进 attempted_at（只填空、不覆盖人工名、不发通知）
docker exec <container> python -c "from docker.scheduler import _get_db; from docker.manager import get_manager; from pilotstd.core.validity_name_backfill import backfill_missing_names as b; m=get_manager(); print(b(_get_db(), query_engine=m.query_engine, limit=50))"
```

## 6. 回滚

- **安全回滚 = 回退代码**：旧代码不读 `name_backfill_attempted_at`，新列保留无害
  （`NULL` 等价「从未尝试」）；无需改数据。
- **不要删列**：SQLite 旧版本不支持 `DROP COLUMN`，删列需重建表且有数据风险。
- 回退后 `validity_name_backfill` 会恢复旧的「队头重复处理」行为，但不会损坏数据；
  若需暂时止血，可把 `validity.name_backfill_enabled` 置 `false`（调度器重启后不再注册）。
