# 盘点 v2 矩阵（2026-12-12，P1 只读）

三轴：对象 9 × 动作 8 × 检查项 7。本轮只填两列：
**跨表一致**（需运行证据）、**引用可信**（代码证据 + Q5 #183）。

## 轴与合法组合

**对象（9）**：`file_index`、`doc_index`、`standards`、`standard_validity`、
`announcement_record`、`favorite_downloads`、`task_queue`、`pipeline_runs`、`archive_baseline`。

**动作（8）**：`scan/register`、`query/read`、`download`、`archive/normalize`、
`relocate/replace`、`repair/backfill`、`delete/cleanup`、`reconcile/report`。

**检查项（7）**：存在性、状态/判活、hash/指纹、路径/账本、唯一性、跨表一致、引用可信。

**排除**：不对该对象发生的动作整体排除；例如 `file_index` 不直接执行 `download`、
`standard_validity` 不执行 `archive`。排除后合法组合 **36 个**，两列共 **72 格**（预算 60~90）。

## 矩阵（本轮两列）

| # | 对象 | 动作 | 跨表一致 | 引用可信 | 证据 / 说明 |
|---:|---|---|---|---|---|
| 1 | file_index | query/read | 有 | 有 | `test_q5_registration_validity.py`；Q5 #183 |
| 2 | file_index | relocate/replace | **无（P2-22）** | 有 | 0.274.14 replace 测试已修；生产 repair 待执行 |
| 3 | file_index | repair/backfill | 有 | 有 | `test_q5_b3_monitor_metadata.py`；hash 重算缺 P2-23 |
| 4 | file_index | delete/cleanup | 有 | 有 | missing 软删测试；不删行 |
| 5 | file_index | reconcile/report | 有 | 有 | `test_q5_b3_monitor_metadata.py::...preview` |
| 6 | doc_index | query/read | 有 | 有 | `test_q5_b3_monitor_metadata.py` |
| 7 | doc_index | relocate/replace | 有 | 有 | `test_q5_root_consistency.py` 双账 |
| 8 | doc_index | repair/backfill | 有 | 有 | `test_archive_baseline_backfill.py` |
| 9 | doc_index | delete/cleanup | 有 | 有 | missing 软删测试 |
| 10 | doc_index | reconcile/report | 有 | 有 | `test_q5_b3_monitor_metadata.py` |
| 11 | standards | query/read | 有 | 有 | Q5 #183；`standards.local_path` 查询 |
| 12 | standards | archive/normalize | 有 | 有 | `test_archive_pipeline_v2_mirror.py` |
| 13 | standards | relocate/replace | **无（P2-22）** | 有 | 0.274.14 测试；生产 repair 待执行 |
| 14 | standards | repair/backfill | **无（P2-23）** | **无（P2-23）** | 无“按磁盘重算 hash”路径 |
| 15 | standard_validity | scan/register | 有 | 有 | `test_validity*` / 迁移测试 |
| 16 | standard_validity | query/read | 有 | 有 | `test_q5_registration_validity.py` |
| 17 | standard_validity | repair/backfill | 有 | 有 | validity backfill 测试 |
| 18 | announcement_record | scan/register | 有 | 有 | `test_q5_b2_announce_favorite.py` |
| 19 | announcement_record | query/read | 有 | 有 | matcher 测试 |
| 20 | announcement_record | download | 有 | 有 | `test_archive_pipeline_v2_mirror.py` |
| 21 | announcement_record | reconcile/report | 有 | 有 | announcement chain e2e |
| 22 | favorite_downloads | query/read | 有 | 有 | `test_q5_b2_announce_favorite.py` |
| 23 | favorite_downloads | download | 有 | 有 | `test_q5_b2_announce_favorite.py` |
| 24 | favorite_downloads | repair/backfill | 有 | 有 | `test_pending_resolve_ops.py` |
| 25 | task_queue | query/read | 有 | 有 | `test_q5_b3_monitor_metadata.py` |
| 26 | task_queue | download | 有 | 有 | `test_tasks.py` |
| 27 | task_queue | repair/backfill | 有 | 有 | `test_q5_b3_monitor_metadata.py` |
| 28 | task_queue | reconcile/report | 有 | 有 | task history 测试 |
| 29 | pipeline_runs | query/read | 有 | 有 | `test_archive_pipeline_v2_mirror.py` |
| 30 | pipeline_runs | archive/normalize | 有 | 有 | 同上 |
| 31 | pipeline_runs | repair/backfill | 有 | 有 | 同上 |
| 32 | pipeline_runs | reconcile/report | 有 | 有 | 同上 |
| 33 | archive_baseline | scan/register | 有 | 有 | `test_archive_baseline_backfill.py` |
| 34 | archive_baseline | query/read | 有 | 有 | 同上 |
| 35 | archive_baseline | archive/normalize | 有 | 有 | 同上 |
| 36 | archive_baseline | repair/backfill | 有 | 有 | 同上 |

> 未列的 36 个组合为“动作不作用于该对象”，例如 `file_index` 无 download、`standard_validity`
> 无 archive；不是“未查”。

## 抽样复核（3 格）

1. `file_index / relocate-replace`：`test_q5_root_consistency.py::test_replace_syncs_file_index_and_standards`
   断言根行删除、目标行新 hash、旧 standards 退役；**生产 3468/3775/3064 hash 仍待 repair**。
2. `doc_index / relocate-replace`：同一测试 + `test_q5_root_consistency.py::test_replace_and_rename_apply_then_rollback`
   走两本账；通过。
3. `favorite_downloads / download`：`test_q5_b2_announce_favorite.py` 死账/复活/缺路径分支；通过。

## 第六列：写侧一致性（P3 固化）

**定义**：同一动作写多张表时，是否满足“同事务 / 同终态 / 可回滚”。  
**判据**：动作完成后，主表、索引表、审计/意图表三方能互相解释；缺一即“跨表不一致”，不是半套而是错账。  
**替换规则**：replace 必须同步 `file_index` 与 `standards`，缺一即跨表不一致（P2-22）。

## 分布

| 取值 | 跨表一致 | 引用可信 | 合计 |
|---|---:|---:|---:|
| 有 | 33 | 35 | **68** |
| 无 | 3 | 1 | **4** |
| 不适用 | 0 | 0 | **0** |
| 未查 | 0 | 0 | **0** |
| 合计 | 36 | 36 | **72** |

> 另有 **36 个对象×动作组合整体排除**（动作不作用于该对象，例如 `file_index` 无 download），
> 不计入 72 格；该 36 不适用组合未超过“一半 36 格”的阈值，故不触发 5 格抽检。

## 结论

- 跨表一致：**2 格无（P2-22）**，**1 格无（P2-23）**，其余有证据。
- 引用可信：**1 格无（P2-23）**，其余有 Q5/测试证据。
- 本表已控制在 72 格，未超 90；未查格为 0，P2-22/P2-23 明确列为“无”。
