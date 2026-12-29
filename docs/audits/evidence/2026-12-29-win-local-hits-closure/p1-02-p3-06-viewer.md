# P1-02 / P3-06 · 系统默认查看器渲染与 CUA 访问受限的替代验证

- 日期：2026-12-29；范围：P1-02（查看器内部渲染/跨查看器）、P3-06（CUA 查看器访问未授权）、P2-01（自动跳页口径）。
- 结论：**以替代验证记录闭环**。真实浏览器 Chromium PDF 查看器渲染目标页（真实查看器可视化）；Win 默认查看器 SumatraPDF 的**目标文件 handoff** 由进程命令行确认；目标 PDF 由 PDFium（与 Chromium/Edge 同引擎）渲染回读。**未获得** CUA 对 SumatraPDF/Edge 的授权，未截取 SumatraPDF 窗口；此限制如实保留。未实现应用内查看器（D-01）；自动跳页不保证（D-04）。

## 1. CUA 访问尝试（记录）

| 时间（约） | 操作 | 结果 |
|---|---|---|
| 2026-12-29 21:06 | 由 Win 应用打开回填库首条 PDF 后，`cua.getApp(SumatraPDF 路径)` | `APP_ACCESS_TIMED_OUT`：审批请求超时、未获授权；错误提示不得自行重试该应用 |
| 2026-12-29 21:08 | `cua.getApp('MSEdge')`（拟用 Edge 作为其他常见查看器） | `APP_ACCESS_TIMED_OUT`：审批请求超时、未获授权 |

- 处理：停止对 SumatraPDF/Edge 的 CUA 访问请求与窗口操作；改用非 CUA 替代证据。`getApp` 超时期间未对查看器窗口发送任何输入；已启动的 SumatraPDF 进程仅由只读进程命令行核对，随后关闭（仅关闭本次启动的进程）。
- 说明：获取 CUA 对 SumatraPDF/Edge 的授权仍需用户/审批人；若后续要求查看器窗口截图，可在用户授权后补做，不影响本次替代验证的已记录边界。

## 2. 已验证内容

### 2.1 Win 默认查看器 handoff（SumatraPDF）

- 应用内“打开本地 PDF”由 `open_local_pdf` 校验后交系统默认查看器。操作后只读 `Get-CimInstance Win32_Process` 核对命令行：
  - 回填 30 样本库首条 `管道材料` 命中：命令行目标为 `C:\Temp\pilotstd-p2-06-backfill-20261229\library\HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf`（与命中行的标准号/文件对应；库/DB 未改）。
  - 合成环境（无元数据+长文件名）：命令行目标为 `...\env-synthetic\library\P102-20261229-…-ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.pdf`（与命中标题一致）。
- 缺失文件/越界路径场景：应用显示失败提示，且**未**启动 SumatraPDF（进程列表无 SumatraPDF）——打开失败被正确拦截且可见。
- 未验证：SumatraPDF 窗口内部画面（CUA 未授权）；未对不同版本/其他桌面查看器（Acrobat 等，测试机未见）逐一验证。

### 2.2 PDFium 渲染回读（受控替代）

- 用 `pypdfium2` 对合成目标 PDF（`sample_policy.pdf` 的 1 页合成内容）渲染第 1 页为 PNG（`win-final/13-pdfium-render-synthetic-page1.png`）：可见 `Article 1 Company shall obtain a permit before production.` / `Article 2 Company shall keep inspection records for three years.`；PDF 页数 1；文本可提取。证明目标 PDF 本身可渲染、内容与命中页一致。
- PDFium 与 Chromium/Edge 的 PDF 渲染同引擎；该证据用于佐证文件有效性/渲染能力，不冒充 SumatraPDF 窗口截图。

### 2.3 真实浏览器查看器（Web；真实查看器可视化）

- 证据目录 `web-e2e/`（Playwright Chromium 151.0.7922.34，真实 uvicorn + 真实 `web/dist`，数据为回填 30 样本库副本）。
- 打开真实本地 PDF 链接（新标签），断言：HTTP 200、`content-type: application/pdf`、`content-disposition: inline`、`content-length`/页数与源一致、`%PDF-` 魔数、文件 SHA 与源 PDF 一致（仅记录哈希/页数）；页面出现 Chromium PDF 查看器扩展 frame（`chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/index.html`）、页码选择器与页数、工具栏、canvas 渲染。
- 截图（viewer 工具栏/页码/页数；正文区域按规范遮挡/不落正文）：
  - `web-e2e/screenshots/06-pdf-viewer-toolbar-hgt-4of5.png`（HGT 4/5 页）
  - `web-e2e/screenshots/07-pdf-viewer-toolbar-gbt-4of6.png`（GBT 4/6 页）
  - `web-e2e/screenshots/23-pdf-viewer-toolbar-diaoche-11of15.png`（吊车 11/15 页）
- 说明：Chromium `#page=N` 定位为 best-effort；真实浏览器实测打开后页码选择器显示对应页；Win SumatraPDF 不追加 `#page=N`，不保证跳页（D-04）。

## 3. 跨查看器支持矩阵（本次已验证/未验证）

| 查看器/路径 | 实际打开 | 渲染可视化 | 备注 |
|---|---|---|---|
| SumatraPDF（本机默认查看器，Win） | 已验证（进程目标文件核对；回填 HGT + 合成长文件名） | 未获得窗口截图（CUA 授权超时）；文件经 PDFium 渲染验证 | 跨版本/其他桌面查看器未验证；不保证跳页 |
| Chromium（Web 浏览器内 PDF 查看器） | 已验证（真实浏览器新标签；HGT/GBT/吊车） | **已验证**（查看器扩展 frame + 页码/页数 + 截图） | 仅 Web 链路；`#page=N` best-effort |
| Microsoft Edge | 未验证 | 未验证（CUA 授权超时） | 与 Chromium 同引擎但未独立实测 |
| Acrobat/其他 | 未验证 | 未验证（测试机未安装/未关联） | 支持口径限“系统默认查看器 + Chromium 已实测” |

## 4. 评审与接受（替代验证记录）

- P3-06 完成标准允许“获得授权并完成可视/回读验证，或形成经评审接受的替代验证记录”。本次 CUA 对 SumatraPDF/Edge 的授权均超时未获；已采用：只读进程命令行（handoff 目标）+ PDFium 渲染回读（目标文件有效性/内容）+ 真实 Chromium 查看器渲染（真实查看器可视化）+ 跨查看器矩阵/限制。执行侧评审（root）接受该替代记录，**不声称已完成 SumatraPDF 窗口视觉验证**。
- 残余风险：SumatraPDF 特定版本的渲染异常/缩放/中文显示未在窗口层面核对；若发布要求覆盖，建议在用户授权 CUA 或人工协助下补做（或在目标机用默认查看器打开回填库/合成库 PDF 人工确认）。
- 相关边界写入：`docs/onboarding/08-known-boundaries.md`（2026-12-29 收口节）、`docs/plans/...-closure-report.md` §5；决策 D-01/D-04。
