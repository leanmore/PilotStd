# P2-03 · i18n / 主题 / DPI / 键盘无障碍矩阵（含 P2-04、P2-05、P3-08）

- 日期：2026-12-29（Asia/Shanghai）；工作树 `D:\PilotStd-wt\archive-pdf-model`（分支 `feat/archive-pdf-model`）。
- 最终代码状态：HEAD `a256acd4008bb48832190c0fb05eeaac4e67d516`；本目录全部 JSON 的 `source_state.git` 记录 `worktree_clean_tracked=true`（`04308ba1` 含 root 的 worker 本地化/`BaseTable` Tab/checksum 修复，`a256acd4` 补 P2-09 测试；非本代理改生产）。
- 结论：
  - **P2-03 矩阵 36/36 PASS**：3 语（`zh_CN`/`en`/`zh_TW`）× 4 主题（`blue`/`dark`/`green`/`light`）× 默认 + `QT_SCALE_FACTOR=1.5` + `=2`；每条 21 个断言要点，全部通过；**无原始 i18n key**；en/zh_TW 状态列不出现简体原文；超时文案随当前语言。
  - **P2-04 3/3 PASS**：`raw_status_text` 与本地状态列，20 个输入 × 3 语。
  - **P3-08 1/1 PASS**：所有非空单元格 tooltip=完整值；长标题/名称/文件名完整可读。
  - **P2-05 1/1 PASS**：覆盖率标签 = 独立 SQL = `local_pdf_coverage` 快照（含过滤与全部作业状态）。
  - **键盘/无障碍 3/3 PASS**：严格正向 Tab、Enter、空格激活打开、真实双击、可访问名称。
  - `ruff check` 三个新文件（test_states/test_i18n_a11y/helper）**All checks passed**。未发现未关闭缺陷；发现并已由 root 修复的 2 项见 §8。
- 平台：`QT_QPA_PLATFORM=offscreen`（root 同时做桌面 CUA，避免干扰；真实 `QDialog`/`QWidget`/`QThread`/SQLite 均执行，只是不映射到桌面）。**未做**真实桌面截图、像素级视觉对比度、真实屏幕阅读器/UIA 树。
- P3-08 已并入本目录（`p3-08-tooltips.json`），未另建目录；P2-04/P2-05 JSON 也在本目录。

## 1. 运行方式与产物

```powershell
pwsh -NoProfile -File docs/audits/evidence/2026-12-29-win-local-hits-closure/p2-03-i18n-a11y/scripts/run_evidence.ps1
```

依次执行：P2-05（`-k p2_05`）、默认 DPI 的 i18n/a11y 全文件、DPI 1.5 矩阵、DPI 2 矩阵、[`collect_evidence.py.txt`](scripts/collect_evidence.py.txt) 聚合。成功时删除中间 `raw/*.jsonl`（失败保留；重跑可重建）。**不运行全量门禁**。

| 文件 | 内容 |
|---|---|
| [`p2-03-matrix.json`](p2-03-matrix.json) | 36 条矩阵：`combo_id/locale/theme/scale/style_fingerprints/layout/states/checks/passed`；**紧凑 JSON**（无缩进）控制体积；`hits` 保留完整快照，其余状态保留本地状态/计数/覆盖率/表行列/按钮 + 外部摘要；`checks` 全量保留 |
| [`p2-04-status-localization.json`](p2-04-status-localization.json) | 三语 × 20 输入（真实 statuses + 英文键 + 别名 + 未知/空）映射与逐条断言 |
| [`p3-08-tooltips.json`](p3-08-tooltips.json) | 6 行 × 6 列非空/空单元格 tooltip 统计、长值样本、截断计数（片段只记长度） |
| [`p2-05-coverage.json`](p2-05-coverage.json) | SQL 期望/实测、`local_pdf_coverage` 快照、UI 标签、过滤说明 |
| [`a11y-keyboard.json`](a11y-keyboard.json) | 3 个键盘用例：Tab 序列/Enter/空格/双击/可访问名；`screen_reader_tested=false` |
| `pytest-p2-05.log`（未入仓） | `1 passed, 10 deselected` |
| `pytest-i18n-a11y.log`（未入仓） | `19 passed`（12 矩阵 + 3 P2-04 + 1 P3-08 + 3 a11y） |
| `pytest-i18n-dpi1.5.log`（未入仓） | `12 passed, 7 deselected`（矩阵，`QT_SCALE_FACTOR=1.5`） |
| `pytest-i18n-dpi2.0.log`（未入仓） | `12 passed, 7 deselected`（矩阵，`QT_SCALE_FACTOR=2`） |
| [`scripts/`](scripts/) | runner + 聚合脚本（`.py.txt`） |

新增（永久，root 已提交）仓库文件：
- [`tests/gui/test_aggregate_local_pdf_i18n_a11y.py`](../../../../../tests/gui/test_aggregate_local_pdf_i18n_a11y.py)（矩阵/P2-04/P3-08/a11y）
- [`tests/gui/test_aggregate_local_pdf_states.py`](../../../../../tests/gui/test_aggregate_local_pdf_states.py)（P2-05 与 P2-09，见 P2-07 目录）
- [`tests/gui/helpers/aggregate_local_pdf_evidence.py`](../../../../../tests/gui/helpers/aggregate_local_pdf_evidence.py)

## 2. 矩阵方法（真实窗口 + 真实 DB）

- 入口：真实 `AggregateSearchDialog`；模块级真实 SQLite（`Database`）播种 4 份合成 PDF（共 6 页、4 个真实 COMPLETED 作业）：
  1. 无元数据 + 超长文件名（1 页，`现行`）；
  2. `GB/T 1-2020`（3 页，`测试标准`，`现行`）→ 页码 1/2/3；
  3. `GB/T 12345-2026`（1 页，长名称 42 字 + 长文件名 54 字，`废止`）；
  4. `GB/T 20000-2026`（1 页，`即将实施`）。
  查询 `Article 1` → 真实 `b_search` 返回 6 行。外部聚合 `FakeExternalService` 仅隔离网络（1 条命中/1 站点）；无网络。
- 每个组合依次驱动并断言 6 个状态：**idle → hits（6 行）→ empty（无匹配词）→ disabled（cfg 置 false）→ timeout（`SearchTimeoutError`）→ error（`RuntimeError`）**；每个状态都扫描可见文本/tooltip/可访问名/表格单元格的原始 key 并累计。
- 断言覆盖（每条 21 项）：两主标签 + 外部二级页签（结果列表/站点信息）、窗口标题/搜索占位/搜索/取消/关闭/本地四按钮文案、本地标题/覆盖范围提示/打开按钮 tooltip、输入框/本地表/结果表/站点表/外部页签可访问名称与描述、空闲态、命中态六列表头/计数/提示/打开按钮、标题/名称/文件名回退与长值、页码 1/2/3、状态列三语、所有非空单元格 tooltip、覆盖率标签计数、外部结果/摘要/部分失败提示、空结果态（0 行/计数/打开禁用/覆盖率仍显示）、禁用态（本地 0 命中/打开禁用/重试隐藏/覆盖率隐藏/无 worker/外部仍正常）、超时态（重试可见可用/表清空/打开禁用/覆盖率隐藏/外部正常/状态文案当前语言）、错误态（错误文案/重试/外部正常）、无原始 key、主题套用、布局/截断、DPI 实测。
- 脱敏：只记录标签/列/行/状态/页码/tooltip/可访问名/按钮可见可用；**片段列仅长度**；不记录绝对路径/正文。en/zh_TW 的「不出现简体原文」断言针对**状态列**与**超时/错误 UI 文案**；`std_name`/`file_name` 是数据（合成中文/长值），不在该断言范围内。

## 3. 结果：i18n × 主题 × DPI

| 运行 | `QT_SCALE_FACTOR` | 实测 `devicePixelRatio` | 条目 | 通过 |
|---|---|---|---|---:|
| 默认 | 未设置 | 1.0 | 12 | 12/12 |
| DPI 1.5 | 1.5 | 1.5 | 12 | 12/12 |
| DPI 2 | 2 | 2.0 | 12 | 12/12 |
| **合计** | | | **36** | **36/36** |

- 按语言：`zh_CN` 12/12、`en` 12/12、`zh_TW` 12/12；按主题：`blue` 9/9、`dark` 9/9、`green` 9/9、`light` 9/9（每条 21 断言，全部 passed；无 failed 条目）。
- 日志：默认 DPI 见 `pytest-i18n-a11y.log`；DPI 1.5/2 见对应日志（均 `12 passed`）。矩阵 `matrix.runs` 记录 DPR 与计数。
- **主题验证方式**：`dialog/local_table/result_table/site_table/btn_search/btn_open` 的 `theme_name == theme`；本地表 QSS 含该主题 `surface` 令牌、搜索按钮含 `primaryFill`、打开按钮含 `surface`；三个控件 QSS SHA-1 在 4 个主题下各有 **4 个不同指纹**（`theme_style_fingerprints`）。**未做视觉对比度计算/截图对比**，不声称对比度结论。
- **布局/DPI 断言**：对话框 900×620；所有可见关键控件（输入/搜索/页签/本地表/覆盖率/提示/刷新/打开/关闭）几何都落在对话框内；本地表 6 列列宽均 >0；`horizontalScrollMax=0`；所有组合均通过。DPI 1.5/2 下逻辑列宽保持一致（如 zh_CN 默认与 1.5/2 均为 `[169,169,58,71,169,169]`；en 为 `[150,150,123,84,149,149]`）。en 下对话框 `sizeHint=(835,656)` 高于 620，但布局压缩本地表高度（172px）后全部控件仍在 900×620 内（断言通过）；这是记录到的布局事实，未做进一步视觉优化。
- **截断**：长标题/名称/文件名/片段确实超出列宽（默认 zh_CN：标题 3 行、名称 1 行、片段 6 行、文件名 5 行超出），但单元格文本与 tooltip 完整（见 §6 P3-08）。DPI 1.5/2 下同样超过列宽，tooltip 仍完整。

## 4. 键盘 / 焦点 / 双击（`a11y-keyboard.json`，3/3 PASS）

最终实现（`BaseTable.setTabKeyNavigation(False)` 后）实测：
- **外部页签（结果表 1 行）**：`input → search_button → main_tabbar → external_sub_tabbar → result_table → close_button`（循环）。
- **本地页签（6 行命中）**：`input → search_button → main_tabbar → local_table → refresh_button → open_button → close_button`（循环）。
- **错误态（0 行）**：`input → search_button → main_tabbar → local_table → retry_button → refresh_button → close_button`；隐藏的重试不在命中态焦点链、禁用打开不在错误态焦点链。
- **Enter**：输入框真实 Return 键触发搜索（外部服务收到 `Article 1`，本地 6 行）；鼠标点击搜索按钮再次触发；空输入 Enter 不触发。
- **打开按钮**：Tab 到 `btn_open` 后按空格 → 走真实 `open_local_pdf` 校验并调用查看器边界（桩记录 1 次，状态「已请求系统打开本地 PDF」）。
- **真实双击**：先鼠标单击第 3 行选中，再 `mouseDClick` → 打开 `GB_T_1-2020.pdf`（查看器边界第 2 次调用，状态已请求打开）。测试先 click 再 dclick 是 Qt 视图发 `cellDoubleClicked` 的真实用户序列。
- 可访问名：输入框 `accessibleName=tr(title)`、`accessibleDescription=tr(placeholder)`；本地表/结果表/站点表/外部页签 `accessibleName` 为对应文案（三语断言通过）；按钮 tooltip `open_tooltip` 三语正确。
- **屏幕阅读器未测试**：仅验证 Qt `accessibleName/accessibleDescription` 与键盘/焦点；未运行 NVDA/JAWS/讲述人，未读取 UIA 树。P1-04 记录 CUA 读取 UIA 树时曾触发 `Windows fatal exception: code 0x8001010d` 环境噪声（[`../p1-04-fatal-exception/README.md`](../p1-04-fatal-exception/README.md)），本轮不重复该操作。

## 5. P2-04 状态映射（`p2-04-status-localization.json`，3/3 PASS）

`LocalPdfHitsPanel` 真实渲染路径（注入 20 条命中，含 `Status` 全部真实值、英文键、历史别名、未知/空）× 3 语；`raw_status_text()` 与状态列逐条相等。节选：

| 输入 | `zh_CN` | `en` | `zh_TW` |
|---|---|---|---|
| `现行` | 现行 | Active | 現行 |
| `即将实施` | 即将实施 | Upcoming | 即將實施 |
| `废止` | 已废止 | Withdrawn | 已廢止 |
| `已废止` | 已废止 | Withdrawn | 已廢止 |
| `未生效`（历史别名） | 即将实施 | Upcoming | 即將實施 |
| `被代替` | 被代替 | Superseded | 被代替 |
| `作废` | 作废 | Voided | 作廢 |
| `过期` | 已过期 | Expired | 已過期 |
| `待确认` | 待确认 | Pending | 待確認 |
| `未知` | 未知 | Unknown | 未知 |
| 空串 | 未知 | Unknown | 未知 |
| `自定义状态`（未知） | 原样回显 | 原样回显 | 原样回显 |
| `active` 等英文键 | 现行 | Active | 現行 |

- 20 个输入 = 9 个真实中文值（含 `废止`/`已废止` 双拼写）+ `未生效` 别名 + 空 + 未知 + 8 个英文键（`active/upcoming/withdrawn/superseded/voided/expired/pending/unknown`）。全部 `passed=true`。
- **en 下状态列不出现简体原文**（`现行/即将实施/废止/已废止/被代替/作废/过期/待确认/未知`）；空/未知输入按实现回显原值/「Unknown」。zh_TW 下 `现行→現行`、`废止→已廢止`、`即将实施→即將實施` 等已繁体化；`被代替` 等在繁体词典中同形。

## 6. P3-08 tooltip（`p3-08-tooltips.json`，PASS）

真实 DB 6 行 × 6 列（同一模块级 DB：含无元数据长文件名、3 页、长名称/长文件名、即将实施）：

| 列 | 表头 | 非空单元格 | 有完整 tooltip | 空单元格 | 文本超出列宽 |
|---|---|---:|---:|---:|---:|
| 0 | 标准号 / 文件 | 6 | 6 | 0 | 3 |
| 1 | 名称 | 5 | 5 | 1 | 1 |
| 2 | 状态 | 6 | 6 | 0 | 0 |
| 3 | 页码 | 6 | 6 | 0 | 0 |
| 4 | 命中片段 | 6 | 6 | 0 | 6 |
| 5 | 文件名 | 5 | 5 | 1 | 5 |

- 所有非空单元格 `tooltip == 完整文本`；空单元格（无元数据行的名称/文件名，去重后）tooltip 为空；片段列只校验长度一致性，**不记录正文**。
- 长值样本：标题（无元数据回退）长 54、名称长 42、文件名长 54；三者单元格与 tooltip 均为完整值，且 `fontMetrics.horizontalAdvance(text) > columnWidth`（确实截断、tooltip 可读）；状态/页码/片段列 tooltip 同样完整。

## 7. P2-05 覆盖率（`p2-05-coverage.json`，PASS）

- 真实 DB：5 个 `file_index` 行 = 2 份真实 `index_pdf`（2 页 + 1 页）+ 1 份未索引 active PDF + 1 个 active `.docx` + 1 个 `file_status=missing` PDF；5 条受控作业行 + 2 个真实 COMPLETED。
- SQL：`total_active_pdfs=3`（排除 docx/missing）、`indexed_active_pdfs=2`、`unindexed_active_pdfs=1`、`indexed_pages=3`；jobs `completed=2, partial=1, failed=1, pending=1, processing=1, skipped=1`。
- `local_pdf_coverage` 快照与 SQL 逐项一致；真实对话框覆盖率标签：
  `已索引 2/3 份 PDF（3 页） · B 作业：完成 2、部分 1、跳过 1、失败 1、待处理 1、处理中 1`。
- 本地命中 3 行（2 份已索引 PDF），外部 1 行正常；**合成作业行**说明见 `synthetic_jobs_note`（PARTIAL/FAILED/PENDING/PROCESSING/SKIPPED 为受控合成；非 p2-06 真实回填；p2-06 的真实 COMPLETED 28 / PARTIAL 2 仅引用）。

## 8. 本轮发现与修复（最终 HEAD 验证通过；非本代理改生产）

1. **worker 线程 i18n 回落（真实缺陷）**：初测 en/zh_TW 超时详情恒为 zh_CN（QThread 不继承 i18n ContextVar；`_build_search_fn` 在 worker 内 `tr()`）。root 在 `pilotstd/ui/workers/aggregate.py` 构造时 `contextvars.copy_context()`、`run()` 用 `self._context.run(self._run)`，并新增 `tests/gui/test_aggregate_local_pdf.py::test_panel_timeout_detail_localized_in_worker_thread`。修复后本矩阵 en/zh_TW 超时文案严格断言通过（`p2-03-matrix.json` 的「超时态」检查；`timeout` 实际文本为对应语言）。
2. **表格 Tab 焦点劫持（真实无障碍缺陷）**：`BaseTable` 未设 `setTabKeyNavigation(False)`；命中态本地表 6×6 单元格使正向 Tab 在单元格间循环，无法到达刷新/打开/关闭（Shift+Tab 也只在单元格间回绕）。root 在 `pilotstd/ui/widgets/base_table.py` 构造加 `setTabKeyNavigation(False)`（箭头键仍可单元格导航）并新增 `tests/gui/test_base_table.py::test_tab_key_navigation_is_disabled`。本目录严格正向 Tab 断言在最终 HEAD 通过（见 §4）。
3. 非缺陷备注：双击前需单击选中（Qt 视图真实序列）；已在测试中按真实序列执行并通过。

## 9. 未验证 / 限制

- **平台**：全部在 `QT_QPA_PLATFORM=offscreen` 下采集；未展示真实桌面窗口、未做像素级截图/视觉对比度/字体渲染/多显示器缩放验证（root 的 CUA 另做）。offscreen 下 Qt 报「QFontDatabase: Cannot find font directory ... Qt no longer ships fonts」环境警告，字体由平台回退；DPI 断言基于 `devicePixelRatio` 与逻辑几何，不等同于真实桌面视觉验证。
- **对比度**：未测量，不声称通过/失败；只验证主题令牌接线与 `theme_name`/QSS 指纹。
- **屏幕阅读器**：未测试；仅 `accessibleName`/`accessibleDescription` 与键盘/焦点；未遍历 UIA 树（P1-04 说明）。
- **键盘**：Tab/Enter/Space/双击均用 Qt 测试事件（offscreen）；未在真实桌面输入法/辅助技术下验证。
- **超时**：矩阵用注入 `SearchTimeoutError` 验证 UI/本地化路径，未实测真实 10s 慢查询。
- **数据**：合成 PDF（含重复页/长名称）；无真实 OCR/真实用户 PDF；作业状态为受控合成（P2-05 的 2 个 COMPLETED 例外为真实 `index_pdf`）。
- **P2-09**：手动刷新（无自动刷新）；由 states 文件的真实新增索引测试覆盖（见 P2-07 目录）。

## 10. 已查阅文档

- `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-residual-checklist.md`（P2-03/P2-04/P2-05/P3-07/P3-08 条目）
- `docs/audits/evidence/2026-12-29-win-local-hits-closure/p2-06-backfill/p2-06-backfill-report.md` §4.2（真实回填计数；仅引用）
- `docs/audits/evidence/2026-12-29-win-local-hits-closure/p1-04-fatal-exception/README.md`（UIA/屏幕阅读器限制）
- `AGENTS.md` L0/L1；代码：`aggregate_local_pdf.py`、`aggregate_local_pdf_support.py`、`aggregate_search.py`、`aggregate_search_tabs.py`、`aggregate_search_semantics.py`、`pilotstd/core/status.py`、`pilotstd/i18n/`、`pilotstd/ui/widgets/base_table.py`、`base_button.py`、`theme_state.py`、`tokens_generated.py`

> 注：`pytest-*.log` 为临时运行根日志（`.gitignore` 的 `*.log` 规则未入仓）；本表结果来自实际运行，结果 JSON 已入仓。
