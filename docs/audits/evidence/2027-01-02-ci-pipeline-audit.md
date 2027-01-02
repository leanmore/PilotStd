# CI 流水线必要性审计与优化（2027-01-02）

> 性质：只读审计 + 后续分阶段优化（P0→P1→P2）。数据来源：GitHub Actions API（`/actions/runs`、`/actions/runs/{id}/jobs`、`/rules/branches/main`）、仓库 `.github/workflows/*.yml`、`scripts/check_all.sh`、`scripts/ci_test_tiers.py`、`scripts/check_g_038_legacy_errors.py`。
> 时间窗：2027-01-02 12:28–16:20（Asia/Shanghai）最近 60 条 workflow run；仓库为 public（标准 runner 不计费，成本=时间/延迟/注意力）。
> 用户决定（2027-01-02）：**A1 保留后端 fast 档的文档-only 快速通道；B1 main push 只补 PR 未跑的检查；C1 覆盖率验收放合并后/发版前（full 档）；D1 必需检查补充核心项**。P0/P1/P2 是实施顺序，全部实施。

## 1. 审计结论

1. **实际强制合并检查**：审计时 ruleset `main-protection` 仅要求 `test-frontend` + `deep-gate-check`；`test-backend`、GUI、E2E、覆盖率、安全扫描、`repo-compliance` 等不是 GitHub 必需检查。`gates.md` v2.65 所写“分支保护必需 check 仍是 test-backend”与实际不一致。
2. **纯文档与代码 PR 成本几乎一样**：4 个纯文档 PR（#312/#313/#318/#319）PR CI + main push 合计约 131 分钟；#319 为 13.4+20.6=34.0 分钟，#314 代码 PR 为 31.1 分钟。
3. **重复执行**：每个 PR 内 Ruff 全量 5 次、Mypy 4 次、Vulture 2 次（lint-fast、deep-gate 直接 + G-038、repo-compliance G-038、test-backend）；`test-gui-coverage` 在 PR fast 档无后端覆盖率数据却仍重跑 Ubuntu GUI 套件；main push 重跑 PR 已验的 fast 层。
4. **关键路径与取消浪费**：PR 关键路径是 `test-gui-unit (0)` 10.8–13.1 分钟（另两组 5.4–8.4）；main 关键路径是 `test-backend` full 9.4–13.9 分钟后串行 `test-gui-coverage` 5.9–7.9；main push 被下一次合并取消（#2445 14.3 分钟、#2455 17.9 分钟）白跑。
5. **判定**：不是单条检查“过严”（阈值与检查本身多数合理），而是**触发过宽 + 重复执行 + 关键路径不均衡**；优化方向是减少重复与按时长重排，不删检查、不降阈值。

## 2. 用户拍板的业务取舍（通俗版见仓库外归档 `ci-pipeline-audit-20270102.md`）

| 决定 | 内容 |
|---|---|
| A1 | `docs/**` + 仓库根 `*.md` 算纯文档；纯文档仍跑文档/治理门禁、必需检查与后端 fast 档（315 文件，含门禁自测与文档/发布记录相关回归）；代码/配置/脚本/工作流/测试/`VERSION` 全量。 |
| B1 | main push 只补 PR 未跑项：全量后端 + 合并覆盖率 + version/docker/exe；保留 `lint-fast` 兜底，不再重复前端/GUI/E2E/安全扫描等 fast 项（管理员直推 main 不自动重查快速项，仅 lint-fast + 次日 full 兜底）。 |
| C1 | PR 不跑合并覆盖率（51%/58% 阈值随 full 档在 main 执行）；PR 保留 Windows GUI 三组；覆盖率不达标在合并后/发版前暴露。 |
| D1 | 必需检查核心 4 项：`test-frontend`、`deep-gate-check`、`test-backend`、`repo-compliance`；另加 `change-scope`、`lint-fast (G-038)` 两个前置项，防止“前置失败 → 下游跳过 → GitHub 当成成功”的静默失效。 |

## 3. P0 实施（本文件同批）

- 新增 `scripts/ci_change_scope.py`：只读 git 判定 `docs_only`；`docs/**` 或仓库根 `*.md` 才算纯文档；空范围、base/head 无法解析、`git diff` 失败、`schedule`/`workflow_dispatch`、PR 打 `ci:full` 标签一律回退全量；脚本只读且始终退出 0。
- `.github/workflows/ci.yml`：新增首个 `scope` job（check 名 `change-scope`，`fetch-depth: 0`）；文档-only 时 `test-frontend`、`test-gui-unit`、`test-gui-coverage`、`test-e2e`、`e2e-coverage`、`frontend-e2e`、`security-scan` 整 job 跳过（job 级 skipped=成功）；`test-backend` 在文档-only 时（含 push main）只跑 fast 档；`lint-fast`、`deep-gate-check`、`repo-compliance` 照常运行；`version`/`docker`/`exe` 因依赖跳过而 skipped。
- 必需检查 6 项同步 ruleset，并在 `docs/governance/gates.md` v2.90 记录口径；`docs/governance/README.md`、`docs/ci-lessons.md` 同步。
- 回归：新增 `tests/test_ci_docs_only_lane.py`；`tests/test_ci_workflow_contract.py` 同步 job 顺序与 schedule 跳过断言。
- **预期**：docs-only PR 从约 13.4 分钟降到约 3.5–4 分钟；docs-only main push 从约 20.6 分钟降到约 3.5–4 分钟；Release Record 链路从约 32 分钟降到约 9 分钟。

## 4. P1 / P2 计划（后续同批/分批实施并回填实测）

- **P1**：main push 只跑 full 后端 + 覆盖率 + version/build + lint-fast；覆盖率计算与后端并行化（GUI 测试并行，小 job 合并覆盖率并卡阈值）以缩短 main 墙钟；`test-gui-coverage` 只在 full 档；Windows GUI 三组按历史耗时重新分组（或 4 组）。
- **P2**：静态检查去重（Ruff/Mypy/Vulture 各一处权威执行；`deep-gate.yml` 只保留治理守护与独有检查）；main push 取消策略复核；文档/契约测试同步。
- 每阶段用真实 run 验证耗时并回填本文件；未验证的预期不得写成已实现。

## 5. 边界

- 本审计不改生产、不改数据、不改 Release/tag；只影响 CI 执行方式。
- 规则与数据来自 2027-01-02 的 API/文件快照；后续若 ruleset/仓库可见性变化需重核。
- 纯文档快速通道的安全性依赖保守分类器与必需检查口径；任何不确定都回退全量。
