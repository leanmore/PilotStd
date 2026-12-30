# EXECUTION_BOUNDARY · M4 队列可靠性设计与实现

- 版本：v1.1（2026-12-28 完成；v1.0 为执行前定稿）
- 状态：**已完成（实现 + 测试 + 真实临时实例验证；残余见 §6 与 m4 报告 §8）**；证据目录 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m4/`
- 基线：`c669bdaf`（M3 里程碑；生产代码与 `a3fec5e3` 相同）；主线任务包 v1.2、方案 v1.25、契约 v0.6→v0.7
- 目标：在授权范围内实现队列可靠性：**自动重试、lease 与续期、启动时过期 lease 回收、PARTIAL/最终 FAILED 通知（复用 archive_failed）、Win 关闭停止 B worker**；同步契约 v0.7、测试与真实临时实例验证。
- 性质：开发机实现 + 验证；不改 schema（复用现有 `lease_owner/lease_expires_at/attempt_count/finished_at` 等列）；不新增表/事件/接口；不新增配置键（策略常量为代码常量，测试可注入覆盖）；不写真实库/配置/生产；不 push/合并。证据不落正文/片段/PDF 字节；通知载荷只含任务标识/状态/原因/时间/标准号等元数据。

## 1. 范围与策略（已确认）

- **自动重试**：`FAILED/RETRYABLE` 自动重试最多 **3** 次；总尝试 = 初始 1 + 3 = **4**（`attempt_count` 1→4）。失败后等待间隔按已用尝试次数：`attempt_count=1→30s`、`2→60s`、`3→120s`；到期由 worker 领取；`PARTIAL` 不自动重试、保持状态；`FAILED/PERMANENT` 不重试；`attempt_count>=4` 的 FAILED（含 RETRYABLE）不再自动重试，`index_pdf/start_run` 也拒绝其复活（复用返回）。候选 `PENDING`（初始/租约回收）与到期的 `FAILED(RETRYABLE)`；`PENDING` 仍按创建时间优先（与既有最老优先兼容）；到期重试按到期时间/创建时间排序。
- **Lease**：worker 领取（attempt 创建）时写 `archive_pdf_attempt.lease_owner` 与 `lease_expires_at=now+1800s`；worker 执行期间每 **600s** 续期一次（续期 `lease_expires_at=now+1800s`，仅当 `attempt_id` 仍 `PROCESSING` 且 `lease_owner` 一致；0 行即视为被接管/fenced，停止续期并记日志）；正常收口时清理由收口事务完成（attempt 终态）。直接调用 `index_pdf`（非 worker）也写默认 lease（owner 缺省标识、TTL 1800s），但无心跳；短任务正常收口。
- **启动回收**：`start_queue_worker` 在启用且线程启动前扫描 `archive_pdf_attempt.status='PROCESSING'` 且 `job.status='PROCESSING'` 且 `job.last_attempt_id=attempt_id` 且 `lease_expires_at IS NOT NULL` 且 **已过期**（按注入时钟）的 B 作业：
  - 旧 attempt 收口 `FAILED/NA/FAILED`、`failure_code='lease_expired'`、`failure_kind='RETRYABLE'`、`error_detail='lease_expired'`、`finished_at=now`；
  - 若已用尝试数 <4：job 重置 `PENDING`（清空终态字段、`finished_at=NULL`、`attempt_count+1` 计入即将创建的重试尝试；`last_attempt_id` 保留旧值），无通知；下一轮 worker 立即领取（按需求重置 PENDING，不套 30/60/120 等待）；
  - 若已用尝试数 >=4：job 最终 `FAILED/NA/FAILED`、`failure_code='lease_expired'`、`failure_kind='RETRYABLE'`（耗尽由 attempt_count 门禁，不再重试），触发最终失败通知；
  - **无 lease（`lease_expires_at IS NULL`）的历史 PROCESSING 不自动接管**（契约 v0.7 明确取舍；报告列残余）；lease 时间无法解析的记录跳过并告警；非当前 attempt/非 PROCESSING 记录跳过。
  - 回收逐条 `BEGIN IMMEDIATE` 事务，复核状态与过期后写入；异常只记日志、不阻断 worker 启动。
- **Fencing**：`finalize_run` 在 `BEGIN IMMEDIATE` 后先验证 attempt 仍 `PROCESSING`、job 仍 `PROCESSING` 且 `last_attempt_id=attempt_id`；不满足则**不写页结果/文本索引/attempt/job**，抛 `AttemptFencedError`；`index_pdf` 透传该异常（不落入 `index_persist_error` 回退）；worker 捕获后记 fenced、不计 error/不重试/不通知。续期与回收同样以 owner/attempt 状态做 fencing（0 行即失效）。
- **通知（默认方案，用户确认）**：复用现有 `archive_failed` 事件，不新增事件/表/接口/渠道；当任务进入 **PARTIAL** 或**最终 FAILED**（`PERMANENT` 或 `attempt_count>=4`）时触发；中间可重试 FAILED 不通知；成功/SKIPPED 不通知。载荷只用现有允许键：`count=1`、`error`（含任务标识 `job_id`、当前状态 `PARTIAL/FAILED`、简要原因（`failure_code`/`lease_expired`/部分页失败）、发生时间 `finished_at`）、`standard_number`（可查到时，否则空）；不写正文/路径/凭证。发送失败只告警，不改任务终态/不中断 loop。宿主接线：**Web** 复用 Docker lifespan 已注入的 `pilotstd.core.notification.notify_system` 全局钩子（`docker/app.py` 已 `set_system_notifier(notification_mgr.send_event)`；worker 默认使用，无新接口/不改 `docker/app.py`）；**Win** 在 `_network_ops._start_archive_pdf_worker` 注入 `mgr.notification_mgr.send_event` 回调（经现有 local_sink/托盘链路，不直接写 UI）；测试/CLI 可注入 recorder。**已知折中（用户确认）**：PARTIAL 也显示标题“归档失败”；Web 铃铛可见性取决于现有通知/渠道配置（`notification.enabled` 默认 false；无 SSE/站内渠道）；无 outbox/崩溃补发/去重保证；直接 `index_pdf`/CLI 不触发通知（仅 worker/启动回收触发）。
- **Win 关闭**：`_quit_app`（标题栏关闭 closeEvent 与托盘“退出”共同路径）在销毁管理器/关库前调用 `stop_queue_worker()`（幂等；失败只告警）；备份恢复路径在 `_mgr.shutdown()` 前同样停止；`_stop_workers`（取消当前操作）**不**停 B 后台 worker（避免“取消”误停索引）。`stop_queue_worker` 既有 5s join；若 OCR 超过 5s 仍未结束，线程为 daemon，退出后该 attempt 的 lease 在 1800s 后由下次启动回收（残余如实记录；不静默改语义）。
- **不改**：schema/迁移/表/列/接口/事件/配置键（`b_settings`/defaults 不变）；frontend；无新依赖。

## 2. 实现落点（预计文件）

- 新增 `pilotstd/archive_pdf/b_retry.py`：常量（3 次/4 总/30/60/120s）、到期/耗尽/最终失败/候选判定（纯函数，含时区/异常时间处理）。
- 新增 `pilotstd/archive_pdf/b_lease.py`：lease 常量（1800/600）、owner 上下文、到期解析、`AttemptFencedError`、`LeaseHeartbeat`、续期 SQL、`recover_expired_leases`（逐条事务 + 通知 + summary）。
- 新增 `pilotstd/archive_pdf/b_attempt.py`：从 `b_repository._begin_attempt` 抽出的 attempt 创建（写入 lease 字段；保持原 `attempt_no` 规则与 job UPDATE 语义），避免 `b_repository` 增长超 G-010。
- 新增 `pilotstd/archive_pdf/b_notify.py`：`archive_failed` 载荷构建/发送（任务标识/状态/原因/时间/标准号；异常只告警）与标准号查询（复用现有 `build_standard_number`）。
- 修改 `b_repository.py`：`start_run` 复用/耗尽门禁（`attempt_count>=4` 的 FAILED 不再新建 attempt）；`finalize_run` fencing；调用 `begin_attempt`；行数受 G-010 约束（净减少/不增）。
- 修改 `b_channel.py`：`_finalize_safely` 对 `AttemptFencedError` 直接透传（不当作持久化失败回退）；行数 <400（G-010）。
- 修改 `b_queue.py`：候选（PENDING + 到期 FAILED 重试）；lease owner/心跳包裹 `index_pdf`；捕获 fenced；终态通知（PARTIAL/最终 FAILED）；summary 增补默认字段（保持旧字段兼容）。
- 修改 `b_worker.py`：`start_queue_worker` 注入 notifier/回收/重试/lease 参数；启动回收；loop 透传；`stop_queue_worker` 幂等；`queue_worker_running` 不变。
- 修改 Win：`_network_ops._start_archive_pdf_worker` 注入 `terminal_notifier`；`_window_lifecycle._quit_app` 停止 B worker；`_actions_ops` 备份恢复路径停止 B worker。
- 测试：新增 `test_archive_pdf_b_retry.py`、`test_archive_pdf_b_lease.py`、`test_archive_pdf_b_notify.py`（或合并）；扩展 `test_archive_pdf_b_queue.py`（重试/通知/启动回收/耗尽/不通知中间失败）；Win 接线测试（GUI 或最小 stub）；既有 99 例保持通过。
- 文档：契约 v0.7（§2/§3/§7/§8/新增验证记录）、方案 v1.25→v1.26（§5.11）、任务包 v1.2→v1.3（M3/M4 合并里程碑）、M4 规格 v1.0→v1.1、证据 README、实施日志、测试基线、架构（`modules/ui.md` 必同步；`architecture.md` 等）、主工作区 plans 同步；不 push/合并。

## 3. 验证

1. 单元/契约测试：重试延迟/耗尽/候选（含时钟注入、PARTIAL/PERMANENT/未到期/耗尽/重复调度）；lease 写入/续期/0 行 fenced/过期回收（未到期不回收、NULL 不回收、非当前 attempt 跳过、耗尽最终 FAILED、PENDING count+1 后新 attempt_no 连续）；finalize fencing（旧 attempt 收口被拒且不写页/索引，新 attempt 结果保留）；通知（PARTIAL/PERMANENT/耗尽触发，中间失败/成功/SKIPPED 不触发；载荷含 job_id/状态/原因/时间；notifier 异常不改终态）；`index_pdf` 超出 4 次被拒；Win 关闭/恢复停止 worker、启动注入 notifier；既有 b_channel/b_queue/b_search/迁移回归。
2. **真实临时实例验证**（`%TEMP%\pilotstd-m4-20261228\`，独立 DB/库/日志，不写真实库/配置）：真实 worker 线程 + 真实 SQLite/事务 + 真实 `index_pdf`（OCR 故障注入仅用于可重试失败路径；真实成功路径不注入）：
   - 重试：让同一作业连续失败（注入 `ocr` 抛错/空结果），按注入时钟/缩短周期验证 30/60/120 到期语义与第 4 次后停止；记录 attempt_no/status/时间线；最终通知载荷。
   - lease/续期：注入长任务（OCR 等待/可控进度）+ 短 TTL/续期间隔，验证 lease 到期时间前移与续期次数；不续期/过期场景由启动回收接管旧 attempt 并新建下一 attempt；模拟旧 attempt 收口被 fenced（不覆盖新结果）。
   - 启动回收：手工构造过期 PROCESSING + 旧 attempt，启动 worker 后旧 attempt FAILED(lease_expired)、job PENDING/最终 FAILED；无 lease 的历史 PROCESSING 保持不变（记录）。
   - 通知：recorder 注入验证事件类型/载荷/触发时机；并用真实 `_build_archive_failed_message` 渲染确认标题/正文含任务标识/状态/原因/时间（不改通知系统）；说明 Web 默认通知禁用/铃铛可见性折中。
   - 成功回归：真实样本（S08 或测试 PDF）经 worker 正常 COMPLETED/B/INDEXED 不受影响；未产生多余通知；数据/目标 SHA 不变。
   - Win 关闭：以 GUI 测试（pytest-qt 或 CUA 如需要）验证 `_quit_app` 调用 `stop_queue_worker`；真实桌面关闭可作为附加（如时间允许）；至少单测 + 源码接线 + 运行测试。
3. 门禁：`pytest tests/unit/archive_pdf tests/test_query_aggregate_local.py`、相关通知/桌面测试、`check_all.sh --fast --guards --ci`；确认 G-010/G-012/G-047/G-050/G-064；`git diff` 确认只改授权生产文件、无 schema/迁移/接口/新事件；生产代码改动清单写入报告。
4. 证据：`docs/audits/evidence/2026-12-27-archive-pdf-mainline/m4/`：`m4-queue-reliability-report.md`、`m4-queue-reliability-result.json`（脱敏时间线/作业与 attempt 状态/payload/断言；无正文/凭证）、`m4-run.log.txt`（脱敏）、脚本归档（`.py.txt`）；临时实例保留供复核（无真实数据）。

## 4. 失败/停止条件

- 需要改 schema/新增表/列/接口/事件/通知结构，或现有通知系统无法承载（用户已确认复用 `archive_failed`；若实测发现必须新增结构）→ 停止汇报；
- 需要新增/修改配置键而无法在不改 config 下完成（本方案用常量避免）→ 停止汇报；
- 既有测试大面积回归/契约冲突、fencing/回收可导致数据覆盖或重复执行的证据 → 停止修复后再继续；
- 环境缺失（无法跑真实 worker/OCR/DB/测试）→ 暂停记录；
- 任何写真实库/真实配置/生产/真实 `.env` → 立即停止；
- 不得把测试通过说成生产验证；不 push/合并；不把 PARTIAL 通知说成标题准确；如实记录 Web 铃铛可见性/无补发等限制。

## 5. 自检清单（执行前）

- [x] 基线 `c669bdaf`（M3 已提交、工作树干净）；生产代码同 `a3fec5e3`
- [x] 重试/lease/回收/fencing/通知策略与契约 v0.7 口径一致；无 schema/config/接口/新事件
- [x] G-010 预算：b_channel 有效 385 行、b_repository 387 行（均 <400）；新增模块拆分/函数 ≤80 行
- [x] 测试与真实临时实例验证计划、证据脱敏、停止条件已确认
- [x] 版本回写（M4 规格 v1.1、方案 v1.26、任务包 v1.3、契约 v0.7）与门禁/提交口径已确认

## 6. 执行结果（2026-12-28）

### 6.1 实现落地（与 §2 预计的差异已注明）

- 新增 `b_retry.py`：`MAX_AUTO_RETRIES=3`、`MAX_ATTEMPTS=4`、`RETRY_DELAYS_SECONDS=(30,60,120)`；到期/耗尽/最终失败/候选/通知触发纯函数；ISO 时间解析非法返回 `None`。
- 新增 `b_lease.py`：`DEFAULT_LEASE_TTL_SECONDS=1800`、`DEFAULT_RENEW_INTERVAL_SECONDS=600`、`LEASE_EXPIRED_CODE='lease_expired'`；`lease_owner_scope(owner, ttl_seconds=None)`（**差异**：初版只带 owner；为让注入的 TTL 同时作用于初始领取与心跳，增加 `current_lease_ttl` context 与 `ttl_seconds` 参数，生产默认仍 1800/600）；`AttemptFencedError`、`assert_attempt_active`、`LeaseHeartbeat`（真实线程，仅 job PROCESSING 且 attempt owner 匹配时续期；0 行→fenced；未认领不误判；`stop()` 幂等）、`_reclaim_one`、`recover_expired_leases`（逐条 `BEGIN IMMEDIATE` 复核；`unleased_processing`/`invalid_lease` 不接管；耗尽最终 FAILED 并通知）。
- 新增 `b_attempt.py`：从 `b_repository` 拆出的 `begin_attempt`；写 `lease_owner=current_lease_owner() or default_lease_owner()`、`lease_expires_at=lease_deadline_iso(now)`（读取 `current_lease_ttl`）；保持原 `attempt_no=max+1`、job `PROCESSING/attempt_count=attempt_no` 等语义。
- 新增 `b_notify.py`：复用 `archive_failed` 既有已登记键（`count`/`error`/`standard_number`）；`build_archive_failed_payload`、`_standard_number_for_job`（`file_index` join + `build_standard_number`，异常返回空串）、`notify_terminal_job`（仅 PARTIAL 或最终 FAILED；异常只 warning）；**未新增事件/表/接口/通知结构**。
- 修改 `b_repository.py`：移除 `_begin_attempt`；`start_run` 对 FAILED 复用增加耗尽门禁；两处调用 `begin_attempt`；`finalize_run` 在 `BEGIN IMMEDIATE` 后 `assert_attempt_active`（fencing）。
- 修改 `b_channel.py`：`_finalize_safely` 先 `except AttemptFencedError: raise`，不落入 `index_persist_error` 回退。
- 修改 `b_queue.py`：`_retry_rows`（`FAILED/RETRYABLE`、`attempt_count<4`、pipeline；SELECT 含 `failure_kind`——修复过程发现漏选导致候选不命中，已补）；`_candidate_rows` 合并 PENDING + 到期重试并排序；`drain_pending_jobs` 新参数 `notifier/retry_now/lease_ttl_seconds/lease_renew_interval_seconds`；每作业 `new_lease_owner()` + `LeaseHeartbeat` + `lease_owner_scope(owner, ttl_seconds=ttl)` 包裹 `index_pdf`；捕获 `AttemptFencedError` 计入 `fenced_job_ids`（不 error/不通知）；`_notify_after_result` 仅对非 reused 结果按终态通知；`QueueDrainSummary` 默认字段 `fenced_job_ids/notified_job_ids/retried_job_ids`（向后兼容）。
- 修改 `b_worker.py`：`start_queue_worker(..., notifier, retry_now, lease_ttl_seconds, lease_renew_interval_seconds, recover_expired=True)`；启用检查后在锁内先 `_run_startup_recovery`（`recover_expired_leases`；异常只告警）再起线程；`_loop` 透传；`stop_queue_worker` 幂等 join 5s，超时 warning；`queue_worker_running` 不变。
- Win：`_network_ops._start_archive_pdf_worker` 取 `mgr.notification_mgr.send_event` 作为 `notifier` 传入（**差异**：草稿称 `terminal_notifier`，实际参数名 `notifier`）；`_window_lifecycle._quit_app` 开头 `_stop_archive_pdf_worker()`（覆盖标题栏关闭与托盘退出）；`_actions_ops` 备份恢复路径 `_mgr.shutdown()` 前停止 B worker；`_stop_workers`（取消）未停 B worker（已知范围）。
- **未改**：`docker/app.py`（399 行）、`b_settings.py`、`defaults.py`、schema/迁移、web、scripts。Web 侧复用 Docker lifespan 已注入的 `notify_system` 全局钩子，无需改 `docker/app.py`。
- **G-010 有效行**（最终）：`b_channel` 388、`b_repository` 369、`b_queue` 252、`b_worker` 149、`b_retry` 87、`b_lease` 309、`b_attempt` 48、`b_notify` 79、`_window_lifecycle` 146、`_network_ops` 194、`_actions_ops` 363（均 <400）。

### 6.2 测试与真实验证

- **单测/契约**：新增 `tests/unit/archive_pdf/test_archive_pdf_b_m4_{retry,lease,notify,host_wiring}.py` 共 **21 例**；`tests/unit/archive_pdf + tests/test_query_aggregate_local.py` = **125 passed**（原 104 + 21）；GUI 新增 `tests/gui/test_archive_pdf_m4_shutdown.py`（pytest-qt 真实窗口 `_quit_app` 调 `stop_queue_worker`）+ 既有 `test_coverage_mainwindow.py`/`TestInitFinal` = **10 passed**；ruff 相关改动/新增文件 **All checks passed**。
- **真实临时实例**（`C:\Temp\pilotstd-m4-20261228\`；Python 3.14.2 / SQLite 3.50.4；真实 `Database` + 真实 `start_queue_worker` 线程 + 真实 `index_pdf`；默认配置 hash `dfeda4fb…`；仅 OCR 故障注入）：**17/17 断言通过**，详见 `m4-queue-reliability-result.json`。
  - `retry_worker`：attempt1 结束 10:00:00；29s 时 `attempt_count=1`、无新尝试/无通知；attempt2 10:00:30；attempt3 10:01:30；attempt4 10:03:30 最终 `FAILED/NA/FAILED`（`ocr_engine_error/RETRYABLE`、`attempt_count=4`）；仅 1 条 `archive_failed`（`count=1`、`error="job=...; state=FAILED; reason=ocr_engine_error; at=2026-12-28T10:03:30+08:00"`、`standard_number=""`），经真实 `_build_archive_failed_message` 渲染为标题“归档失败”、正文含 job/state/reason/at、`event_type=archive_failed`、`level=error`；耗尽后无第 5 次/无重复通知，直接 `index_pdf` 返回 reused=True/FAILED；源 SHA 不变。
  - `startup_recovery_and_fence`：启动回收过期 attempt（owner `dead-worker`，逻辑时间 T0+1801）→旧 attempt `FAILED/lease_expired/RETRYABLE`、job `PENDING` count=2、无通知；worker 随后 attempt2 完成 `COMPLETED/B/INDEXED`（count=2）；同库无 lease 的 legacy `PROCESSING` 保持（attempt 仍 `PROCESSING`、lease NULL）；旧 attempt 伪 `finalize_run` 抛 `AttemptFencedError`，job 保持 `COMPLETED`/当前 attempt，旧 attempt 保持 `FAILED/lease_expired`，文本索引/页结果均 1→1 未变；回收无通知。
  - `heartbeat_real_worker`：真实墙钟、TTL=3s、续期间隔=0.15s、慢 OCR；attempt started 14:19:18，首次观察 lease 14:19:21（start+3s），最终收口 lease 14:19:22（>start+3s），停止后 lease 不变；`lease_owner` 为 `b-worker:<host>:…`（证据中主机名脱敏）；`COMPLETED`/attempt=1；无通知。
- **门禁**：`bash scripts/check_all.sh --fast --guards --ci` **exit 0**；仅 2 条既有 LANG 警告（`pilotstd/archive_pdf/state.py:66`、`pilotstd/monitor/root_relocation.py:404`）；`git diff c669bdaf -- pilotstd docker web scripts` 仅授权 `pilotstd/archive_pdf/` 与 `pilotstd/ui/main_window/` 文件，无 docker/web/scripts/schema/迁移。

### 6.3 与草稿的差异/残余

- 通知参数：草稿 `terminal_notifier` → 实际 `notifier`；Web 不改 `docker/app.py`，复用既有 `notify_system` 钩子；Win 显式注入 `notification_mgr.send_event`。
- TTL 注入：初版仅作用于心跳，后增加 `current_lease_ttl` context 使初始 claim 与心跳一致（生产默认不变）。
- 真实验证口径：重试间隔用逻辑时钟（未真实等待 30/60/120s）；心跳真实墙钟但缩短 TTL/间隔；OCR 失败/慢返回为故障注入（真实 OCR 成功路径由既有单测/样本覆盖）；Win 关闭用 pytest-qt 真实窗口测试 + 单测真实 worker 线程停止，**未另用 CUA 桌面复跑 M4 关闭**。
- 残余：`stop_queue_worker` 仅等 5s，mid-OCR 超时后 attempt 留 `PROCESSING` 待 lease 过期由下次启动回收；无运行期周期回收/多 worker 协调/强制中断 OCR；无 lease 的历史 `PROCESSING` 不自动接管；通知复用 `archive_failed`（PARTIAL 标题“归档失败”、Web 铃铛可见性受既有通知/渠道约束、默认 `notification.enabled=false`、无 outbox/去重/崩溃补发、直接 `index_pdf`/CLI 不通知、未真实配置外部渠道投递）；未做管理页面/人工重试 API/观测面板/schema 新列/生产部署；既有同页多 `index_version` 旧版本返回未修。详见 `m4/m4-queue-reliability-report.md` §8 与契约 v0.7 §10.2。
