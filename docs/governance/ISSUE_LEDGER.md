# PilotStd 治理问题台账（ISSUE LEDGER）

> **性质**：U36 全量治理对账的**唯一结论页**。每条含：证据、来源、影响验收用例、优先级、修复方案/代价/触发条件。
> **基线**：`main` @ `222c42c6`，`VERSION=0.181.1`，本地 schema v76；实测时间 2026-11-09 20:20–20:45（Asia/Shanghai）。
> **方法**：四步可复现流程——定义验收（`ACCEPTANCE_CASES.md`）→ 穷举来源（`docs/.local/U36-source-census.md`）→ 四维交叉（`docs/.local/U36-cross-check.md`）→ 本台账。
> **重要前提**：`W-001` 原文在仓库/历史/磁盘均不存在；本台账的“六问题”是 `26-fix-dossiers.md` D-01～D-06 的重建投影。**若 W-001 不同，本台账的覆盖结论失效。**

---

## 0. 总量与优先级判据

| 优先级 | 定义（用户给定，未自创） | 条数 |
|---|---|---:|
| **P0** | 影响验收用例通过 = 系统不能用 | **2** |
| **P1** | 影响验收用例的部分场景 = 能用但不完整 | **11** |
| **P2** | 不影响验收，但是质量债 | **15** |
| **P3** | 接受不修（写“为什么不修 + 什么条件下重新考虑”） | **16** |
| **合计** | | **44** |

**P0 自检**：P0=2，对应“最难通过的两条验收用例”——AC-1（批量一键闭环）与 AC-4（查询/缓存正确性）。不是 20 条，因为六问题中的 W2/W3/W4 已有代码/测试闭环，只剩局部场景；不是 1 条，因为“批量少下”和“旧结论当新结论”是两条独立的验收失败链。若把 10 条上限认定为已裁决设计，P0 降为 1；若公告回退过期也被接受，P0=0——那说明本审计过窄，需重跑第 1 步。

---

## 一、P0（阻断验收）

### P0-01 Web 一键下载硬上限 10 条，批量静默少下

| 项 | 内容 |
|---|---|
| **现象** | `web/src/views/TaskView.vue:277`：`dlNums = query.results.filter(!is_adopted && match_status==='exact').map(...).slice(0, 10)`。20 个 exact 项只下前 10 条；第 11 条起**不下载**（若该标准只有下载件、没有扫描件，也就没有归档件可进）；UI 也不显示“其余 N 条未处理”。 |
| **证据** | 代码行如上；`TaskView.test.ts:108/:136` 的用例只循环 **10** 次，未覆盖 11+；`08-known-boundaries.md:46`、`26-fix-dossiers.md:18`、`19-web-win-inventory.md:50`、`24-ui-action-matrix.md:40` 都把它记成“事实”，但**没有裁决记录**说明为什么是 10。 |
| **来源** | 08 #1、26 D-01、27 §1、AC-1、入口维度 A1 |
| **影响验收** | **AC-1 直接 FAIL**：通过判据要求 `downloadResult.stats.total == 所有 exact 非采标项数`，当前恒 ≤10。 |
| **修复方案** | 1）`TaskView.vue:277` 去掉 `.slice(0,10)`，把全部 `dlNums` 交给 `postDownload`；2）若确需限流，改为新增一个 `web_max_items` 配置项（0=不限，默认 0，**当前未实现**），并在 UI 显示“本次仅处理前 N 条，剩余 M 条未处理”；3）`TaskView.test.ts` 增加 20 条 exact 的用例，断言 `postDownload` 收到 20 个号、`buildArchiveItems` 收到 20 条下载结果；4）`docker/api/download.py` 的分批逻辑已有 `download.batch_size=10`，不需要在**选择阶段**再截断。 |
| **验证** | `pnpm.cmd test -- --run src/views/TaskView.test.ts`（应 20/20 通过）；`pnpm.cmd run type-check`；`pnpm.cmd run build`；后端 `pytest tests/test_api_tasks_endpoints.py`。 |
| **修后通过** | **AC-1**（批量一键闭环）。 |
| **状态** | **已修（2026-11-09，commit `72856e99`）**：`TaskView.vue` 移除截断；新增 20 条用例；AC-1 mock 全链通过。 |
| **若“10 条”是产品有意限制** | 则本项降为 P1，但必须补：配置项、UI 明示、`08` 写明“为什么 10”、验收 AC-1 改为“处理前 10 条 + 明示剩余”。当前没有任何一条满足，故按 P0 处理。 |

---

### P0-02 `announcement_match` 回退不校验 `expires_at`/`data_state`，旧状态可永久当新结论

| 项 | 内容 |
|---|---|
| **现象** | `pilotstd/query/cache.py:60-73` 的公告回退只 `SELECT standard_number, result_json FROM announcement_match`，**不读** `expires_at`、`data_state`、`cached_at`。`announcement/matcher.py:459` 虽然插入了 `expires_at` 列，但元组末位实际是 `None`（`cache_rows.append((..., now, None))`），等于没有 TTL。结果：只要这条行还在，已过期的公告匹配就会被 `CacheRepository.get()` 一直返回，查询/时效性把它当“当前状态”。 |
| **证据** | `cache.py:60-73`（无 expires_at）；`matcher.py:459`（写 `expires_at` 但值为 `None`）；`11-open-questions.md` Q7（517 条缓存 417 条 >30 天、live 全 stale）；`26-fix-dossiers.md` D-06（只修了主表 stale，没修公告回退）；表普查 B5。 |
| **来源** | 11 Q7、26 D-06、cache.py/matcher.py、AC-4、表维度 B5 |
| **影响验收** | **AC-4 局部 FAIL**：通过判据要求“announcement_match 过期行不得作为命中”；当前会命中。后果不只是显示旧状态，还会让 L1/L2 时效性判断基于旧公告，可能把现行标准判成废止或反之。 |
| **修复方案** | 1）`cache.py:61` 的 SELECT 增加 `expires_at, data_state, cached_at`；2）返回前判断：`data_state == 'stale'` → 跳过；`expires_at` 非空且 `< now` → 跳过（返回 None，让调用方回源）；3）若 `expires_at` 为空，按 `cached_at + DEFAULT_ACTIVE_TTL_DAYS` 兜底（与 `DEFAULT_ACTIVE_TTL_DAYS=30` 一致）；4）补 `tests/test_query.py` 三例：expired/stale/fresh；5）在 `08`/`26` 写明“公告回退也受 TTL 约束”。 |
| **验证** | `pytest tests/test_query.py -q`；`pytest tests/test_validity_l1_l2.py tests/test_validity_checker.py -q`；手工用一条过期 `announcement_match` 行查一次，确认回源而非返回旧值。 |
| **修后通过** | **AC-4**（查询正确性与缓存新鲜度）。 |
| **状态** | **已修（2026-11-09，commit `72856e99`）**：`cache.py` 增加 `_announcement_cache_fresh`（stale 拒绝、`expires_at` 优先、`cached_at+active_ttl` 兜底）；5 条缓存用例 + 1 条 QueryEngine 全链通过。 |
| **风险** | 过期行被跳过后，首次查询会回源，短期网络压力上升（与主表 stale 修复同类）；需在验证环境观察 QPS/失败率。 |

---

## 二、P1（部分场景不完整）

### P1-01 手动 `/api/validity/run` 不更新 `checked_count/round_completed`

| 项 | 内容 |
|---|---|
| **现象** | `docker/api/validity.py:265` 手动触发固定 `update_counters=False`；`/api/validity/config` 读 `validity.checked_count`（`:133`），所以手动跑完 N 条后页面仍显示 0、`round_completed=false`，而 `/api/validity/history` 有 15 天记录。 |
| **证据** | 代码行如上；`11-open-questions.md` Q4（checked_count=0 vs history 15 天）；`17-validity-state-machine.md:101` 明确写“手动不增加”。 |
| **来源** | 11 Q4、17 §六-2、AC-5 |
| **影响验收** | **AC-5 部分 FAIL**：判据要求“手动运行后页面计数与历史一致，或明示本轮不计入”。当前两者都没有。 |
| **修复方案** | 采用方案 A：手动 run 也传 `update_counters=True`，与定时任务同口径；`round_completed` 仍只在 `checked_count >= standard_validity` 合法总数时置真，不因单次手动 run 直接完成。改 `docker/api/validity.py`；补 API 测试断言“手动 run 必须传 true”。**已实现**。 |
| **验证** | `pytest tests/test_api_validity_manual_counters.py tests/test_batch3_validity_wiring.py tests/test_validity_checker_full.py tests/test_validity_config_api.py -q` → **95 passed**。 |
| **修后通过** | **AC-5 子场景（手动检查计数）**；AC-5 整体还受 P1-02/P1-07/P2-11 影响。 |
| **状态** | **已修（2026-11-10）**：`docker/api/validity.py` 手动 run 改 `update_counters=True`；新增 2 例 API 测试。 |

---

### P1-02 `validity_batch_report` 每 10 条中间消息硬编码 `count=0, changed=10`

| 项 | 内容 |
|---|---|
| **现象** | `pilotstd/core/_validity_pipeline.py:197-199`：每累计 10 条变化就发 `validity_batch_report`，payload 固定 `count: 0, changed: 10`，与最终报告（`:341-342` 的 `len(candidates)/len(changed_list)`）不一致。用户会收到“检查 0 条、变化 10 条”的消息。 |
| **证据** | 代码行如上；`17-validity-state-machine.md:94` 已把它记为细节；`tests/test_validity_checker_full.py:775` 只断言“发了”，没断言数字。 |
| **来源** | 17 §五注、AC-3/AC-5、代码复核 |
| **影响验收** | **AC-3/AC-5 部分 FAIL**：通知对账要求消息数字可对账；中间消息会污染对账。 |
| **修复方案** | 采用“真实进度”而非删消息：`_apply_validity_result` 增加 `checked_count/failed_count`，`_process_validity_batch` 传 `i+1` 与累计失败数；中间 payload 为 `count=已处理条数、changed=累计变化、failed=累计失败`；最终报告口径不变。改 `_validity_pipeline.py`；测试断言第 10 条变化时 `10/10/0`。**已实现**。 |
| **验证** | `pytest tests/test_validity_checker_full.py tests/test_notification_e2e.py -q`；相关 validity 套件 **95 passed**。 |
| **修后通过** | **AC-3、AC-5 子场景（中间报告数字）**。 |
| **状态** | **已修（2026-11-10）**：删除 `0/10/0` 硬编码，中间报告使用已处理/累计变化/累计失败。 |

---

### P1-03 `fetch_failures` 只写不读，公告抓取失败无可见出口

| 项 | 内容 |
|---|---|
| **现象** | `pilotstd/announce/persistence.py:67-70` 只 `INSERT INTO fetch_failures`；全仓**没有 SELECT**（表普查 read=0，只有 tests 读）。`GET /api/announce/fetch-log` 读的是 `announcement_record`，不是失败表。公告适配器抓取异常只进日志/`fetch_failures`，用户看不到“哪次抓取失败、失败几次、是否恢复”。 |
| **证据** | 代码行；表普查 B11；`docker/api/announce.py` 的 `fetch-log` 实现；`08 #21` 只承诺“超过 36 小时未成功抓取会告警”，未覆盖单次失败。 |
| **来源** | 表维度 B11、AC-7、公告链路文档 |
| **影响验收** | **AC-7 部分 FAIL**：判据要求“任一阶段故障用户能看到”。抓取失败是主链阶段，当前只有日志。 |
| **修复方案** | 1）新增 `GET /api/announce/fetch-failures`（登录用户只读）返回最近失败与未解决数；2）`AnnounceService.get_fetch_failures()` 聚合；3）适配器本轮成功时 `resolve_site_failures(source_site)` 把该站历史未解决失败标记 resolved；4）`AnnounceView` 显示失败面板（未解决数 + 最近 5 条）。**已按此实现**。 |
| **验证** | `pytest tests/announce/test_persistence.py tests/test_api_announce_fetch_failures.py -q`（12 passed）；`AnnounceView.test.ts` 7 passed；`check_i18n_key_count.py` 三语 947 键一致。 |
| **修后通过** | **AC-7 子场景（公告抓取失败历史可见）**；AC-7 整体仍待 P1-04/P1-05/P2-10；同时增强 AC-2/AC-4 的“抓取失败/未恢复”可见性。 |
| **状态** | **已修（2026-11-09，commit `35283be6`）**：`list_failures/failure_counts/resolve_site_failures` + `get_fetch_failures` + 端点 + 公告页面板；失败历史/是否恢复现在有读侧。 |

---

### P1-04 `batch_state` 只写不读、状态恒 `completed`，无断点续跑

| 项 | 内容 |
|---|---|
| **现象** | `pilotstd/query/engine/_batch_dispatcher.py:370-394` 只在批次**结束时** `INSERT OR REPLACE ... status='completed'`；全仓**没有 SELECT**（表普查 B10，只有 tests）。表注释与 `_migrate_v16_v49.py:382` 写“支持中断后断点续传”，实际没有续跑逻辑。 |
| **证据** | 代码行；表 DDL 注释；`23-peripheral-features.md` 说任务中心真实消费方不完整；`tests/unit/query/engine/test_batch_dispatch.py:121` 只测 `_persist_batch_state` 写入。 |
| **来源** | 表维度 B10、AC-7、23 §三 |
| **影响验收** | **AC-7 部分 FAIL**：重启/中断后没有“从已完成项继续”的路径；表却声称有。 |
| **修复方案** | 采用方案 A：**定性为批次完成审计表**，不实现续跑。代码 docstring 写明“只写不读、不作为续跑读侧”；`query/README` 删除虚假的“恢复流程”，改为“当前没有恢复流程”；`overview`/`migrations` 同步改名。历史迁移注释不改（P-106）。**已实现**。 |
| **验证** | `pytest tests/unit/query/engine/test_batch_dispatch.py -q` → **16 passed**；新增“写入 status=completed 审计行”断言。 |
| **修后通过** | **AC-7 子场景（不再有假续跑承诺）**；AC-7 整体仍 partial（P1-05 已修，P2-10 等）。 |
| **状态** | **设计如此（2026-11-10）**：`batch_state` 是完成审计，不用于续跑；触发重开条件＝产品明确要求“进程重启后续跑批量查询”，届时按方案 B 补读侧/幂等/stale 判定。 |

---

### P1-05 `monitor_stats` 只写不读，服务重启后今日统计归零

| 项 | 内容 |
|---|---|
| **现象** | `pilotstd/monitor/config.py:82-154` 的 `MonitorStats.__init__` 从 0 开始，`_get_db` 只用于 `_flush()` 写 `monitor_stats`；全仓没有 SELECT（表普查 B12 read=0）。重启后 `processed_today/success_today/failed_today` 全部归零，监控面板“看起来今天什么都没发生”。 |
| **证据** | 代码行；表普查 B12；`tests/test_monitor.py` 只测内存单例，不测重启；`08 #2` 只修了归档，没有提统计。 |
| **来源** | 表维度 B12、入口 A5、AC-2 |
| **影响验收** | **AC-2 部分 FAIL**：判据明确要求“重启后今日统计不归零”。 |
| **修复方案** | 新增 `MonitorStats.load_today()`：按 `stat_date=今天` 读 `monitor_stats` 恢复 processed/success/failed；由 `docker/app.py` 启动时调用（不改变 `MonitorStats()` 单测默认零值）；DB 失败 warning 后保持 0。`_flush` 保持 INSERT OR REPLACE。**已实现**。 |
| **验证** | `pytest tests/test_monitor.py tests/test_monitor_scheduler.py tests/integration/test_monitor_archive_e2e.py -q` → **49 passed**；新增恢复 7/5/2、DB 失败保持 0 两例。 |
| **修后通过** | **AC-2**（重启后今日统计不归零）。 |
| **状态** | **已修（2026-11-10）**：`load_today` + 启动接线；DB 失败降级不阻断。 |

---

### P1-06 企微/钉钉/飞书真实发送未复测；wechat 曾 100% 失败

| 项 | 内容 |
|---|---|
| **现象** | 2026-10-19–11-02 生产 wechat `141/141 failed`（`<urlopen error Tunnel connection failed: 400>`）；11-02 清空 `proxy_url` 后 `/test` 成功、`/test-event` 落库 success。但 dingtalk/feishu 一直“未配置”，T-40 仍要求“部署环境补一次真发”；A-27.1 要求企微/飞书真实 API 验证。AC-3 的“每个启用渠道恰好 1 条”目前只有 telegram/wechat 的部分证据。 |
| **证据** | `2026-10-31-home-verification-checklist.md:29`（141/141）、`:58-59`（清 proxy 后成功）；`03-open.md` T-40；`03-open.md` A-27.1；`2026-10-29-stage-completion-summary.md` §二。 |
| **来源** | T-40、A-27.1、home checklist、AC-3 |
| **影响验收** | **AC-3 部分 FAIL**：多渠道路径未全部验证；如果唯一启用的渠道是 wechat，历史失败会直接导致“通知不可达”。 |
| **修复方案** | 不改代码（代码已有 fake transport 单测）；在验证/生产环境每渠道发 1 条（谁提供凭证谁发），把结果写回 `03-open` 对应行；至少覆盖 text + 一张卡片/markdown。若凭证不可得，标 `accepted-unverified` 并写入发布说明。 |
| **验证** | `POST /api/notification/test` + `POST /api/notification/test-event`；查 `notification_log.status/success`；记录时间/渠道/消息 id。 |
| **修后通过** | **AC-3**（四渠道真实可达）。 |
| **状态** | **未闭环（外部凭证/真发窗口）**：代码侧 fake transport 已测，但 T-40/A-27.1 需要真实渠道凭证与可发送窗口；不可得时按修复方案标 `accepted-unverified`。 |

---

### P1-07 `validity.auto_move_expired` 出厂 True，与代码注释/部分文档“默认关闭/未开启”矛盾

| 项 | 内容 |
|---|---|
| **现象** | `pilotstd/core/config/defaults.py:154` 设 `"validity.auto_move_expired": True`；`ConfigManager` 会把默认值灌入配置。但 `pilotstd/core/validity_checker.py:80` docstring 写“默认关闭（false）”，`26-fix-dossiers.md:138` 写“仍未开启”，`08` 没有说明。实际 `data/config.json` 也是 `True`。也就是说：**升级/首装后，L2 判废止就会搬文件**，而维护者按注释以为不会。 |
| **证据** | 三个文件的行；`data/config.json` 的 `validity.auto_move_expired=true`；`26` 总结又说“已启用（2026-11-07）”——同一文档自相矛盾。 |
| **来源** | defaults.py、validity_checker.py、26 D-03、AC-5 |
| **影响验收** | **AC-5 部分 FAIL**：行为与文档不一致，验收无法判断“预期是否搬移”；若用户不想自动搬，会丢文件位置。 |
| **修复方案** | 裁定“默认开”是 2026-11-07 的有意决策：改 `validity_checker.py` docstring、`26` D-03 根因/边界/就绪度三处，补 `FACTORY_DEFAULTS` 默认值测试；不改 `defaults.py` 行为，避免升级后突然变成“不搬”。**已实现**。 |
| **验证** | `pytest tests/test_batch3_validity_wiring.py tests/test_validity_checker.py -q` → **20 passed**；`FACTORY_DEFAULTS["validity.auto_move_expired"] is True` 断言钉住。 |
| **修后通过** | **AC-5 子场景（默认开关与文档一致）**。 |
| **状态** | **已修（2026-11-10，文档/注释对齐）**：默认 true 不变；旧文档“默认 false/仍未开启”已更正；补默认值测试。 |

---

### P1-08 人工端到端验收未执行：`人工测试方案.md` 全部 ⬜

| 项 | 内容 |
|---|---|
| **现象** | `docs/guides/人工测试方案.md:307-359` 的记录表（1.1–8.5、含 6.1 一键、5.1–5.6 归档、3.1–3.7 下载）**没有任何一项打勾/填数**。仓库只有单元/集成/门禁证据，没有一份人工签署的“扫描→查询→下载→归档→通知”端到端结果。 |
| **证据** | 文档记录表全 ⬜；`ACCEPTANCE_CASES.md` §4 已把“人工验收未执行”列为局限；`2026-10-29-stage-completion-summary` 也只到接口级验证。 |
| **来源** | 人工测试方案 §五、AC-1..7、报告维度 D |
| **影响验收** | **全部 7 条 AC 的证据强度降级**：代码/单测通过 ≠ 用户可见流程通过。 |
| **修复方案** | 不改代码；在验证环境按 `人工测试方案` 的核心子集执行并记录：1.1–1.7（扫描）、2.1–2.10（查询）、3.1–3.7（下载）、5.1–5.6（归档）、6.1（一键）、6.5.1–6.5.4（缓存）、8.1–8.5（UI）。每项填结果/数字/截图路径；至少覆盖 20 个文件的一键。把“核心子集通过”作为发布门槛。 |
| **验证** | 文档记录表由 ⬜ 变 ✅/❌ 并附证据；失败项回到本台账新增 ID。 |
| **修后通过** | **AC-1、AC-2、AC-3、AC-5、AC-7** 的用户可见证据补齐；AC-4/AC-6 仍需接口/多用户用例。 |
| **状态** | **推迟至用户最终验收（2026-11-13 用户裁定，对系统无影响）**：Windows 端与 Docker/CLI 共享同一引擎，引擎逻辑已由测试覆盖；未验证的只是 PyQt6 UI 层（按钮/路径），最坏是界面问题，不影响服务端与数据。不再列入未闭环阻塞项；最终交付前提醒用户本人验证。**2026-12-14 复核**：仍按用户裁定推迟，`人工测试方案` 71 项未执行，标“未验”，不伪报通过。 |

### P1-09 monitor 归档后不清理 Inbox 根下的空子目录

| 项 | 内容 |
|---|---|
| **现象** | `pilotstd/monitor/scheduler.py:25 _cleanup_empty_dirs` 在 `start_dir == watch_root` 时直接 `return 0`。`_on_file` 对“文件直接放在 Inbox 根”的场景传 `source_root=inbox`，导致 `inbox/empty_child` 不被清理。U38 C21 实测：`_on_file` 归档后 `empty_child` 仍在。 |
| **证据** | `scheduler.py:25-50` 的 `start == root` 提前返回；`tests/test_u38_measurements.py::test_c21_on_file_cleans_empty_child_dir`（修复前 strict xfail，修复后 8 passed）。 |
| **来源** | U38 C21、AC-2/AC-7、W-001 空文件夹项 |
| **影响验收** | **AC-2/AC-7 部分 FAIL**：监控投放后 Inbox 残留空目录，用户看到“已归档但目录还在”。 |
| **修复方案** | 已修：`os.walk` 遍历时跳过 `dirpath == root` 本身，继续清理 root 下空子目录；不删除 watch_root。 |
| **验证** | `pytest tests/test_u38_measurements.py tests/test_monitor_cleanup.py -q` → **8 passed**；全量 **6279 passed**（C21 由 xfail 转正常）。 |
| **修后通过** | **AC-2/AC-7 子场景（Inbox 根空目录清理）**。 |
| **状态** | **已修（2026-11-10）**：`_cleanup_empty_dirs` 跳过 root 本身；C21 测试由 strict xfail 转正常。 |

### P1-10 cloakbrowser 0.7.1 与 playwright 1.65 不兼容

| 项 | 内容 |
|---|---|
| **现象** | Docker 启动反复报 `ModuleNotFoundError: playwright._impl._js_handle`，`from cloakbrowser/human/engine.py:29`；cloakbrowser 0.7.1 声明 `playwright>=1.53` 无上限，1.65 移除该私有模块后 import 失败。 |
| **证据** | 临时 venv：0.7.1+1.65.0 精确复现；0.7.1+1.62.0 OK；0.7.2+1.64.1 import OK；0.7.2+1.65.0 resolver 拒绝；`pip check` 无冲突；Docker build 日志安装 `cloakbrowser-0.7.2` + `playwright-1.64.1`。 |
| **来源** | U39、Docker 启动日志、cloakbrowser CHANGELOG 0.7.2 |
| **影响验收** | 浏览器自动化/`wechat_ip` 在 Docker 不可用；若 import 在启动路径上会阻断服务。 |
| **修复方案** | `docker/requirements-docker.txt`：`cloakbrowser==0.7.2` + `playwright==1.64.1`；Dockerfile 增加 `RUN python -c "from cloakbrowser import launch, launch_persistent_context"`，失败即 fail build。 |
| **验证** | wechat_ip 单测 **26 passed**；临时 venv import 成功；Docker build smoke（CI `docker` job）通过；Docker 运行时 import 待部署/CI 容器再跑一次。 |
| **修后通过** | **U39 依赖兼容子场景**；不改变 wechat_ip 业务逻辑。 |
| **状态** | **已修（2026-11-10，含 Docker build smoke）**。 |

### P1-11 启动校验无痕删除 `file_index`（2026-12-13）

| 项 | 内容 |
|---|---|
| **现象** | 2026-12-13 09:03:29 服务启动时，`file_index` 启动校验清理了 3 条“失效记录”；对应 id `4127/4189/4093`。三行在 2026-12-12 06:15 仍存在（audit DB_QUERY `row_count=1`），09:07 已不存在；**没有逐行删除审计**，只有启动日志一行“清理 3 条失效记录”。 |
| **证据** | `app.log`：`2026-12-13 09:03:29 [I] log.FILE_I file_index 启动校验完成（延迟 5.0s），清理 3 条失效记录`；`audit_logs` 在 22:15 后无 file_index DELETE/UPDATE 记录；`docker/app.py` 启动对账不覆盖该删除；`pilotstd/core/file_index.py:203-244` `validate_paths()` 对路径不存在的行 `DELETE FROM file_index`，只记总数不记 id/path；清理代码 `cleanup_missing_registrations` 要求 `missing_at` 非空且 >30 天，不满足。 |
| **来源** | 0.274.14 repair 前核对（4127/4189/4093 消失）；app.log + audit + task_history |
| **影响** | 生产 `file_index` 行可被启动校验无痕删除：运维无法从审计追到 id/路径/时间；runbook 的 8 行预期变 5 行，且无法判断是正常失效清理还是误删。 |
| **修复方案** | `validate_paths()` 删除前写审计（每行或每批一条：`action=FILE_INDEX_INVALIDATE`，detail 含 id/file_path/reason/missing 计数）；保留现有 mass-delete 保护；不改 schema。启动日志应输出被删 id 列表（至少前 N 条）。 |
| **验证** | 临时库造 3 条路径不存在的行 + 1 条正常行：修复前 `audit_logs` 0 条、正常行保留；修复后 3 条 `FILE_INDEX_INVALIDATE`、正常行保留；mass-delete 场景仍只报告不删除。 |
| **状态** | **已修（0.274.21，代码+副本库测试；部署后生效）**：`validate_paths()` 逐行写 `FILE_INDEX_INVALIDATE`（id/file_path/reason/missing_count/total_count），审计失败/无 id 保留不删；新增 `tests/test_p1_11_validate_paths_audit.py` 4 例（逐行审计/审计失败不删/单行失败/ mass-delete 不写审计），与既有保护回归 16 passed。 |

> 备份/恢复面：备份清单可见 `pre_migration_v90_to_v91.bak` 2026-12-12 06:06:22、
> `pilotstd_maintenance_root_consistency_20261212_061245.bak` 06:12:45、
> `pilotstd_maintenance_root_consistency_repair_20261213_091034.bak` 09:10:35；
> `audit_logs` 无 RESTORE 动作，当前也无生产恢复入口（P2-24）。`net view \\192.168.1.18`
> Access denied，`/app/data` 未挂载，**DB/WAL mtime 无法读取**；不据此断言发生过换库/恢复，现场保留。

---

> P2 规则：必须写“如果不修，代价是什么”。

| ID | 问题 | 证据 | 如果不修，代价 | 修复建议 | 来源 |
|---|---|---|---|---|---|
| **P2-01** | 死列/只写字段 7 个：`announcement_record.approved_by`、`api_keys.created_by`、`fetch_checkpoint.since_date_override`、`fetch_failures.last_retry_at`、`query_metrics.recorded_at`、`standard_validity.last_status_updated_at`、`validity_check_log.previous_status`。**状态：方案 B 已落地（2026-11-11）**：`18` 新增 deprecated/只写未读表；**不删列**，未来确认永久废弃再评估 v77 迁移 | 表列普查 + grep：前 5 个仅迁移/DDL；后 2 个只写不读 | 维护者以为“有审批人/重试时间/上一状态”可查，实际查不到；schema 噪声增加误判 | 方案 B：`18` 标 deprecated + 未来 v77 条件；不删列 | 表维度 B22、§2.3 |
| **P2-02** | 死配置旧的 `update_interval` 键（`defaults.py:157`、`config.json`），API 实际用 `total_weeks*7`。**状态：已修（2026-11-11）**：从 `FACTORY_DEFAULTS` 删除；旧 config 键残留也不读取；API 兼容响应仍计算 `update_interval` | `defaults.py`、`docker/api/validity.py:133-136`、config 普查 | 运维改 `update_interval` 不生效，误以为检查频率变了 | 从 defaults 删除；读取处统一 `total_weeks`；`settings_schema` 无需同步（未登记） | 配置普查、P2-02 |
| **P2-03** | 零调用函数/方法：`CacheManager.mark_stale/mark_valid`、`scope_of`、`TaskQueue.register_handler/pause`、`PipelineStore.is_stop_requested/mark_interrupted`、`verify_password`、`to_iso/days_ago_iso`、`get_fallback_chain`、`install_wheel_bytes`、`parse_hcno_from_search_page`、`execute_request_interval`、21 个 `_get_*_adapter`、`_on_query_result_ready`、`DirBuilder.ensure_expire_dir`（U38 实测零调用）。**状态：部分完成（批 1/2 已收口；批 3 可选未做）**：删 `get_fallback_chain`、`execute_request_interval`；其余经 grep 发现被测试/公开 API 使用，不盲删。**批 2 完成（2026-11-14）**：13 组逐条裁定，**0 删除**（12 组为扩展点/工具族/离线能力/脚本消费者/测试夹具，1 组 `_on_query_result_ready` 需随 UI 重构迁移测试），每条附触发条件见 `docs/debt/p2-03-dead-code-triage.md`。**同日执行删除 1 项**：`web/src/components/TaskProgress.vue` 全库无 import、行覆盖 0/3，已 `git rm`（前端 366 passed / build 通过；删除后 `git grep -n TaskProgress -- web/src` **0 命中**），见 triage §五 | vulture 60% + grep 逐条；本次发现 `mark_stale/mark_valid/scope_of/verify_password/to_iso/days_ago_iso/install_wheel_bytes/parse_hcno/ensure_expire_dir/pipeline_store` 均有测试 | 死代码让 vulture 噪声/维护者误以为有入口；`verify_password` 是安全陷阱（旧格式） | 批 2：逐项区分“测试专用/公开 API/动态入口”，再决定删或 allowlist；getters 已由 A-33 裁定；给 vulture 加零调用 allowlist | A-33、W1-U1、vulture |
| **P2-04** | 文档数字/状态漂移：`13` 仍把 Q7 写成“未覆盖”（未区分主表已修/公告回退未修）、`17` 说队列表不存在、`18` 同页写“43 表/清单 41”（SQLite 实测 **45 张业务表**，46 含 `sqlite_sequence`；G-052 从迁移提取 **43**）、`19/24` 说无停止按钮/归档不含下载件、`20` 写 **134 条**（G-052 口径 **123 个 `/api` 路径**；`audit_api_matrix` **139 route/call pairs**，含非 `/api` 与方法对；三个口径未注明）、`index` 写 G-005~G-050（有 G-052）、`DOCUMENTATION_MAP` 117 篇（当前活跃 155＝审计前 153 + 本次新增 2）。**状态：已修（2026-11-10）**：13/18/20/index/MAP 已更新；17 已在 P1-07 修；19/24 复核已是“停止按钮/下载件入归档”，无需改 | 各文件行；G-052 `load_facts()`=123 routes/43 tables；`audit_api_matrix`=139；SQLite=45 业务表 | 下一个人按文档会得出相反结论，重复排查/误改 | 更新上述 8 处；**在同一处写清口径**（“唯一 `/api` 路径”/“route×method 对”/“业务表”）；把“路由数/表数/文档数”改为生成或加门禁；`index/MAP` 与 `find_docs` 输出对齐 | 13/17/18/19/20、index、MAP |
| **P2-05** | **8 条** markdown 死链 + 4 篇孤儿文档：`docs/architecture/modules/core.md:452`、`manager.md:199/200`、`parser.md:60`、`ui.md:61/62/85`、`debt/02-accepted.md:113` 指向已归档/已删的 plans 或 `STATUS.md`；孤儿 `notification-custom-menu.md`、`notification-field-contract.md`、`notification-stages-contract.md`、`openapi-frontend-contract.md`（扫描器另报的 `PITFALLS.md` “self” 是代码块 `](self)` 假阳性，已剔除）。**状态：已修（2026-11-10）**：死链改指 `docs/.local/archive/2026-11-08/docs/plans/...` 或活文档；4 篇孤儿挂到 `docs/architecture/notification-system.md` §五 | 自写链接扫描（相对/根路径都试）；G-032 只查代码 span | 新人点开 404；契约文档没人找到，重复定义 | 修 8 条链接（改 `../../debt/...`/归档路径/删 `STATUS` 链接）；4 篇入 `DOCUMENTATION_MAP` 或 `index`；G-032 增加 markdown 链接维度并跳过 fenced code block | 链接扫描、G-032 |
| **P2-06** | `scripts/check_g_032_doc_health.py` 首字节 EF BB BF（BOM）；G-010 报 `invalid non-printable character U+FEFF` 并跳过函数规模检查；G-050 对 SyntaxError 文件静默跳过 | 字节检查；`check_all` 输出 `[WARN] 语法解析失败`；G-050 已知局限 | 文档健康门禁自身不在 AST 门禁覆盖内；BOM 类问题可能扩散 | **已修（2026-11-10）**：去 BOM；新增 `tests/test_no_bom.py` 扫描 `pilotstd/ docker/ scripts/` 全量 `.py`；G-038/G-050 后续再加 BOM 维度 | 入口 A/门禁输出 |
| **P2-07** | 门禁覆盖缺口：`ci.yml:898` `check_module_doc_mappings.py --strict` 仍是告警期（exit 0）；G-031 只校验“文档存在+映射齐全”，不校验内容数字；G-048 只校验 `core.md` 的模块数。**状态：部分修（2026-11-13；strict-block 已接，正文数字校验仍未完成，不算完成）**：① `--strict-block`（v2.40）模块映射未同步即 fail CI；② **G-052 数字声明校验（v2.43）**：`COUNT_CLAIMS` 6 处写死数字（42 router 模块 / 124 唯一 API 路径 / 140 route×method / 43 表 / 32 迁移模块）与代码抽取不一致即阻断，声明被删也阻断；同批修正 4 处漂移（41→42、132→124、41/29→43/32、123/139→124/140） | `ci.yml`、gates G-031/G-048/G-052、A-4/E-6、`tests/test_check_docs_drift_counts.py` | docs-sync 永远不阻断；`index/MAP/18/20` 的数字漂移无人拦 | 已接 6 处；文档正文任意数字（如“N 条/N 篇”）抽取仍不可靠，扩围前先定义口径；**2026-11-14：COUNT_CLAIMS 增加 `reason` 必填校验**（`check_count_claims_meta`，缺理由即 `claim_meta` 违规；6 条声明已逐条补理由），扩围度量（"近 3 个月改动文档"的改动定义、抽检通过率 vs 全量）仍待裁定。**2026-11-14 第二阶段已落**（用户裁定口径）：`audit_count_claims.py` 以 `git log --since` ∩ 含计数声明为分母，机器全量查登记/理由（`--strict`，浅克隆直接 FAIL 不降级），人工季度抽检理由；第 6 类"通知事件数"登记 `16-notification-matrix.md`；宽口径抽样 15 篇修正了"`N 张`"漏命中。**全量证据（2026-11-14）**：按命中位置复跑 221 篇——18 处命中 / 11 处已覆盖 / 6 处豁免 / **0 未登记** / 1 处无法机械核对（SQLite 实测表数），并据实补登记 `03-architecture` 正文复述、改写 `18` 标题的历史快照写法；7 条"装不进 6 类"的数字只记录不扩类，见 `docs/records/2026-11-14-g052-count-claims-full-audit.md` | A-4/E-6、G-031/G-048/G-052、本次实测 |
| **P2-08** | UI 覆盖率 23%（U56），`TaskView.vue` 有效行 462 > 400（G-010 警告）；GUI 只在 CI/Windows 跑。**状态：部分完成（2026-11-09）**——补 3 个 GUI 用例，TaskView 行覆盖 **60.34→74.56%**、分支 **45.88→59.74%**、函数 **57.14→71.42%**；**不拆分**（理由见 §5.4） | U56 §2；G-010 输出；本次 vitest coverage | GUI 回归只能等 CI；TaskView 继续膨胀，后续改一键流程风险高 | 保持现有拆分（`TaskHistoryList`/`types`/`taskPipeline`）；本次补失败/历史/恢复分支；拆分触发条件见 §5.4；**2026-11-14：落地 G-054 单文件覆盖率棘轮**（scripts/check_gui_coverage_ratchet.py + scripts/gui_coverage_baseline.json，CI 	est-frontend；TaskView 74.56% / TaskHistoryList 9.09% / taskPipeline 87.5%，types.ts 列 type_only 不计阈值），**2026-11-14 补 TaskHistoryList 直接挂载测试 6 例**（四状态/分页/详情-重跑-删除事件/英文 locale），行覆盖 **9.09% → 100%** 并同 PR 收紧基线；CI run 43584408939 全绿（13/13）。**G-054 自 491b1175 起才在 CI 真正生效**：此前 `pnpm run test -- --coverage` 的 `--` 被 vitest 当位置参数，覆盖率从未开启（假绿）；74.56/9.09/87.5 三个基线值由本地 `npx vitest run --coverage` 生成，CI 于 43584408939 首次按同口径校验。**2026-11-14 第二批路径调查（只读）**：`src/components/TaskProgress.vue` 全库无 import（行覆盖 0/3）→ 属死组件，转 P2-03 候选，**不纳入 P2-08**；`src/components/TaskManager.vue` 行 51.85% / 分支 27.9%（仅 i18n 切换用例与 Settings stub 覆盖），且不在 TaskView 链路（TaskView 不 import 二者）→ 第二批**取消**，失败分支覆盖另立 P2-08 子项或随 G-052 扩围批次再定；**规则**：提升覆盖率的 PR 必须同 PR 收紧基线，改名同 PR 改路径；**2026-11-14 裁定**：diff coverage 分两步——门禁先"只报告不阻断"运行 1~2 个月，按数据定阈值后再转阻断；流程侧 PR 模板已写死"先补测试再提 PR"（两者互补） | U56、G-010、本次覆盖 |
| **P2-09** | `/api/auto` 调 `mgr.auto_run()` 无 `root_path`；`auto_run(root_path, ...)` 必 TypeError，admin 调用 500。**状态：已修（2026-11-10）**：改用 `storage.inbox_dir`（默认 `/inbox`）传入 | `docker/api/auto.py:25`、`facade/_auto.py` 签名、`08 #13` | 暴露的 admin 端点不可用；若有人按 API 文档调用会以为系统坏了 | 传 `get_settings().storage.root_dir` 或 `get_library_root()`；若确实废弃则返回 410 并从 `20` 删除；补 API 测试 | 08 #13、入口 A7 |
| **P2-10** | 验证底座问题：G-050 仍余 168 条（46 pass/50 return/72 debug）；`pytest` 6254 passed 但进程 exit 1（stderr 的 `UnicodeDecodeError` 被 PowerShell 包成 NativeCommandError）；`pnpm test` 354 passed 但 exit 1（同类）。**状态：批 1+2+3+4 完成（2026-11-13/14）**：批 1 非迁移 50 条（3 条升 warning：`_static_token`/备份裁剪/`.bak` 回滚；47 条 allowlist）；批 2 scripts 22 条（1 条升可见：`check_g_013` 读 commit message 失败改 stderr `[WARN]`；21 条 allowlist）；批 3 query 19 + wechat_ip 5 + scan 4 = 28 条全部 allowlist（网络/解析/浏览器回退由上层结果暴露）。基线 **168 → 164**（pass 46/return 48/debug 70，批 3 无变化），G-050 PASS；逐条理由见 `docs/debt/p2-10-silent-errors-triage.md`。**exit 1 已修（2026-11-13）**：根因是 `aggregate_buffer.py` 定时线程在 pytest 捕获关闭后仍 `logger.debug`（`ValueError: I/O operation on closed file`）；加 `_closed` 标记，shutdown 后晚到的 `_on_timer`/`_schedule_next` 直接返回，新增回归用例 `test_timer_callback_after_shutdown_is_dropped`。全量 6740 passed/12 skipped，通知相关 1248 passed。**批 4（2026-11-14）**：`pilotstd/ui/` 28 条——2 条升 warning（清理空目录扫描失败、站点规则 JSON 损坏）、26 条 allowlist（明细见 `docs/debt/p2-10-silent-errors-triage.md` §九）；基线 **164 → 162**（pass 46 / return 47 / debug 69）。**P2-10 四个批次全部完成，无剩余** | `silent_errors_baseline.json`；本次全量；`04-watch` V-2；`docs/debt/p2-10-silent-errors-triage.md` | “全绿但 exit 1”会训练人忽略退出码，真失败被漏；静默错余量让新错误混入 | 批 4：ui 28 条；另修 `aggregate_buffer` 已修，残留 subprocess GBK 解码告警待清 | G-050、V-2、本次实测 |
| **P2-11** | v74 后仍有畸形 `standard_validity` 键无法唯一还原。**状态：数据已拿到（2026-11-13），实际 7 条（台账原记 4 条已过时）**：远程备份 `pre_migration_v75_to_v76.bak` 的 `standard_validity` 819 行，前导空格+缺代号键 7 条——` 11-2020`/` 23-2021`/` 7-2019`/` 8001-2019`/` 8002-2022`（file_index 候选均为 `TSG` 主规程 + `T/SG` 修改单，规范键 `TSG …` 已存在 ⇒ **合并到 TSG**）＋ ` 19001-2020`/` 47008-1947`（file_index 无同号同年行，`47008` 只有 2010/2017、`19001` 只有 2016 ⇒ **manual_required**）；未发现 `47013-2015` 的 part 歧义（规范键唯一）。**dry-run 脚本已就绪（2026-11-13）**：`scripts/repair_validity_keys_v2.py --db <path>`（默认 dry-run；`--apply` 先备份再写、幂等），对远程备份实跑结果 **merge 5 / manual_required 2**；3 例测试锁定 dry-run 不写、apply 备份+合并+幂等。**2026-11-15 更新**：线上快照副本（819 行）用 --source validity（内部同号/同年 canonical）实跑 **merge 5 / manual 2**，apply 后 819→814、畸形 7→2、二次 dry-run 幂等；TSG 文件查证：/inbox 35 处 + /standards 8 处（未全丢）；根因（空代号拼键）已修（build_standard_number + register 守卫）；**2026-11-15 生产 apply 已执行**：备份 pilotstd_manual_20261115_123510.bak → 819→814、distinct=814、畸形 7→2、integrity ok、FK 4 条与 11-09 备份一致（既有）；二次 dry-run 仅 2 manual。同日 33 份 TSG 归档 moved 33 / failed 0，file_index TSG 0→33，notification_log user_id=1（P1 生产验证）。` 47008-1947` 已定位为合订本识别作用域缺口（scan TextCleaner 未覆盖 parse_std_number），已修；**2026-11-15 终态**：` 47008-1947` 已按裁定删除（总数 814→813），` 19001-2020` 保留并标记为已知畸形键（无同号/同年证据、无对应文件） | 26 D-03、27 §5、`_migrate_v74`；2026-11-13 远程备份实测（`/api/backup/download`）、`scripts/repair_validity_keys_v2.py` | 这 7 条永远不被 L1/L2 正确处理，统计分母也排除它们 | 等生产窗口：`--apply` 执行（先 dry-run 留档），2 条 `manual_required` 在 UI 可见 | 26 D-03、27 §5、远程备份实测、脚本测试 |
| **P2-12** | CLOSEOUT 遗留：明文凭证文件已删除、3 个文件已脱敏，但**凭证未轮换**（百度/腾讯/阿里云/Docker 密码）。**状态：已轮换并复核（2026-12-14）**：12-13 audit_logs id `15443 PASSWORD_CHANGE`（sessions_revoked=10）、`15445 STATIC_TOKEN_REFRESH`（db_synced=true）；复核旧 token 401 / 新 token 200（只读端点）、旧密码 401 / 新密码 200；证据见 `docs/records/2026-12-14-p2-12-token-rotation-evidence.md`，不重复轮换 | `audit_logs` 15443/15445、只读 API 状态码、`docs/records/2026-12-14-p2-12-token-rotation-evidence.md` | 凭证泄露后删除文件不等于失效 | 已轮换两值；`config/docker_creds.json` 同值副本已同步；DSH 会话日志按用户裁定保留 | 2026-12-14 复核记录 |
| **P2-14** | 远程 Docker 的 `/app/config/site_capabilities.yaml` 缺失，导致 2026-11-11 两轮 validity 批量检查各 22 条全失败（`[Errno 2] No such file or directory`）。**状态：已修 + 已部署验证（2026-11-13）**：远程 `/api/system/version` = `0.181.8`（image `ghcr.io/leanmore/pilotstd:v0.181.8`，health commit `38d04b7c`，含修复 `8ca0106b`）；`POST /api/validity/run` → 200、40s、**checked=30 / changed=8**（修复前 22/22 failed）；`/api/validity/history` 新增 `2026-11-13 checked=30 changed=8 success`（此前最高停在 11-05） | 远程 `/api/system/version`、`/api/validity/run`、`/api/validity/history`；修复前 `batch_summary` 22/0/22 | 有效性检查在远程实际不可用；22 条标准全部 failed，AC-5 生产级无法通过 | 已闭环；后续新部署按 `docker/entrypoint.sh` 的 `config-defaults` 播种逻辑验证 | 2026-11-13 远程实测、`batch_summary`、`test_docker_config_seed.py` |
| **P2-13** | 11 个前端视图未配置 `meta.permission`（`audit_api_matrix` 的 `unguarded_views`：`AnnounceDetail`、`AnnounceView`、`FavoritesView`、`ForbiddenView`、`HomeView`、`LegacyRedirect`、`NotificationLogsView`、`OrganizeView`、`PendingView`、`RegisterView`、`StandardsStatusView`）；其中 **`OrganizeView` 的“加入有效性队列”调用 admin-only `/api/validity/enqueue`**，非 admin 点按钮会得 403。**状态：已修（2026-11-10）**：11 个路由全部补 `meta.permission`（guest/user；Organize user），Organize 的 enqueue 控件按 `role===admin` 隐藏；audit `unguarded_views=0` | `scripts/audit_api_matrix.py`：`unguarded_views=11`；`docker/api/validity.py` 的 `@require_role("admin")`；`OrganizeView.vue:77-88` | 非 admin 进入页面后点按钮得 403/空白，误以为系统坏；权限体验不一致 | 给这些路由/视图补 `meta.permission` 或按钮级 `v-if`（至少 OrganizeView 的 enqueue）；后端 403 返回可读中文；加前端路由守卫测试 | 入口 A2、API 审计 |

> **2026-12-14 P2-03/P2-08/P2-11 复核**：
> - P2-03：对 triage 清单再次 grep（mark_stale 等 13 组均有测试/公开 API/脚本消费者），**0 删除**；不盲删。
> - P2-08：`TaskView.vue` 有效行 465 → 351（抽出 `useTaskRun.ts`）；补停止/继续/分页 3 例；TaskView 行覆盖 74.56% → 80.88%，`useTaskRun.ts` 88.88%，G-054 基线同 PR 收紧；G-054/G-034 已是阻断门禁，diff coverage 无工具/无历史数据、不设伪阈值（评估记录）。
> - P2-11：生产只读查询 `standard_validity` 1193 行，前导空格/缺代号/WORD 畸形键 **0**（此前已知 ` 19001-2020` 已不在库）。

---

## 四、P3（接受不修；写理由与触发条件）

> P3 规则：必须写“为什么不修 + 什么条件下重新考虑”。

| ID | 问题 | 接受理由（为什么不修） | 触发条件（何时重新考虑） | 来源 |
|---|---|---|---|---|
| **P3-01** | v49 迁移 `DROP TABLE user_preferences` 会清空真实偏好；受 P-106 迁移 checksum 不可改 | 改源码会让所有已跑过 v49 的库启动即 `DatabaseError`；实际影响面仅“停在 v48 且有真实 KV 偏好”的库，发布已近 3 个月，基本不存在 | 有人报告“升级后偏好丢失” → 人工从升级前备份恢复，再评估新增 v77 | 08 #22、P-106 |
| **P3-02** | `.doc`（OLE2）附件 python-docx 不支持，正文为空 | 无用户反馈、无样本证明占比；现已从静默升为 warning，不是“不可见” | 出现 `.doc` 附件解析需求 → 引入 antiword/textract 或 UI 明示不支持 | 01 观察项、`_attachment_parser` |
| **P3-03** | 非 GB 无下载适配器；采标 GB 受版权限制 | 设计边界 + 法律限制；不是重试能解决 | 业务要求自动获取且拿到合法来源/授权 → 新增适配器 | 08 #14、11 Q3 |
| **P3-04** | Win watcher 只更新 `file_index`，不归档 | 设计边界；Win 一键走 `auto_run_stream` 是闭环的，watcher 不是主链 | 用户要求“Win 监控目录自动归档” → 接 `auto_run` 并补 GUI 测试 | 08 #3 |
| **P3-05** | 手动/一键下载无 HTTP 断点续传；`.part` 只清理不续传 | 下载成功率高、单文件小；续传需服务端 Range 支持，openstd 不保证 | 大文件/不稳定网络成为主要失败源 → 评估 Range + `.part` 续传 | 08 #7、23 §三 |
| **P3-06** | 外部验证包：T-40 wechat 真发、T-42 限流码、T-43 回调报文、A-22 Windows 托盘、A-27.1 真实菜单 API、A-28 rollback | 全部依赖凭证/公网/Windows 桌面，代码侧已实现并有 fake transport 单测；CI 无法覆盖 | 凭证到位、有 Windows 本机 5 分钟、或发版前必须真验 → 按 `03-open` 逐项执行 | 03-open、ROADMAP S7 |
| **P3-07** | D-14 分档阈值（30/60s）未用真实分布校准 | 样本量不足；当前阈值是初版，且有 `task_context` 埋点可后续取数 | 样本 ≥ 数百条管道/适配器耗时 → 用 P50/P90 校准 | 26 N3、D-14 |
| **P3-08** | `docs/query/README.md:61` 的 v2 细节 TODO；`HomeView.vue:17` 的 grid-layout-plus workaround | v2 仍在积累样本；workaround 在库升级后才可评估，收益低 | v2 灰度稳定 / 升级 grid-layout-plus >1.1.1 → 补文档/删 workaround | V-10、query README |
| **P3-09** | A-32 cookiecutter 把 `myadapter.py` 判为二进制（已用 Jinja2 绕行）；A-5 cookiecutter 真实 CLI e2e 未入 CI | 模板不常改；绕行有注释边界，升级时才需处理 | 升级 cookiecutter / hooks 变更 / 脚手架频繁使用 → 修判定或补 e2e | 03-open A-32/A-5 |
| **P3-10** | A-40 旧数据 `user_id=1` 归属未校验；A-41 failed-items 无 admin 全量视图；A-37 网络 e2e 未接 `PILOTSTD_RUN_NETWORK_TESTS` | 单用户升级可接受；admin 暂无跨用户排障需求；无外网时网络测试才会红 | 启用多用户 / admin 需要跨用户 / 下次改网络测试 → 按条修 | 03-open |
| **P3-11** | `query_metrics` 只被离线脚本 `analyze_routing_metrics.py` 读，无生产出口 | 当前无指标看板需求；表数据可用于离线分析，不算死 | 做查询性能看板/告警 → 接 API/导出 | 表维度 B20 |
| **P3-12** | G-050 已知局限：改名/拆分假红、多语句 `return` 不识别、同 handler 多 debug 只算 1 | 门禁口径有意偏松；假红可人工确认；多语句 handler 的 `info` 在生产可见 | 文件大规模改名/拆分，或新增“多语句 return”模式 → 调整基线键/扫描口径 | gates G-050 |
| **P3-13** | `data/backups/` 保留 2 份迁移前备份（v74→v75、v75→v76，共 4.3 MB） | 迁移前备份是回滚资产；体积小；已清理到只留最近两份 | 磁盘压力 / 备份保留策略变更 → 移出仓库或归档 | CLOSEOUT、目录实测 |
| **P3-14** | CLI `main.py --help` 在无 `SUPERUSER` 时于 argparse 前 FATAL 退出 | CLI 不是交付物（Q8：exe `console=False`、无入口声明），仅开发调试；设置 `SUPERUSER` 后 12 命令正常 | CLI 被列为交付物/文档主推 `main.py --help` → 把 env 校验移到命令执行前，help 先可用 | 入口 A4、Q8 |
| **P3-15** | monitor 批处理化（D25 598 批次键 / D26 34 manager 实例） | U38 实测：598 个独立 scope=598 键、同一 scope=1 键；同一 scheduler 34 目录并发只建 1 个 manager。**2026-11-11 补**：34 未在 `_on_file` 锁路径复现，但发现 `get_scheduler()` 单例无锁（并发首次获取可造多个 scheduler/manager），已加锁；100 并发 `get_scheduler`→1。598 是“独立 scope 聚合”的当前语义；批量场景应由 monitor debounce/批处理合并，不是改 `ensure_batch_key`。**598 批次键和 34 manager 的最终解法是 monitor 批处理化（W-002 方案 A 的 P0-1：单 manager 注入 + debounce + 一批一次归档），不是改 `ensure_batch_key` 或 `_mgr_lock`。本项定性为 P3 接受，是因为 batch 化是独立架构项目，不是缺陷修复。** | 每个文件事件一个 `auto_run` → 通知不合并；但这是 monitor 批处理化需求，不是 `ensure_batch_key` 缺陷；单例竞态已另修 | 做 monitor 批处理化时一并验证：把同目录短时间多事件合并为一个批次，再断言通知条数/manager 实例数；当前接受 | U38 D25/D26、`08` #11/#D-04 |
| **P3-16** | 真实并发 100 文件批量验证（Docker/真实 DB/真实通知渠道） | **2026-11-11 远程实测（只读）**：`/inbox` 825 个文档/62 目录；`processed_today=0`。**2026-11-13 根因判定**：monitor 纯事件驱动，存量无事件 → 永不处理（产品语义缺口 B，`08 #23`）。**已修（用户授权默认开 + watermark）**：`_catch_up_existing` 按目录分批补扫、祖先折叠、`monitor_state.catchup_watermark` 防重复、`last_processed` 实装；e2e 6 例。**本地 825 文件压测**（真 parse/搬文件/写索引）：62 批、搬移 825、解析失败 0、UNIQUE 0、locked 0、inbox 剩余 0、空目录剩余 0。**2026-11-13 部署实测（v0.182.0，21:56–22:05）**：远程 826 文件/62 目录首次启动补扫；**因根目录 3 个散件被祖先折叠成 1 个超大批次**（826 文件一次 auto_run；已修 `2e031a49`：子目录在前、根散件最后单独一批）。结果（自动运行日志原值）：`scan=809, query_found=796, download_success=0, organize_moved=204, organize_failed=0, mirror_skipped=0, fallback_mirrored=43`；**成功 204 / 失败 0 / 兜底 43 / 解析失败 2（去重 9）**；`/api/pending` 604 条 `chain_exhausted`；inbox 826→606；空目录 62→25（清理 37）；`UNIQUE 0 / locked 0 / StandardManager 0`；`processed_today=1 / success=1 / last_processed` 有值；notification_log 今日 24→34（scan_complete 2、query_complete 2、替代失败聚合 8，均按渠道各一行）。**watermark 实测**：22:34 重启后日志 `启动补扫: 无待处理文件（watermark=…，跳过 605 个旧文件）`，未重复处理。**同批发现并修复**：`classifier.resolve_replaces` 读 `_use_cache`/`_cache`（不存在）→ 替代关系补查全部 AttributeError（已修 `2e031a49`）。**P3-16 结论**：真实批量已跑通、无 UNIQUE/locked/多 manager；"全部归档"未达成的主因是**查询链耗尽（604/809，站点限流/无结果）**，不是 monitor 未处理。 | 远程 `/api/monitor/status`、`/api/files`、`/api/pending`、`notification_log`、`docs/onboarding/08-known-boundaries.md #23` | 远程 Web 可达但监控未拾取已有文件；本地压测已证明批量不产生 UNIQUE/locked | 下一轮：查 604 条 chain_exhausted 的站点限流/适配器根因（批量查询容量）；部署 v0.182.x 验证 62 批分组与替代补查；真实通知渠道单独验收 | 2026-11-13 远程实测、CI 43440110386、`test_monitor_catchup_e2e.py` |

### 4.1 U38 对账补记（2026-11-10）

> 只补状态/证据，不新增 P2 ID；C21 已单列 P1-09。

| 项 | 台账状态 | 证据 |
|---|---|---|
| C20 `ensure_expire_dir` | **规格描述错（已更新文档）**；P2-03 已补零调用 | 用户路径 `_move_expired_file` 通过；`safe_move` 懒建目录；方法 0 调用 |
| C22 无标准号兜底 | **规格描述错（已更新文档）** | `_on_file→auto_run→organize_fallback` 实测通过；`02`/`08` 已改 |
| C23 监控判有效性 | **规格描述错（已更新文档）** | `_on_file→auto_run→query→effect_status` 实测通过；`02`/`08` 已改 |
| C24 `/api/export/standards` 恒失败 | **已修（2026-11-13）** | 远程实测 `{"ok":false,"error":"'StandardManager' object has no attribute 'get_status_stats'"}`；统计应在 `mgr.file_index.get_status_stats()`。测试用 MagicMock 自动造属性掩盖了缺失；已改调用 + 移除 mock 的伪属性（`del mgr.get_status_stats`）锁定回归，9 passed |
| D24 694 UNIQUE | **已测量达标（补记）** | 694 并发 `register_new_standard`：UNIQUE 0、行数 694；台账不新增 P2 |
| D25 598 批次键 | **P3 接受** | 598 独立 scope=598 键；同一 scope=1 键；批量场景归 P3-15 monitor 批处理化 |
| D26 34 manager | **未复现，接受** | 同一 scheduler 34 目录并发=1 个；34 未复现；归 P3-15 时验证 `_mgr_lock` 覆盖 Timer 路径 |

---

## 五、验收覆盖与优先级自检

### 4.2 2026-11-10 扫尾补记（P2-09 + 5 问）

| 项 | 状态 | 证据/说明 |
|---|---|---|
| P2-09 `/api/auto` | **已修** | `docker/api/auto.py` 用 `mgr.cfg.get("storage.inbox_dir", "/inbox")` 传参；`test_api_scheduler_export_auto.py` 9 passed，断言 `auto_run("/inbox")` |
| P2-13 视图权限 | **已修** | 11 个视图补 `meta.permission`（guest/user）；OrganizeView enqueue 控件 `v-if=canEnqueue`；`audit_api_matrix --check` 的 `unguarded_views=0`；`test_audit_api_matrix.py` 断言 0 |
| P2-05 死链/孤儿 | **已修** | 8 条死链改指归档/活文档；4 篇孤儿挂到 `notification-system.md` §五；G-032/链接扫描待加维度 |
| P2-06 BOM | **已修** | `check_g_032_doc_health.py` 去 BOM；`tests/test_no_bom.py` 全量扫描 `pilotstd/docker/scripts` |
| P2-04 文档数字 | **已修** | 13/18/20/index/MAP 更新；19/24 复核已正确；17 已在 P1-07 修；三个路由口径写明 |
| P2-01 死列 | **方案 B 已落地** | `18` 新增 deprecated/只写未读表；不删列；未来 v77 条件 |
| P2-02 死配置 | **已修** | `FACTORY_DEFAULTS` 删除旧的 `update_interval` 键；`test_validity_dead_config.py` 断言 |
| P2-07 门禁 strict | **部分修** | `check_module_doc_mappings.py --strict-block` 接入 CI（gates v2.40）；数字校验另立 |
| P3-16 真实并发 | **远程观察：monitor 未拾取，非批量结果** | 825 docs/62 dirs；processed=0；今日通知 24，无归档 batch；历史 2096；API 无 manager/UNIQUE 计数；本地 get_scheduler/get_manager 100 并发=1 |
| P2-14 远程 validity 配置 | **代码修复待部署** | 镜像内置 `/app/config-defaults/site_capabilities.yaml`；entrypoint 缺失时播种；远程需重建后验证 |
| P2-03 死代码批 1 | **部分完成** | 删 `get_fallback_chain`、`execute_request_interval`；其余 test/public 不盲删 |
| 通知内容 | **分析，无新增代码改动** | 小铃铛按 `event_type+standard+time+title+body` 去重；渠道副本同 body 合并、不同 body 会保留（可能重复展示）；长 body CSS 两行截断；未发现空标题/空 body 的新证据 |
| validity_check_log | **落盘有，使用方无（P2 open）** | `validity_log.record` 写 `result_json/previous_status`；生产/前端无 SELECT，只有测试读；建议后续加只读 API 或删除该表，当前未改 |
| 可信 IP 浏览器 | **已修两处** | `WechatIPUpdater._pw` 初始化并在 `close()` stop；Docker 补 `playwright install chromium` + `PLAYWRIGHT_BROWSERS_PATH=/ms-playwright`，避免 Playwright 回退无浏览器 |
| 公告漏跑 | **已修** | 定时任务按 `_missed_gap_hours()` 扩大 `lookback_days`；新增 `tests/test_announce_lookback.py` 2 passed，默认 7 天、240h gap→≥10 天 |
| 小铃铛偏移 | **已修** | `NotificationBell.vue` 固定锚点/按钮 `2.5rem`，badge 消失不再改变宽度；`NotificationBell.test.ts` 7 passed |

### 5.1 每条 AC 被哪些条目影响

| AC | 阻断/缺口条目 | 当前能否通过 |
|---|---|---|
| AC-1 批量一键 | P0-01（已修）、P2-08（已补覆盖/不拆）、P1-08（人工未验） | **PASS（mock 全链）**；严格端到端待人工 |
| AC-2 监控投放 | P1-05（已修）、P1-09（已修）、P1-08（人工未验） | **PASS（代码/集成）**；人工/部署待验 |
| AC-3 通知对账 | P1-02（已修）、P1-06（渠道真发）、P2-13（前端权限） | PARTIAL |
| AC-4 查询/缓存 | P0-02（已修）、P3-06（v2 样本） | **PASS（缓存/查询链）**；v2 合并链/真实样本待验 |
| AC-5 时效性 | P2-11（4 行） | **PARTIAL**；P1-01/P1-02/P1-07 子场景已修 |
| AC-6 多用户 | P2-13、P3-10（旧 user_id） | PARTIAL |
| AC-7 失败可见/恢复 | P2-10（验证底座） | **PARTIAL**；P1-03/P1-04/P1-05 子场景已修 |

### 5.2 P0/P1 的“修后通过”一览

| ID | 修后通过的 AC |
|---|---|
| P0-01 | AC-1 |
| P0-02 | AC-4 |
| P1-01 | AC-5 子场景（手动检查计数） |
| P1-02 | AC-3、AC-5 子场景（中间报告数字） |
| P1-03 | AC-7 子场景（抓取失败历史可见）；AC-7 整体仍 partial |
| P1-04 | AC-7 子场景（不再有假续跑承诺）；整体仍 partial |
| P1-05 | AC-2（代码/集成；人工/部署待验） |
| P1-06 | AC-3 |
| P1-07 | AC-5 子场景（默认开关与文档一致） |
| P1-08 | AC-1/2/3/5/7 的证据强度 |
| P1-09 | AC-2/AC-7 子场景（Inbox 根空目录清理） |
| P1-10 | U39 依赖兼容子场景（cloakbrowser import / Docker smoke） |

### 5.3 为什么 P0 不是 20 条，也不是 1 条

- 六问题里 W2（monitor 归档）、W3（validity 搬移/回滚）、W4（未读隔离/归档 body）、W6（主表 stale）都已有代码 + 测试证据，失败面收窄为“统计/计数/中间消息”等局部场景 → P1。
- 真正“验收链断掉”的只有两条：批量选择被截断（AC-1）、旧公告结论被当新结论（AC-4）。
- 如果 P0 有 20 条，说明把“P2 质量债/待实测”都算成了阻断；如果 P0 只有 1 条，说明漏掉了“批量少下”或“旧结论”其中一条。

### 5.4 P2-08 决策：补 GUI 覆盖，暂不拆 TaskView

**选择**：补覆盖，不拆分。

**理由**

1. `TaskView` 已经做过低风险拆分：`TaskHistoryList.vue`、`TaskView/types.ts`、`utils/taskPipeline.ts` 都在；剩余 464 有效行主要是五段编排 + 模板/样式，继续拆需要搬 60+ 行并重接 props/emits，属于结构改动。
2. 刚完成 P0-01（下载选择），此时拆编排层会把“选择逻辑 + 状态机 + 模板”同时移动，回归面大于收益；G-010 目前只是 warning，不是阻断。
3. 真正的风险是**未测分支**（失败、历史、恢复），不是行数本身。本次补 3 个用例后，TaskView 行覆盖 **60.34→74.56%**、分支 **45.88→59.74%**、函数 **57.14→71.42%**（5→8 tests），已覆盖此前未测的 catch/finally、历史详情/删除、interrupted 恢复。
4. 拆分触发条件（满足任一即重开）：`TaskView` 再增 >50 有效行；G-010 从 warning 升为 block；或下一次 P0/P1 又落在 `runPipeline` 编排块。

**待做（不阻塞）**：给 GUI 作业设单文件覆盖率下限，避免“补了用例但没人看趋势”。

---

## 六、证据与复现

### 6.1 本次实跑命令

```powershell
# 全量后端（GUI 除外）
.venv\Scripts\python.exe -m pytest tests/ -q -n 8 -k "not gui"
# → 6254 passed, 10 skipped, 399 subtests passed, 333.29s
#   进程 exit 1 来自 PowerShell 对 stderr 的 NativeCommandError，不是 pytest 失败

# 定向验收
.venv\Scripts\python.exe -m pytest tests\integration\test_monitor_archive_e2e.py `
  tests\test_monitor_scheduler.py tests\test_validity_checker.py `
  tests\test_validity_checker_full.py tests\test_validity_queue_v75.py `
  tests\test_notification_unread_isolation.py tests\test_notification_logs_user_isolation.py `
  tests\test_router_v2.py tests\test_router_v2_skip_log.py `
  tests\test_download_task_persistence.py tests\test_pipeline_store.py `
  tests\test_archive_reconcile.py -q
# → 167 passed

# 前端
pnpm.cmd test            # → 45 files / 354 passed；exit 1 来自 stderr

# 门禁（bash 内）
bash scripts/check_all.sh --fast --guards --local   # → EXIT 0
```

### 6.2 关键静态普查

```powershell
python -m vulture pilotstd/ docker/ tests/ scripts/ whitelist.py --min-confidence=100
# → 0 输出（CI 口径干净）

python scripts/audit_api_matrix.py --json %TEMP%\u36_api.json
# → routes=139 calls=111 write_without_admin=0 unmatched=0 method_mismatch=0 unguarded_views=11

python scripts/check_g_032_doc_health.py
# → 4 warning（STATUS ×2、known-issues 22 天、gates 引用 docs/architecture/architecture.md）
```

### 6.3 数据与限制

- 本地 `data/pilotstd.db`：46 表，`_schema_version` 76；`file_index=0`、`notification_log=0`，**不能代表生产**。
- 生产 `192.168.1.18` 按文档不可达；`/api/health` 本地未起服务（8000 拒绝）。所有“生产通过”均标“待实测”。
- `logs/app.log*` 是 pytest 产物（20:11–20:12），不是生产日志；189×Telegram 404 等不能当生产根因。

---

## 七、方法可复用性（下次如何重跑）

1. **定义验收**：先读 `08/11/25/26`，用“主链闭环/结论正确/失败可见/隔离/可恢复/可验证”六条，写 3–7 条“操作 + 一句话判据 + 依赖”。
2. **穷举来源**：按 `U36-source-census.md` 的 44 个来源清单重跑；每个来源写“读到了什么/读到什么程度”，扫一眼的必须单列。
3. **四维交叉**：入口（Web/Win/CLI/monitor/scheduler/API/回调/启动）、表（写/读/失败/无读）、AC 链（出错可见/数据会错）、历史报告（每个问题→台账 ID）；每个格子写“已核实”或“补 ID”。
4. **判优先级**：只用 P0–P3 四条判据；P0/P1 写“修后哪条 AC 过”，P2 写“不修代价”，P3 写“理由+触发”。
5. **回写**：本台账 + `ACCEPTANCE_CASES.md` + `U36-cross-check.md` 同批；下次直接重跑，不要等新清单。

> **方法缺陷（自曝）**：第 2 步的“TODO 扫描”在 2026-11 已基本无产出；真正有效的是表读写矩阵/零调用/文档-代码对照。第 3 步的表维度依赖静态 SQL，动态表名会漏。第 1 步若无 W-001 原文，只能做“重建验收”，不能声称原文覆盖。

---

## 八、结论与置信度

**结论**：PilotStd 的主链（扫描/查询/下载/归档/通知/有效性）在代码与单测层是**可运行且大部分闭环**的；六问题中 W2/W4/W6 基本闭环，W1/W3/W5 仍有局部缺口。真正阻断验收的是 **2 条 P0**：批量下载硬上限、公告回退旧结论。

**置信度：中。** 理由：

- 高置信：代码级事实（10 上限、回退无 TTL、write-only 表、死列、BOM、`/api/auto`、门禁告警期）均逐行/实测；
- 中置信：完整性受四个限制——W-001 原文缺失、生产不可达、GUI/人工未执行、日志是测试产物；
- 低置信：任何“生产上已经/没有发生”的判断；本台账一律标“待实测”，不猜。

**如果只能做一件事**：先修 P0-01（一行选择逻辑 + 一个 20 条测试），因为它让“一键处理”在真实批量下名不副实；再修 P0-02（回退 TTL），因为它让系统给出错误结论。

## 九、2026-12-09 归档管道 v2 部署验收新增（历史漂移，单独立项）

### P2-15 pending_missing_unmarked=232（2026-12-09 部署对账）

- **现象**：pending_lookup 中文件已丢失但未标 
eason='file_missing' 的 232 行；
- **来源**：0.274.0 部署后 /api/monitor/data-reconcile/run；
- **判定**：本批前既有，不属归档管道 v2；不在本批顺手修；
- **触发条件**：下一次 pending 专项修复窗口；修复前需 dry-run 逐行核验，不批量改。
- **状态：已修（0.274.20，2026-12-14 生产）**：`repair_233` 维护 op
  dry-run 报 232/1；apply 后 `applied_rows=233`、drift=0；二次 dry-run 0/0；
  audit_ids=[16054,16055]，备份 `pilotstd_maintenance_repair_233_20261214_180004.bak`。

### P2-16 announcement_matched_without_file=220（2026-12-09 部署对账）

- **现象**：nnouncement_record.matched=1 但 ile_index 无同口径对应 220 行；
- **来源**：同上；
- **判定**：本批前既有，不属归档管道 v2；不在本批顺手修；
- **触发条件**：公告匹配/索引专项；修复前先区分“索引缺失/公告回退/年代分部差异”。

## 十、半套机制盘点（2026-12-09）

> 来源：`docs/ops/2026-12-09-half-mechanism-inventory.md`（30 格：完整 0 / 缺失 28 / 不适用 2；P0=0 / P1=10 / P2=18）。
> 本节只登记**未入 B1（公告链+查询链）的 6 条 P1**；P2 保留在 `docs/technical-debt.md` 对应表，随所属批次处理。
> B1 本身含 1 条 P0（Win 公告 `announce_stream` AttributeError）+ 3 条 P1 + 2 条 P2，已在同批修复，
> 验收证据见 `docs/ops/2026-12-09-half-mechanism-inventory.md` §六，不重复登记。
> 全部证据为本地临时库副本运行，不涉及生产写。

### HM-01 归档链 Web：服务重启后 `pipeline_items` 仍停在 `archiving`

- **现象**：启动清理只把 `pipeline_runs` 和 `fetch_task` 置中断，逐条状态表不收敛；页面长期显示「归档中」，`by_status` 永远有非终态行。
- **证据**：`docker/app.py:91-95` 只更新两张表；`probe_recheck.py §B`：run=`interrupted`，item=`archiving`，非终态 items=1。
- **评级**：P1（仅异常路径，但用户无法判断卡点）。
- **修法**：启动时 `UPDATE pipeline_items SET status='failed', reason_code='interrupted' WHERE status IN ('querying','downloading','normalizing','archiving')`；补阶段超时。
- **批次**：B2（归档链+通知链）。
- **状态**：**已修（B2，2026-12-09，schema 87）**：`docker/app.py` 启动清理补 `pipeline_items` 四瞬态；回归 `tests/test_half_mechanism_b2_archive.py`。

### HM-02 通知链 Web：`delivery_status` 永挂 `pending`

- **现象**：日志行入库即 `delivery_status='pending'`，发送成功/失败后无任何 UPDATE；读取方若用它判断投递结果，会把全部历史当成未投递。
- **证据**：`pilotstd/core/notification/_manager_ops.py:89-135` 只写初值；全库 grep `delivery_status` 无 UPDATE；`probe_recheck.py §D`：`status=failed, delivery_status=pending`。
- **评级**：P1（Q2/Q4 缺；当前无 UI 消费，故不升 P0）。
- **修法**：`send_now` 成功后写 `sent`、异常写 `failed`；`update_log_fields` 增加 `delivery_status` 参数；补测试锁定状态迁移。
- **批次**：B2。
- **状态**：**已修（B2，2026-12-09，schema 87）**：发送出口回写 `sent/failed`，关闭投递写 `skipped`，日志详情页显示原因；回归 `tests/test_half_mechanism_b2_notification.py`。

### HM-03 通知链 core：渠道失败无稳定原因码

- **现象**：渠道异常只落 `error_msg` 原文；日报/页面无法按 network/auth/timeout 聚合；通知队列有 `failed` 终态但日志不跟随。
- **证据**：`_manager_ops.py:60-139` 无 reason 列；`_suppression_queue.py:171-207` 队列三态；`probe_inventory.py §4`。
- **评级**：P1（失败路径「说不清原因」）。
- **修法**：`notification_log` 增 `reason_code`（迁移），复用 `pilotstd/core/task_reason.classify_failure`；构建器/渠道异常出口打标。
- **批次**：B2。
- **状态**：**已修（B2，2026-12-09，schema 87）**：v87 增列；失败/本地托盘失败均落稳定码；日志 API/UI 增加原因字段；回归 `tests/test_half_mechanism_b2_notification.py`。

### HM-04 收藏链 core：下载异常路径永不进入 `abandoned`

- **现象**：`download_to_inbox` 抛异常时走外层 `except`，只 `update_status(failed, retry_increment=True)`，不执行「达 7 次转 abandoned」判定；重试 7 次后行仍 `failed`，不再被 cron 选中，也没有放弃通知。
- **证据**：`pilotstd/services/favorite_chain_processor.py:306-334`（正常失败分支有上限判定）vs `:344-347`（异常分支无）；`probe_recheck.py §E`：7 次异常 → `failed/retry_count=7`。
- **评级**：P1（异常路径，但终态不可达）。
- **修法**：异常分支复用同一「计数→达上限→abandoned→通知」函数；补 7 次异常反例测试。
- **批次**：B3（收藏链+调度链）。
- **状态**：**已修（B3，2026-12-09，schema 88）**：`_record_download_failure` 统一正常/异常出口，写 `reason_code` 并达上限转 abandoned；回归 `tests/test_half_mechanism_b3_favorite.py`。

### HM-05 调度链 Web：APScheduler 重叠/错过不落执行历史

- **现象**：长任务超过周期时，APScheduler 默认 `max_instances=1` 直接跳过后续触发，只打 warning；`task_execution_history` 没有 `skipped` 行，历史出现「空窗」但无法区分「跳过/未调度/进程挂」。
- **证据**：`docker/scheduler.py:69-81` 未设 `max_instances/misfire_grace_time`，`:315` 只监听 `EVENT_JOB_ERROR`；`probe_recheck.py §A`：3 次执行/3 行历史/8 次 skip 事件 0 行。
- **评级**：P1。
- **修法**：监听 `EVENT_JOB_MAX_INSTANCES`/`EVENT_JOB_MISSED`，写入 `skipped + reason_code=overlap|missed`（复用 `record_task_result`/`write_execution_record`）。
- **批次**：B3。
- **状态**：**已修（B3，2026-12-09）**：`_scheduler_skip_listener` 落 `skipped/overlap|missed`；前端三语补两键；回归 `tests/test_half_mechanism_b3_scheduler.py`。

### HM-06 调度链 Win：`task_queue` 无原因码、清理无审计

- **现象**：Win 任务中心只显示 `error_log` 文案；`clear_finished` 硬删失败/取消行且无审计；超时只写中文文案。
- **证据**：`pilotstd/task/queue.py:186-205`、`:142-159`；`probe_inventory.py §5` 超时行 `任务超时 (1s)`；`pilotstd/ui/pages/task_page.py:203-208`。
- **评级**：P1（失败原因不可机器聚合）。
- **修法**：`task_queue` 增 `reason_code`/`trigger`（迁移），超时/异常/取消分别打标；清理写审计。
- **批次**：B3。
- **状态**：**已修（B3，2026-12-09，schema 88）**：`task_queue.reason_code`（timeout/network/unimplemented）+ `TASK_QUEUE_CLEAR` 审计 + `TASK_HISTORY_CLEANUP` 审计；回归 `tests/test_half_mechanism_b3_scheduler.py`。
### P2-17（G 项）库根 1,366 个文件待归位（2026-12-10）

- **现象**：	op_level_files=1,366（直接位于 /standards 根的文件），违反“库根=0”巡检指标；
- **来源**：0.274.8 回填后 dry-run / 每日五数；
- **范围**：仅顶层文件；不含子目录；待按解析标准号/跳过规则归位，判不了的留原地；
- **修法**：`root_relocation` 维护 op（schema 90 意图表）；dry-run 五类互斥
  `relocatable+skipped_by_rule+undecidable+conflict+dup_at_target=1,366`；
  生产预检 **463/13/887/3/0**，apply 移 463、根 903；3 条 conflict 另立 P2-19。
- **批次**：D（PR5 + parse_misclass 修正）。
- **状态**：**已修（463/903，2026-12-11）**。plan_hash `92f8bc70d3106a8d72c960cf598c1e1165bf38ae856daa34a4ec5547b607a406`；
  备份 `pilotstd_maintenance_root_relocation_20261211_220022.bak`；审计 id `14413`；
  apply `applied_rows=463`、意图 `done=463 / failed=0`。rollback 样本 1 条已重新 apply（`rolled_back=1`）。
  库内计数口径：**2,519**（跳过 `_quarantine`/`.recycle`）；裸递归 2,522，多出 3 个隔离旧版。
  0.274.11 增 `root_relocation_rollback`（单条/整批/dry-run，审计+幂等）。
- **0.274.21 续（2026-12-14）**：900 条归位规则与并账代码已就绪（`root_file_rules`：工程资料 813 /
  工程资料/图纸 41 / 标准图集 3 / 征求意见稿 11 / 吊车性能 3 / 参考资料 28 / 0 字节 retire 1；
  `path_rules` 合法目录 + `root_dirs_init` 建目录 op）。生产索引拆分已核实：
  `file_index` 27（26 PDF+1 DOC）与 `doc_index` 873；apply 必须同时更新对应索引。
  **生产已执行（2026-12-14 21:31-21:33 +08）**：`root_dirs_init` dry-run 缺 3 目录 → apply 3
  （audit `16167`）；`root_relocation` dry-run plan_hash
  `074fedc6da63a38d0b3276678f8edee0020af79b7c0107eb66bee8ee32a5ee04` 计数
  `relocatable=900 / skipped=0 / undecidable=0 / conflict=0 / dup=0` → apply
  `applied_rows=900`（audit `16171`，备份
  `pilotstd_maintenance_root_relocation_20261214_213215.bak`）。
  复核：库根直接文件 0；`file_index`/`doc_index` 活跃根行均 0；0 字节文件位于
  `_quarantine/retention/20261214/`，其 `doc_index` 行 `status=missing`；
  reconcile `drift_total=0`（file_index 1127、doc_index 1391、disk 2518）。**已修。**

### P2-18（G 项）工程图号被解析器误判为标准号（2026-12-11）

- **现象**：`45000CV-DP01-0002` 这类工程图号被 `StandardParser` 解析成 `DP0/DW0` 假标准号，
  `get_folder_name` 得到“DP0 未知行业(DP0)”等不存在目录；本批根目录中有 **40 条**。
- **范围**：仅登记，不修解析器；`root_relocation` 已按 `parse_misclass` 留原地、单列清单。
- **修法**：解析器在标准号解析前排除 `^\d{5}[A-Z]{2}-[A-Z]{2}\d{2}-\d{4}` 图号模式（0.274.13）。
- **批次**：C（0.274.13）。
- **状态**：**已修（0.274.13，2026-12-11）**；`StandardParser.parse()` 首行拦截；
  测试 40 条图号全部 `None`，正常标准仍解析。

### P2-19（G 项）库根 3 条同名冲突“正本替换”（2026-12-11）

- **现象**：`root_relocation` dry-run 的 3 条 conflict（目标已有同名文件，内容不同），
  按归位规则不覆盖、留原处；不属归位 apply。
- **文件/判定**：
  1. `GB 50517-2010 石油化工金属管道工程施工质量验收规范.pdf`：根上 125 页，
     库内 64 页（残本）；以根上 125 页版替换库内版。
  2. `AQ 6111-2023 个体防护装备安全管理规范.pdf`：均 37 页，根上更清晰；
     保留根上版，旧版移隔离区。
  3. `GBT 29463-2023 管壳式热交换器用垫片.pdf`：均 40 页，根上更清晰；
     保留根上版，旧版移隔离区。
- **修法**：`root_consistency` op（schema 91 `root_consistency_intents`）replace 模式：
  旧版进 `_quarantine/root_consistency/`，根上新版替换目标，两本账保持目标路径；逐条可回滚。
- **状态**：**代码已实现（0.274.13），生产待执行**；副本库 HTTP replace 已验，生产需部署后窗口。

### P2-20（G 项）`T 未知行业(T)` 目录名不准确（2026-12-11）

- **现象**：库内 `T 未知行业(T)` 目录承载团体标准，但名称仍为“未知行业”。
- **修法**：改名为 `T 团体标准`；`get_folder_name("T")` 映射同步，`root_consistency` rename op
  目录改名 + file_index/doc_index/standards 路径同步；逐条可回滚。
- **状态**：**代码已实现（0.274.13），生产待执行**；副本库 HTTP rename 已验，生产需部署后窗口。

### P2-21（G 项）库根 32 个“同号不同名”兄弟文件（2026-12-11）

- **现象**：库根有 32 个同标准号但不同名称的文件，属正文+培训材料，不是同一份文件；
  按标准号判重会误判。
- **修法**：按内容哈希（sha256）判重，不按标准号；本轮只固化口径，不做重复组处置。
- **状态**：**已修（文档口径，0.274.13）**；08/技术债已写明，不改代码。

### P2-22（G 项）replace 不清根行、standards 未同步（2026-12-12）

- **现象**：P2-19 replace 后 3 条根 `file_index` 行仍指向已移走路径（缺件 3）；
  `standards` 227/465 指向根旧路径，1100/1034 仍指旧内容，840 仍是旧 hash。
- **首次出现**：2026-12-12 06:12 首次生产 replace；副本反例缺“根行+目标行并存”。
- **修法**：0.274.14 replace 删根行、目标行更新新 hash；旧 standards 退役（NULL+pending），
  新 hash 行指向目标；新增 `root_consistency_repair` 一次性修 3+5 行（幂等）。
- **状态**：**代码已实现（0.274.14），生产 repair 待部署后执行**。

## 盘点层二 V2 台账（2026-12-12，35 行 × 4 列）

| 编号 | 级别 | 缺口 | 状态 |
|---|---|---|---|
| V2-01 | **P1** | 公告创建三次独立写（record→parse_status→cache），无事务；失败可半写；`fetch_task` 无调用者 | 已实现（0.274.15，PR #200，待合并） |
| V2-02 | P2 | 公告创建无撤销/回滚路径 | 未修 |
| V2-03 | P2 | 公告重解析无 audit_logs | 未修 |
| V2-04 | P2 | 公告 stale 清理无审计/回滚 | 未修 |
| V2-05 | P2 | **部分成立**：审计已补（`docker/api/cache.py:91-103` CACHE_CLEANUP）；跨表对账对缓存清理不适用 | 部分已修 |
| V2-06 | P2 | **判据错误，无缺口**：download_attempts 只在终态写，创建只写 task_queue 是设计 | 关闭（判据错） |
| V2-07 | P2 | 下载 saved_path 写前不校验存在性/哈希 | 未修 |
| V2-08 | P2 | 下载失败/取消无补偿写回 | 未修 |
| V2-09 | P2 | clear_finished 删 task_queue 后 download_attempts 留孤儿 | 未修 |
| V2-10 | **P1** | 核心 archive_standards 不写 audit_logs；**已修（B2）**：`_organize.py:265-280` 的 `context is None` 分支写 `ARCHIVE_MOVE` | 已修（B2） |
| V2-11 | **P1（核对确认）** | 归档去重 `dedup_standard` 直接 `os.remove` 旧路径 + `file_index.remove`，无隔离/审计；是去重删除，不是补登后删旧 | 已实现（0.274.15，PR #200，待合并）：隔离+审计 |
| V2-12 | P2 | 收藏创建/更新/删除无通用回滚；删除硬删仅审计 | 未修 |
| V2-13 | P2 | 任务创建无审计，更新/删除无回滚 | 未修 |
| V2-14 | **P1** | cleanup_missing_registrations 30 天硬删无审计、无回滚 | 已实现（0.274.15，PR #200，待合并）：审计 |
| V2-15 | P2 | ConfigManager.save(audit=False) 默认不审计；API 调 cfg.save() 未传 audit | 已实现（0.274.15，PR #200，待合并）：仅站点配置 audit=True |
| V2-16 | P2 | 配置迁移仅 meta.config_version，无独立审计/回滚 | 未修 |
| V2-17 | P2 | **部分成立**：会话在内存；登录失败记录落 `login_attempts`（`docker/users.py:287-307`），7 天清理；缺回滚与清理审计 | 部分已修 |
| V2-18 | P2 | 通知日志清理无审计/回滚 | 已实现（0.274.15，PR #200，待合并）：审计 |

---

## 十一、盘点 v3 真缺口归并（2026-12-13，0.274.16）

盘点全集 63 = 表类 49 + 文件/外部 14；真缺口 7 条归并为 3 个台账号。
21 条不适用、33 条低价值只在盘点文档留结论，不进本台账。

### P2-24（G 项）备份无生产恢复入口（优先级第一，2026-12-13）

- **来源**：V3-F09（批 1 文件足迹）。
- **现象**：`backup_drill._restore_backup`（`pilotstd/manager/backup_drill.py:119`）只把备份恢复到临时路径，
  仅用于演练；生产没有恢复入口。
- **风险**：备份可建不可用；库损坏时恢复路径只能手工拷贝，属不可逆恢复缺口。
- **修法（0.274.16）**：提供生产恢复入口（预检 → 备份当前库 → 恢复 → 完整性校验 → 审计），
  恢复前强制备份，失败回滚当前库。
- **状态**：**已修（0.274.21 生产演练通过）**：`backup_restore` 预检/安全备份/临时恢复校验/在线备份写回/审计/失败回滚 + API dry-run/apply；演练抽样排除可空 `standards.code/name`，新增回归 `test_empty_standards_code_or_name_is_not_corruption`。生产 2026-12-14 21:35 手动演练 `ok=true`、`reason=ok`、`integrity_check=ok`、table_count 56；file_index 5/0、notification_log 5/0；audit `16189`。恢复 apply 未在生产执行（破坏性），由测试/API 用例覆盖。
- **0.274.22 实跑补证**：生产只读副本（当前库）→ 恢复 12-14 03:00 备份 → 安全备份 rollback：
  root 0→900→0、attachment_url 401→0→401、schema 91 一致；强制 audit 失败场景也自动回滚，
  留下 `BACKUP_RESTORE_FAILED`/`BACKUP_RESTORE_ROLLBACK` 审计。实跑发现 `PRAGMA user_version`
  生产恒为 0，schema 实际在 `_schema_version`；已改为比较 `schema_version`（`probe_metadata`
  增加该字段，preflight/verify/drill 共用），并新增不匹配拒绝测试。证据见
  `docs/records/2026-12-15-p2-24-restore-copy-evidence.md`；生产 restore apply 仍未执行。

### P2-25（G 项）retention 机制缺失（2026-12-13）

- **来源**：V3-T0901 `batch_state`、V3-T1001 `query_metrics`、V3-F02 `_quarantine`、
  V3-F04 公告附件、V3-F06 公告 stale 清理无回滚。
- **现象**：五处都只有写入/追加，没有统一保留期策略；`query_metrics`/`batch_state` 按请求增长，
  隔离区与公告附件只进不出，stale 清理直接 DELETE 无回滚。
- **修法（0.274.16）**：新增 retention 配置 + 一个统一清理任务，覆盖隔离区、公告附件、
  指标、批次状态；清理必须走 `retire`（移隔离 + 审计），不许直接 `DELETE`。
- **状态**：**已修（0.274.21 代码；2026-12-15 21:28 生产调度实跑通过）**：`retention_cleanup`
  任务 id 201198 success，`notification_cleanup` id 201200 success。删除 4 个隔离区文件
  （audit 16686/16688/16689/16690，含 0 字节 `NB 47065.1-2018…`）、121 行 query_metrics
  （audit 16691，导出 JSON）、257 行 notification_log（audit 16692）；batch_state 0（268 不变）、
  audit/pipeline/validity 0、公告附件未触发。合计 4 文件 + 378 行。生产只读副本二次执行
  `would_delete=0/deleted=0/audit_delta=0`（幂等）。证据见
  `docs/records/2026-12-15-p2-25-retention-scheduler-evidence.md`。0.274.22 增隔离区只读文件
  清写位兜底与回归。

### P2-26（G 项）附件落盘失败不可见（2026-12-13）

- **来源**：V3-F05（批 1 文件足迹）。
- **现象**：`_raw_archive` 附件落盘失败只 `warning`，不进 `fetch_failures`；证据链断裂不可统计。
- **修法（0.274.16）**：失败写入 `fetch_failures`，`reason=attachment_archive_failed`；
  与公告抓取失败同口径可查、可计数。
- **状态**：**待修（0.274.16）**。

### P2-27（G 项）hash_trust 用固定样本冒充全量（2026-12-13）

- **来源**：0.274.15 生产 dry-run（`checked=200, mismatches=1`，预期 3 条）。
- **现象**：`DEFAULT_SAMPLE=200` 只取 `file_index` 前 200 条 active；目标
  `3064/3468/3775` 排名为 73/346/568，3468/3775 在窗口外，导致只报 1 条；
  输出只有 `checked`，没有 `sampled`，看起来像全量结论。
- **半套性质**：**用抽样代替全量、输出像全量结论**——工具没有声明样本边界，使用方按全量采信。
- **修法（0.274.16）**：默认全量按 id 分页/分批扫描；保留 `limit` 仅供测试；
  `counts` 同时输出 `checked`（active 总数）/ `mismatches` / `sampled`（实际检查数），缺一不可。
- **验证**：5 行中后 3 条目标放在 `limit=2` 窗口外，默认全量仍报全 3；既有 3 条报告/重算测试保留。
- **状态**：**已修（0.274.16，待发布）**。

### P2-30（G 项）后台附件解析 INSERT 缺 NOT NULL 列（2026-12-13）

- **来源**：PR5 修 `_parse_attachment_bg` 删除留痕时发现。
- **现象**：`INSERT INTO announcement_record` 未带 `source_site` / `pid`（schema v70 为 NOT NULL）；
  真实库会在 DELETE 后 `NOT NULL constraint failed: announcement_record.source_site` 失败，
  旧记录已删、新记录未写入。PR5 只修“删前导出/审计”，未扩大范围修 INSERT。
- **影响面实测（2026-12-13 生产只读）**：
  - `announcements` 952 行；`attachment_url` 非空 **0** 行 → 当前可触发后台解析 **0** 个；
  - 附件文件 612 个（总文件 1503）；P2-29 回填后这 612 个附件才具备触发条件；
  - `announcements.parse_status`：completed 945 / pending 7；
  - `announcement_record` 236199 行，全部 `source_type=网页解析`，无附件解析成功行；
  - `fetch_failures` 0 行。
- **失败是否留痕**：下载失败/解析无标准只写 `logger.error/warning`，不更新 `parse_status`、
  不写 `fetch_failures`；后台任务异常也不改状态 → **当前属静默，pending 7 不能区分“从未执行”与“失败”**。
- **修法（0.274.17，已落地）**：
  1. `INSERT INTO announcement_record` 补齐 NOT NULL 列 `source_site` / `pid` /
     `fetched_at`（`fetched_at` 同样无默认值，只补前两列仍会失败）；值取公告自身的
     `source_site`/`pid`，`fetched_at=updated_at=本次解析时间`。
  2. 失败可见性：下载失败 → `attachment_download_failed`；解析 0 条 →
     `attachment_parse_empty`；解析异常/写库异常 → `attachment_parse_failed`；
     删除前导出/审计失败 → `attachment_export_failed`。均写 `fetch_failures`
     （`task_type=attachment_parse`，含公告号/PID/脱敏 URL 与异常）+ 置
     `announcements.parse_status='failed'`；`fetch_failures`/状态更新各自兜底，
     任一失败只降级为 ERROR 日志，不静默。
  3. `/api/announcements/{announce_no}/parse-status` 在无记录且 `parse_status='failed'`
     时返回 `failed`，不再让轮询端把失败永久报成 pending。
  4. `announcements` 回写由 `INSERT OR REPLACE` 改为
     `ON CONFLICT(source_site,pid) DO UPDATE`：REPLACE 会换掉 `announcements.id`，
     导致刚写入的 `announcement_record.announcement_id` 指向旧 id，`/parse-status`
     与 `/parse` 的“已解析”判定恒为 0 → 成功路径也会显示 pending。
  5. `resolve_site_failures` 不再核销 `attachment_` 前缀的失败码，避免站点抓取成功
     把附件解析失败从默认 `unresolved_only=True` 读侧抹掉。
- **验证**：`tests/test_background_parse_p230_027417.py`（10 例，真实迁移链 schema：
  成功 INSERT / 下载两类空值 / 解析空 / 解析异常 / 下载异常 / 导出失败 / 失败不被核销 /
  失败后重试无重复且 completed）；连带更新
  `tests/test_gap_modules_backend.py` 与 `tests/test_announce_reparse_audit_027417.py`
  （后者夹具改回真实 schema，不再降级为可空列）。
- **状态**：**已修（0.274.17，未发布；未在生产触发验证——当前可触发 0 个）**。

### P2-31（观察项，不排期）`announcement_record` 全部来自网页解析（2026-12-13）

- **来源**：P2-30 影响面只读盘点。
- **现象**：`announcement_record` 236199 行，`source_type` 全部为 `网页解析`；
  相对 `announcements` 952 行，单公告平均记录数偏高，且增长/重复（历史 stale 行、
  多源同号）尚未单独量化。
- **口径**：**只登记观察，不排期、不修复、不改变现有清理策略**；增长/重复值得
  另开一项评估（按公告/源站的行数分布、重复键来源、retention 与对账影响）。
- **状态**：**观察（不排期）**。**2026-12-14 复核**：`announcement_record` 236199 行，`source_type` 仅 `网页解析` 1 种（SQL 实测）。


### P2-32（G 项）docs 漂移守卫把反引号含点号一律当配置键（2026-12-14）

- **来源**：0.274.17 main test-backend 红（`core.md` 的 `write_audit` 被判 unknown_config）。
- **现象**：`check_docs_drift.py` 只要反引号 token 含点号就按配置键查表，函数名/模块属性也被误判；0.274.18 只改文档解锁，未修守卫。
- **修法（后续）**：按“配置表上下文 + 已知配置前缀”判键，不再按含点号一刀切；补回归用例覆盖函数名/属性名。
- **状态**：**已修（0.274.21）**：G-052 仅对已知配置键/配置前缀或配置语境（行内/配置表头）报 `unknown_config`；新增 3 例回归；`gates.md` v2.80 + `README.md` 同批。

### P2-33 发版后 docs-only 合并触发同版本镜像重建（2026-12-15）

- **现象**：0.274.21 发版后合并证据 PR #216，`version` job 判 `bumped=false`，但 `docker`/`exe`
  仍因 `needs.version.result == 'success'` 执行；同一 `v0.274.21` 镜像 tag 被新 commit 重推
  （digest `1fb0760c…` → `4cc037cb…`），tag 与镜像不再稳定对应。
- **修法**：`docker`/`exe` 的 `if` 增加 `needs.version.outputs.bumped == 'true'`；docs/证据合并时
  两个构建 job skipped，tag 创建步骤原本已有同一条件。
- **状态**：**已修（0.274.22）**：`tests/test_ci_workflow_contract.py` 新增
  `test_release_build_jobs_only_run_on_version_bump` 与 `test_version_job_exports_bumped_output`；
  `gates.md` v2.82 + `README.md` + `ci-lessons.md` 同批。0.274.22 已发布/部署；
  以 2026-12-15 这份 docs-only 证据 PR 作为首次实测对象（合并后核对 docker/exe skipped 与
  digest `sha256:5355a9fa…` 不变）。

### P2-34 六项巡检守护指标缺失（2026-12-15）

- **需求**：隔离区增长 / 附件一致性 / 目录环比 / 备份年龄 / 缓存过期 / 外部终态进入巡检报表，
  能出数即可；不改 drift/severity/告警口径。
- **修法**：新增 `pilotstd/monitor/guard_checks.py`（六项只读数值，单项失败转 unavailable），
  `run_reconcile` 报告 schema 2 增 `guard_checks[]`，API 响应模型透出；`data_reconcile` 的
  `load_config` 传入 `announcement.raw_dir`，附件检查优先使用配置目录。
- **状态**：**已部署取数（0.274.22）**：`tests/test_guard_checks_027422.py` 10 例、
  `test_monitor_data_reconcile.py` API 字段断言；`docs/architecture/modules/monitor.md` /
  `core.md` 已更新。生产 `monitor.data_reconcile.enabled=false`（用户配置），部署后已用
  `GET /api/monitor/data-reconcile/preview` 取到六项数值（见 0.274.22 发版台账与
  `docs/records/2026-12-15-027422-release-evidence.md`）；未改生产配置。

### 0.274.17 / 0.274.18 发版台账（2026-12-14）

- **v0.274.17：无效构建**。main `1e3f1a9f` 的 test-backend 因 core.md docs 漂移失败；tag 保留，**禁止部署**。
- **v0.274.18：无效构建**。main `510898a8` 的 repo-compliance 因 merge commit 带 `fix/` 分支名触发 G-013（版本文件不属纯文档豁免）而红；tag 保留，**禁止部署**。
- **有效版本：v0.274.19（待发）**。G-013 改为先看 diff 纯文档/版本文件再判消息；GUI 拆 3 job + 120s 单用例超时。
- 发版门槛：main 最新 run conclusion=success + Release 页可见 + 镜像已推；三者齐才可报“已发布”。

### 0.274.21 发版台账（2026-12-14）

- **代码范围**：P2-24 备份恢复/演练修复、P1-11 validate_paths 审计、P2-25 retention 扩展、
  P2-32 docs 守卫、P2-17 根 900 归位、P2-08 TaskView/覆盖率、P2-03 复核、P2-12 轮换证据、
  `root_dirs_init` / `attachment_url_backfill` op。
- **测试证据**：P2-24 8 例 + 演练 54 passed；P1-11 16 passed；retention 相关 29 passed；
  P2-17 相关 100 passed；前端 1478 passed、TaskView 12 例、G-054 通过、build 通过；
  各提交 pre-commit 门禁通过。
- **发版状态**：**已发布（2026-12-14）**。main run `49289727864` conclusion=success
  （commit `60c1f58e`）；tag `v0.274.21` → `60c1f58e`；Release
  `https://github.com/leanmore/PilotStd/releases/tag/v0.274.21` 含资产
  `PilotStd-v0.274.21-win64.zip`（217,204,221 字节）；镜像
  `ghcr.io/leanmore/pilotstd:v0.274.21` digest
  `sha256:1fb0760cf4edb86ef79c9aa3fb1bedf4c0849cacee2ea9bd1cd7f37fea0186e4`。
  首次 main run `49284746443` 因 4 个 full-tier 旧测试期望失败（test-backend），
  PR #215 仅改测试后同一 0.274.21 重跑成功，未新增版本号。
- **部署状态**：**已由用户部署（2026-12-14 21:31 +08）**。健康检查
  `version=60c1f58e...`（0.274.21）、schema 91；执行岗未部署/未重启容器。
- **部署后数据动作（2026-12-14 21:31-21:36 +08）**：
  - `root_dirs_init` apply 3（audit `16167`）；
  - `root_relocation` dry-run 900 → apply 900（audit `16171`，备份
    `pilotstd_maintenance_root_relocation_20261214_213215.bak`）；库根 0，活跃根索引 0，
    0 字节文件已隔离且 `doc_index` 标 missing；reconcile `drift=0`（file_index 1127 / doc_index 1391 / disk 2518）；
  - `attachment_url_backfill` dry-run `total=411 matched=401 unmatched=10 ambiguous=0` → apply
    401（audit `16185`，备份 `pilotstd_maintenance_attachment_url_backfill_20261214_213508.bak`，
    导出 `attachment_url_20261214_133510.json`）；`announcements.attachment_url` 已填 401。
    **612 复核**：1503 文件 = 891 HTML + 612 非 HTML；612 = 411 支持后缀 + 201 `.bin`。
    精确匹配分布 **401 matched / 211 unmatched / 0 ambiguous**（201 `.bin` 全部 unmatched；
    历史命名 `_总第M号` vs DB `(总第M号)`；归一化会产生 175 ambiguous，因此不猜）；
  - 备份演练 `ok=true`、`integrity_check=ok`、audit `16189`；
  - 最终 `/api/health` `60c1f58e...`/schema 91，`drift_total=0`。
- **证据记录**：`docs/records/2026-12-14-027421-release-evidence.md` §6；执行顺序见
  `docs/ops/2026-12-14-027421-deploy-and-data-actions.md`。

### 0.274.22 发版台账（2026-12-15）

- **代码范围**：P2-33 发版后 docs-only 合并不再重建镜像（`docker`/`exe` 增
  `bumped == 'true'` 条件）；P2-24 恢复入口改按 `_schema_version` 校验并补副本库
  apply+rollback 实跑证据；P2-25 隔离区只读文件删除兜底 + 生产调度实跑证据；
  P2-34 周巡检报告 schema 2 增六项守护指标；六维盘点计划（仅文档，待用户审阅）。
- **测试证据**：备份恢复/演练/鉴权 57 passed；监控/备份/reconcile 相关 274 passed；
  `test_guard_checks_027422.py` 10 例；CI 契约 36 例；各提交 pre-commit 门禁通过。
- **发版状态**：**已发布（2026-12-15）**：main run `49554092100` success（commit
  `d3db3e8f`）；tag `v0.274.22`；Release 资产 `PilotStd-v0.274.22-win64.zip`
  （217,222,279 字节）；镜像 digest
  `sha256:5355a9fa8d6921701c26a6a40a72bffe21d0ebbce365e1a6523071fb62a63580`。
- **部署状态**：**已由用户部署并独立核实（2026-12-15）**：`/api/health`
  `version=d3db3e8f`、schema 91、`drift_total=0`；本次证据见
  `docs/records/2026-12-15-027422-release-evidence.md`。docs-only 合并的
  `docker`/`exe` skipped 与镜像 digest 稳定性由随后 docs-only 证据 PR 首次实测。
- **部署后 6 项守护数值**：隔离区 0；目录 2677 文件/242 目录/47 顶层（7 天新增 34）；
  外部终态 0；附件 1503（612 附件+891 HTML，引用 401，缺失 0，孤儿 211）；
  备份年龄 24.86h（用户核实）/24.89h（执行岗复核）；缓存 1182 条，1057 stale/过期。
  三个 warning 的处置见发版证据记录：备份为每周一 03:00 调度、无漏跑（下一版按调度
  周期修 backup_age 判定，不直接改阈值）；缓存 1057 为版本批量 stale（正常）；附件 211
  为 201 `.bin` + 10 未匹配（预期，不处理）。
- **P2-25 生产调度（已完成，见上）**：task 201198/201200 success；4 文件 + 121
  query_metrics + 257 notification_log；副本二次执行幂等。**P2-24 副本实跑已完成**，
  生产 restore apply 未执行。
- **六维盘点计划**：`docs/plans/2026-12-15-next-audit-plan.md`（用户已批准，按
  安全+并发先做、每维停审的调整执行）。

### 0.275.x 发版台账（2026-12-16）

- **代码范围**：A 设置归属（`scope`/`consumer`、Web 隐藏客户端项、死项清理、`use_announcement_match`
  进 Web、服务端本地公告缓存优先）；B 聚合搜索并入本地公告缓存+公告字段+收藏/下载动作；
  C WPS 废止日期/名称清理与写库层；D1 `announcement_reparse` 受控 op；D2 删除 `.jwt_secret`
  落盘复用。后续 0.275.2 修复 API 批量查询路径未接本地缓存、聚合公告字段被外部结果覆盖。
- **测试证据**：后端受影响 327 项 + 修复用例通过；Web `vitest` 1482 项；CI main 全绿；
  G-010/G-012/G-047/G-050/G-031/G-013 等本地门禁通过。副本库真实 HTTP 验收与 D1 dry-run 见
  `docs/records/2026-12-16-027502-release-evidence.md`。
- **发版状态**：0.275.0 因 main `test-backend` 失败**未发布**；0.275.1 发布（main run
  `49586289555` success，资产 `PilotStd-v0.275.1-win64.zip`）；0.275.2 为当前发布
  （main run `49599546041` attempt 2 success，tag `v0.275.2`，资产
  `PilotStd-v0.275.2-win64.zip`，镜像 `sha256:65a14942…`）。0.275.0 的 VERSION 已进 main
  但无 tag/Release。
- **docs-only 验证**：PR #218 main run `49566244082` success，`docker`/`exe` skipped，
  `v0.274.22` digest `sha256:5355a9fa…` 未变；PR #222 main run `49610140591` success，
  `docker`/`exe` skipped，`v0.275.2` digest `sha256:65a14942…` 未变。
- **部署状态**：**用户已部署 0.275.2**；生产 `/api/health`（2026-12-16 06:27）`version=201345ba…`、
  schema 91。生产设置 schema 27 项、无 announcement key/client；聚合本地公告字段正确；
  `query.use_announcement_match` 当前为 false（未代用户开启）。
- **副本库验收**：本地 0.275.2 副本 HTTP 设置/查询/聚合/收藏路径通过；外部不可达时聚合保留
  `公告缓存` 结果；D1 副本 dry-run 计划 183 条公告行/2410 行/哈希 `41e4a662…`/耗时 0.86s。
  另在副本上对 `2026年第49号` 执行单公告 apply（8 行 expiry 写 2026-11-30、名称清理、导出 1 个、
  两条 reparse 审计）并用原备份回滚验证恢复脏数据。
- **生产 D1**：dry-run 183 公告行/2410 行 → apply（applied_rows 47199，备份
  `pilotstd_maintenance_announcement_reparse_20261216_062756.bak`，reparse 审计 183/导出 186）→
  计划视图余 144 公告行/1147 行；按当前 parser 逐行检查余 0 行可再改（属 C2 范围外的历史
  表头/页脚噪声，候选 SQL 收窄未在本版追加）。`2026年第49号` 8 行 expiry 全为 2026-11-30、
  名称全清理；reconcile `drift_total=0`、`severity=ok`。
- **六维盘点计划**：`docs/plans/2026-12-15-next-audit-plan.md`；安全+并发同批第一页已完成，见下节；其余维度尚未开始。

### 安全与并发盘点（2026-12-16，第一维，待用户审阅）

- **范围**：当前 main `59d738f9`（0.275.2）；安全 API 矩阵 + 静态门禁 + 422 项相关测试；
  并发 20 线程探针（维护 op、任务飞锁、恢复、reconcile、备份创建、file_index/doc_index）。
  本地/临时数据，无生产写入。详见 `docs/audits/2026-12-16-security-concurrency.md`。
- **结论**：安全阻断 0、新增需修 0；并发阻断 0、新增需修 **1（C-01）**、观察 1（O-01）。
  用户 2026-12-16 审阅认可；C-01/V4-05 纳入 0.275.3，O-01 补证后维持观察。
- **C-01（需修）**：`POST /api/backup/create` 使用秒级文件名；20 并发同秒返回 20 个成功响应但
  只生成 1 个目标路径。底层 `Database.backup` 同路径 20/20、`integrity ok`，无损坏；问题为
  请求/文件/审计计数不可一一对应。最小修法：毫秒/随机后缀或同秒冲突追加 `-N`；用户已决定
  纳入 0.275.3。
- **O-01（观察，已补证）**：82 条未登记状态路由逐条见
  `docs/audits/evidence/2026-12-16-security-concurrency/o01-unregistered-routes.csv`：
  64 admin + 12 用户写白名单 + 1 会话/user_id 依赖 + 2 带 APIRouter 前缀的 admin（G-043 解析漏前缀）
  + 3 设计内公开（注册默认关闭且限流审计、logout 仅清会话、callback 验签）；相关 84 项测试通过。
  无缺少角色/会话鉴权的证据，维持观察；门槛清单/前缀识别噪声留待后续门禁治理。另：存量 V4-05
  （并发 apply 409 无审计/任务历史）用户决定与 C-01 同版 0.275.3 修复，不重复立项。

### 崩溃恢复盘点（2026-12-16，第二维，已审阅）

- **范围**：当前 main `01213e2d`（0.275.3）；启动回收、迁移/锁、归档对账、归位意图、调度锁、
  维护 op、备份恢复、retention、任务历史/续跑、file_index 失效清理；234 项相关测试通过，
  另 4 个真实子进程 `os._exit(9)` 注入探针。
  本地/副本库注入，未写生产。详见 `docs/audits/2026-12-16-crash-recovery.md`。
- **修复状态（0.275.5）**：CR-01、V4-01/03、V4-02 均已修；main run `49799666943` success、
  tag `v0.275.5`、Release `PilotStd-v0.275.5-win64.zip`、镜像 `sha256:6de51a28…`；
  生产仍为 `01213e2d`（0.275.3，用户已核实）。
- **新增需修（CR-01）**：`root_relocation` 进程在“文件已移动、状态未更新”处中断后，意图停在
  `pending`；`file_index`/`standards` 仍指向旧源，启动 `reconcile_archive` 只写 orphan 审计，
  `_recover` 只处理 moved/ledger_updated，pending 永远不恢复。真实子进程 `os._exit(9)` 探针已复现。
  最小修法：恢复纳入 pending（按源/目标位置决定回退或标失败）并在启动调用；补进程级回归。
- **审计时存量复核（历史）**：V4-01/03（归档崩溃半截；P0）当时仍未关闭，仅检测/审计；
  V4-02（调度器锁只看 heartbeat、不查死 PID；P1）当时仍未关闭；V4-05 已由 0.275.3 关闭。
- **覆盖边界**：实际进程 kill 已覆盖归位移动后/状态更新前、备份恢复在线写回中、retention
  导出/审计后/删除前、维护 `data_repair` 事务 COMMIT 前；迁移/启动回收/调度锁仍为异常/状态
  注入与现有测试，不写成进程级 kill 验证。

### 性能盘点（2026-12-16，第三维，已审；PF-01 已修 v0.275.8）

- **基线**：main `27420645`（0.275.5）；生产仍 `01213e2d`（0.275.3）。只读生产副本 + 临时根，
  未写生产；详见 `docs/audits/2026-12-16-performance.md`。
- **负载**：副本 277,291,008 字节，2,519 索引文件（1,127 file_index + 1,392 doc_index），
  236,199 条公告；临时根 2,519 个合成文件；对账含 11 组 + 6 guard checks。
- **结果**：全量对账 p50 0.643s / p95 0.767s；FileScanner p50 0.764s / p95 0.807s；
  archive reconcile p50 0.117s；备份创建 p50 2.339s / p95 2.610s；恢复 p50 2.268s；
  备份演练 p50 7.71s。RSS 峰值 79–85 MiB（演练未单独采样）。
- **真实大文件**：从 `Y:\standards` 只读拷贝生产最大 10 个文件（合计 1,603,591,717 字节，
  拷贝 20.882s / 73.2 MiB/s）；应用 hash 实际读 11,141,120 字节（>1MB 采样 1MB+64KB）0.019s；
  全量 SHA-256 对照 1.841s；FileScanner 10 文件 0.017–0.021s，对照合成 2,519 个小文件 0.764s。
- **关键接口 p95（本地 TestClient，生产副本）**：`/api/query/aggregate` p95 **31.84s**
  （本地公告搜索 31.45–31.73s，`SCAN r` + 4 列前导 `LIKE`）；data-reconcile preview 0.753s；
  tasks 0.016s； announce results 4.118s；POST /api/query 缓存命中 0.055s。
- **PF-01（已修 v0.275.8）**：聚合搜索本地公告查询全表 `LIKE`，原接口 p95 31.84s；修复为
  schema v92 `announcement_search_fts`（FTS5 trigram）+ 触发器，本地源与外部并行并新增
  `query.aggregate.local_timeout`（默认 2.0s）。修复后同一副本 aggregate p95 0.35s
  （max_sites=1，10 跑）/ 0.47s（max_sites=6），本地命中查询 0.24s；本地源人为超时仍返回
  外部结果并标记 timeout。证据见审计页 `perf-pf01-acceptance.json` / `perf-pf01-timeout.json`。
- **D-62**：`hash_file_content` >1MB 采样指纹（1MB 头+64KB 尾+大小）记为既有设计，不是缺陷；
  是否在判重时补全量比对留用户决定，本轮不改。
- **重叠**：调度器 `data_reconcile` 作业体与手动 `data_repair` apply 同时执行，分别 0.838s /
  2.763s，均成功，未观察到 `op_locked` / `database is locked` / 超时；单次样本。
- **判定**：新增阻断 0、新增需修 1（PF-01）；备份演练 7.7s、公告列表 4.12s 列观察。
- **边界**：未测生产 HTTP/反代/TLS、网络适配器延迟分布、导出/检索、多进程调度；API 为本地
  TestClient，真实大文件为只读拷贝，p95 样本量小（3–10 次/1–3 次扫描/1 次重叠）。

### 编码门禁与提交主题事故（2026-12-18）

- repo-compliance 新增文本编码门禁（`scripts/check_text_encoding.py`，`gates.md` v2.84）：
  git 跟踪文件首 3 字节为 UTF-8 BOM（EF BB BF）失败；PR 标题/正文、commit message 含连续
  3 个以上半角问号或 U+FFFD 失败；反例测试 `tests/test_text_encoding_gate.py`（三连问号 PR
  标题必须红）；清理 17 个历史 BOM 跟踪文件。
- 中文文本通道约定：PR 标题/正文用 `--body-file` 或 Python UTF-8 文件；commit message 用
  `git commit -F`，不在 PowerShell 直接拼字符串；教训补入 `docs/ci-lessons.md`。
- PR #237 标题/正文已用 UTF-8 文件通道重设；合并提交 #233/#234/#236/#238 的主题编码丢失
  已无法改历史，**内容与文件不受影响**（证据：`docs/audits/evidence/2026-12-18-encoding/merge-commit-subjects.md`）。

### 升级回滚盘点（2026-12-18，第四维，已按 A 方案关闭 UR-01）

- **基线**：main `0a49d227`（v0.275.8）；生产由用户确认 `version=0a49d227`、`schema=92`、
  `drift=0`。只读 v91 生产副本 + 临时目录，未写生产、未重启；详见
  `docs/audits/2026-12-18-upgrade-rollback.md`。
- **v91→v92 升级**：副本 277,291,008 字节、schema 91；打开 v0.275.8 代码后 schema 92，
  耗时 22.505s；自动生成 `pre_migration_v91_to_v92.bak`（277,291,008 字节、schema 91）；
  关键行数不变（announcement_record 236,199 / file_index 1,127 / doc_index 1,392 /
  announcements 952 / standard_info_cache 1,182），FTS 236,199 行；二次打开 0.033s 幂等。
- **UR-01（已按 A 关闭）**：`/api/backup/restore` 的 `preflight` 只允许同 schema；
  对 pre_migration v91 备份返回 `schema_version_mismatch`（backup=91 current=92），
  `restore_backup` 报 `preflight_failed`。这不匹配 `release-rollback.md`“回滚靠发布前备份恢复”
   的口径；按 A 不放开校验，改为 `release-rollback.md` + preflight 文案指向跨 schema 手动路径
   （停写 + 覆盖 pre_migration 备份 + 旧镜像）；**跨 schema 手动回滚已验证（0.047s，行数不变）**。
   保留 schema 92 的代码回滚也可打开（0.225s，但丢失 PF-01 性能修复）。
- **版本/镜像**：tag `v0.275.8` → `0a49d227`，生产 version 一致；Release 资产
  `PilotStd-v0.275.8-win64.zip`；镜像 digest
  `sha256:853eb8551b5d7ed16eebce5291d8143494666f0ffe4178cdcd1cb1e6e1d22015`。
- **回归/边界**：本地 170 passed（迁移/备份恢复/静态 schema 门禁）；未测真实容器 HTTP restore
  路由、跨多个 schema 更老备份矩阵、生产配置内容、Windows exe 原位替换（Win 真机维）。

### Win 真机盘点（2026-12-18，第六维，待用户审阅）

- **环境**：用户本机 Windows 11 专业版，临时 `C:\Temp\PilotStd-win-real-20261218\测试 路径\app`
  （中文+空格）；`config/data/logs` 均在 exe 同目录，标准根为临时夹具；不接生产库/生产凭据。
- **通过**：v0.275.9/v0.275.10 打包 `--selfcheck` 均 15/15；隔离首启创建临时目录、schema 92；
  单实例锁（第二实例 exit 0、第一仍存活）；CLI normalize 5/5、scan 5 个夹具（跳过过期作废）、
  move dry-run 1/1；v0.275.10 原位替换保留 config/data/fernet key，DB schema 92 / pending 2。
- **查询/WR-01（定论：环境出站被拒，不是产品缺陷）**：全新临时根 3 次冷启动+立刻查询，
  1 成功（19.9s）/2 失败（85.5/85.7s）；失败时打包 exe 先 ConnectTimeout 后 WinError 10013，
  同时主机对同一 URL 56/56 HTTP 200；根因层为 Windows 对打包 exe 出站 socket 权限拒绝
  （非站点/主机断网/查询逻辑）。**用户侧放行 exe 出站是用户动作**；
  **小改进项 WR-01-I1（待排）**：把 WinError 10013 归类为原因码并提示
  “出站被拦截，检查防火墙”。证据 `wr01-summary.json`、`cold-runs.json`、`diag-run4.json`。
- **WR-02**：按用户裁定“观察（设计如此）”：`_organize.py:167` 仅在归档成功后核销 pending，
  查询/重查不自动核销；`pending_lookup=2` 属预期，不列缺陷。
- **下载/归档**：非采标 `GB 2894-2025`（现行 exact is_adopted=False）`download -f` 44.639s
  成功 48,295,473 字节 PDF（验证码 ddddocr 通过）；`organize` 8.025s moved=1/failed=0，
  `file_index=1`；`GB/T 1.1-2020` 采标跳过为设计。公告全链路未测。
- **GUI（v0.275.11 主线通过；整体仍不写 GUI 通过）**：主题切换/保存/重启保持已验证；扫描 3/3、查询成功 2/
  未收录1 通过；但 **GUI-01** 查询完成“进入下载”点击无动作（`on_download_cb` 未接线，
  `_core_init_query.py:40-55`）；**GUI-02** 从文件导入下载完成弹窗显示 `{}` 占位符
  （`_download.py:203-208`）；**GUI-03** 导入下载后归档仍作用于旧查询行，误归档 GB/T 1.1
  占位文件、跳过 GB 2894 下载文件（重扫 downloads 后归档成功）；**GUI-04** 桌面 GUI 无收藏入口。
  托盘最小化/激活恢复已验证，系统气泡无独立视觉证据。
  - **语言/图标/设置其他页（2026-12-19 补点）**：图标 默认→灯塔，保存提示
    “Settings saved and applied.”，标题栏图标即时变化，重启后仍为灯塔；语言切到 English
    和中文繁體均成功应用，English 重启后菜单/工具栏/状态为英文；设置 8 页
    （File Storage / Network / Interface / File Scanning / Compatibility / Notification /
    OCR Settings / Worksheet Display Columns）逐页点击可打开，截图已存证。
  - **新暴露（待处理汇总，未修复）**：**LANG-01** English 重启后主窗口标题仍为
    “PilotStd — 标准文件管理工具”，需再次应用设置才变英文；**LANG-02** English 主表列头
    截断/重叠（如 `SEQ ORK STATI ...`、`JBLISH DAIIMPL DATE`），工具栏聚合搜索在首次
    切换后仍显示中文/英文界面溢出到 `>>`；**LANG-03** 中文繁體下 `Aggregate Search`、
    `Online` 仍为英文；**SET-01（观察待确认）** 设置窗口本次打开位置在屏幕上方
    （英文 y=-176、高 971），顶部内容被裁切，移到 y=0 后可完整点击。
  - **2026-12-19 GUI-01 最小修 + v0.275.11 复验**：只改 `_core_init_query.py` 传入
    `on_download_cb=lambda: core.download.on_download()`，新增 `tests/gui/test_query_download_wiring.py`；
    PR #242 CI 全绿合并（`a6fe29fd`），主分支 CI 发布 v0.275.11（zip 217,250,500 字节、digest
    `sha256:83ef9e…9013`；自检 15/15）。新 exe 实测 查询→进入下载→待下载→下载 1/1 成功 14.1s
    （48,295,473 字节，hash d605…7746b9）→归档 2 moved/1 skipped；**GUI-01 关闭**。主线中
    新暴露 **SCAN-01**（清空工作区后重扫仍按旧批次内容判重：只出新 1/1、同内容新目录 0/0）
    与 **ARCH-01**（正常下载→归档把 PDF 归档为 `标准库\GB 国家标准\安全色和安全标志`，
    无编号前缀、无 `.pdf`，file_index 同路径）；收藏入口 v0.275.11 仍 0 命中 ❌；托盘最小化/
    激活恢复 v0.275.11 复验通过。GUI-02/03 未修未复测。
  - **2026-12-19 全量 UI 走查（v0.275.11）**：22 菜单项、10 工具栏、8 设置页、主要对话框逐项
    走查；通过：打开单文件/文件夹、TXT/CSV 导出、文件列表/目录树/诊断报告、查询/下载项目保存与
    打开、规则新增/复制内置/导出、任务中心、聚合搜索（10 条/3 站点/2094ms）、清理空文件夹、
    检查更新/诊断信息/关于、一键处理 17.1s（scan3/query_found2/organize_moved2）。新暴露
    **UNREC-01**（断，扫描 2 个不可解析文件后 UI 报 0 文件/0 无法识别，未识别文件处理称无文件）；
    **AUTO-01**（一键处理汇总称 GBT1.1 采标需自行处理，但同次 organize_moved=2 且库中已有文件）。
    **NORM-01**（新，待定性：取消自动运行后点规范化进入查询流程，约12s后查询完成3条）。
    CUA 无法唤出右键/托盘菜单是能力边界（systemInput=false）；文件树实际仅“导入工作区”1项、
    工作表6项、表头列显隐已用非GUI代码 handler 直接验证（3 passed，见
    `evidence/2026-12-19-win-full-ui/context-menu-code-verification.json`）；托盘右键等用户手点；
    待确认查询无 CSV；设置页字段保存未做；均只登记未修。全量矩阵
    `docs/audits/2026-12-19-win-ui-full-walkthrough.md`。
  - **2026-12-19 ARCH-01 最小修 + v0.275.12 真机复验（关闭）**：用户认可根因（router 把裸决策
    显示名写入 `final_name`，mover 误当完整文件名）；只改 `FileMover.normalize_filename` 消费端：
    `final_name` 以原 `parsed.ext` 结尾（忽略大小写）→ 原样完整文件名；否则当 `std_name` 交
    `make_standard_filename`（ext 空按 `.pdf`）；保留完整预览名。三条测试先红后绿（3 failed→
    3 passed/2 subtests；相关 56 passed）；manager.md 已写双语义/规则/源头清理 TODO。PR #243
    合并 `f712e148`；Release v0.275.12（asset 217,251,362 字节，digest `sha256:3f2b33…be46c`；
    exe SHA-256 `be9949c3…7c9e4`）。全新根真机：下载 1/1 成功→归档 1，库文件
    `验证库\GB 国家标准\GB 2894-2025 安全色和安全标志.pdf`（48,295,473 字节，hash
    `d6050c…7746b9`），新库 `file_index.id=1.file_path` 同路径。**ARCH-01 关闭**；未动 router/
    冲突弹窗写入点；未部署生产。证据 `docs/audits/2026-12-19-win-arch01-fix.md` 与
    `evidence/2026-12-19-win-arch01/real-verification.json`。
  - **2026-12-19 ARCH-01-DATA（存量一次性修复待批，未执行）**：只读盘点 4 个已知真实跑测库，
    发现 `C:\Temp\PilotStd-win-gui-20261219\标准库\GB 国家标准\安全色和安全标志` 缺前缀与扩展名
    （48,295,473 字节，SHA-256 `d6050c…7746b9` 与正确下载件一致）；对应旧库
    `file_index.id=1` 同指该错名，精确路径引用仅此 1 行；其他库无同类文件。建议先备份库/DB，
    再改名 `GB 2894-2025 安全色和安全标志.pdf` 并单事务更新 `file_index.file_path`；本批不执行。
    证据 `docs/audits/evidence/2026-12-19-win-arch01/inventory-readonly.json`。
  离线期间通知聚合续期日志放为 WR-03（预存观察）；`win32crypt` 警告回退成功为 WR-04。
- **Pages/证据**：`docs/audits/2026-12-18-win-real.md` + `evidence/2026-12-18-win-real/` +
  `evidence/2026-12-19-win-027511/` + `evidence/2026-12-19-win-full-ui/` +
  `evidence/2026-12-19-win-arch01/`；全量走查页
  `docs/audits/2026-12-19-win-ui-full-walkthrough.md`；ARCH-01 修复页
  `docs/audits/2026-12-19-win-arch01-fix.md`；待处理汇总
  `docs/audits/2026-12-19-win-pending-issues.md`；PR #241 已合并 `b01adde7`；未写生产。

### v0.275.13 阶段 B 修复与阶段 C 真机验收（2026-12-19）

- **阶段 B 发布**：PR #245（UNREC-01 / SCAN-01 / GUI-02 / GUI-03 / AUTO-01）、PR #246
  （SET-01 设置弹窗+主窗口 restore clamp、LANG-01/02/03）、PR #247（WR-01-I1、NORM-01 只注释、
  VERSION bump）依序合并；Release **v0.275.13** 可见。asset `PilotStd-v0.275.13-win64.zip`
  217,258,474 字节，digest `sha256:43f384bf9a2b87cdd2a8114d8df99dab2612205e69fea20fa3285b6e3bc91ee2`；
  zip 解压 exe SHA-256 `b407dd96806bdca03a5eae53bb176d1b4cd2d3c75b2a71858c62ea636fbc5db2`。
  全新隔离根 `C:\Temp\PilotStd-win-stageC-20261219`（仅解压 exe，首启才建 config/data/logs/标准库）；
  `--selfcheck --report` exit 0、version 0.275.13、15/15、`frozen=true`；默认 zh_CN 起步。
- **阶段 C 真机验收结果（2026-12-19，25 叶子项 = 24 ✅ / 1 ❌，不关闭本批）**：
  A1a/b/c UNREC-01 通过（2 条未识别计数/列表/勾选搬迁、2 成功+1 未识别、3/3 全成功）；
  A2a/b/c SCAN-01 通过（清空重扫 3/3、同批同内容只留一、异目录 3/3）；A3 GUI-02 真机 zh_CN
  弹窗真机 `总数3/成功1/失败2` 无 `{}`、en/zh_TW 回归单测；A4a GUI-03 旧查询 GBT1.1 行被
  GB2894 新下载行替换，归档仅新件 1/0，`file_index.file_path` 指向规范
  `标准库\GB 国家标准\GB 2894-2025 安全色和安全标志.pdf`；A4b 全失败/全采标导入后旧行清空、
  归档按钮禁用；A5a AUTO-01 真机 3 夹具汇总 found2/notfound1/adopted0，需人工仅 GBT67890，
  `organize_moved=2`、`file_index=2`、GBT1.1 已归档不在清单；A5b 库内无采标用允许的等价单测
  （3 passed）；A6 主线查询→进入下载→下载 1/1→归档，仍为规范 `.pdf` 名，48,295,473 字节
  SHA-256 `d6050c6c…7746b9`，`file_index` 同路径，下载目录空、ARCH-01 未回归。
  B2/B3/B4 语言/布局通过：English 保存重启标题直接英文；en→zh_CN→zh_TW→en 实时标题/菜单/
  工具栏/状态均切；繁體 `聚合搜尋`/`線上`；English 1252×789 11 列头按截图像素量测每列 ink 均在
  slot 内（最紧至少 1.2px 左/3px 右间隙，无截断/重叠；横向滚动看右端；官方英文短名
  `Work Status/Std Number/Status/Impl Date`）；重启后仍可读；拖宽 Seq 34→97 切 zh_CN 与重启
  均不缩回；全新 zh_CN 默认列宽 `[34,54,93,241,54,93,60,60,65,34,70]` 未变。
  C1 WR-01-I1：归档 `[WinError 10013]` 原文喂 release 三分类器均 `outbound_blocked`、
  retryable=false、中文含“出站被拦截，检查防火墙”；401/403/timeout 旧分类保持；当前主机
  未复现（下载/查询成功）按清单用 C1a 等效。C2 NORM-01：diff 仅 5 行 `#` 注释替换旧注释，
  raw AST 相等；真机缺名称提示→是→`QueryWorker elapsed=6.6s results=1` 且规范化继续。
- **❌ 未关闭项 SET-01 / B1d 主窗口 restore clamp**：SettingsDialog 部分通过（English/
  zh_CN/zh_TW 外框均 x245 y100 752×564，8 页可点，滚动条0→281，OK/Cancel 可见；小可用区
  以等价单测 1024×768 覆盖）。但向隔离根 config 注入
  `appearance.window_geometry={x:3000,y:-500,width:1300,height:900}` 后重启，CUA 实际外框
  `{x:294,y:-38,width:1627,height:1059}`：y=-38、right=1921>1920、bottom=1021>1020；
  顶部被裁、右/下越界1px。初步定位：restore clamp 用 `window.setGeometry()` 的 client rect，
  Windows frame（标题栏约38物理px、宽+2/高+39）未计入；既有单测只看 `geometry()` 未捕获。
  阶段 C 只验收未改码，SET-01 不关闭、v0.275.13 验收批次不关闭，待用户决定是否开最小修复
  并重发。证据：`docs/audits/2026-12-19-win-stagec-v027513.md`、
  `docs/audits/evidence/2026-12-19-win-stagec-027513/acceptance-result.json`、
  `B1d-restore-clamp-result.json`、`B1d-restore-clamp-FAILED-frame-offscreen.png`。
- **附观察（不改清单判定）**：English 默认1252物理宽时工具条 Aggregate Search/Pause/Cancel
  进入 `>>` 溢出（最大化1920后三者为英文可见，无语言残留）；下载导入后自动重试状态栏短暂
  停留“下载中...”；C2 点是后查询与规范化预览并发完成属当前行为。右键/托盘已人工验证、
  托盘气泡未验证不重复；GUI-04 能力边界和公告关系继续冻结不重开。
- **2026-12-19 后续 B1d 最小修 + 最终收口（v0.275.15，✅ 关闭）**：只改这一处+测试。
  PR #249（`55ee8375` fix `clamp_window_geometry_to_frame` + `_core`/fallback show后0ms QTimer
  frameGeometry clamp + 超可用区降 min；`06c8e74f` 修正 CI 小屏下 `test_main_window_minimum_size`
  允许降 min；`37592966` bump v0.275.14）合并 `7cffed29`；先红4 failed→修后4 passed，相关
  persistence/settings/window/coverage 152 passed。v0.275.14 真机 B1a/b/c+启动通过，
  但 B1d 注入 `{x:3000,y:-500,w:1300,h:900}` 重启 CUA外框 `x294,y0,w1627,h1022`：Qt frame已
  在 available 内，但 Win32/CUA 含 DWM 隐藏边比 Qt 外扩1–2物理px → right1921>1920、
  bottom1022>1020，**未关闭**。PR #250（`7aec049f` 对 `availableGeometry` 加
  `_FRAME_SAFETY_INSET=2` 逻辑px 安全余量；测试收紧 `avail.adjusted(1,1,-1,-1).contains(frame)`
  先红4 failed→后绿4 passed，连 min size 共10 passed；`7a6d4603` bump **v0.275.15**）合并
  `d85cd60a`；Release v0.275.15 id489008337 公开可见，asset `PilotStd-v0.275.15-win64.zip`
  217,263,446 字节 digest `sha256:b4e69b6cb7c1bdc29f9a578135c737d33db7ccd405e5e4f021af958dd2a237b3`，
  exe SHA-256 `b68f0584…d9aac`，`--selfcheck` exit0/15/15/frozen=true。**最终真机 v0.275.15**：
  注入同上 geometry 重启 CUA外框 `{x292,y2,w1627,h1017}`：right=1919≤1920、bottom=1019≤1020，
  x/y≥0、标题栏可见；B1d ✅，SET-01 关闭；B1a/b/c SettingsDialog 三语8页/OK Cancel仍通过
  （v0.275.15 复验 bounds x717 y216 752×564），启动冒烟 English title/菜单/工具栏10项/Online
  保留；未重测其余24项（用户授权）。**阶段 C 最终 25/25 ✅、本批收口关闭**。收口页
  `docs/audits/2026-12-19-win-stagec-b1d-close.md`，证据
  `docs/audits/evidence/2026-12-19-win-stagec-027515/`（含 v0.275.14 残差失败 JSON/截图）。
- **OBS-01（登记，本批不修）**：English 默认1252物理宽工具栏长文案把 Aggregate Search/Pause/
  Cancel 收进右侧 `>>` 溢出；最大化1920后三者为英文可见，不是语言残留/功能缺失。阶段 C
  `B2-live-zhCN-to-en-main.png`、`B2-en-maximized-all-toolbar-labels-English.webp`。状态：待排，未修。
- **OBS-02（登记，本批不修）**：导入下载/自动重试期间状态栏短暂或持续显示“下载中...”；阶段 C
  `A3-after-import-only-GB2894-downloaded.png`、`A4-after-allfail-old-row-cleared-archive-disabled.png`。
  状态：待定性，未修。
- **OBS-03（登记，本批不修）**：NORM-01 点“是”后 QueryWorker 与规范化预览并发完成；是否应等
  查询完成后再规范化待定性，属当前行为；阶段 C `C2-after-yes-normalize-result.png`、
  `C2-after-yes-query-completion.png`、`C2-NORM-runtime-log-excerpt.out`。状态：待定性，未修。

### Win 端公告数据关系（2026-12-19 登记，先冻结，不改代码、不排期）

- **来源/口径**：用户 2026-12-19 提供；本条目是台账登记，不是本机重新验证结论。
  状态：**先登记台账，不改代码、不排期**。
- **设计模型（两层）**：
  - 采集 `A=announcement.enabled`（本地公告）：Win 自己抓公告 → 解析（HTML/附件）→
    匹配 → 写本地库（`announcements` / `announcement_record` / `announcement_match` /
    `fetch_checkpoint` / `fetch_failures`）。
  - 使用 `B=query.use_announcement_match`（用 Web 端公告数据）：对 Win 是**实时 HTTP**
    `GET /api/announce/lookup`；不缓存到本机（`_query_via_cache` 无 `cache.put`）。
  - 两个是**功能开关**，可同时开；互斥只在“使用”层：一次查询整批只认一个源。
- **四组合**：A关B关 → 无公告数据，走实时站点；A开B关 → 本机公告数据；A关B开 → Web 实时，
  Web 不可达 = 没有公告数据；A开B开 → Web 优先，Web 不可达 → 本机（本机采集照常后台跑）。
- **双开硬规则**：1）选源按整批定，不逐条混；2）Web 可达时 Web 未命中 → 走实时站点，
  **不读本机**；3）Web 不可达 → 整批降级本机；4）查询中途 Web 断开 → 整批重试换源，
  或本次报失败（待用户定）；5）Web 查询结果不落本地公告表；6）Web 模式下降级引擎不得读
  本地公告缓存。
- **现状与设计不符（4 处，待修）**：
  1. A/B 被做成互斥：`_settings.py:394-415`、`_settings_io.py:328-336`、`_actions_ops.py:166`、
     `_announce.py:117`。
  2. 混用漏洞：Web 未命中 → 引擎 → `CacheRepository.get` 先查 `standard_info_cache`、
     不命中回退 `announcement_match`（按标准号、不按来源）→ 会把本机公告数据读进来
     （`_single.py:52-66` 的 `_step_cache_lookup`）。
  3. 单端后台抓取不存在（只有手动按钮 `on_check_announcements`）。
  4. `announcement.enabled` 现状只用于提示文案（`_announce.py:134`）和待确认对话框的本地库
     查询（`pending_query_dialog.py:364`），不驱动采集；“启动时检测新公告”找不到执行点。
- **未验证（待核）**：“启动时检测新公告”到底有没有执行点；`announcement.enabled` 在 Web 端
  是否参与调度；matcher 的 `cache_rows` 是否写 `announcement_match`；A 开但从未抓过时，
  引擎是否把空数据当命中。
- **待用户定**：1）双开、Web 未命中 → 实时站点不碰本机（确认）；2）查询中途 Web 断开：
  整批重试换本机 / 报失败；3）单端首次无数据：自动抓一次再查 / 提示先抓；4）后台抓取频率；
  5）B 开但未配 Web：报错 / 允许（等于只用本机）。

### 归并映射

| 真缺口 | 台账号 |
|---|---|
| V3-F09 | P2-24 |
| V3-T0901 / T1001 / F02 / F04 / F06 | P2-25 |
| V3-F05 | P2-26 |
| V3-T1301 / T1601 | **V2-09**（已并入，不另开号） |

> **2026-12-12 重排**：0.274.16 改为 V4-01/03、V4-10、V4-06、V4-17、P2-26；
> P2-24 备份恢复、P2-25 retention、retire + 三条 AST 门禁移到 0.274.17（见 §十二）。

---

## 十二、暴露盘点 v4：故障注入 × 用户旅程（2026-12-12，只读 + 副本库）

> 详细证据、5 条注入四行表、13×5=65 检查点见
> `docs/audits/2026-12-12-fault-injection-and-user-journeys.md`。
> 本批**未改业务代码、未发版、未碰生产**；V4 只登记与排序，不改变既有 V2/V3 状态。

**自洽数**：注入 5 = 1 通 + 4 断；旅程 65 = 29 通 + 29 断 + 7 不适用（无“未查”）。

**2026-12-12 用户裁定（按“坏没坏”重排，不再分诊）**：

1. **0.274.16 顺序**：V4-01/03（崩溃补偿与续跑）→ V4-10（`/api/tasks` NULL 500）→
   V4-06（Win 路径断链）→ V4-17（导出）→ P2-26/V2-19（附件失败计数）。
2. **0.274.17**：P2-24（备份恢复）、P2-25（retention）、V2-20、retire 原语 + 三条 AST 门禁。
3. V4-01~17 已入账，P0 结论已明确（V4-01/03 记为一组，共 4 组）；不新增编号、不重做分诊。

**P2-12 轮换（2026-12-13 收窄）**：只轮换 `PILOTSTD_API_TOKEN` 与 `PILOTSTD_PASSWORD`；
时机=P0 收口后、P1 合并前，同一个重启窗口，不挤占明早 P0。
`config/docker_creds.json` 为既有设计（同值副本，随两值同步，不单列问题）；
DSH 会话日志接受本地风险、不手改、不整批删历史；云/Docker 独立凭证经核查不存在
（OCR 云密钥为空，`docker.password`/`web_api.api_token` 与上述两值同值），
不盲轮换，除非证明其曾进入工具输出。7 步清单见
`docs/audits/2026-12-12-fault-injection-and-user-journeys.md` §9。轮换未执行前不写“已完成”。

| 编号 | 级别 | 断点 | 来源 | 归并 | 状态 |
|---|---|---|---|---|---|
| V4-01 | P0 | 归档中 kill -9：文件已搬、`file_index` 未落；重启 items 全 failed，孤儿不检测、无续跑 | 注入 | 新 | 已修（0.275.5） |
| V4-02 | P1 | kill -9 后 90s 内重启，调度器锁被死 PID 占用，新进程跳过且不重试 | 注入 | 新 | 已修（0.275.5） |
| V4-03 | P0 | 库只读/写满时归档：文件已搬、DB 未落，`pipeline_items` 仍 pending，无补偿 | 注入 | 新 | 已修（0.275.5） |
| V4-04 | P2 | 磁盘满报“归档移动失败”（`move_error`），不区分 disk_full | 注入 | 新 | 待修 |
| V4-05 | P3 | 并发 apply 被 409 拒绝时无审计/任务历史（成功 2、失败 0） | 注入 | 新 | 已修（0.275.3） |
| V4-06 | P0 | Windows 扫描 `\\?\...` 回传 `/api/archive` 被判越界 400，Web 扫描→归档断链 | 旅程 | 新（平台） | 待修 |
| V4-07 | P1 | 扫描未解析文件原因只在通知，API/页面无逐条原因 | 旅程 | 新 | 待修 |
| V4-08 | P2 | “查有没有新版”只给状态，不给持有版本→新版的差异/替代关系 | 旅程 | 新 | 待修 |
| V4-09 | P1 | 不可下载项静默消失（total=1/2，无 skipped/原因）；下载件无删除/撤销 | 旅程 | 新 | 待修 |
| V4-10 | P0 | `GET /api/tasks` 在时间戳 NULL 时 500，任务列表/下载队列不可用 | 旅程 | 新 | 待修 |
| V4-11 | P1 | 待确认只能重查，无核销/改判/批准入口；页面不展示 `reason_key` | 旅程 | 新 | 待修 |
| V4-12 | P1 | 普通归档无撤销；只有 root-relocation rollback API，Web 无入口 | 旅程 | 新 | 待修 |
| V4-13 | P1 | 误删/隔离区/备份恢复无入口；迁移只能手工复制 | 旅程 | **并入 P2-24、V2-11** | 待修（与 P2-24 同批） |
| V4-14 | P1 | 健康入口分裂；未注入 `APP_VERSION` 时 `GET /api/health` 的 `version=unknown` 与 `/api/system/version` 不一致 | 旅程 | 新 | 待修 |
| V4-15 | P1 | 适配器健康无 UI 手动触发，观测时为空；站点保存无域审计、无恢复 | 旅程 | 新 | 待修 |
| V4-16 | P2 | 配置保存不提示需重启项；无恢复默认/版本对比/一键回滚 | 旅程 | **并入 V2-15、V2-16** | 待修 |
| V4-17 | P0 | 标准导出恒失败（`mgr.export_service` 未接线）+ Web 无导出入口 | 旅程 | **并入 C24（历史导出项，非 V2/V3）** | 待修 |

**归并映射**：V4-13→P2-24/V2-11；V4-16→V2-15/V2-16；V4-17→C24。
V4-01~V4-12、V4-14、V4-15 为新缺口；V3-T1301/T1601 仍按原映射并入 V2-09，不重开。

## 0.274.19 最小发版（2026-12-14）

- v0.274.17（docs 守卫红）、v0.274.18（G-013 红）均无效，禁止部署。
- v0.274.19 只含版本号，最小化通过面；G-013/GUI 分片另 PR。

## 注释治理阶段 B（2026-12-19）：全量 triage / 428 A / G-064 门禁

- 基准 `origin/main @ 858d897f`。4,273 候选逐条 triage：**A=428 / B=1,236 / C=2,609**（4 子智能体按模块并行，执行岗复核 B 边界升 A 272 条）。只写 A：A1a #252（53 A/15文件，先红后绿并两轮抽检）；B1 #253（60A/26文件）、B2 #254（89A/48文件）、B3 #255（96A/52文件）、B4 #256（130A/68文件）。每批独立抽检 18 条；首轮泛泛+编造分别 22.2%/16.7%/11.1%/16.7%/5.56%，must-rewrite 全部重写并复核属实（无 A 改判）。Python AST before==after，Web 仅 `//`；不写 B/C，保留 triage 理由；四发现以下仅登记不改逻辑。
- 已上线 **G-064 分支意图注释门禁（阻断级）**：`scripts/check_g_064_intent_comments.py` + `_intent_comments_web.cjs`（Python AST + TS AST，全仓非diff）；why/`无需注释:<理由>`/基线三选一。基线 `scripts/intent_comment_baseline.json` 来自 C 2,609 + 不写 B 1,236（file+代码指纹不按行号，同文件重复代码折叠为3,339唯一key，每条带理由）；只减不增，新增须PR理由+评审并设 `INTENT_BASELINE_APPROVED=1` 且带 review。实跑 4,288候选 0违规（原盘点4,273+门禁脚本自身15；comment_why1,221/baseline3,067）；新增无注释守卫反例 exit1、加why exit0。接入 CI `test-frontend` + `.husky/pre-commit`；coding-standards/PR模板/gates同步。G-012 3%仅底线，不调高、不作质量考核。
- **OBS-04（登记，不修）迁移锁无心跳**：`pilotstd/core/db/database.py:58-80` 锁文件写 PID 即关闭，无 utime/心跳；`STALE_LOCK_SECONDS=30` 与等待 timeout 同值，>30s 长迁移锁可被后来者当陈旧锁删除接管（v57 分批回填可能超30s）。并发迁移互斥有误接管风险，根治需心跳；本批只在 A1a 注释如实披露，不改逻辑。
- **OBS-05（登记，不修）明文备份删除失败仍报 removed/migrated=True**：`pilotstd/core/config/migrate.py:85-97`，加密备份失败后 `os.remove` 再失败只 warning，report 文案称 removed、`migrated=True`；磁盘可能残留明文凭据副本。本批只写注释点出残留，不改逻辑。
- **OBS-06（登记，不修）retry_drain 条件与 docstring 矛盾（CG-3012）**：`pilotstd/ui/runtime/retry_drain.py:174` `snapshot is not None and not is_online` 是“拿得到快照且明确离线才跳过”，快照 None 仍消费失败队列，与同文件152-153 “未知=不消费”相反；原因待作者确认。本批 B3 只写注释标待确认，不擅改条件。
- **OBS-07（登记，不修）前后端口令阈值不一致（CG-4267）**：`web/src/views/settings/SettingsTabUsers.vue:102` 改密只校验 `<4`，后端 `docker/users.py:23,162-169` 要 `≥8` 且字母+数字；前端只是宽松预检、真正拒绝在后端，可能误导用户。本批只注释说明，不改逻辑。

## Win 端总收尾定性（2026-12-19，基线 main 882c556f / v0.275.15）

- **TEST-01 真缺陷（测试侧，已修）**：`test_worker_result_ready_writes_four_kind_status` 的 `_ready` 用 `bool(cell.text())`，占位“查询中...”非空立即过；改 waitUntil 等到四行终态期望列表再断言，保留全部断言/无 sleep/不skip；目标单测连跑10次全过。
- **OBS-01 真缺陷（已修）**：English 1252物理（Qt逻辑1000）toolbar sizeHint 1189>1000，缺省 m 按钮 padding 16+间距8，重译只 setText 不重排。工具栏专用 compact padding=space_2、QToolBar spacing=space_2、图标字号高度不变；重译逐按钮 updateGeometry/adjustSize + layout.invalidate/activate。GUI 测三语实时切换、英文10/10可见、很窄允许溢出；中文/繁體不回退。
- **OBS-02 真缺陷（已修）**：导入同步路径 `_download.py` 写下载中后无终态；worker finished 无条件“下载完成”，error 后的 finally finished 会覆盖失败；retry_drain 无生命周期状态。新增三语 key 全跳过/部分失败/全失败/自动重试异常，统一终态 helper；导入按 stats、worker 按计数且 error 标记优先、RetryDrain/engine 可选 start/finish 回调不改重试与结果。取消仍“操作已取消”。
- **OBS-03 真缺陷（已修，选A）**：`ArchiveUIHandler.on_normalize` 缺名称 Yes 调 `_run_query_cb()` 后缺 return，规范化 worker 并发启动。补 return：只查询；查询完成再点规范化用补全名称成功；No 原流程不变。
- **OBS-04 真缺陷（已修）**：迁移锁 O_EXCL+PID 后关闭 fd，仅mtime>30s删锁，无心跳，长迁移可被接管。改 OS advisory lock（msvcrt/fcntl）持有句柄，崩溃由内核释放；锁文件不unlink，权限异常按 timeout False 不回退mtime；同进程多线程互斥、真跨进程慢迁移>31s不被拿锁、kill后恢复迁移v92成功。无schema变更。
- **OBS-05 真缺陷（已修）**：`config/migrate.py` 加密备份失败且remove再失败仍报plaintext backup removed。改error如实含“明文备份删除失败，仍留在 <路径>，需人工清理”+两错误且无removed；migrated=True保留；删除成功原行为；测试覆盖两分支。
- **OBS-06 真缺陷（已修）**：`retry_drain._tick` None仍消费与docstring“未知=不消费”相反。改 `snapshot is None or not online: return`；None/False不调retry_pending，True才调；启动在线延迟/离线不排/恢复排首tick不变。
- **OBS-07 真缺陷（已修）**：前端改密只<4与后端≥8+字母+数字不一致，三语占位/短密码仍写4。新增前端共享 `passwordPolicy` 与后端同序（长度→字母→数字），改密/管理员添加/注册前端复用三语提示；`auth_register`/管理员添加前置统一调 `_validate_password`，后端最终规则未放松；后端改密已走同函数。有效规则注册/管理员添加原本经add_user完整校验，缺陷是前置提示/审计reason不统一，已对齐。
- **OBS-08 真缺陷（已验证，2026-12-20）**：后端登录 `docker/auth.py:375,382` 返回 `must_change_password`，但原中间件未拦截、Web `LoginView.vue` 登录后直接 push('/')，无强制改密页面/调用。已按批准方案完成后端权威拦截 + 前端双保险；PR #261 已合并（v0.278.0），真实浏览器 E2E 通过（证据 `docs/audits/evidence/2026-12-20-obs08-e2e/result.json`）。详见本文件末尾“OBS-08 强制改密收口”与 `docs/audits/2026-12-20-obs08-forced-password-change.md`。
- **WIN-ANN 已实现（六决定不回退）**：A/B独立开关不互斥；使用层整批选源，四组合+边界：00无公告实时站点；10本机(Web可达也不HTTP)，miss实时站点；01 Web实时不可达/未配置无本机→实时站点；11 Web优先，Web未命中→实时站点不读本机，中途UNAVAILABLE立即停剩余HTTP、丢部分Web结果整批转本机，本机不可用整批失败；A开从未抓过announcement_match空不当命中、不提示不自动抓→实时站点。Web命中仅内存不写本地公告表；CacheRepository.get/stale回退双堵announcement_match+显式公告来源standard_info_cache行（只按source/source_site显式标记，不模糊猜旧行），普通network缓存保留。
- **WIN-ANN A采集/D日期/E界面**：启动一次+每1h、退出/关A停、手动和后台共享租约单飞；默认 `announcement.since_date`空=不限、手动去3月硬编码；普通since=max(配置起始,检查点)，改早显式backfill一次幂等、改晚按边界已入库不动；本机读取走 `lookup_local_announcement`；状态栏显示Web/本机/无/Web未配置+本机更新时间；三语文案与说明更新；未改Web端现有调度/行为、未改schema、不自动改用户开关。

## OBS-08 强制改密收口（2026-12-20，基线 origin/main 73057766；已合并 v0.278.0，已验证）

- **后端权威拦截**：`docker/auth_middleware.py` 在 cookie 会话认证后每个请求实时查 `users.must_change_password`；flag=1 仅放行 `PUT /api/users/password`、`POST /api/logout`、`GET /api/auth/me`，其余受保护 `/api`（读/写）返回 403 `{code:"password_change_required", message_key:"auth.password_change_required", detail:t(...)}`；API Key 分支不受影响、flag=0 普通用户/管理员与公开登录白名单零变化；审计尽力写 `ACCESS_DENIED`（reason=`password_change_required`）不改变拒绝。`docker/auth.py` 的 `AuthMeResponse` 补 `must_change_password`，`/api/auth/me` 从 DB 返回真实标记；三语 `pilotstd/i18n/{zh_CN,zh_TW,en}.json` 补 `auth.password_change_required`。未改 `docker/users.py`（弱密码策略、旧密码校验、改密清 flag+撤销全部会话原样保留），无 schema 变更。
- **前端双保险**：`web/src/stores/app.ts` 增 `mustChangePassword`（登录响应与 `/auth/me` 写入、`clearUser` 重置、flag=1 跳过偏好接口）；`router.ts` 新增强制路由 `/change-password` 并守卫 flagged 用户直达 `/` 或任意受保护深链改道该页（普通用户 `/settings` 等不受影响）；`App.vue` flagged 不渲染 `AppLayout`；`api/http.ts` 识别 403 `password_change_required` 置 flag 并改道（`bootstrap/registerHttpHandlers.ts` 处理器，已在强制页不重复 push）；`LoginView.vue` flagged 先跳强制页而非 `/`，带 `password_changed=1` 显示重登提示；新增 `views/ForcePasswordChangeView.vue`（旧/新/确认、复用 `passwordPolicy`、三语、仅提交/退出、无跳过/稍后/进入主界面），成功后清 store 回 `/login` 并要求用新密码重新登录；三语 Web locale 增 `auth.password_change_required` 与 `auth.force_password.*`。
- **测试证据**：后端新增 `tests/test_obs08_forced_password_change.py` **11 passed**（先红后绿）；既有鉴权回归 **68 passed**；i18n+相关 API 回归 **87 passed（4 subtests）**；前端全量 Vitest **174 files / 1518 tests passed，exit 0**；`vue-tsc --noEmit`、`vue-tsc -b`、`vite build`、changed-files ESLint（0 errors）、Ruff、G-010/G-012/G-047/G-055/G-064 均通过。**真实浏览器 E2E（2026-12-20，隔离运行时副本 + Playwright Chromium）21/21 断言 PASS**：弱密码登录 → `/change-password`、其他受保护 `GET /api/stats` 403 `password_change_required`、改密成功 `sessions_revoked=1`、旧会话 `/api/auth/me` 401、新密码重登进入 `/` 主界面且 `/api/stats` 200。证据：`docs/audits/evidence/2026-12-20-obs08-e2e/`（`result.json`、4 张截图、`server-access-evidence.md`）。边界详见 `docs/audits/2026-12-20-obs08-forced-password-change.md`（未跑全量后端 pytest；未部署生产）。

## Win 端功能缺口 WG-01..11 立项（2026-12-20，基线 main 73057766 / v0.276.0）

> **口径更新**：清单从“候选”转“已立项”，尚未写码；每批先只读分析+方案交用户审，通过后才实施。历史审计页里“GUI-04 能力边界冻结/不重开”的旧口径归档不回改；自本行起 **GUI-04 并入 WG-03**，不再写“能力边界/不修”。

| 编号 | P | 功能 | 状态 | 批次/依赖 |
|---|---|---|---|---|
| WG-01 | P0 | 公告列表（本地） | **已实施 v0.277.0**（待CI/真机验收） | 批1，WG-11随后并进 |
| WG-02 | P0 | 公告详情（解析状态/重解析） | **已实施 v0.277.0**（待CI/真机验收） | 批1，WG-03依赖其详情定位 |
| WG-03 | P0 | 收藏（本地） | **已实施 v0.277.0**（待CI/真机验收；GUI-04并入，不再记能力边界） | 批1，依赖WG-01/02 |
| WG-04 | P0 | 公告抓取/解析失败明细 | **已实施 v0.277.0**（待CI/真机验收） | 批1，同时废止旧“以Web公告页/DB为准、不做Win失败明细”边界（实施时改文档） |
| WG-05 | P1 | 通知日志 | **已立项**（待批2方案） | 批2 |
| WG-06 | P1 | 查询历史 | **已立项**（待批2方案） | 批2 |
| WG-07 | P1 | 标准状态统计 | **已立项**（待批2方案） | 批2 |
| WG-08 | P1 | 本地备份/恢复管理 | **已立项**（待批2方案） | 批2 |
| WG-09 | P2 | 首页/仪表盘 | **已完成 v0.280.0**（PR268+真实exe冒烟PASS） | 批3 |
| WG-10 | P2 | 下载队列独立页 | **已完成 v0.280.0**（PR268+真实exe冒烟PASS） | 批3 |
| WG-11 | P2 | 公告统计/对账 | **已完成 v0.280.0**（PR268+真实exe冒烟PASS） | 批3，按用户决定随后并进WG-01公告管理面 |
| OBS-08 | 安全 | 强制改密缺口（Web） | **已验证**（实现已合并 v0.278.0；真实浏览器 E2E 通过） | 与批1并行；后端权威拦截+前端双保险；证据 `docs/audits/evidence/2026-12-20-obs08-e2e/result.json`、`docs/audits/2026-12-20-obs08-forced-password-change.md` |
| schedule复验 | — | full CI schedule 绿后销项 | **已销项（2026-12-20）**（不立项） | 手动workflow_dispatch full CI run50613883629 completed/success（attempt1，12 success/3 skipped/0 failure；与schedule同full测试层）。详见尾部销项记录 |

- 固定边界：Win单机无账号、本地收藏不分user_id、不做跨端同步（除非另批）；不搬Web服务端运维/管理/调度/监控/质量/系统资源页；不删功能/不降级；**不改schema须先报批**；每条先失败测试→最小改→一次真机验收；文档同步台账+审计页+架构/模块文档。
- 批1专项待审已核实：WG01读本地 announcements表头+announcement_record；现有 get_announcement_sources 是DISTINCT标准行摘要不是公告头清单。WG02解析状态来自 announcements.parse_status+记录数，reparse_from_source在本地crawler_service但同步网络需worker；附件解析实现在docker层需抽共享内核或另批。WG03建议新本地表以标准号为稳定key、record_id仅快照不强绑，需schema审批；严禁复用/同步Web user_favorites/favorite_downloads。WG04 fetch_failures字段/写入已核（含附件解析attachment_*码；无announce_no不可硬归因）。OBS08登录仅返回must_change_password，中间件未拦截、/api/auth/me不回flag、Web登录直接进主页。详见审计页 `docs/audits/2026-12-20-wg-batch1-proposal.md`。

### 2026-12-20 WG-01..04 实施完成（v0.277.0，待CI/真机验收）

- 用户已审并批准四项决策；在基线73057766之后实现：**WG-01**本地公告头列表/筛选；**WG-02**详情+共享附件解析内核+reparse后台单飞（Docker旧回归53 passed）；**WG-03**`win_announcement_favorites(standard_number PK,last_record_id非FK快照)` schema v93 备份回滚测试；**WG-04**失败明细+仅resolved=1标记（不重试不删行/不加归因字段）；旧边界 `08-known-boundaries.md` 半套B1已加改判注记。新增纯后端/GUI测试7 passed；OBS-08由并行分支实施完成并已回写（v0.278.0，见 `docs/audits/2026-12-20-obs08-forced-password-change.md`）。

### 2026-12-20 WG批2 v0.279.0 新exe真机验收

- v0.279.0 Release已公开（id489701730），main8564f649 push CI 15/15 success。新exe selfcheck PASS；隔离副本真实窗口逐页验收公告管理/查询历史/通知日志/标准状态四卡/受管备份含手动创建→预检ok→确认恢复→应用退出→新实例重启，prerestore安全备份生成、旧根.bak字节未变。证据见 `docs/audits/evidence/2026-12-20-wg-batch2-exe/` 与验收页；WG-01..08/OBS-08至本行闭环。

- **WG-03新exe重验纠正**：在标准明细表选中GB/T 279-2020后按钮启用→点击→列表★1/明细★；重启exe后 `win_announcement_favorites` 仍 `('GB/T 279-2020',711)`。前次未持久是验收点击落在按钮上边界之外，非产品缺陷；证据 `15-favorite-persisted.png`/acceptance.json。
- **main1a0c7d15 push CI复验**：attempt1 test-gui-unit(1) 超时（test_auto_pipeline_emits_events60s+两worker_lifecycle连坐）；按指令 rerun-failed-jobs，attempt2 completed success/run success，按flake记，不改代码；代码发布SHA8564f649与PR264 CI均green。

### 2026-12-20 schedule复验销项

- 首次手动dispatch run50609570129 (head14b8537b) 因repo-compliance依赖push/PR范围字段在dispatch无before/base触发G-029假红；已PR #266仅让该范围型合规job同时跳过schedule/workflow_dispatch（push/PR覆盖不变），main `36feed81628502bf911ac4d2659e50116b866df0` push CI success。
- 修复后重新手动workflow_dispatch main：**run50613883629 event=workflow_dispatch status=completed conclusion=success attempt=1**；test-backend、test-frontend、test-gui-unit(0/1/2)、test-gui-coverage、test-e2e、e2e-coverage、frontend-e2e、security-scan、lint-fast、deep-gate-check均success；repo-compliance/version/exe/docker按规则skipped；0 failure。与schedule相同的full测试层已验证，销项不等待自然cron；不把dispatch当发布，v0.279.0 Release仍为既有main8564f649资产。

### 2026-12-20 WG-11/10/09 批3实施（v0.280.0待CI/新exe验收）

- 用户批准N0三点取舍：WG-11并入公告管理第三tab；WG-10独立只读队列不写操作；WG-09固定只读总览不替换启动页。
- WG-11：local_stats复用find_announcement_count_mismatches，显式checked/unchecked无声明覆盖；四卡/来源/有效解析状态只读，无缓存/无新表。
- WG-10：新local_queue_view仅task_type=download、坏负载保留计bad_payload、全量摘要独立于筛选、可重试失败用现有failure_queue口径、无取消/重试/删除按钮。
- WG-09：dashboard_snapshot复用WG-11/10/07/06共享口径；WG-07四桶映射移到manager.standard_stats旧回归仍green；固定总览异常标—并报错不显示假0，快捷只打开既有本地页。
- 新增后端7例+真实Qt GUI3例（另WG-07旧映射回归1）组合11 passed；详见审计页与测试基线；待单PR CI/合并/main push/Release/新exe冒烟后销项。

### 2026-12-20 WG批3收口（v0.280.0）

- PR #268 单PR CI 13 success/3 skipped；main `421e81875260a69bbafe707cf1924cf540b1ee0a` push CI run `50625750651` completed/success，15/15 success。Release v0.280.0 id490024730公开（asset 217,385,522 bytes，SHA256 C973CE...28A0）。
- 新exe隔离副本启动selfcheck ok=true/schema94；真实GUI冒烟：WG-10独立只读队列（含失败详情、坏负载保留、success/skipped分列、无写按钮）；WG-09固定只读仪表盘五区+快捷入口真实打开公告管理；WG-11公告管理第三tab四卡/覆盖（已检查1、无声明未检查1）/差异A-280 3→2 diff-1。证据 `docs/audits/evidence/2026-12-20-wg-batch3-exe/`，验收页 `2026-12-20-wg-batch3-exe-acceptance.md`。
- **WG-09/WG-10/WG-11 已完成并验收销项**。
