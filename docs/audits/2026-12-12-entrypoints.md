# 入口清单（W1/W2，2026-12-12）

> 方向已改为“写入口”，不追 `db.execute`。本文只记录入口与一层写入；矩阵 W3 在入口→表映射完成前不填结论。

## W1 五类入口计数

| 类 | 数量 | 证据 |
|---|---:|---|
| HTTP 非 GET 路由 | **84** | AST 扫 `docker/api/*.py` + `docker/auth.py`；总路由 179 |
| 调度器 job | **12** | `docker/scheduler.py:366-389` + `notification_cleanup`/`retention_cleanup` |
| 维护 op | **7** | `maintenance_ops.list_op_views()` |
| `scripts/ops/*` | **17** | 目录枚举（排除 `_probe_common.py`/`__init__.py`） |
| Win worker/handler | **10 + 36** | `pilotstd/ui/workers/*.py` + `pilotstd/ui/core/handlers/*.py` |

HTTP 方法分布：`POST 63 / PUT 15 / DELETE 5 / PATCH 1`。  
HTTP 域 34 个；主要域：`notification 10`、`monitor 8`、`maintenance 6`、`tasks 5`、`user 4`、`validity 4`。

## 调度器 job（12）

`auto_scan`、`auto_announce`、`auto_backup`、`backup_drill`、`date_reminder`、
`auto_archive_retry`、`auto_health_check`、`data_reconcile`、`data_reconcile_daily`、
`notification_cleanup`、`retention_cleanup`、`validity_check`。

## 维护 op（7）

`archive_baseline_backfill`、`data_repair`、`pending_resolve_local`、`root_consistency`、
`root_consistency_repair`、`root_relocation`、`standard_validity_dirty_cleanup`。

## scripts/ops（17）

`backup_drill.py`、`capture_adapter_fixtures.py`、`convert_capability_measurements.py`、
`data_reconcile.py`、`data_reconcile_repair.py`、`defense_probe.py`、
`measure_adapter_capabilities.py`、`probe_all.py`、`probe_batch1.py`、
`probe_credentials.py`、`probe_db_counts.py`、`probe_health.py`、`probe_pending_paths.py`、
`probe_v0207.py`、`repair_27414.py`、`run_capability_measurement_round.py`、
`smoke_aggregate_online.py`。

## W2 域（由路由前缀/模块/任务名自带，不归纳“其他”）

`announce`、`query`、`download`、`archive`、`favorites`、`tasks`、`monitor`、
`maintenance`、`settings/config`、`users/auth`、`notification`、`validity`。

共 **12 域**；每域的真实动作需从入口一层写入映射后确定，预计 30~50 行。

## 未完成

- 84 条 HTTP 路由逐条“写哪些表/文件”的一层映射尚未落表；
- 12 域×真实动作的 4 项结论（跨表一致/引用可信/可观测/可回滚）尚未填；
- 因此 W3 矩阵未开始，不伪造“有/无”。
