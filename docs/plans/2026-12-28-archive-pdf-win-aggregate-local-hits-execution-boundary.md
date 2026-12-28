# EXECUTION_BOUNDARY · Win 聚合搜索接入本地正文命中与打开本地 PDF

- 版本：v1.1（2026-12-28 完成；v1.0 为执行前定稿）
- 状态：**已完成（实现 + 测试 + 真实 Win 入口验证；残余见 §6 与 win-agg-report.md §4）**；证据目录 `docs/audits/evidence/2026-12-28-win-aggregate-local-hits/`
- 基线：`29a817ed`（主线 M1–M4 收口 + 总报告；分支 `feat/archive-pdf-model`）；实施提交 `921a1b5c`
- 来源：待排期记录 `docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`（M1 方案 A 确认的 Win 缺口；2026-12-28 用户选择推进本项）
- 目标：Win 聚合搜索窗口新增“本地正文命中”独立分区，复用现有 `search_local_pdf_text`/`search_settings`，展示页级命中并可打开本地 PDF；补齐等待/空/失败/关闭状态与覆盖范围提示；**本次不新增快捷键**（用户 2026-12-28 确认）。

## 1. 任务分析与边界

- **归属**：`pilotstd/ui/pages/`（聚合窗口与本地命中面板）、`pilotstd/ui/workers/`（本地检索后台线程）、`pilotstd/i18n/{zh_CN,zh_TW,en}.json`、`tests/gui/`、`docs/`；固定证据目录见上。不涉及 schema/迁移/`docker/`/`web/`/`scripts/`/`pilotstd/archive_pdf/` 生产逻辑。
- **类内同类**：Win 端本地正文命中/打开本地 PDF 只存在于本项 backlog；Web `/aggregate` 已有独立命中区与 `/api/query/local-pdf/{lineage_id}`，本次以 Web 字段/文案/行为为对照，但 Win 不引入 HTTP、不 import docker。其余 Win 弹窗不纳入。
- **现状复核（2026-12-28）**：`AggregateSearchDialog` 只有“合并结果/站点明细”两页签；全仓 `pilotstd/ui/**` 无 `local_pdf_hits`/`search_local_pdf_text`/`local-pdf` 调用；无聚合搜索快捷键（用户已确认本次不新增）。`pilotstd/archive_pdf/b_search.py::search_local_pdf_text` 已提供只读页级命中（当前身份/ACTIVE/本机存在文件；不含路径/PDF 字节/整页正文）；`b_settings.search_settings` 提供 `enabled/limit/snippet_chars`。
- **用户确认**：2026-12-28 选择推进“Win 聚合搜索本地命中/打开 PDF”；**快捷键：不新增**（保留工具栏/工具菜单入口与 Enter 仅触发搜索的既有行为）。
- **打开方式**：Win 为桌面端、无 Web 路由，采用**系统默认 PDF 查看器**打开；打开前按 `lineage_id` 查 DB，要求 `file_status=ACTIVE`、路径为 `.pdf`、存在且归一到允许根（`get_allowed_roots` + `normalize_path`，与 Web 路由同一校验语义）；不接受 UI 传入任意路径，不把路径显示在界面/日志。不保证自动跳页（不同查看器对 `#page=N` 支持不一；本次打开文件本身，命中页仍展示）。
- **不新增**：schema/迁移/表/列/接口/事件/通知结构/配置键；不改 `pilotstd/archive_pdf` 检索/队列逻辑；不改 Web/Docker；不新增快捷键；不做应用内 PDF 查看器；不改打包。
- **G-010 预算**：`aggregate_search.py` 当前有效 396 行（不得进入 >400 警告档，新增须 ≤4 有效行或先拆分）；`aggregate_search_render.py` 87、`aggregate_search_semantics.py` 162、`workers/aggregate.py` 63、`_aggregate_ops.py` 38、`b_search.py` 142、`i18n` 为 JSON。本地面板主体放新模块 `pilotstd/ui/pages/aggregate_local_pdf.py`；最小接线留在 `aggregate_search.py` 并保持 ≤400 有效行。
- **并行/串行**：本项为单线实现 + 串行测试/真实验证；不与其它写入任务并行（同一工作树/门禁窗口）。不启动子代理。

## 2. 实现落点

1. 新增 `pilotstd/ui/pages/aggregate_local_pdf.py`：
   - `resolve_local_pdf_path(db, lineage_id, config)`：按 DB `archive_pdf_lineage` 取 `current_path/file_status`；`ACTIVE`、`.pdf`、存在、允许根内才返回真实路径；缺失/越界/非 ACTIVE 返回 `None`。
   - `open_local_pdf(db, lineage_id, config, *, opener=None)`：校验后调用系统默认查看器（`QDesktopServices.openUrl(QUrl.fromLocalFile)`）；`opener` 仅供测试注入；返回是否成功交给系统。
   - `LocalPdfHitsPanel(QWidget)`：标题/计数、常驻覆盖范围提示、状态行、6 列表格（标准号/文件、名称、状态、页码、命中片段、文件名）、“打开本地 PDF”按钮（无命中/无选中禁用）、双击行打开；搜索中/空/失败/禁用/不可用/取消状态；独立 `start(query)`/`stop()`；`search_fn` 默认从 `manager.db` + `search_settings` 调用 `search_local_pdf_text`，`open_fn` 默认 `open_local_pdf`；测试可注入。
   - 状态互不阻塞：本地检索失败只显示在本地分区，不影响外部；外部失败/禁用/装配失败不清空本地结果；本地在独立 QThread 执行，UI 线程零 DB/IO。
   - 旧/缺字段兼容：命中可为 `LocalPdfHit` 或 dict，缺 `standard_number/standard_name/status/file_name/snippet` 时按空串/文件名回退；`hits=None` 按空列表。
2. 修改 `pilotstd/ui/workers/aggregate.py`：新增 `LocalPdfSearchWorker(QThread)`（`stop()` 协作式；结果/错误各发一次；停止后丢弃迟到结果；复用 `format_ui_error`），不改变既有 `AggregateWorker` 行为。
3. 修改 `pilotstd/ui/pages/aggregate_search.py`（最小接线，有效行 ≤400）：
   - 构造 `LocalPdfHitsPanel` 并加入第三页签 `aggregate_search.view_local`；`start_search` 在输入/搜索中守卫后启动本地检索（先于外部服务装配/禁用判断，保证互不阻塞）；`_stop_worker` 同时停本地线程（取消/关闭共用）。不改变外部结果、排序、空态与取消语义。
4. i18n：三语新增 `aggregate_search.view_local` 与 `aggregate_search.local.*`（title/count/scope_hint/empty/page/open/searching/open_failed/open_failed_hint/disabled/unavailable/search_failed/column_*）；文案沿用 Web 已确认口径（覆盖已处理文件、历史未索引）。
5. 测试：
   - 新增 `tests/gui/test_aggregate_local_pdf.py`：面板空态/加载/命中/错误/禁用/不可用、覆盖提示常驻、六列与回退、选择与双击/按钮打开、打开失败提示、缺字段兼容；路径校验（ACTIVE/越界/缺失/非 PDF）；与对话框集成（本地命中独立于外部；外部失败/禁用时本地仍在/仍显示；本地失败不阻断外部；取消/关窗停线程）；`search_settings` 的 enabled/limit/snippet 传入（可用替身/真实 DB）。
   - 复用真实 `Database` + 临时 PDF + `index_pdf` 写入真实文本索引（与 `tests/test_query_aggregate_local.py` 同口径）；三语键完整性由 `tests/unit/test_i18n_completeness.py` 覆盖。
   - 回归：`tests/gui/test_aggregate_search_dialog.py`、`test_aggregate_entry_closure.py`、`test_aggregate_search_semantics.py`、`test_aggregate_factory.py`、`tests/test_query_aggregate_local.py`（基线 61 passed）。
6. 真实 Win 入口验证（证据 `docs/audits/evidence/2026-12-28-win-aggregate-local-hits/`）：
   - 新建隔离临时 worktree/实例，复用 M1 临时库与 S08/S12 已索引文件（只读复制，不重跑 OCR；不写真实库/配置）；
   - CUA 启动真实 `main.py` → 打开“聚合搜索” → 输入关键词（如 `管道材料`/`公称直径`）→ 切到“本地正文命中”页签，核对条数/标题/页码/片段/覆盖提示；核对离线/外部失败时本地仍显示；点击“打开本地 PDF”或双击，核对系统默认查看器打开对应 S08/S12 文件（若本机查看器不可用，记录实际表现并以单测/Mock 打开回调补充，不谎称已验证）；
   - 关闭窗口，核对无残留线程/进程；输出脱敏报告/JSON/日志摘录/截图；临时实例保留复核、不提交。
7. 文档/版本：backlog 状态与结果；本规格 v1.0→v1.1；方案 v1.26→v1.27（新增 §5.12 与 §11/§13 更新）；`docs/architecture/modules/ui.md`（必同步）、`docs/architecture.md` 验证记录；证据 README；`27-implementation-log.md`；`testing-baseline.md`；`08-known-boundaries.md`（Win 聚合搜索边界如仍写“无本地命中”，同步更新）；契约 v0.7 不改（字段/接口/语义未变，可在方案/证据记录）。主工作区 `docs/plans` 同步本规格、backlog、方案；不 push/合并。

## 3. 验收标准

- Win 聚合窗口出现“本地正文命中”独立页签；命中条数、标题（标准号优先/回退文件名）、名称、状态、页码、片段、文件名与后端返回一致；覆盖范围提示在 0 命中/有命中/失败时均可见；不显示路径/整页正文。
- 本地检索与外部聚合解耦：外部失败/禁用/装配失败不阻断本地；本地失败/慢/空不阻断外部；取消/关窗能停本地线程；UI 线程不执行 DB 查询。
- 打开本地 PDF 仅通过 `lineage_id` 定位且经 ACTIVE/允许根/PDF/存在校验；越界/缺失/非 ACTIVE 统一拒绝并显示可见失败提示；测试可注入 opener；真实入口记录实际打开结果。
- 三语键齐备；既有 61 个 Win 聚合/本地相关测试通过；新增测试通过；ruff 相关文件通过；`check_all.sh --fast --guards --ci` exit 0；G-010 `aggregate_search.py` 有效行 ≤400，新文件有效行 <400。
- 真实 Win 入口通过 CUA 跑通一次（至少本地命中展示与打开动作；若外部站点因离线失败，记录但不计失败）；证据脱敏、可复核；未 push/合并。

## 4. 失败/停止条件

- 需要改 schema/契约核心语义/新增接口/事件/配置键，或需要改 `pilotstd/archive_pdf` 检索/队列生产逻辑 → 暂停汇报；
- 需要新增快捷键、改变既有外部搜索/取消/空态语义，或需要应用内 PDF 查看器/页跳转保证 → 先确认（当前已确认不新增快捷键）；
- 既有聚合测试大面积回归或 G-010 无法在不改变行为下满足 → 停止修复后再继续；
- 环境缺失（无法启动真实 Win GUI/CUA、无法准备隔离库、无法运行 GUI 测试）→ 暂停并记录；不降级冒充真实入口验证；
- 任何写真实库/配置/生产/真实 `.env` → 立即停止；不 push/合并；不把测试/Mock 结果说成真实桌面已验证。

## 5. 自检清单（执行前）

- [x] 基线 `29a817ed` 已确认；工作树干净；相关性测试基线 61 passed（2026-12-28 复跑）
- [x] backlog 与现状复核；用户确认本次范围与“不新增快捷键”
- [x] 打开方式/允许根/ACTIVE 校验与 Web 路由同口径；不 import docker；桌面端系统默认查看器
- [x] G-010：`aggregate_search.py` 396 有效行、`workers/aggregate.py` 63；新面板独立成文件；预计 ≤400
- [x] 不新增 schema/迁移/接口/事件/配置键/通知结构；不改 Web/Docker/archive_pdf 逻辑
- [x] 测试、真实 Win 入口/证据脱敏、停止条件、版本回写与提交口径已确认

## 6. 执行结果（完成后回写 v1.1）

### 6.1 实现落地

- 新增 `pilotstd/ui/pages/aggregate_local_pdf.py`（有效 351 行）：`LocalPdfHitsPanel`（标题/计数、覆盖提示、状态行、6 列表格、打开按钮、双击打开；等待/空/失败/禁用/不可用/取消）；`resolve_local_pdf_path`（DB → ACTIVE → `.pdf` → 允许根 → 存在）；`open_local_pdf`（校验后 `QDesktopServices.openUrl(QUrl.fromLocalFile)`；`opener` 可注入）；路径不在 UI/日志显示。空/失败/禁用/不可用/取消/缺字段回退均实现。
- 修改 `pilotstd/ui/workers/aggregate.py`（有效 102 行）：新增 `LocalPdfSearchWorker(QThread)` + `LOCAL_STOP_WAIT_MS=3000`（只读 SQLite；协作式停止；迟到结果丢弃；错误经 `format_ui_error`）；既有 `AggregateWorker` 不变。
- 修改 `pilotstd/ui/pages/aggregate_search.py`（有效 396→**399**）：新增 `LocalPdfHitsPanel` 第三页签；`start_search` 启动本地检索（先于外部服务装配/禁用判断）；`_stop_worker` 同时停本地；移除 2 个仅供本文件使用的列常量、改用 `render` 常量以控制 G-010；外部检索/排序/空态/取消语义不变。
- i18n：`pilotstd/i18n/{zh_CN,zh_TW,en}.json` 新增 `aggregate_search.view_local` + `aggregate_search.local.*`（共 24 键/语言；覆盖提示与 Web 同口径）；`tests/unit/test_i18n_completeness.py` 通过。
- 未改 schema/迁移/表/列/接口/事件/配置键/通知结构；未改 `pilotstd/archive_pdf/`、`docker/`、`web/`、`scripts/`；未新增快捷键（用户确认）。

### 6.2 测试与门禁

- 新增 `tests/gui/test_aggregate_local_pdf.py` **8 例**：真实 `Database`+`index_pdf` 文本索引下的命中/六列/计数/覆盖提示/无路径泄漏；打开校验（ACTIVE/允许根/PDF/存在/越界/缺失）；空/错误/缺字段/打开失败；禁用/不可用/`search_settings` 的 limit/snippet 透传；按钮/双击/默认打开回调；取消后迟到结果丢弃；对话框集成（外部失败/禁用时本地仍显示、本地失败不阻断外部、关窗停线程）。
- 相关回归：新增 8 + 既有聚合/本地 61 = **69 passed**；`tests/unit/test_i18n_completeness.py` **8 passed**；ruff 相关文件 **All checks passed**；`check_all.sh --fast --guards --ci` **exit 0**（仅存量不阻断 LANG 警告）。首轮门禁仅 G-012 报 `_search()` 缺注释，补 docstring 后通过。

### 6.3 真实 Win 入口验证

- 实例：临时 worktree `C:\Temp\pilotstd-win-aggregate-20261228`（detached `29a817ed` + 复制 6 个本次生产文件）；复制 M1 临时 DB/library、重写 `file_index.file_path` 2 行与 `archive_pdf_lineage.current_path` 2 行；`STANDARD_ROOT`/`storage.root_dir`=临时 library；`network.probe_targets=127.0.0.1:9`；`notification.enabled=false`；临时 `SUPERUSER=superadmin`；未写真实库/配置/生产、未写 M1 临时库/工作树。
- CUA 真实 `main.py`：主工具栏“聚合搜索”→ 第三页签“本地正文命中”；`管道材料` 本地 **5 条**（首行 HG/T 20646.4-1999、第 4 页）、`公称直径` **6 条**（首行 GB/T 9019-2015）、`ZZZ不存在的检索词` **0 条**（“共 0 条/本地正文未命中”、打开按钮禁用）；覆盖提示在命中/空态均显示；外部摘要 21/17/2 条（应用口径）不影响本地。
- 打开本地 PDF：点击按钮后系统默认查看器 **SumatraPDF** 打开；首轮 `管道材料` 进程 `22080` 命令行指向 HGT 20646.4-1999 PDF；关闭查看器后 `公称直径` 新进程 `16140` 命令行指向 GBT 9019-2015 PDF；面板状态“已请求系统打开本地 PDF”。CUA 对 SumatraPDF 的访问未获授权（超时拒绝），改用只读进程命令行核对；**未验证查看器内部渲染/跳页**。
- 后置：DB `integrity_check=ok`；2 作业仍 `COMPLETED/B/INDEXED`、attempt=1；文本 11 行/3,911 字符；lineage ACTIVE；PDF SHA 与 M1 原件一致（S12 `968c4749…`、S08 `c1e75b03…`）；M1 源 library 未变；两轮关闭后 main.py/SumatraPDF 进程均 0、退出码 0。
- 噪声/残余：两轮日志有既有 `atexit` LogHandler `RuntimeError`；另有 `Windows fatal exception: code 0x8001010d` faulthandler 栈（CUA 交互期间出现，应用未退出/退出码 0，未定位根因）。截图命中片段列已遮挡（OCR 正文不入证据）。不保证系统查看器跳页；覆盖提示为静态文案；未验证打包 exe/多语言/主题/无障碍。
- 证据：`docs/audits/evidence/2026-12-28-win-aggregate-local-hits/{README.md,win-agg-report.md,win-agg-result.json,win-agg-log-excerpt.txt,screenshots/}`；方案 v1.27 §5.12；backlog 完成记录；契约 v0.7、任务包 v1.3 不变。
