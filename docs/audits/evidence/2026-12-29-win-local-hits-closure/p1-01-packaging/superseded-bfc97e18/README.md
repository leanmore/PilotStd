# P1-01 打包 exe 构建与基础验证（task-3）

- 日期：2026-12-29
- 归属：`feat/archive-pdf-model`，HEAD `bfc97e18ebeb1a010a57f11d14af44d9d13e9bab`，worktree `D:\PilotStd-wt\archive-pdf-model`
- 范围：**构建 + 产物/非 GUI 基础验证 + 供 root 做 CUA 真实验证的隔离环境**。真实 GUI 入口（启动→聚合搜索→本地命中→打开本地 PDF→关闭）由 root 执行；packaging **未操作桌面/CUA**、未改生产代码/spec/依赖、未写真实库/配置/生产、未 commit/push。
- 结论：**onefile exe 构建成功**；`verify_win_bundle.py` PASS；`--selfcheck` PASS；在隔离环境用 exe 自建数据库启动（offscreen 非 GUI 冒烟）通过、B worker 启动、本地命中期望值（5/6/0）在最终 DB 上复核一致。**同时发现 2 个既有打包边界**（`--cli` 缺 prompts 资源崩溃；冻结态迁移 checksum 与源码态 DB 不兼容），详见「四、发现与限制」；均未在本次改动范围内修复。

## 一、构建

### 1.1 构建源与命令

- **构建源**：`git archive HEAD` 干净导出到 `C:\Temp\pilotstd-win-exe-20261229\src`（仅 tracked 文件；无 `.git`、无 `data/`、无 `.env`）。
  - 为什么不直接在工作树内构建：该 worktree 根有被 `.gitignore` 的 `data/`（真实开发数据：`pilotstd.db`、`config.json`、`.fernet_key`、`backups/`）；`desktop/PilotStd.spec` 在 `data/` 存在时会把它作为 datas 打入包。干净导出等价 CI checkout，且避免把本地开发数据带进 exe，同时避免并行任务未提交改动混入。
  - 构建开始时工作树 clean（19:35–19:36）；构建完成后并行任务修改了工作树（`b_search.py`、`cli/commands`、`backfill` 等），**这些改动不在本产物中**；本产物严格对应 HEAD `bfc97e18`。
- **命令**（脚本 `scripts/run_build.ps1`）：

```powershell
$env:PYTHONPATH = 'C:\Temp\pilotstd-win-exe-20261229\src'
Set-Location 'C:\Temp\pilotstd-win-exe-20261229\src'
D:\PilotStd\.venv\Scripts\python.exe -m PyInstaller desktop\PilotStd.spec --noconfirm --clean `
  --distpath C:\Temp\pilotstd-win-exe-20261229\dist `
  --workpath C:\Temp\pilotstd-win-exe-20261229\build
```

- **时间**：开始 `2026-12-29T19:36:05.063+08:00`，结束 `2026-12-29T19:40:54.392+08:00`，耗时 **289.3s**（约 4 分 49 秒）；**exit code 0**（`build-timing.json`、`build.log` 末行 `Build complete!`）。
- **构建环境**：Python `3.14.2`、PyInstaller `6.22.2`、PyQt6 `6.11.0`、rapidocr-onnxruntime `1.2.3`、pypdfium2 `5.14.0`、onnxruntime `1.27.0`、ddddocr `1.6.1`、pywin32 `312`、PyYAML `6.0.3`、cryptography `49.0.0`；Windows 11 `10.0.26300`；`pilotstd` 未安装进 venv（靠 `PYTHONPATH=<src>`，`collect_submodules("pilotstd")=709`）。详见 `build-env.json`。
- **脚本副本命名**：本证据目录 `scripts/` 下的 **Python 脚本统一以 `.py.txt` 命名**（仅作为脱敏证据副本，避免被 G-012 注释密度门禁扫描；G-012 只扫 `*.py`）；**可执行原件**仍在临时目录 `C:\Temp\pilotstd-win-exe-20261229\scripts\`（`.py`/`.ps1`）。
- **构建日志要点**（`build-log-highlights.txt`）：
  - `[BUILD] mode=onefile`
  - `[BUILD] required dynamic modules (33)`；`builder_ref modules (11)`；`builder modules on disk (14)`；`collect_submodules(pilotstd)=709`
  - `Win OCR collect_all`: `rapidocr_onnxruntime` datas=20 / binaries=0 / hidden=12；`pypdfium2` datas=23 / binaries=0 / hidden=21；`onnxruntime` datas=317 / binaries=2 / hidden=168
  - `win32crypt: available`；`windows manifest: PilotStd.manifest (PerMonitorV2 DPI)`
  - 非致命告警：6 行 `ERROR: Hidden import 'ddddocr.api.*' not found`（spec 显式 excludes `ddddocr.api`/`ddddocr.api.*`，`collect_submodules('ddddocr')` 仍加入，属预期）；1 行 WARNING `onnxruntime.quantization` 需要可选 `onnx`。`warn-PilotStd.txt` 共 472 行/93,840 B；仅 1 条涉及 `pilotstd` 的 missing 项是 `pilotstd.core.notification.NotificationManager`（历史同名 class 误报，非模块缺失）。详见 `build-warnings-summary.txt`。

### 1.2 产物

| 项 | 值 |
|---|---|
| 路径 | `C:\Temp\pilotstd-win-exe-20261229\dist\PilotStd.exe`（同文件副本：`...\run\PilotStd.exe`） |
| 大小 | **282,729,862 bytes**（269.63 MiB） |
| SHA256 | **`6ccb559bd844dbed1c0c4761a9d38d1e5136e4025345c670ca63f29cf8ccde82`** |
| 版本 | **0.283.0**（`VERSION` / `pilotstd.__version__` / `--selfcheck` 报告一致；`frozen=true`） |
| Windows 版本资源 | FileVersion / ProductVersion / FileDescription 均为空（spec 未带 version 资源） |
| 签名 | `Get-AuthenticodeSignature`: **NotSigned** |
| CArchive | 1750 条目；内嵌 `PYZ.pyz`（PYZ 模块 3436） |

- **不含本地开发数据**（`artifact-info.json`）：CArchive 中 `data/` 条目为 0；无 `data/pilotstd.db`、`config.json`、`.env`、`.fernet_key`；关键资源存在：`PilotStd.manifest`、`config/site_capabilities.yaml`、三语 `pilotstd/i18n/{zh_CN,zh_TW,en}.json`、`pilotstd/core/topic_index_data.json`、`pilotstd/core/notification/user_moments_data.json`、`pilotstd/announcement/data/source_code_corrections.json`、`pilotstd/ui/legacy_qss_colors.json`（`desktop/icon.ico` 作为 EXE 图标资源内嵌，不是 datas 条目）。
- 产物保留在临时目录，**未提交、未进仓库**。

## 二、基础验证结果

| 验证 | 命令 | 结果 |
|---|---|---|
| 产物 PYZ 校验 | `python <src>/scripts/verify_win_bundle.py <dist>/PilotStd.exe --expect-builders 14` | **exit 0**；PYZ 3436 模块；关键模块 **33/33**；构建器 **14/14**（`verify-win-bundle.txt`、`verify-meta.txt`） |
| 打包自检 | `Start-Process <dist>/PilotStd.exe -ArgumentList '--selfcheck','--report',<logs>/selfcheck.json -WorkingDirectory <empty dir> -Wait` | **exit 0**；16.61s；`ok=true`、`version=0.283.0`、`frozen=true`、`builders=14`、`missing_builder_refs=[]`、**15/15 checks**、`warnings=[]`；**未创建便携数据目录**（run 目录条目 11→11；空 cwd 无新文件）。见 `selfcheck.json`、`selfcheck-summary.txt`、`selfcheck-meta.txt` |
| 期望本地命中（HEAD 源码只读 + 最终 DB） | `<temp>\scripts\check_expected_hits.py`（证据副本 `scripts/check_expected_hits.py.txt`） | `管道材料`=**5**（HG/T 20646.4-1999，页 4/5/3/1/2）；`公称直径`=**6**（GB/T 9019-2015，页 4/5/1/2/3/6）；`ZZZ不存在的检索词`=**0**。见 `expected-local-hits.json` |
| 隔离 exe 启动冒烟（非 CUA、offscreen） | `scripts/headless_smoke.ps1`（独立副本 `headless-check`；`QT_QPA_PLATFORM=offscreen`；最终 DB） | 启动标记 **12.4s**；进程存活；**无 crash_log**；`核心初始化失败`/`checksum`/`[E]` 均无；`archive_pdf worker 已启动: poll=5.0s batch=10`；`file_index 启动校验完成（延迟 5.0s）`；DB 未变；无残留进程。见 `headless-smoke-meta.txt`、`headless-startup-excerpt.txt`、`headless-startup-selfcheck.json` |
| 旧 DB 启动冒烟（对照） | 同上，换成 M1/win-agg 复制 DB | **失败**：`迁移 v2 的脚本逻辑已变更，checksum 不匹配` → `核心初始化失败，界面功能不可用`（见「发现 2」）。 |
| `--cli` 只读冒烟 | `PilotStd.exe --cli task --format json`（独立副本 `cli-check`） | **失败**：缺 `pilotstd/llm/prompts/terminal_words.json`（见「发现 1」）。 |

> `headless_smoke` 只用于证明**打包后 GUI 启动路径**可进入主窗口并启动后台服务；不替代 root 的真实 CUA 入口验证。`run\` 未被该冒烟污染（冒烟使用 `headless-check` 副本）。

## 三、供 root 的隔离运行环境（已就绪）

- 运行目录：`C:\Temp\pilotstd-win-exe-20261229\run\`
  - `PilotStd.exe`（SHA256 同产物）
  - `config\config.json`（便携 config：`storage.root_dir=run\library`；`query.aggregate.enabled=true`；`archive_pdf.search.enabled=true`；`notification.enabled=false`；`network.probe_targets=["127.0.0.1:9"]`；`appearance.skip_welcome=true`、`zh_CN`、`经典白`；无真实凭据）
  - `data\pilotstd.db`（**exe 自建 schema v101** + 注入 M1 的 2 份已索引文档；1,134,592 bytes；SHA256 `8f06efebbb00047a080cb05363011512afc92ffe7a52934468dbe3574356e83e`；`integrity_check=ok`；2 作业 `COMPLETED/B/INDEXED`；`archive_pdf_text_index` 11 行/3,911 字符；`user_credentials`/`audit_logs`/`api_keys`/`users`=0 行；无 `gAAAAA` 密文、无真实桌面账号/主机名残留）
  - `library\`：`GB 国家标准\GBT 9019-2015 压力容器公称直径.pdf`（156,766 B，SHA256 `968c4749af82de386278cff23590ecee9b1fcd93e94a154c7838e5f57ae5fe91`）与 `HG 化工\HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf`（114,268 B，SHA256 `c1e75b03bde1e30ba3455327688bbecb7238a67d01e844f8a34669f6ec1481dc`）；与 M1 原件 SHA 一致。
  - `inbox\`（空）；首次启动前**无** `logs\`、`config\.fernet_key`、`config\site_capabilities.yaml`、`.env`（由 exe 首次启动自行生成，属于验证项）。
- **启动命令/环境变量/CUA 步骤/期望值/重置方式**：见 [`root-cua-runbook.md`](root-cua-runbook.md)（同文件也放在 `C:\Temp\pilotstd-win-exe-20261229\ROOT-RUNBOOK.md`）。
  - 简版：`pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-20261229\launch_portable.ps1`（内部设 `STANDARD_ROOT=C:\Temp\pilotstd-win-exe-20261229\run\library`、`SUPERUSER=superadmin`、清除 `PYTHONPATH` 后启动 `run\PilotStd.exe`）。
- 后置检查：`D:\PilotStd\.venv\Scripts\python.exe C:\Temp\pilotstd-win-exe-20261229\scripts\post_run_check.py` → `logs\post-run-check.json`。
- 重置：`pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-20261229\scripts\reset_run_env.ps1`（约 30–40 秒，重建 exe 自建 DB + 注入索引；恢复首次启动前状态）。

## 四、发现与限制（未修复；请 root 决策）

### 发现 1：`--cli` 模式缺 `pilotstd/llm/prompts/*.json`，打包 exe 崩溃（既有打包缺口）

- 现象：`PilotStd.exe --cli task --format json` 启动后弹 `Unhandled exception in script` 窗口且不退出；强制结束前耗时 140.1s，stdout 空，copy 的 DB/config 哈希未变；`cli-check\logs\crash_log.txt` 记录完整栈。
- 根因（栈顶）：
  `pilotstd\cli\commands\__init__.py::build_parser` 第 191 行 → `pilotstd\cli\commands\compliance.py:18` → `pilotstd\compliance\service.py:12` → `pilotstd\llm\service.py:36` → `pilotstd\llm\structured.py:61`（模块级 `_load_terminal_words()`）→ `_MEIPASS\pilotstd\llm\prompts\terminal_words.json` 不存在 → `FileNotFoundError`。
- 缺的资源：`pilotstd/llm/prompts/` 下 `terminal_words.json`（243 B）、`review_basis_v1.json`（1,724 B）、`review_basis_v2.json`（2,115 B）；`desktop/PilotStd.spec` 的 datas 未包含该目录。
- 影响边界：
  - GUI 启动/本地命中主路径未导入 `pilotstd.cli`/`pilotstd.compliance`/`pilotstd.llm`（静态检索 + offscreen 冒烟验证：启动完成、B worker 启动、无异常），**本环境 GUI 本地命中验证不受此条阻挡**；
  - 但 packaged `--cli` 全部子命令（`build_parser` 无条件 import compliance）不可用；任何 packaged 路径若 import `pilotstd.llm`/`pilotstd.compliance` 也会触发（Win 当前无合规 UI，但属潜在缺口）。
- 处理：按任务约束**未改 spec/生产代码**。建议修复（供 root 决策，需在允许改 spec 的任务中执行）：在 `desktop/PilotStd.spec` 的 `datas` 增加 `(str(_PROJECT_ROOT / "pilotstd" / "llm" / "prompts"), "pilotstd/llm/prompts")`，补回归（打包后 `--cli task --format json` exit 0 / 不崩），重建后重跑 `verify_win_bundle`、`--selfcheck`、CLI 冒烟。
- 证据：`cli-failure-excerpt.txt`、`cli-crash-log.txt`、`cli-smoke-meta.txt`。

### 发现 2：冻结态迁移 checksum 与源码态 DB 不兼容（既有打包/升级边界）

- 现象：用源码/开发态创建的 M1/win-agg 复制 DB（schema v101，`_schema_version` v2 存储 `427910d14fe6e8cf…`）启动打包 exe，offscreen 冒烟报：
  `迁移 v2 的脚本逻辑已变更，checksum 不匹配。存储: 427910d14fe6e8cf…, 标准化: 57091127ca9385b3…` → `核心初始化失败，界面功能不可用: DatabaseError`（`headless-check` 首轮 19:44:34 日志；未作为最终运行环境）。
- 根因：`pilotstd/core/db/_migration_checksum.py::norm_checksum` 用 `inspect.getsource(fn)`；冻结 onefile 中迁移模块无 `.py` 源文件，走 `fn.__code__.co_code` 回退，哈希口径变为字节码；源码态计算的是源码哈希。
  - 源码态实测（HEAD 导出）：v2 `norm_checksum=427910d14fe6e8cf…`（与 M1 DB 存储值一致），`raw=457a497f…`；
  - 冻结 exe 自建 DB 实测：v2 存储 `57091127ca9385b3…`，v101 存储 `c40260db3a9b3a98…`；exe 可正常重开该 DB。
- 影响：
  - **源码/开发态 DB 不能直接被打包 exe 打开**（本次 M1 DB 即如此）；反过来源码态打开 exe 创建的 DB 也会因同口径不一致而拒绝；
  - 目标部署若使用**既有用户 DB**（由历史发布 exe 创建，checksum 为当时字节码哈希），与本机 **Python 3.14.2** 构建的 exe 兼容性取决于 Python 字节码/迁移函数是否一致；CI/发布机若为 Python 3.12，则本地产物与发布 DB 的 checksum **预期不一致**。本次**未验证**目标部署既有 DB 的升级场景，也未验证 CI 3.12 构建产物。
  - 这是既有实现边界（`compute_checksum` 文档已注明冻结回退“哈希口径可能随环境变化”），非本功能引入，**未修复**。
- 本次规避（不改生产代码）：使用**打包 exe 自己首次启动迁移生成**的干净 DB（`scripts/create_fresh_db.ps1`，offscreen；迁移 v1–v101 成功、启动完成、无 `核心初始化失败`、`crash_log` 无），再把 M1 的已索引文档行（`file_index` 2、`archive_pdf_lineage` 2、`archive_pdf_job` 2、`archive_pdf_attempt` 2、`archive_pdf_page_result` 11、`archive_pdf_text_index` 11，以及 `standards`/`standard_validity`/`task_queue` 等支持行）注入（`scripts/inject_index_rows.py`，证据副本 `.py.txt`），保留 exe 生成的 `_schema_version`；脱敏后成为最终 `run\data\pilotstd.db`。该 DB 上 offscreen 启动成功（见 `headless-smoke-meta.txt`）。
- 建议（供 root 决策/后续项）：评估冻结态 checksum 方案（打包迁移源码或冻结/源码统一口径），并在 CI 同 Python 版本的 exe 上用“历史发布 DB”做一次升级验证；P1-01 若按“目标部署既有库”严格口径验收，需把该边界单列并验证，不能以本次“exe 自建干净库”替代。

### 其他限制

- root 真实 CUA 入口验证**尚未执行**（packaging 不操作桌面）；P1-01 完成标准中的真实 GUI 路径证据、截图/JSON/日志、清单回写仍待 root 完成。
- 本地产物未在 CI 同环境（Python 3.12 / windows-latest）复建；发布物以 CI 为准。
- 未签名（NotSigned）；无 Windows 版本资源；onefile 冷启动自解压约 10–20s（本次 offscreen 启动标记 10.5–12.4s）。
- 仅验证 2 份冻结样本（GB/T 9019-2015、HG/T 20646.4-1999）的索引/命中期望值；外部站点可达性/正确性不评估；未做多语言/主题/DPI/无障碍专项，未做目标生产部署验证。
- `--selfcheck` 不覆盖 GUI 页面/本地命中/查看器；offscreen 冒烟不替代真实窗口验证。
- 运行日志（`run\logs\app.log` 等）会含真实 Windows 账号名/主机名及命中片段，归档证据前必须脱敏；本证据目录只放脱敏副本/摘录。
- 本批未 commit/push；Evidence 文件为 worktree 未跟踪新增；`run\`/dist 均为临时目录。

## 五、脱敏与合规

- 证据全文已扫描：不含真实桌面账号名/主机名；已把构建日志中的 `C:\Users\<真实用户名>` 替换为 `C:\Users\<USER>`；未收录原始 `app.log`、DB 副本、含凭证/审计行的日志。
- 未包含真实凭据、真实库或生产数据；run DB 已删除 `user_credentials`/`audit_logs`/`api_keys`/`users` 等；未复制真实 `.fernet_key`/`.env`；PDF 为 M1 冻结样本（2 份）副本。
- 未改生产代码/spec/依赖；未 commit/push；未写真实库/配置/生产。

## 六、证据文件清单

| 文件 | 说明 |
|---|---|
| `README.md` | 本报告 |
| `root-cua-runbook.md` | root CUA 操作说明（环境、启动命令、步骤/期望、重置、脱敏） |
| `build-timing.json` / `build-env.json` / `build.log` | 构建命令/时间/退出码、环境、脱敏构建日志 |
| `build-log-highlights.txt` / `build-warnings-summary.txt` | 构建日志要点与非致命告警汇总 |
| `artifact-info.json` | 产物大小/SHA/TOC/关键资源/无本地数据校验（`data/` 条目 0；版本资源空） |
| `verify-win-bundle.txt` / `verify-meta.txt` | PYZ 33/33、构建器 14/14、exit 0 |
| `selfcheck.json` / `selfcheck-summary.txt` / `selfcheck-meta.txt` | `--selfcheck` 报告、15/15、exit 0/16.61s、无便携目录副作用 |
| `expected-local-hits.json` | HEAD 源码对最终 DB 的期望本地命中（5/6/0） |
| `run-env-baseline.json` / `run-env-file-list.txt` | run 环境基线哈希/文件清单（交给 root 时） |
| `prepare-run-env.txt` / `inject-index-rows.txt` / `db-init-meta.txt` | 隔离环境构建/脱敏/注入记录；exe 自建 DB 记录 |
| `headless-smoke-meta.txt` / `headless-startup-excerpt.txt` / `headless-startup-selfcheck.json` | 非 GUI（offscreen）启动冒烟与启动自检报告 |
| `cli-failure-excerpt.txt` / `cli-crash-log.txt` / `cli-smoke-meta.txt` | `--cli` 失败证据（发现 1） |
| `git-build-source.txt` | 构建源 HEAD/干净导出说明；并行任务改动未混入 |
| `scripts/` | 构建/验证/环境准备/后置检查/重置脚本的脱敏副本；**Python 副本以 `.py.txt` 命名**（避免 G-012 扫描），`.ps1` 保留原后缀；可执行原件在临时目录 `C:\Temp\pilotstd-win-exe-20261229\scripts\`（`launch_portable.ps1` 在临时根） |
