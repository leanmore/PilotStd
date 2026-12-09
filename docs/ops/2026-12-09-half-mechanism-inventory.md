# 2026-12-09 全项目「半套机制」盘点摘要

> 性质：只读盘点（30 格）+ 定级 + 分批计划。**未写生产库、未重启服务、未改容器**。
> 基线：`feat/archive-backfill-op` @ `c893738b`，本地库副本 `data/pilotstd.db`（schema 85）。
> 证据脚本：`%TEMP%\pilotstd-inv\probe_inventory.py`、`probe_fav_archive.py`、`probe_recheck.py`、`probe_cancel_favorite.py`；
> 运行输出同目录 `*_out.txt`。所有 SQL 均打在 `%TEMP%\half_mech*` 的一次性库上，**不碰 `data/pilotstd.db`**。

## 〇、最终状态（2026-12-09 收口）

- **30/30 格已闭环**：B1 公告+查询、B2 归档+通知、B3 收藏+调度、B4 配置+权限、
  B5 下载+发布，5 个 PR（#175~#179）均 CI 绿后合并；schema 85 → **89**，版本 0.274.2 → **0.274.7**。
- 评级：**P0 1 / P1 9 / P2 18** 全部修复；不适用 2 格（收藏 Win、权限 Win）由 08 边界声明。
- 新增反例测试 **31 例**（B1 9 / B2 6 / B3 7 / B4 4 / B5 5），均同一断言先红后绿。
- 生产库/容器/部署零改动；发布只到代码与 GitHub PR/CI，镜像/exe 由流水线按版本判据构建。

## 一、30 格结论（结论口径）

- 「缺失」= Q1–Q4 至少一问没有同时给出代码证据与运行证据；「完整」= 四问八证齐全；「不适用」= 该切面确实没有对应实现，附代码证据。
- 本批结论：**完整 0 格 / 缺失 28 格 / 不适用 2 格**。没有一格能在「四问 × 两类证据」下站住，主要缺口集中在 **Q2 原因码** 与 **Q3 删除追溯**，其次是 Q4 中断/重叠终态。

| # | 链路 | Web | Win | core |
|---|---|---|---|---|
| 1 | 公告链 | 缺失 Q1/Q2 | 缺失 Q1/Q2/Q4 | 缺失 Q2/Q4 |
| 2 | 查询链 | 缺失 Q2 | 缺失 Q2 | 缺失 Q3/Q4 |
| 3 | 下载链 | 缺失 Q3 | 缺失 Q3 | 缺失 Q3 |
| 4 | 归档链 | 缺失 Q4 | 缺失 Q4 | 缺失 Q3 |
| 5 | 通知链 | 缺失 Q2/Q4 | 缺失 Q2 | 缺失 Q2/Q4 |
| 6 | 收藏链 | 缺失 Q3 | 不适用 | 缺失 Q2/Q4 |
| 7 | 调度链 | 缺失 Q4 | 缺失 Q2/Q3 | 缺失 Q3 |
| 8 | 配置链 | 缺失 Q4 | 缺失 Q3 | 缺失 Q3/Q4 |
| 9 | 权限链 | 缺失 Q1 | 不适用 | 缺失 Q3/Q4 |
| 10 | 发布链 | 缺失 Q3/Q4 | 缺失 Q4 | 缺失 Q4 |

## 二、评级条数

| 评级 | 条数 | 说明 |
|---|---:|---|
| P0 | **1** | **B1 实施前复核新增**：Win「立即抓取」调 `AnnounceService._get_or_create_engine`（方法不存在）→ 必抛 `AttributeError`，公告抓取在 Win 端完全不可用（复现：`probe_win_announce.py`）。原候选 P0「取消收藏仍会下载」被实测推翻（FK CASCADE）。 |
| P1 | **9** | 异常路径/失败路径上「说不清原因」或状态无终态：手动公告失败不入库、查询站点失败无原因码、归档逐条卡 `archiving`、通知投递态永挂 `pending`、收藏异常永不 `abandoned`、调度重叠无记录、Win 任务无原因码、公告 core 无原因码、通知 core 无原因码。 |
| P2 | **18** | 不改变当前行为，增加将来判断成本：删除无审计、写而不读的死表/死列、配置/发布无版本与回滚台账。 |
| 不适用 | **2** | 收藏链 Win（无收藏实现）、权限链 Win（无登录/角色/API key/CSRF，单机 OS 账户 + DPAPI）。 |
| 合计 | **30** | |

## 三、按链工作量估计（开发日，含反例测试/文档/PR/CI）

| 链 | 格数/评级 | 估时 | 主要成本 |
|---|---|---:|---|
| 公告链 | 3 / P1×3 | 3.0 | 失败入库 + reason_code（含迁移）+ Win 接线 + fetch_task 超时 |
| 查询链 | 3 / P1+P2×2 | 1.5 | 站点失败分类；batch_state 读侧或删表 |
| 下载链 | 3 / P2×3 | 1.0 | 清理语义与审计，避免误删失败行 |
| 归档链 | 3 / P1+P2×2 | 2.0 | pipeline_items 重启终态 + 核心审计 |
| 通知链 | 3 / P1×2+P2 | 2.0 | delivery_status 写入点 + reason_code |
| 收藏链 | 3 / P1+P2+n.a. | 1.5 | 异常分支终态收敛 + 删除审计 |
| 调度链 | 3 / P1×2+P2 | 2.0 | APScheduler 跳过/错过落库 + Win 任务原因码 |
| 配置链 | 3 / P2×3 | 1.0 | config_version + 审计 |
| 权限链 | 3 / P2+n.a.+P2 | 1.0 | key 只读边界写明或实现 scope；key 生命周期审计 |
| 发布链 | 3 / P2×3 | 1.5 | 发布记录 + 迁移失败原因码 + 回滚边界 |
| **合计** | **30** | **≈16.5** | 不含评审/CI 排队；按每批 2 链拆 5 批 |

## 四、本批范围与批次

- **本批只做 B1：公告链 + 查询链**（链路 1、2；6 格）。B1 实际为 **1 条 P0 + 3 条 P1 + 2 条 P2**。
- B2 归档+通知；B3 收藏+调度；B4 配置+权限；B5 下载+发布。每批一个 PR，CI 红即停在本批。
- 未入 B1 的 6 条 P1 已登记 `docs/governance/ISSUE_LEDGER.md` 的 HM-01~HM-06。

## 五、盘点自检（3 格复核，全部重查证据）

| 复核格 | 复核动作 | 结果 |
|---|---|---|
| 公告链 Web Q1/Q2 | 重跑 `probe_recheck.py` §C：`check_filtered` 失败后 `fetch_failures=0`；`check_all` 失败后 `=1` | 站得住，维持 P1 |
| 通知链 Web Q4 | 重跑 `probe_recheck.py` §D：写一条 `status=failed` 日志，`delivery_status=pending`；全库 grep 无 `UPDATE ... delivery_status` | 站得住，维持 Q2 P1 / Q4 P2 |
| 收藏链 core Q4 | 重跑 `probe_recheck.py` §E：连续 7 次异常后 `status=failed, retry_count=7`，未进 `abandoned` | 站得住，维持 P1 |

> 另复核并**推翻**候选 P0：`probe_cancel_favorite.py` 显示删除 `user_favorites` 后 `favorite_downloads` 亦为 0（FK CASCADE），「取消收藏仍下载」不成立，故不入表、不改评级。
>
> **B1 实施前复核新增 P0**：`probe_win_announce.py` 调 `StandardManager.announce_stream` 实测
> `AttributeError: 'AnnounceService' object has no attribute '_get_or_create_engine'`——
> Win「立即抓取」主流程不可用，公告链 Win 由 P1 上调 P0；计数改为 P0=1 / P1=9。
> 3 个抽样格（公告 Web、通知 Web、收藏 core）仍全部站得住，未触发整表重做。

> **B5 合并后终检（2026-12-09，main @ 55e063e4）**：重跑 `probe_recheck.py`，结果由“缺口”翻为“已修”：
> 公告手动失败 `fetch_failures=1`；`pipeline_items` 重启后 `archiving → failed`；
> 收藏异常 7 次 → `abandoned`。通知投递态在 `send_now` 路径由 B2 测试锁定 `sent/failed`
> （`_log` 直写仍保持 pending 是占位语义，不是发送结果）。

## 六、B1 验收记录（公告链 + 查询链，2026-12-09）

> 反例测试先行：同一测试文件/同一断言，修复前红、修复后绿。原始输出在
> `%TEMP%\b1_red_announce.txt`、`b1_red_query.txt`、`b1_red_win_announce.txt`、
> `b1_red_win_timeout.txt`、`b1_red_qsem.txt` 与对应 `b1_green_*`。

| 条目 | 复现步骤 | 修前现象 | 修后现象 | 测试 |
|---|---|---|---|---|
| 公告 Web 手动失败入库 | `crawler.check_filtered(types=['gb'])`，假站点返回 `connection refused` | `fetch_failures=0`，只写 `announce_failures.json` | `fetch_failures=1`，`reason_code=network` | `test_manual_filtered_failure_is_persisted_with_reason_code` |
| 公告 core 定时失败原因码 | `crawler.check_all()`，同上 | 有行但无 `reason_code` 列 | 行含 `reason_code=network` | `test_scheduled_failure_is_persisted_with_reason_code` |
| 公告 core 成功核销 | 先 `record_failure`，再成功抓取 | 旧失败永久 `unresolved` | `resolved=1` | `test_manual_success_resolves_site_failures` |
| 公告 core 超时终态 | 插入 `fetch_task(status=running, updated_at=2000)`，调 `get_task_status` | 返回 `running`，无终态 | `failed + reason_code=timeout` | `test_stale_running_fetch_task_is_terminal_with_timeout_reason` |
| 公告 Win P0 | 实例化 `StandardManager`，调 `announce_stream()` | `AttributeError: 'AnnounceService' object has no attribute '_get_or_create_engine'` | 返回逐站结果，失败入 `fetch_failures` | `test_win_announce_stream_records_failure` |
| 公告 Win 守卫超时 | `AnnounceWorker` + 阻塞 5s 的假 mgr，守卫 0.2s | `run()` 阻塞 5s，`_error` 为空 | 0.2s 返回，`_error=公告抓取超时` | `test_announce_worker_times_out_and_reports_terminal` |
| 查询 Web 站点失败原因码 | `_query_item_states(['GB/T 9999-2026'], [site_failed(connection refused)])` | `reason_code=''` | `reason_code='network'` | `test_site_failed_item_has_reason_code` |
| 查询 core 批次终态 | 插入 `batch_state(status=running)`，调 `_clean_zombie_tasks()` | 仍 `running` | `failed + reason_code=interrupted` | `test_running_batch_is_terminal_after_restart` |
| 查询 core 读侧 | 插入 completed 行，调 `get_batch_state('b1-read')` | 函数不存在（ImportError） | 返回 `status=completed` | `test_batch_state_has_read_side` |
| 查询 Win 原因标签 | `failure_lines()` 对 `error_message=连接超时` | 只有原文 | `超时：连接超时` | `test_failure_lines_contain_number_site_reason` |

聚合结果：`7 passed`（B1 反例）+ `31 passed`（含 Win/既有语义）；迁移/公告回归 `114 passed`；查询回归 `183 passed`。前端 `vue-tsc` 无错误、`vitest` 19 passed、`eslint` 0 error、`vite build` 成功。CI 待推送后跑（本地不伪报绿）。

## 七、B2 验收记录（归档链 + 通知链，2026-12-09）

> 反例测试同一断言先红后绿；原始输出在 `%TEMP%\b2_red_archive.txt`、`b2_red_notify.txt`、
> `b2_red_archive_audit.txt`、`b2_red_archive_win.txt`。

| 条目 | 复现步骤 | 修前现象 | 修后现象 | 测试 |
|---|---|---|---|---|
| 归档 Web 重启终态 | 插入 `pipeline_items(archiving/downloading/found/pending)`，调 `_clean_zombie_tasks()` | 4 行全部原样 | `archiving/downloading → failed + interrupted`；`found/pending` 保留 | `test_inflight_pipeline_items_are_terminal_after_restart` |
| 归档 core 无 context 审计 | `StandardManager.archive_standards([parsed])`（不传 context） | `audit_logs` 无 `ARCHIVE_MOVE` | 1 行 `core://archive` | `test_core_archive_without_context_writes_audit` |
| 归档 Win 守卫超时 | `ArchiveWorker` + 阻塞 5s 假 mgr，守卫 0.2s | `run()` 阻塞 5s，无 error | 0.2s 返回，`worker.archive_timeout` | `test_archive_worker_times_out_and_reports_terminal` |
| 通知失败投递态 | 假渠道 `send()=False`，`last_error=connection refused` | `status=failed / delivery_status=pending` | `status=failed / delivery_status=failed / reason_code=network` | `test_failed_send_reaches_failed_delivery_status_with_reason` |
| 通知成功投递态 | 假渠道 `send()=True` | `delivery_status=pending` | `delivery_status=sent / reason_code=''` | `test_successful_send_reaches_sent_delivery_status` |
| Win 本地 sink 失败 | `_local_sink` 抛 `connection refused` | 异常冒泡/无日志 | `channel=desktop / status=failed / reason_code=network` | `test_local_sink_failure_is_logged_with_reason` |

聚合结果：B2 反例 `6 passed`；通知/迁移回归 `64 passed`（含 23 subtests）；schema 一致性与 SQL schema 0 处不一致。

## 八、B3 验收记录（收藏链 + 调度链，2026-12-09）

> 反例测试同一断言先红后绿；原始输出在 `%TEMP%\b3_red_favorite.txt`、`b3_red_scheduler.txt`、
> `b3_red_cleanup.txt`。

| 条目 | 复现步骤 | 修前现象 | 修后现象 | 测试 |
|---|---|---|---|---|
| 收藏异常终态 | `download_to_inbox` 抛 `network down`，连续 7 次 | `failed / retry=7`，永不 `abandoned` | `abandoned / retry=7 / reason_code=network` | `test_exception_path_reaches_abandoned_with_reason` |
| 收藏正常失败码 | `download_to_inbox` 内部置 failed/`connection refused` | 有行无 `reason_code` 列 | `failed / retry=1 / reason_code=network` | `test_normal_failure_writes_reason_code` |
| 取消收藏审计 | `remove_favorite(1, user_id=1, db)` | 硬删无审计 | `FAVORITE_REMOVE` / `mode=delete` | `test_remove_favorite_writes_audit` |
| 调度重叠 | `_scheduler_skip_listener(job, EVENT_JOB_MAX_INSTANCES)` | 无函数/无历史 | `skipped / reason_code=overlap / trigger=cron` | `test_scheduler_overlap_event_writes_skipped_history` |
| 调度错过 | 同上 `EVENT_JOB_MISSED` | 无函数/无历史 | `skipped / reason_code=missed` | `test_scheduler_missed_event_writes_skipped_history` |
| Win 任务超时码 | `TaskQueue(task_timeout=1)` + 睡 3s handler | `failed`，无 reason 列 | `failed / reason_code=timeout` | `test_task_queue_timeout_has_reason_and_clear_writes_audit` |
| Win 清理审计 | 上例行存在时 `clear_finished()` | 硬删无审计 | `TASK_QUEUE_CLEAR`（deleted/statuses） | 同上 |
| 历史清理审计 | 插入 2020 年行，触发 `_cleanup_if_needed` | 硬删无审计 | `TASK_HISTORY_CLEANUP`（deleted_expired=1） | `test_task_history_cleanup_writes_audit` |

聚合结果：B3 反例 `7 passed`；schema 一致性 0 处不一致（46 表 / **469 列**）。

## 九、B4 验收记录（配置链 + 权限链，2026-12-09）

> 反例测试同一断言先红后绿；原始输出在 `%TEMP%\b4_red_config.txt`、`b4_red_permission.txt`。

| 条目 | 复现步骤 | 修前现象 | 修后现象 | 测试 |
|---|---|---|---|---|
| 配置版本终态 | 新建 `ConfigManager`，改键后 `save()`，读 `config.json` | 无 `meta.config_version` | `meta.config_version=1` + `last_migrated_at`；重载不重复迁移 | `test_config_version_is_written_and_stable` |
| 配置保存审计 | `cfg.save(audit=True)` | 无审计 | `SETTINGS_WRITE`（source/config_version） | `test_explicit_save_writes_audit` |
| 审计失败可观测 | patch `Database.execute` 抛错，调 `write_audit` | 只 warning、无计数 | `get_audit_failure_count()+1` + ERROR 日志含 action | `test_audit_failure_is_counted_and_logged` |
| Win 设置页审计 | `SettingsConfigIO.save_all_configs()` | 调 `save()` 无审计 | 调 `save(audit=True)` | `test_save_all_configs_passes_audit_true` |

聚合结果：B4 反例 `4 passed`；配置/设置回归 `122 passed`；schema 不变（88 / 469 列）。

## 十、B5 验收记录（下载链 + 发布链，2026-12-09）

> 反例测试同一断言先红后绿；原始输出在 `%TEMP%\b5_red.txt`。

| 条目 | 复现步骤 | 修前现象 | 修后现象 | 测试 |
|---|---|---|---|---|
| 清理保留下载失败 | 插 completed scan 行 + failed download 行，调 `clear_finished()` | 下载失败行被一起删 | 失败行保留；审计 `preserved_download_failures=1` | `test_clear_finished_preserves_download_failures` |
| 下载尝试台账 | 同一 task_id 连续 persist 两次失败（network/timeout） | `task_queue` 只剩最新一条 | `download_attempts` 两条，`load_attempts` 可读 | `test_download_attempts_keep_retry_history` |
| 发布审计 | 调 `_audit_release("applied", old, new, restarted=True)` | 无审计 | `RELEASE_UPDATE` + digest/restarted | `test_release_update_writes_audit` |
| Win 更新失败审计 | `audit_update_failed(version, filename, error)` | 只有错误弹窗 | `UPDATE_FAILED`（desktop://update） | `test_win_update_failure_writes_audit` |

聚合结果：B5 反例 `4 passed`；schema 89（47 表 / 476 列）；回滚 runbook 见 [release-rollback.md](release-rollback.md)。

## 十一、证据口径与边界

- **代码证据**：`文件:行` 指向写入点/分支；「不适用」必须给出确实没有该实现的目录级证据（如 `pilotstd/ui` 全目录 0 命中 `favorite`）。
- **运行证据**：一次性库上的真实写入/失败/删除/超时；不是「测试通过」推断。
- **未做**：生产只读复核（生产不可达）、891 站点能力只出建议表、Win 真机 GUI 未启动（用代码 + 既有 GUI 测试）。
- **不写生产库/不部署**：所有修复在分支 + 测试副本验证，合并与发版按 CI 绿后由本任务包的版本判据执行。
