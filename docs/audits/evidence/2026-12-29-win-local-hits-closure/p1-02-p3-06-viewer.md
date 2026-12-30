# P1-02 / P3-06 · 查看器内部渲染与跨查看器验证（2026-12-29 替代验证 + 2026-12-30 窗口补测）

- 日期：2026-12-29（首轮替代验证）→ **2026-12-30 补测（用户确认授权类补测后）**；范围：P1-02（查看器内部渲染/跨查看器）、P3-06（CUA 查看器访问）、P2-01（自动跳页口径）。
- **当前结论（2026-12-30）：已完成真实查看器窗口可视化验证**——
  - **SumatraPDF（本机默认查看器，Win）**：实际窗口截图确认打开回填库 `HG/T 20646.4-1999`（标题栏文件名），初始页 **1/5**，用“下一页”导航到 **第 4/5 页**并渲染出“3 设计条件及其内容深度 / 3.1 管道材料设计说明…”（与命中页 4 对应）。
  - **Microsoft Edge（Edge PDF 查看器）**：新窗口打开同一目标 PDF（地址栏 `file:///…/HGT 20646.4-1999 …pdf`），实际窗口截图确认页 **1/5** 与 **第 4/5 页**渲染同一内容（页码框显示 4 / 5）。
  - **Chromium（Web 端真实浏览器）**：Playwright Chromium 真实查看器扩展 frame 渲染 HGT 4/5、GBT 4/6、吊车 11/15（`web-e2e/`）。
- 首轮 2026-12-29 的 CUA 授权超时（`APP_ACCESS_TIMED_OUT`）为历史限制；2026-12-30 用户回复“已确认现在启动”授权类补测后，**PilotStd.exe、SumatraPDF、Microsoft Edge 的 CUA 访问均审批通过并完成窗口验证**。未实现应用内查看器（D-01）；自动跳页不保证（D-04）。

## 1. CUA 访问记录

| 时间 | 操作 | 结果 |
|---|---|---|
| 2026-12-29 21:06 | `getApp(SumatraPDF)` | `APP_ACCESS_TIMED_OUT`（审批超时；未重试）——历史 |
| 2026-12-29 21:08 | `getApp('MSEdge')` | `APP_ACCESS_TIMED_OUT`——历史 |
| 2026-12-30 20:02 | `getApp(PilotStd.exe)` | **审批通过**；完成打包 exe GUI 真实入口（见 `win-cua-report.md` §B.1） |
| 2026-12-30 20:05 | `getApp(SumatraPDF)` | **审批通过**；窗口标题 `HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf - SumatraPDF`；页码框 1/5 → 4/5；截图 18b/18 |
| 2026-12-30（Narrator 测试期间） | 通过 `CapsLock+Alt+X` 打开 Narrator 语音回顾 | 见 `2026-12-30-screen-reader/`（说明系统输入已获用户授权） |
| 2026-12-30 20:15 左右 | `getApp('MSEdge')` 重试（用户确认已准备好后） | **审批通过**；新 Edge 窗口打开目标 PDF；地址栏 file URL；页码 1/5 → 4/5；截图 21b/21；随后关闭本次打开的 Edge 窗口 |
| 2026-12-30 | `getApp('Narrator')` + 系统键盘 | `Narrator` 进程为更高权限，CUA 只允许截图；语音回顾窗口已截图（见屏幕阅读器证据） |

## 2. 已验证内容

### 2.1 SumatraPDF（Win 默认查看器）

- 由打包 exe `PilotStd.exe`（`04308ba1`，SHA256 `92535992…cbde4d`）的“打开本地 PDF”打开回填库首条命中；CUA 取得 SumatraPDF 窗口。
- 窗口截图（`win-final/18b-sumatra-hgt-page1-of5.png`）：标题栏 `HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf - SumatraPDF`，页码 `1 / 5`，渲染封面（标准名称/编号）。
- 连续两次“下一页”（`n`）后页码 `4 / 5`，截图（`win-final/18-sumatra-hgt-page4-of5.png`）显示正文第 4 页“3 设计条件及其内容深度 / 3.1 管道材料设计说明 / 3.2 管道材料等级索引 …”，与本地命中页 4 一致。
- 说明：应用打开时未自动跳到第 4 页（初始 1/5），需手动翻页；与 D-04 一致，不承诺自动跳页。

### 2.2 Microsoft Edge（Edge PDF 查看器）

- 通过 CUA 启动/取得 Edge 新窗口（`新建标签页 - 个人 - Microsoft Edge`）；地址栏打开 `file:///C:/Temp/pilotstd-win-exe-final2-20261229/run/library/HG%20化工/HGT%2020646.4-1999%20…pdf`。
- 截图（`win-final/21b-edge-hgt-page1-of5.png`）：目标 PDF 页 1/5 渲染（标准名称/编号）；PDF 工具栏页码框 `1 / 5`。
- 点击页码框输入 `4` 回车：页 `4 / 5`，截图（`win-final/21-edge-hgt-page4-of5.png`）显示同一“3 设计条件及其内容深度…”页面，与 SumatraPDF/Web 结果一致。
- 仅使用本次新打开的 Edge 窗口，测试后关闭该窗口；未操作用户其他窗口。

### 2.3 Chromium（Web 端，2026-12-29）

- `web-e2e/`：Playwright Chromium 151.0.7922.34，真实 uvicorn + 真实 `web/dist` + 回填 30 样本库副本；点击本地命中打开新标签，响应 200/`application/pdf`/inline/`%PDF-`/SHA 与源一致/页数合法；查看器扩展 frame（`chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/index.html`）、页码选择器/页数/canvas 渲染。
- 截图（仅 56px 工具栏裁图，正文不入库）：`web-e2e/screenshots/06-pdf-viewer-toolbar-hgt-4of5.png`（HGT 4/5）、`07-…gbt-4of6.png`（GBT 4/6）、`23-…diaoche-11of15.png`（吊车 11/15）。
- `#page=N` 为 Chromium best-effort；Win SumatraPDF 不追加 `#page=N`（D-04）。

### 2.4 PDFium 回读（受控替代，保留）

- `pypdfium2` 对合成目标 PDF 渲染第 1 页：`win-final/13-pdfium-render-synthetic-page1.png`（`Article 1/2` 合成英文内容），证明目标文件可渲染/内容一致；与 PDFium 同引擎的 Chromium/Edge 渲染与上述窗口截图一致。

## 3. 跨查看器支持矩阵（最终）

| 查看器/路径 | 实际打开 | 渲染可视化（真实窗口/浏览器） | 备注 |
|---|---|---|---|
| SumatraPDF（Win 默认查看器） | 已验证（打包 exe 打开回填 HGT；进程命令行+窗口标题） | **已验证**：窗口截图页 1/5 与 4/5（`18b/18`）；合成库/PDFium 另有回读（`13`） | 手动翻页；不保证自动跳页；本机版本未记录（应用默认关联） |
| Microsoft Edge（Edge PDF 查看器） | 已验证（file URL；新窗口） | **已验证**：窗口截图页 1/5 与 4/5（`21b/21`） | 与 Chromium 同引擎；仅 Win 桌面实测 |
| Chromium（Web 端 PDF 查看器） | 已验证（真实浏览器/真实路由；HGT/GBT/吊车） | **已验证**：查看器扩展 frame + 页码/页数 + 工具栏截图（`web-e2e/`） | `#page=N` best-effort |
| Firefox / 其他桌面查看器（Acrobat 等） | 未验证 | 未验证 | 不在本次验证范围；支持口径限已实测三类 |

## 4. 结论与残余限制

- P1-02 完成标准“至少一个真实查看器可视化证据确认目标页渲染；跨查看器支持矩阵与已知限制写入文档；无未解释打开失败”已满足，且已有 **SumatraPDF + Edge + Chromium 三类真实查看器**窗口/浏览器渲染证据；P3-06 的 CUA 访问限制已消除（SumatraPDF/Edge 均获授权并完成窗口截图）。
- 仍未验证：Firefox/Acrobat 等其它查看器；不同 SumatraPDF/Edge 版本；Windows 高 DPI/缩放下的查看器渲染；真实多页/大文件/加密 PDF 的查看器渲染；Narrator 与查看器交互（语音回顾只覆盖聚合搜索对话框）。
- 未实现应用内查看器（D-01）；自动跳页不保证（D-04）；Win 打开不追加 `#page=N`；Web 链接 `#page=N` 为 Chromium best-effort。
- 证据截图含公开标准样例页面（HGT 20646.4-1999 第 1/4 页）与合成 PDF；用于用户确认的“实际窗口截取与渲染确认”，不含 OCR 片段列/用户私有文档；其他证据 JSON 仍不落 OCR 正文/片段。
