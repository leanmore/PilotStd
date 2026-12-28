# 归档 PDF 双层索引 · 主线推进证据（M1–M4）

- 任务包：`docs/plans/2026-12-27-archive-pdf-mainline-task-package.md`（v1.2，按里程碑升级）
- 基线：`a3fec5e3`（M1 里程碑，`feat/archive-pdf-model`）；关联方案 v1.24、契约 v0.6
- 说明：本目录为 M1–M4 的阶段报告、脱敏 JSON、日志摘录与截图。证据不落 OCR 正文/片段/PDF 字节；样本文档不在仓库。

## M1 · Win 端真实入口验证（2026-12-28，方案 A）

- 范围：开发机隔离临时 worktree 中真实 `main.py` GUI；启动 → 扫描 → GUI 归档 → B 入队 → worker → DB/index 终态；本地检索/打开 PDF 归 M2 Web。
- 结果：**通过**；S08/S12 两份冻结样本归档 2、跳过 0；2/2 `COMPLETED/B/INDEXED`、attempt=1；索引 11 行/3,911 字符；目标 SHA 与冻结一致；CUA 全程使用，未降级；等待终态后关闭，无残留 PENDING/PROCESSING。
- 聚合搜索：窗口/工具栏按钮/工具菜单存在；只有“合并结果/站点明细”，无本地命中区/打开 PDF 回调；未发现键盘快捷键绑定（输入框 Enter 仅触发外部搜索）。
- 缺口：Win 本地命中区/打开 PDF 回调 → `docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`（待排期，不计 M1 失败）；关闭不停止 B worker → 并入 M4。
- 产物：`m1/m1-win-entry-report.md`、`m1/m1-win-entry-result.json`、`m1/m1-log-excerpt.txt`、`m1/screenshots/`。
- 版本：M1 规格 v1.0→v1.1；方案 v1.22→v1.23；任务包 v1.0→v1.1；契约 v0.6 不变。

## M2 · Web 构建产物验证

- 范围：开发机隔离临时 worktree `C:\Temp\pilotstd-m2-web-20261228`（`a3fec5e3`）；本机 `uvicorn docker.app:app --host 127.0.0.1 --port 18765` 挂载真实 `web/dist`；Playwright 1.62.0 + Chromium `channel="chromium"`（headless）真实登录 → `/aggregate` → 本地正文命中 → 打开本地 PDF；**不是 Docker/目标 Web 部署验证**。
- 构建：type-check / lint（0 errors / 393 既有 warnings）/ test（180 文件 1547 例）/ build 全通过。**关键发现**：既有 dist 与无 VITE env 构建一致，PROD 下因缺 `VITE_SUPERUSER_USERNAME` 白屏（G-028）；按 CI Docker 构建口径 `CI=1 VITE_SUPERUSER_USERNAME=superadmin` 重建后验证。最终 dist 树哈希 `3cc744b5…`（89 文件 / 2,750,575 字节；`index.html` SHA `aa8b906e…`）；既有 dist 哈希 `8906e75e…`（备份于 `%TEMP%\m2-dist-preexisting`，不提交）。
- 数据：M1 临时库只读复制（M1 DB SHA 不变 `76903f0d…`），库复制到临时 `m2-library`；重写 `file_index.file_path` 2 行与 `archive_pdf_lineage.current_path` 2 行。索引 11 行 / 3,911 字符；2 条作业仍 `COMPLETED/B/INDEXED`。
- 结果：**通过（59/59 断言）**。真实登录 `superadmin`/`admin`/`must_change_password=false`；查询 `管道材料` 5 条（S08）、`公称直径` 6 条（S12）、`ZZZ不存在的检索词` 0 条空态；本地命中区/计数/页码/链接/空态均符合。点击打开本地 PDF：新标签 URL 含 `#page=4`、无下载；浏览器响应 200/`application/pdf`/`inline`/`no-store`；同 context 原始请求 S08 114,268 字节 SHA `c1e75b03…`、S12 156,766 字节 SHA `968c4749…`，与冻结原件一致。查看器渲染以本地临时截图（含正文、不提交）确认 4/5 页。
- 边界：uvicorn 进程出站用黑洞代理隔离，外部站点返回 0 项（`sites_ok=6/6` 为应用口径，不评估外部可达性/正确性）；浏览器仅阻断 1 个 Google Fonts 请求（回退字体）；未验证 Docker、HTTPS/反代/子路径、目标部署、Win、通知、历史回填等。健康 `version=unknown`、`schema_version=101`。
- 产物：`m2/m2-web-report.md`、`m2/m2-build-result.json`、`m2/m2-web-result.json`、`m2/m2-log-excerpt.txt`、`m2/m2-web-e2e.py.txt`、`m2/screenshots/`（登录页；本地命中区/空态截图预先仅隐藏 `.agg-local-snippet`）。
- 版本：M2 规格 v1.0→v1.1；方案 v1.23→v1.24（§5.9）；任务包 v1.1→v1.2；契约 v0.6 不变。

## M3 · FTS 评估

（待执行）

## M4 · 队列可靠性设计与实现

（待执行）
