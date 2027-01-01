# 待排期任务记录 · Win 聚合搜索接入本地正文命中与打开 PDF

- 状态：**已完成 + 残余全部闭环（2026-12-29）**；2026-12-28 完成（用户选择推进；不新增快捷键）；原为 M1 方案 A 确认的功能缺口（不计 M1 失败）
- 基线：`e516c7ee`（发现）→ `29a817ed`（实施基线）→ `bfc97e18`（残余清单 v1.1 全部合并门禁）→ `bc9d8a42`（残余收口实现）→ `04308ba1`（修复）→ `a256acd4`（测试）；关联：主线任务包 v1.3（M1–M4 收口）、方案 v1.29（§5.12）、契约 v0.8（§11）、残余清单 v1.2；v1.27/契约 v0.7 为历史口径
- 来源：M1 Win 真实入口自检与只读调研（2026-12-27/28）

## 已确认现状

- Win 聚合搜索入口已存在：工具栏“聚合搜索”按钮 + “工具 → 聚合搜索”菜单项；管理器就绪且 `query.aggregate.enabled=true` 时启用（`pilotstd/ui/main_window/parts/_aggregate_ops.py:20-49`、`_ui_setup_ops.py:176-179,243-248`）。
- 聚合窗口只有“合并结果 / 站点明细”两页签，结果表仅外部站点 7 列；**没有本地正文命中区，没有调用 `search_local_pdf_text`，没有打开本地 PDF 的回调/动作**（`pilotstd/ui/pages/aggregate_search.py:159-160,175-236`；全仓 `pilotstd/ui/**` 无 `local_pdf_hits`/`local-pdf` 调用）。
- 本地正文检索与 `/api/query/local-pdf/{lineage_id}` 当前只接在 Web（`docker/api/query_aggregate.py`、`docker/api/archive_pdf.py`、Vue `AggregateLocalPdfHits.vue`）。
- 快捷键（M1 现场核实，2026-12-28）：当前源码未发现聚合搜索的 `QShortcut`/`QKeySequence`/`setShortcut`；入口为按钮/菜单；工具菜单展开无快捷键标注；窗口内输入框 Enter 触发外部聚合搜索。**未发现已绑定键盘快捷键**；若产品预期有快捷键，需在本任务中确认/补绑。
- M1 证据：`docs/audits/evidence/2026-12-27-archive-pdf-mainline/m1/m1-win-entry-report.md`（窗口截图 `screenshots/m1-03-aggregate-dialog.png`）。
- 窗口内也无“B 作业状态/本地索引覆盖”提示；B worker 启动已有接线，但 Win UI 不展示 B 索引结果。

## 后续建议范围（2026-12-28 已实现；原记录保留如下）

1. Win 聚合窗口新增“本地正文命中”分区，复用后端 `search_local_pdf_text`（只读、当前身份/ACTIVE/本机存在文件；不返回路径/正文全文），字段与 Web 对齐：`lineage_id/standard_number/standard_name/status/page_no/snippet/file_name`。
2. 点击/打开本地 PDF：沿用本地 PDF 打开路由或现有桌面打开方式；需明确是 Web URL 还是桌面文件打开，复用允许根/ACTIVE 校验。
3. 增加本地索引覆盖范围提示（已处理文件/历史未索引）；等待/空/失败状态与外部结果互不阻塞。
4. 复用现有通知/无新增通知结构；不改 schema/契约语义（除非新增打开动作需要）。
5. 测试：Win 对话框本地命中区、打开回调、旧后端无字段兼容、三语 i18n、GUI 回归；真实入口证据。

## 排期与依赖

- 不阻塞 M1（方案 A）/M2/M3/M4；建议在 M4（队列可靠性）后按优先级排期。
- 需要生产 UI/i18n/测试与真实 Win 入口验证；不在 M1 内实施。

## 完成记录（2026-12-28）

- **范围与确认**：用户 2026-12-28 选择推进本项；**不新增快捷键**（入口仍为工具栏按钮/工具菜单，Enter 仅触发搜索）；打开方式为桌面端系统默认 PDF 查看器（Win 无 Web 路由）。
- **实现**：新增 `pilotstd/ui/pages/aggregate_local_pdf.py`（`LocalPdfHitsPanel`、`resolve_local_pdf_path`、`open_local_pdf`）；`pilotstd/ui/workers/aggregate.py` 新增 `LocalPdfSearchWorker`；`pilotstd/ui/pages/aggregate_search.py` 增加第三页签“本地正文命中”并接入开始/停止（G-010 有效行 396→399）；三语 i18n 新增 `aggregate_search.view_local`/`aggregate_search.local.*`。**未改** schema/迁移/接口/事件/配置键/Web/Docker/`archive_pdf` 检索与队列生产逻辑；契约 v0.7 不变。
- **行为**：复用 `search_local_pdf_text` + `search_settings`；本地独立 QThread，外部失败/禁用/装配失败不清空本地，本地失败/空/慢不阻断外部；覆盖提示常驻；等待/空/失败/禁用/不可用/取消状态；命中六列（标准号/文件、名称、状态、页码、片段、文件名）；打开前按 `lineage_id` 校验 ACTIVE/允许根/PDF/存在，失败只给可见提示、不显示路径；页码仅展示，不保证系统查看器自动跳页。
- **测试/门禁**：新增 `tests/gui/test_aggregate_local_pdf.py` 8 例（真实 DB+`index_pdf`、路径校验、状态/缺字段、打开/取消、对话框集成）；相关回归 **69 passed**（基线 61+8）；i18n completeness 8 passed；ruff 通过；`check_all.sh --fast --guards --ci` exit 0；G-010 `aggregate_search.py` 399、`aggregate_local_pdf.py` 351、`workers/aggregate.py` 102。首轮门禁仅 G-012 新面板 `_search()` 缺注释，已补。
- **真实 Win 入口**：临时 worktree `C:\Temp\pilotstd-win-aggregate-20261228`（`29a817ed` + 本次未提交文件副本）+ 复制 M1 库/DB（重写路径）；CUA 真实 `main.py`：`管道材料` 本地 **5 条**、`公称直径` **6 条**、空词 **0 条**（“共 0 条/本地正文未命中”/按钮禁用）；覆盖提示常驻；外部摘要 21/17/2 条（应用口径）不影响本地；点击打开后系统默认查看器 **SumatraPDF** 分别打开 HGT 20646.4-1999 与 GBT 9019-2015（进程命令行核对）；库/DB 未被修改（2 作业仍 COMPLETED、11 行/3,911 字符、PDF SHA 一致）；两轮退出码 0、无残留进程。
- **限制/未验证**：开发机临时实例非打包 exe/目标部署；查看器内部渲染/跳页未验证（CUA 对查看器访问未授权，改用进程命令行核对目标文件）；截图片段列已遮挡（正文/片段不入证据）；外部站点结果不评估正确性；日志存在既有 `atexit` LogHandler `RuntimeError` 与 CUA 交互期间的 `Windows fatal exception: code 0x8001010d`（应用未退出，未定位根因）；快捷键未新增；覆盖提示为静态文案，无索引覆盖率统计。
- **证据/版本**：`docs/audits/evidence/2026-12-28-win-aggregate-local-hits/`（报告/JSON/脱敏日志/截图/README）；实施提交 `921a1b5c`；执行规格 `2026-12-28-archive-pdf-win-aggregate-local-hits-execution-boundary.md` v1.1；方案 v1.27；契约 v0.7 不变；任务包 v1.3 不变。

## 残余项跟踪（2026-12-29）

- 残余/限制清单 **v1.1**：`docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-residual-checklist.md`（P0 无；P1 4 项、P2 10 项、P3 9 项；**全部 23 项均为合并门禁**，不再区分阻塞/非阻塞；按合并前批次 G0/G1/G2/G3 执行；每项含状态/闭环方式/批次/动作/完成标准）。
- **用户 2026-12-29 修正的合并条件**：全部 23 项达到完成标准、相关记录归档、清单回写后方可合并；实施类须完成并归档；决策类（P2-02、P3-02 等）决策落纸即闭环；**P2-06 历史文件全量回填必须实施完成**；任何一项未闭环不得合并。
- 后续按清单逐项跟踪；未达到完成标准不得标记关闭；全部闭环前不得合并。

> 以上“残余项跟踪”为 2026-12-29 收口前状态（清单 v1.1）；全部 23 项已闭环，最终状态见下节与清单 v1.2。

## 2026-12-29 收口记录（23 项全部闭环）

- **结论**：残余 **23 项（P1×4、P2×10、P3×9）全部闭环**——完成标准核对、证据归档、清单 v1.2 回写；逐项核对见 closure report `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-closure-report.md` §3。**未 push、未合并 main、未部署、未写真实库/配置/生产**。
- **提交**：`bc9d8a42`（实现：检索全量候选/最新版本/取消超时、回填 CLI+覆盖率、API 状态、Win/Web 两主标签与本地状态/重试/覆盖率/刷新、i18n、spec 补 prompts）；`04308ba1`（修复：迁移 checksum 源码口径清单、worker `contextvars` 语言上下文、`BaseTable` Tab 顺序、测试）；`a256acd4`（测试：P2-09 新增索引→手动刷新 1 例）；文档随 root 文档收口提交（见 `git log`）。
- **决策 D-01..D-05**（`docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-decisions.md`）：D-01/P2-02 不自带/不内嵌查看器，系统默认查看器；D-02/P3-02 两主标签“外部查询结果 / 本地查询结果”，站点信息为外部结果内二级信息，外部/本地不合并/不统一排序/不高亮；D-03/P3-03 不新增快捷键；D-04/P2-01 不做自动跳页保证（Win 打开文件 + tooltip 三语；Web `#page=N` best-effort）；D-05/P3-01 外部站点仅应用展示口径、正确性/可达性归外部聚合专项。
- **关键实现**：`b_search` 去 160 行窗口、全量流式候选、每页 `indexed_at DESC, id DESC` 最新版本、`cancel_event`/`timeout_seconds`（SQLite progress handler）；新增 `b_coverage.py`；新增 `b_backfill.py` + CLI `archive-pdf-backfill`；API 新增 `stats.local_pdf_state`/`stats.local_pdf_coverage`（旧 `local_pdf_hits` 保留；本地 10s 超时/异常不阻断外部）；Win 两主标签+外站二级（`aggregate_search_tabs.py`）、本地面板刷新/独立取消/重试/覆盖率/tooltip/可访问名称（`aggregate_local_pdf.py` + `aggregate_local_pdf_support.py`）、worker 语言上下文、`BaseTable.setTabKeyNavigation(False)`、`_run_main` P3-04 atexit；Web 两主标签（`AggregateSearchView.vue`/`AggregateExternalResults.vue`/`AggregateLocalPdfHits.vue`）、三语 locale、`stdStatus.ts`、`types/api.ts`；spec 新增 `pilotstd/llm/prompts` 与 `migration_checksums.json`。G-010 最终有效行：`aggregate_search.py` 386、`aggregate_local_pdf.py` 385、`aggregate_local_pdf_support.py` 94、`aggregate_search_tabs.py` 46、`b_search.py` 281、`b_backfill.py` 398、`b_coverage.py` 72（均 <400）。
- **关键验证**：Win CUA `env-backfill30`（`管道材料` 外部 21 条/5/6 站点、本地 5 条、状态“现行”、覆盖率 30/30 份/619 页、刷新保持 5 条且外部未重跑、SumatraPDF 目标文件核对）/`env-synthetic`/`env-empty`/`env-disabled`/`env-outside`，en+暗夜黑、zh_TW+护眼绿，5 个源运行环境退出 `atexit=0`；Win pytest-qt 状态矩阵 9/9、三语×四主题×DPI 36/36、a11y 3/3、P2-04 60/60、覆盖率 SQL 对照、P3-08 tooltip、P2-09 刷新；Web 真实浏览器 5 组 653/653 断言（422/70/62/65/34）、Vitest 184 文件/1580 例、type-check/lint/build 通过；bench 37 查询×30x/10x/50x 候选与 Top-20 均 37/37、50x p50/p95 492.014/769.380ms、短词组 p95 1,083.737ms；P2-06 临时历史库 30/30（28 COMPLETED + 2 PARTIAL、619 行/514,226 字符、复跑 0 候选、源/库 SHA 不变、integrity ok）；P1-01 最终 exe 由 `04308ba1` 重建（路径/SHA/DB 矩阵以更新后的 `p1-01-packaging/README.md` 与 closure report §4.6 为准）。证据：`docs/audits/evidence/2026-12-29-win-local-hits-closure/`（含总索引 README、`win-final/`、`p1-01-packaging/`、`p2-06-backfill/`、`p2-07-states/`、`p2-03-i18n-a11y/`、`p1-03-p2-10/`、`web-parity/`、`web-e2e/` 等）。
- **残余边界（如实披露）**：50x 短词组 p95 略超 1s 目标（<1.5s 上限）；timeout 仅 SQL 阶段强制；Web 刷新/重试重跑整轮外部（无独立本地端点；Win 仅重跑本地）；回填仅临时 30 样本历史库，**生产/真实用户库回填未执行**；旧跨 Python 版本冻结 DB 需同版本 exe 打开一次自愈或重建；CUA 对 SumatraPDF/Edge 授权请求 `APP_ACCESS_TIMED_OUT`（进程命令行 + PDFium 渲染 + Web Chromium 查看器替代；未做应用内查看器、不保证跳页）；屏幕阅读器未测试；UIA `0x8001010d` 环境噪声仍在（P1-04）；外部站点仅应用口径；未做真实生产部署/签名/安装器。
- **发布口径**：当前无聚合搜索快捷键；本地正文检索覆盖已处理及已回填文件、未回填历史文件不出现；打开由系统默认查看器、不保证跳页；本地与外部结果独立；历史库可使用 `archive-pdf-backfill` CLI 只读回填。
- **版本/文档**：方案 v1.29、契约 v0.8（§11）、backlog 本记录、清单 v1.2、closure report、决策记录、证据总索引 README、测试基线、架构（`docs/architecture.md`、`modules/ui.md`）、边界（`08-known-boundaries.md`）、实施日志（`27-implementation-log.md`）。


## 2026-12-30 后续（补测、四项启动事项与两项调研）

- **用户确认**：23/23 闭环；三项补充说明处置口径；四项“现在启动”；两项“调研后确定”；P3-02 未来合并展示须带来源标签、不得无标识混排；P2-06 验收口径（空闲时段/断点续跑/自然记录/不另设抽样与阈值）。见决策记录 v1.2、清单 v1.2 §七。
- **已补测/完成（2026-12-30）**：① 打包 exe GUI 点击级 CUA（审批通过；启动→聚合→本地 5/6/0→打开 PDF→SumatraPDF 页 1/5→4/5→正常退出 exit 0/atexit 0/fatal 0；`win-final/17-*..21b-*`、`win-cua-report.md` §B.1）；② SumatraPDF 与 Edge 实际窗口页 1/5、4/5（`18b/18`、`21b/21`）；③ Windows Narrator 真实朗读（`2026-12-30-screen-reader/`；静态计数/覆盖率未通过朗读、NVDA/JAWS 未测）；④ Web 语言下拉即时生效 + `<html lang>` 同步修复（Vitest 186 文件/1592 tests、真实浏览器 133/133；`2026-12-30-web-locale-live/`）。
- **调研结论（`docs/plans/2026-12-30-archive-pdf-followup-research.md`）**：
  1. 生产/真实用户库全量回填：**主动启动（人工/计划空闲窗口），不部署后自动执行**（当前仅 CLI；无启动/调度/队列自动入口；`b_worker` 只消费 PENDING/重试 job）；如需自动另立任务；生产回填未执行。
  2. 单字高频 FTS 阈值：ACTIVE 已索引文本行 **≥25,000** 或字符 **≥20,000,000**（≈50x 的 80%）；或真实单字 p95 **>1.0s 持续 2 个连续 7 天窗口 / 任一 >1.5s**；或单字 **≥10% / ≥50 次/日**且命中页大（当前无本地 PDF 频率/时延埋点，需先记录）；达到阈值启动 FTS/索引优化**评估**（非自动切换）；30 样本 619 行未触发，50x 合成 30,950 行已触发。
- **仍未完成/边界**：Firefox/Acrobat 等查看器；Narrator 限制；生产真实库回填；FTS 评估实施；Web `document.title` 静态（既有）；`npm run test:native` 既有失败（非四件套）；未 push/合并/部署。


## 2026-12-30 第二轮：FTS 埋点、口径调整与两个遗留项

- **用户指示**：同意补 FTS 运行期埋点（不记录查询原文；Win/Web 来源；独立落盘）；无障碍保持现状；查看器“主流可正常打开即通过”；UIA `0x8001010d` 与 Web 极端 timeout 完成定性与方案；全部处理/更新/归档后再统一考虑合并，此前不合并/发布/影响主分支。
- **已完成（2026-12-30 第二轮，代码 `c193b9ad`）**：
  1. FTS 运行期埋点 + `archive-pdf-search-metrics` 只读判定 CLI；13 字段不含原文/词面/片段/路径；独立 JSONL `data_dir/metrics/local_pdf_search_metrics.jsonl`；Win/Web 来源；阈值操作化（1,000 页命中页 p95 等）；24 项核心测试 + 2 项来源集成测试；定向套件 310 passed；证据 `docs/audits/evidence/2026-12-30-fts-telemetry/`。
  2. 无障碍“保持现状”（D-07）；查看器验收改为主流可打开（D-08）；原 Firefox/Acrobat、NVDA/JAWS 等待办按用户口径关闭/转为已接受边界。
  3. UIA `0x8001010d` 与 Web timeout 定性/影响范围/处置方案（D-09/D-10）；证据 `docs/audits/evidence/2026-12-30-legacy-items/`、分析 `docs/plans/2026-12-30-archive-pdf-legacy-items-analysis.md`。
- **后续触发（非本轮待办）**：真实 7 天查询数据/生产规模积累后按阈值启动 FTS/索引评估；真实 timeout/长延迟触发时另立超时硬化工作包；UIA 出现真实功能影响/无外部 UIA 工具出现时另立 Qt/COM 专项；FTS 评估启动时同步评估超时控制。
- **仍未完成/边界**：生产真实库回填未执行；FTS 未实施；打包 exe 未含新埋点/CLI；UIA/timeout 未代码消除；无自动轮转/清理；无独立 timeout 告警；未 push/合并/部署/写生产；合并仍暂缓。


## 合并后登记（2026-12-30 用户合并批准时明确；不得丢失）

- **1,000 页门槛复评时机**：1,000 页是新增操作化数值、非原研究自然常数；**生产真实库首次全量回填完成后**，按真实命中页分布复评该阈值。任何调整必须显式写入决策/分析/backlog，不静默更改。
- **p95 含全部 outcome 口径复核**：真实数据首次接近时延阈值时，先确认触发来自正常检索变慢，还是 `timeout`/`error`/`cancel` 等长耗时样本抬升 p95；若为后者，应先排查根因，不直接启动 FTS 评估。复核结论写入记录。
- **指标 JSONL 无自动轮转**：append-only 增长为预期边界（个人项目暂不投入轮转/清理），不作为“程序异常”排查；已知边界中已留提示；后续长期运行可按需评估轮转/归档。
- **真实 7 天窗口数据尚未积累**：阈值体系目前是“可用但未验证”，**不得**被引用为“生产已评估为不需要 FTS”；需待真实数据积累后按阈值重新判定。
- 以上为合并后跟踪项，**不阻塞本次合并**；发布/部署/生产回填仍按前置条件暂缓。


## 合并后 CI 修复（2026-12-30）

- 合并 `29242431` push 后 CI 失败项：test-frontend 的 G-064 111 候选；repo-compliance 的合并新增 `.txt` 过程文件黑名单（含历史 archive-pdf 证据）；test-backend 的 host wiring 测试在无 PyQt6 环境收集失败；修复后 test-backend 又暴露 vulture 的 5 处 unused fixture 形参。已补 111 条意图注释（纯注释，未改逻辑、未增豁免/基线）、将 GUI 依赖测试移至 `tests/gui`、CLI 测试改用 `usefixtures`（vulture exit 0、7 passed）、将本轮新增测试日志改名为 `.log`；本地 G-064 0 违规、`check_all` exit 0、定向 310 passed（含移入 GUI 的 4 项）。**合并带入的历史 `.txt` 证据仍在 main；完整 PR/全量合规需维护者决定证据目录豁免或批量改名（本次未改合规白名单/未批量改名）。** 详见实现日志/测试基线 2026-12-30 合并后 CI 修复条目。
- 后续建议（不阻塞本次）：把 G-064 纳入本地 `check_all`/pre-commit，扩展 G-053 对嵌套 tests/unit 的 UI import 守卫；本次未改门禁脚本，避免扩大合并后变更面。
- 发布/部署/生产回填仍暂缓；`D:\PilotStd` 未切换（docs/inventory-v2 有未提交工作），main 为唯一事实来源。


## 合并后跟进执行（2026-12-30 晚，PR）

- **已落盘**：① 证据 `.txt` 定向例外登记 `.github/scripts/repo_compliance_exceptions.txt`（165 精确历史路径；批准人 leanmore、2026-12-30、scope/reason；新增 `.txt` 不在例外）；② 合规脚本精确路径放行 + 元数据/范围/重复校验；③ `version` job 显示名标注 `version (release gate)`；④ 本地 `check_all.sh --guards` 补入 G-064 与入仓合规；⑤ 新增测试锁定 165 条例外边界。
- **工作区**：`D:\PilotStd` 保持 `docs/inventory-v2` 与 40 项未提交不改；新建干净 main worktree **`D:\PilotStd-main`**（不复制、不覆盖）。
- **流程**：后续变更走 PR（本跟进即 PR），不再直推 main；发布门禁保持红；发布/部署/生产回填仍暂缓；进入发布准备时与 exe 重建复验、指标路径、生产回填记录一起规划。
- **合规口径**：增量（PR/push 实际范围）与全量（`7ed26b18..<treated-tip>`）均给出结论；结果见 `docs/testing/testing-baseline.md` 2026-12-30 晚增量。
- **补记（证据完整性）**：本地 G-056 暴露合并带入的 4 个证据 README 死链（引用未入仓 `*.log`）与 telemetry `reports/` 被 `.gitignore` 忽略而漏入仓；已把缺失日志链接改为 `（未入仓）` 并加注、将 CLI 报告迁至 `cli/` 补入并改正脚本/`run-meta.json`；G-056 0 新增死链。此项属合并后证据修补，随 PR 提交。
- **收尾（2026-12-30，用户指示）**：临时 worktree `D:\PilotStd-wt\merge-followups` 已清理——确认分支已合并且无未合并提交（`origin/main..chore/evidence-txt-exception-20261230` 为空），先删除指向 feature worktree 的 `web/node_modules` junction（`rmdir`，目标依赖完好），再 `git worktree remove`；本地与远端分支 `chore/evidence-txt-exception-20261230` 已删除。`D:\PilotStd`（docs/inventory-v2，40 项未提交）与 feature worktree 未动；`D:\PilotStd-main` 为 main 的常规检出。
- **门禁前置提示**：干净 worktree（含 `D:\PilotStd-main`）跑本地门禁前先 `cd web; pnpm install`，或设 `INTENT_TS_PATH` 指向已安装的 `typescript.js`；否则 G-064 Web 扫描与 `vue-tsc` 报缺 TypeScript。已写入 `docs/governance/gates.md` 与 `docs/testing/testing-baseline.md`。


## 发布准备规划原则（2026-12-30 用户指示；发布暂缓中）

- **五件套一次完整 PR**：发布准备窗口开启时，**版本号 bump + CHANGELOG + exe 重建复验 + 便携版指标落盘路径确认 + 生产/真实库全量回填记录归档** 必须作为**一次完整 PR** 一起规划、评审与验证；**不得拆成孤立小任务逐个“修绿”**（尤其不得单独补 VERSION/CHANGELOG 让 CI 变绿）。
- **发布暂缓期间**：`version (release gate)` 失败是预期拦截并保持红；不补版本号、不打 tag、不触发 docker/exe/Release；Releases 仍为 `v0.283.0`。
- **exe 重建复验至少覆盖**：指标文件真实生成；CLI 只读输出与 `scale.available=false` 分支；原 selfcheck 与 `--cli` exit 0；DB 矩阵不回退。
- **便携版指标落盘路径**：确认实际落盘路径，并给出用户可见的位置说明。
- **生产/真实库全量回填**：备份 → `--dry-run` → 空闲窗口运行 → 失败页与完整性核对 → 复跑核对，记录归档。
- **窗口时机**：何时开启、是否结合下一轮功能迭代一起做，由用户按节奏决定；开启时即按上述五件套一次 PR 走流程（用户 2026-12-30 指示）。
- **当前状态（2026-12-30）**：未重建 exe、未发布、未部署、未写生产库/真实配置、未执行生产回填。
- **2027-01-01 用户决定（发布准备窗口）**：生产/真实库全量回填**待 v0.284.0 部署后再执行**（不在本次发布准备 PR 中执行）；执行仍需按“备份 → `--dry-run` → 空闲窗口运行 → 失败页与完整性核对 → 复跑核对”留档，生产写库前需生产窗口授权。
