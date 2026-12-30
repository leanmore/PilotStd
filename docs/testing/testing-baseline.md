# Testing Baseline (E2E + Integration)

本文档记录 E2E 和集成测试的覆盖率基线，用于追踪测试质量演进趋势。
仅度量，不设门禁。每季度回顾一次，由团队共识决定是否调整目标。

## 最新基线

| 指标 | 值 | 日期 | Commit |
|------|-----|------|--------|
| E2E 用例数 | 8 | 2026-08-03 | 531668a |
| E2E 耗时 | 3.3s | 2026-08-03 | — |
| Integration 用例数 | 3 | 2026-08-03 | 678b246 |
| Integration 耗时 | 13.3s | 2026-08-03 | — |
| E2E + Integration 合计量 | 11 | 2026-08-03 | — |
| E2E + Integration 总耗时 | 16.0s | 2026-08-03 | — |
| 合计行覆盖率 | **12.4%** | 2026-08-03 | 678b246 |

> **2026-12-21 增量（法规合规 P1-B）**：新增 **2 个测试文件 / 13 例**——
> `tests/unit/legal/test_sync_p1b.py`（同步台账/全量分页/动态 total 备注/暂停续抓/stale running/retry-failed attempts 累加与 last_error 清空/增量只认 completed 水位与 gbrq 透传/reconcile 只补缺失/定时任务开关与 paused 续跑）；
> `tests/cli/test_legal_cli.py`（legal sync/runs parser、legal 参数错 exit 1 不撞 paused=2、runs JSON 临时库）。

> **2026-12-27 增量（归档 PDF B 通道第一实现切片，feat/archive-pdf-model）**：`tests/unit/archive_pdf/` 合计 **72 passed**（原数据模型/ULID 10 例 + 新增 **62 例**）——新增 `test_archive_pdf_b_extract.py`（配置快照/非法阈值、旧混合指纹与既有 `hash_file_content` 一致、正文清理/并集覆盖率、空白 vs 扫描像素、文本/空白/封面/扫描判定、封面 OCR、非空白 OCR 空结果、置信度过滤、无渲染许可不 OCR/不自动豁免空白）、`test_archive_pdf_b_classify.py`（SKIPPED/COMPLETED/PARTIAL/FAILED 与失败分类、渲染权限被拒的跳过/部分完成/永久失败）、`test_archive_pdf_b_channel.py`（文本/扫描/空白/封面 OCR、签名与加密允许/需口令/禁提取/仅提取禁渲染、PARTIAL/重试/OCR 上限/依赖缺失/引擎异常、幂等、血缘冲突、损坏 PDF、日志不泄露 OCR 文本、收口失败回退、完成时间戳）；迁移相关回归 **213 passed**；`check_all.sh --fast --guards --ci` exit 0（72 例阶段）；G-064/G-012/G-047 通过。测试新增逐用例 ULID 单调状态重置，修既有测试顺序依赖（未改产品语义）。证据 `docs/audits/evidence/2026-12-27-archive-pdf-poc/b-channel-slice-*`。

> **2026-12-27 增量（归档 PDF 本地正文检索入口 + 归档后异步队列，feat/archive-pdf-model，v1.20）**：`tests/unit/archive_pdf/` 合计 **94 passed**（新增 **22 例**：`test_archive_pdf_b_settings.py` 配置单源/组装/快照；`test_archive_pdf_b_search.py` 当前身份/去重/通配符/缺失文件/元数据回退/limit/片段；`test_archive_pdf_b_queue.py` PENDING 入队、幂等、limit、源缺失/血缘冲突 SKIPPED、worker 线程消费、归档钩子、未预期异常保留 PENDING）；`tests/test_query_aggregate_local.py` **5 passed**（聚合响应本地命中、外部空结果仍返回、关闭本地检索不阻断外部、本地 PDF 路由字节一致/404/越界拒绝）；`tests/unit/manager/organize/test_organize_handler.py` 新增归档钩子 1 例；Web 新增 `AggregateLocalPdfHits.test.ts` 9 + `AggregateSearchView.localPdfHits.test.ts` 8，全量 vitest **1547 passed**、type-check/lint/build 通过；迁移相关回归 **141 passed**；`check_all.sh --fast --guards --ci` **exit 0**。证据 `docs/audits/evidence/2026-12-27-archive-pdf-poc/retrieval-queue-*`。

> **2026-12-27 增量（归档 PDF 完整归档→入队→worker 端到端验证，feat/archive-pdf-model，v1.21）**：`tests/unit/archive_pdf/` 合计 **95 passed**（新增 **1 例**：`test_archive_pdf_archive_e2e.py` 用真实 `OrganizerService` 搬移、真实 `file_index`、真实 `archive_standards` 归档钩子入队 PENDING、`drain_pending_jobs` 消费与 `search_local_pdf_text` 元数据 join）；所选检索/归档回归 **174 passed**；迁移相关回归 **141 passed**；`check_all.sh --fast --guards --ci` **exit 0**（仅 2 条既有 LANG 警告）。真实验证：临时实例中真实 `StandardManager.scan_directory` + `archive_standards(notify=False)` 搬移 4 份冻结样本 → 自动入队 4 个 PENDING（0 attempt）→ worker 真实 RapidOCR 72.03s 完成 4/4 COMPLETED/B/INDEXED；41 页索引 37、OCR 12、空白豁免 4；检索/聚合/4 个本地 PDF 路由均通过，`file_index` 元数据 join 生效。证据 `docs/audits/evidence/2026-12-27-archive-pdf-poc/archive-e2e-*`。

> **2026-12-27 增量（B 全量 30 样本页型豁免评估，feat/archive-pdf-model，v1.22）**：`tests/unit/archive_pdf/` 合计 **99 passed**（新增 **4 例**：`test_archive_pdf_b_full30_evidence.py` 校验 30 样本/630 页证据契约、B 现行页型/空白规则、候选规则复算与无正文键泄漏；不测试未实现的页型豁免）；`tests/test_query_aggregate_local.py` **5 passed**；所选检索/归档回归 **178 passed**；迁移相关回归 **141 passed**；`check_all.sh --fast --guards --ci` **exit 0**（仅 2 条既有 LANG 警告）。评估结论：30/30 完成；B 28 COMPLETED + 2 PARTIAL；索引 619 页/514,226 字符；候选 179 页全部 OCR 成功并索引，若豁免将移除 154,890 字符（30.12%）且不消除 3 个 SCAN 失败 → 不采纳页型豁免。证据 `docs/audits/evidence/2026-12-27-archive-pdf-poc/b-full-30-*`。

> **2026-12-28 主线 M1 Win 真实入口验证（feat/archive-pdf-model，v1.23，方案 A）**：无生产代码/新增测试；`tests/unit/archive_pdf` **99 passed** + `tests/test_query_aggregate_local.py` **5 passed**（合计 104 passed）；`check_all.sh --fast --guards --ci` **exit 0**（仅 2 条既有 LANG 警告）。真实验证：临时 worktree + CUA `main.py` 导入 S08/S12→扫描 2/2→直接归档 2、跳过 0→入队 2→2/2 COMPLETED/B/INDEXED、索引 11 行/3,911 字符；Win 本地命中/打开 PDF 缺口待排期，快捷键未发现绑定。证据 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m1/`。

> **2026-12-28 主线 M2 Web 构建产物验证（feat/archive-pdf-model，v1.24）**：无生产代码/新增测试；Web 四件套（`web/`，带 `--config.verify-deps-before-run=false`）——type-check 通过、lint **0 errors / 393 既有 warnings**、vitest **180 文件 / 1547 passed**、build 通过；最终构建按 CI Docker 口径 `CI=1 VITE_SUPERUSER_USERNAME=superadmin`，dist 树哈希 `3cc744b5…`（89 文件 / 2,750,575 字节）；既有 dist/无 env 构建 PROD 白屏（G-028）。真实验证：临时 worktree + 本机 `uvicorn docker.app:app`（127.0.0.1:18765）挂载 dist；Playwright Chromium 真实登录→`/aggregate` 本地命中 5/6/0→本地 PDF 新标签（S08/S12 原始字节 SHA 与冻结一致）；59/59 断言；`/` 与 8 资产字节哈希 9/9 匹配。后端 `tests/unit/archive_pdf` **99 passed** + `tests/test_query_aggregate_local.py` **5 passed**（104 passed）；`check_all.sh --fast --guards --ci` **exit 0**（仅 2 条既有 LANG 警告）。证据 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m2/`。

> **2026-12-28 主线 M3 FTS 评估（feat/archive-pdf-model，v1.25）**：无生产代码/新增测试（评估轮；临时 harness/证据脚本归档 `.py.txt`，不改 tests/）；`tests/unit/archive_pdf` **99 passed** + `tests/test_query_aggregate_local.py` **5 passed**（104 passed）；`check_all.sh --fast --guards --ci` **exit 0**（仅 2 条既有 LANG 警告）。评估：30 样本合并临时库真实 B 重建与基线逐项一致（630 页、28 COMPLETED + 2 PARTIAL、619 页/514,226 字符、3 OCR 失败）；37 查询 × 4 臂 × 30x/10x/50x + 10x/50x 合成 + 48 例哨兵；FTS 与 LIKE 集合/Top-20 一致；窗口截断主发现（50x 丢失 91.02% 候选页，Top-20 平均重叠 0.308），FTS 同窗口不修复；FTS 长词加速显著但短词回退仍 LIKE、DB 体积约 +95%；结论：当前规模不直接采用，条件成熟另立实现评估。证据 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m3/`。

> **2026-12-28 主线 M4 队列可靠性（feat/archive-pdf-model，v1.26）**：新增 **4 个单测文件 / 21 例**（`tests/unit/archive_pdf/test_archive_pdf_b_m4_{retry,lease,notify,host_wiring}.py`：重试策略/真实自动重试至耗尽/单次 `archive_failed`/`index_pdf` 耗尽复用、lease 写入/心跳/未到期与无 lease 不回收/耗尽最终失败/fencing、通知载荷与既有构建器、Win 启动注入通知与关闭/恢复停止 worker 含真实 worker 线程）；新增 GUI 真实窗口 `tests/gui/test_archive_pdf_m4_shutdown.py`（`_quit_app` 停 B worker）。`tests/unit/archive_pdf + tests/test_query_aggregate_local.py` = **125 passed**（原 104 + 21）；GUI 选中（`test_archive_pdf_m4_shutdown.py` + `test_coverage_mainwindow.py` + `test_coverage_final2.py::TestInitFinal`）= **10 passed**；ruff 相关文件通过；`check_all.sh --fast --guards --ci` **exit 0**（仅 2 条既有 LANG：`state.py:66`、`root_relocation.py:404`）。真实临时实例 **17/17 断言**（自动重试 10:00:00→10:00:30→10:01:30→10:03:30、仅 1 次通知、耗尽无第 5 次；启动回收 lease→attempt2 完成；无 lease 历史 PROCESSING 不接管；旧 attempt 收口 fenced 未覆盖；真实心跳 lease 前移）；证据 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m4/`。

> **2026-12-28 后续 Win 聚合搜索本地正文命中/打开本地 PDF（feat/archive-pdf-model，v1.27）**：新增 `tests/gui/test_aggregate_local_pdf.py` **8 例**（真实 `Database`+`index_pdf` 文本索引、打开 ACTIVE/允许根/PDF/存在校验、状态/缺字段/打开失败、配置禁用/无 DB/`search_settings` 透传、按钮/双击/默认打开回调、取消迟到丢弃、对话框与外部失败/禁用解耦）；相关回归 `test_aggregate_local_pdf.py`+`test_aggregate_search_dialog.py`+`test_aggregate_entry_closure.py`+`test_aggregate_search_semantics.py`+`test_aggregate_factory.py`+`tests/test_query_aggregate_local.py` = **69 passed**（基线 61+8）；`tests/unit/test_i18n_completeness.py` **8 passed**；ruff 相关文件通过；`check_all.sh --fast --guards --ci` **exit 0**（仅存量不阻断 LANG）。真实 Win 入口（临时 worktree + CUA）：`管道材料` 本地 5 条、`公称直径` 6 条、空词 0 条；覆盖提示/打开按钮/空态正确；SumatraPDF 打开 HGT/GBT 两份 PDF（只读进程命令行核对）；库/DB 未变；证据 `docs/audits/evidence/2026-12-28-win-aggregate-local-hits/`。

> **2026-12-29 增量（归档 PDF Win 本地正文命中残余收口，feat/archive-pdf-model，v1.29）**：Python 较早一次相关套件 **323 passed**（`tests/unit/archive_pdf tests/cli tests/test_query_aggregate_local.py tests/gui/test_aggregate_local_pdf.py ... tests/unit/test_i18n_completeness.py`）；之后新增用例：迁移 checksum **4 例**、worker 超时详情本地化 **1 例**、`BaseTable` Tab 导航 **1 例**、Win 状态矩阵 **10 passed**（9 状态 + P2-09 新增索引→手动刷新 1 例[`a256acd4`]；P2-05 覆盖率 SQL 另 1 例）、i18n/a11y **19 passed**；`tests/unit/archive_pdf tests/cli` **229 passed**（backfill 时）；迁移相关 **47 passed**。Win pytest-qt：P2-07 状态矩阵 **9/9**、P2-03 三语×四主题×DPI **36/36**、a11y **3/3**、P2-04 **20 状态×3 语=60**、P2-05 覆盖率 SQL 对照、P3-08 tooltip、P2-09 刷新 1 例；既有本地/GUI 15 例通过；屏幕阅读器未测试。Web：type-check / lint（0 errors/397 warnings）/ Vitest **184 文件/1580 tests** / build 通过；真实浏览器 e2e **653/653 断言**（main 422、error 70、disabled 62、timeout 65、missing 34）。全量门禁 `check_all.sh --fast --guards --ci` 最终重跑；**最终精确计数与门禁项数/结果以 closure report §6 与最终日志为准**（本轮口径 49 项）。证据 `docs/audits/evidence/2026-12-29-win-local-hits-closure/`、closure report、清单 v1.2；未 push/合并/部署。

> **2026-12-22 增量（法规合规 v6.4 P1 修正）**：新增 **1 个测试文件 / 14 例**——`tests/unit/legal/test_freshness_v64.py`（v97 schema/幂等、state_generation 同变更、双见证窗口、degraded 宽限与旧代 stale、pending_healthy flips、使用层四闸与 coverage_annotation、断供、持久化 generation 刷新、增量基线拒绝、reconcile sxx 3→1 漂移/null-safe、detail 队列优先级与 10% 配额、抽样不污染 detail/evidence、滚动 4 周抽样判定、mode×task_state×sxx-null×见证×generation property 矩阵）。

> **2026-12-22 增量（法规合规 v6.4 P1 运行期补齐）**：新增 **3 个测试文件 / 17 例**——
> `tests/unit/legal/test_runtime_v64.py`（预算原子占用/多源分配、307 连续熔断与不自动 resume、full 后 fill→sxx 追平与增量阻断、reconcile 漂移率≥5% 自动 degraded、stale reconcile 告警与熔断抑制、sxx=4 next_check、degraded 停 sxx 比对、采集器共享日预算）；
> `tests/unit/legal/test_detail_recheck_v64.py`（统一 detail worker：sxx=4 到期转现行、漂移确认清待核/coverage、坏档不伪造成功、抽样只写 last_sampled_at、basis_gate 单快照读与 generation stale 拒放）；
> `tests/unit/legal/test_lifecycle_v64.py`（分层抽样/池不足退化、4 周滚动 degraded→pending_healthy→healthy、flip 逐文档、宽限上界告警、pending 回流、expected_type/喂养活性全枚举）。

> **2026-12-21 增量（法规合规 P1-A）**：新增 **4 个测试文件 / 30 例**——
> `tests/unit/legal/test_normalization.py`、`test_docx_clauses.py`、`test_flk_client.py`、`test_legal_collector_sqlite.py`
> （状态映射/高亮清洗/版本当前版；真实 DOCX 解析续段/表格/回退；httpx.MockTransport 客户端与瞬态/协议错；
> 真实 Database 迁移/采集器/快照/307 重试/对象路径不一致/日配额）；另 `tests/test_gate_ast_refactors.py` 两处 schema
> 计数断言改为由 `real_schema` 动态推导（不再写死旧值）。证据见 `docs/audits/evidence/2026-12-21-legal-p1a/`。

> **2026-12-20 增量（Win 收尾 0.276.0）**：新增/迁移 **29 例**（PyQt 用例折入既有 GUI 文件）——
> `tests/test_db_migration_lock_advisory.py`（4：同进程线程互斥/权限超时/释放幂等、真跨进程>30s慢迁移与kill接管）、
> `tests/test_win_announcement_source.py`（6：四组合纯策略、Web批次中止清空、11不读本机、中途断整批降级/失败、00/10/01/从未采集、缓存双堵）、
> `tests/unit/ui/test_announcement_auto.py`（4：启动+每小时、关闭不抓/退出停、手动后台单飞、改早一次回填）、
> `tests/gui/test_main_window_core.py` 追加（1：三语来源+更新时间/Web未配置）、
> `tests/gui/test_worker_lifecycle.py` 追加（3：缺名称点是仅查询/补名后再规范化/点否原流程）、
> `web/src/utils/passwordPolicy.test.ts`（6：前后端同序规则+三语提示）。
> `tests/gui/test_main_window_core.py` 追加（1：真实toolbar同机compact/regular sizeHint对比+10按钮几何在viewport内+三语实时重排）。
> `tests/test_check_g_065_ui_test_imports.py`（4：G-065反例未守卫/正例守卫/晚守卫/仓库零违规）。
> 既有增补：TEST-01终态waitUntil；OBS-01..07/设置/下载/重试/注册/查询旧测按批准新语义更新（未放宽断言）。

> **2026-12-15 增量（0.275.0）**：新增 **4 个后端测试文件 / 16 例**——
> `tests/test_announcement_wps_expiry_20261215.py`（5：WPS 日期修饰词/名称清理/写入层/2026年第49号夹具）、
> `tests/test_announcement_reparse_op_20261215.py`（3：dry-run 候选/先导出再 reparse/注册）、
> `tests/test_announcement_local_aggregate_20261215.py`（2：本地公告查询/外部全失败保留本地聚合）、
> `tests/test_settings_scope_gate.py`（6：scope/consumer、Web 无 client、consumer grep 与反例）；
> Web 新增 `web/src/views/AggregateSearchView.actions.test.ts`（1：收藏可点可取消、下载走 postDownload）。

> **2026-12-15 增量（0.274.22）**：新增 **1 个测试文件 / 10 例**——
> `tests/test_guard_checks_027422.py`（隔离区/附件一致性/目录环比/备份年龄/缓存过期/外部终态、
> custom raw_dir、LIKE 通配符回归、汇总与 run_reconcile 集成）；既有增补：`test_ci_workflow_contract.py` +2（bumped 门禁与
> version outputs）、`test_backup_restore_p224.py` +1（应用 `_schema_version` 不匹配拒绝）、
> `test_retention_groups_027421.py` +1（隔离区只读文件清除后删除）、
> `test_monitor_data_reconcile.py` 断言 API 返回 `guard_checks`。

> **2026-12-14 增量（0.274.21）**：新增 **9 个测试文件 / 64 例**——
> `tests/test_backup_restore_p224.py`（6：预检/恢复/回滚/审计/令牌）、
> `tests/test_api_backup_restore_p224.py`（2：真实路由/非 admin 403）、
> `tests/test_p1_11_validate_paths_audit.py`（4：逐行审计/审计失败/单行失败/mass 保护）、
> `tests/test_retention_groups_027421.py`（8：隔离区/指标/批次/附件/审计失败）、
> `tests/test_root_relocation_classify_027421.py`（16：规则矩阵+双账 apply/rollback）、
> `tests/test_root_dirs_init_027421.py`（2：建目录幂等/审计）、
> `tests/test_attachment_backfill_op_027421.py`（1：dry-run/apply 分布）、
> `tests/test_retire_ast_whitelist_027421.py`（1：白名单理由）、
> `tests/unit/core/test_path_rules.py`（24：合法目录/越界拒绝）；
> 既有增补：`TaskView.test.ts` +3（停止/继续/分页，12 例）、`test_backup_drill.py` +1
> （standards 空 code/name 不判损坏）、`test_q5_root_relocation.py` 改判图号/过程稿目标、
> `test_maintenance_ops.py` / `test_capability_book_apply.py` 注册表含两个新 op。

> **2026-12-13 增量（0.274.16 隔离区不登记）**：新增 **1 个测试文件 / 2 例**——
> `tests/test_v4_quarantine_registration.py`（启动对账清理 `_quarantine` 历史
> `file_index` 行并留 `QUARANTINE_INDEX_REMOVED` 审计且幂等；`root_consistency._replace`
> 删除已有隔离行）；既有增补 `test_archive_pipeline_v2_reconcile.py`（1 例：
> target + `_quarantine` 不算库内重复，checked 只算库内）。
> 同批 `test_q5_hash_trust.py` 增 1 例：默认全量分页，3 条目标在 `limit=2` 窗口外仍报全 3。

> **2026-12-12 增量（写侧一致性 0.274.15）**：新增 **1 个测试文件 / 5 例**——
> `tests/test_q5_write_consistency.py`（站点审计、通知清理审计、缺件清理审计、
> 公告三写事务回滚、dedup 隔离+审计）；更新 `TestDedupStandard` 3 例。

> **2026-12-11 增量（一致性收口 0.274.13）**：新增 **3 个测试文件 / 5 例**——
> `test_q5_drawing_number_parser.py`（40 图号+正常标准+T 映射）、
> `test_q5_root_consistency.py`（replace+rename apply/rollback）、
> `test_api_maintenance_ops.py` 副本库 HTTP 端到端 apply20/rollback20/replace1/rename1。

> **2026-12-11 增量（归位回滚 0.274.11）**：新增 **1 个测试文件 / 3 例**——
> `tests/test_q5_root_rollback.py`（单条回滚两本账、整批 20 条回滚、重复回滚幂等）。

> **2026-12-10 增量（账本可信度 0.274.9）**：新增 **4 个测试文件 / 16 例**——
> `tests/test_q5_registration_validity.py`（4 例：三分判活、死账不挡入库、missing 复活、跨账回退）、
> `tests/test_q5_b2_announce_favorite.py`（4 例：公告死账/复活、收藏死账/有效）、
> `tests/test_q5_b3_monitor_metadata.py`（5 例：元数据排除、pending/修复/索引死账、预览路由）、
> `tests/test_q5_root_relocation.py`（5 例：双账归位+回滚、五类判定、moved 崩恢复、
> 图号 parse_misclass、排除词跳过）；
> 既有增补：B1 167 passed、B2 77 passed、B3 38 passed、D 55 passed。

> **2026-12-09 增量（半套机制 B5，v0.274.7）**：新增 **3 个测试文件 / 5 例**——
> `tests/test_half_mechanism_b5_download.py`（2 例：清理保留下载失败行、`download_attempts` 尝试台账）、
> `tests/test_half_mechanism_b5_release.py`（2 例：`RELEASE_UPDATE`、`UPDATE_FAILED` 审计）、
> `tests/gui/test_half_mechanism_b5_win.py`（1 例：Win 更新失败审计）；
> 既有增补：`test_gate_ast_refactors.py`（表 47 / 列 476）。

> **2026-12-09 增量（半套机制 B4，v0.274.6）**：新增 **3 个测试文件 / 4 例**——
> `tests/test_half_mechanism_b4_config.py`（2 例：`meta.config_version` 终态、显式保存审计）、
> `tests/test_half_mechanism_b4_permission.py`（1 例：审计失败计数 + ERROR 日志）、
> `tests/gui/test_half_mechanism_b4_win.py`（1 例：Win 整页保存 `audit=True`）；
> 既有增补：`test_settings_*` 回归 122 passed。

> **2026-12-09 增量（半套机制 B3，v0.274.5）**：新增 **2 个测试文件 / 7 例**——
> `tests/test_half_mechanism_b3_favorite.py`（3 例：异常/正常失败终态与原因码、取消收藏审计）、
> `tests/test_half_mechanism_b3_scheduler.py`（4 例：调度重叠/错过历史、Win 任务超时原因码、
> 任务队列清理与历史清理审计）；既有增补：`test_gate_ast_refactors.py`（列数 469）。

> **2026-12-09 增量（半套机制 B2，v0.274.4）**：新增 **3 个测试文件 / 6 例**——
> `tests/test_half_mechanism_b2_archive.py`（2 例：`pipeline_items` 重启终态、核心归档无 context 审计）、
> `tests/test_half_mechanism_b2_notification.py`（3 例：失败/成功投递态、本地托盘失败原因码）、
> `tests/gui/test_half_mechanism_b2_win.py`（1 例：Win 归档守卫超时）；
> 既有增补：`test_notification_stage2b_wiring.py`（快照补 `reason_code`）、
> 5 个通知/回调测试夹具补 `notification_log.reason_code` 列、`test_gate_ast_refactors.py`（列数 467）。

> **2026-12-09 增量（半套机制 B1，v0.274.3）**：新增 **3 个测试文件 / 9 例**——
> `tests/test_half_mechanism_b1_announce.py`（5 例：手动/定时失败入库 + `reason_code`、
> 成功核销、`fetch_task` 超时终态、Win `announce_stream` 失败登记）、
> `tests/test_half_mechanism_b1_query.py`（3 例：`site_failed` 原因码、批次重启终态、读侧）、
> `tests/gui/test_half_mechanism_b1_win.py`（1 例：Win 公告守卫超时终态）；
> 既有增补：`test_query_result_semantics.py`（原因标签）、`test_persistence.py` /
> `test_group1_announcement_manager.py`（新列夹具）、`test_api_announce_fetch_failures.py`
> （`reason_code` 契约）、`test_archive_pipeline_v2_migration.py`（schema 版本不再写死 85）、
> `unit/query/engine/test_batch_dispatch.py`（批次状态拆模块后的补丁路径）。

> **2026-12-08 增量（归档管道 v2 基线 + 对账 lane）**：新增 **4 个测试文件**——
> `tests/test_archive_pipeline_v2_migration.py`（v85 doc_index/缺件字段）、
> `tests/test_archive_pipeline_v2_registration.py`（标准/doc_index 跨索引互斥）、
> `tests/test_archive_pipeline_v2_external_loop.py`（外部送回终态与审计持久化）、
> `tests/test_archive_pipeline_v2_reconcile.py`（19 例：scan_and_index 补行/路径修复、对账重复/缺件/孤儿
> 三查询、外部孤儿送回+持久防重复、D1 核实顺序/软删审计/30 天清理、每日五数+阈值告警、挂载异常保护、
> watcher 外部/自写 ignore）。全部使用 `tmp_path` 临时库/临时目录，零生产库/零真实文件删除；
> 同时更新 `manager.md`/`monitor.md`/`scan.md` 模块文档与三语文案（3 个新组名键）。

> **2026-12-07 增量（Win 未结事项 #5~#9，未发布 lane）**：新增 **3 个测试文件 / 48 例**，
> 既有文件增补 **约 30 例**——`tests/test_win_capability_book_bootstrap.py`（35 例：Win 场景矩阵、
> Docker/Win 跨实现矩阵、book_version 契约对拍、冻结路径/只读降级、路由 override、main 集成）、
> `tests/test_router_v2_log_path.py`（4 例：开发态仓库 logs、注入数据目录、冻结+只读 exe 回退
> `%APPDATA%` 真实落盘且程序目录零日志、入口注入晚于 import）、`tests/unit/manager/facade/test_watch_archive.py`
> （9 例：环终止/`notify=False`/逐条 reason/异常降级/委托）；既有增补：`tests/test_scan_watcher.py`
> 自动归档 9 例、`tests/test_win_tokens_sync.py` 逐键映射 + legacy 回滚受控 8 例、
> `tests/gui/test_themes.py` 布局令牌 4 例、`tests/test_selfcheck.py` 能力书/尺寸 4 例、
> `tests/unit/manager/facade/test_scan_handler.py` 回调透传/门面注入 2 例、`tests/test_ci_1066_regressions.py`
> 适配新构造器。本批 GUI 全量 **1350 passed**（8m09s）；后端全量 **9424 passed / 21 skipped / 19 failed**
> （19 failed 与 clean baseline `914b3f4c` 同集合：本机 venv 缺依赖等既有环境问题，非本批）；
> `check_all --fast --ci` **57 PASS / 0 FAIL**。

> **2026-12-07 增量（配置与数据进生产，v0.272.0）**：新增 **3 个测试文件 / 75 例**——
> `tests/test_bootstrap_capabilities.py`（29 例：book_version 解析、卷缺失播种、唯一 fail-fast、
> 镜像更新备份+覆盖、镜像 ≤ 卷不动、同版本 hash 不同/版本非法 ERROR 继续用卷、旧卷无版本、
> 实测 JSON 只补不覆盖/冲突保留卷、CLI）、`tests/test_convert_capability_measurements.py`
> （23 例：exact/semi/miss/name 判定、ok=false 警告、时间戳 raw/artifact+elapsed 推导/inferred、
> 禁用 mtime、结构校验、幂等/`--force`/退出码）、`tests/test_api_maintenance_upload.py`
> （23 例：admin+CSRF、run_id 白名单/路径穿越、结构校验、同名同 hash 幂等、不同 hash 409、
> 413、审计行）。并更新 6 个既有测试文件到 a/b 测量字段与新时间契约
> （`test_capability_measurement` / `test_capability_book_apply` / `test_capability_book_writer` /
> `test_check_site_capabilities` / `test_check_adapter_capability_doc` /
> `test_api_health_cache_endpoints`）；本批相关套件 **251 passed**（CI 口径后端全量
> **9087 passed / 23 skipped / 0 failed**，18m54s）。

> **2026-12-06 增量（能力书回写 P0，v0.271.0）**：新增 **4 个测试文件 / 94 例**——
> `tests/test_capability_book_apply.py`（31 例：文件型维护 op 注册/不注册 lifespan、dry-run
> 只读与 diff、apply 文件备份+域审计+热加载+任务历史、令牌一次性/伪造/计划漂移/单飞 409、
> 写失败与 reload 失败自动回滚、API admin+CSRF+新响应字段）、
> `tests/test_capability_book_writer.py`（15 例：真实基线 24 站点逐字节 round-trip/注释顺序/
> 头标记幂等/原子写失败不留 `.tmp`/备份逐字节恢复/ruamel lazy import 边界）、
> `tests/test_capability_measurement.py`（34 例：两轮聚合 6 组合/缺失站点不写/两轮顺序与
> ≥6h 间隔校验/实测 JSON 结构校验/时间字段优先级与文件名兜底）、
> `tests/test_routing_service_cache.py`（13 例：能力书 mtime 重建与未变不重建、force reload、
> 重建失败回退旧对象+ERROR、QuotaManager 站点集对齐、并发重建只构建一次、聚合读取方新鲜度、
> 线程安全配额消费）。均为临时文件 + 隔离 DB，零网络、零生产写入；回归 205 例既有相关套件。

> **2026-12-01 增量（Win B0 热修，v0.249.0）**：新增 **4 个测试文件 / 32 例**——
> GUI 侧 28 例：`tests/gui/test_theme_follow.py`（21 例：主题键映射/控件构造跟随/显式覆盖/
> 切换后新控件与旧控件重套/无字面色值）、`tests/gui/test_archive_receipt_ui.py`（4 例：归档三态统计/
> 任务中心计数/单写点）、`tests/gui/test_download_summary_three_states.py`（3 例：成功/失败/两种跳过分列，
> 全跳过不提示"全部失败"）；后端 4 例：`tests/unit/manager/facade/test_archive_receipt_contract.py`
> （真实 `OrganizerService` + 临时文件端到端回执契约）。
> 另改写：`tests/gui/test_archive_flow_engine.py`（删重复状态映射用例，三态统计）、
> `test_query_flow_engine.py`（+3 表驱动全枚举）、`test_task_center_dialog.py`（+2 归档业务名）、
> `tests/unit/manager/facade/test_download_handler.py`（+3 两种跳过）、`test_auto_handler.py`、
> `tests/test_task.py`。`pytest tests/gui` 全量 **1161 passed（4m40s）**，基线 1133；净增 28 例
> （含删除/改写 5 例后）。相关后端套件（facade/organize/task）全绿。

> **2026-12-02 增量（Win B1 查询语义对齐，v0.250.0）**：新增 **4 个测试文件 / 34 例**——
> `tests/gui/test_query_result_semantics.py`（22 例：四分类标签/共享计数/文案/tooltip/引导/三语键）、
> `tests/gui/test_query_four_kinds_ui.py`（2 例：mock manager 返回 4 类结果 → 表格工作状态/输入形态/
> tooltip + 汇总面板计数/失败原因/名称引导）、
> `tests/gui/test_scan_input_tolerance_and_state.py`（3 例：名称+编号混输单文件扫描、扫描后
> file_index 无记录（BUG-7）、待确认 CSV 容错）、
> `tests/unit/scan/parser/test_tolerant_input.py`（7 例：混输/噪声前缀/纯编号/编号后名称/纯名称）。
> 另扩写：`tests/gui/test_query_flow_engine.py`（+3 四类工作状态/输入形态/名称回显）、
> `tests/gui/test_table.py`（11 列）、`tests/gui/test_query.py`（四分类工作状态断言）、
> `tests/gui/test_coverage_queries.py` / `test_main_window_core.py`（旧 MagicMock 补显式 result_kind）。
> `pytest tests/gui` 全量 **1191 passed**（基线 1161，净 +30 例：4 个新文件 34 例中含 7 例
> 后端解析器用例，不计入 GUI 套件）；相关后端（manager/query-input/parser/scan）全绿。

> **2026-12-02 增量（Win B2 聚合搜索窗口 + 名称入口闭环，v0.253.0）**：新增 **5 个测试文件 /
> 61 例**——`tests/gui/test_aggregate_factory.py`（13 例：便携 config 路径优先级/全部缺失
> 降级/fake 引擎装配真实 `AggregationService`/`max_sites` 配置读取/不 import docker/入口三语键）、
> `tests/gui/test_aggregate_worker.py`（5 例：结果与异常信号/停止后结果丢弃/线程边界/类型契约）、
> `tests/gui/test_aggregate_search_dialog.py`（13 例：七列结果表/站点明细/可下载能力列/
> 三态空结果/部分失败提示/禁用不发起/预填自动检索/`max_sites` 配置/错误态/搜索中关窗）、
> `tests/gui/test_aggregate_search_semantics.py`（21 例：`rank_reason` 三语化/未知键回显/
> 空态归因/能力文案/三语键齐备）、`tests/gui/test_aggregate_entry_closure.py`（9 例：
> 工具栏+菜单入口/配置置灰/入口转发/预填/管理器未就绪保护/B1 名称回调接线/占位回退）；
> 另更新 `test_query_result_semantics.py`、`test_query_four_kinds_ui.py`（占位 → 真实
> 「按名称搜索」按钮）、`test_settings_resilience.py`（设置关闭后刷新聚合入口状态）。
> `pytest tests/gui` 全量 **1252 passed**（基线 1191，净 +61 例）。

> **2026-12-02 增量（Win B0.5 架构底座，v0.251.0）**：新增 **9 个测试文件 / 69 例**——
> GUI 侧 9 例：`tests/gui/test_single_instance.py`（8 例：data 目录 QLockFile 首/次实例、
> 释放后可重取、stale 锁清理、activate 消息触发首实例回调、无 server 时发送失败）、
> `tests/gui/test_settings_data_dir_diag.py`（1 例：设置页数据目录诊断面板存在且字段齐全）。
> 后端 58 例：`tests/test_arch_layers_gate.py`（11 例：仓库正例/各层禁止项/相对导入/基线棘轮）、
> `tests/test_host_paths_port.py`（10 例：PathSet 契约/缓存/注入/重置/Core 消费面）、
> `tests/test_portable_paths.py`（9 例：开发语义/三级探测/全失败 NoWritableDataDir/诊断数据）、
> `tests/test_audit_actor.py`（8 例：actor 注入/显式字段优先/provider 异常不阻断/旧签名/身份探测）、
> `tests/test_dpapi_key.py`（10 例：密文魔数/Windows roundtrip/ctypes 回退/新 key 存储/
> 旧明文升级保留 .bak/模拟非 Windows 明文/解密失败显式报错）、
> `tests/test_notification_aggregator_bridge.py`（7 例：Core 无 Qt import/未注入同步直调/注入延迟执行/
> 桥安装与无事件循环回退）、`tests/test_main_boot_paths.py`（3 例：全失败弹窗返回 1/崩溃日志目录解析）。
> `pytest tests/gui` 基线 1191 之上净增 9 例（新单实例/诊断面板用例）。
> 相关后端门禁子集与 `tests/test_core_config.py`、`tests/unit/core/config` 全绿。

> **2026-12-01 增量（颗粒度批次5收口，v0.245.0）**：后端新增 **4 个测试文件 / 24 例**——
> `tests/test_granularity_batch5_closure.py`（10 例跨模块收口回归：输入形态矩阵/四分类/
> body 契约+失败级别/逐条 partial/管道 partial+reason/聚合能力同源）、
> `tests/unit/manager/test_query_input_contract.py`（3 例：不可解析行不错位/采标跳过不连带/
> 全不可解析）、`tests/test_pending_requery_lines.py`（3 例：N 行⇒N 条/只确认 matched/空结果）、
> `tests/test_notification_log_level_filter.py`（8 例：落库列过滤/缺省不变/非法 422）；
> 既有文件扩充：`tests/test_query_aggregate_api.py` 能力字段 5 例。
> 前端扩充：`web/src/views/AggregateSearchView.test.ts`（+2：内联能力优先/深链）、
> `web/src/views/PendingView.test.ts`（+1：逐行状态）。同批修复上游遗留的
> `tests/unit/manager/organize/test_organizer.py` 顺序敏感断言（0.244 已由集成修复）。
> 相关后端套件回归 **3240 passed / 392 subtests**，Web 四件套全绿。

> **2026-11-25 增量（NEW-44 归零 / PR #27 合并）**——测试规模大幅变化，基线刷新：
>
> | 指标 | 变更前 | 变更后 | 说明 |
> |---|---:|---:|---|
> | 后端全量 | 6740 passed / 12 skipped | **7047 passed / 23 skipped** | 新增深扫/适配器/i18n 用例 |
> | 前端测试文件 | 93 | **149** | NEW-44 补 55 个同名测试文件 |
> | 前端用例 | 925 | **1286** | +344（含 12 个 web 缺陷回归用例） |
> | 前端行覆盖率 | 48.07%（阈值） | **85.98%（实测）**，阈值提到 **85.5** | `vite.config.ts` thresholds 同步收紧（stmts 44.11→83.2 / branch 32.12→75.3 / funcs 23.42→73.2） |
> | G-050 静默吞错基线 | 191 条 | **179 条** | continue/break/debug/return 四档收紧 |
> | G-054 单文件基线 | `taskPipeline.ts` 87.5% | **100%** | 补测后收紧 |
>
> 同批完成：新增 i18n 缺键守卫（`tests/unit/test_i18n_completeness.py`，扫全库 `t("...")` 对三语词典）、
> `tests/unit/core/test_n_plus_one_batching.py`（N+1/目录遍历回归）、
> `tests/unit/query/test_adapter_http_discipline.py`（HTTP 超时/Session 关闭/默认参数）。
> 详见 `docs/plans/2026-11-25-final-debt-inventory.md` 与 `docs/plans/2026-11-25-deep-scan*.md`。

> **2026-11-29 增量（下载能力表，feat/download-capability）**：后端新增 **4 个测试文件 / 58 例**——
> `tests/test_download_capability_migration.py`（三表结构 + seed + 幂等 + 映射快照一致）、
> `tests/test_download_capability_service.py`（resolve 矩阵 / 表缺失兜底 / 缓存 / 批量）、
> `tests/test_download_capability_api.py`（`GET /api/download/capabilities` 契约与参数边界）、
> `tests/test_download_engine_capability.py`（engine 接入后与旧代码分支逐例等价、表异常安全网）；
> 前端新增 2 个测试文件 + 聚合页用例扩充（`web/src/api/downloadCapabilities.test.ts`、
> `web/src/components/DownloadCapabilityTag.test.ts`、`web/src/views/AggregateSearchView.test.ts`，
> 合计 27 例）。同批把 `tests/ops/test_probe_scripts.py::health_routes` 的 schema 默认值改为
> `CURRENT_SCHEMA_VERSION` 动态取值（原先写死 76，每加一版迁移即假失败）。设计见
> `docs/plans/2026-11-29-download-capability-table-design.md`，行为/表结构见
> `docs/reference/download-pipeline.md` §9。

> **2026-11-29 增量（适配器解析契约快照，feat/adapter-contract-snapshots）**：新增 **8 个测试文件**
> / **80 例**——`tests/test_adapter_contract_*.py`（6 站点契约 59 例 + 框架自测 12 例，全离线回放
> 6 站真实响应）与 `tests/ops/test_capture_adapter_fixtures.py`（9 例，抓取脚本离线逻辑）；
> 同批新增 `tests/_adapter_contract.py` 断言工具与 12 份 fixture（6 响应 + 6 元数据），不改既有测试口径。
> 方案与失败信号见 `docs/plans/2026-11-29-adapter-contract-snapshots.md`。

> **2026-11-29 增量（下载失败分类 + 重试队列，feat/download-retry-classification）**：后端新增
> **3 个测试文件 / 53 例**——`tests/test_download_failure_classification.py`（28 例：文案→reason 全矩阵、
> 可重试白名单、退避参数、引擎失败出口打标、未知异常不吞栈、失败分组汇总、三语文案、builder 渲染）、
> `tests/test_download_retry_queue.py`（13 例：mock 时间 30s/2min/10min 退避、到期 drain、终态不超预算、
> 持久化字段、手动重试重置、统计口径）、`tests/test_download_failures_api.py`（12 例：只读统计契约、
> 参数边界、admin 鉴权、写端点审计、结果字段向后兼容）。同批 `tests/test_notification_e2e.py` 的
> `TRIGGER_KEYS` 增加 `failure_groups`。行为/API 见 `docs/reference/download-pipeline.md` 第十节。

> **2026-11-25 批次 9 增量（通知 P0 收口）**：新增 3 个测试文件共 **28 例**——
> `tests/test_notification_tg_markdownv2_link.py`（TG MarkdownV2 链接行转义，内含与实现无关的
> 极简校验器）、`tests/test_notification_wecom_card_contract.py`（企微 `template_card` 官方必填项 /
> `vertical_content_list` ≤4 / `desc` ≤112 / 纯文本无 markdown）、
> `tests/test_notification_aggregate_contract.py`（聚合保留真实 `event_type` / 摘要首行跳过级别前缀 /
> 日志 `level` 口径 / `normalize_failed` 计数一致 / `open_logs` 接线）。
> **后端全量计数未在本批重跑**（本批只跑通知相关子集 1600+ 例），留待下一次基线刷新统一复核。

> **2026-11-13 增量（P3-16 / P2-10 / P2-07）**：新增
> `tests/integration/test_monitor_catchup_e2e.py`（6 例，启动补扫真归档）、
> `tests/test_p2_10_silent_error_triage.py`（3 例）、`tests/test_check_docs_drift_counts.py`（4 例）
> 与 G-013 消息读取 `[WARN]` 用例（1 例）；`pytest` 全量 **6740 passed / 12 skipped**
> （见 `docs/governance/ISSUE_LEDGER.md` P2-10、P3-16）。

> **2026-11-30 增量（下载/归档逐条状态模型，feat/pipeline-item-status）**：后端新增
> **6 个测试文件 / 109 例**——`tests/test_pipeline_item_status.py`（53 例：12 态状态机/阶段映射/
> 批级 partial 矩阵/归档失败 14 类文案矩阵/异常类型优先/通知 error_type 兼容映射/三语原因文案）、
> `tests/test_pipeline_items_store.py`（17 例：v80 迁移幂等/唯一键/阶段历史/原因清空/汇总与分页/
> 读失败降级）、`tests/test_pipeline_items_api.py`（11 例：只读 items 端点契约 404/422/分页/
> 状态分布 + 五阶段写入点 + partial 运行终态 + `/api/tasks` result 字段）、
> `tests/test_archive_failure_types.py`（13 例：归档失败 8 类映射/结构化逐条结果/归档完成载荷
> items+partial）、`tests/test_favorite_stage_machine.py`（4 例：收藏链阶段列迁移回填 +
> download→archive→index→done 写库 + 失败保留最后阶段）、
> `tests/test_download_failure_persist.py`（11 例：失败行 reason_code 落库率 100% 的代码顺序保证，
> D-03 取证子项）。前端新增 3 个测试文件 + 扩充 `DownloadQueue.test.ts`（共 27 例）：
> `web/src/views/TaskView/PipelineItemsTable.test.ts`、`PipelineBatchSummary.test.ts`、
> `web/src/utils/pipelineRunView.test.ts`。同批更新 `tests/fixtures/engine_mock_tree.py` 的
> `favorite_downloads` 表结构（补 v80 三列，Schema 一致性门禁）。行为/API 见
> `docs/reference/download-pipeline.md` §11。

> **2026-12-01 增量（任务/调度链路指标，feat/task-chain-metrics）**：后端新增
> **2 个测试文件**——`tests/test_task_history_partial.py`（v81 迁移与历史行不伪造、
> partial/计数矩阵、自动摘取计数、原因分类/脱敏、结构化 reasons/最近失败原因、
> 两个历史入口口径统一）、`tests/test_pipeline_run_metrics.py`（自动管道创建 run 并记
> 5 阶段指标、Web 逐阶段耗时/计数、run 终态 success/partial/failed/stopped/interrupted、
> 链路只读 API 契约/404/鉴权/limit 校验、复用主线 `pipeline_items` 汇总的 `items_summary`
> 与阶段 `items` 计数）；并更新 `tests/test_monitor_task_runs.py` 的 task-health 断言
> （结构化 reasons）。前端新增 `web/src/components/monitor/PipelineRunsPanel.test.ts`，
> 扩充 `MonitorTasksView.test.ts` / `monitorTasks.test.ts`（链路区块/partial/新 API 契约）。
> 相关回归：monitor/scheduler/task_history/pipeline 套件全绿。

## 核心模块覆盖状态

| 模块 | E2E | Integration | 备注 |
|------|:--:|:--:|------|
| `wechat_ip/detector` | 82% | ❌ | 4 用例，responses mock |
| `wechat_ip/logic` | 0% | ❌ | 纯逻辑，已有单元测试(100%)，此处不计 |
| `wechat_ip/scheduler` | 0% | ❌ | 定时器+浏览器，E2E scope |
| `query/adapters/gongbiaoku` | ✅ | ❌ | 4 用例，respx mock |
| `announcement/ocr/_baidu` | ❌ | ✅ | 3 用例，pytest-httpserver |
| `announcement/ocr/_base` | ❌ | 部分 | OcrResult 模型被 Integrated test 间接覆盖 |
| `query/network` | ❌ | 部分 | safe_raw_get/post 被 Integration monkeypatch 拦截 |

## 未覆盖模块（设计意图）

| 模块 | 原因 |
|------|------|
| `announcement/ocr/_tencent` | HMAC-SHA256 签名，不适合 HTTP mock |
| `announcement/ocr/_aliyun` | 阿里云签名，不适合 HTTP mock |
| `announcement/ocr/OcrScheduler` | 双槽并行+冷却逻辑，需 E2E 集成测试 |
| `download/adapters/openstd_download` | **已实现**（5 步链路 + hcno 搜索页解析，见 `pilotstd/download/adapters/openstd_download.py:175-256`）；单元层已由 `tests/download/adapters/test_openstd_download.py`（43 passed）覆盖，另有 `tests/integration/test_favorite_download_chain_e2e.py` |
| `download/engine` | 多适配器编排，需 E2E 集成测试 |
| `ui/` 全部 | GUI 层，E2E scope |

## 历史趋势

| 日期 | 用例数 | 覆盖率 | 变更说明 |
|------|:--:|:--:|------|
| 2026-08-03 | 11 | 12.4% | 初始基线：detect_ip(4) + gongbiaoku(4) + Baidu OCR(3) |
| 2026-11-13 | +14 | — | P3-16 monitor 启动补扫 e2e(6) + P2-10 triage(3) + G-052 数字校验(4) + G-013 消息告警(1) |
| 2026-11-25 | 后端 7047 / 前端 1286 | 前端 85.98% | NEW-44 归零（前端 +55 文件/+344 例）；12 个 web 缺陷回归；三类深扫守卫测试；覆盖率/G-050/G-054 棘轮收紧 |

## 使用说明

- 手动刷新基线：GitHub Actions → E2E Coverage Baseline → Run workflow
- 下载报告：Actions run → Artifacts → e2e-coverage-html
- 更新本文档：从 e2e-coverage.xml 读取 line-rate

## P4 总结 (2026-08-03)

### 交付成果

| 步骤 | 内容 | 状态 |
|:--:|------|:--:|
| 1 | openstd_download 5 步状态机 | **已实现**（P4 之后落地，详见 [download-pipeline.md](../reference/download-pipeline.md)） |
| 2 | BaiduOcrProvider 集成测试 (3 用例) | ✅ |
| 3 | E2E 覆盖率度量 (workflow + 基线) | ✅ |
| 4 | 性能回归基线 | ⏸️ 延后 P2 |
| 5 | CHANGELOG + integration-guide.md | ✅ |

### 测试矩阵

| 层级 | 目录 | 用例数 | 工具 | 耗时 |
|------|------|:--:|------|------|
| E2E (HTTP mock) | `tests/e2e/` | 8 | responses + respx | 3.3s |
| Integration (状态机) | `tests/integration/` | 3 | pytest-httpserver | 13.3s |
| **合计** | | **11** | | **16.0s** |

### 相关文档

- [E2E 测试指南](e2e-guide.md) — mock 策略 + 用例矩阵
- [集成测试指南](integration-guide.md) — 架构决策 + monkeypatch 模式 + 故障排查
- [CHANGELOG](../../CHANGELOG.md) — v0.91.0 完整变更记录

## 性能回归基线 (Phase 1 A线 · 2026-08-03)

| 指标 | 值 | 备注 |
|------|-----|------|
| `parse_cookie_string` | <0.001ms (n=100) | 纯函数，无需持续监控 |
| `merge_ip_list` | <0.001ms (n=200) | 纯函数，无需持续监控 |
| `parse_app_urls` | <0.001ms (n=200) | 纯函数，无需持续监控 |
| `pdf_gen_100kb` | **1.0ms** median (n=10) | IO 密集锚点 |
| `pdf_gen_800kb` | **2.3ms** median (n=10) | IO 密集锚点 |

> `parse_cookie_string` / `merge_ip_list` / `parse_app_urls` 均为亚毫秒级纯函数，未来无需纳入性能回归监控。

### 刷新 SOP

1. 本地运行 `pytest tests/perf/ -v`
2. 检查 `.perf-baseline.json` 数字是否显著偏离上表
3. 若偏离 >20%，更新本表并附注原因

## E2E 覆盖率设计意图说明

### UI 层排除声明

`pilotstd/ui/*` 全部模块 E2E 覆盖率为 0%，这是**设计意图而非遗漏**：
- GUI 层由手动验收 + Playwright 独立套件守护
- pytest E2E 仅覆盖非 GUI 业务逻辑路径
- 新人请勿将 UI 0% 视为测试缺口

### 分层测试策略备注

| 模块 | E2E 覆盖 | 单元覆盖 | 说明 |
|------|:--:|:--:|------|
| `wechat_ip/logic` | 0% | **100%** | 纯逻辑层，单测已完全守护，E2E 不重复 |
| `wechat_ip/detector` | 82% | — | 主路径 + 降级已由 E2E 守护 |
| `announcement/ocr/_baidu` | 79% | — | Integration 已覆盖两步协议 + 降级 |
| `query/adapters/gongbiaoku` | 部分 | — | HTML 解析主路径已覆盖 |

### 测试数口径（四列，2026-11-15 定死）

| 时点 | collected | passed | subtests | skipped |
|---|---|---|---|---|
| 2026-11-13 `ed8ba431`（复核） | 6344 | 6333 | 401 | 11 |
| 2026-11-17 HEAD（A-47/健康检查/数据卫生） | 6428 | 6407 | 401 | 21 |

- `collected`：pytest 收集用例数（`--collect-only`）；`passed`：用例通过数，**不含** subtests；
  `subtests`：pytest-subtests 子用例通过数（独立一行输出）；`skipped`：跳过数。
- 旧记录 "6740 passed" = **passed + subtests**（6333 + 401 ≈ 6740），属口径混淆；此后一律按四列报数。
- 11-13 → 11-15 的差异：A-37 把网络 e2e 改为显式开启（该文件 13→2 passed、4→15 skipped）；
  A-33 删 10 例；本批新增 A-27.3 9 例、P1 5 例、file_index 保护 8 例、G-052/G-050 若干。

> **2026-11-21 增量（D-2 阶段 1 / A-27 / U-1 / G-02）**：新增测试文件 5 个 ——
> `tests/test_notification_policy_fallback.py`（6 例）、`tests/test_notification_link_level_render.py`（7 例）、
> `tests/test_notification_wechat_test_connection.py`（1 例）、`tests/test_validity_last_status.py`（4 例）、
> `tests/test_batch_result_metrics.py`（3 例），另有 `tests/test_notification_menu_chats.py`、`tests/test_notification_menu_config.py`、
> `tests/test_migrate_superseded_by_direction.py`、`tests/test_api_archive_stats.py` 同期扩充。
> 通知相关套件 `pytest -k "notification or renderer"` 实测 **1276 passed**。

> **2026-11-23 增量（方向 C 批次 3/5/6/7/8）**：新增 10 个 Python 测试文件 + 1 个前端测试文件 ——
> `test_check_g_050_continue_break.py`（4 例）、`test_upload_svg_xss.py`（13 例）、
> `test_db_migration_lock_loop.py`（3 例）、`test_pending_record_no_n_plus_one.py`（4 例）、
> `test_file_index_validate_scandir.py`（6 例）、`test_system_update_nonblocking.py`（4 例）、
> `test_check_g_056_doc_deadlinks.py`（7 例）、`test_resource_leaks.py`（5 例）、
> `test_db_conn_reclaim.py`（6 例）、`test_csp_no_unsafe_eval.py`（3 例）、
> 前端 `web/src/components/__new16_17.test.ts`（8 例）。
> 前端 vitest：**69 files / 680 tests**。
> 测试文件数变化幅度较大，按 CI 严格模式要求在此登记。

> **2026-11-25 增量（批次10 编号识别规则修复）**：新增 4 个 Python 测试文件 + 1 个前端测试文件 ——
> `tests/unit/core/test_std_utils_api_asme_series.py`（33 例）、
> `tests/unit/scan/parser/test_no_year_and_series.py`（30 例）、
> `tests/unit/core/test_std_number_format.py`（52 例）、
> `tests/unit/query/test_query_target_construction.py`（31 例），
> 另有 `tests/query/engine/test_single_v2_route.py` 追加 num_suffix 透传 2 例、
> 既有 `test_scanner.py`/`test_parser.py`/`test_query.py`/`test_bpvc_section_snapshot.py`/
> `test_parser_failure_log.py` 同批更新断言（无年份 ASME B16.5 由拒绝改为解析、匹配通道数 8→9、
> BPVC 变体改为点号写法）。前端新增 `web/src/utils/resolveScanFields.test.ts`（4 例）。
> CI 过滤口径（`--ignore tests/gui/ --ignore tests/test_regression_architecture.py`）
> 实测 `--collect-only`：**7151 tests collected**。
> 测试文件数变化幅度较大，按 CI 严格模式要求在此登记。

> **2026-11-29 增量（备份可恢复性演练，feat(maintenance)）**：新增 3 个测试文件共 35 例——
> `tests/test_backup_drill.py`（正常恢复/损坏备份/缺表/元数据不符/`integrity_check` 失败/抽样空值/
> 恢复失败/报告落盘/生产库与备份零修改/调度注册/三语 i18n，23 例）、
> `tests/test_api_backup_drill.py`（GET 报告 + POST 手动触发 + admin/CSRF/审计/失败 500，6 例）、
> `tests/ops/test_backup_drill_script.py`（`--dry-run` 假备份自检，3 例）。同批更新
> `tests/test_backup_retention.py` / `test_scheduler_extra.py` / `test_p2_10_silent_error_triage.py`
> （保留策略迁移到 `pilotstd/manager/backup_paths.py` 后的导入位置）与 `test_notification_e2e.py`
> （`auto_backup.payload_keys` 增加 `mode`）。测试文件数变化幅度较大，按 CI 严格模式要求在此登记。

> **2026-11-30 增量（查询输入容错 / 结果四分类 / 通知区分，fix(query)）**：新增 6 个测试文件共 66 例——
> `tests/unit/core/test_query_input_parse.py`（29 例：解析矩阵/多行/噪声/非法）、
> `tests/unit/manager/test_query_result_classification.py`（四分类推断 + 引擎兜底 + `BatchQueryStats`）、
> `tests/unit/core/notification/test_query_notification_classification.py`（三分类文案/级别/通知计划路由）、
> `tests/unit/manager/facade/test_query_finalize_notifications.py`（只有 site_failed 发 `query_failed`、
> 全未识别一条引导、未识别不进分类路由）、`tests/integration/test_query_input_e2e.py`（名称+编号混输 →
> 真实 Mock 适配器命中）、`tests/test_docker_api.py` 新增 1 例四分类 API 契约。同批更新
> `tests/test_notification_core.py` / `tests/test_notification_e2e.py::TRIGGER_KEYS` /
> `tests/unit/core/notification/test_message_builders_snapshot.py`（快照与载荷键对齐），并与 0.237.0
> 合并 `tests/test_notification_query_level_text.py` 的级别矩阵（未收录/未识别 warning、站点失败 error、
> pending 不升级）。合跑口径 `tests/test_query*.py tests/test_std*.py tests/test_notification*.py`
> + 新增/通知单元目录：**1590 passed / 392 subtests**。测试文件数变化幅度较大，按 CI 严格模式要求在此登记。

> **2026-12-01 增量（通知硬化：级别/标题/错误脱敏，fix(notification)，v0.242.0）**：后端新增
> **3 个测试文件**——`tests/test_notification_error_redaction.py`（N-05：脱敏函数矩阵 + 四渠道异常
> `last_error`/应用日志无明文 + 落库 INSERT/UPDATE + dispatcher 兜底）、
> `tests/test_notification_level_column.py`（N-01：v79 迁移补列/回填/幂等/缺表 + 完整迁移链 +
> 写路径 + API 列优先/兜底）、`tests/test_notification_level_matrix.py`（N-02/N-04：4 事件 ×
> 无失败/部分/全失败 × level/title + 正文 topN + 规格闭集）；另同步更新
> `tests/test_notification_core.py`、`tests/test_notification_query_level_text.py`、
> `tests/unit/core/notification/test_message_builders_snapshot.py` 的既有陈旧断言
> （有失败仍断言 info / 标题未参数化）。测试文件数变化幅度较大，按 CI 严格模式要求在此登记。

> **2026-12-02 增量（Web 通知颗粒度修复，fix(notification)/fix(scan)，v0.254.0）**：新增 **3 个测试文件**——
> `tests/test_validity_notification_granularity.py`（Defect-1/3/4A：级别矩阵、标题、本轮口径、明细去重保序、
> 名称兜底、聚合后 body 不重复、单轮单条、名称回退链/L2 名称/落库不覆盖）、
> `tests/test_scan_failure_classifier.py`（Defect-2：生产 10 文件表驱动 + 格式不支持/兜底 + 两条扫描路径集成 +
> `failed_files` 契约）、`tests/test_migrate_v82_validity_std_name.py`（v82：列/schema 版本/四源回填/不覆盖/幂等）。
> 同批更新 `tests/test_validity_checker_full.py`（中间进度不再发送、列兼容断言、私有辅助移到
> `validity_checker_support`）、`tests/core/test_validity_move_rollback.py`（并行期辅助新入口）、
> `tests/test_notification_e2e.py`（触发键补 `failed_detail`）、
> `tests/unit/core/notification/test_message_builders_snapshot.py`（本轮文案）。
> 测试文件数变化幅度较大，按 CI 严格模式要求在此登记。

> **2026-12-03 增量（有效性名称回填轮转，fix，v0.261.0）**：新增 **2 个测试文件**——
> `tests/test_migrate_v83_name_backfill_rotation.py`（v83：注册/schema 版本、`name_backfill_attempted_at`
> 可空列、幂等、旧库升级补列、表缺失/PRAGMA 失败降级）、
> `tests/unit/core/test_validity_name_backfill_rotation.py`（真实 SQLite：120 条空名行 50/50/20
> 三轮覆盖不重复、循环后重试、未尝试优先、补名不覆盖人工名、dry_run 不写、失败/不可解析/空号
> 推进 attempted_at）。同批更新 `tests/unit/core/test_validity_name_backfill.py`（两阶段选行 SQL、
> attempted 推进、dry_run 零写、`record_task_outcome` 计数/摘要口径）、
> `tests/test_task_history_partial.py`（`mark_task_counts(summary=...)` 覆盖与异常不掩盖）、
> `tests/test_docker_scheduler.py`（严格守恒计数口径）、
> `tests/test_migrations_latest_schema.py`（v83 列断言）。按 CI 严格模式要求在此登记。

> **2026-12-02 增量（Win B0.6 网络底座，feat(gui)，v0.252.0）**：新增 **8 个测试文件**——
> `tests/unit/core/test_network_errors.py`（错误分类表 + 与下载链 reason 口径对齐）、
> `tests/unit/platform/test_network_state.py`（三态状态机/探测/站点反馈/TTL/订阅/单例）、
> `tests/unit/platform/test_offline_policy.py`（行为矩阵 + 未知输入保守处理）、
> `tests/unit/platform/test_offline_queue.py`（入队/去重/上限/TTL/坏文件/不可写路径）、
> `tests/unit/ui/test_retry_drain.py`（fake timer：启动延迟/离线暂停/恢复补触发/异常兜底/重入）、
> `tests/unit/query/test_stale_cache_engine.py`（在线命中/失败回退/过期标注/force_refresh/无缓存）、
> `tests/unit/query/test_defense_probe_no_docker.py`（AST 无 docker import + provider 注入）、
> `tests/gui/test_network_banner.py`（三态横幅/状态栏/重试/离线排队/恢复）。
> 既有 `tests/query/engine/test_single_v2_route.py`、`tests/test_engine_single.py`、
> `tests/test_defense_probe.py` 全绿；`pytest tests/gui` 基线 **1191 passed** 不回归。

> **2026-12-03 增量（Win 启动崩溃根因修复，fix(packaging)，v0.260.0）**：新增 **5 个测试文件**——
> `tests/test_notification_builder_registry.py`（14 模块稳定契约 / 47 条 builder_ref 0 missing /
> 猴补 importlib 抛异常仍全解析 / 未知 ref 明确异常 / 单事件隔离）、
> `tests/test_notification_builder_isolation.py`（manager `_init_event_builders` 坏 ref 只禁用该事件、
> 不抛异常）、`tests/test_selfcheck.py`（Qt 初始化前返回 / 失败 exit 2 / JSON 报告 / 入口 plumbing）、
> `tests/test_verify_win_bundle.py`（onefile 内嵌 PYZ 14/14 断言工具判定逻辑）、
> `tests/gui/test_core_init_failure.py`（初始化失败弹窗+状态栏+工具栏提示+诊断路径、部分失败能力保留、
> 真实 MainWindow 工具栏可用与 settings_manager 可 import）。
> 同批更新 `tests/test_desktop_packaging_contract.py`（onefile 发布 / SPECPATH / collect 自证 /
> 14 构建器构建期断言 / 关键动态模块清单）、`tests/test_ci_workflow_contract.py` 第 9 节
> （`pip install -e .` / onefile 构建 / PYZ 断言 / selfcheck / zip 根目录单 exe / onedir 仅调试）、
> `tests/test_event_spec.py`（注册表只允许函数级懒 import）。
> 测试文件数变化幅度较大，按 CI 严格模式要求在此登记。

> **2026-12-04 增量（有效性名称回填 found=0 根因修复，fix(core)，v0.262.0）**：新增 **3 个测试文件 / 23 例**——
> `tests/unit/core/test_l2_query_item.py`（14 例：L2 条目 helper 契约 + `_check_l2` mock 捕获入参）、
> `tests/test_docker_name_backfill_trigger.py`（4 例：手动触发委托 `trigger="manual"` / 单飞 /
> 异常释放锁 / 空闲判据）、`tests/test_api_validity_name_backfill_run.py`（5 例：admin+CSRF /
> 非 admin 403 / 缺 CSRF 403 / 无 token 401 / 进行中 `started=false`）。
> 同批扩写 `tests/unit/core/test_validity_name_backfill.py`（fake 引擎改按 raw_code 命中 +2 例回归：
> DB35/T 与 TSG Z 前缀、对照 `GBT` 必 missing 的 found=1 用例）。现有 `_check_l2` / 有效性检查 /
> 回填测试不回归。


> **2026-12-04 增量（标准代号归一/别名层 + 分部回退，feat(core)，v0.265.0）**：新增 **5 个后端测试文件 / 约 50 例**——
> `tests/unit/core/test_std_code_alias.py`（别名表/变体顺序/大小写/空白/全角/脏前缀/分部候选）、
> `tests/unit/query/test_search_strategy_alias_variants.py`（变体追加 + canonical 等值匹配 + GB/T 回归）、
> `tests/unit/query/test_engine_alias_retry.py`（单条 not_found 后别名 ≤2 + 分部 ≤2、网络故障不重试、v2 site_failed 保守分支）、
> `tests/unit/core/test_l2_query_candidates.py`（L2 候选顺序/查到即止/`make_part_lookup`/回填候选顺序）、
> `tests/unit/scan/parser/test_alias_canonical.py`（解析器代号归一 + 扫描匹配候选）。
> 同批扩写 `tests/unit/query/test_query_target_construction.py`（API 别名变体 2 例）与
> `web/src/utils/standardParser.test.ts`（多段前缀/已知别名 canonical 4 例）。
> 相关后端子集（std_utils/l2/backfill/search_strategy/single_v2/stale_cache/query/parser/scanner）全绿；
> 前端四件套（type-check/lint/test 1469/build）全绿；全量后端仅剩 3 个与本批无关的既有环境失败
> （2 个 `*test_ui*` 被官方 glob 排除、1 个 FastAPI 路由环境差异，已在 origin/main worktree 复现）。

> **v0.266.0 适配器能力书 v3（2026-12-04）**：新增 3 个测试文件（`test_check_site_capabilities.py` / `test_check_adapter_capability_doc.py` / `test_adapter_capabilities_v3_compat.py`，共 54 例），测试文件数变化幅度较大，按 CI 严格模式要求在此登记。

> **2026-12-05 增量（名称回填运维收口，fix/feat，v0.267.0，迁移 v84）**：新增 **4 个测试文件 / 约 69 例**——
> `tests/test_manual_backfill_history.py`（8 例：真实后台线程落 `trigger=manual` 行 / cron+manual
> counts 与 summary 同口径 / 写库失败「独立连接 → spool → ERROR」兜底与补写回库 / 线程内失败非静默
> 且缓存标 `history_write_ok=false` / 调度器异常与导入失败补 manual error 行 / API 读取口径）、
> `tests/unit/core/test_validity_part_family.py`（32 例：族名剥离含中英混排与无后缀、`.1` 语义门、
> 命中写族名+`sub_part_inferred`、不可推导不写、`index_missing_part` 进摘要、dry-run 不写、
> 不覆盖人工名称、缺省 source 走旧 SQL）、
> `tests/test_migrate_v84_std_name_source.py`（6 例：注册/可空/幂等/旧库升级/表缺失/PRAGMA 失败）、
> `tests/test_validity_dirty_cleanup_ops.py`（23 例：三类模式只命中 3 条真实脏值、正常标准号零命中、
> apply 只删计划行、自动备份/同事务审计、幂等、plan_stale、事务内冲突回滚、注册可见性）。
> 同批更新 `tests/test_maintenance_ops.py`（op 集合增 `standard_validity_dirty_cleanup`）与
> `tests/unit/core/test_validity_name_backfill.py`（`.1` 有界候选使每行多一次候选查询，调用次数断言
> 随行为更新；为设计性新增，非回归）。

> **2026-12-06 增量（周期任务单飞锁，feat(core)，0.270.1 基线）**：新增 **2 个测试文件 / 20 例**——
> `tests/unit/core/test_task_single_flight.py`（9 例：按 task_name 粒度互斥、不同任务互不阻塞、
> 同线程二次获取失败、并发抢锁恰好一个赢家、跨线程 release 交接、上下文异常释放、未获取即释放
> 抛错、空任务名拒绝）、`tests/test_task_single_flight_runs.py`（11 例：并发 cron 一轮 success
> 一轮 skipped=locked 且任务体只执行一次、不同任务并行、异常后锁释放可再执行、try_observe
> 跳过不执行 body 且落 locked、observe 在 yield 前抛 `TaskSkippedLocked`、真实线程
> cron↔manual 双向互斥、manual+cron 各一条不双写、三语 `task_run.summary.locked`、前端
> `monitor_tasks.run_reason.locked`）。同批更新 `tests/test_docker_name_backfill_trigger.py`
> （手动触发委托断言补 `lock_held=True` 交接契约）。相关既有回归
> `tests/test_manual_backfill_history.py` / `tests/unit/core/test_validity_name_backfill.py` /
> `tests/test_monitor_task_runs.py` / `tests/test_task_history_partial.py` / 维护 op 套件全绿。

> **2026-12-20 WG-01..04 / v0.277.0 增量**：`tests/test_local_announcement_management.py`（6：公告头列表/来源筛选/有效状态、同号多来源详情、标准号收藏幂等与重解析保留、失败筛选与仅resolved不删改、v93升级/回滚/重放、Win reparse委托/缺目标拒绝）；`tests/gui/test_main_window_core.py` 追加（1：真实Dialog列表/收藏/失败标记+worker单飞租约）；原 Docker 附件解析/审计回归53 passed。

> **2026-12-20 WG-06 增量（进行中）**：`tests/test_local_query_history.py` 3 passed：v94迁移/回滚保留旧表、输入/结果JSON快照与仅manual来源、205批只保最新200批；UI记录钩子只挂用户主动QueryWorker，失败仅告警不破坏查询。

> **WG-06 UI补充**：`tests/gui/test_main_window_core.py::test_wg_query_history_dialog_lists_batch_and_keeps_error_results` passed（真实Dialog列表+未收录/站点失败错误原文详情回看）；组合后端3例共4 passed。

> **WG-07增量**：`tests/gui/test_main_window_core.py::test_wg_standard_status_dialog_and_four_bucket_mapper` passed（四桶互斥映射+真实Dialog四卡渲染/4列表列/三语标签）。

> **WG-05增量**：`tests/test_wg05_local_notification.py`4例（仅本地sink单owner兜底/无sink不绕过、desktop成功/失败原因码、关闭只skipped）+既有通知管理回归共33 passed；真实Dialog `test_wg_notification_log_dialog_shows_desktop_success` passed。

> **WG-08增量**：`tests/test_wg08_backup_admin.py`2 passed（受管手动/退出目录与旧根字节不变/唯一命名；真实备份→修改→预检→令牌恢复→数据还原+prerestore安全备份，旧根/路径穿越拒绝）；真实Dialog `test_wg_backup_manager_dialog_creates_managed_backup_and_confirms_restore` passed。

> **2026-12-20 WG批3 / v0.280.0 增量**：`tests/test_wg11_announcement_stats.py`（3：统计四计数/来源/有效解析状态/今日注入/只读；声明实际对账+checked/unchecked；零记录不算差异）；`tests/test_wg10_download_queue.py`（2：仅download、成功/跳过/可重试失败分别、坏JSON保留、全量摘要不随筛选、只读；非字典负载保留）；`tests/test_wg09_dashboard_snapshot.py`（2：消费WG11/10/07/06真口径与全库只读；读取异常不吞成0）。既有GUI文件追加3：WG-11第三tab四卡/覆盖/差异行、WG-10真实队列摘要/筛选/详情/无写按钮、WG-09五区/快捷opener/异常显示破折号与错误；WG-07共享映射旧回归保持green。组合11 passed。

> **2026-12-20 WG批3新exe冒烟**：v0.280.0 Release资产（SHA256 C973CE…28A0）隔离副本启动selfcheck ok/schema94；真实窗口WG-10独立只读队列（全量摘要/失败详情/坏负载保留/无写按钮）、WG-09仪表盘五区+快捷入口打开公告管理、WG-11公告第三tab统计/对账（checked1/unchecked1/mismatch1）。页面本身只读；应用既有启动自动重试给隔离种子新增1条失败记录已在验收页说明。证据 `docs/audits/evidence/2026-12-20-wg-batch3-exe/`。

## 2026-12-23 法规合规 P3 LLM 接口层（feat/legal-p3-llm）

- 新增 `tests/unit/llm/`：契约/provider（base_url 切换、Mock 零网络）、结构化硬校验（verdict×findings 相容、null legal_clause_id 不免快照/引文、终局词只扫 verdict、引文空白规范化逐字子串、非法 corpus）、预算原子预占/双上限/重试各 attempt 记账、缓存键/命中复验、llm_call_log 脱敏、v99 迁移 apply+rollback；`tests/test_secrets_governance.py` 增 LLM api_key 加密/掩码/env/审计、设置 schema password、G-018、G-043；`tests/test_settings_*` 回归。证据见 `docs/audits/evidence/2026-12-23-legal-p3/README.md`。
## 2026-12-23 法规合规 P4 合规审查 MVP（feat/legal-p4-mvp）

- 新增 `tests/unit/compliance/`（迁移 v100、上传/解析、依据闸门/快照、P3 映射/二次核对/人工复核/报告完整性/防泄密、事件/年度）+ `tests/test_compliance_api.py`（真实 FastAPI 路由+AuthMiddleware+CSRF+临时库+真实 DOCX/PDF/TXT 上传→审查→报告→人工复核→审计）；Task0 样例/模板/探针；证据见 `docs/audits/evidence/2026-12-23-legal-p4/README.md`。
## 2026-12-23 法规合规 P5 入口与收尾（feat/legal-p5-entry）

- 新增 Web：`web/src/api/compliance.ts`、`web/src/utils/complianceErrors.ts`、`web/src/views/ComplianceView.vue`、`web/src/components/compliance/*`、三语 locale、router `/compliance`；测试 API/error/ReportPanel/View/router 与全量 Vitest；Playwright `e2e/compliance-review.spec.ts` + `playwright.compliance.config.ts` + `scripts/compliance_e2e_server.py`（真实浏览器完整链路 + disabled/incomplete 截图）；CLI `pilotstd/cli/commands/compliance.py` + `tests/cli/test_compliance_cli.py` + `scripts/compliance_cli_evidence.py`；后端 3 只读 GET + P5 tests；P4 32/综合回归保持。证据见 `docs/audits/evidence/2026-12-23-legal-p5/README.md`。

## 2026-12-23 法规合规 T2 制度 OCR 接通（feat/legal-p5-entry）

- 新增 `tests/unit/compliance/test_p4_ocr.py`（OCR 触发/清理/结构/引文严格性/错误短码/质量闸/服务上传/配置映射）；改 `test_p4_input.py` 扫描件负例为触发 OCR 并断言质量闸；旧实现先红（collection error）→ 实现后 18 passed（`test_p4_ocr` + `test_p4_input`）。
- 真实 OCR 质量证据（非单测）：`docs/audits/evidence/2026-12-23-legal-p5-ocr/run_ocr_benchmark.py` + `ocr-metrics.json` + `ocr-raw.md`/`ocr-cleaned.md`；样本 `tests/fixtures/compliance/policies/scan_policy_sample.pdf`（合成 2 页 300dpi，无文本层，含页眉页脚/附表表格/红色公章）；结构 6/6、引文 6/6、干扰 0、中位 11.74s；`ComplianceService` 真实服务上传 parsed/6 条。
- 回归：P4/P5 合规/OCR/API/CLI 相关测试；无新迁移/设置键/API；详见证据 README。
## 2026-12-27 归档 PDF 数据模型骨架（feat/archive-pdf-model，schema v101）

- 新增 `tests/unit/archive_pdf/test_archive_pdf_model.py`（空库 v101 五表/列/索引/幂等、lineage locator 非身份、job_key 唯一索引、终态合法/非法组合、attempt/page_result 约束、v101 apply+备份恢复回滚旧表不变）与 `tests/unit/archive_pdf/test_archive_pdf_ids_state.py`（ULID 格式/时间前缀/单调/唯一、job_key 派生、合法组合、job/attempt 迁移白名单）；共 10 passed。
- 迁移回归：`tests/test_migrations_latest_schema.py`、`test_migrations_blank_db.py`、`test_migrations_full.py`、`tests/unit/compliance/test_p4_migration.py`、`tests/unit/llm/test_llm_migration.py`、`tests/test_archive_pipeline_v2_migration.py` 合计 145 passed（P4 回滚测试改为直接重放 v100 并在新版本链下断言，旧迁移源码未改）。
- 未验证/不在本批：A/B 处理、OCR、检索接入、真实库/DB 迁移；真实数据未触碰。

## 2026-12-29 Win 聚合搜索本地正文命中残余收口（feat/archive-pdf-model，v1.29）

- Python（相关套件）：较早一次 `tests/unit/archive_pdf tests/cli tests/test_query_aggregate_local.py tests/gui/test_aggregate_local_pdf.py ... tests/unit/test_i18n_completeness.py` **323 passed**；之后新增：迁移 checksum **4 例**、worker 超时详情本地化 **1 例**、`BaseTable` Tab 导航 **1 例**、Win 状态矩阵 **10 passed**（9 状态 + P2-09 新增索引→手动刷新 1 例[`a256acd4`]；P2-05 覆盖率 SQL 另 1 例）、i18n/a11y **19 passed**。`tests/unit/archive_pdf tests/cli` **229 passed**（backfill 时）；迁移相关 **47 passed**；`tests/test_migration_checksum_guard.py` **14 例**。**最终精确计数以 closure report §6 与最终日志为准**。
- Win pytest-qt（`docs/audits/evidence/2026-12-29-win-local-hits-closure/p2-07-states/`、`p2-03-i18n-a11y/`）：P2-07 状态矩阵 9/9（空索引、多页、无元数据长文件名、PARTIAL/FAILED 作业+覆盖率 SQL、禁用、缺失文件、越界、超时重试、通用错误重试）；P2-03 三语×四主题×DPI(default/1.5/2) 36/36（DPI 1.5/2 各 12 passed）；a11y 3/3（strict forward Tab、空格/双击、错误态 retry）；P2-04 20 状态×3 语=60；P2-05 覆盖率 SQL 对照；P3-08 tooltip 通过；P2-09 新增索引→手动刷新 1 例（计入状态矩阵测试文件日志 10 passed）；既有本地/GUI 15 例通过；ruff 通过；屏幕阅读器未测试。
- Web：type-check exit 0；lint 0 errors/397 warnings；Vitest **184 files / 1580 tests passed**；build 通过（`docs/audits/evidence/2026-12-29-win-local-hits-closure/web-parity/`）；真实浏览器（Playwright Chromium，临时回填 30 样本库副本）**653/653 断言**（main 422、error 70、disabled 62、timeout 65、missing 34；`web-e2e/`）；真实 Chromium PDF 查看器 HGT 4/5、GBT 4/6、吊车 11/15。
- 基准/回填/打包：P1-03/P2-10 bench 37 查询×30x/10x/50x 候选与 Top-20 均 37/37，50x p50/p95 492.014/769.380ms、短词组 p95 1,083.737ms、timeout 极小 45/45 触发/p95 52.960ms、cancel 最大中止 2.212ms、哨兵 48/48；P2-06 临时历史库 30/30（28 COMPLETED+2 PARTIAL、619 行/514,226 字符）；P1-01 最终 exe（`04308ba1` 重建）+ DB checksum 矩阵。
- 门禁：全量 `check_all.sh --fast --guards --ci` 最终重跑（root 记录；项数/结果以 closure report §6 与最终日志为准，本轮口径 49 项）；`ruff check`、mypy 见 closure report §6。
- 证据：`docs/audits/evidence/2026-12-29-win-local-hits-closure/`；closure report `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-closure-report.md`；决策记录；清单 v1.2。未 push/合并/部署。


## 2026-12-30 后续增量（授权类补测 / 屏幕阅读器 / Web 语言修复 / 调研，v1.30）

- **授权类补测（Windows 真实桌面 CUA）**：打包 exe（`04308ba1`）GUI 点击级真实入口完成（启动→聚合→本地 5/6/0→打开 PDF→SumatraPDF 页 1/5→4/5→正常退出 exit 0、atexit 0、fatal 0）；SumatraPDF 与 Edge 实际窗口页 1/5、4/5 截图；证据 `docs/audits/evidence/2026-12-29-win-local-hits-closure/win-final/17-*..21b-*`、`win-cua-report.md` §B.1。
- **屏幕阅读器真实测试**：Windows Narrator（zh_CN）真实朗读（非 UIA 推断）；语音回顾截图/转录 `docs/audits/evidence/2026-12-30-screen-reader/`；限制：静态计数/覆盖率未通过朗读、NVDA/JAWS/en/zh_TW 未测、未逐格朗读全部表格/未读片段列。
- **Web 语言修复**：`SettingsView.vue` 绑定 / `store`→`i18n.global.locale` / `<html lang>` 同步 / `normalizeLocale`；四件套：type-check 0、lint 0 errors/397 warnings、Vitest **186 文件/1592 tests passed**、build 通过；真实浏览器（真实 uvicorn+真实 dist+临时数据）**133/133 checks**（管理员/普通用户；en/zh-TW/zh-CN 无刷新切换、`<html lang>`、持久化/刷新保持）；证据 `docs/audits/evidence/2026-12-30-web-locale-live/`；新增 `web/src/stores/app.locale.test.ts`、`web/src/views/SettingsView.locale.test.ts`。
- **调研（无代码变更）**：生产真实库回填**主动启动（不自动）**；单字高频 FTS 阈值：ACTIVE 文本行 ≥25,000 或字符 ≥20,000,000（≈50x 的 80%）/真实单字 p95 >1.0s 持续 2 个连续 7 天窗口或任一 >1.5s/单字 ≥10% 或 ≥50 次/日（需先记录）；见 `docs/plans/2026-12-30-archive-pdf-followup-research.md`。
- 仍待：Firefox/Acrobat 等查看器、NVDA/JAWS、生产真实库回填执行、FTS 评估实施；未 push/合并/部署。


## 2026-12-30 第二轮增量：本地检索埋点/阈值 CLI 与遗留项

- 最终提交代码 `c193b9ad` 的定向套件：`tests/unit/archive_pdf tests/cli tests/test_query_aggregate_local.py tests/gui/test_aggregate_local_pdf.py tests/gui/test_aggregate_local_pdf_i18n_a11y.py tests/gui/test_aggregate_local_pdf_states.py` → **310 passed, 3 warnings in 215.47s**；日志 `docs/audits/evidence/2026-12-30-fts-telemetry/tests/targeted-pytest.log.txt`。
- 新增：24 项核心测试（`test_archive_pdf_b_search_metrics.py` 8、`test_archive_pdf_b_search_thresholds.py` 10、`test_archive_pdf_search_metrics_cli.py` 6）+ 既有 `tests/test_query_aggregate_local.py`（Web 来源）与 `tests/gui/test_aggregate_local_pdf.py`（Win 来源）各 1 项；`tests/conftest.py` 新增指标文件隔离 fixture（重定向到临时目录）。
- 覆盖：字段/来源/无原文无路径、命中页 vs 返回规模、timeout/cancel/error outcome、写失败不阻断、坏行容错、并发写入、路径优先级、窗口边界/来源分项、nearest-rank p95、连续两窗口/单窗口/阈值边界/样本门槛、频率占比/日均/命中页、规模 OR、CLI JSON/文本/缺失 DB/缺表/坏行/编码失败/非法窗口/只读 DB。
- 门禁：`bash scripts/check_all.sh --fast --guards --ci` 在文档完成后复跑通过（exit 0）；代码提交前门禁通过；ruff 通过；mypy 新模块无新增（仅既有 `win32crypt`/`pypdfium2`/`rapidocr_onnxruntime` stub 告警）。
- 本轮未改 `web/`；`npm run test:native` 既有失败（非四件套）保持；未重跑完整 Web 四件套（Web 代码与 2026-12-30 Web locale 提交后无变化）。
- 证据：`docs/audits/evidence/2026-12-30-fts-telemetry/`、`docs/audits/evidence/2026-12-30-legacy-items/`；未 push/合并/部署/写生产。


## 2026-12-30 合并后 CI 修复增量

- 发现：合并 `29242431` push 后，GitHub Actions run `52759379585`：`test-frontend` 因 G-064 报 111 个意图注释候选；`repo-compliance` 因文件名黑名单拦截合并新引入的 `.txt` 过程文件（含历史 archive-pdf 证据；修复提交的 `.txt` 日志再次被拦）；`test-backend` 因嵌套单测 `test_archive_pdf_b_m4_host_wiring.py` 模块级导入 PyQt 而在无 PyQt6 环境收集失败。其余已出结果的检查通过（以 GitHub 最终状态为准）。
- 修复：111 个候选补紧邻 why 注释（18 文件，纯注释）；`test_archive_pdf_b_m4_host_wiring.py` 移至 `tests/gui/`（4 项仍运行）；`tests/cli/test_archive_pdf_backfill_cli.py` 的 5 个用例改用 `usefixtures` 触发 fixture，消除 vulture unused variable（vulture exit 0；该文件 7 passed）；本次新增测试日志改名 `.log`。**合并带入的历史 `.txt` 证据仍在 main**；合规白名单/批量改名需维护者决定（本次未改）。
- 复验：G-064 **0 违规**（candidates=4911，baseline=3067，未增基线）；`check_all.sh --fast --guards --ci` exit 0；ruff 通过；定向套件（含移入 GUI 的 4 项）**310 passed, 3 warnings in 203.33s**；日志 `docs/audits/evidence/2026-12-30-fts-telemetry/tests/post-merge-ci-fix-pytest.log`。
- 门禁一致性缺口（后续建议）：本地 `check_all.sh` 未包含 G-064，G-053 导入守卫只覆盖 `tests/test_*.py` 根目录；本次未改门禁脚本，建议另立补入，以免再次出现“本地绿、CI 红”。


## 2026-12-30 晚增量：合并后跟进 PR（证据 .txt 例外、本地门禁对齐）

- 分支：`chore/evidence-txt-exception-20261230`，首个提交 `0eaba762`；后续变更走 PR，未直推 main。
- **本地完整门禁**：`bash scripts/check_all.sh --fast --guards --ci` → **exit 0**（在提交 `0eaba762` 代码上运行；工作树补 `web/node_modules` 依赖链接）。新增项实测通过：G-064 `candidates=4911 … violations=0`；入仓合规（`origin/main...HEAD` 增量）PASS；G-056 死链 0；vue-tsc PASS；其余既有守卫/类型检查通过。
- **入仓合规口径差异**：
  - 增量（`origin/main...HEAD`，PR 范围，21 个文件、新增/改名 5 个）：**PASS**；新增的 `.github/scripts/repo_compliance_exceptions.txt` 经 `.github/` 白名单放行；4 个新增 CLI 报告 JSON/MD 为 WARN（`存疑，需人工判断`），无未登记 `.txt`；未见 `定向例外放行`（165 个历史 `.txt` 已在基线 `625d52a5` 中，不在增量范围）。
  - 全量（`7ed26b18..0eaba762`，覆盖本次合并整体）：**PASS**；`定向例外放行: 165 个（仅既有证据目录历史 .txt；新增 .txt 不在例外）`，白名单 68 个，0 个 `.txt` 命中文件名黑名单。
  - 负向/正向探针（临时 detached worktree，`--no-verify` 仅用于测试提交、未 push）：新增 `docs/audits/evidence/2099-negative-probe/negative-probe.txt` → 合规 FAIL（`文件名命中过程文件模式`）；新增 `docs/audits/evidence/2099-log-probe/probe.log` → 合规 PASS（WARN 存疑）。结论：例外不扩面、新 `.txt` 仍阻断、新 `.log` 合规。
- **证据死链与遗漏修复（本地 G-056 暴露）**：4 个证据 README 引用了未入仓的 `*.log`（被 `.gitignore` 忽略）→ 改为 `（未入仓）` 说明并加注；`2026-12-30-fts-telemetry/reports/` 因 `.gitignore` 的 `reports/` 规则在合并时漏入仓 → 迁至 `cli/`，补入 3 个 JSON + 文本 MD 报告并更新脚本/`run-meta.json`；G-056 由 4 个文件新增死链 → 0。
- 测试：`tests/test_repo_compliance_tempfile_blacklist.py`（含新增例外边界用例）、`tests/test_ci_workflow_contract.py`、`tests/test_ci_version_tag_step.py` 合计 **47 passed**；vulture exit 0（0 行）；G-064 0 违规。
- 发布门禁：`version (release gate)` 显示名已标注；发布暂缓期间保持红，不补版本号、不打 tag、不触发 docker/exe/release。


## 2026-12-30 收尾：临时 worktree 清理与本地门禁前置

- 临时 PR worktree `D:\PilotStd-wt\merge-followups` 已清理（用户 2026-12-30 指示）：确认 `origin/main..分支` 无未合并提交后，先 `rmdir` 删除指向 feature worktree 的 `web/node_modules` junction（目标完好，未删任何依赖），再 `git worktree remove`；本地与远端分支 `chore/evidence-txt-exception-20261230` 已删除。`D:\PilotStd`（docs/inventory-v2，40 项未提交）与 `D:\PilotStd-wt\archive-pdf-model` 未动；`D:\PilotStd-main` 为 main 的常规检出。
- **本地门禁前置**：在干净 main worktree（`D:\PilotStd-main`）跑 `bash scripts/check_all.sh --fast --guards --ci` 前，需先 `cd web; pnpm install`，或设置 `INTENT_TS_PATH` 指向已安装的 `typescript.js`；否则 G-064 Web 候选扫描与 `vue-tsc` 因缺 TypeScript 报错（环境准备，不是代码失败）。详见 `docs/governance/gates.md` 2026-12-30 条「本地门禁前置（干净 worktree）」。
- 发布准备五件套原则登记于 backlog「发布准备规划原则（2026-12-30 用户指示；发布暂缓中）」；发布/部署/exe 重建/生产回填仍暂缓。
