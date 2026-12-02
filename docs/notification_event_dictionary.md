# PilotStd 通知事件字典

> **Q20 Final · 32 Events · Generated: 2026-07-22**
>
> **2026-11-29 更新（v0.222.0，通知内容颗粒度）**：本文件成文较早（32 事件时代），
> 事件总数与部分条目已过时；**当前权威清单是 `pilotstd/core/notification/event_spec_data.py`
> 的 47 个 EventSpec**（逐事件契约以代码 + `scripts/audit_notification_coverage.py` 为准）。
> 本批改动已在下方相关条目就地更新，并在文末追加「2026-11-29 变更记录」。

本文档是 Q20 事件通知系统全量重构的最终产物，记录全部通知事件的标准化规格。

---

## 事件总览

| 模块 | 事件数 | 事件列表 |
|------|:---:|------|
| 时效性检查 | 7 | standard_status_changed, standard_expired, standard_first_registered, validity_batch_report, validity_round_summary, validity_standard_failed, validity_system_failed |
| 扫描/导入 | 3 | scan_complete, scan_empty, auto_scan_failed |
| 查询 | 3 | batch_query_summary, query_failed, query_empty |
| 下载 | 2 | batch_download_complete, download_failed |
| 规范化 | 2 | normalize_complete, normalize_failed |
| 归档 | 4 | archive_complete, archive_failed, archive_abandoned, expire_standard_moved |
| 公告抓取 | 3 | announcement_fetch_complete, announcement_check_complete, announcement_fetch_failed |
| 废止处理 | 2 | expire_standard_moved, replacement_not_found |
| 系统运维 | 5 | auto_backup, image_update_available, worker_error, task_execution_failed, quota_exhausted |
| 用户交互 | 1 | date_reminder |

---

## 完整事件字典

### 1. 时效性检查 (7)

| 事件名 | 触发时机 | 级别 | 聚合/bypass | 字段规格 | 互斥/备注 |
|--------|---------|------|:---:|---------|---------|
| `standard_status_changed` | 标准状态发生变更（如现行→废止） | info/warning/error | 聚合 | `{"standard_number": "str [必填]", "old_status": "str [必填]", "new_status": "str [必填]", "is_expired": "bool [可选]", "changed_at": "str [可选]"}` | is_expired=True 时标题升级为 error |
| `standard_expired` | 标准确认废止（与 status_changed 同时触发） | error | 聚合 | `{"standard_number": "str [必填]", "old_status": "str [必填]", "new_status": "str [必填]"}` | 与 standard_status_changed 同时触发 |
| `standard_first_registered` | 新标准首次入库登记 | info | 聚合 | `{"standard_number": "str [必填]", "name": "str [可选]", "standards": "list [条件: 批量登记时]", "elapsed_ms": "int [可选]"}` | 支持单条/批量两种模式 |
| `validity_batch_report` | 一轮有效性检查的终态报告（2026-12-02 起一轮 1 条） | info/warning/error | 聚合 | `{"count": "int [必填]", "changed": "int [必填]", "failed": "int [必填]", "change_detail": "list [可选]", "failed_detail": "list [可选]", "adapter_status": "str [可选]"}` | 级别按失败数（N-02）：无失败 info / 部分失败 warning / 全部失败 error；中间"每 10 条进度"已删除 |
| `validity_round_summary` | 单轮有效性检查汇总 | info | 聚合 | `{"round": "int [可选]", "total_checks": "int [必填]", "total_changes": "int [必填]", "total_failures": "int [必填]", "change_list": "list[str] [可选]"}` | 每轮检查完成时发送 |
| `validity_standard_failed` | 单条标准有效性检查异常 | error | 聚合 | `{"standard_number": "str [必填]", "error": "str [必填]"}` | 适配器查询失败/超时 |
| `validity_system_failed` | 有效性检查系统级异常 | error | bypass | `{"error": "str [必填]", "context": "str [可选]"}` | 数据库断开等致命异常 |

### 2. 扫描/导入 (3)

| 事件名 | 触发时机 | 级别 | 聚合/bypass | 字段规格 | 互斥/备注 |
|--------|---------|------|:---:|---------|---------|
| `scan_complete` | 扫描完成且有结果 | info(w/结果)/warning(w/o结果) | 聚合 | `{"count": "int [必填]", "failed": "int [必填]"}` | **互斥: scan_empty** (count>0→complete, count=0→empty) |
| `scan_empty` | 扫描完成但无结果 | info | 聚合 | `{}` (无参) | **互斥: scan_complete** |
| `auto_scan_failed` | 定时扫描异常 | error | bypass | `{"path": "str [必填]", "error": "str [必填]"}` | 手动扫描异常不触发此事件 |

### 3. 查询 (3)

| 事件名 | 触发时机 | 级别 | 聚合/bypass | 字段规格 | 互斥/备注 |
|--------|---------|------|:---:|---------|---------|
| `batch_query_summary` | 批量查询完成（存在可解析结果且非"全未命中/全未识别"） | info（全成功）/warning（有未收录·未识别·待确认）/error（有站点失败） | 聚合 | `{"total": "int [必填]", "found": "int [必填]", "not_found": "int", "unrecognized": "int", "failed": "int", "pending": "int", "correlation_id": "str", "not_found_items": "list[str]", "unrecognized_items": "list[str]", "failed_items": "list[dict]", "results": "list [可选]"}` | **互斥: query_empty**；0.240.0 起按结果四分类分行，站点失败才 error |
| `query_failed` | **仅站点/网络/鉴权/配额异常**（0.240.0 四分类后收窄；未收录/未识别不再触发） | error | bypass | `{"standard_number": "str [必填]", "standard_name": "str", "error": "str [必填]"}` | 最多报 5 条防轰炸；正文含「重试/检查站点」建议 |
| `query_empty` | 批量查询全部未命中；或**全部输入未识别**（引导形态） | warning | 聚合 | `{"total": "int [必填]", "standards": "list[str]", "unrecognized": "list[str]", "unrecognized_total": "int", "name_only": "bool"}` | **互斥: batch_query_summary**；引导形态标题「标准号未识别」，附原输入前 5 条 + 名称搜索建议 |

### 4. 下载 (2)

| 事件名 | 触发时机 | 级别 | 聚合/bypass | 字段规格 | 互斥/备注 |
|--------|---------|------|:---:|---------|---------|
| `batch_download_complete` | 批量下载全部完成；**收藏下载链每次运行结束时也发此事件作为运行汇总** | info(w/o失败)/warning(w/失败) | 聚合 | `{"total": "int [必填]", "success": "int [必填]", "failed": "int [必填]", "skipped": "int [必填]"}` | skipped 含采标+已存在两种跳过；收藏链按批汇总即用此事件（一次运行 1 条，替代逐条 started/failed/complete） |
| `download_failed` | 收藏下载单文件失败 | error | 聚合（代码 v1.1 起无 bypass） | `{"standard_number": "str [必填]", "error": "str [必填]"}` | 仅收藏定时下载触发；批量路径默认按批汇总，逐条发由 `notify_per_record=True` 或 `download_to_inbox(notify=True)` 触发 |

### 5. 规范化 (2)

| 事件名 | 触发时机 | 级别 | 聚合/bypass | 字段规格 | 互斥/备注 |
|--------|---------|------|:---:|---------|---------|
| `normalize_complete` | 批量规范化完成 | info | 聚合 | `{"total": "int [必填]", "success": "int [必填]", "failed": "int [必填]"}` | success = len(results) |
| `normalize_failed` | 规范化流程异常 | error | bypass | `{"total": "int [必填]", "error": "str [必填]"}` | 异常后 re-raise 不改变原有行为 |

### 6. 归档 (4)

| 事件名 | 触发时机 | 级别 | 聚合/bypass | 字段规格 | 互斥/备注 |
|--------|---------|------|:---:|---------|---------|
| `archive_complete` | 归档完成（含 count=0） | info | 聚合 | `{"count": "int [必填]", "total": "int [2026-11-29 起]", "success": "int [2026-11-29 起]", "failed": "int [2026-11-29 起]", "failed_items": "list [2026-11-29 起]", "elapsed_ms": "int [2026-11-29 起]", "directories": "list[str] [可选]", "category_stats": "dict [可选]"}` | **一批一条**（批量链路 `archive_standards(notify=False)` 抑制逐条，由 `batch_download_complete` 运行汇总承载）；正文 ≤6 行：本批总数/成功/失败/跳过 + 失败号 top3 + 耗时 |
| `archive_failed` | 部分文件归档失败 | error | bypass | `{"count": "int [必填]", "error": "str [必填]"}` | result["failed"]>0 时触发 |
| `archive_abandoned` | 重试上限（7 次）均失败，或业务终态跳过（采标版权受限 / 非国标） | error | bypass | `{"standard_info": "str [必填]", "error": "str [必填]"}` | 收藏下载链放弃分支 / 终态跳过分支触发（favorite_chain_processor；跳过分支一次即终态，不消耗重试窗口） |
| `expire_standard_moved` | 废止标准移入过期作废目录 | info | 聚合 | `{"standard_number": "str [必填]", "target_path": "str [必填]"}` | 与 archive_complete 同时触发，互不替代 |

### 7. 公告抓取 (3)

| 事件名 | 触发时机 | 级别 | 聚合/bypass | 字段规格 | 互斥/备注 |
|--------|---------|------|:---:|---------|---------|
| `announcement_fetch_complete` | 公告抓取**新增/异常**（2026-11-29 起与 summary 分工） | info | 聚合 | `{"count": "int [必填]", "source": "str [可选]", "gb_count/hb_count/db_count": "int [可选]", "announcements": "list [可选]", "failed_sites": "list[str] [可选]", "failed_count": "int [可选]"}` | **只发新增/异常**：无新增且无失败站点时不发（原"新增 0 条"噪声已消除）；正文列新增标题（≤10）与异常站点 |
| `announce_fetch_summary` | 公告抓取**逐站计数/失败**（2026-11-29 起为计数唯一载体） | info/warning | 聚合 | `{"adapters": "list [必填]", "total_count": "int [必填]", "has_error": "bool [必填]"}` | 有适配器明细时总发；与 `announcement_fetch_complete` 分工见上 |
| `announcement_check_complete` | 公告检查完成 | info/warning/error | 聚合 | `{"source": "str [可选]", "total_announcements": "int [必填]", "gb_count": "int [必填]", "hb_count": "int [必填]", "db_count": "int [必填]", "total_standards": "int [必填]", "failures": "int [可选]"}` | 全失败→error，部分失败→warning |
| `announcement_fetch_failed` | 公告抓取全站点失败 | error | bypass | `{"source": "str [必填]", "error": "str [必填]"}` | total_announcements=0 且 failures>0 时触发 |

### 8. 废止处理 (1) — expire_standard_moved 见归档模块

| 事件名 | 触发时机 | 级别 | 聚合/bypass | 字段规格 | 互斥/备注 |
|--------|---------|------|:---:|---------|---------|
| `replacement_not_found` | 替代标准查找失败（所有适配器均未找到） | warning | bypass | `{"standard_number": "str [必填]", "searched_sources": "list[str] [条件: 非空时存在]"}` | searched_sources 为空时降级提示"未配置搜索源" |

### 9. 系统运维 (5)

| 事件名 | 触发时机 | 级别 | 聚合/bypass | 字段规格 | 互斥/备注 |
|--------|---------|------|:---:|---------|---------|
| `auto_backup` | 每周自动备份数据库（`mode=drill` 为备份可恢复性演练结果） | info(成功无告警)/warning(成功但有告警)/error(失败或校验未通过) | bypass | `{"success": "bool [必填]", "backup_path": "str [条件: 成功时]", "size_mb": "float [条件: 成功时]", "error": "str [条件: 失败或告警时]", "mode": "str [条件: 演练]", "elapsed_ms": "int [可选；≥5 分钟判耗时告警]"}` | 每周日凌晨 3 点执行；成功但 `size_mb`≤0（大小无法读取）或耗时异常 ⇒ warning（N-02 三态，0.246.0） |
| `image_update_available` | 镜像新版本可用 / 检查失败 | info/error | bypass | `{"error": "str [条件: 失败时]", "old_digest": "str [条件: 成功时]", "new_digest": "str [条件: 成功时]", "release_notes": "str [可选]"}` | 向下兼容: old_version/new_version 回退读取 |
| `worker_error` | 后台 Worker 线程异常 | error | bypass | `{"worker": "str [必填]", "error": "str [必填]", "traceback": "str [可选]"}` | pending_query_dialog 中的 Worker |
| `task_execution_failed` | APScheduler 定时任务执行异常 | error | bypass | `{"task_name": "str [必填]", "error": "str [必填]"}` | 全局 error listener 触发 |
| `quota_exhausted` | 适配器日配额首次耗尽 | warning | bypass | `{"site_name": "str [必填]", "quota_limit": "str [必填]", "reset_time": "str [必填]"}` | 每站点每日仅触发一次，跨天自动重置 |
| `notification_delivery_failed` | 通知系统自身投递失败（连败 / 窗口失败率超阈） | error | 实时（bypass） | `{"channel": "str [必填]", "reason": "str [必填]", "samples": "int", "failures": "int", "consecutive": "int", "error_type": "str [2026-11-29 起]"}` | 按「渠道 + 错误类型（network/auth/rate_limit/other）」**1 小时窗口聚合**，正文带失败计数；不订阅（subscribable=False） |
| `notification_delivery_recovered` | 通知渠道从告警态恢复（2026-11-29 新增） | info | 实时（bypass） | `{"channel": "str [必填]", "failures": "int [必填]", "downtime_seconds": "int [必填]"}` | 告警后连续成功达阈值才发，**一次告警配一条**；正文给出告警期失败数与中断时长；不订阅 |

### 10. 用户交互 (1)

| 事件名 | 触发时机 | 级别 | 聚合/bypass | 字段规格 | 互斥/备注 |
|--------|---------|------|:---:|---------|---------|
| `date_reminder` | 标准实施日期到期提醒 | info | 聚合 | `{"standard_number": "str [必填]", "std_name": "str [必填]", "days_before": "int [必填]", "remind_type": "str [必填]"}` | 提前 30/15/7/0 天各提醒一次 |
| `trust_ip_update` | 企业微信可信 IP 变更 | info/warning | bypass | `{"title": "str [必填]", "body": "str [必填]", "ip": "str [可选]", "update_time": "str [可选]", "status": "str [可选]"}` | "失败"关键词触发 warning 级别 |

---

## 互斥对显式标注

| 互斥对 | 条件 A | 条件 B |
|--------|--------|--------|
| `scan_complete` ↔ `scan_empty` | count > 0 | count = 0 |
| `batch_query_summary` ↔ `query_empty` | 存在可解析结果且非全未命中/全未识别 | 全部可解析输入未命中，或全部输入未识别（引导形态） |

## 同时触发事件

| 组合 | 场景 | 关系 |
|------|------|------|
| `standard_status_changed` + `standard_expired` | 标准状态变更为"已废止"时 | 同时触发，互不替代 |
| `archive_complete` + `expire_standard_moved` | 废止标准归档完成时 | expire_standard_moved 按废止条目逐条触发 |

## 聚合策略

| 策略 | 事件数 | 事件列表 |
|------|:---:|------|
| 聚合（aggregated） | 18 | archive_complete, standard_status_changed, standard_expired, standard_first_registered, validity_batch_report, validity_round_summary, validity_standard_failed, scan_complete, scan_empty, batch_query_summary, query_empty, batch_download_complete, normalize_complete, announcement_fetch_complete, announcement_check_complete, expire_standard_moved, date_reminder, (trust_ip_update=info 时) |
| 实时（bypass） | 14 | auto_scan_failed, query_failed, download_failed, normalize_failed, archive_failed, archive_abandoned, announcement_fetch_failed, replacement_not_found, auto_backup, image_update_available, worker_error, task_execution_failed, quota_exhausted, validity_system_failed |

## 事件构建器文件索引

| 文件 | 事件数 | 事件列表 |
|------|:---:|------|
| `_builders_system.py` | 8 | archive_complete, auto_backup, announcement_check_complete, fallback, image_update_available, trust_ip_update, worker_error, task_execution_failed, announcement_fetch_failed, quota_exhausted |
| `_builders_batch.py` | 16 | announcement_fetch_complete, batch_download_complete, batch_query_summary, auto_scan_failed, download_failed, archive_abandoned, normalize_complete, scan_complete, date_reminder, scan_empty, query_failed, query_empty, archive_failed, normalize_failed, expire_standard_moved, replacement_not_found |
| `_builders_validity.py` | 8 | standard_status_changed, standard_expired, standard_first_registered, validity_batch_report, validity_round_summary, validity_standard_failed, validity_system_failed |
| `_builders_archive.py` | 2 | archive_complete（正文/失败明细块，2026-11-29 从 `_builders_batch` 拆出）、failed_items 渲染 |
| `_builders_system_health.py` | 2 | notification_delivery_failed, notification_delivery_recovered（2026-11-29 新增/拆出） |

---

## 2026-11-29 变更记录（v0.222.0 · 通知内容颗粒度 P0/P1）

来源：`docs/ops/2026-11-29-notification-granularity-audit.md`（PR #76 近 7 日生产实测）+ 决策 D-60。

1. **批级汇总（P0）**：`archive_complete` / `standard_first_registered` 一次运行/一批只发 1 条；
   `standard_first_registered` 载荷 `standards` 列表化（构建器本就支持单条/批量两模式）。
   批量下载链经 `archive_standards(notify=False)` 抑制逐条，由 `batch_download_complete` 运行汇总承载。
   单条归档/手动路径仍逐条发。
2. **公告分工（P0）**：`announce_fetch_summary` = 逐站计数；`announcement_fetch_complete` = 只带
   新增公告（标题）/异常站点，**无新增无失败不发**；定时与手动路径同一分工。
3. **降噪（P1）**：`notification.suppress_nochange` 默认 True（`scan_empty` / 0 新增检查默认抑制，
   抑制写 info 日志；D-38 部分改判）；`notification_delivery_failed` 按渠道+错误类型 1 小时聚合，
   新增 `notification_delivery_recovered` 恢复通知。
4. **正文信息量（P1）**：`archive_complete` / `standard_first_registered` / `batch_download_complete` /
   日常桶聚合（旧日志 `daily`）补 counts / 失败明细 top N / 耗时，正文 ≤6 行。
5. **新增事件**：`notification_delivery_recovered`（system_health、subscribable=False）；事件总数 45 → **46**。

---

*本文档由 Q20 第三批修复完成后自动生成，与代码状态一致。字段规格以构建器源码 `data.get()` 调用为准。*
