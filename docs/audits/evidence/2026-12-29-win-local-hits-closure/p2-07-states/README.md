# P2-07 · 真实入口状态矩阵（Win 本地正文命中）

- 日期：2026-12-29（Asia/Shanghai）；工作树 `D:\PilotStd-wt\archive-pdf-model`（分支 `feat/archive-pdf-model`）。
- 最终代码状态：HEAD `a256acd4008bb48832190c0fb05eeaac4e67d516`；`state-matrix.json` / `p2-09-refresh.json` 的 `source_state.git` 记录 `worktree_clean_tracked=true`。
  - `04308ba1`：root 并发修复（worker ContextVar 本地化、`BaseTable` Tab 键顺序、migration checksum、`b_search` 格式微调）与本批新增测试；`a256acd4`：补 P2-09 真实刷新测试。**这些生产改动非本代理所做**；本代理未改生产代码、未 commit/push。
- 结论：**a–i 9/9 PASS**；附加 P2-09 真实刷新 **1/1 PASS**；P2-05 覆盖率 SQL 核对 **1/1 PASS**（见 [`../p2-03-i18n-a11y/p2-05-coverage.json`](../p2-03-i18n-a11y/p2-05-coverage.json)）；既有 [`tests/gui/test_aggregate_local_pdf.py`](../../../../../tests/gui/test_aggregate_local_pdf.py) **15/15 PASS**；`ruff check` 三个新文件 **All checks passed**。**未发现未关闭缺陷**（发现并已由 root 修复的两项见 §5）。
- 入口与边界：真实 `AggregateSearchDialog` + 真实 SQLite `Database` + 真实 `index_pdf`（lineage/作业/文本索引）+ 真实 `b_search`；外部聚合仅用 `FakeExternalService` 隔离网络。**不联网、不用真实 OCR、不用真实用户 PDF**；临时库/PDF 全部在 pytest `tmp_path`。
- 平台：`QT_QPA_PLATFORM=offscreen`（root 同时做桌面 CUA，避免干扰；真实 `QDialog`/`QWidget`/`QThread`/SQLite 均在执行，只是不映射到桌面）。真实桌面窗口截图/CUA 由 root 另做，不在本目录结论内。

## 1. 运行方式与产物

```powershell
pwsh -NoProfile -File docs/audits/evidence/2026-12-29-win-local-hits-closure/p2-07-states/scripts/run_evidence.ps1
```

脚本依次执行：状态矩阵 pytest（`-k "not p2_05"`）、既有本地命中 GUI 测试（`-v`）、[`collect_evidence.py.txt`](scripts/collect_evidence.py.txt) 聚合、`ruff check`；日志用 `Tee-Object` 落盘。成功时删除中间 `raw/*.jsonl`（失败时保留便于取证；原始 JSONL 可通过重跑脚本重建）。**不运行全量门禁**。

| 文件 | 内容 |
|---|---|
| [`state-matrix.json`](state-matrix.json) | a–i 9 条：`id/title/expected/actual/assertion_points/checks/passed`；`actual` 含完整脱敏 UI 快照、SQL/覆盖计数、驱动计数 |
| [`p2-09-refresh.json`](p2-09-refresh.json) | 附加 P2-09：打开期间真实新增 `index_pdf` → 手动刷新 → 新命中可见（不重开窗口/不重跑外部） |
| `pytest-states.log`（未入仓） | `10 passed, 1 deselected`（9 states + P2-09；p2_05 由 P2-03 runner 运行） |
| `pytest-existing-local-pdf.log`（未入仓） | 既有本地命中 GUI 测试 `15 passed`（含 root 新增 worker 超时本地化回归） |
| `ruff-check.log`（未入仓） | 三个新文件 `All checks passed!` |
| [`scripts/`](scripts/) | runner + 聚合脚本（`.py.txt` 避免被产品门禁当作源码） |

新增（永久，root 已提交）仓库文件：
- [`tests/gui/test_aggregate_local_pdf_states.py`](../../../../../tests/gui/test_aggregate_local_pdf_states.py)（a–i + P2-05 + P2-09）
- [`tests/gui/test_aggregate_local_pdf_i18n_a11y.py`](../../../../../tests/gui/test_aggregate_local_pdf_i18n_a11y.py)（P2-03/P2-04/P3-08/键盘；见 P2-03 目录）
- [`tests/gui/helpers/aggregate_local_pdf_evidence.py`](../../../../../tests/gui/helpers/aggregate_local_pdf_evidence.py)（合成 PDF、真实 DB 播种、UI 快照、脱敏 JSONL、断言记录）

## 2. 状态矩阵（a–i）

| id | 场景/输入（真实入口） | 实测要点（完整见 `state-matrix.json` 的 `actual`） | 结果 |
|---|---|---|---|
| `a-empty-index` | 空 DB（无文档）；外部 `FakeService` 先 1 条命中后有匹配无结果 | 空闲态：本地 idle/0 行/打开禁用/重试隐藏/覆盖率隐藏；检索后：`local.empty`、0 行、计数「共 0 条」、打开禁用、重试隐藏、覆盖率「已索引 0/0 份 PDF（0 页）· B 作业全 0」；外部结果 1 行/1 站点；外部空占位（站点正常无匹配）标题/提示正常显示，本地仍未命中 | **PASS** |
| `b-multipage-hits` | 合并 3 页合成 PDF（`pypdf`）→ 真实 `index_pdf` → `b_search` 搜 `Article 1` | DB 文本索引 3 条（页 1/2/3）；命中 3 行，页码列 `第 1/2/3 页`、标题 `GB/T 1-2020`×3、名称/状态/文件名一致、片段含查询词（证据只记长度）；计数 3、首行选中、打开可用；覆盖率 1/1 份、3 页、COMPLETED=1；外部 1 行/1 站点 | **PASS** |
| `c-no-metadata-long-filename` | 无元数据 + 超长文件名（`file_index` 标准号/名称空）+ 另一份长名称/长文件名 | 无元数据行：标题回退完整长文件名、tooltip 完整；名称列空、文件名列去重为空、二者无 tooltip；状态列「现行」、页码「第 1 页」tooltip=值；长元数据行：名称/文件名单元格与 tooltip 均为完整长值、`废止`→`已废止`；所有非空单元格 tooltip=完整值、空单元格无 tooltip；三处长值均**超出列宽**但数据/ tooltip 完整；**无原始 key** | **PASS** |
| `d-jobs-partial-failed` | 2 份 active PDF（1 已索引/1 未索引）、1 页；真实 COMPLETED=1 + **受控合成** PARTIAL/FAILED/PENDING/PROCESSING/SKIPPED 各 1 | 独立 SQL：total=2/indexed=1/unindexed=1/pages=1；jobs `{pending:1, processing:1, completed:1, partial:1, skipped:1, failed:1}`；`local_pdf_coverage` 快照逐项一致；UI 覆盖率标签「已索引 1/2 份 PDF（1 页）· B 作业：完成 1、部分 1、跳过 1、失败 1、待处理 1、处理中 1」；命中 1 行、打开可用、外部 1 行 | **PASS** |
| `e-search-disabled` | `archive_pdf.search.enabled=false`（DB 中已有 1 份已索引 PDF；真实 b_search 未被调用） | 空闲正常；检索后：`local.disabled`、0 行、计数空、打开禁用、**重试隐藏**（实现：隐藏，`isEnabled` 仍为 True）、覆盖率隐藏且文本清空、无本地 worker、检索回调调用数 **0**；外部仍 1 行/1 站点/摘要正常、搜索按钮恢复可用 | **PASS** |
| `f-missing-file-open` | 先真实命中；删除临时 PDF；点击打开 | 真实校验 `resolve_local_pdf_path=None`、`open_local_pdf=False`；UI 状态为 `open_failed + "\n" + open_failed_hint`；**查看器边界调用 0 次**；命中 1 行/标题/状态/文件名/计数保留；窗口仍存活；未启动检索 worker；外部不变 | **PASS** |
| `g-out-of-root-open` | DB `archive_pdf_lineage.current_path` 指向库根外**真实存在**的 PDF；点击打开 | 库外文件存在且不在库根；`resolve=None`、`open_local_pdf=False`；UI 可见失败两行文案；**查看器 0 次**；命中 1 行保留、窗口存活、外部 1 行不变 | **PASS** |
| `h-timeout-retry` | 真实 DB/命中；将 `search_local_pdf_text` 包装为首次抛 `SearchTimeoutError`、之后委托真实实现 | 超时态：`search_failed_detail` + 本地化 timeout 文案、重试可见且可用、0 行、打开禁用、覆盖率隐藏；外部 1 行/1 站点；点击重试：本地调用 2 次、命中 1 行、状态清空、重试隐藏、打开可用、覆盖率恢复；**外部调用仍 1 次**（重试不重跑外部） | **PASS** |
| `i-generic-error-retry` | 同上，首次抛 `RuntimeError("synthetic local failure")` | 错误态：`search_failed_detail` 接原始错误文本、重试可见且可用、0 行、打开禁用、覆盖率隐藏；外部 1 行/1 站点、空态面板不显示；点击重试成功（命中 1 行、状态清空、重试隐藏、打开可用、覆盖率恢复）；外部调用仍 1 次 | **PASS** |

补充：
- **P2-05**：见 [`../p2-03-i18n-a11y/p2-05-coverage.json`](../p2-03-i18n-a11y/p2-05-coverage.json)。5 个 `file_index` 行 → 仅 3 份 active PDF（排除 `.docx` 与 `file_status=missing`）；2 份已索引/3 页；jobs `completed=2, partial=1, failed=1, pending=1, processing=1, skipped=1`；SQL 实测 = `local_pdf_coverage` 快照 = UI 标签。
- **P2-09（附加，真实索引）**：[`p2-09-refresh.json`](p2-09-refresh.json)。对话框打开期间真实 `index_pdf` 新增 1 份 PDF；未刷新时表仍 1 行（**实现为手动刷新，无自动刷新**）；点击「刷新本地结果」后 2 行（`GB/T 1-2020`、`GB/T 2-2020`）、计数/覆盖率更新为 2/2、2 页、COMPLETED=2；外部不重跑（`service.calls=[QUERY]`）。
- **c 的文件名列去重**：`_hit_file_text` 在标题已等于文件名时不再重复显示文件名列（与 Web 同口径），故无元数据行「文件名」列为空；有元数据的长名称/长文件名行覆盖了「名称列/文件名列 tooltip 完整值」的验证。
- **g 的覆盖率**：只改 `lineage.current_path` 模拟越界、未同步 `file_index`，因此该状态覆盖率显示 0/1、命中回退文件名；这是受控夹具的副作用，不影响「越界拒绝」结论。

## 3. P2-08 / P2-09 / P3-07 既有 GUI 测试复核

命令：`python -m pytest tests/gui/test_aggregate_local_pdf.py -v --timeout=120 --timeout_method=thread`（`QT_QPA_PLATFORM=offscreen`）；日志 `pytest-existing-local-pdf.log`（未入仓），**15 passed**。

| 残余项 | 测试 | 结果 | 覆盖要点 |
|---|---|---|---|
| P2-08 超时 | `test_panel_timeout_shows_retryable_error` | PASS | 默认检索超时 → 可见错误 + 重试按钮可见 + 刷新可用 |
| P2-08 超时本地化 | `test_panel_timeout_detail_localized_in_worker_thread`（root 新增） | PASS | en/zh_TW 超时详情不再回落 zh_CN（ContextVar 修复回归） |
| P2-08 独立取消 | `test_panel_independent_cancel_button` | PASS | 本地独立取消按钮可见；取消后状态为 `cancelled`、0 行、取消按钮隐藏、迟到结果丢弃 |
| P2-08 停止/关窗迟到 | `test_panel_stop_discards_late_result` | PASS | `stop()` 后迟到命中不落表、状态 `cancelled`、`_worker=None` |
| P2-08 超时→UI→重试 | 矩阵 `h-timeout-retry` | PASS | `SearchTimeoutError` → 超时文案/重试可见可用 → 点击重试成功（见 §2） |
| P3-07 错误→重试→刷新 | `test_panel_retry_after_error_and_refresh_without_reopen` | PASS | 首次失败→重试可见可用→成功→刷新看到新注入命中，不重开窗口 |
| P3-07 通用错误→重试 | 矩阵 `i-generic-error-retry` | PASS | `RuntimeError` → 错误文案 + 重试 → 成功；外部不受影响 |
| P3-07 失败可见/隔离 | `test_panel_empty_error_missing_fields_and_open_failure`、`test_dialog_local_failure_does_not_block_external` | PASS | 本地失败只影响本地分区；外部结果/站点照常 |
| P2-09 刷新（注入） | `test_panel_retry_after_error_and_refresh_without_reopen` | PASS | 失败重试后刷新看到新增注入命中 |
| P2-09 刷新（真实索引） | `test_p2_09_refresh_sees_new_index_without_reopen`（本批新增） | PASS | 打开期间真实 `index_pdf` 新增 → 手动刷新可见；不重开、不重跑外部 |

**取消后迟到结果丢弃**由 `test_panel_independent_cancel_button` / `test_panel_stop_discards_late_result` 覆盖（本矩阵 a–i 不含取消态，故引用现有测试）。`P2-08` 的慢 SQLite/锁库/3s 保活等待未在本轮重新实测；本轮的超时用 `SearchTimeoutError` 注入验证 UI 路径（按任务口径「使 `search_local_pdf_text` 抛 `SearchTimeoutError`」），真实 SQLite 进度处理器超时由 `b_search` 既有单测覆盖、未在此重复。

## 4. 数据真实性与脱敏

- **合成输入**：`tests/fixtures/compliance/policies/sample_policy.pdf` 为合成 1 页英文文本（Article 1/2）；多页样本用 `pypdf` 合并重复页；长名称/长文件名/错误文本/外部聚合结果均为合成常量。
- **真实路径**：SQLite 迁移/`Database`、`file_index` 行、`index_pdf`、`archive_pdf_lineage`/`archive_pdf_job`/`archive_pdf_text_index`、`b_search.search_local_pdf_text`、`local_pdf_coverage`、`resolve_local_pdf_path`/`open_local_pdf` 校验均为真实代码；仅查看器边界 `_open_with_desktop` 在 f/g 与键盘测试中替换为记录桩（不启动系统查看器）。
- **受控合成作业行（非 p2-06 真实回填）**：d 的 PARTIAL/FAILED/PENDING/PROCESSING/SKIPPED 与 P2-05 的同名状态均为本 harness 插入的受控 `archive_pdf_job` 行（`job_id` 以 `01TESTJOB` 开头、26 位；d 的 `synthetic_job_ids` 已记入 `state-matrix.json` 的 actual，P2-05 的 5 条合成行见 `p2-05-coverage.json` 的 `synthetic_jobs_note`）；真实 COMPLETED 由真实 `index_pdf` 产生。`p2-06` 真实回填的 **COMPLETED 28 / PARTIAL 2** 仅作引用（[`../p2-06-backfill/p2-06-backfill-report.md`](../p2-06-backfill/p2-06-backfill-report.md) §4.2「精确结果」），本 harness 未重跑该 30 样本回填。
- **脱敏**：`state-matrix.json` 只含标签/列/行/状态/页码/片段长度/tooltip/可访问名/按钮可见可用、SQL 计数与作业 state；**片段正文只记长度、不落正文**；**不记临时库/PDF 绝对路径**；不记真实 OCR 文本（本样本无 OCR）。日志为 pytest 输出与 pypdf 合成夹具警告，不含片段正文。

## 5. 本轮发现与修复（均在最终 HEAD 验证通过）

1. **worker 线程 i18n 回落（真实缺陷，root 修复）**：最初实测 en/zh_TW 超时详情恒为 zh_CN（QThread 不继承 i18n ContextVar；`_build_search_fn` 的 `except SearchTimeoutError: raise RuntimeError(tr(...))` 在 worker 内执行）。root 在 `pilotstd/ui/workers/aggregate.py` 的 `AggregateWorker`/`LocalPdfSearchWorker` 构造时 `contextvars.copy_context()`、`run()` 用 `self._context.run(self._run)` 执行，并新增 `test_panel_timeout_detail_localized_in_worker_thread`。**本代理未改生产**；修复后本批 i18n 矩阵 en/zh_TW 超时文案严格断言通过（见 P2-03 目录）。
2. **表格 Tab 焦点被单元格劫持（真实无障碍缺陷，root 修复）**：`BaseTable` 未设 `setTabKeyNavigation(False)`，命中态本地表 6×6 单元格使正向 Tab 无法到达刷新/打开/关闭（Shift+Tab 也只能回绕）。root 在 `pilotstd/ui/widgets/base_table.py` 构造加 `setTabKeyNavigation(False)`（方向键仍可单元格导航）并新增 `test_tab_key_navigation_is_disabled`。修复后 a11y 严格正向 Tab 断言通过（见 P2-03 目录）。
3. 非缺陷备注：真实鼠标双击前需一次单击选中行，Qt 视图才会发 `cellDoubleClicked`（测试按真实用户序列先 click 再 dclick）；已通过。

## 6. 未验证 / 限制

- **平台**：证据全部在 `QT_QPA_PLATFORM=offscreen` 下采集；未展示真实桌面窗口、未用 CUA、未做像素级截图/对比度/字体渲染评估（root 的 CUA 另做）。
- **屏幕阅读器**：未测试（属于 P2-03，见该目录 README；P1-04 记录 UIA 树读取曾触发 `Windows fatal exception: code 0x8001010d` 环境噪声）。
- **超时**：用注入 `SearchTimeoutError` 验证 UI 路径；未实测真实 10s 慢查询/SQLite 进度中断/3s 保活线程；取消/迟到由既有测试的慢 `search_fn` 覆盖，未在真实锁库场景重测。
- **PDF 查看器**：只在 f/g/键盘测试中替换查看器边界，未启动系统默认查看器、未验证真实查看器渲染/跳页（既有口径：不保证自动跳页）；真实 `resolve_local_pdf_path`/`open_local_pdf` 的 ACTIVE/允许根/PDF/存在校验已执行。
- **数据**：无真实 OCR/真实用户 PDF；多页样本为同内容重复页（仅验证不同页码）；作业状态为受控合成（见 §4）。
- **P2-09**：实现为手动刷新、无 B worker 终态自动刷新（新测试断言点击前不自动改表）；真实 B worker 后台完成事件未接入、未验证自动更新。
- **P2-08**：`LOCAL_STOP_WAIT_MS=3000` 保活路径未在真实慢 SQLite 下实测（仅既有慢 `search_fn` 测试与超时注入）。

## 7. 已查阅文档

- `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-residual-checklist.md`（P2-07/P2-08/P2-09/P2-03/P2-04/P2-05/P3-07/P3-08 条目与完成标准）
- `docs/audits/evidence/2026-12-29-win-local-hits-closure/p2-06-backfill/p2-06-backfill-report.md` §4.2「精确结果」（真实回填 COMPLETED 28 / PARTIAL 2；仅引用）
- `docs/audits/evidence/2026-12-29-win-local-hits-closure/p1-04-fatal-exception/README.md`（UIA 树读取环境噪声；屏幕阅读器限制）
- `AGENTS.md` L0/L1 执行约束与证据/门禁要求
- 代码：`pilotstd/ui/pages/aggregate_local_pdf.py`、`aggregate_local_pdf_support.py`、`aggregate_search.py`、`aggregate_search_tabs.py`、`pilotstd/ui/workers/aggregate.py`、`pilotstd/archive_pdf/b_search.py`、`b_coverage.py`、`b_channel.py`

> 注：`pytest-*.log`/`ruff-check.log` 为临时运行根日志（`.gitignore` 的 `*.log` 规则未入仓）；本表结果来自实际运行，结果 JSON 已入仓。
