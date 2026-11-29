# P2 清理 lane 报告（2026-11-29）：非外部阻塞遗留项盘点与处置

> 分支：`feat/p2-cleanup`（基于 `origin/main` = `eb47f604`，VERSION 0.213.0 → 本 lane 升至 0.216.0）。
> 执行范围：只改本 worktree `C:\Temp\wt-clean`；未触碰主工作区。
> 本报告是本次盘点的唯一产出，逐项证据均可按「命令 / 文件行 / 提交」复核。

## 1. 结论摘要（数字先行）

- **盘点编号域：共 132 项** = `NEW-01`~`47`（47）+ `T`（8，含 4 个别名）+ `G-01`~`48`（48）+ `V`（17）+ `DT-01`~`12`（12）。
- **处置结果**：
  - **已闭合 114**（其中 **本次回写 11**，此前已闭合 103）；
  - **本次修复 3**（NEW-47、NEW-45 余项、NEW-35 余项）；
  - **保留 15**（外部阻塞 / 冻结 / 触发式 / 写域受限，逐条给理由）。
  - 校验：114 + 3 + 15 = **132**。
- 另有 `03-open.md` 的 **A 组 24 个编号**（非本次编号域统计口径，但属同一台账）：
  **16 已闭合/已接受 + 8 保留**（A-5/A-22/A-27/A-32/A-46/A-52/A-54/A-55，见 §6）。
- **结论**：除 §5 保留项外，**台账中已无不依赖外部输入/生产窗口/产品决策的未完成项**；
  NEW-47（CI 假红诊断）已真正闭环，本轮并修掉其「重跑路径遇含空格 nodeid 必失败」的隐藏缺口。

## 2. 盘点方法（可复现）

1. 入口文档（用户指定）：
   - `docs/debt/03-open.md`
   - `docs/plans/2026-11-25-final-debt-inventory.md`
   - `docs/plans/2026-11-26-deep-scan5.md`
2. 沿上述文档的引用展开台账：`docs/debt/06-full-inventory.md`（NEW-*）、
   `docs/debt/04-watch.md`（V-*）、`docs/debt/00-global-issues.md`（G-*）、
   `docs/design-token-audit.md`（DT-*）、`docs/plans/2026-11-26-batch15-decisions.md`。
3. 与当前 main 代码核对（不只信台账）：
   - 门禁实测：`check_g_010` / `check_g_012` / `check_g_032` / `check_g_050` / `check_design_tokens` /
     `check_docs_drift` / `audit_design_tokens --check`；
   - 代码抽检：`git grep` 关键实现点（NEW-01/06/09/10/39/40、V-18、DT-03/05、A-27 等）；
   - 历史提交：`git log`/`git show`（批次 9~13、NEW-47、golden 归一 3 个提交）；
   - 部署取证：`docs/ops/2026-11-26-batch14-notification-closeout.md`、
     `docs/ops/batch12-superseded-by-rule-a-execution.md`、`docs/ops/2026-11-29-a46-recovery-attempt.md`。
4. 编号提取脚本（临时、未入仓）对 8 份台账去重，得到 §1 的 132 项；
   `T-16/T-21/T-31/T-35` 分别与 `D-1/V-2/V-6/V-3` 同源（别名），已在表中注明，不重复处置。

## 3. 编号域总览

| 前缀 | 编号数 | 已闭合 | 本次修复 | 保留 | 说明 |
|---|---:|---:|---:|---:|---|
| NEW | 47 | 43 | 3 | 1 | NEW-01~46 属批次 3/5/6/7/8；NEW-47 本轮闭环+加固 |
| T | 8 | 7 | 0 | 1 | T-16/21/31/35 为别名；T-38/40/42/43 独立 |
| G | 48 | 48 | 0 | 0 | 其中 7 项本轮回写（G-03/25/27/28/33/35/43） |
| V | 17 | 8 | 0 | 9 | 4 项本轮回写（V-6/16/19/20） |
| DT | 12 | 8 | 0 | 4 | DT-03/05/06/08/09/10/11/12 已闭合/接受 |
| **合计** | **132** | **114** | **3** | **15** | — |

## 4. 处置明细

### 4.1 本次修复（Y=3，代码/门禁/文档计数）

| # | 项 | 处置 | 证据 |
|---|---|---|---|
| 1 | **NEW-47** CI 假红诊断 | **闭合 + 修缺口**：① 现实现已在 main（首跑失败→只重跑失败 nodeid 一次→summary always）；② 本轮发现并修复「重跑路径失效」：本仓 **250 个**参数化用例的 nodeid 含空格（`test_x[API 610-2004]`），旧写法 `pytest $(cat /tmp/failed_nodes.txt)` 会被 shell 词分割 → 重跑命令直接报错，真 flake 仍判红；③ 解析抽为可单测脚本 `scripts/ci_failed_nodes.py`，workflow 改 `mapfile` + bash 数组；④ summary 增加 `RETRY_OUTCOME`，区分「flake 已消化」与「真失败」；⑤ golden 跨平台归一口径补单测锁定 | `.github/workflows/ci.yml`（`Retry failed backend tests once` / `Backend failures summary` 段）；`scripts/ci_failed_nodes.py`；`tests/test_ci_failed_nodes.py`（12 例）；`tests/test_ci_backend_flake_guard.py`（6 例）；`tests/golden/test_golden.py`（`TestGoldenNormalization` 7 例）；`docs/governance/gates.md` G-031 段 2026-11-29 补记 |
| 2 | **NEW-45 余项** G-010 警告档棘轮 | 实测 `[STALE]` 2 条，按实测收紧基线：`web/src/views/TaskView.vue` 475→472、`pilotstd/manager/facade/_organize.py` 436→417；复跑 `[STALE]` 归零 | `scripts/g010_warn_baseline.json`；`python scripts/check_g_010_code_size.py` → PASS（无 STALE）；`docs/governance/gates.md` G-010 段 |
| 3 | **NEW-35 余项** 设计令牌计数四处不一致 | 以 `scripts/design_token_baseline.json` 为唯一事实源回写 `03-open.md` A-52：A=0 / B=136 / C=567（实测 703 条）；其余两处（`docs/design-token-audit.md`、`docs/technical-debt.md`）不在本 lane 写域，登记为后续 lane | `python scripts/audit_design_tokens.py --check` → `A=0 B=136 C=567 D=0`；`docs/debt/03-open.md` A-52 行 |

### 4.2 本次回写闭合（X=11：此前已完成、台账未更新）

| # | 项 | 回写后的状态 | 证据 |
|---|---|---|---|
| 1 | **NEW-47** | 已闭合（2026-11-29，含加固） | 见 §4.1 #1；`docs/debt/06-full-inventory.md` NEW-47 段 |
| 2 | **G-03** 健康检查探针 probe_pending | 已闭合：根因同 G-26（适配器从未返回结果，非探针缺陷） | `00-global-issues.md` G-26；`docs/ops/2026-11-26-batch14-notification-closeout.md`（`probe_all` 0 失败） |
| 3 | **G-25** 探针自动发现执行未改善 | 已查清（非缺陷）：G-26 已定性 | `00-global-issues.md` G-26 行 |
| 4 | **G-27** `scan-and-index` file_missing 扫描逻辑 | 已闭合：A-46 时间盒重取 0/6 证明文件确实不存在，非扫描匹配缺陷 | `docs/ops/2026-11-29-a46-recovery-attempt.md` |
| 5 | **G-28** `superseded_by` 方向迁移 | 已闭合：2026-11-25 批次 12 按规则 A 执行（清除 9,959 行 / 反填 9,510 行 / 零丢失） | `docs/ops/batch12-superseded-by-rule-a-execution.md` |
| 6 | **G-33** `superseded_by` 规则决策 | 已闭合：规则 A 已落地执行 | 同上 |
| 7 | **G-35** 迁移脚本待授权 | 已闭合：已授权全量执行 | 同上 |
| 8 | **G-43** 通知日志 info/warning 口径 | 已闭合：两时点分布已取证、口径一致 | `docs/plans/2026-11-26-g43-log-level-caliber.md` |
| 9 | **V-6**（=T-31）自动 bump 不触发 CI | 已闭合：版本流程改 PR 内 bump + 门禁校验 + tag 防孤儿 | `scripts/bump_version.py`、`scripts/check_version_bump.py`、`ci.yml` 版本门禁 |
| 10 | **V-16** TaskManager 失败分支覆盖 | 已闭合：`tests/test_core_task_manager.py` 6 例；TaskManager 收敛为只读门面 | `00-global-issues.md` §三 V-16 行（2026-11-29 复核） |
| 11 | **V-19** G-055 `no-literal` 口径收紧风险 | 已闭合：`[STALE]` 0、无新增 `[FAIL]` | `python scripts/check_design_tokens.py` → `[STALE]` 0 |
| 12 | **V-20** overlay 半透明底 4 档标度 | 已闭合：D-1 已令牌化 overlay 61 处 + 阴影 11 处（零视觉） | 提交 `01646017`；`web/src/styles` 的 `--ds-overlay-*`/`--ds-shadow-*` |

> 说明：NEW-47 同时计入「修复」与「回写」，在 §1 的 3/11 两栏中各出现一次，不重复计入 132 项总和。

### 4.3 此前已闭合（103 项）——按来源批次的证据

| 编号域 | 项数 | 结论依据（当前 main 复核） |
|---|---:|---|
| NEW-01~NEW-07 | 7 | 批次 3 完成（`2026-11-25-final-debt-inventory.md` §六）；门禁复跑 `check_g_050_silent_errors.py` PASS（NEW-01 已支持 `continue`/`break`）；抽检 `database.py` 迁移锁、`docker/api/upload.py` SVG 消毒均在位 |
| NEW-08~NEW-10 | 3 | 批次 6 完成：全库无主 TODO 已认领（A-55/V-10/A-52）；`git grep` 旧 `TODO(P2)` 于 `ci.yml`/`HomeView.vue`/`design-tokens.css` 均为 0 |
| NEW-11~NEW-17 | 7 | 批次 6 完成（后端吞错补日志 + 前端 3 组件失败提示 + `stores/app.ts` 监听器可 dispose）；`check_g_050` 基线 46/46/65 PASS |
| NEW-18~NEW-26 | 9 | 批次 5 完成（批量写/并发探测/廉价预筛/可选分页）；`docs/debt/06-full-inventory.md` §执行进度「批次 5：9/9」 |
| NEW-27~NEW-35 | 9 | 批次 7 完成（死链扫描接 G-056、行数/计数订正）；`check_docs_drift.py` 违规 0、`check_g_032` 仅剩 8 条已接受警告；NEW-35 余项见 §4.1 #3 |
| NEW-36~NEW-42 | 7 | 批次 8 完成（Session `with`/`close`、QThread `deleteLater`、QTimer `stop`、CSP 收紧）；抽检 `_file_tree_ops.py:66`、`workers/_common.py:143` |
| NEW-43~NEW-46 | 4 | 批次 8 完成：后端模块测试归零（+176 例）、前端归零（+55 文件/344 例）、G-010 警告档棘轮、G-012 `[LANG]` 清零；`check_g_012` 复跑 0 阻断 |
| T-16/T-31/T-35/T-38/T-40/T-42/T-43 | 7 | T-16=D-1 已切 `--strict-block`；T-31=V-6 见 §4.2；T-35 已转 `02-accepted`（决定不做）；T-38 见 `01-archive-closed.md` V-5（历史行引用已裁定接受）；T-40/T-42/T-43 见 `03-open.md` 各行（已闭合/已归并） |
| G-01~G-48（除 §4.2 七项） | 41 | `00-global-issues.md` 逐行状态为已闭合/已修复；「已修复（待部署）」项已随 v0.207.1+ 落生产并通过批次 14 自动化复验（`probe_v0207 11/11`、`probe_all 45 通过/0 失败`、`probe_batch1 10 通过/0 失败`）；G-32 入口、G-44/G-45 等已按行内证据闭合 |
| V-1/V-3/V-13/V-15 | 4 | V-1 文档同步误报已归档闭合；V-3 转 `02-accepted`（不引入文件锁）；V-13 归档配置不再执行；V-15 为已接受测试超时例外（`02-accepted` A9） |
| DT-03/05/06/08/09/10/11/12 | 8 | DT-03 `--text-on-primary` + `a11y-contrast.test.ts` 已接线；DT-05 `--ds-shadow-*` 已建；DT-06 明确不令牌化（任务包约束）；DT-08 锁定值；DT-09 已写入 G-055 基线；DT-10 PrimeVue 作用域限制已登记；DT-11 死 fallback 32 处已清；DT-12/A-50 已修（四主题对比度断言） |

### 4.4 本轮保留（Z=15，逐项理由）

| # | 项 | 保留类别 | 理由 / 触发条件 |
|---|---|---|---|
| 1 | **NEW-30** 主档导航计数过期 | 写域受限 | 目标文件 `docs/technical-debt.md` 不在本 lane 允许写的目录（仅 `docs/plans|debt`），且 G-030 以该文件为唯一债簿入口，改动需单独 lane；触发：任何一次台账大改批 |
| 2 | **T-21**（=V-2）vitest 偶发「全绿但 exit=1」 | 观察 | 2026-10-16 复跑未复现（42 files/324 passed/exit=0）；触发：再次出现时存全量输出 |
| 3 | **V-2** vitest 偶发 exit=1 | 观察 | 同 T-21（别名，避免重复处置） |
| 4 | **V-7** `ubuntu-latest → Ubuntu 26` 预告 | 外部平台 | 当前实测 warning=0/notice=9；触发：2026-10-19 起验证，必要时钉 `ubuntu-24.04` |
| 5 | **V-8** `TaskView.vue` 仍在 G-010 警告档 | 观察 | 2026-11-29 实测 472（基线已收紧 475→472），仍 >400；触发：任何编辑该文件的提交，破 500 阻断前必须拆 |
| 6 | **V-9** `event_spec_data.py` 457 行警告档 | 观察 | 实测 457 与基线一致、未增长；触发：突破 500 或新增变动频繁业务族 |
| 7 | **V-10** `grid-layout-plus` workaround | 触发式 | 依赖升级到 >1.1.1 后浏览器实测锁定/解锁拖拽，再决定删除 |
| 8 | **V-11** G-044 术语覆盖缺口（40/380） | 观察 | 触发：通知文案新增/变更批次或术语表扩容专项；当前不阻断 |
| 9 | **V-14** mypy `--follow-imports=skip` 口径 | 观察 | 触发：改为 mypy 默认 `follow-imports` 时处理 |
| 10 | **V-17** G-012 新建脚本注释密度 | 观察（写域受限） | 2026-11-29 实测 `[LANG]` 34 条（0 阻断），多分布在禁改目录；触发：同类 DENSITY 红第 3 次或 G-012 规则修订批 |
| 11 | **V-18** `query_metrics` 无法区分 `chain_exhausted` 原因 | 观察（写域受限） | 当前 `no_result`/`quota_exhausted` 已有计数，但 0 值仍不落库；目标代码在 `pilotstd/query/`（禁改），触发：P3-16 相关批次 |
| 12 | **DT-01** 8pt 网格收敛 | 视觉/产品 | 属 A-52 方案 b 的视觉收敛，需产品确认；触发：视觉一致性专项 |
| 13 | **DT-02** 字号语义化收敛 | 视觉/产品 | 同 DT-01 |
| 14 | **DT-04** 残余无令牌色 `#8b5cf6` | 视觉/产品 | 已有 `TODO: [Design Debt] A-52` 挂账，需产品确认令牌取值；触发：A-52 下一批 |
| 15 | **DT-07** 圆角命名冲突（`--ds-radius-lg` vs `--radius-lg`） | 需决策 | 两套命名并存，属设计令牌决策；触发：令牌专项治理批 |

## 5. NEW-47 重点核查（CI 假红诊断闭环判定）

**结论：原实现已生效，但「重跑」路径存在必现缺口，本轮补齐后闭环。**

| 判据 | 现状（2026-11-29） | 判定 |
|---|---|---|
| 首跑失败不直接判红 | `test-backend` 的 `Run backend tests` 设 `continue-on-error: true`（`.github/workflows/ci.yml`） | ✅ 生效 |
| 只重跑失败用例 | `Retry failed backend tests once (flake guard)` 读取 `/tmp/backend-report.xml` 的失败/错误 testcase，逐条重跑 | ✅ 生效 |
| 真失败仍红 | 重跑步骤失败 → job 红；解析不到任何失败用例 → 显式 `exit 1`（不掩盖） | ✅ 生效 |
| 失败可诊断 | `Backend failures summary` `if: always()` 写 `$GITHUB_STEP_SUMMARY`（check-run 页面可见，不依赖 `actions:read`） | ✅ 生效 |
| **nodeid 原样传递（本轮发现缺口）** | 旧写法 `pytest $(cat /tmp/failed_nodes.txt)` 会把含空格 nodeid 拆成多个参数（本仓实测 250 个参数化 nodeid 含空格）→ 重跑命令报错，**真 flake 仍判红** | ❌ 已修：`mapfile -t` + `"${FAILED_NODES[@]}"`，解析抽到 `scripts/ci_failed_nodes.py` 并单测 |
| flake 与真失败可区分 | summary 原只列首跑失败，无法看出重试结果 | ✅ 已补 `RETRY_OUTCOME`：`success` 标注「flake 已消化」，`failure` 标注「真失败」 |
| golden 跨平台归一口径 | 已有 `_normalize`/`_norm_date`（提交 `8bccbc6d`/`cadbf103`：换行/空格/破折号/日期/标准号归一 + `::error` 注解）；本轮补 `TestGoldenNormalization` 7 例锁定 | ✅ 已有 + 已锁 |

## 6. A 组（`03-open.md` 台账）处置

| 组 | 编号 | 处置 |
|---|---|---|
| 已闭合/已接受（16） | A-1/A-7/A-18/A-24/A-33/A-35/A-40/A-41/A-42/A-43/A-44/A-45/A-47/A-50/A-51/A-53 | 行内证据已闭合（A-7 撤回、A-41 转接受、A-45 补测试文件状态、A-53 已归档口径） |
| **保留（8）** | **A-5** | 触发式：cookiecutter hooks 变更时才补真实 CLI e2e |
| | **A-22** | 用户 2026-11-26 冻结（Windows 托盘 15 事件真机验收） |
| | **A-27** | 第一期已落地（企微 3+5 + Telegram 命令列表，`ecc5bf6c`）；**剩余真实联调为外部阻塞**（平台后台权限/凭证） |
| | **A-32** | 已兜底（cookiecutter 二进制判定绕过，边界已记录）；触发＝升级 cookiecutter |
| | **A-46** | 2026-11-29 时间盒重取 **0/6**，确认丢失并归档；pending 保留审计痕迹 |
| | **A-52** | 视觉类 B 类余项，受 G-055 基线棘轮保护；需产品确认后按类收敛 |
| | **A-54** | 用户 2026-11-23 裁定暂不处理（Win 端布局对齐） |
| | **A-55** | 触发式：CI 整体覆盖率 58 的恢复条件（UI handler 测试补齐）未满足，不得下调 |

## 7. 本轮改动文件与提交

| 提交 | 类型 | 内容 |
|---|---|---|
| `4e84ff48` | `fix(ci)` | NEW-47 加固：`scripts/ci_failed_nodes.py` + `tests/test_ci_failed_nodes.py` + `tests/test_ci_backend_flake_guard.py` + `ci.yml` retry/summary + `gates.md`/README 同步 |
| `8c2f0e06` | `test(golden)` | `tests/golden/test_golden.py`：`TestGoldenNormalization` 7 例 |
| `1e9ffd14` | `chore(gate)` | `scripts/g010_warn_baseline.json` 收紧 + `gates.md` G-010 段/README 同步 |
| 本报告提交 | `docs(debt)` | 本报告 + `03-open`/`04-watch`/`00-global-issues`/`06-full-inventory`/`2026-11-25-final-debt-inventory` 回写 |
| 版本提交 | `chore(release)` | `VERSION` / `pilotstd/__init__.py` / `CHANGELOG.md` → 0.216.0 |

**改动文件清单**（提交前核对 `git diff --stat`）：

- 新增：`scripts/ci_failed_nodes.py`、`tests/test_ci_failed_nodes.py`、`docs/plans/2026-11-29-p2-cleanup-report.md`
- 修改：`.github/workflows/ci.yml`、`scripts/g010_warn_baseline.json`、`tests/test_ci_backend_flake_guard.py`、
  `tests/golden/test_golden.py`、`docs/governance/gates.md`、`docs/governance/README.md`、
  `docs/debt/03-open.md`、`docs/debt/04-watch.md`、`docs/debt/00-global-issues.md`、
  `docs/debt/06-full-inventory.md`、`docs/plans/2026-11-25-final-debt-inventory.md`、
  `VERSION`、`pilotstd/__init__.py`、`CHANGELOG.md`
- **未触碰**（遵约束）：`web/`、`pilotstd/core/notification/`、`pilotstd/monitor/`、`pilotstd/query/`、
  `docs/architecture/`、`docs/technical-debt.md`、`docs/design-token-audit.md`。

## 8. 验证证据（本地实测）

```
python -m pytest tests/test_ci_failed_nodes.py tests/test_ci_backend_flake_guard.py \
  tests/test_ci_pr_gate_config.py tests/test_ci_version_tag_step.py \
  tests/golden/test_golden.py tests/test_g010_warn_ratchet.py -q -p no:pytest-qt
# → 54 passed（含 golden 目录回归与 golden 归一 7 例、CI 契约 6+12 例）

python scripts/check_g_010_code_size.py        # PASS（[STALE] 0）
python scripts/check_g_012_comment_density.py  # PASS（[LANG] 34 条 0 阻断，保留项见 §4.4）
python scripts/check_g_050_silent_errors.py    # PASS（46/46/65）
python scripts/check_design_tokens.py          # PASS（A=0，[STALE] 0）
python scripts/audit_design_tokens.py --check  # A=0 B=136 C=567 D=0
python scripts/check_docs_drift.py             # PASS（违规 0）
bash scripts/check_all.sh --fast --guards --local  # EXIT 0（全绿）
```

> 说明：`check_all.sh` 首次运行因本 worktree 未安装 `web/node_modules` 导致 `vue-tsc` 缺类型而失败；
> `pnpm install --offline --frozen-lockfile` 后 `vue-tsc` 直跑 EXIT 0，`check_all` 复跑全绿。属环境准备，非代码问题。
