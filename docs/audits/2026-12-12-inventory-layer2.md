# 盘点层二：35 行 × 4 列（2026-12-12，只读）

> 状态四选一：**有 / 无 / 不适用 / 未查**。`不适用` 给单表/无引用/无回滚理由。
> `无` 用 V2-xx 编号（本次临时号，待入 ISSUE_LEDGER）；`有` 用 E 编号，见文末证据表。

| # | 域 | 动作 | 跨表一致 | 引用可信 | 可观测 | 可回滚 |
|---:|---|---|---|---|---|---|
| 1 | 公告 | 创建 | 无(V2-01) | 不适用（公告文本无标准 ID） | 有(E1/E3) | 无(V2-02) |
| 2 | 公告 | 更新 | 无(V2-03) | 不适用（同上） | 无(V2-03) | 无(V2-03) |
| 3 | 公告 | 删除 | 不适用（单表清理） | 不适用 | 无(V2-04) | 无(V2-04) |
| 4 | 查询 | 创建 | 不适用（单表 batch_state） | 不适用 | 有(E6) | 不适用（无撤销语义） |
| 5 | 查询 | 更新 | 不适用（单表） | 不适用 | 有(E6) | 不适用 |
| 6 | 查询 | 删除 | 不适用（缓存表单写） | 不适用 | 无(V2-05) | 不适用 |
| 7 | 下载 | 创建 | 无(V2-06) | 不适用 | 有(E7) | 不适用 |
| 8 | 下载 | 更新 | 有(E7/E8) | 无(V2-07) | 有(E8) | 无(V2-08) |
| 9 | 下载 | 删除 | 无(V2-09) | 不适用 | 有(E9) | 无(V2-09) |
| 10 | 归档 | 创建 | 无(V2-10) | 有(E31) | 无(V2-10) | 无(V2-10) |
| 11 | 归档 | 替换 | 有(E11)+P2-23 | 有(E11) | 有(E11) | 有(E12) |
| 12 | 归档 | 移动 | 有(E13) | 有(E13) | 有(E13) | 有(E14) |
| 13 | 归档 | 删除 | 无(V2-11) | 无(V2-11) | 无(V2-11) | 无(V2-11) |
| 14 | 归档 | 回滚 | 有(E12) | 有(E12) | 有(E12) | 有(E12) |
| 15 | 收藏 | 创建 | 不适用（单表） | 有(E15) | 无(V2-12) | 无(V2-12) |
| 16 | 收藏 | 更新 | 不适用（单表） | 有(E15) | 有(E16) | 无(V2-12) |
| 17 | 收藏 | 删除 | 有(E17) | 有(E17) | 有(E17) | 无(V2-12) |
| 18 | 任务 | 创建 | 不适用（单表） | 不适用 | 无(V2-13) | 不适用 |
| 19 | 任务 | 更新 | 不适用（单表） | 不适用 | 有(E18) | 无(V2-13) |
| 20 | 任务 | 删除 | 有(E19) | 不适用 | 有(E19) | 无(V2-13) |
| 21 | 监控 | 创建 | 不适用（报告为计算值） | 不适用 | 有(E20) | 不适用 |
| 22 | 监控 | 更新 | 不适用（单表 file_index） | 有(E21) | 有(E21) | 无(V2-14) |
| 23 | 监控 | 删除 | 无(V2-14) | 有(E22) | 无(V2-14) | 无(V2-14) |
| 24 | 维护 | 创建 | 不适用（单表意图） | 不适用 | 有(E23) | 不适用 |
| 25 | 维护 | 更新 | 有(E23) | 有(E23) | 有(E23) | 有(E23) |
| 26 | 维护 | 回滚 | 有(E12) | 有(E12) | 有(E12) | 有(E12) |
| 27 | 配置 | 更新 | 无(V2-15) | 不适用 | 无(V2-15) | 有(E24) |
| 28 | 配置 | 迁移 | 有(E25) | 不适用 | 无(V2-16) | 有(E24) |
| 29 | 权限 | 创建 | 不适用（会话在内存） | 有(E26) | 有(E26) | 不适用 |
| 30 | 权限 | 更新 | 有(E27) | 有(E27) | 有(E27) | 无(V2-17) |
| 31 | 权限 | 删除 | 无(V2-17) | 不适用 | 无(V2-17) | 无(V2-17) |
| 32 | 通知 | 创建 | 不适用（单表） | 不适用 | 有(E29) | 不适用 |
| 33 | 通知 | 更新 | 不适用（单表） | 不适用 | 有(E29) | 不适用 |
| 34 | 通知 | 删除 | 无(V2-18) | 不适用 | 无(V2-18) | 无(V2-18) |
| 35 | 有效性 | 创建 | 不适用（单表） | 有(E30) | 有(E30) | 不适用 |

## 无格编号

| 编号 | 缺什么 | 证据 |
|---|---|---|
| V2-01 | 公告创建写 `announcement_record`→`announcements.parse_status`→`announcement_match` 三次独立写，无跨表事务；失败可半写。`fetch_task` 无调用者。 | E1/E2/E3；`grep create_task` 0 调用 |
| V2-02 | 公告创建无“撤销创建”路径；只能重抓/重解析覆盖。 | E1-E3 |
| V2-03 | 公告重解析/更新无 `audit_logs`；`reparse_from_source` 只 DELETE+UPDATE。 | `pilotstd/announce/crawler_service.py:188,201` |
| V2-04 | 公告 stale 清理删 `announcement_record`，无审计/回滚。 | `crawler_service.py:188` |
| V2-05 | 查询缓存清理无审计；缓存表与查询结果无跨表对账。 | `docker/api/cache.py` cleanup 路由；无 audit |
| V2-06 | 下载创建只写 `task_queue`；`download_attempts` 只在终态写，创建时两表不一致。 | E7/E8 |
| V2-07 | 下载 `saved_path` 未在写前校验存在性/哈希；仅记录字符串。 | `task_store.py:46` |
| V2-08 | 下载失败/取消无补偿写回（attempts 只追加）。 | E8 |
| V2-09 | `clear_finished` 删 `task_queue` 后 `download_attempts` 留孤儿（无 FK/清理）。 | E9 |
| V2-10 | 核心 `archive_standards` 不写 `audit_logs`，审计只在 API/Win 包装层；失败无回滚。 | `pilotstd/manager/facade/_organize.py:213-268` |
| V2-11 | 归档去重删除没有独立隔离/回滚路径；`dedup_standard` 直接 `os.remove` 旧路径后 `file_index.remove`。 | `pilotstd/manager/organize/persist_ops.py:38` |
| V2-12 | 收藏创建/更新/删除无通用回滚；删除为硬删（仅审计）。 | E17 |
| V2-13 | 任务创建无审计；更新/删除无回滚。 | E18/E19 |
| V2-14 | `cleanup_missing_registrations` 30 天硬删无审计、无回滚。 | `data_reconcile_ops.py:220-253` |
| V2-15 | `ConfigManager.save(audit=False)` 默认不写审计；`docker/api/settings.py:327/430` 调 `cfg.save()` 未传 audit。 | E24 |
| V2-16 | 配置迁移只保证 `meta.config_version`，无独立迁移审计/回滚（依赖 .bak）。 | E25 |
| V2-17 | 会话在内存；登录失败记录落 `login_attempts` 表（`docker/users.py:287-307`）；无回滚、无清理审计。 | E26 |
| V2-18 | 通知日志清理无审计/回滚。 | `notification/_manager_ops.py` cleanup |

## 更正你的行（附证据）

1. **#1 公告创建**：不是 `announcement_record + fetch_task + fetch_failures`。  
   `fetch_task` 的 `create_task()` **无人调用**；实际写 `announcement_record`、`announcement_match`、`announcements.parse_status`。失败才写 `fetch_failures`（另路）。证据：E1/E2/E3；`grep -R "create_task(" pilotstd docker` 0 命中。
2. **#2 公告更新**：不写 `audit_logs`；`reparse_from_source` 只 DELETE `announcement_record` + UPDATE `announcements.parse_status`。证据 `crawler_service.py:188,201`。
3. **#6 查询删除**：不是“查询缓存”单表；查询引擎缓存是内存/`standard_info_cache`/`announcement_match`，清理入口在 `docker/api/cache.py`。证据：`pilotstd/query/engine/_core.py:32`、`docker/api/cache.py`。
4. **#7 下载创建**：`download_attempts` 不在创建时写，只在 `failed/retrying/success/skipped` 终态写。证据 E8。
5. **#21 监控创建**：没有“对账报告表”；对账报告是计算值，落库的是 `monitor_stats` 指标。证据 `data_reconcile_ops.py` 返回 dict，无 INSERT report。
6. **#23 监控删除**：`cleanup_missing_registrations` **无审计**；审计只在 `mark_confirmed_missing`。证据 `data_reconcile_ops.py:220-253`。
7. **#27 配置更新**：`.bak` 有，`audit_logs` **默认没有**；`save(audit=False)`，API 调 `cfg.save()`。证据 E24。
8. **#29 权限创建**：会话在内存，但登录失败记录**落表** `login_attempts`（`docker/users.py:287-307`，`record_login_failure` 写、`count_recent_failures` 读）；缺的是回滚与清理审计，不是“无表”。

## 抽检 5 格

1. **归档×替换 / 跨表一致 = 有 + P2-23**  
   `root_consistency._replace` 删根 `file_index`、目标行写新 hash、旧 standards 退役、新 standards 指向目标（`root_consistency.py:159-215`）。  
   数据遗留 P2-23：生产 3468/3775/3064 仍旧 hash；`hash_trust` PR #199 才重算。
2. **归档×移动 / 可回滚 = 有**  
   路由 `POST /api/maintenance/root-relocation/rollback/apply`（`docker/api/_maintenance_rollback.py:112,116`）→ `root_relocation_rollback._rollback_one`；测试 `test_q5_root_rollback.py` 单条/整批/幂等。
3. **维护×回滚 / 跨表一致 = 有**  
   `_update_ledger` 同事务还原 `file_index.file_path`+`standards.local_path` 或 `doc_index.path`（`root_relocation_rollback.py:127-143`）；文件 target→source（`_rollback_one:153`）。
4. **配置×更新 / 可观测 = 无 V2-15**  
   `ConfigManager.save(..., audit=False)`（`manager.py:76`）；`docker/api/settings.py:327/430` 调 `cfg.save()` 未传 audit；文件+.bak 有，审计无。
5. **公告×创建 / 跨表一致 = 无 V2-01**  
   `matcher.py:441` 插 `announcement_record`，`:88` 更新 `announcements.parse_status`，`:453` upsert `announcement_match`，三次独立写；无事务，失败可半写。`fetch_task` 无调用者。

## 证据 E

| E | 文件:行 |
|---|---|
| E1 | `pilotstd/announcement/matcher.py:441`（INSERT announcement_record） |
| E2 | `matcher.py:453`（upsert announcement_match） |
| E3 | `matcher.py:88`（UPDATE announcements parse_status） |
| E4 | `pilotstd/announce/persistence.py:90`（INSERT fetch_failures） |
| E5 | `pilotstd/announce/crawler_service.py:188`（DELETE announcement_record） |
| E6 | `pilotstd/query/engine/_batch_state.py:50`（INSERT OR REPLACE batch_state） |
| E7 | `pilotstd/download/task_store.py:58`（task_queue upsert） |
| E8 | `task_store.py:80`（download_attempts） |
| E9 | `pilotstd/task/queue.py:153`（clear_finished + audit） |
| E10 | `pilotstd/monitor/root_relocation.py:298-308`（file_index/standards/doc_index） |
| E11 | `pilotstd/monitor/root_consistency.py:159-215`（replace 两本账） |
| E12 | `pilotstd/monitor/root_relocation_rollback.py:127-143,153`（回滚两本账+文件） |
| E13 | `pilotstd/monitor/root_relocation.py:350-408`（apply_plan） |
| E14 | `docker/api/_maintenance_rollback.py:112-116`（rollback apply 路由） |
| E15 | `docker/api/favorites.py:240`（INSERT user_favorites） |
| E16 | `pilotstd/tasks/favorite_download.py`（状态/重试更新） |
| E17 | `docker/api/favorites.py:334-366`（remove + audit_favorite_remove） |
| E18 | `pilotstd/task/queue.py`（状态更新） |
| E19 | `pilotstd/task/queue.py:153`（clear_finished 审计） |
| E20 | `pilotstd/monitor/data_reconcile_ops.py` `_daily_counts`（monitor_stats） |
| E21 | `data_reconcile_ops.py:165-215`（mark missing + audit） |
| E22 | `data_reconcile_ops.py:220-253`（cleanup 路径存在性判定） |
| E23 | `root_relocation_intents`/`root_consistency_intents` + `_set_state` |
| E24 | `pilotstd/core/config/manager.py:76-128`（save/.bak/audit 可选） |
| E25 | `manager.py:302-312`（meta.config_version） |
| E26 | `docker/auth.py`（登录/会话） |
| E27 | `docker/users.py`（用户更新+审计） |
| E28 | `docker/session_store.py`（会话清理） |
| E29 | `pilotstd/core/notification/_manager_ops.py`（notification_log） |
| E30 | `pilotstd/core/validity_log.py`（validity_check_log） |
| E31 | `pilotstd/manager/facade/_organize.py:213-268`（file_index+standards+file 创建） |
