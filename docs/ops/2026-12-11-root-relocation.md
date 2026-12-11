# 库根归位收口（2026-12-11）

## tag 内含：归位 apply 已完成（0.274.12）

- 时间：2026-12-11 22:00–22:01（Asia/Shanghai）
- 库根：1,366 → **903**；库内总数 **2,522** 不变（file_index 1,130 + doc_index 1,392）
- 对账：缺件 **0** / 孤儿 **0** / 重复 **0**
- 五类计数：`463 / 13 / 887 / 3 / 0`（合计 1,366）
- plan_hash：`92f8bc70d3106a8d72c960cf598c1e1165bf38ae856daa34a4ec5547b607a406`
- 备份：`pilotstd_maintenance_root_relocation_20261211_220022.bak`
- 意图：`done=463 / failed=0 / rolled_back=0`
- 回滚样本：intent_id=1，sha256 `83b5a4f3f7c8e840041c2c630528b2d50353d8e05ee7380aa6976c7778a12378`；
  回滚后源路径/`file_index.file_path` 复原，intent 变 `rolled_back`；随后重新 apply 该条，最终根仍 **903**。

## tag 内含：副本库验证通过

- 时间：2026-12-11 22:15（Asia/Shanghai）
- 脚本：`pytest tests/test_api_maintenance_ops.py::test_q5_copy_db_http_apply20_rollback20_replace_rename`
- 路径：全部走 HTTP 路由（maintenance dry-run/apply + root-relocation rollback dry-run/apply），不直接调函数。
- 断言结果：
  - `apply 20`：`applied_rows=20`；
  - `rollback 20`：`applied=20`；
  - `replace 1`：目标内容为根上新版、旧版在 `_quarantine/root_consistency/`；
  - `rename 1`：`T 未知行业(T)` → `T 团体标准`，`file_index` 4 行路径同步。
- C 代码另测：P2-18 的 40 个图号全部 `None`；正常标准仍解析。

## Q5 8 处不可信读取点：已修 + 证据

| # | 位置 | 处理 | 证据 |
|---|---|---|---|
| 1 | `scan/scanner.py:90` | `find_live_by_hash` 三分 | `tests/test_q5_registration_validity.py` |
| 2 | `core/file_index.py` `find_by_hash` | 保留给移动修复，不用于判重 | `tests/test_core.py::TestFileIndexRepository::test_find_moved_files_detects_move` |
| 3 | `manager/organize/mirror.py:248/252` | `find_live_duplicate` | `tests/test_archive_pipeline_v2_mirror.py` + `test_q5_registration_validity.py` |
| 4 | `announcement/matcher.py:295/302` | `filter_live_rows` + 同年兜底 | `tests/test_q5_b2_announce_favorite.py` |
| 5 | `tasks/favorite_download.py:89/302/368` | 三分/死账不返回 | `tests/test_q5_b2_announce_favorite.py` |
| 6 | `manager/pending_service.py:77` + `monitor/reconcile_checks.py:253` | 只取 live | `tests/test_q5_b3_monitor_metadata.py` |
| 7 | `monitor/data_repair_match.py:60` + `data_repair.py:137/160` | live 过滤 | `tests/test_q5_b3_monitor_metadata.py` |
| 8 | `monitor/archive_baseline_backfill.py:88/271` | 只计 live | `tests/test_archive_baseline_backfill.py` |


> 本节由部署后的 docs-only 提交补记；tag 内不预写生产结果。

- 部署版本/时间：
- replace 3：执行时间 / 审计 id / 隔离区路径
- rename 1：执行时间 / 审计 id / 旧→新目录
- 五组数：库根 __ / 总数 __ / 无登记 __ / 重复 __ / 缺件 __
- 抽查：GB 50517 页数 __；T 新目录名生效 __；40 图号不再判 standard __

## tag 后补记：生产执行（0.274.13 部署后填写）

> 本节由部署后的 docs-only 提交补记；tag 内不预写生产结果。

- 部署版本/时间：
- replace 3：执行时间 / 审计 id / 隔离区路径
- rename 1：执行时间 / 审计 id / 旧→新目录
- 五组数：库根 __ / 总数 __ / 无登记 __ / 重复 __ / 缺件 __
- 抽查：GB 50517 页数 __；T 新目录名生效 __；40 图号不再判 standard __
