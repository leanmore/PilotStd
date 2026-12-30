# Win 聚合搜索接入本地正文命中与打开本地 PDF · 真实验证报告

- 日期：2026-12-28；基线 `29a817ed`（M1–M4 收口 + 总报告）；实施提交 `921a1b5c`；分支 `feat/archive-pdf-model`
- 依据：待排期记录 `docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`（M1 方案 A 确认的 Win 缺口）；用户 2026-12-28 选择推进本项并确认**不新增快捷键**
- 性质：开发机隔离临时实例 + 真实 `main.py` GUI + CUA；**不是打包 exe / 目标生产部署验证**；不改 schema/接口/配置键/Web/Docker/`archive_pdf` 检索与队列逻辑；未 push/合并。
- 结论：**通过**——Win 聚合搜索窗口新增“本地正文命中”第三页签，真实入口命中 `管道材料` 5 条、`公称直径` 6 条、空词 0 条；覆盖范围提示常驻；点击“打开本地 PDF”经系统默认查看器打开对应 S08/S12 文件（已核对查看器进程命令行）；数据库/PDF 未被搜索或打开动作修改。

## 1. 实现与行为

- 新增 `pilotstd/ui/pages/aggregate_local_pdf.py`：`LocalPdfHitsPanel`（标题/计数、覆盖范围提示、状态行、6 列表格、打开按钮、双击打开；等待/空/失败/禁用/不可用/取消状态）；`resolve_local_pdf_path`/`open_local_pdf`（ACTIVE + 允许根 + `.pdf` + 存在校验后交系统默认查看器；不接受 UI 传路径、不显示路径）。
- `pilotstd/ui/workers/aggregate.py` 新增 `LocalPdfSearchWorker(QThread)`：只读 SQLite 本地检索；协作式停止、迟到结果丢弃、错误转 UI 文本；不改变既有 `AggregateWorker`。
- `pilotstd/ui/pages/aggregate_search.py` 最小接线：第三页签“本地正文命中”；`start_search` 启动本地检索（先于外部服务装配/禁用判断，保证互不阻塞）；`_stop_worker` 同时停本地线程；为控制 G-010 有效行（396→**399**），移除 2 个仅供本文件使用的列常量、改用 `render` 常量。未改外部检索/排序/空态/取消语义。
- 三语 i18n：`pilotstd/i18n/{zh_CN,zh_TW,en}.json` 新增 `aggregate_search.view_local` 与 `aggregate_search.local.*`（覆盖提示沿用 Web 已确认口径“本地正文检索覆盖已处理文件；历史文件未索引”）。
- 检索复用 `search_local_pdf_text` + `search_settings`（`enabled/limit/snippet_chars` 读现有配置，无新增配置键）；本地检索与外部聚合分别在独立 QThread；本地失败/空/慢不阻断外部，外部失败/禁用/装配失败不清空本地。
- 打开动作：桌面端无 Web 路由，按 `lineage_id` 查 `archive_pdf_lineage`，要求 `file_status=ACTIVE`、当前路径为 `.pdf`、归一路径落在 `get_allowed_roots` 允许根内且文件存在，再调用 `QDesktopServices.openUrl(QUrl.fromLocalFile(real))`；失败显示“无法打开本地 PDF：文件不存在或不可访问”及提示，不显示路径。**页码仅展示，不保证系统查看器自动跳页**。

## 2. 真实 Win 入口验证（CUA）

- 实例：临时 worktree `C:\Temp\pilotstd-win-aggregate-20261228`（detached `29a817ed`；把本次 6 个生产文件复制进去）；复制 M1 临时库与 `library` 并重写 `file_index.file_path` 2 行、`archive_pdf_lineage.current_path` 2 行（`original_path_at_ingest` 保留旧值）；`STANDARD_ROOT`/`storage.root_dir`=临时 library；`network.probe_targets=127.0.0.1:9`；`notification.enabled=false`；`archive_pdf.search.enabled=true`；临时测试 SUPERUSER 用户（非真实账号）；**未写真实库/配置/生产，未写 M1 临时库**。
- 启动（两轮）：`22:59:54`/`23:02:28` 单实例锁；启动自检通过；`22:59:56`/`23:02:30` “PilotStd 启动完成”；`22:59:59`/`23:02:32` B worker 启动；均通过 CUA 关闭窗口，应用退出码 **0**、无残留 main.py/SumatraPDF 进程。
- 入口：主工具栏“聚合搜索”→对话框“聚合搜索”；页签为“合并结果 / 站点明细 / **本地正文命中**”。

| 轮次 | 查询 | 本地命中 | 观察 |
|---|---|---:|---|
| 1 | `管道材料` | **5 条** | 首行 `HG/T 20646.4-1999`；页码示例 `第 4 页`；覆盖提示/打开按钮可用；外部摘要“命中 21 条，6 / 6 个站点成功，耗时 2807 ms” |
| 1 | `公称直径` | **6 条** | 首行 `GB/T 9019-2015`；打开后本地状态“已请求系统打开本地 PDF” |
| 2 | `管道材料` | **5 条** | 首行同上；外部摘要“命中 17 条，6 / 6 个站点成功，耗时 2701 ms”；截图（命中片段列已遮挡） |
| 2 | `ZZZ不存在的检索词` | **0 条** | “共 0 条”/“本地正文未命中”；覆盖提示仍在；打开按钮禁用；外部摘要“命中 2 条，6 / 6 个站点成功，耗时 468 ms” |

- 打开本地 PDF：点击“打开本地 PDF”后 **SumatraPDF**（系统默认 PDF 查看器）被拉起。CUA 对 SumatraPDF 的访问未获授权（超时拒绝），改用**只读进程命令行**核对目标文件：
  - 首轮 `管道材料`：进程 `22080` 命令行指向 `<library>\HG 化工\HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf`；
  - 首轮 `公称直径`：关闭该查看器后再次点击，打开新进程 `16140`，命令行指向 `<library>\GB 国家标准\GBT 9019-2015 压力容器公称直径.pdf`。
  - 以上证明打开动作打开的是本库对应 PDF；未验证查看器内部渲染/页码跳转（不保证 `#page` 跳转）。
- 试次结束后数据库：`integrity_check=ok`；2 条作业仍 `COMPLETED/B/INDEXED`、attempt=1；文本索引 11 行/3,911 字符；lineage 均 ACTIVE；两份 PDF SHA 与 M1 原件一致（S12 `968c4749…`、S08 `c1e75b03…`）；未产生新作业/修改索引；M1 源 library SHA 一致。

## 3. 自动化测试与门禁

- 说明：CUA 验证后仅做 mypy 类型收敛——默认检索回调由 `hit.to_dict() if hasattr(hit, "to_dict") else hit` 简化为 `[hit.to_dict() for hit in hits]`（真实 `LocalPdfHit` 本就提供 `to_dict()`；行为不变）；提交后核对临时 worktree 的 6 个生产文件与 HEAD 一致。

- 新增 `tests/gui/test_aggregate_local_pdf.py` **8 例**：真实 `Database`+`index_pdf` 文本索引下面的命中六列/计数/覆盖提示/无路径泄漏；打开校验（ACTIVE/允许根/PDF/存在/越界/缺失）；空/错误/缺字段回退/打开失败；配置禁用/无 DB/默认检索参数透传；按钮/双击/默认打开回调；取消后迟到结果丢弃；对话框集成（外部失败/禁用时本地仍显示、本地失败不阻断外部、关窗停线程）。
- 相关回归：`tests/gui/test_aggregate_local_pdf.py` + `test_aggregate_search_dialog.py` + `test_aggregate_entry_closure.py` + `test_aggregate_search_semantics.py` + `test_aggregate_factory.py` + `tests/test_query_aggregate_local.py` = **69 passed**（基线 61 + 新增 8）；`tests/unit/test_i18n_completeness.py` **8 passed**。
- ruff 相关文件 **All checks passed**；`check_all.sh --fast --guards --ci` **exit 0**（仅存量不阻断 LANG 警告）。门禁过程：首轮因新面板内 `_search()` 缺函数注释触发 G-012，补 docstring 后通过；G-010 有效行 `aggregate_search.py` **399**（未进入 >400 警告档）、`aggregate_local_pdf.py` 351、`workers/aggregate.py` 102。
- 未做：打包 exe、多语言切换/主题切换/缩放/无障碍专项复测、真实外部站点正确性评估、历史文件全文回填。

## 4. 限制与残余（如实记录）

1. **真实入口为开发机隔离实例**；不是打包 exe/目标生产部署；仅验证 S08/S12 两份已索引文件。
2. **查看器**：系统默认查看器（SumatraPDF）打开目标文件已核对；**未验证查看器内部渲染/跳页**；CUA 对查看器访问未获授权，故未对其窗口做操作/截图，改用进程命令行核对目标文件。
3. **外部结果**：`管道材料` 两轮外部摘要 21/17 条、`ZZZ不存在的检索词` 2 条、`公称直径` 未单独记录外部摘要；均为应用展示口径，不评估外部站点可达性/正确性；本地命中不依赖外部成功。`公称直径` 的本地 6 条与打开动作已核对。
4. **截图**：`win-agg-local-hits-redacted.png` 的“命中片段”列已整体遮挡（避免 OCR 正文/片段入证据）；`win-agg-local-empty.png` 为空态（无正文）；原始截图含片段，保留在 CUA 临时附件，不入库/不提交。
5. **日志噪声**：两轮日志均出现 `atexit` LogHandler `RuntimeError`（既有 PyQt 噪声，退出码 0）；另出现 `Windows fatal exception: code 0x8001010d` faulthandler 栈（均发生在 CUA 交互期间，应用继续运行并正常退出）；**未定位其根因**，未影响本项断言，作为已知观察记录。
6. **快捷键**：按用户 2026-12-28 确认**不新增**；入口仍为工具栏/工具菜单，Enter 仅触发搜索。
7. **覆盖提示**为静态文案；未统计本机索引覆盖率/B 作业明细；历史文件未索引。Win 端不提供应用内 PDF 查看器；不保证跳页。
8. 未改通知/schema/接口/配置键/Web/Docker/`archive_pdf` 检索与队列生产逻辑；契约 v0.7 不变。

## 5. 产物

- `win-agg-result.json`（脱敏结构证据：环境、CUA 观察、打开核对、后置数据、断言/限制）
- `win-agg-log-excerpt.txt`（脱敏日志摘录）
- `screenshots/win-agg-local-hits-redacted.png`（片段列遮挡）、`screenshots/win-agg-local-empty.png`
- 临时实例 `C:\Temp\pilotstd-win-aggregate-20261228`（保留复核/不提交；原始日志含桌面账号，不入库）
- 版本：执行规格 v1.0→v1.1；backlog 更新；方案 v1.26→v1.27（§5.12）；契约 v0.7 不变
