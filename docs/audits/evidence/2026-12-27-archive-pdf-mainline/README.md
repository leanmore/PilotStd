# 归档 PDF 双层索引 · 主线推进证据（M1–M4）

- 任务包：`docs/plans/2026-12-27-archive-pdf-mainline-task-package.md`（v1.0 → 里程碑升级）
- 基线：`e516c7ee`（`feat/archive-pdf-model`）；关联方案 v1.23、契约 v0.6
- 说明：本目录为 M1–M4 的阶段报告、脱敏 JSON、日志摘录与截图。证据不落 OCR 正文/片段/PDF 字节；样本文档不在仓库。

## M1 · Win 端真实入口验证（2026-12-28，方案 A）

- 范围：开发机隔离临时 worktree 中真实 `main.py` GUI；启动 → 扫描 → GUI 归档 → B 入队 → worker → DB/index 终态；本地检索/打开 PDF 归 M2 Web。
- 结果：**通过**；S08/S12 两份冻结样本归档 2、跳过 0；2/2 `COMPLETED/B/INDEXED`、attempt=1；索引 11 行/3,911 字符；目标 SHA 与冻结一致；CUA 全程使用，未降级；等待终态后关闭，无残留 PENDING/PROCESSING。
- 聚合搜索：窗口/工具栏按钮/工具菜单存在；只有“合并结果/站点明细”，无本地命中区/打开 PDF 回调；未发现键盘快捷键绑定（输入框 Enter 仅触发外部搜索）。
- 缺口：Win 本地命中区/打开 PDF 回调 → `docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`（待排期，不计 M1 失败）；关闭不停止 B worker → 并入 M4。
- 产物：`m1/m1-win-entry-report.md`、`m1/m1-win-entry-result.json`、`m1/m1-log-excerpt.txt`、`m1/screenshots/`。
- 版本：M1 规格 v1.0→v1.1；方案 v1.22→v1.23；任务包 v1.0→v1.1；契约 v0.6 不变。

## M2 · Web 构建产物验证

（待执行）

## M3 · FTS 评估

（待执行）

## M4 · 队列可靠性设计与实现

（待执行）
