# 0.274.22 部署与验收（2026-12-15）

> 部署由用户执行；本文件只定义部署后的只读验收与证据回填。

## 1. 部署前

- 确认 0.274.22 已发布：main run success、tag `v0.274.22`、Release 资产与镜像已推。
- 发版提交后，main 上任何 docs-only 合并的 run 必须满足：
  - `version` job 成功；
  - `docker`、`exe` job 为 **skipped**；
  - 镜像 tag `v0.274.22` 的 digest 与发版时记录一致。

## 2. 部署后只读验收

1. `GET /api/health`：版本为 0.274.22 对应 commit、`schema_version=91`。
2. `GET /api/monitor/data-reconcile/preview`：
   - `drift_total=0`、`severity=ok`；
   - `guard_checks` 恰有 6 项，均有 `value`：
     `quarantine_growth` / `attachment_consistency` / `directory_wow` /
     `backup_age` / `cache_expiry` / `external_terminal`。
   - 生产配置当前 `monitor.data_reconcile.enabled=false`，所以用 preview/手动 run 取数；
     如需周报自动更新，由用户决定是否在设置中开启。
3. 备份演练：`ok=true`（既有入口 `POST /api/maintenance/backup-drill/run`）。
4. 库根/索引：根直接文件 0、活跃根索引 0、`drift_total=0`（沿用 0.274.21 数据动作终态）。

## 3. 证据回填

- 发布/镜像 digest/发版后 docs-only run 的 docker/exe skipped → `docs/records/2026-12-15-027422-release-evidence.md`；
- 六项 guard checks 的实际数值 → 同记录 + `ISSUE_LEDGER`；
- P2-24 副本库 apply+rollback → `docs/records/2026-12-15-p2-24-restore-copy-evidence.md`；
- P2-25 retention 调度结果 → `docs/records/2026-12-15-p2-25-retention-scheduler-evidence.md`；
- 六维盘点计划 → `docs/plans/2026-12-15-next-audit-plan.md`（待用户审阅，不执行）。
