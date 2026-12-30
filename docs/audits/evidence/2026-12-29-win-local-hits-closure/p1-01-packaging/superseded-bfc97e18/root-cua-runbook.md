# P1-01 打包 exe · root CUA 真实验证操作说明

> 打包方（packaging / task-3）已完成的：构建、PYZ 校验、`--selfcheck`、非 GUI 冒烟、隔离环境准备。  
> **以下真实入口验证由 root 使用 CUA 执行**（packaging 未操作桌面）。

## 1. 结论速览

- exe：`C:\Temp\pilotstd-win-exe-20261229\run\PilotStd.exe`（与 `dist\PilotStd.exe` 同一文件）
- 大小：282,729,862 bytes（269.63 MiB）
- SHA256：`6ccb559bd844dbed1c0c4761a9d38d1e5136e4025345c670ca63f29cf8ccde82`
- 版本：`0.283.0`（`frozen=true`；无 Windows FileVersion 资源）
- 构建：HEAD `bfc97e18` 的干净 `git archive` 导出；PyInstaller 6.22.2 / Python 3.14.2；onefile；exit 0；289.3s
- 产物校验：`verify_win_bundle.py` PASS（33/33 关键模块、14/14 构建器、PYZ 3436 模块）；`--selfcheck` exit 0（15/15 checks、ok=true）
- 已知缺口（不影响 GUI 本地命中的启动路径，但请知情）：`--cli` 模式因包内缺 `pilotstd/llm/prompts/*.json` 崩溃；详见证据 README「发现与限制」。**不要用 `--cli` 做本环境验证。**

## 2. 隔离环境（仅临时目录，不写真实库/配置/生产）

| 项 | 路径 |
|---|---|
| 根目录 | `C:\Temp\pilotstd-win-exe-20261229\` |
| 运行目录（exe 同级数据） | `C:\Temp\pilotstd-win-exe-20261229\run\` |
| exe | `run\PilotStd.exe` |
| 便携 config | `run\config\config.json` |
| 临时库/索引 DB | `run\data\pilotstd.db`（由 exe 自建 schema v101 + 注入 M1 的 2 份已索引文档；已脱敏） |
| 库根（2 份 PDF） | `run\library\` |
| 证据与日志（非 run） | `C:\Temp\pilotstd-win-exe-20261229\logs\` |

- `run\` 当前是**首次启动前**状态：只有 `config\config.json`、`data\pilotstd.db`、`library\`、`inbox\`、`PilotStd.exe`；无 `.fernet_key`、无 `site_capabilities.yaml`、无 `logs\`（首次启动会生成，属正常）。
- 库内 2 份文档（冻结 M1 样本）：
  - `GB/T 9019-2015`《压力容器公称直径》`GB 国家标准\GBT 9019-2015 压力容器公称直径.pdf`，156,766 bytes，SHA256 `968c4749…`
  - `HG/T 20646.4-1999`《化工装置管道材料控制专业提出的设计条件》`HG 化工\HGT 20646.4-1999 …pdf`，114,268 bytes，SHA256 `c1e75b03…`
- 索引：2 作业 `COMPLETED/B/INDEXED`；`archive_pdf_text_index` 11 行 / 3,911 字符；无待处理作业。
- 关键配置：`storage.root_dir=run\library`；`query.aggregate.enabled=true`；`archive_pdf.search.enabled=true`；`notification.enabled=false`；`network.probe_targets=["127.0.0.1:9"]`（网络探测视为离线，隔离外站）；`appearance.skip_welcome=true`、`zh_CN`、`经典白`。
- 脱敏：run DB 中 `user_credentials` / `audit_logs` / `api_keys` / `users` 等均为 0 行；未复制 `.env`、真实 `.fernet_key`；config 无真实凭据。首次启动会新建 DPAPI `.fernet_key`，并把（空的）渠道凭据从 config 迁入 DB（4 行空壳，非真实凭据）。

## 3. 启动命令与环境变量

```powershell
pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-20261229\launch_portable.ps1
```

脚本等价于：

```powershell
$env:STANDARD_ROOT = 'C:\Temp\pilotstd-win-exe-20261229\run\library'
$env:SUPERUSER = 'superadmin'
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
Start-Process -FilePath 'C:\Temp\pilotstd-win-exe-20261229\run\PilotStd.exe' `
  -WorkingDirectory 'C:\Temp\pilotstd-win-exe-20261229\run'
```

- `SUPERUSER=superadmin`：非 admin 测试名；不写真实凭据。
- `STANDARD_ROOT` 与 config `storage.root_dir` 一致，均指向临时 library。
- 不要设置 `PYTHONPATH`；不要从 worktree 运行 `main.py`；不要指向真实库。
- 冷启动（onefile 自解压）约 10–20 秒；请等主窗口出现（`run\logs\app.log` 出现 `PilotStd 启动完成`）。

## 4. CUA 验证步骤与期望（P1-01 真实入口）

1. **启动**：按上节启动；确认主窗口出现（`skip_welcome=true`，直接主界面）；无错误弹窗/崩溃。
2. **进入聚合搜索**：打开聚合搜索页，确认存在第三页签「本地正文命中」及覆盖提示。
3. **本地命中 1**：查询 `管道材料` → 本地应有 **5 条**：标准号 `HG/T 20646.4-1999`，页码 `4,5,3,1,2`（首条第 4 页）；外部站点结果可能稍后出现，不评估外部正确性/可达性。
4. **本地命中 2**：查询 `公称直径` → 本地应有 **6 条**：标准号 `GB/T 9019-2015`，页码 `4,5,1,2,3,6`。
5. **空态**：查询 `ZZZ不存在的检索词` → 本地 **0 条**（空态/「共 0 条」；打开按钮禁用），应用不崩溃。
6. **打开本地 PDF**：对首条命中点击「打开本地 PDF」（或双击）→ 本机默认查看器打开正确 PDF（本机前序实例为 SumatraPDF：S08=GB/T 9019-2015、S12=HG/T 20646.4-1999）；用只读进程命令行/窗口标题核对目标文件；关闭查看器。
7. **关闭**：正常关闭 PilotStd 窗口（点 X / 应用内退出）；确认进程退出码 0、无残留 `PilotStd.exe` / `SumatraPDF.exe`。
8. **后置检查**：
   ```powershell
   D:\PilotStd\.venv\Scripts\python.exe C:\Temp\pilotstd-win-exe-20261229\scripts\post_run_check.py
   Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'PilotStd|SumatraPDF' } | Select-Object ProcessId, Name, CommandLine
   ```
   期望：`db_ok=true`（integrity ok；2 jobs `COMPLETED/B/INDEXED`；11 行/3,911 字符；2 份 PDF SHA 不变）；`crash_log_present=false`；有 `run\data\backups\pilotstd_exit_*.bak`；`run\logs\app.log` 有 `PilotStd 启动完成`、`archive_pdf worker 已启动`、`file_index 启动校验完成`、无 `核心初始化失败`。
9. **留证**：截图/JSON/日志摘录/退出码/进程核对；完成后归档到 `docs/audits/evidence/2026-12-29-win-local-hits-closure/p1-01-packaging/root-cua/`（由 root 归档）。

### 留证脱敏提醒

- `run\logs\app.log` 与 `logs\cli-stderr.txt` 含**真实 Windows 桌面账号/主机名**（如 `actor=…`、`actor_domain=…`）与本地路径；**不要整份复制进仓库证据**，只摘录并替换为 `<USER>`/`<HOST>`。
- 截图请裁掉/遮挡桌面账号/路径；本地命中片段来自冻结样本短摘录（≤120 字），不要截入整页正文或绝对路径；保留条数/标准号/页码/空态等断言。
- 不写真实凭据；不访问/下载真实生产文件；外部站点仅应用口径，不评估正确性。

## 5. 失败时排查

- 看 `run\logs\app.log`、`run\logs\crash_log.txt`；首次启动约 10–20s，勿过早判定卡死。
- 首次启动日志应含：`能力书已播种`（目标在 `run\config\site_capabilities.yaml`）、`single-instance lock acquired: ...\run\data\pilotstd.lock`、`启动自检通过`（library_root 指向 `run\library`）、`PilotStd 启动完成`、`archive_pdf worker 已启动`、`file_index 启动校验完成`。便携路径本身可通过 `run\logs\app.log`、`run\config\`、`run\data\` 这些实际落盘位置确认。
- 若出现 `核心初始化失败` 或 `checksum 不匹配`：run DB 可能被非 exe 方式替换；执行下方重置。
- 若启动错误弹窗（如 `--cli` 的 `Unhandled exception in script`）：不要用 `--cli`；关闭该进程（任务管理器/PowerShell 结束 `PilotStd.exe`）后再按正常 GUI 启动。

## 6. 重置环境（可重复验证）

```powershell
pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-20261229\scripts\reset_run_env.ps1
```

约 30–40 秒；重建 `run\config`、`run\data`（exe 自建 DB + 注入 2 份索引）、`run\library`，并恢复 `run\` 首次启动前状态（保留 exe）。重置前请先确保没有 `run\` 的 PilotStd 进程在运行。

> 为什么不能直接用 M1/win-agg 的 DB：见证据 README「发现 2：冻结迁移 checksum」。M1 DB 是源码/开发态创建的，打包 exe 会报 v2 checksum 不匹配；必须用 exe 自建 DB（本环境已按此准备）。

## 7. 相关文件

- 证据 README：`D:\PilotStd-wt\archive-pdf-model\docs\audits\evidence\2026-12-29-win-local-hits-closure\p1-01-packaging\README.md`
- 原始日志/脚本（temp，不入库）：`C:\Temp\pilotstd-win-exe-20261229\logs\`、`...\scripts\`
- 后置检查：`C:\Temp\pilotstd-win-exe-20261229\scripts\post_run_check.py` → 输出 `logs\post-run-check.json`
