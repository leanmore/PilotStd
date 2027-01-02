# CI 文档-only 快速通道验证记录（2027-01-02）

> 性质：**纯文档变更**。本 PR 只新增本文件（`docs/plans/*.md`），用来在真实流水线上验证 P0 文档-only 快速通道（PR #320，main `2304ade1`）；不改代码/配置/工作流/版本号。
> 预期数据在验证前只是预期，不得当作已实测；实测结果在运行后回填到本文件与 `docs/audits/evidence/2027-01-02-ci-pipeline-audit.md`。

## 1. 验证目标

1. **PR 侧**：纯文档 PR 的 `docs_only=true`；`test-frontend`、`test-gui-unit`×3、`test-gui-coverage`、`test-e2e`、`e2e-coverage`、`frontend-e2e`、`security-scan` 跳过；`change-scope`、`lint-fast (G-038)`、`test-backend`（fast 档）、`deep-gate-check`、`repo-compliance` 运行并成功；6 项必需检查全部通过。
2. **合并后 main push**：同样走文档-only 快速通道（`test-backend` fast；`test-frontend`/GUI/E2E 等跳过；`version` 因依赖被跳过而 skipped）；不触发 tag/docker/exe。
3. **对照**：P0 之前纯文档 PR #319 为 PR CI 13.4 分钟 + main push 20.6 分钟；P0 之后预期 PR CI 约 3.5–4 分钟、main push 约 3.5–4 分钟。

## 2. 实测记录

### 2.1 PR 侧

- PR：待填（本 PR 编号）
- CI/CD run：待填（run 号 / 状态 / 起止耗时）
- 各 job 结果：待运行后回填（重点：`test-backend` 用时与档位、`test-frontend` 是否 skipped、必需 6 项结果）
- Deep Gate run：待填

### 2.2 合并后 main push

- 合并提交：待填
- main push CI/CD run：待填（run 号 / 状态 / 耗时 / 哪些 job skipped）
- 预期：`test-backend` fast 档（约 3–4 分钟）、无 tag/docker/exe；Release Record 因无新 Release 不产出记录 PR。

## 3. 判定要点

- 必需检查仍产生 check-run（运行或 job 级 skipped）；不能因整条 workflow 未触发而 pending。
- 快速通道只由保守分类器触发：本次仅 `docs/plans/*.md`；若混入任何代码/配置/脚本/工作流/测试/`VERSION`，必须回退全量。
- 若实测与预期不符（例如 `test-frontend` 未跳过或 `test-backend` 跑了 full），先记录原因再决定是否合并/修复；不得把未达预期的结果写成已验证。

## 4. 后续

- P1/P2（PR #321）合入 main 后，再以纯文档 PR 验证：push/main 只跑 main 独有职责、`coverage-gate` 在文档-only 时跳过、GUI 分片均衡（代码 PR 实测）与静态检查去重；实测数字回填 `docs/audits/evidence/2027-01-02-ci-pipeline-audit.md` 与 `D:\PilotStd-archive\ci-pipeline-audit-20270102.md`。
