# 屏幕阅读器真实测试（Narrator，2026-12-30）

- 触发：用户 2026-12-30 回复确认“已确认现在启动的事项”包含“屏幕阅读器真实测试”。
- 被测对象：最终打包 exe（`04308ba1`，`C:\Temp\pilotstd-win-exe-final2-20261229\run\PilotStd.exe`，SHA256 `92535992…cbde4d`），final2 run 隔离环境（2 份已索引 PDF/11 文本行；`STANDARD_ROOT=run\library`、`SUPERUSER=superadmin`）。
- 屏幕阅读器：Windows 内置 **讲述人（Narrator）**（`C:\Windows\System32\Narrator.exe`；OS Windows 11 26H2，build 26300.10251；中文界面/中文语音）。NVDA/JAWS 未安装、未使用。
- 方式：CUA 打开应用/聚合搜索对话框；用**真实系统键盘输入**（`useSystemInput: true`，本会话已获用户授权）执行 `Tab` / `Shift+Tab` / `Right` / `Tab` 导航并由 Narrator 朗读；用 `CapsLock+Alt+X`（Narrator 键+Alt+X；本机 Narrator 键为 CapsLock；Insert+Alt+X 未打开回顾窗）打开 **语音回顾（Speech recap）**，读取 Narrator 实际朗读的历史（非从 UIA 树推断）。语音回顾窗口属高权限进程，CUA 仅允许截图（不能读树/输入），因此保存其窗口截图并人工转录。
- 证据：`narrator-speech-recap-local-results.png`（Narrator 语音回顾窗口截图）；`transcript.json`（转录）。

## 1. 实际朗读内容（语音回顾截图转录，节选相关行）

| 类别 | Narrator 实际朗读（中文原文） |
|---|---|
| 外部内部页签 | `聚合搜索 窗口, 结果列表 选项卡项目, 2 的 1, 已选择,` |
| 主窗口/工具栏 | `PilotStd — 标准文件管理工具 窗口, 主工具栏 工具栏, 聚合搜索 按钮, 跨站并行检索标准号或关键词, 合并结果并标注可下载能力,` |
| 聚合对话框/输入框 | `聚合搜索 窗口, 聚合搜索, 编辑, 输入标准号或关键词, 如 GB/T 1.1-2020,` |
| 主标签 | `外部查询结果 选项卡项目, 2 的 1, 已选择,`；`本地查询结果 选项卡项目, 2 的 2, 已选择,` |
| 本地结果表 | `本地查询结果 表格, HG/T 20646.4-1999, 已选择, 可编辑, 行 1, 列 标准号 / 文件, 行 1(共 5 个) 列 1(共 6 个)` |
| 刷新按钮 | `退出表格 , 刷新本地结果, 按钮, 回车,` |
| 打开按钮（名称 + 描述/tooltip） | `打开本地 PDF, 按钮, 由系统默认查看器打开；不保证自动跳到命中页码, 回车,` |

- 说明：语音回顾中另有 Narrator 首次启动时朗读的“讲述人”主页欢迎语，以及 `扫描/开始捕获/停止捕获/关闭扫描` 等 Narrator 交互提示；与本次控件朗读无关，未列入上表。
- 上表内容不含 OCR 正文/片段（本地表首列是标准号元数据；Narrator 未朗读“命中片段”列），截图也无片段正文。

## 2. 结论

- 真实屏幕阅读器（Narrator）能正确朗读：主窗口/工具栏“聚合搜索”按钮及描述、聚合搜索对话框与输入框提示、外部内部页签、两个主标签（含 2 的 1/2 与已选择状态）、本地结果表（名称、标准号、行 1/共 5、列 1/共 6、列头“标准号 / 文件”）、刷新按钮、打开本地 PDF 按钮及其“不保证自动跳到命中页码”描述。**Narrator 实际朗读为证，不是仅 UIA 树证据**。
- 这验证了此前 pytest-qt 矩阵（accessibleName/可访问名称、Tab 顺序、表/按钮角色）在真实屏幕阅读器下的可读性：主标签、站点信息、本地表、按钮均有可读名称/角色/状态；先前的 `BaseTable` Tab 循环修复后，Narrator 可在退出表格后到达“刷新本地结果”“打开本地 PDF”按钮。

## 3. 未覆盖/限制（如实）

1. 仅 Windows 内置 Narrator（中文语音、zh_CN 界面）；**未测试 NVDA/JAWS**，未测试 en/zh_TW 界面下的屏幕阅读器朗读。
2. **静态文本（共 5 条、覆盖率“已索引 2/2 份 PDF（11 页）·B 作业…”）未通过 Narrator 朗读验证**：Narrator 焦点模式下这些不可聚焦文本未被朗读；其内容由 CUA UI 树、pytest-qt 矩阵与截图证据覆盖。若需朗读验证，可用 Narrator 扫描模式（可能朗读表格片段，含 OCR 片段风险，未采用）。
3. 表格逐格方向键朗读只捕获到首行首列（`行 1, 列 标准号 / 文件, 行 1(共 5 个) 列 1(共 6 个)`）；未验证逐行逐列全部朗读，未进入“命中片段”列（避免 OCR 片段进入语音回顾证据）。
4. 查询词通过 CUA `setValue`（非键盘逐字输入），未验证 Narrator 对输入法/逐字输入的朗读；搜索执行后未捕获状态文本“命中 0 条…”的朗读（静态文本）。
5. Narrator 由本次测试启动；测试完成后已停止（仅停止本次启动的 Narrator/NarratorMathHost 进程）；语音回顾窗口随 Narrator 关闭。应用已正常关闭。
6. 本测试在最终打包 exe（`04308ba1`）上完成；源运行/其他语言/其他屏幕阅读器未测。

## 4. 复现要点

```powershell
# 1) 启动最终 exe（临时 run 环境）
$env:STANDARD_ROOT='C:\Temp\pilotstd-win-exe-final2-20261229\run\library'; $env:SUPERUSER='superadmin'
Start-Process 'C:\Temp\pilotstd-win-exe-final2-20261229\run\PilotStd.exe' -WorkingDirectory 'C:\Temp\pilotstd-win-exe-final2-20261229\run'
# 2) CUA：getApp(PilotStd.exe) → 打开“聚合搜索”；CUA getApp('C:\Windows\System32\Narrator.exe') 启动 Narrator
# 3) CUA 系统输入：打开对话框/设置查询并搜索；Shift+Tab 回主标签 → Right 选“本地查询结果” → Tab 到按钮
# 4) CapsLock+Alt+X 打开“语音回顾”→ 截图（Narrator 窗口只允许截图）
```

- 证据截图：`narrator-speech-recap-local-results.png`；转录：`transcript.json`。
