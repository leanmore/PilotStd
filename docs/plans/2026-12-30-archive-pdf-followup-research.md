# 2026-12-30 后续调研结论：生产回填启动方式 & 单字高频查询 FTS 启动阈值

- 依据：用户 2026-12-30 回复 §七“需进一步调研后确定的事项”：
  1. 生产 / 真实用户库全量回填：是否在生产部署完成后自动执行，还是需要主动启动，需通过调研代码后确定，不做推测性结论；
  2. 单字高频查询的 FTS 优化启动阈值：目前尚未确定明确的量化阈值，需通过调研代码与现有记录后确定，确定后做好记录并落盘。
- 工作树：`D:\PilotStd-wt\archive-pdf-model`，HEAD `00beaa0c`（2026-12-29 收口）；无生产库/真实配置访问；以下结论只基于代码与已归档记录，**未执行任何生产回填/生产改动**。
- 结论性质：调研结论 + 可执行阈值/口径；本轮（第一版调研）不新增代码/配置键/调度/接口；如需新增自动回填调度或本地检索埋点，另立任务。
- **2026-12-30 第二轮更新**：用户已同意补 FTS 运行期埋点；运行期埋点与 `archive-pdf-search-metrics` CLI **已实施并归档**（见 §B.5、`docs/plans/2026-12-30-archive-pdf-legacy-items-analysis.md` §3、`docs/audits/evidence/2026-12-30-fts-telemetry/`）。§A 回填结论不变；§B.2/§B.3 保留为当时调研依据，其中“当前无埋点”由 §B.5 取代；**FTS 仍未实施，阈值仍只触发评估**。

## A. 生产 / 真实用户库全量回填：自动执行还是主动启动？

### A.1 代码事实（2026-12-30 核查）

| 检查点 | 代码事实 | 结论 |
|---|---|---|
| 回填入口 | 仅 `pilotstd/cli/commands/archive_pdf.py::cmd_archive_pdf_backfill` 注册的顶层 CLI `archive-pdf-backfill`；实现 `pilotstd/archive_pdf/b_backfill.py::run_backfill/select_candidates` | 只有显式 CLI 调用才运行 |
| Web 启动/调度 | `docker/app.py` 启动只注册既有调度作业（auto_scan/auto_backup/…/legal 等）与 `start_queue_worker`；**没有任何 archive-pdf 回填作业/调用**；`docker/scheduler.py` 无 archive-pdf backfill 任务 | 部署/重启后**不会自动回填** |
| Win 启动/退出 | `pilotstd/ui/main_window/parts/_network_ops.py` 仅 `start_queue_worker`；`_window_lifecycle.py` 停止 worker；无回填调用 | Win 启动也**不会自动回填** |
| B 队列/worker | `b_worker`/`b_queue` 只消费 `archive_pdf_job` 的 PENDING 与到期 RETRYABLE 行；历史未索引文件没有 PENDING job（`archive-pdf-backfill` 才按候选口径选出并建 job/索引） | 仅靠既有队列/worker **不会**覆盖历史未索引文件 |
| 配置键 | `archive_pdf.queue.*`/`archive_pdf.search.*` 等无“自动回填/启动回填”开关 | 无自动触发配置 |
| 限速/断点/记录 | `--batch-size`（默认 10）、`--min-interval-seconds`（默认 0.5）、`--limit`、`--state-file`（默认 `<db>.backfill-state.json`）、`--fresh`、`--dry-run`、`--report`；退出码 0/1/2（2=中断可续跑）；报告含候选/排除、逐条状态/耗时/失败原因/失败页 | 支持**空闲窗口人工运行**、断点续跑与自然记录（符合用户 2026-12-30 P2-06 验收口径） |

- 补充：CLI 的“空闲时段”由操作者选择窗口；代码提供串行限速与批次，**没有“主机空闲检测/自动暂停”**；不另设抽样/阈值（用户口径）——回填按候选全集处理，`PARTIAL` 且有文本行视为已覆盖，失败页保留 B 既有语义。

### A.2 结论与执行口径

- **结论：生产 / 真实用户库全量回填采用“主动启动（人工/计划窗口）”，不在生产部署完成后自动执行。** 当前代码没有自动入口；且全量回填为 OCR 重任务（临时 30 样本库实测 1,575.428s；真实库可能更久），应在**主机空闲时段**、备份后、按窗口启动；启动后自动落盘 state/报告，支持断点续跑；失败页/失败项逐条记录，不静默。
- **推荐生产执行顺序（本次未执行；生产写需按用户窗口/备份授权）**：
  1. 备份 DB（按既有备份/恢复流程）；
  2. `archive-pdf-backfill --dry-run --report <脱敏报告>` 核对候选/排除与规模（只读、不写 state/索引）；
  3. 空闲窗口运行：`archive-pdf-backfill --batch-size 10 --min-interval-seconds 0.5 --state-file <state> --report <报告>`（可按窗口用 `--limit` 分批；再次同参数运行自动续跑；`--fresh` 仅重新开始）；
  4. 查看报告/日志：候选覆盖、`COMPLETED/PARTIAL/SKIPPED/FAILED`、失败页/失败原因、`integrity_check`、源 PDF/身份 SHA 不变；有失败项按原因说明/修复后重试（既有 B 语义，不自动重试失败页）；
  5. 回填完成后在本地检索/聚合搜索核对覆盖率与命中；回滚按运行前 DB 备份恢复（无自动删除命令）。
- **若需“部署后自动回填”**：需另立实现任务（调度作业/启动钩子），且必须带维护窗口、备份完成检查、CPU/IO 限速、可暂停/续跑、通知与失败可见；当前不做、不宣称已有。**本轮不新增此功能。**
- 与 P2-06 验收口径对应：空闲时段运行=操作窗口（代码支持批次/限速）；断点续跑=`--state-file`/`--fresh`/退出码 2；自然记录=`--report`/stdout/state/失败页；不另设抽样与指标阈值（按候选全集）。
- 生产/真实用户库全量回填**尚未执行**；本结论为启动方式决策/执行口径，落盘于本文件、方案/清单/边界记录。

## B. 单字高频查询的 FTS 优化启动阈值

### B.1 现有记录（已归档证据，不重跑）

来源：`docs/audits/evidence/2026-12-29-win-local-hits-closure/p1-03-p2-10/p1-03-p2-10-report.md` §3.4/§5、`p1-03-benchmark-result.json`；M3 评估 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m3/`。

| 规模（合成，30 样本基线复制） | 文档/文本行/字符/DB | 单字 `管`(q14) p50/p95 | 单字 `钢`(q13) p50/p95 | 全量 37 条 p95 | 短词组 12 条 p95 |
|---|---|---|---|---|---|
| 30x（=真实 30 样本） | 30 / 619 / 514,226 / 2,949,120 B | 25.897 / 27.928 ms | 26.447 / 32.322 ms | 25.021 ms | 26.542 ms |
| 10x | 300 / 6,190 / 5,142,260 / 18,178,048 B | 200.108 / 214.673 ms | 156.977 / 204.618 ms | 161.209 ms | 200.108 ms |
| 50x | 1,500 / 30,950 / 25,711,300 / 85,880,832 B | **1,083.737 / 1,099.660 ms** | 802.660 / 808.189 ms | 769.380 ms | **1,083.737 ms** |

- 目标：全量 e2e **p95 ≤ 1.0s**、p50 ≤ 0.75s；上限 **p95 ≤ 1.5s**。50x 全量 37 条达标（p95 769.4ms，最大单查询 q14 1.10s）；**50x 短词组 12 条 p95 1,083.7ms 略超 1s 目标、<1.5s 上限**，由 q13/q14 单字高命中主导（q14 在 50x 命中真值页 16,850；q13 9,800）；非短词 25 条 p95 604.5ms。
- P1-03 既有复评阈值：超过约 **30,000 文本行 / 2,500 万字符**（≈50x）或真实日志 p95 持续 >1.5s，则复评并另立 FTS/索引专项（M3 结论：当前 30 样本不采用 FTS；FTS 不解决窗口截断，须与候选/短词/生命周期一起评估；FTS trigram 短词仍回退 LIKE、DB 体积约 +95%）。

### B.2 代码事实（能否用真实运行数据触发？）

- `pilotstd/archive_pdf/b_search.py` 仅在异常/取消/超时时记日志；**不记录成功查询的耗时/词长/频率**。
- `win_query_history`（v94，`pilotstd/query/local_history.py`）只存“用户主动查询”的有效性/名称查询批次快照（inputs/results），**不是本地 PDF 全文检索**，无耗时字段；`record_local_query_history` 仅用于查询汇总入口。
- Web `GET /api/query/aggregate` 不持久化本地检索耗时/查询频率；`stats.local_pdf_state` 只有状态（ok/disabled/unavailable/timeout/error），无时延。
- 结论：**当时（2026-12-30 第一版调研）没有本地 PDF 查询的“真实频率/时延”统计**，因此阈值不能依赖现有运行日志自动触发；需以“规模（可从 DB 计算）+ 基准实测”为主触发，真实时延/频率作为观察项（如下）。**2026-12-30 第二轮已新增运行期埋点与只读判定 CLI（§B.5）；以下 B.2/B.3 作为当时依据保留。**

### B.3 量化启动阈值（2026-12-30 确定，落盘）

> 单字查询定义：规范化后查询词（按现有 `b_search` 全分词口径，空白拆分后）为 **1 个字符**；单字高频=该查询在本地 PDF 检索中有实际使用且命中页数高（`管` 在 50x 命中 16,850 页；`钢` 9,800 页）。

**触发 FTS / 索引优化评估的阈值为以下任一（OR）：**
1. **规模前导阈值（主触发，可直接从 DB 计算）**：当前 ACTIVE/当前身份已索引文本行 **≥ 25,000 行**，**或** 已索引字符 **≥ 20,000,000**（约 50x 实测 30,950 行/25.71M 字符的 80%；50x 单字 q14 p50 1.084s/p95 1.10s 已越过 1s 目标；10x 6,190 行时单字 p95 214.7ms，未触发）。
2. **真实时延阈值（观测触发）**：在真实实例上，单字查询本地检索 **p95 > 1.0s**（目标线）持续 **2 个连续 7 天窗口**，或任意单字查询 **> 1.5s**（硬上限）——需先有轻量时延日志或由用户/运维记录到实际慢查询（当前无自动埋点，见 B.2）。
3. **频率优先级（定性/观察）**：若在真实查询中单字查询占本地 PDF 检索 **≥ 10%**（或 ≥ 50 次/日）且命中页数大，则即使规模触发尚未到，也优先评估（当前无频率埋点；如用户反馈高频使用即记录为触发依据）。

> 2026-12-30 第二轮补充：§B.5 已将上述第 2/3 条操作化为可运行期判定的条件（含样本门槛、“命中页数大”的 1,000 页 p95 定义与窗口口径）；阈值性质不变，仍只启动评估、不自动切换 FTS。

**当前状态**：30 样本（619 行/30 文档）远低于阈值（单字 p95 27.9ms）；50x 合成（30,950 行/1,500 文档）已触发规模前导阈值（单字 q14 p95 1.10s、短词组 p95 1.084s）；真实生产库规模/查询分布未读取，待部署后按 DB 查询行数/字符数核对；达到阈值时启动**FTS/索引优化评估**（不是自动切换 FTS）：
- 评估范围必须含：单字/短词策略（M3：trigram FTS 对短词仍回退 LIKE）、候选/去重/排序（P1-03 已修窗口/最新版）、索引回填/维护/生命周期、DB 体积（M3 30 样本约 +95%）、查询词长/频率、真实查询日志（脱敏）；用同一 37 查询基准 + 真实日志复测，以 p95 ≤1s 目标、≤1.5s 上限与正确性（候选/Top-20 一致）判定；若 FTS 对单字无效，评估其他索引/匹配加速（如更快的 LIKE/前缀/倒排）并给出取舍。
- 未达阈值期间：维持现 LIKE 全量候选+最新版（P1-03 修复）；不因单字边缘延迟自动引入 FTS；真实单字反馈按 B.3 第 2/3 条记录。

### B.4 记录与复评

- 本阈值与“当前无本地 PDF 查询频率/时延埋点”的事实已写入方案 v1.29 后续项、`docs/onboarding/08-known-boundaries.md` 与 `27-implementation-log.md`；达到规模阈值/真实时延触发时另立 FTS/索引优化评估，完成后回写。
- 记录人/日期：root，2026-12-30；依据均为已归档证据与代码核查，未做推测性结论（未知项：真实生产库规模/查询分布——待部署后按 B.3 计算）。

### B.5 运行期埋点与判定工具（2026-12-30 第二轮实施）

用户 2026-12-30 第二轮同意补充运行期埋点，要求最小维度：查询词特征（词长、单字/短词标记，**不记录查询词原文**）、时间戳、检索耗时、命中页/结果规模、检索来源（Windows 本地/Web）；记录落盘并与 `win_query_history`、`b_search` 明确区分。实现：

- **落盘位置**：默认 `host_paths.current().data_dir/metrics/local_pdf_search_metrics.jsonl`（独立 JSONL；Docker 经 `./data:/app/data` 持久化；便携版随既有 `host_paths`）；可用 `PILOTSTD_LOCAL_PDF_SEARCH_METRICS_FILE` 或 CLI `--metrics-file` 覆盖。不是 SQLite 表，不写 `win_query_history` 或业务表；`b_search` 运行日志仍只作排障日志。
- **字段（13 个）**：`schema`、`ts`（带偏移 ISO）、`source`（`win`/`web`）、`query_chars`、`term_count`、`term_lengths`、`is_single_char`、`is_short_word`、`duration_ms`、`matched_pages`、`returned_hits`、`limit`、`outcome`（`ok`/`timeout`/`cancelled`/`error`）。**不接收/不落盘查询原文、词面、片段、标准号、路径或用户标识**；写入函数只接收整数词长/计数。单字=整条查询仅 1 个词且长 1；短词=任一词长 <3（M3 回退口径）。
- **写入与隐私**：`b_search.py::search_local_pdf_text(..., source=...)` 仅在 Win（`source="win"`）/Web（`source="web"`）记录；无来源的测试/基准不记录。同步 best-effort 追加（锁 + flush/fsync）；失败告警不抛、不影响检索；写盘耗时不计入 `duration_ms`。测试统一重定向临时路径。
- **阈值操作化**（补充 B.3，不改变其“启动评估”性质；详见 `2026-12-30-archive-pdf-legacy-items-analysis.md` §3.3）：
  1. 规模：ACTIVE 当前 sha 文本索引行 ≥25,000 或字符 ≥20,000,000（与回填统计口径一致；含任意 `index_version` 行）。
  2. 时延：7 天滚动窗口（当前 `[now-7d, now]`、上一 `[now-14d, now-7d)`，不重叠）；单字查询时延（含全部 outcome 实际耗时）p95 >1,000ms（nearest-rank）且当前/上一窗口各 ≥20 条；或当前窗口任意单字查询 >1,500ms。
  3. 频率：当前窗口单字占比 ≥10%（全部检索 ≥20 条）或单字 ≥50 次/日；**且**“命中页数大”=成功单字查询的命中页 p95 ≥1,000 页且样本 ≥20；当前窗口全部检索/命中页样本各 ≥20。占比/日均含全部 outcome，命中页只统计 ok。1,000 页为本轮操作化定义（30x 单字命中页 196–337、10x 1,960–3,370、50x 9,800–16,850），可按真实分布评审调整但需显式记录。
  4. `--window-days` 默认 7（既定阈值口径）；其他值为探索性分析。任一条件触发 → `triggered=true`、`recommendation=start_fts_evaluation`；仅建议评估，不自动切换 FTS。样本不足/规模不可读写入 `reasons/notes`，不当作已验证不需要 FTS。
- **CLI**：`python -m pilotstd.cli.commands archive-pdf-search-metrics [--metrics-file ...] [--db ...] [--window-days 7] [--format text|json]`；只读 DB/不建库/不创建指标文件；退出码 0=报告生成，1=参数/读取/执行失败；无 DB/缺表仍可做频率/时延判定并标注原因；缺指标文件仅规模可触发。
- **验证与证据**：真实 Web（FastAPI TestClient 真实路由/本地检索/临时 DB，外部替身）1 条 web、真实 Win 默认回调 2 条 win；真实 CLI 未触发；合成连续窗口 p95=1,200ms 触发；合成 25,001 行触发规模且 DB SHA 不变；隐私扫描 PASS。证据 `docs/audits/evidence/2026-12-30-fts-telemetry/`；代码 `c193b9ad`。真实 7 天运行数据/真实生产规模尚未积累；生产回填未执行；打包 exe 尚未含新埋点/CLI。
- 相关未决/后续：不自动轮转/清理；`timeout` 仅作 outcome/耗时记录（未新增独立告警）；FTS 评估、真实生产规模/查询分布核对仍待触发/部署后完成。

## C. 对应用户 2026-12-30 其他确认项的状态（本轮同步）

- **已完成/证据（2026-12-30）**：
  - 打包 exe GUI 点击级 CUA：`cua.getApp(PilotStd.exe)` 审批通过；完成启动→聚合搜索→两主标签→`管道材料` 本地 5/`公称直径` 6/空词 0→打开本地 PDF（SumatraPDF 窗口第 1/5 页→第 4/5 页实际渲染）→正常关闭退出（exit 0、atexit 0、fatal 0）；证据 `win-final/17-exe-local-5-redacted.png`、`18-sumatra-hgt-page4-of5.png`、`18b-…page1-of5.png`、`19-exe-local-6-redacted.png`、`20-exe-empty.png`、`win-cua-report.md` §B.1。
  - SumatraPDF 实际窗口截取/渲染：已完成（见上，18/18b）。
  - 屏幕阅读器真实测试：Windows Narrator 实读（主窗口/工具栏“聚合搜索”按钮+描述、对话框/输入框、外部/本地主标签、本地表首行首列/行列数、刷新/打开按钮+tooltip 描述）；语音回顾截图 `2026-12-30-screen-reader/narrator-speech-recap-local-results.png`；限制见该目录 README。
  - Web 语言下拉即时生效 + `<html lang>` 同步：**已完成**——`SettingsView.vue` 绑定 emit + `TAB_LABEL_MAP`/tabs computed；`store.locale`→`i18n.global.locale`/`<html lang>`/持久化；`normalizeLocale`；Vitest 186 文件/1592 tests、真实浏览器 133/133（管理员/非管理员/三语无刷新/持久化/`<html lang>`）；证据 `2026-12-30-web-locale-live/`。
- **Edge 实际窗口**：用户确认“已准备好，重试 Edge 授权”后审批通过；已打开目标 PDF 并截图页 1/5、4/5（`win-final/21b/21`）；**已完成**。
- **P3-02 用户补充约束**：若未来因需要必须合并展示，须带来源标签加以区分，不得无标识混排——已写入决策记录 D-02（2026-12-30 追加）。
- **P2-06 验收口径**：空闲时段运行/断点续跑/自然记录/不另设抽样与阈值——已在 A.1/A.2 对照；实现符合；生产回填启动方式结论见 A.2。
