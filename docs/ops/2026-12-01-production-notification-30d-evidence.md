# 生产通知/任务粒度 30 天只读证据附录（2026-12-01）

> 配套：`docs/plans/2026-12-01-granularity-acceptance-matrix.md`（矩阵与缺陷清单）。
> 环境：生产 Docker `http://192.168.1.18:9028`；采集时 `/api/health` = `version=15dd554c`、
> `schema_version=78`、status=ok（2026-11-30 22:20 左右，Asia/Shanghai）。
> **版本说明**：0.237（PR #98，查询汇总级别语义 + 企微文本去重）于 2026-11-30 22:25 合并，
> 晚于本次采集 ⇒ 本附录数据是 **0.237 修复前的基线**；0.237 修复后的正文/级别效果需按
> 验收矩阵的"生产复核"子项重新取样。
> 凭证：`config/docker_creds.json` 按行正则读取；**本附录不含任何密码/令牌/token**。
> 只读自证：仅使用 `POST /api/login`（换会话）、`POST /query`（仅单条 `SELECT`/`PRAGMA`，
> 共享层 `scripts/ops/_probe_common.py` 强制校验）与 `GET` 只读端点；
> 未执行任何 INSERT/UPDATE/DELETE/VACUUM，未调用任何业务写 API。

## 1. 数据源与口径

| 项 | 值 |
|---|---|
| 时间窗 | `notification_log.sent_at >= datetime('now','-30 days')`，实测覆盖 2026-10-31 ~ 2026-11-30 |
| 总行数 | **2438** |
| 渠道 × 投递状态 | telegram success 626 / failed 577；wechat success 1179 / failed 56 |
| level | `notification_log` **无 `level` 列**（`PRAGMA table_info` 确认）；level 是 API 派生字段（`docker/api/notification_logs.py::_business_level`），本附录的 level 数据来自只读 API `/api/notification/logs/stats/distribution` 与 `/api/notification/logs` 抽样，**不是** SQL 列 |
| 部署分界 | id=4755（11-30 08:00，body 为空）→ id=4756（11-30 20:05，body 非空）；生产版本 `15dd554c`/schema 78 为采集时版本。历史行不回填，下文区分"部署前/部署后" |

## 2. 每日条数（30 天）

| 日期 | 条数 | 备注 |
|---|---:|---|
| 10-31 | 42 | |
| 11-01 | 48 | |
| 11-02 | 39 | |
| 11-03 | 37 | |
| 11-04 | 32 | |
| 11-05 | 81 | |
| 11-06 | 20 | |
| **11-07** | **1289** | 单日异常尖峰：`batch_summary`（标题"归档完成"）telegram/wechat 各 598 条 |
| 11-08 | 16 | |
| 11-09 | 20 | |
| 11-10 | 20 | |
| 11-11 | 28 | |
| 11-12 | 16 | |
| 11-13 | 36 | |
| 11-14 | 121 | |
| 11-15 | 153 | |
| 11-16 | 53 | |
| 11-17 | 78 | |
| 11-18 | 30 | |
| 11-19 | 45 | |
| 11-20 | 18 | |
| 11-21 | 10 | |
| 11-22 | 11 | |
| 11-23 | 10 | |
| 11-24 | 8 | |
| 11-25 | 14 | |
| 11-26 | 15 | |
| 11-27 | 14 | |
| 11-28 | 53 | |
| 11-29 | 11 | |
| 11-30 | 70 | 部署日：21:57 起出现 v0.233 分段文案 |

> 说明：11-07 的 1196 条"归档完成"是历史逐条/逐批聚合风暴（v0.222 批级收敛前的数据），
> 不属于当前代码行为；但它说明"历史数据不可按真实事件统计"（`event_type` 落成类别名）。

## 3. 事件 × 渠道 × 投递状态 × body 空率（30 天）

| event_type | notify_event | 渠道 | 条数 | success | failed | body 空 | body 含 title |
|---|---|---|---:|---:|---:|---:|---:|
| batch_summary | batch_summary | wechat | 692 | 692 | 0 | 0 | 691 |
| batch_summary | batch_summary | telegram | 668 | 124 | 544 | 0 | 667 |
| security_alert | security_alert | wechat | 137 | 122 | 15 | 0 | 136 |
| security_alert | security_alert | telegram | 125 | 124 | 1 | 0 | 125 |
| expire_standard_moved | task_result | telegram | 50 | 50 | 0 | 50 | 0 |
| expire_standard_moved | task_result | wechat | 50 | 50 | 0 | 50 | 0 |
| task_result | task_result | telegram | 41 | 40 | 1 | 0 | 41 |
| task_result | task_result | wechat | 41 | 33 | 8 | 0 | 41 |
| daily | user_activity | telegram | 34 | 34 | 0 | 0 | 34 |
| daily | user_activity | wechat | 32 | 29 | 3 | 0 | 32 |
| announce_fetch_summary | user_activity | telegram | 31 | 29 | 2 | 31 | 0 |
| announce_fetch_summary | user_activity | wechat | 31 | 28 | 3 | 31 | 0 |
| announcement_fetch_complete | user_activity | telegram | 30 | 28 | 2 | 30 | 0 |
| announcement_fetch_complete | user_activity | wechat | 30 | 27 | 3 | 30 | 0 |
| scan_empty | task_result | telegram | 29 | 28 | 1 | 28 | 1 |
| scan_empty | task_result | wechat | 29 | 26 | 3 | 28 | 1 |
| archive_complete | batch_summary | telegram | 22 | 12 | 10 | 11 | 0 |
| archive_complete | batch_summary | wechat | 22 | 11 | 11 | 11 | 0 |
| standard_first_registered | task_result | telegram | 22 | 12 | 10 | 10 | 12 |
| standard_first_registered | task_result | wechat | 22 | 22 | 0 | 10 | 12 |
| standard_status_changed | schedule_reminder | telegram | 22 | 22 | 0 | 22 | 0 |
| standard_status_changed | schedule_reminder | wechat | 22 | 22 | 0 | 22 | 0 |
| scan_complete | task_result | telegram | 21 | 19 | 2 | 5 | 16 |
| scan_complete | task_result | wechat | 21 | 20 | 1 | 5 | 16 |
| task_failure | task_failure | telegram | 17 | 17 | 0 | 0 | 17 |
| task_failure | task_failure | wechat | 17 | 17 | 0 | 0 | 17 |
| announcement_check_complete | user_activity | telegram | 16 | 15 | 1 | 10 | 4 |
| announcement_check_complete | user_activity | wechat | 16 | 13 | 3 | 10 | 4 |
| notification_delivery_failed | system_health | telegram | 15 | 15 | 0 | 15 | 0 |
| batch_query_summary | batch_summary | telegram | 13 | 13 | 0 | 0 | 13 |
| batch_query_summary | batch_summary | wechat | 13 | 13 | 0 | 0 | 13 |
| anomaly_alert | anomaly_alert | telegram | 8 | 8 | 0 | 0 | 8 |
| anomaly_alert | anomaly_alert | wechat | 8 | 7 | 1 | 0 | 8 |
| query_failed | task_failure | telegram | 8 | 8 | 0 | 0 | 0 |
| query_failed | task_failure | wechat | 8 | 8 | 0 | 0 | 0 |
| schedule_reminder | schedule_reminder | telegram | 8 | 8 | 0 | 0 | 8 |
| schedule_reminder | schedule_reminder | wechat | 8 | 8 | 0 | 0 | 8 |
| notification_delivery_failed | system_health | wechat | 6 | 6 | 0 | 6 | 0 |
| auto_backup | task_result | telegram | 5 | 5 | 0 | 5 | 0 |
| auto_backup | task_result | wechat | 5 | 4 | 1 | 5 | 0 |
| 其余（test/trust_ip_update/notification_credential_changed/query_empty/batch_download_complete/task_progress/favorite_created/auto_pipeline_summary/data_reconcile_alert/defense_probe_alert） | — | — | 合计 62 | — | — | 部分 | — |

（完整逐事件原始数据超过 40 行，上表列 ≥5 条的项；`title 含 body` 列 = `body LIKE '%'||title||'%'`。）

## 4. body 空率：部署前 vs 部署后

| 分组 | 样本数 | body 空 | 空率 |
|---|---:|---:|---:|
| 部署前（sent_at < 2026-11-30T12:00，含历史） | 2378 | **437** | 18.4% |
| 部署后（sent_at ≥ 2026-11-30T12:00，id 4756 起） | **60** | **0** | 0% |

部署前 30 天空 body 按事件（= 437 全部）：

| event_type | 空条数 |
|---|---:|
| expire_standard_moved | 100 |
| announce_fetch_summary | 62 |
| announcement_fetch_complete | 60 |
| scan_empty | 56 |
| standard_status_changed | 44 |
| archive_complete | 22 |
| notification_delivery_failed | 21 |
| announcement_check_complete | 20 |
| standard_first_registered | 20 |
| auto_backup / scan_complete | 10 / 10 |
| batch_download_complete | 6 |
| notification_credential_changed | 4 |
| auto_pipeline_summary / defense_probe_alert | 1 / 1 |

**结论**：v0.232 的 `ensure_body` 修复在生产部署后生效（60/60 非空）；历史 437 条空 body 属于
"数据不回填 + 日志页无空白标记"，见缺陷 C-01。

## 5. 标题重复（正文含标题）——30 天

- SQL：`body LIKE '%'||title||'%'` 命中 **1945 / 2438 = 79.8%**（title 非空 2438，空 title 0）。
- lead 独立采集（首行 = title，更严格口径）：`batch_summary` 1238、`security_alert` 253、
  `daily` 39、`task_result` 24、`anomaly_alert` 14、`favorite_created` 2、`scan_empty` 2。
- 真实样本（id 4815 / 4814，`batch_query_summary`）：
  ```
  ⚠️ 警告
  标准查询完成

  查询完成，共 367 条结果
  ```
  首行级别前缀、次行标题（= `title` 列"标准查询完成"），第三行起才是业务计数；且"367 条结果"
  是**总数**（扫描 407 个文件中识别 367 个），不是命中数（见 Q-04）。
- 部署后抽样：`batch_query_summary` 13/13、`scan_complete` 4/4、`scan_empty` 1/1 仍含 title
  （0.237 正在修 webhook 文本重复；body 组装根因在 `aggregate_buffer.py:512-523`，见 N-03）。

## 6. 级别分布（API 派生，非 SQL 列）

| 窗口 | total | info | warning | error |
|---|---:|---:|---:|---:|
| 30 天 | 2438 | 2072 | 295 | 71 |
| 7 天 | 195 | 160 | 16 | 19 |
| 最近 200 条 API 抽样 | 200 | 162 | 19 | 19 |

级别异常样本（证明 API 派生不可靠）：

| id | event_type | API level | 实际内容 | 应为 |
|---|---|---|---|---|
| 4801/4800 | scan_complete | **info** | 标题/正文"扫描完成（28 个无法识别）"（builder 设 `level="warning" if failed>0`） | warning |
| 4790/4791 | scan_complete | **info** | "扫描完成（451 个无法识别）" | warning |
| 4815/4814 | batch_query_summary | **info** | 正文首行 `⚠️ 警告`（聚合消息实际级别 warning） | warning |
| 4733/4734 | batch_download_complete | **info** | 多级别事件，级别未落库 | 取决于 failed |

- 200 条抽样中 **59 条 level=info 的正文含"失败/警告/无法/未找到/放弃"措辞**（抽查口径），
  即"失败却 info"在生产可复现。
- 投递失败但 level=info 的样本（同一抽样）：`archive_complete` 10、`standard_first_registered` 10、
  `announcement_fetch_complete` 2、`announce_fetch_summary` 2、`scan_complete` 1、
  `announcement_check_complete` 1、`batch_download_complete` 1、`scan_empty` 1。

## 7. 投递失败原因（error_msg 文本聚类，30 天）

| event_type | channel | error_msg 摘要 | 条数 |
|---|---|---|---:|
| batch_summary | telegram | `HTTP 429: Too Many Requests: retry after 60` | 312 |
| batch_summary | telegram | 同上 retry after 39 | 103 |
| batch_summary | telegram | 同上 retry after 5 | 97 |
| batch_summary | telegram | 同上 retry after 40 | 20 |
| security_alert | wechat | `notification.channel.wechat.token_failed: <urlopen error Tunnel connection failed: 400 Bad Request>` | 14 |
| archive_complete | wechat | 同上（企微 token/隧道 400） | 11 |
| archive_complete / batch_summary / standard_first_registered | telegram | `ConnectTimeoutError(... api.telegram.org ...)` / `Read timed out` | 10 / 10 / 10 |
| task_result / daily / announce_fetch_summary | wechat | 企微 token_failed（隧道 400） | 8 / 5 / 3 |

- Telegram 429 合计 532 条（限流），与 `batch_summary` 11-07 风暴同源；企微失败集中在
  "token_failed / Tunnel connection failed 400"（凭证/代理侧，非文案）。
- **安全观察（不在本附录复制内容）**：telegram 失败行的 `error_msg` 里出现
  `bot<id>:<secret>` 片段（`requests` 异常字符串带完整 URL 所致）。属凭据明文落库，
  已列缺陷 N-05，处置需安全 lane + 用户决策（轮换）。
- 投递失败告警链：`notification_delivery_failed` 21 行（telegram 15 / wechat 6），说明
  "告警器自身"也受同一出口影响。

## 8. 任务 / 管道 / 下载侧证据

### 8.1 `task_execution_history`（30 天）

- **全部 success：0 error / 0 skipped**（15 个任务，合计 7026 行记录）：

| task_name | 次数 | 最近结束 |
|---|---:|---|
| task_progress_report | 2001 | 11-30 14:18 UTC |
| release_suppressed | 2000 | 11-30 14:16 UTC |
| validity_queue_drain | 2000 | 11-30 14:18 UTC |
| auto_health_check | 726 | 11-30 14:00 UTC |
| download_retry_drain | 134 | 11-30 14:18 UTC |
| auto_announce / auto_archive_retry / auto_scan / date_reminder | 30 × 4 | 11-29~11-30 |
| notification_cleanup / pending_missing_check / retention_cleanup | 8 / 8 / 6 | 11-23~11-29 |
| adapter_health / data_reconcile / defense_probe | 1 / 1 / 1 | 11-29~11-30 |

> 与同期"通知投递失败 633 行、扫描 451 个无法识别、查询失败 16 行"形成对照：任务层全绿，
> 部分失败不可见（缺陷 T-01）。

### 8.2 `pipeline_runs`（30 天）

- 仅 **3 行**：`completed/scan` 2 行（11-02、11-30 12:06）、`failed/query` 1 行
  （11-11 13:54，错误 `No such file or directory: '/app/config/site_capab...'`）。
- `step_results` 键：`scan`=[total,pdf_count,word_count,dup_skipped,files]；
  `query`=[count]。**无 download/normalize/archive 阶段记录、无阶段耗时、无 run 终态**。
- 2026-11-30 22:00~22:11 的连续 Web 管道（scan_complete 多条）没有留下管道记录（取证子项 T-02）。

### 8.3 `favorite_downloads`（全量）

| status | 条数 | 备注 |
|---|---:|---|
| done | 93 | 其中 6 条 `error_message`="归档超时：文件未被扫描器处理"（done 但带错误文本） |
| abandoned | 45 | 全部 `retry_count=7`；原因文本：版权受限自动跳过（多数）、归档器未登记进索引（GB 30865.1/31422.1/3609.x 等） |
| pending | 2 | — |

> 说明：失败原因文本可读，但没有 `error_type/reason_code` 结构字段，且无"失败发生在哪一阶段"字段
> （缺陷 D-01/D-02）。

### 8.4 `task_queue`（下载任务）

- `download` 状态：failed 6 / skipped 2。
- 6 条 failed 的 `error_log` 原文：`非国标标准（代号=ASME/SH/SH_T/HJ，source_site=csres），无下载适配器`
  （5 条）、`无法获取下载标识(hcno): GB 50016-2006（openstd 搜索页未匹配到该标准号…）`（1 条）。
- `json_extract(result_json,'$.reason_code')` **6 条全为空串**——而 `failures.py` 已定义 7 类分类；
  这 6 条 last_at=11-29 13:06，需确认是否分类功能上线前旧行（缺陷 D-03 待验证子项）。

### 8.5 键污染抽查（排除"名称混入落库键"假设）

| 表 | 抽样 | 标准号列含中文（名称混入） |
|---|---:|---:|
| pending_lookup | 999 | 0 |
| standard_validity | 1019 | 0 |
| announcement_record | 5000 | 0 |
| file_index | 820（四要素） | `no_number=0, no_year=0, no_code=0` |

> 结论：名称混输问题发生在**查询请求输入层**（未落库），不是落库键污染；因此修复点在输入解析/
> 结果分类层（Q-01/Q-05/Q-09），无需数据清洗（除非后续发现历史 pending 脏键）。

## 9. 查询失败通知正文样本（名称+编号混输的实证）

30 天 `query_failed` 16 行（8 个事件 × 2 渠道），典型聚合正文（id 4812/4813、4808/4809）：

```
📦 聚合通知（5 条）
• GB 防护服装 化学防护服的选择、使用和维护 24536-2025 查询失败：未找到匹配结果
• GB 建筑设计防火规范 50016-2018 查询失败：未找到匹配结果
• GB 工业车辆 安全要求和验证 第1部分 自行式工业车辆(除无人驾驶车辆伸缩臂式叉车和载运车) 10827.1-2014
• GB 防火门 12955-2024 查询失败：未找到匹配结果
• GB 防护服装 化学防护服 24539-2025 查询失败：未找到匹配结果
```

- 本地复现（v0.235 工作树）：`parse_std_number("GB 防护服装 … 24536-2025")` → `None`；
  `parse_std_number("TSG 特种设备安全技术规范制定导则 1-2014")` → `None`
  （0.238 lane 正在修）。
- 同批 5 条/批的 `query_failed` 说明"名称 + 编号"是**高频输入形态**，不是个别脏数据；
  修复后需按 Q-01 验收标准复核"逐行无法识别/已识别"分类。

## 10. 只读自证与敏感信息处置

- 调用清单：`POST /api/login` ×1（白名单，仅创建会话）；`POST /query` ×N（全部为单条
  `SELECT`/`PRAGMA`，共享层 `_assert_read_only_sql` 校验，无写关键字）；`GET /api/health`、
  `/api/notification/logs`、`/api/notification/logs/stats/distribution` 等只读端点。
  未调用任何业务写 API。
- 输出文件（`%TEMP%`，未入库）：`granularity_probe_out.json`、`granularity_probe2_out.json`、
  `granularity_probe3_out.json`、`granularity_probe4_out.json`、`granularity_probe5_out.json`
  （采集完成后已删除/不提交；本附录只保留脱敏统计）。
- **敏感信息**：`notification_log.error_msg` 存在渠道 token 明文片段（见 §7），本附录不复制；
  已列 N-05 缺陷，建议轮换 + 落库前统一脱敏。其它样本中的标准号/文件名属业务数据，未脱敏的必要
  证据保留（与既有 ops 文档口径一致）。

## 11. 历史 vs 新数据：可统计口径边界（C-01，2026-12-01 收口）

> **结论先行**：历史数据**不回填、不追改**（不可逆，且真实级别/真实事件已丢，回填只能造假）。
> 统计 / 验收 / 告警只允许在「明确分界版本之后写入的行」上做；跨分界线的全量聚合只能当
> "量级参考"，不能当指标结论。

### 11.1 分界点（按版本，不按日期断言）

| 能力 | 可信起点 | 分界前的历史行状态 |
|---|---|---|
| `level` 真实业务级别 | **v0.242.0（迁移 v79）** 起写入 `msg.level` | 迁移时**保守回填**：事件声明唯一级别的事件取真实级别；多级别事件一律 `info`（不可当真实级别） |
| `body` 非空 | **v0.232.0** 起（`ensure_body` 落库出口） | 部署前 437 条空 body（15 事件，见 §4），不可按"正文信息量"统计 |
| `body` 不含标题/级别前缀 | **v0.240.0** 起（正文契约，构建/发送/落库三出口） | 30 天 `body LIKE '%'||title||'%'` = 1945/2438（79.8%），历史 body 不可直接展出/统计 |
| `event_type` 为真实事件 | **v0.237.0** 起聚合行取首条真实事件名（0.240/0.242 继续收敛） | 历史聚合行 `event_type=batch_summary` 1360 行（类别名，真实事件已丢）；`notify_event` 类别字段历史**可用** |
| `failed_items.error_type` 真实分类 | **v0.243.0** 起（D-01） | 历史 `archive_complete` 明细 0 条 / 恒 `unknown`，只能看"有没有失败"不能看"失败类型" |
| `error_msg` 凭据脱敏 | **v0.242.0** 起（N-05） | 历史 `error_msg` 可能含 bot token / webhook 明文（§7）⇒ **禁止导出/外发/进报告** |

分界以 `version`（`/api/health` 的 `version`）为准：同一部署前的行即使 `id` 很大也按历史处理；
下文的 `:since` 指**部署记录里的实际时刻**（以 `/api/health` 版本佐证），不要在统计里写死日期。

### 11.2 字段级可信度矩阵

| 字段 | 历史（分界前） | 新数据（分界后） | 可否用于统计断言 |
|---|---|---|---|
| `sent_at` / `channel` / `status` | 可信 | 可信 | ✅ 全量可用 |
| `notify_event`（类别名） | 可信（8 行 `test` 事件为空） | 可信 | ✅ 历史/新数据都可按类别统计 |
| `event_type`（真实事件） | ❌ 聚合行是类别名 | ✅ | ⚠️ 仅新数据；聚合行按首条事件归类，**行数 ≠ 事件数**（看 `aggregated_count`） |
| `level` | ⚠️ 保守回填值 | ✅ 真实级别 | ⚠️ 历史只可用于"事件声明唯一级别"的事件；多级别事件不可断言 |
| `title` | 可信（但无对象/批次） | 可信（v0.242 起带数量/对象） | ⚠️ 历史标题不可用于区分批次 |
| `body` | ❌ 18.4% 空、79.8% 重复标题 | ✅ 非空、无标题/级别前缀 | ❌ 历史不可统计；新数据可 |
| `failed_items[].error_type` | ❌ 恒 `unknown`/空 | ✅ 分类 | ❌ 历史不可统计失败类型 |
| `error_msg` | ❌ 可能含凭据明文 | ✅ 已脱敏 | ❌ 历史永不可外发（可本地排障、导出前必须脱敏） |

### 11.3 可用的只读查询示例（admin 只读 SQL / 只读 API；不写库）

```sql
-- ① 新数据 level 分布（只取分界后写入的行；:since = 部署 v0.242+ 的实际时刻）
SELECT level, COUNT(*) AS n
FROM notification_log
WHERE sent_at >= :since
GROUP BY level ORDER BY n DESC;

-- ② 历史多级别事件：level 是回填值，不能据此算"失败率"（只做基线参考）
SELECT event_type, COUNT(*) AS rows, SUM(level = 'info') AS info_rows
FROM notification_log
WHERE sent_at < :since
  AND event_type IN ('archive_complete', 'normalize_complete',
                     'announcement_fetch_complete', 'batch_query_summary')
GROUP BY event_type;

-- ③ 新数据 body 契约验收：空 body = 0；含标题占比 < 1%（v0.232/0.240 起）
SELECT COUNT(*) AS rows,
       SUM(CASE WHEN body = '' THEN 1 ELSE 0 END) AS empty_body,
       SUM(CASE WHEN title <> '' AND instr(body, title) > 0 THEN 1 ELSE 0 END) AS with_title
FROM notification_log
WHERE sent_at >= :since;

-- ④ 历史基线（只与 §4/§5 对照，禁止与新数据混进同一指标）
SELECT SUM(CASE WHEN body = '' THEN 1 ELSE 0 END) AS legacy_empty_body,
       SUM(CASE WHEN title <> '' AND instr(body, title) > 0 THEN 1 ELSE 0 END) AS legacy_with_title
FROM notification_log
WHERE sent_at < :since;

-- ⑤ 聚合行：行数 ≠ 事件数（按 event_type 统计时必须区分，0.237 起 aggregated_count 可信）
SELECT SUM(CASE WHEN COALESCE(aggregated_count, 0) > 0 THEN 1 ELSE 0 END) AS aggregated_rows,
       SUM(COALESCE(aggregated_count, 0)) AS represented_events
FROM notification_log
WHERE sent_at >= :since;

-- ⑥ 历史可用口径：按类别名（notify_event）统计，而不是按真实 event_type
SELECT notify_event, COUNT(*) AS n
FROM notification_log
WHERE sent_at < :since
GROUP BY notify_event ORDER BY n DESC;

-- ⑦ 历史失败明细不可分类型：只数"有没有失败明细"
SELECT event_type,
       SUM(CASE WHEN COALESCE(failed_items, '') NOT IN ('', '[]') THEN 1 ELSE 0 END) AS rows_with_items
FROM notification_log
WHERE sent_at < :since
GROUP BY event_type;
```

只读 API（与 SQL 同口径，**不提供回填/修复端点**）：

- `GET /api/notification/logs?level=info|warning|error`：C-01 新增的**只读筛选参数**，按落库
  `level` 列精确匹配——新行是真实级别，历史行是回填值；不传则行为不变。
  详见 `docker/api/notification_logs.py` 与 `pilotstd/core/notification/_manager_ops.py::get_logs`。
- `GET /api/notification/logs/stats/distribution`：列优先、空列回退事件规格派生（`_level_of`）；
  与列表接口同口径。
- 前端按 `level` 筛选时须提示"历史行为迁移回填口径"，不要把筛选结果当历史真实级别。

### 11.4 为什么不做历史回填（不可逆/无意义）

1. **真实级别未落库**：多级别事件（归档/规范化/公告完成/查询汇总）的级别由运行时载荷决定，
   `notification_log` 没有别的字段能还原，回填只能写一个假值；
2. **历史 body/error_msg 已污染**：标题重复 79.8%、靠 token 明文；回填会破坏"历史原貌"证据链，
   且无法逆；
3. **真实事件已丢**：历史聚合行 `event_type` 是类别名，`title/body` 无法可靠反推事件；
4. 本项只做**口径声明 + API 只读筛选 + 新数据契约**，历史行保持原样（验收矩阵 C-01 结论）。

