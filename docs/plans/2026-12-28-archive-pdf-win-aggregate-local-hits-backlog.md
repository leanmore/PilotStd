# 待排期任务记录 · Win 聚合搜索接入本地正文命中与打开 PDF

- 状态：**已完成（2026-12-28；用户选择推进；不新增快捷键）**；原为 M1 方案 A 确认的功能缺口（不计 M1 失败）
- 基线：`e516c7ee`（发现）→ `29a817ed`（实施基线）；关联：主线任务包 v1.3（M1–M4 收口）、方案 v1.27（§5.12）、契约 v0.7 不变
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
