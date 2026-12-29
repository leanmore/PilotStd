# P1-01 最终构建（bc9d8a42）· root CUA 真实验证操作说明

> **本文件对应最终构建 `bc9d8a42`，替代上一轮 `bfc97e18` 的 runbook（旧构建已 superseded，不用于最终验收）。**  
> 打包方（packaging）已完成：构建、PYZ 校验、`--selfcheck`、`--cli` 复测、DB checksum 对照、最终隔离环境准备与非 GUI 启动冒烟。**真实 GUI 入口验证由 root 使用 CUA 执行**（packaging 未操作桌面）。

## 1. 最终产物与构建结论

| 项 | 值 |
|---|---|
| 提交 / 树 | `bc9d8a42be4f6252255d2c5d100f1644e0bcea54` / `55da820652f6ea7f71020df5c0c1c962252eafac` |
| exe | `C:\Temp\pilotstd-win-exe-final-20261229\dist\PilotStd.exe`（同一文件副本：`...\run\PilotStd.exe`） |
| 大小 | **282,773,899 bytes**（269.67 MiB） |
| SHA256 | **`071f435a7c7d9cd2bd9266031017711874efe25d0f0e866dbb0fcf6a795f3802`** |
| 版本 | **0.283.0**（`frozen=true`；无 Windows FileVersion 资源；NotSigned） |
| 构建 | 干净 `git archive bc9d8a42` 导出；PyInstaller 6.22.2 / Python 3.14.2；onefile；**exit 0，235.6s** |
| 产物校验 | `verify_win_bundle.py` **PASS**：PYZ **3441** 模块、33/33 关键模块、14/14 构建器；CArchive 1753 条目；含 `pilotstd/llm/prompts/{terminal_words,review_basis_v1,review_basis_v2}.json`；`data/` 条目 0；无本地 DB/.env/.fernet_key |
| 打包自检 | `--selfcheck` **exit 0**、12.6s；`ok=true`、`version=0.283.0`、`frozen=true`、`builders=14`、`warnings=[]`、**15/15 checks**；未创建便携数据目录 |
| `--cli` 复测 | **PASS**：`--cli task --format json`（最终 DB 副本）exit 0、12.25s、stdout 300 B 合法 JSON（2 条 `completed` 任务：archive 2/2、scan 2/2）；无 crash_log、无 atexit/LogHandler traceback（详见证据 `final/cli-*`） |
| 旧缺口 | `bfc97e18` 的 `--cli` 因缺 `pilotstd/llm/prompts` 崩溃，已由 `bc9d8a42` 的 spec + contract test 修复并复测通过 |

## 2. 最终隔离环境（仅临时目录，不写真实库/配置/生产）

| 项 | 路径 |
|---|---|
| 根目录 | `C:\Temp\pilotstd-win-exe-final-20261229\` |
| 运行目录 | `C:\Temp\pilotstd-win-exe-final-20261229\run\` |
| exe | `run\PilotStd.exe`（SHA256 同产物） |
| 便携 config | `run\config\config.json`（SHA256 `6fd21a471cf003720d497cd681fad08be44e64074ff33e2a6e570bc51590abf2`） |
| 临时库/索引 DB | `run\data\pilotstd.db`（1,134,592 B；SHA256 `7ebdfe8c278ad7db17d0697c2b1944ae3b6390069d7d29c506665779e8065bbd`） |
| 库根（2 份 PDF） | `run\library\` |
| inbox | `run\inbox\`（空） |
| 原始日志/脚本（temp） | `...\logs\`、`...\scripts\`、`...\exp\` |

- **run 状态**：首次启动前（只有 `PilotStd.exe`、`config\config.json`、`data\pilotstd.db`、`library\`、`inbox\`；**无** `.fernet_key`、`site_capabilities.yaml`、`logs\`、`downloads\`、`.env`、DB sidecar）。首次启动会自行生成 DPAPI `.fernet_key`、播种 `config\site_capabilities.yaml`、创建 `logs\`/`downloads\`，属正常。
- **DB 来源**：先由本包 exe 以全新数据目录迁移生成 schema v101（`scripts`/`exp` 过程），再注入 M1 的 2 份已索引文档行（`file_index` 2、`archive_pdf_lineage` 2、`archive_pdf_job` 2、`archive_pdf_attempt` 2、`archive_pdf_page_result` 11、`archive_pdf_text_index` 11，以及 `standards`/`standard_validity`/`task_queue` 等支持行）；已脱敏（`user_credentials`/`audit_logs`/`api_keys`/`users` 0 行；无 `gAAAAA` 密文、无真实桌面账号/主机名残留）。`integrity_check=ok`；2 作业 `COMPLETED/B/INDEXED`；`archive_pdf_text_index` 11 行/3,911 字符。
- **重要：不要把其他 DB 换进 `run\data`**。本 exe 只接受与自身冻结口径一致的迁移 checksum；M1/source 创建的 DB 会被拒绝（见证据 `final/db-experiments.md`）。如需重置，使用第 6 节脚本。
- 库根 2 份 PDF（冻结 M1 样本）：
  - `GB 国家标准\GBT 9019-2015 压力容器公称直径.pdf`，156,766 B，SHA256 `968c4749af82de386278cff23590ecee9b1fcd93e94a154c7838e5f57ae5fe91`
  - `HG 化工\HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf`，114,268 B，SHA256 `c1e75b03bde1e30ba3455327688bbecb7238a67d01e844f8a34669f6ec1481dc`
- 配置：`storage.root_dir=run\library`；`query.aggregate.enabled=true`；`archive_pdf.search.enabled=true`；`notification.enabled=false`；`network.probe_targets=["127.0.0.1:9"]`；`appearance.skip_welcome=true`、`zh_CN`、`经典白`；无真实凭据。

## 3. 启动命令与环境变量

```powershell
pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-final-20261229\launch_portable.ps1
```

脚本等价于：

```powershell
$env:STANDARD_ROOT = 'C:\Temp\pilotstd-win-exe-final-20261229\run\library'
$env:SUPERUSER = 'superadmin'
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
Start-Process -FilePath 'C:\Temp\pilotstd-win-exe-final-20261229\run\PilotStd.exe' `
  -WorkingDirectory 'C:\Temp\pilotstd-win-exe-final-20261229\run'
```

- `SUPERUSER=superadmin`（非 admin 测试名，不写真实凭据）；`STANDARD_ROOT` 与 config `storage.root_dir` 一致。
- 不要设置 `PYTHONPATH`；不要从 worktree 运行 `main.py`；不要指向真实库。
- 冷启动（onefile 自解压）约 10–20 秒；等主窗口出现（`run\logs\app.log` 出现 `PilotStd 启动完成`）。

## 4. CUA 验证步骤与期望（P1-01 真实入口）

1. **启动**：按第 3 节启动；主窗口出现（`skip_welcome=true`，直接主界面）；无错误弹窗。
2. **进入聚合搜索**：确认存在第三页签「本地正文命中」及覆盖提示（如本批 UI 已调整，以实际页面为准；本地命中区域应可见）。
3. **查询 `管道材料`** → 本地应 **5 条**：`HG/T 20646.4-1999`，页码 `4,5,3,1,2`（首条第 4 页）；外部结果不评估正确性/可达性。
4. **查询 `公称直径`** → 本地应 **6 条**：`GB/T 9019-2015`，页码 `4,5,1,2,3,6`。
5. **查询 `ZZZ不存在的检索词`** → 本地 **0 条**（空态/「共 0 条」；打开按钮禁用），应用不崩溃。
   - 以上期望已用 `bc9d8a42` 源码对最终 DB 只读复核（`final/expected-local-hits.json`）；三查询在上一轮/本轮结果一致。
6. **打开本地 PDF**：对首条命中点击「打开本地 PDF」或双击 → 本机默认查看器打开正确 PDF（本机前序实例为 SumatraPDF：S08=GB/T 9019-2015、S12=HG/T 20646.4-1999）；用只读进程命令行/窗口标题核对目标文件；关闭查看器。
7. **关闭**：正常关闭 PilotStd 窗口（点 X / 应用内退出）；确认退出码 0、无残留 `PilotStd.exe` / `SumatraPDF.exe`；**重点检查 P3-04**：退出时控制台/`run\logs\app.log` 不应出现 `LogHandler` / `atexit` / `RuntimeError` traceback（`bc9d8a42` 已在 `aboutToQuit` 关闭并移除 LogHandler 引用；CLI 退出已复核无 atexit/LogHandler traceback，GUI 退出待本次 CUA 复核）。
8. **后置检查**：
   ```powershell
   D:\PilotStd\.venv\Scripts\python.exe C:\Temp\pilotstd-win-exe-final-20261229\scripts\post_run_check.py
   Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'PilotStd|SumatraPDF' } | Select-Object ProcessId, Name, CommandLine
   ```
   期望：`db_ok=true`（integrity ok；v101；2 jobs `COMPLETED/B/INDEXED`；11 行/3,911 字符；PDF SHA 不变）；`crash_log_present=false`；有 `run\data\backups\pilotstd_exit_*.bak`；`app_log_markers`：`PilotStd 启动完成`、`archive_pdf worker 已启动`、`启动自检通过`、`file_index 启动校验完成` 为 true，`核心初始化失败`/`checksum 不匹配`/`Traceback`/`atexit`/`LogHandler`/`Exception ignored` 为 false。
9. **留证**：截图/JSON/日志摘录/退出码/进程核对；归档到 `docs/audits/evidence/2026-12-29-win-local-hits-closure/p1-01-packaging/root-cua/`（由 root 归档）。

### 留证脱敏提醒

- `run\logs\app.log` 含**真实 Windows 桌面账号/主机名**（`actor=…`、`actor_domain=…`）与本地路径；**不要整份复制进仓库证据**，只摘录并替换为 `<USER>`/`<HOST>`。
- 截图请裁掉/遮挡桌面账号/路径；本地命中片段来自冻结样本短摘录（≤120 字），不要截入整页正文或绝对路径；保留条数/标准号/页码/空态等断言。
- 不写真实凭据；不访问/下载真实生产文件；外部站点仅应用口径，不评估正确性。

## 5. 失败时排查

- 看 `run\logs\app.log`、`run\logs\crash_log.txt`；首次启动约 10–20s，勿过早判定。
- 首次启动日志应含：`能力书已播种`（目标 `run\config\site_capabilities.yaml`）、`single-instance lock acquired: ...\run\data\pilotstd.lock`、`启动自检通过`（library_root 指向 `run\library`）、`PilotStd 启动完成`、`archive_pdf worker 已启动`、`file_index 启动校验完成`。
- 若出现 `核心初始化失败` / `checksum 不匹配`：run DB 可能被非本 exe 创建的 DB 替换；执行第 6 节重置，**不要**改用 M1 DB 或源码态 DB。
- `--cli` 现在可用（exit 0）；但仅对冻结口径 DB（本 exe 自建）有效；对 source 创建的 DB 会按 checksum 拒绝（预期，见 DB 对照）。

## 6. 重置环境（快速、可重复）

```powershell
pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-final-20261229\scripts\reset_run_env.ps1
```

约 5–10 秒；用保存的 exe 自建干净 DB（`exp\db\fresh-exe.db`）+ M1 已索引行重建 `run\`，恢复首次启动前状态（保留 exe）。重置前脚本会终止仅匹配本 `run\` 的 PilotStd 进程。**root 开始 CUA 验证后请勿再随意改动 `run\`**；需要重置时先确保应用已关闭。

## 7. 相关文件

- 最终证据总报告：`D:\PilotStd-wt\archive-pdf-model\docs\audits\evidence\2026-12-29-win-local-hits-closure\p1-01-packaging\README.md`
- 最终构建证据目录：`...\p1-01-packaging\final\`；旧 `bfc97e18` 记录：`...\p1-01-packaging\superseded-bfc97e18\`（明确标注 superseded，不用于最终验收）
- 临时原始日志/脚本：`C:\Temp\pilotstd-win-exe-final-20261229\logs\`、`...\scripts\`、`...\exp\logs\`
- 后置检查：`...\scripts\post_run_check.py` → `...\logs\post-run-check.json`
- 旧根目录 `C:\Temp\pilotstd-win-exe-20261229\launch_portable.ps1` 已更新为指向本最终 run 目录；旧 `run\` 不再用于最终验收。
