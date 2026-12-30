# PilotStd 归档 PDF 双层索引 · 主线推进总报告（M1–M4）

- 日期：2026-12-28（Asia/Shanghai）
- 任务包：`docs/plans/2026-12-27-archive-pdf-mainline-task-package.md` v1.3（M3+M4 合并里程碑完成、M1–M4 全部收口）
- 关联文档：方案 v1.26（§5.8–§5.11）、数据模型契约 v0.7（§10）、M1–M4 执行规格 v1.1；分支 `feat/archive-pdf-model`；起始基线 `e516c7ee`
- 结论：**M1、M2、M3、M4 全部通过/完成**；M4 经授权改动生产代码（仅 `pilotstd/archive_pdf/` 与 `pilotstd/ui/main_window/` 相关文件），M1–M3 生产代码零改动；**未改 schema/迁移/表/列/接口/事件/配置键**（M4 不新增）；**未 push、未合并**；未写真实库/真实配置/生产；证据不落 OCR 正文/片段/PDF 字节/凭证。
- 说明：本报告为阶段汇总；各阶段细节、原始断言与脱敏数据以对应阶段报告/JSON 为准。文中“通过/完成”均指开发机隔离临时实例或测试口径，不等同生产部署验证。

## 一、里程碑总览

| 里程碑 | 日期 | 结果 | 提交 | 关键产物/版本 |
|---|---|---|---|---|
| M1 Win 真实入口（方案 A） | 2026-12-28 | **通过** | `a3fec5e3` | 真实 `main.py` + CUA；S08/S12 扫描 2/2→直接归档 2、跳过 0→入队 2→2/2 `COMPLETED/B/INDEXED`、attempt=1；索引 11 行/3,911 字符；M1 规格 v1.1、方案 v1.23、任务包 v1.1 |
| M2 Web 构建产物 | 2026-12-28 | **通过（按 CI 等价构建 env）** | `3a496ad2` | Web 四件套；dist `3cc744b5…`（89 文件/2,750,575 字节）；真实 uvicorn+Chromium 登录→`/aggregate`→本地命中 5/6/0→打开本地 PDF；59/59 断言；M2 规格 v1.1、方案 v1.24、任务包 v1.2 |
| M3 FTS 评估 | 2026-12-28 | **评估完成（当前规模不采用 FTS）** | `c669bdaf` | 30 样本合并库真实 B 与基线一致；37 查询×四臂×30x/10x/50x + 48 哨兵；窗口截断主发现（50x 91.02%）；M3 规格 v1.1、方案 v1.25 |
| M4 队列可靠性 | 2026-12-28 | **完成（实现+测试+真实验证）** | `eca0bd19` | 自动重试 3 次/30-60-120s、lease 1800s/续期 600s、启动回收、fencing、`archive_failed` 复用、Win 关闭停 worker；21 单测+GUI 测试；真实临时实例 17/17；M4 规格 v1.1、方案 v1.26、任务包 v1.3、契约 v0.7 |

## 二、M1 · Win 端真实入口（方案 A）

- **范围**：用户确认 M1 按方案 A 缩范围——启动→GUI 归档→B 入队→worker→DB/index；本地检索/打开 PDF 归 M2 Web；Win 聚合窗口本地命中/打开 PDF 缺口另立待排期记录，不计 M1 失败；Win 关闭未停 B worker 并入 M4。
- **实际链路**：开发机隔离临时 worktree（detached `e516c7ee`，`C:\Temp\pilotstd-m1-win-20261228`）+ 真实 `main.py` GUI + CUA（授权成功，未降级 pytest-qt）；导入 S08/S12 冻结副本→扫描 2/2→未查询直接归档→“已归档 2 个文件，跳过 0 个”→入队 2→2/2 `COMPLETED/B/INDEXED`、attempt=1；`archive_pdf_text_index=11` 行（S12 6 + S08 5）/3,911 字符；`file_index=2`、lineage=2；目标 SHA 与冻结原件一致；inbox 清空；等待终态后关闭，无 PENDING/PROCESSING；退出码 0。
- **聚合搜索/快捷键**：工具栏“聚合搜索”与“工具→聚合搜索”存在；窗口仅有“合并结果/站点明细”，无本地命中区/`search_local_pdf_text` 接线/打开 PDF 回调；全仓无 `QShortcut/QKeySequence/setShortcut`；输入框 Enter 仅触发外部搜索；**未发现已绑定快捷键**。缺口记入 `docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`（待排期、不计失败）。
- **测试/门禁**：生产代码零改动；`tests/unit/archive_pdf` 99 + `tests/test_query_aggregate_local.py` 5 = 104 passed；`check_all.sh --fast --guards --ci` exit 0（仅 2 条既有 LANG）。
- **残余**：Win 本地命中/打开 PDF 与快捷键待排期；`atexit` LogHandler `RuntimeError` 为既有 PyQt 噪声（退出码 0）。
- **证据**：`m1/m1-win-entry-report.md`、`m1-win-entry-result.json`、`m1-log-excerpt.txt`、`m1/screenshots/`。

## 三、M2 · Web 构建产物验证

- **四件套（`web/`）**：type-check 0、lint 0（0 errors / 393 既有 warnings）、test 0（180 文件/1547 例）、build 0。**关键发现**：既有 `web/dist` 与无 env 构建一致，但 PROD 下因缺 `VITE_SUPERUSER_USERNAME` 触发 G-028 白屏（`web/src/main.ts:114-118`）；CI Docker 构建注入 `superadmin`（`.github/workflows/ci.yml`），按 `CI=1 VITE_SUPERUSER_USERNAME=superadmin` 重建后 dist 树哈希 **`3cc744b5…`**（89 文件/2,750,575 字节；`index.html` SHA `aa8b906e…`）。
- **实例/数据**：临时 worktree（`a3fec5e3`）+ 本机 `uvicorn docker.app:app --host 127.0.0.1 --port 18765`；uvicorn 进程黑洞代理隔离出站；临时 `SUPERUSER=superadmin`、临时口令/JWT、`STANDARD_ROOT=<wt>\m2-library`、`notification.enabled=false`；M1 DB SQLite backup 只读复制 + `m1-library`→`m2-library`，重写 `file_index.file_path` 2 行与 `archive_pdf_lineage.current_path` 2 行；M1 DB SHA 保持 `76903f0d…`；复制后 integrity ok、11 行/3,911 字符、2 作业 `COMPLETED/B/INDEXED`；`/` 与 8 资产哈希 9/9 与 dist 一致；health 200（`schema_version=101`、`version=unknown`）。
- **真实浏览器**：Playwright 1.62.0 + Chromium（headless）真实表单登录→侧边栏进入 `/aggregate`；查询 `管道材料` 5 条（S08）、`公称直径` 6 条（S12）、`ZZZ不存在的检索词` 0 条空态；本地命中区/计数/首卡/页码/`#page=N`/`target=_blank`/`rel=noopener`/空态全部通过；**59/59 断言**。
- **本地 PDF**：点击均新标签打开 `…/api/query/local-pdf/{lineage}#page=4`、无下载；浏览器响应 200/`application/pdf`/`inline`/`no-store`；原始请求 S08 114,268 字节 SHA `c1e75b03…`、S12 156,766 字节 SHA `968c4749…`，与冻结原件一致；PDF viewer 扩展 frame 存在；本地临时截图（含正文、未提交）确认渲染 4/5 页。
- **后置**：临时库 2 作业仍 `COMPLETED/B/INDEXED`、11 行/3,911 字符、`file_index=2`、无 PENDING/PROCESSING；目标 SHA 不变；主工作树/主工作区 `data/` 未写入；`pilotstd/docker/web/scripts` 零改动；端口释放。
- **残余**：本验证不是 Docker/HTTPS/反代/子路径/目标部署/Win/通知/历史回填验证；外部站点被黑洞代理隔离（`items=0`、`sites_ok=6/6` 为应用口径，不评估外部成功率）；浏览器仅阻断 1 个 Google Fonts 请求；控制台 3 条 error（字体 + 未登录 401）；临时库未复制 `.fernet_key`（渠道密文告警、通知关闭）；`original_path_at_ingest` 保留 M1 历史前缀；**建议后续补本地构建文档/脚本固化 `VITE_SUPERUSER_USERNAME`**（未改生产代码/文档）。
- **证据**：`m2/m2-web-report.md`、`m2-build-result.json`、`m2-web-result.json`、`m2-log-excerpt.txt`、`m2-web-e2e.py.txt`、`m2/screenshots/`。

## 四、M3 · FTS 评估

- **语料重建**：冻结 30 样本复制到临时 library（源/副本 SHA 未变）；真实 B（`index_pdf`、真实 RapidOCR、默认配置、逐样本子进程+检查点）30/30 完成，**与已知基线逐项一致**：30 jobs/630 页、28 COMPLETED + 2 PARTIAL、619 页/514,226 字符、`HAS_TEXT=385`/`OCR_REQUIRED=237`/OCR 尝试 237 成功 234 失败 3/空白豁免 8、失败页 S25 p5 + S28 p2/p4（`OCR_EMPTY_UNEXPECTED`）、config `dfeda4fb…`、index_version `b-text-v1:dfeda4fb8c2fe7dc`、`file_index=30`（文件名 seed：16 解析/14 无标准号）；`integrity_check=ok`；墙钟 21m51s、最大 S14 490.17s。
- **方法**：37 条固定查询（中文长词 12/中文短词 6/多词长 5/混合短 3/ASCII 5/通配符转义 3/负例 3；12 条短词回退；3 条负例经 LIKE-exhaustive 0 命中）× 四臂（`LIKE-prod` 生产 160 行窗口 / `LIKE-exhaustive` 无窗口 / `FTS-all` / `FTS-prodlike` 同窗口）× 30x 10 次、10x 5 次、50x 3 次；FTS5 external-content `trigram case_sensitive 0 remove_diacritics 0`；同 `file_index`/评分/排序/limit=20；另 48 例哨兵。合成 10x/50x：300/1,500 文档、6,190/30,950 文本行、硬链接、计数核对通过（**仅趋势，不代表真实库**）。
- **一致性与排序**：FTS-all vs LIKE-exhaustive 三规模 **37/37 集合一致、Top-20 顺序一致**；FTS-prodlike vs LIKE-prod Top-20 **37/37 一致**。哨兵 48/48 通过；唯一系统性差异为 FTS Unicode casefold 宽于 LIKE（`Café/CAFÉ/café/RÉSUMÉ` 4 例）；`remove_diacritics=0`；同页多 `index_version` 旧版本返回为既有行为（两臂一致）。
- **主发现——160 行窗口截断**：`LIKE-prod` 相对 `LIKE-exhaustive`：30x 2/37 查询丢失 213/1,131 页（18.83%）、Top-20 一致 35/37；10x 10/37 丢失 8,330/11,310（73.65%）、平均 Top-20 重叠 0.8257；50x 28/37 丢失 51,470/56,550（**91.02%**）、平均重叠 0.3081、一致 10/37。FTS-prodlike 窗口页数与 LIKE-prod 相同（918/2,980/5,080），**FTS 不修复窗口截断**。
- **时延（e2e p50/p95 ms）**：30x 3.144/22.048 → 1.316/22.219；10x 89.388/113.424 → 10.780/111.912；50x 426.552/445.929 → 39.171/444.534；FTS 路径 50x p50 422.0→26.6ms；12/37 短词回退仍走 LIKE（50x 约 431–457ms，主导 p95）。索引 rebuild 0.194/3.34/19.06s；DB 体积 1.77×/1.94×/1.95×（50x +81.75MB，约 +95%）。
- **结论**：**当前 30 样本规模下不直接采用 FTS**（LIKE 已很快；FTS 不解决主瓶颈窗口截断；短词仍回退；DB 体积约 +95%）；若未来规模/时延成为现实问题，**值得另立实现评估**——须同时评估窗口/去重/排序、短词策略、索引回填/维护/体积、Unicode casefold 策略与真实库/查询日志。**不写 FTS 入契约**；生产代码/schema/依赖零改动。
- **残余**：30 样本非随机；10x/50x 为同文档硬链接复制仅趋势；37 条人工查询、无真实查询日志；单进程 warm cache；50x 仅 3 次重复；FTS 仅 trigram 口径、无 BM25/增量同步/回填/损坏修复；dbstat 未启用（按 VACUUM 后文件大小）；同页多版本旧行问题未修。
- **证据**：`m3/m3-fts-report.md`、`m3-fts-result.json`、`m3-corpus-manifest.json`、`m3-queries.json`、`m3-sentinel-result.json`、`m3-run.log.txt`、`m3/scripts/`。

## 五、M4 · 队列可靠性设计与实现

- **授权范围**：用户明确授权改生产代码；自动重试 3 次/间隔 30/60/120s、lease 1800s/续期 600s、启动回收过期 lease、fencing、Win 关闭停 worker；通知默认复用既有 `archive_failed`，不新增事件/表/接口；PARTIAL 标题显示“归档失败”、Web 铃铛可见性限制作为已知折中；不新增 schema/迁移/配置键。
- **实现**：新增 `b_retry.py`（策略/到期/耗尽/候选/通知触发纯函数）、`b_lease.py`（owner/TTL context、`AttemptFencedError`、`LeaseHeartbeat`、`assert_attempt_active`、`recover_expired_leases`）、`b_attempt.py`（拆分 `begin_attempt` 并写 lease）、`b_notify.py`（`archive_failed` 载荷/发送；仅现有允许键）；修改 `b_repository`（耗尽门禁、fencing、调用 `begin_attempt`）、`b_channel`（`AttemptFencedError` 透传）、`b_queue`（PENDING + 到期 `FAILED/RETRYABLE` 候选、lease/心跳、fenced/通知、summary 增补）、`b_worker`（启动回收、参数透传、幂等停止 5s）；Win `_network_ops` 注入 `notification_mgr.send_event`、`_window_lifecycle._quit_app` 与 `_actions_ops` 备份恢复路径停止 B worker。`docker/app.py`、`b_settings.py`、schema/迁移、web/scripts 未改；Web 复用 Docker 既有 `notify_system` 钩子。G-010 有效行均 <400（`b_channel` 388、`b_repository` 369、`b_queue` 252、`b_worker` 149、`b_retry` 87、`b_lease` 309、`b_attempt` 48、`b_notify` 79、UI 146/194/363）。
- **测试**：新增 21 单测（`test_archive_pdf_b_m4_{retry,lease,notify,host_wiring}.py`：重试/耗尽/候选/通知、lease/心跳/回收/fencing、通知载荷/构建器、Win 宿主接线含真实 worker 线程停止）+ 新增 GUI 真实窗口关闭测试 `test_archive_pdf_m4_shutdown.py`；`tests/unit/archive_pdf + tests/test_query_aggregate_local.py` = **125 passed**（原 104 + 21）；GUI 选中 **10 passed**；ruff 相关文件通过；`check_all.sh --fast --guards --ci` **exit 0**（仅存量 LANG 不阻断警告；首轮门禁暴露的 G-012/G-047/G-050 新增项已修复后通过）。
- **真实临时实例**（`C:\Temp\pilotstd-m4-20261228\`；真实 `Database` + 真实 `start_queue_worker` 线程 + 真实 `index_pdf`；仅 OCR 失败/慢返回故障注入）：**17/17 断言通过**。
  - 重试：attempt1 10:00:00 失败→29s 无新尝试/无通知→attempt2 10:00:30→attempt3 10:01:30→attempt4 10:03:30 最终 `FAILED/NA/FAILED`（`ocr_engine_error/RETRYABLE`、count=4）；仅 1 条 `archive_failed`（`count=1`、`error="job=...; state=FAILED; reason=ocr_engine_error; at=..."`、`standard_number=""`），经真实构建器渲染标题“归档失败”；耗尽后无第 5 次/无重复通知，直接 `index_pdf` 返回 `reused=true`；源 SHA 不变。
  - 启动回收/fencing：旧 attempt `FAILED/lease_expired/RETRYABLE`、job `PENDING` count=2、无通知→worker attempt2 `COMPLETED/B/INDEXED`；无 lease 历史 `PROCESSING` 保持不接管；旧 attempt 伪 `finalize_run` 抛 `AttemptFencedError` 且 job/attempt/文本行/页结果均未被覆盖。
  - 心跳：真实墙钟、TTL=3s、interval=0.15s、慢 OCR；attempt started 14:19:18、首次观察 lease 14:19:21（+3s）、收口 lease 14:19:22（>+3s），worker 停止后不变；`lease_owner` 为 `b-worker:<host>:…`；`COMPLETED`/attempt=1；无通知。
- **残余/限制**：`stop_queue_worker` 只等 5s，mid-OCR 超时后 attempt 留 `PROCESSING`，待 lease 1800s 过期由下次启动回收（不即时释放）；无运行期周期回收/多 worker 协调/强制中断 OCR；无 lease 历史 `PROCESSING` 不自动接管；通知复用 `archive_failed`（PARTIAL 标题“归档失败”；Web 铃铛可见性受既有通知/渠道约束、默认 `notification.enabled=false`、无 outbox/去重/崩溃补发、直接 `index_pdf`/CLI 不通知、未真实配置外部渠道投递）；Win 关闭用 pytest-qt 真实窗口+单测真实 worker 线程验证，**未另用 CUA 桌面复跑 M4**；重试间隔用逻辑时钟、心跳真实墙钟但缩短 TTL；未做管理页面/人工重试 API/观测面板/schema 新列/生产部署；既有同页多 `index_version` 旧版本返回未修。
- **证据**：`m4/m4-queue-reliability-report.md`、`m4-queue-reliability-result.json`、`m4-run.log.txt`、`m4/scripts/m4-real-validate.py.txt`。

## 六、验证与门禁汇总

- **M4 最终回归**：单测 125 passed、GUI 10 passed、ruff 全通过、`check_all.sh --fast --guards --ci` exit 0（存量 LANG 警告不阻断）；G-010/G-012/G-047/G-050/G-064、模块文档同步（ui）通过。M1–M3 各自门禁 exit 0（见阶段报告）。
- **生产代码改动面**：仅 M4 授权改动——修改 `pilotstd/archive_pdf/{b_channel,b_queue,b_repository,b_worker}.py`、新增 `pilotstd/archive_pdf/{b_attempt,b_lease,b_notify,b_retry}.py`、修改 `pilotstd/ui/main_window/{_window_lifecycle.py,parts/_network_ops.py,parts/_actions_ops.py}`；`docker/`、`web/`、`scripts/`、schema/迁移、`b_settings.py` 均未改。
- **版本**：任务包 v1.3、方案 v1.26、契约 v0.7、M1–M4 规格均 v1.1；证据 README、实施日志、测试基线、架构（`architecture.md`、`modules/ui.md`）已同步；主工作区 `D:\PilotStd\docs\plans` 同步本任务文件。
- **未 push/未合并**；未写真实库/真实配置/生产；临时实例保留供复核（不提交）：`C:\Temp\pilotstd-m1-win-20261228`、`C:\Temp\pilotstd-m2-web-20261228`、`C:\Temp\pilotstd-m3-fts-20261228`、`C:\Temp\pilotstd-m4-20261228`；M2 旧 dist 备份 `C:\Temp\m2-dist-preexisting`。

## 七、未关闭事项与建议下一步

1. **条件立项：FTS 与窗口/短词/排序整体方案**——M3 主发现为 160 行窗口截断（50x 丢失 91.02% 候选页）；若真实库规模/查询时延成为现实问题，须连同窗口/去重/排序、短词策略、索引生命周期、Unicode casefold 与真实查询日志另立评估。
2. **条件立项：队列第二版**——运行期周期 lease 回收、多 worker 协调、管理页面/人工重试 API/观测面板、通知 outbox/去重/崩溃补发；无 lease 历史 `PROCESSING` 的清理策略需单独确认。
3. **Win 后续项（2026-12-28 已完成）**：聚合搜索本地正文命中区/打开本地 PDF/`search_local_pdf_text` 接线已完成（方案 v1.27 §5.12；证据 `docs/audits/evidence/2026-12-28-win-aggregate-local-hits/`；提交 `921a1b5c`）；**不新增快捷键**（用户确认）。残余：系统查看器自动跳页不保证、应用内查看器未做、索引覆盖率统计/历史提示为静态文案、打包/多语言/主题/无障碍未验证。
4. **Web 构建文档**：补注/固化 `VITE_SUPERUSER_USERNAME`（CI 口径 `superadmin`）到本地构建文档/脚本；建议单独立项/授权。
5. **历史全文检索回填**、**A 生产写入器许可/选型与全量样本**、**目标部署实例只读盘点与备份/回滚演练**：按任务包/方案 §11 原计划另立阶段；A 仍为 PoC/条件准入。
6. **已知噪声**：Win 退出 `atexit` LogHandler `RuntimeError`（既有 PyQt 噪声，退出码 0）；同页多 `index_version` 旧版本返回（M3 哨兵，既有行为）未修。

## 八、证据索引

- M1：`m1/m1-win-entry-report.md`、`m1/m1-win-entry-result.json`、`m1/m1-log-excerpt.txt`、`m1/screenshots/`
- M2：`m2/m2-web-report.md`、`m2/m2-build-result.json`、`m2/m2-web-result.json`、`m2/m2-log-excerpt.txt`、`m2/m2-web-e2e.py.txt`、`m2/screenshots/`
- M3：`m3/m3-fts-report.md`、`m3/m3-fts-result.json`、`m3/m3-corpus-manifest.json`、`m3/m3-queries.json`、`m3/m3-sentinel-result.json`、`m3/m3-run.log.txt`、`m3/scripts/`
- M4：`m4/m4-queue-reliability-report.md`、`m4/m4-queue-reliability-result.json`、`m4/m4-run.log.txt`、`m4/scripts/m4-real-validate.py.txt`
- 任务文件：`docs/plans/2026-12-27-archive-pdf-mainline-task-package.md` v1.3；`docs/plans/2026-12-27-archive-pdf-double-layer-top-level.md` v1.26；`docs/plans/2026-12-27-archive-pdf-data-model-contract-v0.1.md` v0.7；各执行规格 v1.1。

> 本报告只汇总已实际执行并落盘证据的结果；未验证项均在各阶段“残余”中列明，不写“可能/应该”。主线 M1–M4 至此收口。
