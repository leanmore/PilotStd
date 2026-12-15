# P2-25 retention 调度器实跑证据（2026-12-15）

> 生产 0.274.21 已部署；调度器 `retention_cleanup` 与 `notification_cleanup` 各有 24h
> interval，部署后首次运行时间 2026-12-15 21:28:13 +08。只读采集结果，不改生产配置。

## 1. 调度器执行

| 任务 | task_execution_history id | 开始（UTC） | 结束（UTC） | 结果 |
|---|---:|---|---|---|
| retention_cleanup | 201198 | 2026-12-15T13:28:13.397264+00:00 | 13:28:13.705158+00:00 | success（307ms） |
| notification_cleanup | 201200 | 2026-12-15T13:28:13.396641+00:00 | 13:28:13.758753+00:00 | success（362ms） |

下一次运行时间显示为 2026-12-16 21:28:13 +08。

## 2. 删除数与审计

| 组/动作 | 审计 id | 删除数 | 备注 |
|---|---:|---:|---|
| `RETENTION_QUARANTINE_PURGE` | 16686 / 16688 / 16689 / 16690 | 4 个文件 | 3 个 `root_consistency` 到期 PDF + 0 字节 `NB 47065.1-2018…`；隔离区复检文件数 0 |
| `RETENTION_QUERY_METRICS` | 16691 | 121 行 | 导出 `/app/data/_quarantine/retention/20261215/db/query_metrics_1797341293642941578.json`；query_metrics 911 → 790 |
| `NOTIFICATION_LOG_CLEANUP` | 16692 | 257 行 | notification_log 1309 → 1052（30 天） |
| `RETENTION_BATCH_STATE` | — | 0 行 | batch_state 268 不变 |
| 公告附件 / audit_logs+pipeline_runs / validity_log | — | 0 | 未达到触发条件；无 `RETENTION_CLEANUP` 审计 |

合计可计删除：**4 文件 + 121 行 + 257 行 = 382 项**（其中数据库行 378 行）。
生产配置 `retention` 段为空，按默认值 `quarantine_days=90`、`query_metrics_days=90`、
`batch_state_days=180`、`announcement_max_gb=5`、`announcement_min_free_ratio=0.2` 执行。

## 3. 二次执行幂等

生产调度后，取生产 DB 只读副本（含 WAL）与空 `_quarantine` 副本，在本地副本上重复执行同一套
清理函数两次（`cleanup_audit_pipeline` + `run_retention_groups` + `cleanup_notification_logs`）：

- 两次均 `would_delete=0`、`deleted=0`、`audit_delta=0`；
- `query_metrics=790`、`batch_state=268`、`notification_log=1052` 均不变；
- `announcement_attachments` 在副本上 `no_attachments` 跳过（未把生产附件目录复制到副本）。

脚本 `C:\Temp\simulate_retention_postrun.py`，结果 `C:\Temp\retention_postrun_out.json`。
这是对生产结果副本的幂等验证；未再对生产写第二次。

## 4. 与 0.274.21 的关系

`retention_groups`、`retention_attachments`、`scheduler._cleanup_retention` 代码已在 0.274.21；
0.274.22 仅补了隔离区只读文件删除前清写位的兜底（本次生产 Linux 文件实际均成功删除），
并把这组调度结果写入台账。证据记录路径：
`docs/records/2026-12-15-p2-25-retention-scheduler-evidence.md`。
