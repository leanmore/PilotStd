# EXECUTION_BOUNDARY · M1 Win 端真实入口验证（方案 A）

- 版本：v1.1（2026-12-28 完成；v1.0 为方案 A 定稿）
- 状态：**已完成（方案 A，M1 通过）**；证据 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m1/`
- 基线：`e516c7ee`（代码不变；主线任务包 v1.0）
- 目标：在 Windows 开发机隔离实例中，通过真实桌面入口 `main.py` 启动 GUI，跑通 **启动 → 扫描 → GUI 归档 → B 入队 → worker 处理 → DB/index 终态**。
- 范围说明（2026-12-28 用户确认）：M1 不再包含“本地检索 → 打开 PDF”——Win 聚合窗口/按钮入口已存在，但窗口内缺本地正文命中区、`search_local_pdf_text` 接线与打开本地 PDF 回调；作为**已确认功能缺口**记入待排期任务，不计 M1 失败。本地检索/打开 PDF 由 M2 Web 验证。
- 性质：开发机真实入口验证；**不代表目标生产部署**。不改生产代码/schema/契约/配置/索引；发现 bug 走刹车线。

## 1. 范围与隔离

- 临时 worktree：`C:\Temp\pilotstd-m1-win-20261228`（`git worktree add --detach <path> e516c7ee`；`data/`、`logs/`、`m1-library/`、`m1-inbox/` 均在临时 worktree 内）。
- 入口：`D:\PilotStd\.venv\Scripts\python.exe main.py`（cwd 为临时 worktree；`STANDARD_ROOT=<wt>/m1-library`；`SUPERUSER` 非 `admin`、`SUPERUSER_PASSWORD` 为临时值；不得读取真实 `.env`）。
- 样本：冻结副本 `C:\Temp\archive-pdf-poc-20261227\samples` 中的 S08（文字层，无 OCR）与 S12（6 页、5 OCR）；以原始文件名复制到临时 worktree 的 `m1-inbox/`，不修改冻结样本。
- 临时配置（仅 temp）：`data/config.json` 预置 `appearance.skip_welcome=true`；`network.probe_targets=["127.0.0.1:9"]`、`probe_timeout_seconds=0.2`、`probe_interval_seconds=3600` 缩小网络探测；其余用默认值（归档 `STANDARD_ROOT` 由环境变量指定）。
- 允许新增：本规格/阶段报告/脱敏 JSON/必要日志在 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m1/`、plans 版本回写与待排期缺口记录；禁止改 `pilotstd/`、`docker/`、`web/`、`scripts/`。

## 2. 执行步骤

1. 预检：临时 worktree 干净且在 `e516c7ee`；样本 SHA 与 manifest 一致；`m1-library` 存在；确认无运行中 PilotStd；确认临时 config/data/logs/库路径隔离。
2. 准备样本：复制 S08/S12 到 `m1-inbox/`（原始文件名），记录源 SHA。确认 `m1-library` 为空。
3. 启动 `main.py` 真实 GUI；通过 CUA 操作。**CUA 授权说明（2026-12-28 用户确认）**：上次是授权未点击导致超时，本次弹窗会允许；若再次超时，按用户授权降级为 `pytest-qt` 驱动同临时实例真实 `MainWindow` 并在报告如实标注。
4. 在 GUI 中：**工具栏“导入”或菜单“文件 → 打开文件夹”**选择 `m1-inbox`；扫描完成后**不要查询**，直接点工具栏“归档”（或对应菜单动作）；在“保存完成”对话框确认 2 个文件、0 跳过（取证后关闭）。
5. 等作业到终态（不得在 OCR 期间关闭 GUI）：观察/只读查询临时 DB，确认 2 个 `archive_pdf_job` 均 `COMPLETED/B/INDEXED`、`attempt_count=1`、`archive_pdf_text_index` 11 行（S08 5 + S12 6）、`file_index` 2 行、lineage 2 个 ACTIVE、inbox 清空、库根 2 个 PDF；记录终态与日志。
6. 验证聚合搜索入口/快捷键当前行为：通过代码与 GUI 现场核实（打开聚合窗口、核对页签/结果是否仅外部站点）；记录键盘快捷键实际绑定（当前源码未发现 `QShortcut`/`QKeySequence`/`setShortcut`；入口为工具栏按钮与“工具→聚合搜索”菜单；对话框输入框 Enter 触发搜索；以现场为准）。不把本地检索/打开 PDF 纳入 M1。
7. 退出 GUI（终态后）；复核源 SHA、临时 DB/日志；清理运行中进程；产出 `m1-win-entry-report.md` + `m1-win-entry-result.json`（脱敏，不落正文）。
8. 记录待排期缺口：Win 聚合窗口缺“本地正文命中”区、`search_local_pdf_text` 接线与打开本地 PDF 回调；入口/快捷键行为记录。另：Win 关闭流程不停止 B queue worker 的缺口并入 M4。
9. 版本/文档：M1 规格 v1.0→v1.1；方案 v1.23；任务包 v1.1；证据 README、实施日志、测试基线；契约不变。跑 `tests/unit/archive_pdf`、`tests/test_query_aggregate_local.py`、`check_all.sh --fast --guards --ci`；确认无生产代码改动。

## 3. 证据字段

`m1-win-entry-result.json` 至少含：`baseline`, `temp_worktree`, `entrypoint`, `started_at`/`finished_at`, `samples`（ID/标准号/源/目标/源 SHA 不变）、`archive`（moved/failed、items、file_index 行数）、`queue`（PENDING 初始、attempt、worker 启动证据、终态、index_version、config hash、text index 行数/字符）、`gui`（进程/窗口/关键操作/是否 CUA 或降级）、`shortcut_check`（聚合搜索快捷键实际绑定与入口）、`gap`（Win 本地命中区/打开回调缺失）、`warnings`。不含 OCR 正文/片段/PDF 字节。

## 4. 失败/停止条件

- 临时 worktree 不能隔离数据；或 GUI 无法启动（环境）；CUA 授权超时且 pytest-qt 降级也无法完成（环境）；
- 需要修改生产代码/配置/schema/契约才能跑通；
- 扫描/归档/worker 出现非预期错误；源 SHA 被修改；归档被置 pending/跳过导致无作业；
- 任何触碰真实库/真实配置/生产的行为 → 立即停止；
- 环境级失败：暂停、记录、按任务包停止条件汇报；不把开发机验证说成目标生产验证；不把 Win 功能缺口计为 M1 失败。

## 5. 自检清单（执行前）

- [x] 基线 `e516c7ee`、临时 worktree、样本 SHA 匹配
- [x] 临时路径/`STANDARD_ROOT`/DB/日志隔离与临时 config 已确认
- [x] GUI 入口与真实用户操作路径（导入→直接归档）已确认；无生产代码改动
- [x] 证据字段/脱敏约束/停止条件已确认（CUA；超时降级 pytest-qt）
- [x] 版本回写与门禁命令已确认

## 6. 执行结果（2026-12-28）

- 真实 `main.py` GUI 经 CUA 启动；**CUA 授权成功，未降级 pytest-qt**。启动自检通过、窗口出现、B worker 启动（poll=5s）。
- CUA 导入 `m1-inbox` → 扫描 2/2 → **未查询直接归档**；“保存完成”显示“已归档 2 个文件，跳过 0 个”；入队 `created=2 existing=0 errors=0`。
- 终态：2/2 `COMPLETED/B/INDEXED`、attempt=1；`archive_pdf_text_index=11` 行（S12 6、S08 5）、3,911 字符；`file_index=2`、lineage=2；目标 SHA 与冻结原件一致；冻结原件未变；inbox 清空。
- 聚合搜索：工具栏按钮与“工具→聚合搜索”菜单可打开窗口；窗口只有“合并结果/站点明细”，无本地正文命中区/打开 PDF 回调；**未发现键盘快捷键绑定**（无 QShortcut/QKeySequence/setShortcut；输入框 Enter 仅触发外部聚合搜索）。
- 等待终态后才关闭窗口；无残留 PENDING/PROCESSING；进程退出码 0；退出时 `atexit` LogHandler 销毁 `RuntimeError` 为已知 PyQt 兼容噪声，非业务失败。
- 缺口：Win 本地正文命中/打开 PDF 记入 `docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`；关闭不停止 B worker 并入 M4。
- 证据：`docs/audits/evidence/2026-12-27-archive-pdf-mainline/m1/{m1-win-entry-report.md,m1-win-entry-result.json,m1-log-excerpt.txt,screenshots/}`；方案 v1.23、任务包 v1.1。
