# 0.274.22 任务包分析（2026-12-15）

## 1. 归属

| 项 | 归属 |
|---|---|
| 1 tag 可复现 | `.github/workflows/ci.yml`、`tests/test_ci_workflow_contract.py`、`docs/governance/gates.md`、`docs/governance/README.md`、`docs/ci-lessons.md` |
| 2 P2-24 副本库 apply+rollback 实跑 | `scripts/ops/verify_restore_copy.py`（新增，可选）、`docs/records/2026-12-15-p2-24-restore-copy-evidence.md`、`docs/governance/ISSUE_LEDGER.md` |
| 3 P2-25 retention 调度实跑 | 只读生产 `audit_logs`/表计数/`Y:\standards\_quarantine`，`docs/governance/ISSUE_LEDGER.md`；不改代码 |
| 4 六个守护检查 | `pilotstd/monitor/guard_checks.py`（新增）、`pilotstd/monitor/data_reconcile.py`、`docker/api/monitor.py`、`tests/`、`docs/architecture/modules/monitor.md` |
| 5 下一轮盘点计划 | `docs/plans/2026-12-15-next-audit-plan.md`（六维计划，只出计划不动手） |

## 2. 改动面与冲突

- CI 只改 `docker`/`exe` 两个既有 job 的 `if`；不动 job 名、不动必需 check 名。
- 六个检查放在新模块，避免把 `data_reconcile.py` 推过 G-010 400 行；报告新增 `guard_checks` 字段，不改 DB schema。
- 生产数据动作仍是 `0.274.21` 已部署的 maintenance ops；本轮不改生产代码路径。
- 0.274.22 发版前先等 retention 调度器在 21:28 +08 自动跑一次（生产 `data_reconcile` cron 当前关闭，报告用 admin `preview`/手动 `run` 验证）。

## 3. 顺序与关键路径

1. 修 CI job 条件并补 CI 契约测试。
2. 写 P2-24 副本库脚本，下载/复制生产备份到 `C:\Temp`，跑 apply + rollback，记录指纹/审计/回滚后一致。
3. 等 21:28 retention 调度结果，记录删除数、审计 id、二次执行幂等。
4. 实现六个 guard checks 并接入报告/API，跑单元与 API 测试。
5. 写六维盘点计划（只出计划）。
6. 版本 0.274.22/CHANGELOG/台账；发 PR、合并、等 main CI/Release/镜像；用户部署后复验 drift/6 项有数/tag-digest 稳定。

## 4. 验收

- CI：发版后 docs-only 合并的 main run 中 `docker`/`exe` 必须 skipped，tag `v0.274.22` 仍指向版本提交，镜像 digest 不变。
- P2-24：副本库实际 `restore_backup` 成功改变数据，再用安全备份实际恢复回原状态；记录 sha/行数/审计。
- P2-25：调度器 `retention_cleanup` 成功记录一次；输出各组删除数、审计 id；再跑一次为 0 删除、无新审计（幂等）。
- 六个检查：`/api/monitor/data-reconcile/report` 或 preview 返回 6 项数值；单测覆盖正反例。
- 部署后：`/api/health` 0.274.22、drift 仍 0、6 项有数、tag 与镜像 digest 稳定一致。
