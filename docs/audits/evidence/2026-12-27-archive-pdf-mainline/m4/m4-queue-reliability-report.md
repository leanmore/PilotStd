# M4 · 队列可靠性设计与实现报告

- 日期：2026-12-28；基线 `c669bdaf`（M3 里程碑；生产代码与 `a3fec5e3` 相同）；主线任务包 v1.2→v1.3、方案 v1.25→v1.26、契约 v0.6→v0.7；M4 规格 v1.0→v1.1
- 性质：开发机实现 + 验证；**不改 schema/迁移/表/列/接口/事件/配置键**；不新增通知结构；不写真实库/配置/生产；未 push/合并；证据不落正文/片段/PDF 字节。
- 结论：**M4 已实现并通过单元/契约测试、真实窗口关闭测试与真实临时实例验证（17/17 断言）**；契约 v0.7 已同步；残余与限制见 §8。

## 1. 实现范围与策略（已落地）

| 能力 | 落地行为 |
|---|---|
| 自动重试 | `FAILED/RETRYABLE` 自动重试最多 **3** 次（总尝试 4）；失败后按 `attempt_count` 等待 **30/60/120s**（1/2/3）；到期由 worker 领取；`PARTIAL` 不自动重试；`FAILED/PERMANENT` 不重试；`attempt_count>=4` 的 FAILED（含 RETRYABLE）不再自动重试，`start_run/index_pdf` 也拒绝复活（复用返回）。候选 `PENDING`（初始/leak 回收）与到期的 `FAILED/RETRYABLE` 合并按可执行时间排序；`PENDING` 仍最老优先。 |
| Lease | worker 认领（创建 attempt）时写 `lease_owner` 与 `lease_expires_at=now+1800s`；执行期间每 **600s** 续期（`now+1800s`，仅当 attempt 仍 `PROCESSING` 且 owner 一致）；0 行即 fenced、停止续期并留日志；正常收口在事务内终结 attempt。直接 `index_pdf` 也写默认 lease（缺省 owner、1800s），无心跳，短任务正常结束。 |
| 超时回收 | `start_queue_worker` 启动时扫描 `attempt.status='PROCESSING'`、`job.status='PROCESSING'`、`job.last_attempt_id=attempt`、`pipeline_version` 匹配且 `lease_expires_at` 非空且已过期的记录（逐条 `BEGIN IMMEDIATE` 复核）：旧 attempt→`FAILED/NA/FAILED`、`failure_code='lease_expired'`、`failure_kind='RETRYABLE'`；若已用次数 `<4` → job 重置 `PENDING`、`attempt_count+1`（计入即将创建的重试）、无通知；若 `>=4` → job 最终 `FAILED` 并通知；下一轮 worker 领取。**无 lease 的历史 PROCESSING 不自动接管**；lease 非法/未到期/非当前 attempt 跳过并留痕。 |
| Fencing | `finalize_run` 在事务写入前校验 attempt 仍 `PROCESSING`、job 仍 `PROCESSING` 且 `last_attempt_id=attempt_id`；不满足抛 `AttemptFencedError`，不写页结果/文本索引/状态；`index_pdf` 透传（不落入 `index_persist_error` 回退）；worker 捕获后记 fenced、不计 error/不重试/不通知。续期使用 owner+attempt 状态；回收使用同样状态校验。 |
| 通知 | 复用现有 `archive_failed` 事件；仅在 **PARTIAL** 或**最终 FAILED**（`PERMANENT` 或 `attempt_count>=4`）时发出；中间可重试失败、成功、SKIPPED 不通知；载荷仅用现有允许键 `count=1`、`error`（`job=<id>; state=<PARTIAL/FAILED>; reason=<原因>; at=<时间>`）、`standard_number`（可查到则填，否则空）；发送异常只告警，不改任务终态/不中断循环。Web 复用 Docker lifespan 已注入的 `notify_system` 全局钩子；Win 由 `_network_ops` 注入 `mgr.notification_mgr.send_event`（经现有 local_sink/托盘）；未改 `docker/app.py`、未新增事件/表/接口/渠道。 |
| Win 关闭 | `_quit_app`（标题栏关闭与托盘“退出”共同路径）先调用 `_stop_archive_pdf_worker()` 再备份/关库/退出；备份恢复路径在 `shutdown()` 前同样停止；`_stop_workers`（取消当前操作）**不**停 B worker，避免“取消”误停索引。`stop_queue_worker` 幂等并等待最多 5s。 |
| 不变项 | 无 schema/迁移/表/列/接口/新事件/新配置键；无新依赖；`b_settings/defaults` 未改；`docker/app.py` 有效行数保持 399。 |

策略常量：`MAX_AUTO_RETRIES=3`、`MAX_ATTEMPTS=4`、`RETRY_DELAYS_SECONDS=(30,60,120)`、`DEFAULT_LEASE_TTL_SECONDS=1800`、`DEFAULT_RENEW_INTERVAL_SECONDS=600`（代码常量；测试/验证可注入 TTL/续期间隔与时钟）。

## 2. 代码改动清单

- 新增（`pilotstd/archive_pdf/`）：
- `b_retry.py`（有效 87 行）：重试间隔/到期/耗尽/终态通知条件纯函数。
- `b_lease.py`（有效 309 行）：lease 常量、owner/TTL 上下文、`AttemptFencedError`、`LeaseHeartbeat`、`assert_attempt_active`、`recover_expired_leases`（逐条事务、无 lease 不接管、最终失败通知）。
  - `b_attempt.py`（有效 48 行）：从 `b_repository` 拆出 attempt 创建并写入 lease；`attempt_no` 规则与 job 更新口径保持。
- `b_notify.py`（有效 79 行）：`archive_failed` 载荷构建/发送/标准号查询；只用现有事件允许键。
- 修改：
  - `b_repository.py`（有效 369 行；原 387，净减少）：调用 `begin_attempt`；`start_run` 增加耗尽门禁（`attempt_count>=4` 的 FAILED 复用、不再新建 attempt）；`finalize_run` 增加 fencing。
  - `b_channel.py`（有效 388 行；原 385）：`_finalize_safely` 对 `AttemptFencedError` 直接透传，不落入 `index_persist_error` 回退。
  - `b_queue.py`（有效 252 行）：候选合并/到期重试、lease owner+心跳包裹 `index_pdf`、fenced 捕获、终态通知、summary 增补 `fenced_job_ids/notified_job_ids/retried_job_ids`（默认值，旧字段兼容）。
- `b_worker.py`（有效 149 行）：`start_queue_worker` 增加 notifier/retry_now/lease 参数与启动回收；loop 透传；`stop_queue_worker` 超时留痕。
  - Win：`_network_ops.py`（194 行）注入 `notification_mgr.send_event`；`_window_lifecycle.py`（146 行）新增 `_stop_archive_pdf_worker` 并在 `_quit_app` 调用；`_actions_ops.py`（363 行）备份恢复前调用（+1 行）。
  - 未修改 `docker/app.py`（399 行）、`b_settings.py`、`defaults.py`、schema/迁移、web、scripts。
- 新增测试：
  - `tests/unit/archive_pdf/test_archive_pdf_b_m4_retry.py`（7 例）、`test_archive_pdf_b_m4_lease.py`（7 例）、`test_archive_pdf_b_m4_notify.py`（3 例）、`test_archive_pdf_b_m4_host_wiring.py`（4 例）。
  - `tests/gui/test_archive_pdf_m4_shutdown.py`（1 例）。
- G-010：修改的 `b_channel.py` 388 行、`b_repository.py` 369 行，均 <400；新增模块均 <400；`b_queue`/`b_worker`/Win 文件均未进入 400–500 档；新函数 ≤80 行（门禁实际通过）。

## 3. 自动化测试与门禁

- `pytest tests/unit/archive_pdf tests/test_query_aggregate_local.py -q -p no:pytest-qt`：**125 passed**（原 104 + 新增 21）；原 99 例 `tests/unit/archive_pdf` 全部保留通过（含 `signed`/加密/OCR 失败/PARTIAL 手动重试/收口回退等）。
- GUI（pytest-qt 真实窗口）：`tests/gui/test_archive_pdf_m4_shutdown.py` **1 passed**（`_quit_app` 调用 `stop_queue_worker`）；既有 `tests/gui/test_coverage_mainwindow.py` + `test_coverage_final2.py::TestInitFinal` **9 passed**。
- `ruff check` 修改/新增文件：**All checks passed**。
- `check_all.sh --fast --guards --ci`：**exit 0**；G-010/G-012/G-047/G-050/G-064 通过；模块文档同步（ui）通过（LANG 注释语言警告为存量不阻断项）。**首轮门禁暴露并已修复**：新文件注释密度不足（b_lease/b_notify/b_retry，G-012）、`except` 仅返回空值/仅 debug 日志（G-050：b_retry 4 处、b_notify 1 处）、日志中文未加允许标记（G-047 8 处）——改为补充中文注释、`except` 内改为可见告警/赋值后判定、内部日志行加 `# i18n-allow: 内部日志`；行为与策略未变，修复后单测/GUI/门禁重跑通过。
- 新测试覆盖：重试延迟/耗尽/候选/到期；`index_pdf` 耗尽拒绝；PARTIAL 不自动重试但通知；PERMANENT 不重试+通知；通知异常不影响终态；成功/跳过不通知；lease 写入（默认/自定义 TTL）；心跳续期、owner 变更 0 行 fenced、未认领不误判；过期回收 PENDING+计数、旧收口被 fencing 拒绝且不覆盖新尝试；第 4 次过期最终失败+通知+不再重试；无 lease/非法/未到期跳过；真实 worker 启动回收并完成重试；真实 worker 线程可被 Win 关闭助手停止；通知载荷仅现有键、构建器可渲染。

## 4. 真实临时实例验证（`C:\Temp\pilotstd-m4-20261228\`）

- 环境：Python 3.14.2 / SQLite 3.50.4；`Database` 真实 SQLite（WAL，临时库）；真实 `start_queue_worker` 守护线程 + 真实 `index_pdf` 调用路径；默认配置快照 `dfeda4fb…`；**故障注入仅 OCR 回调**：抛 `RuntimeError` 模拟可重试失败、`sleep(0.25)+OcrLine` 模拟慢 OCR。所有检查 **17/17 为 true**（`m4-queue-reliability-result.json`）。
- **场景 A：真实 worker 自动重试 30/60/120s → 最终失败 + 单次通知**
  - 实测 attempt 完成时间（注入逻辑时钟）：失败 1 = `10:00:00`；29s 时 `attempt_count=1`、无新尝试、无通知；失败 2 = `10:00:30`；失败 3 = `10:01:30`；失败 4 = `10:03:30`；最终 job `FAILED/NA/FAILED`、`failure_code=ocr_engine_error`、`failure_kind=RETRYABLE`、`attempt_count=4`、4 个 attempt 全部 `FAILED`。证据中 `attempt1_observed_wall_clock` 为 harness 墙钟观察值（非业务时间）。
  - 通知仅 1 条：`event=archive_failed`、`count=1`、`standard_number=""`、`error="job=<job_id>; state=FAILED; reason=ocr_engine_error; at=2026-12-28T10:03:30+08:00"`；真实 `_build_archive_failed_message` 渲染标题“归档失败”、正文含 `job=`/`state=FAILED`/`reason=`/`at=`，`event_type=archive_failed`、级别 `error`。
  - 耗尽后等待/直接 `index_pdf`：无第 5 次尝试、无重复通知；`index_pdf` 返回 `reused=true`、`FAILED`。源 SHA 不变；worker 已停止。
- **场景 B：启动回收过期 lease → 重试完成 + 旧收口 fencing + 历史无 lease 不接管**
  - 构造旧 attempt（owner `dead-worker`，`lease_expires_at=T0+1800`）、启动 worker 时逻辑时间为 `T0+1801`：启动回收将旧 attempt 记 `FAILED/lease_expired/RETRYABLE`，job 重置 `PENDING`（`attempt_count=2`）；worker 随后创建 attempt 2 并 `COMPLETED/B/INDEXED`（`attempt_count=2`）；无回收通知（非最终失败）。
  - 同库另一条无 lease（`lease_expires_at=NULL`）的历史 `PROCESSING` 尝试：保持 `PROCESSING`（`attempt_count=1`，attempt 仍 `PROCESSING`），未被接管；日志 `unleased=1`。
  - 旧 attempt 随后调用 `finalize_run`（即使伪造成 `COMPLETED/B/INDEXED`）：抛 `AttemptFencedError`；job 保持 `COMPLETED`/当前 attempt，旧 attempt 保持 `FAILED/lease_expired`，文本索引行数、页结果行数均未变化（1→1）；未覆盖新结果。
- **场景 C：真实 worker 心跳续期（真实墙钟，缩短参数）**
  - 真实 worker 处理慢 OCR（每页 sleep 0.25s）：TTL=3s、续期间隔=0.15s；attempt 创建于 `14:19:18`，首次观察 lease=`14:19:21`（started+3s）；最终收口时 lease=`14:19:22`（> started+3s），worker 停止后 lease 不再变化；`lease_owner` 为 `b-worker:<host>:...`；job `COMPLETED`（1 attempt）；无通知。→ 真实心跳线程确实在慢执行期间续期，且初始 claim 与心跳使用同一 TTL。
- 证据：`m4-validate-result.json`（临时原始）、`m4-queue-reliability-result.json`（脱敏；owner 主机名替换 `<host>`）、`m4-run.log.txt`、`scripts/m4-real-validate.py.txt`；临时库/副本保留于 `C:\Temp\pilotstd-m4-20261228\`（不提交）；M4 提交 `eca0bd19`。
- 说明：重试间隔使用逻辑时钟（未真实等待 30/60/120s）；心跳使用真实墙钟但缩短 TTL/间隔以在秒级验证；Win 关闭以 pytest-qt 真实窗口 + 单测真实 worker 线程验证，未另起独立 CUA 桌面进程（M1 已用 CUA 验证桌面入口）。

## 5. 契约 v0.7 更新要点

- `archive_pdf_attempt.lease_owner/lease_expires_at` 由“后续实现”落为实际语义：1800s TTL、600s 续期、owner/状态一致才续期；fencing 违约抛 `AttemptFencedError` 且不写结果。
- `archive_pdf_job.attempt_count` 补充：租约过期回收重置 `PENDING` 时 +1（计入即将创建的重试尝试；下一次 `attempt_no` 等于该值）；`FAILED/RETRYABLE` 到期自动重试、最多 3 次/总 4 次；`attempt_count>=4` 不再自动/自动复活；`PARTIAL` 不自动重试。
- 状态迁移/回收例外：过期 `PROCESSING` attempt→`FAILED/lease_expired`，job `PROCESSING→PENDING`（未耗尽）或 `→FAILED`（耗尽）；无 lease 历史记录不自动接管；保留既有 `FAILED(RETRYABLE)→PROCESSING`、`PARTIAL→PROCESSING` 白名单。
- 队列 §8.2：候选 = PENDING + 到期重试；lease/心跳/回收/fencing；通知复用 `archive_failed`（仅 PARTIAL/最终 FAILED；载荷键；PARTIAL 标题“归档失败”折中；Web 铃铛可见性/无补发限制；Web 走 `notify_system`、Win 注入 `notification_mgr.send_event`）；Win 关闭停止 worker；无 schema/config/接口/事件变更。
- 数据模型/字段/状态枚举/索引/检索（含 FTS 不在契约）语义未变；schema v101、无新增迁移。

## 6. 版本与文档

- M4 规格 v1.0→v1.1；方案 v1.25→v1.26（§5.11 + §11/§13）；主线任务包 v1.2→v1.3（M3/M4 合并里程碑记录）；契约 v0.6→v0.7；证据 README、实施日志、测试基线、架构（`modules/ui.md`、`architecture.md`、`modules/core.md` 如需）同步；主工作区 `docs/plans` 同步；未 push/合并。
- 提交范围：`pilotstd/archive_pdf/*`、`pilotstd/ui/main_window/*`、测试、`docs/plans/*`、证据与文档；不提交临时库/日志、真实 `.env`/配置/数据。

## 7. 证据清单

- 本报告；`m4-queue-reliability-result.json`；`m4-run.log.txt`；`scripts/m4-real-validate.py.txt`。
- 临时原始：`C:\Temp\pilotstd-m4-20261228\m4-validate-result.json`、`m4.db`/副本/慢扫描夹具（不提交）。
- 回归：`tests/unit/archive_pdf` 120 例 + `tests/test_query_aggregate_local.py` 5 例；GUI 10 例；门禁输出见提交记录/报告 §3。

## 8. 残余与未验证（如实记录）

1. **Win 关闭 mid-OCR**：`stop_queue_worker` 默认只等 5s；若 OCR 超过 5s 仍未结束，守护线程随进程退出，该 attempt 仍为 `PROCESSING`；lease 在 1800s 后过期，需下次 worker 启动回收（不即时释放）。本次未新增强制释放/中断 OCR 机制；M4 只保证正常关闭路径调用停止并等待。
2. **无 lease 的历史 PROCESSING**：按契约/需求不自动接管；保持 `PROCESSING`，需人工/后续迁移处理（M3 时期数据无 lease；本实例验证明确保留）。
3. **回收时机**：仅 worker 启动时扫描；运行期过期（如心跳线程持续失败）不在运行中周期回收，需重启 worker。单进程 worker；未评估多进程/多实例、时钟回拨、DB 损坏。
4. **通知折中/限制**（用户已确认默认方案）：复用 `archive_failed`，PARTIAL 标题显示“归档失败”；Web 铃铛可见性取决于现有通知/渠道配置（`notification.enabled` 默认 false；无 SSE/站内渠道）；无 outbox/去重/崩溃补发；直接 `index_pdf`/CLI 不走 worker 通知；本次验证为注入 recorder + 真实构建器渲染，未配置真实外部渠道投递；Web 依赖 Docker 已设的 `notify_system` 钩子，Win 依赖 `notification_mgr.send_event` 注入（代码+单测验证，未在独立 CUA 桌面复跑）。
5. **验证口径**：重试 30/60/120s 用逻辑时钟注入（真实 worker/DB/index_pdf 路径）；心跳用真实墙钟但 TTL=3s/interval=0.15s（生产 1800/600）；OCR 失败/慢返回为故障注入（真实 OCR 引擎/依赖缺失路径由既有单测覆盖）；未在真实大样本上跑长时间心跳。
6. **未做**：管理页面/人工重试 API/观测面板；schema 新列；多 worker 协调；运行期自动回收；真实生产部署；历史 PROCESSING 批量清理；通知渠道端到端投递。
7. **既有同页多 `index_version` 旧版本返回**（M3 哨兵发现）不在 M4 修复；与 FTS/重试无关。
