# Win 聚合搜索本地正文命中与打开本地 PDF · 证据索引（2026-12-28）

- 任务来源：`docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`（M1 方案 A 确认的 Win 缺口；2026-12-28 用户选择推进；**不新增快捷键**）
- 基线：`29a817ed`（M1–M4 收口）；实施提交 `921a1b5c`；分支 `feat/archive-pdf-model`
- 性质：开发机隔离临时 worktree + 真实 `main.py` GUI + CUA；**不是打包 exe/目标生产部署验证**；未写真实库/配置/生产；未 push/合并。
- 结论：**通过**——真实 Win 入口本地命中 `管道材料` 5 条、`公称直径` 6 条、空词 0 条；覆盖范围提示常驻；系统默认查看器打开对应 S08/S12 PDF（进程命令行核对）；数据库/PDF 未被修改。

## 产物

- `win-agg-report.md`：完整报告（实现、CUA 链路、打开核对、测试/门禁、限制）。
- `win-agg-result.json`：脱敏结构证据（环境、CUA 观察、打开核对、后置数据、检查项/限制）。
- `win-agg-log-excerpt.txt`：脱敏日志摘录（启动/worker/退出相关；无桌面账号/凭据/正文）。
- `screenshots/win-agg-local-hits-redacted.png`：本地命中页签截图；**命中片段列已整体遮挡**（避免 OCR 正文/片段入证据）。
- `screenshots/win-agg-local-empty.png`：本地空态（共 0 条/本地正文未命中/打开按钮禁用；无正文）。
- 临时实例：`C:\Temp\pilotstd-win-aggregate-20261228`（保留复核/不提交；原始日志、截图原件含桌面账号/片段，不入库）。

## 版本

- 执行规格：`docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-execution-boundary.md` v1.0→v1.1
- backlog：`docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md` → 已完成
- 方案：v1.26→v1.27（§5.12）；契约 v0.7 不变；任务包 v1.3 不变（本项为后续单独事项）
