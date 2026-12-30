# P1-01 最终构建（`04308ba1`）· root CUA 真实验证操作说明

> **本文件对应最终验收构建 `04308ba1`，替代 `bc9d8a42`（final1）与 `bfc97e18`（旧）的 runbook。**  
> 打包方（packaging）已完成：构建、PYZ 校验、`--selfcheck`、`--cli` 复测、DB checksum 全矩阵 (a)–(e)、最终隔离环境准备与非 GUI 启动冒烟。**真实 GUI 入口验证由 root 使用 CUA 执行**（packaging 未操作桌面）。**最终验收产物 = 本 exe（`92535992…`）**；旧 `bc9d8a42` exe（`071f435a…`）与旧 `bfc97e18` exe 均已 superseded。

## 1. 最终产物与验证结论

| 项 | 值 |
|---|---|
| 提交 / 树 | `04308ba17393713221ded5965e1cdf261df6f2be` / `0fb8f3d75b7becfa44d8798a932a199876b1780d` |
| exe | `C:\Temp\pilotstd-win-exe-final2-20261229\dist\PilotStd.exe`（同文件副本：`...\run\PilotStd.exe`） |
| 大小 | **282,784,658 bytes**（269.68 MiB） |
| SHA256 | **`9253599281649b7b175468e138bbe26384eb1b38aba9f79a4d9319e534cbde4d`** |
| 版本 / 签名 | **0.283.0**（`frozen=true`）；无 Windows FileVersion/ProductVersion 资源；NotSigned |
| 构建 | 干净 `git archive 04308ba1` 导出；PyInstaller 6.22.2 / Python 3.14.2；onefile；**exit 0，21:27:43→21:32:13，270.9s** |
| 产物校验 | `verify_win_bundle.py` **PASS**：PYZ **3441** 模块、33/33 关键模块、14/14 构建器；CArchive 1754 条目；含 `pilotstd/llm/prompts` 3 文件 + **`pilotstd/core/db/migration_checksums.json`**；`data/` 条目 0；无本地 DB/.env/.fernet_key |
| 打包自检 | `--selfcheck` **exit 0**、13.75s；`ok=true`、`version=0.283.0`、`frozen=true`、`builders=14`、`warnings=[]`、15/15 checks；未创建便携数据目录 |
| `--cli` 复测 | **PASS**：`--cli task --format json`（最终 run DB 副本）exit 0、13.38s、stdout 300 B 合法 JSON（archive 2/2、scan 2/2）；无 crash_log、无 atexit/LogHandler traceback |
| **DB 矩阵 (a)–(e)** | **全部 PASS**：(a) 源码→exe PASS；(b) exe→源码 PASS；(c) 旧 M1→新 exe PASS；(d) 旧冻结 exe DB→新 exe PASS（旧 co_code 口径自愈：v2 `57091127…`→`427910d1…`、v101 `c40260db…`→`c44e1f6b…`）；(e) 新 exe 自建 run DB→源码 PASS。详见证据 `final2/db-experiments.md` |

## 2. 最终隔离环境（仅临时目录，不写真实库/配置/生产）

| 项 | 路径 |
|---|---|
| 根目录 | `C:\Temp\pilotstd-win-exe-final2-20261229\` |
| 运行目录 | `C:\Temp\pilotstd-win-exe-final2-20261229\run\` |
| exe | `run\PilotStd.exe`（SHA256 `92535992…`） |
| 便携 config | `run\config\config.json`（13,936 B；SHA256 `1e32c343d2060a165902d990ddf9b132ad90bc46ab46c96f2e1330d993b780ab`） |
| 临时库/索引 DB | `run\data\pilotstd.db`（1,134,592 B；SHA256 `c8b5ef1d4d2a05b325c9c396e155730f5b88ed5d1a4015b2e0bc9ccbbd31645c`） |
| 库根（2 份 PDF） | `run\library\` |
| inbox | `run\inbox\`（空） |
| 原始日志/脚本（temp） | `...\logs\`、`...\scripts\`、`...\exp\` |

- **run 状态**：首次启动前（仅 `PilotStd.exe`、`config\config.json`、`data\pilotstd.db`、`library\`、`inbox\`；**无** `.fernet_key`、`site_capabilities.yaml`、`logs\`、`downloads\`、`.env`、DB sidecar）。
- **DB 来源**：由本最终 exe（`04308ba1`）在全新数据目录迁移生成 schema v101（`_schema_version` 存储 **manifest 源码 norm**：v2 `427910d1…`、v101 `c44e1f6b…`；与源码态一致），再注入 M1 的 2 份已索引文档行（`file_index` 2、`archive_pdf_lineage` 2、`archive_pdf_job` 2、`archive_pdf_attempt` 2、`archive_pdf_page_result` 11、`archive_pdf_text_index` 11，以及 `standards`/`standard_validity`/`task_queue` 等支持行）；已脱敏（`user_credentials`/`audit_logs`/`api_keys`/`users` 0 行；无 `gAAAAA`、无真实账号/主机名残留）。`integrity_check=ok`；2 作业 `COMPLETED/B/INDEXED`；`archive_pdf_text_index` 11 行/3,911 字符。
- 库根 2 份 PDF（冻结 M1 样本）：
  - `GB 国家标准\GBT 9019-2015 压力容器公称直径.pdf`，156,766 B，SHA256 `968c4749af82de386278cff23590ecee9b1fcd93e94a154c7838e5f57ae5fe91`
  - `HG 化工\HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf`，114,268 B，SHA256 `c1e75b03bde1e30ba3455327688bbecb7238a67d01e844f8a34669f6ec1481dc`
- 配置：`storage.root_dir=run\library`；`query.aggregate.enabled=true`；`archive_pdf.search.enabled=true`；`notification.enabled=false`；`network.probe_targets=["127.0.0.1:9"]`；`appearance.skip_welcome=true`、`zh_CN`、`经典白`；无真实凭据。
- **DB 兼容性（04308ba1 已修复）**：新的 source/exe 使用同一 manifest 口径；source↔exe 互开已通过。旧冻结 exe（`bc9d8a42`、同 Python 3.14.2）创建的 DB 首次被新 exe/源码打开时会把旧 `co_code` 口径自愈为 manifest norm（v2/v101 及各迁移；行/索引保持不变）。**仍注意**：自愈依赖同 Python 字节码匹配旧 `co_code` 哈希；本地构建 Python 3.14.2 与 CI 3.12 的旧 Release exe DB 跨字节码自愈**未验证**（见 §7）。

## 3. 启动命令与环境变量

```powershell
pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-final2-20261229\launch_portable.ps1
```

等价：

```powershell
$env:STANDARD_ROOT = 'C:\Temp\pilotstd-win-exe-final2-20261229\run\library'
$env:SUPERUSER = 'superadmin'
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
Start-Process -FilePath 'C:\Temp\pilotstd-win-exe-final2-20261229\run\PilotStd.exe' `
  -WorkingDirectory 'C:\Temp\pilotstd-win-exe-final2-20261229\run'
```

- `SUPERUSER=superadmin`（非 admin 测试名；不写真实凭据）；`STANDARD_ROOT` 与 config `storage.root_dir` 一致。
- 不要设置 `PYTHONPATH`；不要从 worktree 运行 `main.py`；不要指向真实库；不要使用旧 `C:\Temp\pilotstd-win-exe-20261229\run` 或 `...\final-20261229\run`。
- 冷启动（onefile 自解压）约 10–20 秒；等主窗口出现（`run\logs\app.log` 出现 `PilotStd 启动完成`）。

## 4. CUA 验证步骤与期望（P1-01 真实入口）

1. **启动**：按第 3 节启动；主窗口出现（`skip_welcome=true`，直接主界面）；无错误弹窗。
2. **进入聚合搜索**：确认本地正文命中区域/页签及覆盖提示（以 `04308ba1` 实际 UI 为准）。
3. **查询 `管道材料`** → 本地应 **5 条**：`HG/T 20646.4-1999`，页码 `4,5,3,1,2`（首条第 4 页）；外部结果不评估正确性/可达性。
4. **查询 `公称直径`** → 本地应 **6 条**：`GB/T 9019-2015`，页码 `4,5,1,2,3,6`。
5. **查询 `ZZZ不存在的检索词`** → 本地 **0 条**（空态；打开按钮禁用），应用不崩溃。
   - 以上期望已用 `04308ba1` 源码对最终 DB 只读复核（`final2/expected-local-hits.json`）；与上两轮一致。
6. **打开本地 PDF**：对首条命中点击「打开本地 PDF」或双击 → 本机默认查看器打开正确 PDF（本机前序实例为 SumatraPDF：S08=GB/T 9019-2015、S12=HG/T 20646.4-1999）；用只读进程命令行/窗口标题核对目标文件；关闭查看器。
7. **关闭**：正常关闭 PilotStd 窗口（点 X / 应用内退出）；确认退出码 0、无残留 `PilotStd.exe` / `SumatraPDF.exe`；**重点检查 P3-04**：退出时控制台/`run\logs\app.log` 不应出现 `LogHandler` / `atexit` / `RuntimeError` traceback（`bc9d8a42` 已修复 `aboutToQuit` 清理；CLI 退出已复核无 atexit/LogHandler traceback，GUI 退出待本次 CUA 复核）。
8. **后置检查**：
   ```powershell
   D:\PilotStd\.venv\Scripts\python.exe C:\Temp\pilotstd-win-exe-final2-20261229\scripts\post_run_check.py
   Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'PilotStd|SumatraPDF' } | Select-Object ProcessId, Name, CommandLine
   ```
   期望：`db_ok=true`（integrity ok；v101；2 jobs `COMPLETED/B/INDEXED`；11 行/3,911 字符；PDF SHA 不变）；`crash_log_present=false`；有 `run\data\backups\pilotstd_exit_*.bak`；`app_log_markers`：`PilotStd 启动完成`、`archive_pdf worker 已启动`、`启动自检通过`、`file_index 启动校验完成` 为 true，`核心初始化失败`/`checksum 不匹配`/`Traceback`/`atexit`/`LogHandler`/`Exception ignored` 为 false。
9. **留证**：截图/JSON/日志摘录/退出码/进程核对；归档到 `docs/audits/evidence/2026-12-29-win-local-hits-closure/p1-01-packaging/root-cua/`（由 root 归档）。

### 留证脱敏提醒

- `run\logs\app.log` 含**真实 Windows 桌面账号/主机名**与本地路径；**不要整份复制进仓库证据**，只摘录并替换为 `<USER>`/`<HOST>`。
- 截图请裁掉/遮挡桌面账号/路径；本地命中片段来自冻结样本短摘录（≤120 字），不要截入整页正文或绝对路径；保留条数/标准号/页码/空态等断言。
- 不写真实凭据；不访问/下载真实生产文件；外部站点仅应用口径，不评估正确性。

## 5. 失败时排查

- 看 `run\logs\app.log`、`run\logs\crash_log.txt`；首次启动约 10–20s，勿过早判定。
- 首次启动日志应含：`能力书已播种`、`single-instance lock acquired: ...\run\data\pilotstd.lock`、`启动自检通过`、`PilotStd 启动完成`、`archive_pdf worker 已启动`、`file_index 启动校验完成`；如打开的是旧冻结 DB，还会出现 `迁移 vN 的 checksum 为历史冻结态口径，已自动修复为标准化值` WARNING（属预期自愈，不是失败）。
- 若出现 `核心初始化失败` / `checksum 不匹配`：run DB 可能被异常替换；执行第 6 节重置。
- `--cli` 可用（exit 0）；但仅用于隔离诊断，CUA 目标仍是 GUI 真实入口。

## 6. 重置环境（快速、可重复）

```powershell
pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-final2-20261229\scripts\reset_run_env.ps1
```

约 5–10 秒；用保存的 `exp\db\fresh-exe.db`（新 exe 自建干净 DB）+ M1 已索引行重建 `run\`，恢复首次启动前状态（保留 exe）。重置前脚本会终止仅匹配本 `run\` 的 PilotStd 进程。**root 开始 CUA 验证后请勿再随意改动 `run\`**；需要重置时先确保应用已关闭。

## 7. DB 结论与剩余限制

- **已修复**：`04308ba1` 将迁移 checksum 改为优先读取静态源码口径清单（`pilotstd/core/db/migration_checksums.json`，已进包）；源码/冻结一致；新增旧冻结 `co_code` 口径自愈。本轮矩阵 (a)–(e) 全部 PASS：新 exe 创建 DB 存 manifest norm（`427910d1…`/`c44e1f6b…`）；旧冻结 exe DB 首次打开自愈（`57091127…`→`427910d1…`、`c40260db…`→`c44e1f6b…`，全部迁移、行/索引保留）；旧 M1 DB 直接被新 exe 接受。
- **残余限制**：
  1. 旧冻结 DB 的自愈依赖 `sha256(str(current_code.co_code))` 与旧库存储的旧冻结哈希一致 → **同 Python 字节码**。本轮 (d) 用的是 `bc9d8a42` + 本地 Python 3.14.2 创建的旧冻结 DB；旧 **CI（Python 3.12）** 发布 exe 创建的 DB 在本机 3.14.2 新 exe 上的自愈**未验证**（预计需 CI 3.12 新 exe 才能识别其旧 `co_code`）。正式发布应以 CI 同版本构建复验升级路径。
  2. 本地产物 Python 3.14.2 ≠ CI 3.12；未在 CI 同环境复建。
  3. root 真实 CUA 入口验证、P3-04 GUI 退出复测、截图/日志/清单回写仍待 root。
  4. 仅 2 份冻结样本；外部站点不评估；未做多语言/主题/DPI/无障碍专项；exe 未签名、无 Windows 版本资源；onefile 冷启动约 10–20s。

## 8. 相关文件

- 最终证据总报告：`D:\PilotStd-wt\archive-pdf-model\docs\audits\evidence\2026-12-29-win-local-hits-closure\p1-01-packaging\README.md`
- 最终构建证据目录：`...\p1-01-packaging\final2\`；历史 `bc9d8a42`：`...\final\`（已标注 superseded）；旧 `bfc97e18`：`...\superseded-bfc97e18\`
- 临时原始日志/脚本：`C:\Temp\pilotstd-win-exe-final2-20261229\logs\`、`...\scripts\`、`...\exp\logs\`
- 后置检查：`...\scripts\post_run_check.py` → `...\logs\post-run-check.json`
- 旧根目录 `C:\Temp\pilotstd-win-exe-final-20261229\launch_portable.ps1`、`C:\Temp\pilotstd-win-exe-20261229\launch_portable.ps1` 与对应 `ROOT-RUNBOOK.md` 已更新为指向本最终2 run 目录；旧 run 保留但不再用于最终验收。
