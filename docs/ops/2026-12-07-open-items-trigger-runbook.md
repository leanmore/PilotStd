# 未结触发项运行手册（2026-12-07）

> 用途：#13/#15/#16 出现时按本手册**只读取证**，不猜、不造数据；证据落总账
> `docs/plans/2026-12-07-open-items-ledger.md`。所有 SQL 通过生产 `/query`（只读）执行。

## #13 D-03 新失败样本（下一次真实下载失败后 48h 内）

触发判据：`pipeline_items` 出现 `status='failed'` 且 `updated_at >= <总账创建时间>`
（当前基线 `2026-12-07T00:00:00`）。

```sql
SELECT id, run_id, standard_number, stage, status, reason_code, reason, updated_at
FROM pipeline_items
WHERE status='failed' AND updated_at >= '2026-12-07T00:00:00'
ORDER BY id DESC LIMIT 20;
```

完成判据：抽样行 `reason_code` 非空；把 `id/run_id/reason_code/reason` 贴总账 J 节。
若 `reason_code` 为空，按缺陷处理并记录，不写“已观察”。

## #15 cron↔cron 真重叠（自然出现时）

触发判据：同一 `task_name`、`trigger='cron'` 的两条记录，后一条 `started_at`
早于前一条 `finished_at`（即执行时间窗重叠），且不是单飞锁 skipped 行。

```sql
SELECT a.task_name, a.id AS first_id, b.id AS later_id,
       a.started_at AS first_start, a.finished_at AS first_end,
       b.started_at AS later_start, b.finished_at AS later_end
FROM task_execution_history a
JOIN task_execution_history b
  ON b.task_name = a.task_name AND b.trigger='cron' AND a.trigger='cron'
 AND b.id > a.id AND b.started_at < a.finished_at
WHERE a.started_at >= '2026-12-07T00:00:00'
ORDER BY b.id DESC LIMIT 20;
```

完成判据：贴两行历史；后到者应为 `skipped / reason_code=locked`。若出现真并发，
按缺陷修复（单飞锁没覆盖/绕过路径），不把 `skipped` 当成“已解决”。

## #16 单飞锁多副本（一旦跑多副本）

触发判据：同时存在两个 app 进程/副本（或容器编排 replicas>1）。

```bash
# 容器内（只读）
ps -ef | grep -E 'uvicorn|docker.app' | grep -v grep
# 或从编排层
docker compose ps --format json
```

完成判据：锁跨进程生效（同任务后到者 `skipped/locked`，不会两个副本同时写）；
仅进程内锁时明确登记为边界，不宣称已解决。

## 记录规则

- 每次触发只读取证后更新总账 J 节（时间/命令/结果/结论）；
- 有代码修复则同批测试/门禁，不把“观测到”写成“已修复”；
- 不造 cron↔cron、不人为制造失败、不写生产库。
