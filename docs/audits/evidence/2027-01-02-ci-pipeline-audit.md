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

## 4. P1 / P2 实施（同批；实测回填见 §6）

- **P1（B1 main push 瘦身）**：push 时不再重跑 `test-frontend`、`test-gui-unit`×3、`test-e2e`、`e2e-coverage`、`frontend-e2e`、`security-scan`（`if` 增加 `github.event_name != 'push'`）；`repo-compliance` 在 push 仅在文档-only 时运行（保留 docs-only push 的文档/治理门禁）；`test-backend`（full）+ `lint-fast` 始终运行。`version` 的 `needs` 改为 `[scope, lint-fast, test-backend, test-gui-coverage, coverage-gate]`：原依赖含 push 时被跳过的 fast job，GitHub 会把 version 一并跳过 → 发版被静默跳过；新依赖保证只有 main 独有职责成功才打 tag/构建，docs-only push 时覆盖率 job skipped → version 自动 skipped。
- **P1（C1 覆盖率后置 + 并行）**：`test-gui-coverage` 改为并行 job（`needs: [scope, lint-fast]`），只在 `full_tier=true`（push main / PR `ci:full` / dispatch）运行并只产出 GUI `.coverage`（`gui-coverage-data`）；新增 `coverage-gate`（`needs: [scope, lint-fast, test-backend, test-gui-coverage]`，`if: always() && full_tier == 'true' && 两者 result == 'success'`）下载 `coverage-data` + `gui-coverage-data`，`coverage combine` 后执行原阈值 51/58 与 handler 95/20（阈值不变）。PR 默认 fast 档不再重跑 Linux GUI 覆盖率；schedule 仍只跑 lint + 后端 full（覆盖率跳过）。
- **P1（GUI 分片均衡）**：新增 `scripts/ci_gui_shards.py` + `scripts/ci_gui_shard_weights.json`（权重来自 2027-01-02 两次 run × 3 分片 job 日志逐测试时间戳，113 个非 e2e 文件，平均值）；三组按 LPT 贪心分配，实测权重合计每组约 7.0 分钟（原 shard 0 10.8–13.1 分钟）；`test_regression_architecture.py` 仍由 shard 0 追加。e2e 文件不参与分片，单元分片命令加 `-m "not e2e"`（原 `--ignore-glob` 对显式文件列表不生效，e2e 用例被重复执行）；e2e 只由 `test-e2e`（`-m e2e`）执行。
- **P2（静态检查去重）**：`lint-fast` 成为 Ruff/Mypy/G-038 + G-020 Vulture 唯一权威执行点（`pip install ruff mypy vulture`；G-038 + vulture 全量）；`deep-gate.yml` 只跑 `bash scripts/check_all.sh --guards`（G-030/G-032/G-033/G-037/G-056/schema），不再跑 `--deep`；`repo-compliance` 移除重复 G-038（保留 G-030/G-032/G-033/G-037）；`test-backend` 移除 Ruff/Vulture 步骤；检查口径与 job/check 名不变；`--deep` 仍可用于本地/手动全量静态检查。
- **P2（取消策略）**：`cancel-in-progress` 维持按事件+ref 分组（main push 变短后取消浪费相应减少；未改为排队）。
- **回归**：新增 `tests/test_ci_pipeline_efficiency.py`；`tests/test_ci_workflow_contract.py`、`tests/test_ci_pr_gate_config.py`、`tests/test_ci_docs_only_lane.py` 同步；`docs/governance/gates.md` v2.91/v2.92、`docs/governance/README.md`、`docs/ci-lessons.md` 同步。
- 每阶段用真实 run 验证耗时并回填 §6；未验证的预期不得写成已实现。

## 5. 边界

- 本审计不改生产、不改数据、不改 Release/tag；只影响 CI 执行方式。
- 规则与数据来自 2027-01-02 的 API/文件快照；后续若 ruleset/仓库可见性变化需重核。
- 纯文档快速通道的安全性依赖保守分类器与必需检查口径；任何不确定都回退全量。

## 6. 实测回填（2027-01-02，Asia/Shanghai）

| 场景 | 改造前（同窗口实测） | 改造后（实测） | 证据 |
|---|---|---|---|
| 纯文档 PR | #319：13.4 分钟 | **4.22 分钟**（PR #322）：`change-scope` 0.1m、`lint-fast` 0.3m、`repo-compliance` 0.5m、`test-backend` fast 3.8m；`test-frontend`/GUI 单元/GUI 覆盖率/E2E/覆盖率/安全共 7 项 skipped；6 项必需检查通过 | PR #322、run `#2462`（id `53278333284`）；Deep Gate `#648` success 0.88m |
| 纯文档 main push | #319：20.6 分钟 | **4.58 分钟**（main `437dc6c3`）：`change-scope` 0.1m、`lint-fast` 0.4m、`repo-compliance` 0.6m、`test-backend` fast 3.9m；其余（含 `version`/`docker`/`exe`）全部 skipped；未打 tag、未发版 | run `#2463`（id `53278875287`） |
| 全量档代码 PR（`ci:full`，验证 P1 覆盖率并行与分片） | 改造前 fast 代码 PR 约 11.1–15.1 分钟（无合并覆盖率、无 full 后端） | **14.33 分钟**（PR #321）：`test-backend` full 13.2m 与 `test-gui-coverage` 7.5m **并行**；`coverage-gate` 0.2m success；GUI 分片 **9.2 / 6.6 / 8.6m**（原 13.1 / 7.3 / 5.4）；fast 检查全部 success | PR #321、run `#2461`（id `53278093657`） |
| main push（P1 代码） | 同类代码 push 16.1–19.8 分钟（#314/#316）；发布 run 28.4 分钟 | **10.08 分钟**（main `15ac0b97`）：`test-backend` full 9.0m、`test-gui-coverage` 5.7m 并行、`coverage-gate` 0.3m success、`version` 0.1m success（bumped=false，`docker`/`exe` skipped）；前端/GUI 单元/E2E/覆盖率/安全/合规在 push 全部 skipped；`lint-fast` 0.4m | run `#2464`（id `53279755260`） |
| Deep Gate（P2 去重后） | 1.0–1.3 分钟 | **0.52 分钟**（PR #321）；P0 PR（#320）为 0.97m | Deep Gate run `#647` |
| P1 合入后的纯文档 PR #323 与合并后 main push | — | PR run `#2465` 3.03m；amend 后最终 head 的 run `#2466` **4.43m**（`coverage-gate`/`test-gui-coverage` skipped、`test-backend` fast、6 项必需检查通过）；合并 `49d98473` → main push run `#2467` **4.37m**（change-scope 0.1、lint-fast 0.5、repo-compliance 0.3、test-backend fast 3.8；`version`/`docker`/`exe` skipped，fast 层 skipped） | PR #323、run `#2465`/`#2466`；run `#2467` |
| Release Record 自动文档 PR 链路 | 约 32 分钟（#318：13.1 + Deep Gate 1.0 + main 17.9） | **未再次实测**（需下一次正式发布触发）；按 docs-only 同一路径预期约 9 分钟，未验证 | 待下一次正式发布 |

### 回填 PR 实测（P1 合入后）

- PR `#323`（`docs/ci-audit-measurements`，只改 `docs/**`）：首次 run `#2465` wall **3.03 分钟**；amend 回填后最终 head `b9148fa2` 的 run `#2466` wall **4.43 分钟**、**success**；`change-scope`、`lint-fast (G-038)`、`repo-compliance`、`test-backend`（fast）success；`test-frontend`/GUI 单元/GUI 覆盖率/E2E/覆盖率/安全 skipped；`coverage-gate` skipped（`full_tier=false`）；`version`/`docker`/`exe` skipped（PR 事件）；6 项必需检查通过（`test-frontend` = job 级 skipped=成功）。
- 合并提交 `49d98473` → main push run `#2467` wall **4.37 分钟**、**success**：`change-scope` 0.1m、`lint-fast` 0.5m、`repo-compliance` 0.3m、`test-backend` fast 3.8m；`test-gui-coverage`、`coverage-gate`、`version`、`docker`、`exe` 与 fast 层全部 skipped；未打 tag、未发版。

### 结论与未验证项

- **已验证**：纯文档 PR/main push 快速通道（A1，PR 3.03–4.43 分钟、main push 4.37–4.58 分钟）；必需检查 6 项与 ruleset 同步（D1）；main push 瘦身与 version 依赖（B1，10.08 分钟、version 正常判定 bumped=false）；覆盖率后置并行与阈值保留（C1，coverage-gate success，51/58/95/20 未降）；GUI 分片均衡（9.2 分钟 vs 13.1）；静态检查去重（Deep Gate 0.52m；Ruff/Mypy/G-038/Vulture 仅 lint-fast）；P1 合入后纯文档 PR（#323）与 main push（#2467）行为符合预期（coverage-gate/test-gui-coverage/version/docker/exe skipped）。
- **未验证/边界**：常规（非 `ci:full`）代码 PR 的分片关键路径按 #2461 的 9.2 分钟推得，未单独实测（下次代码 PR 可复核）；Release Record 下一次发布链路待验证；管理员绕过 PR 直推 main 时 fast 层不自动重查（B1 已接受的取舍，仅 lint-fast + 次日 full 兜底）；`coverage-gate` 的 `coverage combine` 在真实 full 档已成功（run #2461/#2464）。

## 7. 未验证/边界登记（含启动时机）

> 与归档登记表 `D:\PilotStd-archive\prep-20270103\UNVERIFIED-REGISTER.md` 同步；本表为 **CI 优化**未验证项，部署/数据窗口项（T0–T5）见该归档。**启动时机**：CI 项按下一次对应事件触发；窗口项按 T0（到家、未部署）→ T1（部署后验收）→ T2（只读盘点）→ T3（用户决策）→ T4（执行）→ T5（收口）执行。

| ID | 未验证/边界 | 启动时机 | 验证动作 / 判据 |
|---|---|---|---|
| CI-UV-01 | Release Record 自动文档 PR 链路在优化后的耗时与行为（未再次实测；预期 PR≈3–4.4m + main≈3.3–4.6m） | **下一次正式发布**（VERSION 前跳 → Release 成功 → 自动 PR） | 记录自动 PR 的 CI/CD、Deep Gate、main push 用时与检查结果；必需 6 项通过、auto-merge 正常、记录入库；未走 docs-only 需查原因 |
| CI-UV-02 | 普通（非 `ci:full`）代码 PR 的关键路径（按分片实测 9.2/6.6/8.6 推得，未单独实测；#321 走的是 `ci:full` 全量档 14.33m） | **下一次不贴 `ci:full` 的代码 PR** | PR CI 预期约 9.5–10.5 分钟；GUI 三组应接近（max≈9–10m）、`test-backend` fast、6 项必需通过；若 max 分片 >11m 或失衡 → 更新 `ci_gui_shard_weights.json` |
| CI-UV-03 | 管理员绕过 PR 直推 main（B1 已接受：push 时 fast 层不自动重查，仅 lint-fast + 次日 full 兜底） | 仅当发生直推（不建议；ruleset 要求 PR，管理员有 bypass 能力） | 手动触发 `workflow_dispatch`（会跑 fast 层 + full 后端 + 覆盖率）或等次日 02:00 full；台账记录；不依赖“下次 PR 自然补” |
| CI-UV-04 | 覆盖率不达标改为合并后/发版前暴露（C1 取舍） | **首次 full 档覆盖率不达标**（或首次 `coverage-gate` 红） | 查 `coverage-gate`/pytest 日志定位缺口；修复后再 push；不降低 51/58/95/20 阈值、不绕过 `coverage-gate` |
| CI-UV-05 | main push 后端耗时波动（实测 full 后端 9.0–13.2m；push 墙钟预计约 10–14.5m） | **每次代码 push**（重点看未来 3 次） | 记录 `test-backend` 与 push 墙钟；持续 >15m 或失败按普通 CI 故障排查，用数据判断 |
| CI-UV-06 | GUI 分片权重漂移/新增 GUI 测试（新文件用中位数兜底，不丢测但均衡可能变差） | 下次**大幅新增/改动 `tests/gui/`**，或任一分片 >11m | `python scripts/ci_gui_shards.py --stats` 看三组差异；必要时用新 run 日志重算权重并跑分片测试 |
| CI-UV-07 | 静态检查去重后的“故意失败”路径（未做负向 CI 演练） | **下一次静态错误 PR**（ruff/mypy/vulture/治理） | 静态类在 `lint-fast` 红并阻断下游；治理类在 `deep-gate-check` 红；可本地 `bash scripts/check_all.sh --deep` 全量复核 |
| CI-UV-08 | CI 变更后的下一次正式发布构建链路（本轮未触发 version/docker/exe 真实发布） | **下一次 VERSION 前跳/正式发布** | 验证 `version` 成功、`docker`/`exe` 执行并上传、tag/Release 正确、Release Record 入库；对照 #317 路径 |
| CI-UV-09 | 纯文档跳过代码测试的极端情况（若未来测试读取文档内容并因文档改动失败，可能只在次日 full 或下次代码 PR 暴露；当前保留文档/治理门禁 + `test-backend` fast） | **每日 02:00 full** 或下一次代码 PR；若 docs-only 合并后 full 红即复盘 | 确认是否文档内容导致、补跑 full；评估是否把该测试加入文档快速通道保留集；不是放宽门禁 |
| CI-UV-10 | `cancel-in-progress` 未改（仍按事件+ref 取消旧 run；main push 变短后浪费减少） | 连续合并/发布窗口时观察 | 记录被取消 run 时长；若仍长时浪费，再评估排队/合批 |
