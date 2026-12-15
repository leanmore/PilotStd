# 0.274.22 发版与部署验收（2026-12-15）

## 1. 发布与部署

- main run：`49554092100`，conclusion=success，head commit
  `d3db3e8f73840c0ae3e8b74aded744f08302a9a2`（PR #217 合并）。
- tag：`v0.274.22` → `d3db3e8f73840c0ae3e8b74aded744f08302a9a2`。
- Release：`https://github.com/leanmore/PilotStd/releases/tag/v0.274.22`，
  资产 `PilotStd-v0.274.22-win64.zip`（217,222,279 字节）。
- 镜像：`ghcr.io/leanmore/pilotstd:v0.274.22` digest
  `sha256:5355a9fa8d6921701c26a6a40a72bffe21d0ebbce365e1a6523071fb62a63580`
  （docker job `152588433394` success；同 digest 也对应 `latest` 与 commit SHA tag）。
- **部署状态：已由用户部署（2026-12-15）**。用户独立核实并执行岗复核：
  `/api/health` `version=d3db3e8f73840c0ae3e8b74aded744f08302a9a2`、schema 91、
  `drift_total=0`。

## 2. 六项守护检查首次真实出数

`GET /api/monitor/data-reconcile/preview`（生产，只读）：

| 检查 | 状态 | 数值 |
|---|---|---|
| quarantine_growth | ok | 0 文件 / 0 字节 / 7 天新增 0 |
| directory_wow | ok | 2677 文件 / 242 目录 / 47 顶层 / 7 天新增 34 |
| external_terminal | ok | 0 文件 / 0 字节 / 已登记 0 |
| attachment_consistency | warning | 1503 文件（612 附件 + 891 HTML）；引用 401；缺失 0；孤儿 211 |
| backup_age | warning | 最新 `pilotstd_maintenance_attachment_url_backfill_20261214_213508.bak`；用户核实 24.86h、执行岗复核 24.89h；阈值 24h |
| cache_expiry | warning | 总数 1182；过期 1057；stale 1057；TTL 30 天 |

生产 `monitor.data_reconcile.enabled=false`，以上用只读 preview 取数，未改生产配置。

## 3. 三个 warning 的处置

### 3.1 备份年龄（24.86h）

- 调度器存在 `auto_backup`：cron `0 3 * * 0`，上次成功任务 id `192960`，
  开始 `2026-12-13T19:00:00Z`（= 2026-12-14 03:00 +08），备份文件
  `pilotstd_20261214_030000.bak`；下次 `2026-12-21 03:00 +08`（调度器于 2026-12-15
  部署重启后重新计算）。**没有漏跑**。
- 当前最新 `pilotstd_*` 文件是 12-14 21:35 的维护备份，不是定时备份；24h 阈值小于
  `auto_backup` 的周周期，因此每周内会误报。处置：不直接改阈值消警；纳入下一版
  `backup_age` 口径修复（按 `auto_backup` 调度周期/是否漏跑判定），本轮不补跑、不改生产。
- 证据：`/api/scheduler/status`、`task_execution_history`、`/api/backups` 只读查询。

### 3.2 缓存过期（1057）

- 1057 条全部 `data_state='stale'`；`standard_info_cache` 的 `source_version` 均为空
  （历史行），`data_source_versions.file_index` 最近版本为
  `2026-12-02T14:06:48Z`；stale 行 `cached_at` 最晚为 `2026-12-02 04:00 +08`，而 valid/fresh
  行均在 22:06 +08 之后。符合版本更新后批量标 stale 的口径，不是异常写入。
- 守护脚本的 `expired=stale` 是当前“stale 即计入 expired”的口径；本轮不清理、不改阈值。

### 3.3 附件孤儿（211）

- 1503 文件 = 891 HTML + 612 非 HTML；612 中 201 个 `.bin` + 10 个未匹配为已知孤儿，
  引用 401、缺失 0；按用户确认属预期，不处理。

## 4. 本版内容回顾

- P2-33：`docker`/`exe` 仅当 `needs.version.outputs.bumped == 'true'` 运行。docs-only
  合并的 skipped 与镜像 digest 稳定性由本次配套 docs-only 证据 PR 首次实测。
- P2-24：恢复预检/校验改用 `_schema_version`（生产 `PRAGMA user_version` 恒 0）；副本库
  apply+rollback 与强制审计失败自动回滚实跑通过；生产 restore apply 未执行。
  证据：[2026-12-15-p2-24-restore-copy-evidence.md](2026-12-15-p2-24-restore-copy-evidence.md)。
- P2-25：生产 2026-12-15 21:28 调度实跑（任务 201198/201200 success）：4 隔离区文件 +
  121 `query_metrics` + 257 `notification_log`（audit `16686`/`16688`/`16689`/`16690`/
  `16691`/`16692`），副本二次执行 0 删除、0 新审计。
  证据：[2026-12-15-p2-25-retention-scheduler-evidence.md](2026-12-15-p2-25-retention-scheduler-evidence.md)。
- P2-34：巡检报表 schema 2 增六项 `guard_checks`；本记录 §2 为首次生产数值。
- 六维盘点计划（用户已批准）：`docs/plans/2026-12-15-next-audit-plan.md`，按安全+并发先做、
  每维停审执行。
