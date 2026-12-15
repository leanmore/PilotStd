# P2-24 副本库恢复 apply + rollback 实跑证据（2026-12-15）

> 只操作本地副本，不写生产库；生产 `restore_apply` 未执行（破坏性动作）。

## 1. 副本与来源

- 当前副本：从生产只读复制的 `pilotstd.db` + WAL/SHM（2026-12-15 19:22 +08 左右），
  路径 `C:\Temp\p2_24_restore_copy_live2_20261215\pilotstd.db`。
- 恢复目标：`pilotstd_20261214_030000.bak`，sha256
  `beb13986751d97654a4d74987d32d23bb7379bbe02acb05c9813db561632186f`，
  schema `91`（`_schema_version` 最大值）。
- 实际恢复使用 `pilotstd.manager.backup_restore.preflight` +
  `restore_backup`；脚本 `C:\Temp\verify_restore_copy.py`，结果 JSON
  `C:\Temp\p2_24_restore_copy_live2_20261215\restore_copy_report.json`。

## 2. 实跑过程与关键数字

| 阶段 | root file_index | root doc_index active | attachment_url filled | doc_index active | schema | audit_logs |
|---|---:|---:|---:|---:|---:|---:|
| 当前副本（before） | 0 | 0 | 401 | 1391 | 91 | 16626 |
| restore 旧备份 apply 后 | 27 | 873 | 0 | 1392 | 91 | 15759 |
| 用 apply 产生的安全备份 rollback 后 | 0 | 0 | 401 | 1391 | 91 | 16627 |

- apply 产生安全备份 `pilotstd_prerestore_20261215_192445.bak`（sha256
  `933eb7aefbc9b929c96920363fd8ce2e2519299b0e547d4239f3d26de40855f9`），
  audit `15759`，耗时 28,638ms。
- rollback 使用该安全备份，审计 `16627`，耗时 28,136ms；回滚后业务计数与 before 完全一致，
  audit_logs 只多本次回滚审计 1 条。
- 判定：`apply_root_changed_to_900=true`、`apply_attachment_url_changed_to_0=true`、
  `rollback_business_matches_before=true`。

## 3. 本轮同时修复的恢复安全缺口

实跑发现 `PRAGMA user_version` 在生产库为 **0**（应用 schema 实际存于 `_schema_version`）。
旧 P2-24 预检/校验只比较 `user_version`，因此无法识别真正的 schema 不一致。

0.274.22 已修：
- `backup_drill.probe_metadata` 增加 `schema_version = MAX(_schema_version)`；
- `_metadata_problems` 比较 `schema_version`；
- `backup_restore_preflight` 用 `schema_version` 判备份/当前库版本一致；
- `backup_restore._verify_file` 按 `schema_version` 校验恢复结果；
- 新增 `test_preflight_rejects_schema_version_mismatch` 等回归；
  备份恢复/演练/鉴权相关 57 例通过。

## 4. 结论

副本库上已真实跑通 **apply → rollback**（通过生产恢复入口），rollback 后业务数据与当前副本一致；
生产库未受影响，生产恢复入口的 `apply` 仍未执行。生产 `backup_drill` 的前一次实跑证据见
`docs/records/2026-12-14-027421-release-evidence.md` §6.4。

## 5. 强制失败后的自动回滚实跑

在另一个副本上给目标备份的 `audit_logs` 添加 `BEFORE INSERT` 触发器（`audit blocked`），预检
仍通过；执行 `restore_backup` 时恢复完成后的成功审计写入失败，触发 `audit_failed` 自动用
apply 前的安全备份回滚：

- before：root file_index 0、`attachment_url` 401、audit_logs 16627；
- after：root file_index 0、`attachment_url` 401、audit_logs 16629，最后两条审计为
  `BACKUP_RESTORE_ROLLBACK`、`BACKUP_RESTORE_FAILED`；
- `business_restored=true`、`has_failed_audit=true`、`has_rollback_audit=true`。

这证明不仅“手工再用安全备份恢复”可以回滚，恢复入口在审计失败时也会自动回滚旧库并留下
失败/回滚审计。副本路径 `C:\Temp\p2_24_restore_copy_live2_20261215`，脚本
`C:\Temp\verify_restore_copy_failure.py`；生产未执行。
