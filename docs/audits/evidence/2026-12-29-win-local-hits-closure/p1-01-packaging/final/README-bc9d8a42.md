# P1-01 打包 exe 构建与基础验证 · 最终重建（bc9d8a42）

> **当前有效证据 = 本 README + `final/`。** 旧 `bfc97e18` 构建记录已归档到 [`superseded-bfc97e18/`](../superseded-bfc97e18/) 并明确标注 **superseded（旧构建，不用于最终验收）**；旧 exe（SHA256 `6ccb559b…`）与旧 run 目录 `C:\Temp\pilotstd-win-exe-20261229\run` 不再用于最终验收。
>
> 最终构建提交：`bc9d8a42be4f6252255d2c5d100f1644e0bcea54`（树 `55da820652f6ea7f71020df5c0c1c962252eafac`）；worktree `D:\PilotStd-wt\archive-pdf-model`，分支 `feat/archive-pdf-model`。  
> 范围：构建 + 产物/非 GUI 基础验证 + `--cli` 复测 + DB checksum 对照 + 供 root 做 CUA 真实验证的最终隔离环境。**packaging 未操作桌面/CUA、未改生产代码/spec/依赖、未写真实库/配置/生产、未 commit/push。**

## 0. 最终结论速览

| 项 | 结果 |
|---|---|
| 最终 exe | `C:\Temp\pilotstd-win-exe-final-20261229\dist\PilotStd.exe`（同文件副本 `...\run\PilotStd.exe`） |
| 大小 / SHA256 | **282,773,899 bytes**（269.67 MiB） / **`071f435a7c7d9cd2bd9266031017711874efe25d0f0e866dbb0fcf6a795f3802`** |
| 版本 / 签名 | **0.283.0**（`frozen=true`）；无 Windows FileVersion/ProductVersion 资源；**NotSigned** |
| 构建 | 干净 `git archive bc9d8a42` 导出；PyInstaller 6.22.2 / Python 3.14.2；onefile；**exit 0，20:57:48→21:01:44，235.6s** |
| `verify_win_bundle` | **PASS**：PYZ **3441** 模块、33/33 关键模块、14/14 构建器；CArchive 1753 条目；含 `pilotstd/llm/prompts` 3 个 JSON；`data/` 条目 0；无本地 DB/.env/.fernet_key |
| `--selfcheck` | **exit 0**、12.6s；`ok=true`、`version=0.283.0`、`frozen=true`、`builders=14`、15/15 checks、`warnings=[]`；未创建便携数据目录 |
| **`--cli` 复测** | **PASS（已修复）**：`--cli task --format json` exit 0；最终 DB 副本输出 2 条 `completed` 任务 JSON（300 B）；无 crash_log、无 atexit/LogHandler traceback |
| **DB checksum 对照** | **(a) source→exe FAIL**、**(b) exe→source FAIL**、**(c) 旧 M1→source PASS / 旧 M1→exe FAIL**。→ **frozen/source 双向不兼容**（非旧版本漂移）；**(a) 失败 = 真实打包/部署阻塞**（混合源码/打包工作流；跨 Python 构建同风险），未修复，需 root 决策。最终 run DB 由本 exe 自建，可正常打开（root CUA 可用）。 |
| 最终 run 环境 | `C:\Temp\pilotstd-win-exe-final-20261229\run\`（首次启动前状态；DB SHA256 `7ebdfe8c…`；详见 §4 / [`root-cua-runbook.md`](root-cua-runbook.md)） |
| root CUA 验证 | **待 root 执行**（packaging 未操作桌面）；P1-01 闭环与 P3-04 GUI 退出复测依赖本次 CUA |

## 1. 构建（bc9d8a42）

- **构建源**：`git archive bc9d8a42` 干净导出到 `C:\Temp\pilotstd-win-exe-final-20261229\src`（仅 tracked 文件；无 `.git`、无 `data/`、无 `.env`）。导出时工作树仅有未跟踪 docs/evidence 与 plans 文档，无生产代码改动；本产物严格对应 `bc9d8a42`，不含任何未提交改动。证据整理期间并行任务又改动了工作树（`pilotstd/ui/workers/aggregate.py`、`tests/gui/test_aggregate_local_pdf.py`，未提交），**不在本产物中**；如最终合并需包含这些后续改动，应另行重建/复验。
- **命令**（`final/scripts/run_build.ps1`）：

```powershell
$env:PYTHONPATH = 'C:\Temp\pilotstd-win-exe-final-20261229\src'
Set-Location 'C:\Temp\pilotstd-win-exe-final-20261229\src'
D:\PilotStd\.venv\Scripts\python.exe -m PyInstaller desktop\PilotStd.spec --noconfirm --clean `
  --distpath C:\Temp\pilotstd-win-exe-final-20261229\dist `
  --workpath C:\Temp\pilotstd-win-exe-final-20261229\build
```

- **时间/退出码**：开始 `2026-12-29T20:57:48.624+08:00`，结束 `2026-12-29T21:01:44.270+08:00`，**235.6s**；**exit 0**（`final/build-timing.json`、`final/build.log` 末行 `Build complete!`）。
- **构建环境**（`final/build-env.json`）：Python `3.14.2`、PyInstaller `6.22.2`、PyQt6 `6.11.0`、rapidocr-onnxruntime `1.2.3`、pypdfium2 `5.14.0`、onnxruntime `1.27.0`、ddddocr `1.6.1`、pywin32 `312`、PyYAML `6.0.3`、python-dotenv `1.2.2`、cryptography `49.0.0`；Windows 11 `10.0.26300`；`pilotstd` 未安装进 venv（`PYTHONPATH=<src>`，`collect_submodules("pilotstd")=714`）。
- **构建日志要点**（`final/build-log-highlights.txt`）：`[BUILD] mode=onefile`；33 关键动态模块；11 builder_ref / 14 构建器模块；`collect_submodules=714`；OCR collect_all 计数同前；`win32crypt: available`；`windows manifest: PilotStd.manifest (PerMonitorV2 DPI)`；6 行 `ERROR: Hidden import 'ddddocr.api.*' not found`（spec 明确 excludes，预期）；1 行 onnxruntime.quantization 需可选 `onnx` 的 WARNING。`warn-PilotStd.txt` 476 行中**真正缺 `pilotstd.*` 模块仅 1 条**（`pilotstd.core.notification.NotificationManager`，历史同名 class 的误报，非真实模块）；其余 4 条含 pilotstd 字样为可选 stdlib/三方导入说明（`collections.abc`、`fcntl`、`cloakbrowser`、`passlib.context`）——详见 `final/build-warnings-summary.txt`。
- **产物 TOC**（`final/artifact-info.json`）：CArchive **1753** 条目；`PYZ.pyz`；`data/` 条目 **0**；无 `data/pilotstd.db`、`config.json`、`.env`、`.fernet_key`；关键资源均在；**`pilotstd/llm/prompts/{terminal_words,review_basis_v1,review_basis_v2}.json` 已进包**（本轮关键修复）。
- **产物**：`dist\PilotStd.exe` = **282,773,899 bytes**，SHA256 **`071f435a7c7d9cd2bd9266031017711874efe25d0f0e866dbb0fcf6a795f3802`**；`final/signature-version.txt`：NotSigned、FileVersion/ProductVersion/FileDescription 空。产物仅存临时目录，**未提交、未入库**。

## 2. 基础验证（最终构建）

| 验证 | 命令/位置 | 结果 |
|---|---|---|
| 产物 PYZ 校验 | `python <src>\scripts\verify_win_bundle.py <dist>\PilotStd.exe --expect-builders 14` | **exit 0**；PYZ **3441** 模块；关键模块 **33/33**；构建器 **14/14**（`final/verify-win-bundle.txt`、`final/verify-meta.txt`） |
| 打包自检 | `Start-Process dist\PilotStd.exe -ArgumentList '--selfcheck','--report', logs\selfcheck.json -WorkingDirectory <空目录> -Wait` | **exit 0**；12.6s；`ok=true`、`version=0.283.0`、`frozen=true`、`builders=14`、`missing_builder_refs=[]`、**15/15 checks**、`warnings=[]`；run 目录条目 0→0、空 cwd 0 文件（未创建便携数据目录）。`final/selfcheck.json`、`final/selfcheck-summary.txt`、`final/selfcheck-meta.txt` |
| 期望本地命中（bc9d8a42 源码只读 + 最终 DB） | `scripts/check_expected_hits.py` | `管道材料`=**5**（HG/T 20646.4-1999，页 4/5/3/1/2）；`公称直径`=**6**（GB/T 9019-2015，页 4/5/1/2/3/6）；`ZZZ不存在的检索词`=**0**。`final/expected-local-hits.json` |
| 隔离 exe 启动冒烟（非 CUA、offscreen） | `scripts/headless_smoke.ps1`（独立副本 `headless-check`；`QT_QPA_PLATFORM=offscreen`；最终 DB） | 启动标记 **10.6s**；进程存活；`启动自检通过`、`PilotStd 启动完成`、`archive_pdf worker 已启动: poll=5.0s batch=10`、`file_index 启动校验完成`；无 `[E]`/`核心初始化失败`/`checksum`/`Traceback`/crash_log；DB 未变；无残留进程。`final/headless-smoke-meta.txt`、`final/headless-startup-excerpt.txt`、`final/headless-startup-selfcheck.json` |
| **`--cli` 复测** | 见 §3 | **PASS**（与旧构建对比：旧缺口已修复） |
| 退出/atexit 复核 | CLI 退出 stderr/app.log + 日志扫描 | 3 次 exe CLI 退出（exe-create / exe-reopen / exe-final-cli）均 **无** `atexit`/`LogHandler`/`RuntimeError`/`Traceback`/`Exception ignored`（`final/exe-*-stderr-excerpt.txt`、`final/cli-final-app-excerpt.txt`）。`bc9d8a42` 的 `_run_main.py` 已在 `aboutToQuit` 关闭并移除 `LogHandler` 引用 + `logging.shutdown()`（P3-04 代码修复）；**GUI 正常退出场景仍由 root CUA 复测**（本机 offscreen 冒烟为强制结束，未走 `aboutToQuit`）。 |

> 说明：`headless_smoke` 只证明打包后 GUI 启动路径可进入主窗口并启动后台服务，不替代 root 真实 CUA 入口验证；`run\` 未被冒烟污染（使用 `headless-check` 副本）。

## 3. `--cli` 复测（重点，已修复）

- **旧问题（bfc97e18）**：`--cli` 在 `build_parser → compliance → llm.structured` 阶段读 `_MEIPASS\pilotstd\llm\prompts\terminal_words.json` 缺失 → `FileNotFoundError`，windowed exe 弹 unhandled exception；旧证据见 `superseded-bfc97e18/`。
- **修复（bc9d8a42）**：`desktop/PilotStd.spec` 新增 `(str(_PROJECT_ROOT / "pilotstd" / "llm" / "prompts"), "pilotstd/llm/prompts")`（+ packaging contract test 4 行）；产物 TOC 已确认 3 个 prompts JSON 进包（`final/artifact-info.json`）。
- **复测结果**（隔离副本 `exp\exe-work`、`cli-check`；`probe_run.py` 90s 超时 + 仅本目录进程清理）：
  - `exe-create`：新数据目录 `PilotStd.exe --cli task --format json` → **exit 0**，14.48s；stdout 16 B = `暂无任务记录。`（GBK/cp936 + CRLF，见 `db-cases/exe-create-stdout.txt` 的 UTF-8 转写）；无 crash_log（`final/cli-create-meta.json`）。
  - `exe-reopen`：重开 exe 自建 DB → **exit 0**，13.28s（`final/cli-reopen-meta.json`）。
  - **`exe-final-cli`**：最终 run DB 副本 → **exit 0**，12.25s；stdout **300 B 合法 JSON**（`final/cli-final-stdout.txt`）：
    ```json
    [
      {"task_id": "628979009df8", "type": "archive", "status": "completed", "total": 2, "completed": 2, "failed": 0},
      {"task_id": "786d04e5662a", "type": "scan", "status": "completed", "total": 2, "completed": 2, "failed": 0}
    ]
    ```
    见 `final/cli-final-meta.json`；无 crash_log、无 atexit/LogHandler traceback。
  - 编码说明：windowed exe 重定向 stdout 中文为 GBK/cp936（如空列表提示）；`--format json` 任务数据为 ASCII/UTF-8 可直接解析；`final/cli-final-stdout.txt` 为该次原始 stdout。
- **结论**：`--cli` import 路径（含 prompts 资源）与 DB/manager 路径在最终 exe 上**通过**；旧 `--cli` 缺口已闭环。仅 `--cli` 对 source 创建的 DB 仍会因 checksum 拒绝（见 §5），属 DB 口径问题，不是 prompts 问题。

## 4. 最终运行环境（供 root CUA）

- **运行目录**：`C:\Temp\pilotstd-win-exe-final-20261229\run\`，首次启动前状态（无 `.fernet_key`/`site_capabilities.yaml`/`logs`/`downloads`/`.env`/DB sidecar）：
  - `PilotStd.exe`（SHA256 `071f435a…`）
  - `config\config.json`（13,934 B，SHA256 `6fd21a471cf003720d497cd681fad08be44e64074ff33e2a6e570bc51590abf2`；`storage.root_dir=run\library`、aggregate/本地检索 enabled、notification disabled、probe=`127.0.0.1:9`、`skip_welcome=true`、`zh_CN`、`经典白`）
  - `data\pilotstd.db`（1,134,592 B；SHA256 **`7ebdfe8c278ad7db17d0697c2b1944ae3b6390069d7d29c506665779e8065bbd`**；`integrity_check=ok`；schema v101；**exe 自建 + 注入 M1 已索引行**；2 作业 `COMPLETED/B/INDEXED`；11 行/3,911 字符；`user_credentials`/`audit_logs`/`api_keys`/`users`=0 行；无 `gAAAAA`、无真实账号/主机名残留；v2/v101 存储 checksum 为 exe 口径 `57091127…`/`c40260db…`）
  - `library\`：`GB 国家标准\GBT 9019-2015 压力容器公称直径.pdf`（156,766 B，SHA256 `968c4749…`）、`HG 化工\HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf`（114,268 B，SHA256 `c1e75b03…`）
  - `inbox\`（空）；无 `logs\`/`.fernet_key`/`site_capabilities.yaml`
- **启动**：`pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-final-20261229\launch_portable.ps1`（设 `STANDARD_ROOT=run\library`、`SUPERUSER=superadmin`、清 PYTHONPATH 后启动 `run\PilotStd.exe`）。操作说明/期望值/脱敏提醒/重置：**[`root-cua-runbook.md`](root-cua-runbook.md)**（同文件在 `C:\Temp\pilotstd-win-exe-final-20261229\ROOT-RUNBOOK.md`）。
- 期望本地命中：`管道材料`=5、`公称直径`=6、`ZZZ不存在的检索词`=0（页码顺序同上）；`final/expected-local-hits.json`。
- 后置检查：`D:\PilotStd\.venv\Scripts\python.exe C:\Temp\pilotstd-win-exe-final-20261229\scripts\post_run_check.py` → `logs\post-run-check.json`；检查 `db_ok`、PDF SHA、备份、`crash_log`、markers（含 `atexit`/`LogHandler`/`Traceback` 反向检查）。
- 重置：`pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-final-20261229\scripts\reset_run_env.ps1`（约 5–10s；由保存的 `exp\db\fresh-exe.db` + M1 索引行重建；**root 开始 CUA 后请勿再随意改动 `run\`**）。
- **交接状态**：`run\` 已就绪且保持未触碰；旧根目录 `C:\Temp\pilotstd-win-exe-20261229\launch_portable.ps1` 与 `ROOT-RUNBOOK.md` 已更新为指向本最终 run 目录；旧 `run\` 不再用于最终验收。

## 5. DB checksum 对照实验（重点）

完整报告：**[`final/db-experiments.md`](db-experiments.md)**；机器可读：`final/db-cases/db-matrix.json`、`db-checksums.json`。

| 组 | DB 创建者 → 打开者 | 结果 | 关键证据 |
|---|---|---|---|
| (a) | **源码 bc9d8a42** → **exe bc9d8a42** | **FAIL** | `exe-open-srccreated` exit **1**、crash_log；app.log：存储 `427910d1…` vs 标准化 `57091127…` |
| (a 对照) | 源码 → 源码 | PASS | `src-create` exit 0，4.82s |
| (b) | **exe bc9d8a42** → **源码 bc9d8a42** | **FAIL** | `src-open-execreated` exit **1**、crash_log；app.log：存储 `57091127…` vs 标准化 `427910d1…` |
| (b 对照) | exe → exe（创建/重开） | PASS | `exe-create` exit 0、`exe-reopen` exit 0 |
| (c) | **旧 M1 DB**（源码态 2026-12-28）→ **源码 bc9d8a42** | **PASS** | `src-open-oldm1` exit 0，2.82s，输出 2 条 completed 任务 |
| (c) | **旧 M1 DB** → **exe bc9d8a42** | **FAIL** | `exe-open-oldm1` exit **1**、crash_log；存储 `427910d1…` vs 标准化 `57091127…` |
| 最终 run | exe 自建 + 注入行 → exe `--cli task` | PASS | `exe-final-cli` exit 0，12.25s，2 条任务 JSON |

- **判定**：
  1. **(c) 源码接受旧 M1 DB** → **不是旧版本 DB 迁移 checksum 漂移**（旧 M1 存储值 = bc9d8a42 源码 norm：v2 `427910d1…`、v101 `c44e1f6b…`）。
  2. **frozen/source 双向不兼容**：`_migration_checksum.norm_checksum` 在源码态用 `inspect.getsource`→源码 norm；冻结态无 `.py` 源文件，回退 `str(fn.__code__.co_code)`→字节码哈希（exe 存 v2 `57091127…`、v101 `c40260db…`）。两态互不认可 → (a)(b) 都失败。
  3. **(a) 失败 = 真实打包/部署阻塞**：源码/开发/迁移脚本创建或迁移过的 DB 交给打包 exe 会直接拒绝（exit 1 / `核心初始化失败`）；且现有用户 DB 若由不同 Python/不同构建的 exe 创建（CI 为 Python **3.12**，本地构建为 **3.14.2**，`co_code` 哈希预计不同；旧 Release exe 创建的 DB 本次未持有、未实测）同样存在被拒风险。**未修复**（checksum 代码不在本次改动范围）。
  4. 最终 run DB 由本 exe 自建，`exe-create`/`exe-reopen`/`exe-final-cli` 均通过，root CUA 可用；但 P1-01 若按“目标部署既有库/混合工作流”严格验收，**建议先决策修复或正式记录该边界**，不能把本环境结果等同全部通过。
- **建议修复（未实施；详见 `final/db-experiments.md` §5）**：① 环境无关 checksum manifest（构建期/CI 从迁移源码生成，source/frozen 共用；保留 P-106）；② 或打包迁移 `.py` 源文件使 `inspect.getsource` 可用；③ 对历史发布 exe 的 frozen-basis checksum 做受控兼容/自愈；④ CI 增加 source↔exe、旧 exe DB→新 exe 的冻结集成回归；修后重建并重跑本矩阵。

## 6. 与旧 bfc97e18 构建的差异（旧记录已 superseded）

| 项 | 旧构建 bfc97e18（superseded） | 最终构建 bc9d8a42 |
|---|---|---|
| exe SHA256 | `6ccb559b…`（282,729,862 B） | **`071f435a…`（282,773,899 B）** |
| 运行环境 | `C:\Temp\pilotstd-win-exe-20261229\run` | **`C:\Temp\pilotstd-win-exe-final-20261229\run`** |
| `--cli` | **FAIL**：缺 `pilotstd/llm/prompts` → FileNotFoundError | **PASS**：prompts 3 文件已进包；`--cli task --format json` exit 0 + 2 条任务 JSON |
| DB checksum | 旧 M1 DB 被 exe 拒绝；当时未做完整对照 | 完成 (a)(b)(c) 矩阵：**frozen/source 双向不兼容**；(a) 阻塞需决策；未修复 |
| P3-04 | 未含 `aboutToQuit` 清理修复 | `bc9d8a42` 已含 LogHandler 清理 + `logging.shutdown()`；CLI 退出无 atexit/LogHandler traceback；GUI 退出待 root CUA |
| 本地命中/UI | 旧功能 | 含 b_search 无窗口/最新 index_version/取消超时、本地状态/覆盖/刷新/重试、Web 本地双页签等（见实现日志） |
| 证据位置 | `superseded-bfc97e18/`（README、runbook、旧日志/脚本） | 本 README + `final/` |

旧构建的旧发现、旧脚本仍保留在 `superseded-bfc97e18/`（`.py.txt` 命名，G-012 不扫描）；**不用于最终验收**。

## 7. 限制 / 未完成项（请 root 关注）

1. **root 真实 CUA 入口验证尚未执行**（packaging 未操作桌面）：启动→聚合→本地命中 5/6/0→打开本地 PDF→关闭、退出码、P3-04 GUI 退出无 `LogHandler`/`atexit` traceback、截图/JSON/日志、清单回写均待 root；P1-01 未闭环。
2. **DB checksum frozen/source 不兼容（(a) 失败）**：真实打包/部署阻塞（混合工作流；跨 Python 构建既有 DB 风险），本次未修复；需 root/lead 决策（修复后再重建验收，或正式记录边界并明确目标部署 DB 来源）。最终 run DB 为 exe 自建，仅规避本环境。
3. **本地产物 Python 3.14.2 ≠ CI 3.12**：未在 CI 同环境复建；跨 Python 的 DB checksum/升级兼容未验证；发布物以 CI 为准。
4. **旧 Release exe 创建的 DB → 当前 exe** 未实测（无该 DB 样本）；仅验证了旧 M1（源码态）DB 与当前 source/exe 的对照。
5. `--cli` stdout 中文在 windowed exe 重定向时为 GBK/cp936（JSON 数据不受影响）；非阻塞观察。
6. 仅 2 份冻结样本（GB/T 9019-2015、HG/T 20646.4-1999）；外部站点可达性/正确性不评估；未做多语言/主题/DPI/无障碍专项；未做目标生产部署验证；exe 未签名、无 Windows 版本资源；onefile 冷启动约 10–20s。
7. 运行日志（`run\logs\app.log` 等）含真实 Windows 账号名/主机名及命中片段，归档前必须脱敏；本证据目录只放脱敏副本/摘录。原始日志/DB 副本/DB实验原始数据保留在临时目录，不提交。
8. 本批未 commit/push；证据目录为 worktree 未跟踪新增；exe 仅存临时目录。

## 8. 脱敏与合规

- 证据全文已扫描：无真实桌面账号名/主机名；构建日志中 `C:\Users\<真实用户>` 已替换为 `C:\Users\<USER>`；未收录原始 `app.log`、DB 副本、含真实账号的审计行或 stderr 原始字节。
- 未包含真实凭据/真实库/生产数据；最终 run DB 已删除 `user_credentials`/`audit_logs`/`api_keys`/`users` 等（0 行）；未复制真实 `.fernet_key`/`.env`；PDF 为 M1 冻结样本副本。DB 实验用 `exp\db\*` 仅在临时目录（其中 `old-m1.db` 为隔离副本，含旧审计行，未复制入证据）。
- 证据目录中所有 Python 脚本副本均为 **`.py.txt`**（可执行原件在 `C:\Temp\pilotstd-win-exe-final-20261229\scripts\`）；`.ps1` 保留；证据目录无 `*.py`（G-012 扫描范围）。
- 未改生产代码/spec/依赖；未 commit/push；未写真实库/配置/生产。

## 9. 证据文件清单

**顶层**
- [`README.md`](README.md)（本报告）
- [`root-cua-runbook.md`](root-cua-runbook.md)（最终 runbook；同内容在最终临时根 `ROOT-RUNBOOK.md`）
- [`superseded-bfc97e18/`](../superseded-bfc97e18/)（旧构建全部记录 + `SUPERSEDED.md`，明确不用于最终验收）
- `final/`（最终构建证据）

**`final/`**
| 文件 | 说明 |
|---|---|
| `build-timing.json` / `build-env.json` / `build.log` | 最终构建命令/起止/退出码/环境/日志（脱敏） |
| `build-log-highlights.txt` / `build-warnings-summary.txt` | 构建要点与非致命告警 |
| `artifact-info.json` / `signature-version.txt` | 大小/SHA/TOC/关键资源/`pilotstd/llm/prompts`/无本地数据；NotSigned/版本字段空 |
| `verify-win-bundle.txt` / `verify-meta.txt` | PYZ 3441、33/33、14/14、exit 0 |
| `selfcheck.json` / `selfcheck-summary.txt` / `selfcheck-meta.txt` | 15/15、exit 0、12.6s、无便携目录副作用 |
| `cli-final-meta.json` / `cli-final-stdout.txt` / `cli-final-app-excerpt.txt` / `exe-final-cli-stderr-excerpt.txt` | 最终 `--cli task --format json`（2 条任务、exit 0） |
| `cli-create-meta.json` / `cli-reopen-meta.json` / `exe-create-stderr-excerpt.txt` / `exe-reopen-stderr-excerpt.txt` | exe 自建 DB 的 CLI 创建/重开（PASS）及无 atexit 证据 |
| `db-experiments.md` + `db-cases/`（matrix、checksums、各 case meta/app/crash/stdout） | DB checksum 对照（(a)(b)(c)） |
| `expected-local-hits.json` | 最终 DB 上 5/6/0 期望值 |
| `run-env-baseline.json` / `run-env-file-list.txt` / `prepare-final-run.txt` | 最终 run 基线哈希/文件清单/构建注入记录 |
| `headless-smoke-meta.txt` / `headless-startup-excerpt.txt` / `headless-startup-selfcheck.json` | 非 GUI（offscreen）启动冒烟 |
| `git-build-source.txt` | 构建源 commit/tree/导出说明 |
| `root-cua-runbook.md` | 最终 runbook 副本 |
| `scripts/` | 最终构建/验证/CLI/DB 实验/环境准备/后置检查/重置脚本脱敏副本；Python=`.py.txt`，`.ps1` 原后缀 |

**关键临时位置（不提交）**：exe `C:\Temp\pilotstd-win-exe-final-20261229\dist\PilotStd.exe`；最终 run `...\run\`；原始日志 `...\logs\`、`...\exp\logs\`；实验 DB `...\exp\db\`。
