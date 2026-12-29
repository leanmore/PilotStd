# Win 真实入口 CUA 验证记录（2026-12-29 收口）

- 方式：CUA（`cua.getCapabilities/listApps/getApp/getWindows/getAccessibilityTree/invoke/performAction/getScreenshot`），真实桌面窗口；只操作本次启动的 `main.py` / `PilotStd.exe` 与本次打开的查看器进程。
- 数据/范围：全部为临时目录；未打开真实库/配置/DB；未写生产；日志/截图按隐私规范处理（不落 OCR 正文/片段/PDF 字节/凭据/真实桌面账号；截图片段列遮挡；CUA 原始截图仅存 CUA 附件区，不复制原始片段）。
- 本报告分两部分：
  - A. 最终源码态隔离环境（由 `bc9d8a42` 干净导出；用于覆盖回填库/空库/禁用/缺失/越界/长文件名/三语等状态）；
  - B. 最终打包 exe（由 `04308ba1` 重建；最终产品代码 CUA 验证）。

## A. 最终源码态隔离环境（代码 `bc9d8a42`）

> 导出：`git archive bc9d8a42` → `C:\Temp\pilotstd-win-src-final-20261229`；隔离环境根 `C:\Temp\pilotstd-win-envs-20261229\env-*`。`bc9d8a42` 之后的 `04308ba1` 修复为 worker i18n、BaseTable Tab、迁移 checksum 清单（均由 pytest-qt / 打包 DB 矩阵 / 最终 exe 覆盖）；源运行 CUA 不触发这些差异路径，界面布局/文案/本地命中/覆盖率/打开行为不受影响。

### A.1 环境

| 环境 | 数据 | 配置/目的 |
|---|---|---|
| `env-backfill30` | 真实 30 样本回填 DB（28 COMPLETED+2 PARTIAL，619 行）+ 真实 library（只读引用副本） | 正常路径、回填后历史命中、覆盖率、打开真实 PDF、刷新、多页、外部摘要 |
| `env-synthetic` | 合成 1 页英文 PDF（`sample_policy.pdf`，88 字符文件名；`file_index` 元数据空） | 无元数据/长文件名回退、打开、随后移走文件测缺失失败 |
| `env-empty` | 空 schema DB、空 library | 空索引/0 命中/覆盖率 0/0/打开禁用 |
| `env-disabled` | 合成环境副本 + 临时 config `archive_pdf.search.enabled=false` | 本地禁用语态；外部照常 |
| `env-outside` | 合成环境副本，DB `current_path` 指向库根外已存在 PDF | 越界路径打开被拒 |
| `env-backfill30`（en/暗夜黑） | 同上，临时 config `appearance.language=en`, `theme=暗夜黑` | 英文界面真实启动验证 |
| `env-backfill30`（zh_TW/护眼绿） | 同上，`language=zh_TW`, `theme=护眼绿` | 繁体中文界面真实启动验证 |

- 配置模板取自既有临时源运行配置（无真实凭据），仅修改临时 `storage.root_dir`、语言/主题、`archive_pdf.search.enabled`、`network.probe_targets=[127.0.0.1:9]`、`archive_pdf.queue.enabled/worker_enabled=false`（保持回填库静态）；未写真实配置。
- 启动：`D:\PilotStd\.venv\Scripts\python.exe main.py`（工作目录为各 env；env `STANDARD_ROOT=<env>\library`、`SUPERUSER=superadmin`）。退出码均为 0。

### A.2 结果（CUA 观察 + UI 树）

| 环境 | 操作 | 观察/断言 | 结果 |
|---|---|---|---|
| backfill30 | 打开聚合搜索 | 主标签“外部查询结果/本地查询结果”；外部内二级“结果列表/站点信息”（`aggregateExternalTabs` 位于外部页内）；输入/按钮 | PASS（截图 01） |
| backfill30 | 查 `管道材料` | 外部“命中 21 条，5 / 6 个站点成功，耗时 12042 ms”；“部分站点失败，结果可能不完整”；站点信息：csres 失败/超时 8000ms、cssn 10、gongbiaoku 1 等 | PASS（02/03） |
| backfill30 | 本地页 | “本地查询结果”；“共 5 条”；新覆盖提示；“已索引 30/30 份 PDF（619 页）·B 作业：完成 28、部分 2、跳过 0、失败 0、待处理 0、处理中 0”；5 行 HG/T 20646.4-1999、现行、页 4/5/3/1/2；无原始 key | PASS（04，片段列遮挡） |
| backfill30 | 刷新本地结果 | 点击后本地仍 5 条；外部摘要仍为原“命中 21 条…12042 ms”（未重跑外部） | PASS |
| backfill30 | 打开首条 PDF | `已请求系统打开本地 PDF`；SumatraPDF 进程命令行目标 `C:\Temp\pilotstd-p2-06-backfill-20261229\library\HGT 20646.4-1999 …pdf`（正确） | PASS（查看器窗口未截图，见 p1-02-p3-06-viewer.md） |
| synthetic | 查 `Article 1` | 外部 10 条/4/4 站点；本地 1 条：标题回退 88 字符长文件名、名称空、状态“现行”、第 1 页 | PASS（05） |
| synthetic | 打开 | SumatraPDF 进程目标为合成长文件名 PDF（正确）；PDFium 渲染该 PDF 第 1 页见 `13-pdfium-render-synthetic-page1.png` | PASS（handoff+渲染回读） |
| synthetic | 移走 PDF 后再点打开 | 状态区“无法打开本地 PDF：文件不存在或不可访问 / 文件可能已被移动或删除；请确认归档状态后重试”；未启动 SumatraPDF | PASS（06） |
| empty | 查 `Article 1` | 本地“共 0 条”、“本地正文未命中”、覆盖率“已索引 0/0 份 PDF（0 页）…”；打开按钮 disabled；外部 10 条照常 | PASS（07） |
| disabled | 查 `Article 1` | 本地“本地正文检索未启用”；覆盖率隐藏；无重试/取消；打开 disabled；外部 10 条/4/4 站点照常 | PASS（08） |
| outside | 查 `Article 1` | 本地 1 条 `outside-scope-synthetic.pdf`（覆盖率 1/1）；点打开→失败提示（同缺失文案）；未启动 SumatraPDF | PASS（09，片段列遮挡） |
| en/暗夜黑 | 启动→聚合→`管道材料`→本地 | 主标签 External results/Local results；Results/Site info；5 hits；状态 Active；页 Page 4；英文覆盖提示/覆盖率（Indexed 30/30 PDFs (619 pages) · B jobs: completed 28, partial 2…）；无原始 key；深色主题可见 | PASS（10，片段列遮挡） |
| zh_TW/护眼绿 | 启动→聚合→`管道材料`→本地 | 外部查詢結果/本地查詢結果；結果列表/站點資訊；共 5 條；狀態 現行；第 4 頁；繁體覆蓋提示/覆蓋率；無原始 key；綠色主題可見 | PASS（11，片段列遮挡） |

- 失败/阻断：无。未在 CUA 真实触发 Win 超时/取消/重试与搜索禁用外的错误态（由 pytest-qt 矩阵 h/i 覆盖）；未通过偏好设置对话框在线切换语言/主题（该对话框 UIA 读取在本次 CUA 中超时；在线切换由 pytest-qt 3 语×4 主题×3 DPI 矩阵覆盖；CUA 采用临时 config 重启真实应用验证 en/zh_TW 与暗夜黑/护眼绿）。

### A.3 日志与退出（P3-04 / P1-04）

| 环境 | 退出 | atexit `LogHandler has been deleted` / `Exception ignored in atexit` | `Windows fatal exception: 0x8001010d` |
|---|---|---|---|
| env-backfill30 | 退出码 0 | 0 | 1 |
| env-synthetic | 退出码 0 | 0 | 1 |
| env-empty | 退出码 0 | 0 | 1（stderr 日志） |
| env-disabled | 退出码 0 | 0 | 1（stderr 日志） |
| env-outside | 退出码 0 | 0 | 1（stderr 日志） |
| env-backfill30（en、zh_TW 重跑） | 退出码 0 | 0 | 1/次（UIA 读取） |

- 5 个环境均出现 1 条 UIA 触发的 `0x8001010d`（读取 UIA 树时；与 P1-04 对照一致）；应用继续运行、UIA 可用、退出码 0；无 atexit LogHandler traceback（P3-04 修复生效）。
- 原始日志含真实桌面账号名（`desktop actor installed` 等）与临时路径；**原始日志不入库**，仅保留脱敏摘要（剔除/替换账号）。

### A.4 证据文件

- 截图：`01-two-tabs-initial.png`、`02-external-results.png`、`03-external-sites.png`、`04-local-hits-backfill30-redacted.png`、`05-synthetic-long-filename-redacted.png`、`06-missing-file-open-failed-redacted.png`、`07-empty-index.png`、`08-disabled-search.png`、`09-outside-root-open-failed-redacted.png`、`10-en-dark.png`、`11-zh-tw-green.png`、`13-pdfium-render-synthetic-page1.png`。
- 遮挡说明：Win 本地命中截图对“命中片段”列矩形遮挡（黑块）；合成环境片段为自造英文测试文本，仍按规范遮挡。外部截图不含 OCR 正文（仅标准号/名称/站点摘要）；站点信息无正文。
- 环境准备脚本：`C:\Temp\setup-win-envs.py`（临时，未入库）；原始日志在 `C:\Temp\pilotstd-win-envs-20261229\env-*\logs`（不入库）。

## B. 最终打包 exe（代码 `04308ba1`）与最终代码 CUA

### B.1 最终打包 exe（`04308ba1`）

- 产物：`C:\Temp\pilotstd-win-exe-final2-20261229\run\PilotStd.exe`（与 `dist\PilotStd.exe` 同文件），282,784,658 bytes，SHA256 `9253599281649b7b175468e138bbe26384eb1b38aba9f79a4d9319e534cbde4d`，版本 0.283.0，NotSigned；构建 `git archive 04308ba1` 干净导出 / PyInstaller 6.22.2 / Python 3.14.2 / onefile，exit 0，270.9s。
- packaging 已完成的 exe 真实（非 GUI）入口与产物验证（`ev/p1-01-packaging/README.md`、`final2/`）：
  - `verify_win_bundle` PASS（PYZ 3441、33/33 关键模块、14/14 构建器；prompts 3 文件 + `pilotstd/core/db/migration_checksums.json` 均已进包；data/ 条目 0）；
  - `--selfcheck` exit 0（15/15 checks、ok=true、warnings=[]）；
  - `--cli task --format json`（最终 run DB 副本）exit 0、13.38s、stdout 300 B 合法 JSON（archive 2/2、scan 2/2）；无 crash、无 atexit/LogHandler traceback；
  - DB 矩阵 (a)–(e) 全部 PASS：(a) 源码 04308ba1 创建 DB → 新 exe 打开 PASS；(b) 新 exe 创建 DB → 源码打开 PASS；(c) 旧 M1 → 新 exe PASS；(d) 旧冻结 exe（`bc9d8a42` final1 run DB）→ 新 exe PASS（旧 `co_code` 口径自愈 100 条，v2 57091127→427910d1、v101 c40260db→c44e1f6b，integrity ok、2 作业/11 行/3,911 字符保留）；(e) 新 exe 自建 run DB → 源码 PASS。新 DB 存清单 norm（427910d1/c44e1f6b）。
- **root 对打包 exe 的 CUA 尝试**：`cua.getApp('C:\\Temp\\pilotstd-win-exe-final2-20261229\\run\\PilotStd.exe')` → **`APP_ACCESS_TIMED_OUT`**（审批请求超时、未获授权；错误提示不得自行重试该应用）。因此**未对打包 exe 窗口做点击级 CUA**（两主标签/查询/打开/关闭均未在 exe 内由 CUA 执行）。
- 打包 exe 的 GUI 启动只读核对：按真实入口启动（`STANDARD_ROOT=run\library`、`SUPERUSER=superadmin`；`Start-Process`），进程存在（parent/child），`MainWindowTitle='PilotStd — 标准文件管理工具'`；应用日志出现“启动自检通过”“PilotStd 启动完成”“archive_pdf worker 已启动”；启动阶段日志无 fatal/atexit。**因无法 CUA 操作，随后仅对本次启动的 Python/PilotStd 进程强制结束**（非正常退出，退出码不用于 P3-04 结论；未进行 exe GUI 退出验证）。
- 结论/限制：打包 exe 的产物校验、自检、CLI、DB 兼容、GUI 启动已实证；**打包 exe 内 GUI 逐项点击（聚合→本地命中→打开→退出）未完成**，CUA 审批限制如实记录。若需补齐，请在 CUA 审批允许后对 `PilotStd.exe` 重跑本报告 §A.2 步骤（或人工在目标机执行）。

### B.2 最终代码源运行 CUA（`a256acd4` 干净导出；最终代码 UI 端到端）

- 目的：在 CUA 无法访问打包 exe 的情况下，对**最终代码**（`a256acd4`；相对 `04308ba1` 仅测试文件 P2-09 的差异）做真实应用 GUI 端到端验证；数据使用 final2 run 的 exe 自建 DB 副本（2 份文档、11 文本行）与 `run\library`（只读引用；库/DB 未改）；环境 `C:\Temp\pilotstd-win-envs-20261229\env-finalcode`，真实 `main.py`，临时 config（`storage.root_dir=run\library`、`skip_welcome=true`、`archive_pdf.search.enabled=true`、queue 关闭、`probe_targets=[127.0.0.1:9]`）。
- 结果（CUA UI 树 + 截图）：
  - 两主标签“外部查询结果/本地查询结果”；外部内二级“结果列表/站点信息”；主标签/站点信息位置正确；
  - `管道材料`：外部“命中 21 条，5 / 6 个站点成功，耗时 12032 ms”；本地“本地查询结果/共 5 条”；覆盖提示新口径；覆盖率“已索引 2/2 份 PDF（11 页）·B 作业：完成 2、部分 0、跳过 0、失败 0、待处理 0、处理中 0”；5 行 HG/T 20646.4-1999、现行、页 4/5/3/1/2（截图 `14-finalcode-local-5-redacted.png`）；
  - 打开首条：状态“已请求系统打开本地 PDF”；SumatraPDF 进程命令行目标 `C:\Temp\pilotstd-win-exe-final2-20261229\run\library\HG 化工\HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf`（正确）；随后仅关闭该查看器进程；
  - `公称直径`：外部“命中 12 条，6 / 6 个站点成功，耗时 463 ms”；本地“共 6 条”、6 行 GB/T 9019-2015、现行、页 4/5/1/2/3/6（截图 `15-finalcode-local-6-redacted.png`）；
  - `ZZZ不存在的检索词`：外部“命中 2 条，6 / 6 个站点成功，耗时 494 ms”（应用口径）；本地“共 0 条”“本地正文未命中”、打开按钮 disabled、覆盖率仍 2/2（截图 `16-finalcode-empty.png`）；
  - 正常关闭窗口：退出完成（进程结束）；日志 `atexit LogHandler` 错误 **0**、`Windows fatal exception: 0x8001010d` **1**（UIA 读取，P1-04）；无其他未解释异常。
- 结论：最终代码 UI 端到端（5/6/0、打开、退出）在真实应用中通过；但这是**源运行**，不是打包 exe 窗口。打包 exe 与源运行的同源关系由构建提交 `04308ba1`、`verify_win_bundle`/`--selfcheck`/`--cli`/DB 矩阵及打包启动日志佐证；**不声称已完成打包 exe 内 GUI 点击级 CUA**。
- 截图：`14-finalcode-local-5-redacted.png`、`15-finalcode-local-6-redacted.png`、`16-finalcode-empty.png`（本地命中截图对“命中片段”列遮挡；空态无正文）。
- 限制（如实）：打包 exe GUI 点击级真实入口未完成（CUA `APP_ACCESS_TIMED_OUT`），P1-01 以“打包产物/自检/CLI/DB 矩阵/启动 + 最终代码源运行 GUI CUA”替代验证；P3-04 的 exe GUI 正常退出未验证（源运行 5 环境 atexit 0、退出 0；exe CLI 退出无 atexit 异常），如需严格 exe GUI 退出可授权后补做。若用户/评审要求“打包 exe 内逐项 CUA”作为硬门禁，本项需在授权后补测后再合并/发布。
