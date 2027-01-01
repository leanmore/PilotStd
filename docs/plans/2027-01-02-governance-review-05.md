# 治理运行观察记录 · 第五轮（2027-01-02）

> 使用 `docs/templates/governance-review.md` 填写。窗口：GOV-13 Win 表格/弹窗守护收口（PR #303）与 GOV-14 PR fast 分层复核（本 PR）。生产部署仍待窗口，未执行。

## 基本信息

| 项 | 内容 |
|---|---|
| 记录日期/窗口 | 2027-01-02（Asia/Shanghai）；GOV-13/GOV-14 小批次 |
| 覆盖 PR/任务 | PR #303（GOV-13）；本 PR（GOV-14 fast/full 分层复核） |
| 记录人 | 本轮执行/复核 |
| 适用范围 | Win 表格/弹窗统一守护、PR fast 测试分层；不含生产部署/回填 |

## 1. 运行了什么

- **事前**：读 `tests/test_ui/test_win_table_dialog_unification.py`、`pilotstd/ui/pending_list_panel.py`、`pilotstd/ui/pending_query_dialog.py` 及其 `git log` 历史（`af8ab81f` B3 把最小尺寸改为 760×520）；GOV-14 读 `scripts/ci_test_tiers.py`、`tests/test_ci_workflow_contract.py` 与 `docs/ci-lessons.md` 2026-11-29 分层基线。
- **事中**：GOV-13 将待确认列表改为 `BaseTable(0, 4)`，守护期望同步为 B3 后的 760×520；定向测试 25 passed；完整本地门禁 `bash scripts/check_all.sh --fast --guards --ci` 通过。GOV-14 新增 `release-archive-ops` fast 分组与 4 个锚点，`scripts/ci_test_tiers.py --check` PASS。
- **事后**：核对 PR #303 CI（13 success / 3 skipped）与合并提交 `f0acd16e`；测量新增 4 个测试文件耗时；本 PR CI 与 main CI 结果见归档。
- **没有样本**：真实 GUI 交互（定向 GUI 测试为 `PILOTSTD_GUI_TEST=1` 的无头运行）；生产部署与部署后验收（DEP-01 待窗口）；CI 侧 fast 全层预算实测（只能读 step summary，本地复测见 §2）。

## 2. 观察到的事实（带证据）

| 观察 | 事实/证据 | 影响 |
|---|---|---|
| GOV-13 两项失败分别是“实现未统一”与“守护契约过期” | `pending_list_panel.py` 仍构造裸 `QTableWidget(0, 4)`；`pending_query_dialog.py` 的 760×520 来自 B3 `af8ab81f`（嵌入待确认面板时调整），守护仍写初始实现 540×320 | 前者改实现（`BaseTable(0, 4)`），后者更新契约（期望 760×520）；未回退产品尺寸 |
| GOV-13 修复验证 | 定向测试 `tests/test_ui/test_win_table_dialog_unification.py` + `tests/gui/test_pending_list_panel.py` 共 25 passed；本地完整门禁通过；PR #303 CI 13 success / 3 skipped / clean；合并提交 `f0acd16e` | 基线 2 项 GUI 失败关闭，守护恢复全绿 |
| GOV-14 缺口真实存在 | fast（309 文件）原不含 GOV-06 的 API/控制单测/CLI 回填测试与 REL-01 发布记录测试；`test_api_archive_pdf_backfill.py` 与 `test_archive_pdf_b_web_backfill.py` 在 PR fast 为绿、main full 才因 CI 全局 `STANDARD_ROOT` 失败（PR #298/#299 后） | PR fast 绿 ≠ main full 绿；关键新测试需要前移到 PR 层 |
| GOV-14 耗时测量（本地单文件串行） | API 回填 22.5s、控制单测 8.1s、CLI 回填 6.4s、发布记录 1.6s，合计 **38.6s**；fast 309→313、锚点 22→26、`--check` PASS | 增量 38.6s 对比 `FAST_BUDGET_SECONDS=360` 观测口径约 +10.7%；选择“前移到 fast”而不是要求每个 PR 打 `ci:full` |
| 本地 fast 全层复测（313 文件，Windows、`-n 4`） | 墙钟 **491.1s**，junit 累计 **488.3s**；**3954 passed / 4 failed / 6 skipped**；4 failed 均在既有 fast 文件（`tests/test_check_g_065_ui_test_imports.py` 3、`tests/test_check_site_capabilities.py` 1），在干净 main `f0acd16e` 单独复跑同样 4 failed（Windows 子进程 `stdout` 编码/None）；CI Linux 历次通过 | 与本次 4 个文件的加入无关；本地全层累计读数高于 360s 观测预算，但这在改动前已存在（非本 PR 引入），预算判定以 CI step summary 为准 |
| 生产未部署 | DEP-01 仍开放；只读 `/api/health` 仍 v0.284.0（`6d17740d…`）、schema 101、status ok | 不能写“已部署”；待用户窗口/执行通道 |

## 3. 判断：问题出在哪一层

- [x] **规则/门禁被真实运行且有效**：GOV-13 守护测试抓到真实构造点与契约过期；GOV-14 是被 main full 真实失败暴露的分层缺口，不是臆测。
- [x] **承载物缺口**：分层清单“新增测试默认进 full”本身是覆盖兜底设计，但关键新测试未及时前移；`scripts/ci_test_tiers.py` 的 `GROUPS`/`REQUIRED_FAST_FILES` 已补分组与锚点。
- [ ] 规则缺失：不新增门禁；PR fast/full 分层语义与必需检查均不变。
- [ ] 外部环境/任务类型变化：无。

## 4. 修正决定

| 观察/根因 | 修正动作 | 改变的承载物 | 负责人/触发条件 | 证据 |
|---|---|---|---|---|
| 待确认列表构造裸 `QTableWidget`；守护期望过期 | 改用 `BaseTable(0, 4)`；守护期望同步 760×520（不回退尺寸） | `pilotstd/ui/pending_list_panel.py`、守护测试、`docs/architecture/modules/ui.md`、开放项台账 | 已修复 | PR #303、merge `f0acd16e` |
| fast 未覆盖 GOV-06/REL-01 关键新测试 | 新增 `release-archive-ops` 分组（4 个 exact 选择器）并加入 `REQUIRED_FAST_FILES`；实测累计 38.6s | `scripts/ci_test_tiers.py`、`docs/governance/gates.md`、`docs/ci-lessons.md`、开放项台账、本记录 | 本 PR；后续按 CI step summary 复核 | `--check` PASS、本地实测 |
| 生产部署未执行 | 保持 DEP-01 开放；不把发布写成部署 | 开放项台账 DEP-01 | 用户提供生产窗口/执行通道后按 runbook 部署 + 验收 | 只读 health |

- 本轮不调整的项及理由：`FAST_BUDGET_SECONDS=360` / `FAST_MAX_FILES=320` 不改（本 PR 只前移 4 个已实测文件，全层预算以 CI step summary 为准；若 CI 持续超预算，按 `ci-lessons` 约定重新测时后再调）；不改 Branch protection；不处理 DEP-01（待窗口）；不顺手做 GOV-09..GOV-12（各自独立 PR/窗口）。
- 仍开放项：GOV-07（持续复核）、GOV-09..GOV-12（Win 通知/业务日期/QDateEdit/fetch_failures 时区）、DEP-01（生产部署待窗口）。
- 下一次观察重点：下一次相关 PR 的 `test-backend` fast 是否真实运行这 4 个文件；main full 是否仍出现 PR fast 未暴露的失败；CI fast 预算是否超限；Win 日期/通知剩余项；生产部署窗口。

## 5. 结论

- **规则/承载物是否在真实任务中被使用**：是。守护测试、本地完整门禁、PR CI、main CI、分层 `--check` 都真实运行；GOV-09..12 之外的 GUI 失败已清零。
- **是否减少同类问题/提前发现时点**：GOV-13 修复了 2 项既有失败；GOV-14 把两次 main 失败对应的测试面前移到 PR fast（本 PR 的 `test-backend` fast 即运行 313 文件含这 4 个），同类 env 隔离问题理论上会在 PR 阶段暴露——是否奏效以下一次相关改动的 PR fast 结果为准（**尚未在真实失败场景中验证**）。
- **什么情况下需要重新审视本框架**：fast 再次漏掉关键回归；加入 4 文件后 CI fast 预算持续超限；守护测试再次与产品公开表面不一致（优先更新契约并记录理由）。
