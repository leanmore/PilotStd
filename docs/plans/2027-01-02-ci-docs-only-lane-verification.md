# CI 文档-only 快速通道验证记录（2027-01-02）

> 性质：**纯文档变更**。本 PR 只新增本文件（`docs/plans/*.md`），用来在真实流水线上验证 P0 文档-only 快速通道（PR #320，main `2304ade1`）；不改代码/配置/工作流/版本号。
> 预期数据在验证前只是预期，不得当作已实测；实测结果在运行后回填到本文件与 `docs/audits/evidence/2027-01-02-ci-pipeline-audit.md`。

## 1. 验证目标

1. **PR 侧**：纯文档 PR 的 `docs_only=true`；`test-frontend`、`test-gui-unit`×3、`test-gui-coverage`、`test-e2e`、`e2e-coverage`、`frontend-e2e`、`security-scan` 跳过；`change-scope`、`lint-fast (G-038)`、`test-backend`（fast 档）、`deep-gate-check`、`repo-compliance` 运行并成功；6 项必需检查全部通过。
2. **合并后 main push**：同样走文档-only 快速通道（`test-backend` fast；`test-frontend`/GUI/E2E 等跳过；`version` 因依赖被跳过而 skipped）；不触发 tag/docker/exe。
3. **对照**：P0 之前纯文档 PR #319 为 PR CI 13.4 分钟 + main push 20.6 分钟；P0 之后预期 PR CI 约 3.5–4 分钟、main push 约 3.5–4 分钟。

## 2. 实测记录

### 2.1 PR 侧

- PR：`#322`（`docs/ci-docs-only-lane-verification`）
- CI/CD run：`#2462`（run id `53278333284`），**success**；开始 17:26:59 → 结束 17:31:12（Asia/Shanghai），wall **4.22 分钟**（对照 #319 纯文档 13.4 分钟）
- 各 job：`change-scope` 0.1m、`lint-fast (G-038)` 0.3m、`repo-compliance` 0.5m、`test-backend` 3.8m（**fast 档**）success；`test-frontend`、`test-gui-unit`、`test-gui-coverage`、`test-e2e`、`e2e-coverage`、`frontend-e2e`、`security-scan` 共 7 项 skipped（job 级跳过=成功）；`version`/`docker`/`exe` skipped（PR 事件不跑）。6 项必需检查通过（`change-scope`、`lint-fast (G-038)`、`test-frontend`[skipped]、`deep-gate-check`、`test-backend`、`repo-compliance`）。
- Deep Gate run：`#648`（run id 见 Actions），success，wall 0.88 分钟。

### 2.2 合并后 main push

- 合并提交：`437dc6c3`（PR #322 squash）。
- main push CI/CD run：`#2463`（run id `53278875287`），**success**；开始 17:32:15 → 结束 17:36:50，wall **4.58 分钟**（对照 #319 20.6 分钟）。
- 各 job：`change-scope` 0.1m、`lint-fast (G-038)` 0.4m、`repo-compliance` 0.6m、`test-backend` 3.9m（**fast 档**）success；`test-frontend`、`test-gui-unit`、`test-gui-coverage`、`test-e2e`、`e2e-coverage`、`frontend-e2e`、`security-scan`、`version`、`docker`、`exe` 全部 skipped。未打 tag、未发版；Release Record 因无新 Release 不产出记录 PR。

### 2.3 P1 合入后的补充验证（PR #321，`ci:full`）

- PR：`#321`（`refactor/ci-pipeline-efficiency`，标签 `ci:full` 强制 full 档）；CI/CD run `#2461`（run id `53278093657`），**success**；wall **14.33 分钟**。
- `test-backend` full 13.2 分钟；`test-gui-coverage` 7.5 分钟（与后端并行，`needs: [scope, lint-fast]`）；`coverage-gate` 0.2 分钟 **success**（合并两份覆盖率并保留 51/58/95/20 阈值）；`test-gui-unit` 三组实测 9.2 / 6.6 / 8.6 分钟（改造前 13.1 / 7.3 / 5.4；关键路径 13.1→9.2 分钟）；`deep-gate-check` 0.52 分钟（改造前 1.0–1.3 分钟）；fast 检查（前端、E2E、覆盖率、安全、合规）全部 success。

### 2.4 P1 合入后 P1 代码的 main push（run #2464）

- run `#2464`（run id `53279755260`，main `15ac0b97`）：main push 只运行 `change-scope`、`lint-fast (G-038)`、`test-backend`（full）、`test-gui-coverage`、`coverage-gate`、`version`；其余 fast 层 job skipped；`repo-compliance` 在代码 push skipped。实测数据与 `coverage-gate`/`version` 结果见 `docs/audits/evidence/2027-01-02-ci-pipeline-audit.md` §6。

### 2.5 本回填 PR（P1 合入后的纯文档 PR）与合并后 main push

- 回填 PR `#323`（`docs/ci-audit-measurements`）只改 `docs/**`：首次 run `#2465` **3.03 分钟**；amend 后最终 head `b9148fa2` 的 run `#2466` **4.43 分钟**、**success**；`docs_only=true`、`full_tier=false`；`test-backend` fast；`test-gui-coverage` 与 `coverage-gate` skipped（`coverage-gate` 只在 full_tier 且两项测试 success 时运行）；`test-frontend`/GUI 单元/E2E/覆盖率/安全 skipped；6 项必需检查通过。
- 合并提交 `49d98473` 后 main push run `#2467`：**4.37 分钟**、**success**；只运行 `change-scope` 0.1m、`lint-fast` 0.5m、`repo-compliance` 0.3m、`test-backend` fast 3.8m；`test-gui-coverage`/`coverage-gate`/`version`/`docker`/`exe` 与 fast 层全部 skipped；未打 tag、未发版。

## 3. 判定要点

- 必需检查仍产生 check-run（运行或 job 级 skipped）；不能因整条 workflow 未触发而 pending。
- 快速通道只由保守分类器触发：本次仅 `docs/plans/*.md`；若混入任何代码/配置/脚本/工作流/测试/`VERSION`，必须回退全量。
- 若实测与预期不符（例如 `test-frontend` 未跳过或 `test-backend` 跑了 full），先记录原因再决定是否合并/修复；不得把未达预期的结果写成已验证。

## 4. 后续

- P1/P2（PR #321）已于 2027-01-02 合入 main（`15ac0b97`）；`ci:full` 代码 PR #321 验证了覆盖率并行合并/阈值保留（`coverage-gate` 0.2m success）与 GUI 分片均衡（9.2/6.6/8.6m）；P1 代码 main push #2464 验证了 push 瘦身与 version 依赖（10.08m、version success、docker/exe skipped、fast 层 skipped）。
- 本回填 PR 与下一次正式发布分别用于验证「P1 合入后的纯文档 PR/main push」与「Release Record 文档 PR 链路」；实测数字回填 `docs/audits/evidence/2027-01-02-ci-pipeline-audit.md` §6 与 `D:\PilotStd-archive\ci-pipeline-audit-20270102.md`。未单独实测的项（常规非 `ci:full` 代码 PR 耗时、下一次发布链路）已在 §6 边界中标注。
