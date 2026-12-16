# 六维盘点：崩溃恢复（第二维一页，2026-12-16）

> 基线：`main` `01213e2d`（0.275.3；用户已核实部署为 `01213e2d` / schema 91）。
> 依据：`docs/plans/2026-12-15-next-audit-plan.md` 第 2 节；本地/副本库注入，未写生产。
> 本页完成后停下等审；下一维按计划为性能 → 升级回滚 → Win 真机。

> **修复状态（2026-12-16）**：用户审阅认可；CR-01、V4-01/03、V4-02 已由 0.275.5 修复并发布
> （main run `49799666943` success、tag `v0.275.5`、Release `PilotStd-v0.275.5-win64.zip`、
> 镜像 `sha256:6de51a28…`）；生产仍为 `01213e2d`（0.275.3）。本页保留 0.275.3 审计快照。

## 1. 结论摘要

| 项 | 结论 |
|---|---|
| 本轮新增阻断 | 0 |
| 本轮新增需修 | **1（CR-01）** |
| 存量 P0 复核 | **V4-01/03 仍未关闭**（归档崩溃半截；不重复立项） |
| 存量需修复核 | **V4-02 仍未关闭**（scheduler_lock 死 PID 近期心跳仍跳过） |
| 已验证关闭 | V4-05：0.275.3 已补 `op_locked` 审计与 skipped 任务历史 |
| 相关测试 | **234 passed + 4 个真实子进程 `os._exit(9)` 注入探针**（见 evidence/） |

## 2. 崩溃点矩阵

| 崩溃点 / 场景 | 本轮验证 | 结果 |
|---|---|---|
| 启动僵尸任务回收 | `_clean_zombie_tasks`：fetch_task / batch_state / pipeline_items 临时态收口；9 项测试 | **通过**：running/pending → failed/interrupted；staged 状态保留给续跑 |
| DB 迁移 / 锁 | 迁移锁、空白库迁移、checksum guard、最新 schema；39 项测试 | **通过**（异常注入，未做 OS kill） |
| 启动归档对账 | `reconcile_archive`：过期目录悬空路径回填、孤儿移入回收站；旧 V4 审计测试 | **部分通过**：检测 + 审计通过；普通归档目录半截不自动恢复（见 V4-01/03） |
| 归档目录“盘上有、索引无” | 旧 V4 审计用例 + 本轮临时探针 | **存量 V4-01/03 仍开放**：只写 `ARCHIVE_ORPHAN` 审计，不自动登记/续跑 |
| 库根归位意图 | **真实子进程 `os._exit(9)`** 注入在文件移动后、状态更新前 | **需修 CR-01**：意图停在 pending，文件在 target，索引仍指向旧源；`_recover` 也不处理 pending |
| 调度器互斥锁 | 假 `scheduler_lock`：PID 999999 已死、heartbeat=now | **存量 V4-02 仍开放**：不查 PID 存活；90s 内重启跳过 |
| 维护 op 事务中断 | 子进程在 `data_repair` 事务 `COMMIT` 前 `os._exit(9)` | **通过**：UPDATE/域审计整事务回滚；`local_path` 保持旧值、无域审计 |
| 备份恢复写回中 | 子进程在 `_restore_into_live` 的 `backup()` 第 3 页后 `os._exit(9)` | **通过**：SQLite journal 回滚；`integrity=ok`、旧 marker 保留 |
| retention 删除前 | 子进程在导出+审计后、`DELETE` 前 `os._exit(9)` | **通过**：旧行仍在，导出 JSON 与审计均存在；可重试 |
| 任务历史 / 管线续跑 | task history、single-flight、pipeline_store/metrics、24 项测试 | **通过** |
| `file_index` 启动失效清理 | P1-11 逐行 `FILE_INDEX_INVALIDATE` 审计（4 项） | **通过** |

## 3. 发现

### CR-01（新增，需修）库根归位 pending 意图不会启动恢复，`_recover` 也不处理 pending

- **证据**：临时库/根，真实子进程在 `_move_file` 完成后 `os._exit(9)`（文件已移动、状态尚未更新）：
  - `intent_state=pending`；`source_exists=False`；`target_exists=True`
  - `file_index`、`standards.local_path` 仍指向不存在的旧源
  - 启动 `reconcile_archive`：`{'checked': 1, 'repaired': 0, 'missing': 1, 'orphans': 0}`，只写 `ARCHIVE_ORPHAN` 审计
  - 随后调用 `_recover`：`{'recovered': 0, 'intent_state_after': 'pending'}`（`_recover` 只查 moved/ledger_updated）
- **影响**：不丢文件，但重启后该文件对索引/查询不可见，意图表可永久停在 pending；下一次 apply 也不会处理它。违反不变量“索引不指向不存在文件、意图表不永久 pending”。
- **最小修法**：`_recover` 纳入 `pending`，按源/目标文件位置决定回退或标失败（双存在/双缺失时标 failed 留人工，不猜）；启动流程调用一次归位恢复；补“移动后 kill”进程级回归。未在本轮改码，待审后决定版本。
- **证据文件**：`evidence/2026-12-16-crash-recovery/crash-probes.md` §1。

### 存量 V4-01/03（P0，未关闭，不重复立项）

- 归档正常移动如果在“文件已搬、file_index 未落”处中断，启动对账只会：
  - 把过期目录里的同名文件回填到索引（过期目录场景）；
  - 对普通归档目录的未登记文件写 `ARCHIVE_ORPHAN`，**不自动登记、不续跑 pipeline_items**。
- 当前代码/台账仍是“只检测、留证、不自动恢复”；本轮复核未改变原 P0 结论，不另开编号。

### 存量 V4-02（P1，未关闭）

- `docker/scheduler.py::_acquire_scheduler_lock` 只看 heartbeat 是否超过 90s；不查 PID 是否存活。
- 探针：PID 999999 已不存在但 heartbeat=now → `acquire_result=False`。进程 kill 后 90s 内重启仍跳过调度器，且不重试；与台账 V4-02 一致，本轮未重复立项。

### 已关闭/已修

- **V4-05**：0.275.3 起，`op_locked` 拒绝写入 `MAINTENANCE_OP_APPLY_FAILED` 审计和 `skipped` 任务历史；回归通过。
- 启动归档对账的“过期目录悬空路径回填”和 `file_index` 逐行失效审计仍通过。

## 4. 覆盖边界

- **实际进程 kill 已覆盖**：库根归位移动后/状态更新前（CR-01）、备份恢复在线写回中、
  retention 导出+审计后/删除前、维护 `data_repair` 事务 COMMIT 前。结果见
  `evidence/2026-12-16-crash-recovery/crash-probes.md` §1–§5。
- 迁移、启动僵尸回收、调度锁等仍以异常/状态注入和现有测试覆盖；本轮不把它们写成进程级 kill 验证。
- 本批未写生产；生产为 0.275.3（用户已核实部署）。

## 5. 复现

```powershell
cd C:\Temp\wt-027500
python -m pytest tests/core/test_validity_move_rollback.py tests/test_archive_reconcile.py \
  tests/test_v4_archive_orphan_audit.py tests/test_q5_root_relocation.py tests/test_q5_root_rollback.py \
  tests/test_root_relocation_classify_027421.py tests/test_root_dirs_init_027421.py \
  tests/test_retention_groups_027421.py tests/test_retire_027417.py \
  tests/test_backup_restore_p224.py tests/test_api_backup_restore_p224.py \
  tests/test_task_history.py tests/test_scheduler_lock_iso.py tests/test_docker_scheduler.py -q
```

> 探针脚本为本轮临时文件（`C:\Temp\crash_probe_root_relocation.py`、
> `crash_probe_scheduler_lock.py`）；原始输出见 `docs/audits/evidence/2026-12-16-crash-recovery/`。
