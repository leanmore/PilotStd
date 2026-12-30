# P1-01 打包 exe 构建与基础验证 · 最终验收构建（`04308ba1`）

> **当前有效证据 = 本 README + [`final2/`](final2/)。最终验收 exe = `04308ba1` 构建（SHA256 `92535992…`）；最终 run = `C:\Temp\pilotstd-win-exe-final2-20261229\run`。**
>
> - 历史 `bc9d8a42` 构建证据在 [`final/`](final/) —— 已标注 **superseded（bc9d8a42，不用于最终验收）**；其旧 run `C:\Temp\pilotstd-win-exe-final-20261229\run` 保留但不再用于最终验收（其 DB 作为本轮 (d) 旧冻结口径样本，原文件未改动）。
> - 更早 `bfc97e18` 构建证据在 [`superseded-bfc97e18/`](superseded-bfc97e18/) —— 已标注 **superseded（旧构建，不用于最终验收）**。
>
> 最终提交：`04308ba17393713221ded5965e1cdf261df6f2be`（树 `0fb8f3d75b7becfa44d8798a932a199876b1780d`），位于 `bc9d8a42` 之后，修复迁移 checksum（manifest + 旧冻结口径自愈）、BaseTable Tab 导航、worker i18n。  
> 范围：干净导出重建 + 产物/非 GUI 验证 + `--cli` 复测 + DB 矩阵 (a)–(e) + 最终隔离 run 环境。**packaging 未操作桌面/CUA、未改生产代码/spec/依赖、未写真实库/配置/生产、未 commit/push。**

## 0. 最终结论速览

| 项 | 结果 |
|---|---|
| 最终 exe | `C:\Temp\pilotstd-win-exe-final2-20261229\dist\PilotStd.exe`（同文件副本 `...\run\PilotStd.exe`） |
| 大小 / SHA256 | **282,784,658 bytes**（269.68 MiB） / **`9253599281649b7b175468e138bbe26384eb1b38aba9f79a4d9319e534cbde4d`** |
| 版本 / 签名 | **0.283.0**（`frozen=true`）；无 Windows FileVersion/ProductVersion 资源；**NotSigned** |
| 构建 | 干净 `git archive 04308ba1` 导出；PyInstaller 6.22.2 / Python 3.14.2；onefile；**exit 0，21:27:43→21:32:13，270.9s** |
| `verify_win_bundle` | **PASS**：PYZ **3441** 模块、33/33 关键模块、14/14 构建器；CArchive **1754** 条目；含 `pilotstd/llm/prompts` 3 文件 + **`pilotstd/core/db/migration_checksums.json`**；`data/` 条目 0；无本地 DB/.env/.fernet_key |
| `--selfcheck` | **exit 0**、13.75s；`ok=true`、`version=0.283.0`、`frozen=true`、`builders=14`、15/15 checks、`warnings=[]`；未创建便携数据目录 |
| `--cli` 复测 | **PASS**：`--cli task --format json` exit 0、13.38s、stdout 300 B 合法 JSON（archive 2/2、scan 2/2）；无 crash_log、无 atexit/LogHandler traceback |
| **DB 矩阵 (a)–(e)** | **全部 PASS**（详见 §5 / [`final2/db-experiments.md`](final2/db-experiments.md)）：(a) 源码→新 exe PASS；(b) 新 exe→源码 PASS；(c) 旧 M1→新 exe PASS；(d) 旧冻结 exe DB→新 exe PASS + 自愈（100 条 v2–v101，`57091127…`→`427910d1…`、`c40260db…`→`c44e1f6b…`）；(e) 新 exe 自建 run DB→源码 PASS。**上一轮 `bc9d8a42` 的 frozen/source 不兼容阻塞已修复。** |
| 最终 run 环境 | `C:\Temp\pilotstd-win-exe-final2-20261229\run\`（首次启动前；DB SHA256 `c8b5ef1d…`）；runbook [`root-cua-runbook.md`](root-cua-runbook.md) |
| root CUA 验证 | **待 root 执行**（packaging 未操作桌面）；P1-01 闭环与 P3-04 GUI 退出复测依赖本次 CUA |

## 1. 构建（`04308ba1`）

- **构建源**：`git archive 04308ba1` 干净导出到 `C:\Temp\pilotstd-win-exe-final2-20261229\src`（仅 tracked 文件；无 `.git`、无 `data/`、无 `.env`）。导出时工作树仅有未提交 `tests/gui/test_aggregate_local_pdf_states.py` 与未跟踪 docs/evidence、plans（`04308ba1` 本身为 HEAD）；**证据整理期间并行任务又提交了后续 docs 提交（当前 HEAD `a256acd4…`）并修改文档，均不在本产物中**；产物严格对应 `04308ba1`。
- **命令**（`final2/scripts/run_build.ps1`）：

```powershell
$env:PYTHONPATH = 'C:\Temp\pilotstd-win-exe-final2-20261229\src'
Set-Location 'C:\Temp\pilotstd-win-exe-final2-20261229\src'
D:\PilotStd\.venv\Scripts\python.exe -m PyInstaller desktop\PilotStd.spec --noconfirm --clean `
  --distpath C:\Temp\pilotstd-win-exe-final2-20261229\dist `
  --workpath C:\Temp\pilotstd-win-exe-final2-20261229\build
```

- **时间/退出码**：开始 `2026-12-29T21:27:43.052+08:00`，结束 `2026-12-29T21:32:13.981+08:00`，**270.9s**；**exit 0**（`final2/build-timing.json`、`final2/build.log` 末行 `Build complete!`）。
- **构建环境**（`final2/build-env.json`）：Python `3.14.2`、PyInstaller `6.22.2`、PyQt6 `6.11.0`、rapidocr-onnxruntime `1.2.3`、pypdfium2 `5.14.0`、onnxruntime `1.27.0`、ddddocr `1.6.1`、pywin32 `312`、PyYAML `6.0.3`、python-dotenv `1.2.2`、cryptography `49.0.0`；Windows 11 `10.0.26300`；`pilotstd` 未安装进 venv（`PYTHONPATH=<src>`，`collect_submodules("pilotstd")=714`）。
- **构建日志要点**（`final2/build-log-highlights.txt`）：`[BUILD] mode=onefile`；33 关键动态模块；11 builder_ref / 14 构建器模块；`collect_submodules=714`；`win32crypt: available`；manifest PerMonitorV2；6 行 `ERROR: Hidden import 'ddddocr.api.*' not found`（spec 明确 excludes，预期）；1 行 onnxruntime.quantization 需可选 `onnx` WARNING。`final2/build-warnings-summary.txt`：`warn-PilotStd.txt` 476 行，真正缺 `pilotstd.*` 模块仅 1 条同名 class 误报（`NotificationManager`）。
- **产物 TOC**（`final2/artifact-info.json`）：CArchive **1754** 条目；`PYZ.pyz`；`data/` 条目 **0**；无本地 DB/`.env`/`.fernet_key`；关键资源均在；**`pilotstd/llm/prompts/{terminal_words,review_basis_v1,review_basis_v2}.json` 与 `pilotstd/core/db/migration_checksums.json` 已进包**。
- **产物**：`dist\PilotStd.exe` = **282,784,658 bytes**，SHA256 **`9253599281649b7b175468e138bbe26384eb1b38aba9f79a4d9319e534cbde4d`**；`final2/signature-version.txt`：NotSigned、FileVersion/ProductVersion/FileDescription 空。产物仅存临时目录，**未提交、未入库**。

## 2. 基础验证（最终2构建）

| 验证 | 命令/位置 | 结果 |
|---|---|---|
| 产物 PYZ 校验 | `python <src>\scripts\verify_win_bundle.py <dist>\PilotStd.exe --expect-builders 14` | **exit 0**；PYZ **3441**；关键模块 **33/33**；构建器 **14/14**（`final2/verify-win-bundle.txt`、`verify-meta.txt`） |
| 打包自检 | `Start-Process dist\PilotStd.exe -ArgumentList '--selfcheck','--report', logs\selfcheck.json -WorkingDirectory <空目录> -Wait` | **exit 0**；13.75s；`ok=true`、`version=0.283.0`、`frozen=true`、`builders=14`、`missing_builder_refs=[]`、**15/15 checks**、`warnings=[]`；run 条目 0→0、空 cwd 0 文件。`final2/selfcheck*.txt/json` |
| 期望本地命中（`04308ba1` 源码只读 + 最终2 DB） | `scripts/check_expected_hits.py` | `管道材料`=**5**（HG/T 20646.4-1999，页 4/5/3/1/2）；`公称直径`=**6**（GB/T 9019-2015，页 4/5/1/2/3/6）；`ZZZ不存在的检索词`=**0**。`final2/expected-local-hits.json` |
| 隔离 exe 启动冒烟（非 CUA、offscreen） | `scripts/headless_smoke.ps1`（独立副本 `headless-check`；最终2 DB） | 启动标记 **12.1s**；进程存活；`启动自检通过`、`PilotStd 启动完成`、`archive_pdf worker 已启动: poll=5.0s batch=10`、`file_index 启动校验完成`；无 `[E]`/`核心初始化失败`/`checksum`/`Traceback`/crash_log；DB 未变；无残留进程。`final2/headless-*` |
| 退出/atexit 复核 | 3 次 exe CLI 退出 stderr/app.log 扫描 | 无 `atexit`/`LogHandler`/`RuntimeError`/`Traceback`/`Exception ignored`（`final2/exe-*-stderr-excerpt.txt`、`cli-final-app-excerpt.txt`）。`bc9d8a42` 已含 `aboutToQuit` 关闭/移除 LogHandler + `logging.shutdown()`；**GUI 正常退出仍由 root CUA 复测**（offscreen 冒烟为强制结束）。 |

## 3. `--cli` 复测（PASS）

- `exe-create`（新数据目录 `--cli task --format json`）：**exit 0**，19.34s；stdout 16 B = `暂无任务记录。`（GBK/cp936 + CRLF；证据 UTF-8 转写）。
- `exe-reopen`：**exit 0**，14.34s。
- **`exe-final-cli`**（最终2 run DB 副本）：**exit 0**，13.38s；stdout **300 B 合法 JSON**（`final2/cli-final-stdout.txt`）：
  ```json
  [
    {"task_id": "628979009df8", "type": "archive", "status": "completed", "total": 2, "completed": 2, "failed": 0},
    {"task_id": "786d04e5662a", "type": "scan", "status": "completed", "total": 2, "completed": 2, "failed": 0}
  ]
  ```
  无 crash_log；`exe-final-cli-stderr` 与 app.log 扫描 atexit/LogHandler/Traceback **0 命中**。
- 证据：`final2/cli-final-*`、`final2/cli-create`/`reopen` 相关 meta、`final2/exe-*-stderr-excerpt.txt`。

## 4. 最终2运行环境（供 root CUA）

- **运行目录**：`C:\Temp\pilotstd-win-exe-final2-20261229\run\`，**交接时/首次启动前状态**（无 `.fernet_key`/`site_capabilities.yaml`/`logs`/`downloads`/`.env`/DB sidecar；下列哈希/文件清单均为交接前基线）：
  - `PilotStd.exe`（SHA256 `92535992…`）
  - `config\config.json`（13,936 B，SHA256 `1e32c343d2060a165902d990ddf9b132ad90bc46ab46c96f2e1330d993b780ab`；`storage.root_dir=run\library`、aggregate/本地检索 enabled、notification disabled、probe=`127.0.0.1:9`、`skip_welcome=true`、`zh_CN`、`经典白`）
  - `data\pilotstd.db`（1,134,592 B；SHA256 **`c8b5ef1d4d2a05b325c9c396e155730f5b88ed5d1a4015b2e0bc9ccbbd31645c`**；`integrity_check=ok`；schema v101；**新 exe 自建 + 注入 M1 已索引行**；v2/v101 存储 manifest norm `427910d1…`/`c44e1f6b…`；2 作业 `COMPLETED/B/INDEXED`；11 行/3,911 字符；`user_credentials`/`audit_logs`/`api_keys`/`users`=0 行；无 `gAAAAA`、无真实账号/主机名残留）
  - `library\`：`GB 国家标准\GBT 9019-2015 压力容器公称直径.pdf`（156,766 B，SHA256 `968c4749…`）、`HG 化工\HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf`（114,268 B，SHA256 `c1e75b03…`）
  - `inbox\`（空）
- **启动**：`pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-final2-20261229\launch_portable.ps1`（设 `STANDARD_ROOT=run\library`、`SUPERUSER=superadmin`、清 PYTHONPATH 后启动 `run\PilotStd.exe`）。
- **Runbook**：[`root-cua-runbook.md`](root-cua-runbook.md)（同文件在 `C:\Temp\pilotstd-win-exe-final2-20261229\ROOT-RUNBOOK.md`；含步骤/期望 5/6/0/打开 PDF/关闭/P3-04 检查/post_run_check/reset/脱敏）。旧根 `C:\Temp\pilotstd-win-exe-final-20261229` 与 `C:\Temp\pilotstd-win-exe-20261229` 的 `launch_portable.ps1`/`ROOT-RUNBOOK.md` 已更新为指向本最终2 run；旧 run 保留但不再用于最终验收。
- 后置检查：`D:\PilotStd\.venv\Scripts\python.exe C:\Temp\pilotstd-win-exe-final2-20261229\scripts\post_run_check.py` → `logs\post-run-check.json`（含 DB/PDF/备份/crash_log/markers 及 atexit/LogHandler/Traceback 反向检查）。
- 重置：`pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-final2-20261229\scripts\reset_run_env.ps1`（约 5–10s；由保存的 `exp\db\fresh-exe.db` + M1 索引行重建）。
- **交接状态**：`run\` 交接时为首次启动前状态；**交接后 root 已启动最终2 run 做真实入口验证**（packaging 只读观测到 `run\PilotStd.exe` 于 21:37 启动，未操作桌面、未干预/未改动 run）；首启将生成 `.fernet_key`/`site_capabilities.yaml`/`logs`/`downloads`/config 备份与 DB 写入，属预期。旧 run / 旧 final1 run 均未改动（旧 final1 run DB SHA 仍 `7ebdfe8c…`）。

## 5. DB checksum 修复复测（重点，全部 PASS）

完整报告：[`final2/db-experiments.md`](final2/db-experiments.md)；矩阵：`final2/db-cases/db-matrix.json`；checksum 事实：`db-checksums.json`。

| 组 | DB 创建者 → 打开者 | 结果 | 关键证据 |
|---|---|---|---|
| 对照 | 源码 04308ba1 → 源码 | **PASS** exit 0，6.02s | `db-cases/src-create-*` |
| 对照 | 新 exe → 新 exe（创建/重开） | **PASS** exit 0（19.34s / 14.34s） | `db-cases/exe-create-*`、`exe-reopen-*` |
| **(a)** | **源码 04308ba1 → 新 exe** | **PASS** exit 0，13.85s | `db-cases/exe-open-srccreated-*` |
| **(b)** | **新 exe → 源码 04308ba1** | **PASS** exit 0，2.01s | `db-cases/src-open-execreated-*` |
| **(c)** | **旧 M1（源码态 2026-12-28）→ 新 exe** | **PASS** exit 0，13.53s；stdout 2 条任务 JSON | `db-cases/exe-open-oldm1-*` |
| (c 参考) | 旧 M1 → 源码 | **PASS** exit 0，2.41s | `db-cases/src-open-oldm1-*` |
| **(d)** | **旧冻结 exe `bc9d8a42` DB → 新 exe** | **PASS** exit 0，13.88s；**自愈 100 条**（v2–v101）；2 条任务 | `db-cases/exe-open-oldfrozen-*`、`selfheal-excerpt.txt` |
| (d 参考) | 旧冻结 exe DB → 源码 | **PASS** exit 0，2.41s；自愈 100 条 | `db-cases/src-open-oldfrozen-*` |
| **(e)** | **新 exe 自建最终 run DB → 源码** | **PASS** exit 0，2.02s；2 条任务 JSON | `db-cases/src-open-newrun-*` |
| 最终 run | 最终2 run DB → 新 exe `--cli task` | **PASS** exit 0，13.38s；2 条任务 JSON | `final2/cli-final-*`、`db-cases/exe-final-cli-*` |

- **修复生效证据**：新 exe 自建 DB 存储 v2 `427910d1…`、v101 `c44e1f6b…`（manifest 源码 norm；旧 `bc9d8a42` exe 存 `57091127…`/`c40260db…`），与源码创建 DB 一致。
- **(d) 自愈前后**：旧冻结 DB before v2 `57091127ca9385b3…`、v101 `c40260db3a9b3a98…`、SHA `b11ffec2…`；after 新 exe 自愈 v2 `427910d14fe6e8cf…`、v101 `c44e1f6b22b7abb2…`、integrity ok、fi/lin/jobs=2/2/2、text 11/3,911 保留、SHA `ec55c006…`；app.log 100 条 `迁移 vN 的 checksum 为历史冻结态口径，已自动修复为标准化值`（v2–v101；`db-cases/selfheal-excerpt.txt` 摘录 v2/v101，完整脱敏日志在 `db-cases/`）。
- **旧 final1 run DB 原文件** SHA 仍 `7ebdfe8c…`（未改动，仅 backup 复制后测试）。
- **残余限制**：旧冻结 DB 自愈依赖**同 Python 字节码**匹配旧 `co_code` 哈希；本轮 (d) 为 `bc9d8a42` + 本地 Python 3.14.2 旧 DB；**旧 CI（Python 3.12）发布 exe 创建的 DB 在本机 3.14.2 新 exe 上的自愈未验证**（预计需 CI 3.12 新 exe）；正式发布以 CI 同版本复验升级路径。新 DB 使用 manifest norm，不再依赖 `co_code`。

## 6. 与前序构建的关系

| 项 | `bfc97e18`（旧） | `bc9d8a42`（final1） | **`04308ba1`（最终2，当前验收）** |
|---|---|---|---|
| exe SHA256 | `6ccb559b…` | `071f435a…` | **`92535992…`** |
| 证据目录 | `superseded-bfc97e18/` | `final/`（已加 `SUPERSEDED.md`、`README-bc9d8a42.md`） | 本 README + `final2/` |
| run 目录 | `C:\Temp\pilotstd-win-exe-20261229\run` | `C:\Temp\pilotstd-win-exe-final-20261229\run`（保留作 (d) 旧冻结 DB 样本） | **`C:\Temp\pilotstd-win-exe-final2-20261229\run`** |
| `--cli` | FAIL（缺 prompts） | PASS（已修 prompts） | **PASS**（prompts + 清单均进包；2 条任务） |
| DB checksum | 旧 M1→exe FAIL（未做全矩阵） | **frozen/source 双向不兼容**（(a)(b) FAIL；旧 M1 source PASS/exe FAIL） | **全部 PASS**（manifest 统一 + 旧冻结口径自愈；(a)–(e) PASS） |
| 代码 | — | P3-04 修复等 | 追加 manifest/自愈 + BaseTable Tab + worker i18n（不影响 DB） |

- 旧 `final/README-bc9d8a42.md` 中的 DB 结论已被本轮取代；保留作历史。旧 `superseded-bfc97e18/` 保留旧发现与修复前对照。

## 7. 限制 / 未完成项（请 root 关注）

1. **root 真实 CUA 入口验证尚未执行**（packaging 未操作桌面）：启动→聚合→本地命中 5/6/0→打开本地 PDF→关闭、退出码、**P3-04 GUI 退出无 LogHandler/atexit traceback**、截图/JSON/日志、清单回写均待 root；P1-01 未闭环。
2. 旧冻结 DB 自愈的**跨 Python 字节码边界**（CI 3.12 旧 Release DB vs 本地 3.14.2 新 exe）未验证；本地产物 Python 3.14.2 ≠ CI 3.12，未在 CI 同环境复建；发布物以 CI 为准。
3. 仅 2 份冻结样本（GB/T 9019-2015、HG/T 20646.4-1999）；外部站点可达性/正确性不评估；未做多语言/主题/DPI/无障碍专项；未做目标生产部署验证；exe 未签名、无 Windows 版本资源；onefile 冷启动约 10–20s。
4. `--cli` 空列表提示中文 stdout 在 windowed exe 重定向时为 GBK/cp936（JSON 数据不受影响，观察项）；CLI 退出无 atexit/LogHandler traceback。
5. 仅验证本机临时隔离环境；未操作桌面；未 commit/push；证据目录为 worktree 未跟踪新增；exe 仅存临时目录。证据整理期间并行任务在 `04308ba1` 之后提交了 docs 提交（当前 HEAD `a256acd4…`）并改文档，**不在本产物内**；最终合并如含后续改动需另行重建/复验。

## 8. 脱敏与合规

- 证据全文已扫描：无真实桌面账号名/主机名；构建日志中 `C:\Users\<真实用户>` → `C:\Users\<USER>`；未收录原始 `app.log`/DB 副本/含真实账号的审计行/stderr 原始字节。
- 未包含真实凭据/真实库/生产数据；最终2 run DB 已删除 `user_credentials`/`audit_logs`/`api_keys`/`users` 等（0 行）；未复制真实 `.fernet_key`/`.env`；PDF 为 M1 冻结样本副本。DB 实验 `exp\db\*` 仅在临时目录（旧 M1/旧冻结副本为隔离样本，未复制入证据）。
- 证据目录中所有 Python 脚本副本均为 **`.py.txt`**（可执行原件在 `C:\Temp\pilotstd-win-exe-final2-20261229\scripts\`）；`.ps1` 保留；证据目录无 `*.py`（G-012 扫描范围）。
- 未改生产代码/spec/依赖；未 commit/push；未写真实库/配置/生产。

## 9. 证据文件清单

**顶层**
- [`README.md`](README.md)（本报告）
- [`root-cua-runbook.md`](root-cua-runbook.md)（最终2 runbook；同内容在 `...\ROOT-RUNBOOK.md`）
- [`final2/`](final2/)（当前最终验收证据）
- [`final/`](final/)（历史 `bc9d8a42`，含 `SUPERSEDED.md`、`README-bc9d8a42.md`）
- [`superseded-bfc97e18/`](superseded-bfc97e18/)（更早 `bfc97e18`，含 `SUPERSEDED.md`）

**`final2/`**
| 文件 | 说明 |
|---|---|
| `build-timing.json` / `build-env.json` / `build.log` | 最终2构建命令/起止/退出码/环境/日志（脱敏） |
| `build-log-highlights.txt` / `build-warnings-summary.txt` | 构建要点与非致命告警 |
| `artifact-info.json` / `signature-version.txt` | 大小/SHA/TOC/prompts+清单/无本地数据；NotSigned/版本字段空 |
| `verify-win-bundle.txt` / `verify-meta.txt` | PYZ 3441、33/33、14/14、exit 0 |
| `selfcheck.json` / `selfcheck-summary.txt` / `selfcheck-meta.txt` | 15/15、exit 0、13.75s、无便携目录副作用 |
| `cli-final-meta.json` / `cli-final-stdout.txt` / `cli-final-app-excerpt.txt` / `exe-final-cli-stderr-excerpt.txt` | 最终 `--cli task --format json`（2 条任务、exit 0、无 atexit） |
| `exe-create-stderr-excerpt.txt` / `exe-reopen-stderr-excerpt.txt` | 新 exe CLI 创建/重开（PASS）与 atexit 扫描 |
| `db-experiments.md` + `db-cases/`（matrix/checksums/selfheal/各 case meta/stdout/app 日志） | DB 矩阵 (a)–(e) 与自愈证据 |
| `expected-local-hits.json` | 最终2 DB 上 5/6/0 期望值 |
| `run-env-baseline.json` / `run-env-file-list.txt` / `prepare-final-run.txt` | 最终2 run 基线哈希/文件清单/构建注入记录 |
| `headless-smoke-meta.txt` / `headless-startup-excerpt.txt` / `headless-startup-selfcheck.json` | 非 GUI（offscreen）启动冒烟 |
| `git-build-source.txt` | 构建源 commit/tree/导出说明与后续工作树变化 |
| `root-cua-runbook.md` | 最终2 runbook 副本 |
| `scripts/` | 构建/验证/CLI/DB 矩阵/环境准备/后置检查/重置脚本脱敏副本；Python=`.py.txt`，`.ps1` 原后缀 |

**关键临时位置（不提交）**：exe `C:\Temp\pilotstd-win-exe-final2-20261229\dist\PilotStd.exe`；最终2 run `...\run\`；原始日志 `...\logs\`、`...\exp\logs\`；实验 DB `...\exp\db\`。
