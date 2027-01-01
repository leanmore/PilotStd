# Win 便携配置运行手册：下载目录 / 网络探测 / `.env`（2026-12-04，v0.264.0）

> 适用：Windows 单文件便携版（onefile，`PilotStd-v<version>-win64.zip` 解压即用）。
> 相关边界：`docs/onboarding/08-known-boundaries.md`「Win 便携路径/网络探测配置收口」；
> 模块接线：`docs/architecture/modules/ui.md`、`docs/architecture/modules/core.md`。
> 本文只讲**怎么查、怎么改、怎么回滚**，不改代码。

## 一、先定位「当前用的是哪套目录/配置」

1. 应用内：设置 → 存储 → **数据目录诊断**（只读面板）：`config_dir`/`data_dir`/`log_dir`、
   来源（`portable`/`appdata`/`temp`/`dev`）、可写性、磁盘空间。
2. 日志：`<log_dir>/app.log` 启动首行附近有 `portable data dir resolved: source=... root=...`。
3. 解析顺序（唯一实现 `pilotstd/platform/portable_paths.py`）：
   `exe 同级 → %APPDATA%/PilotStd → %TEMP%/PilotStd`，逐级**写探测**；三级全失败才弹窗退出。
   - `source=portable`：`config/ data/ logs/` 在 exe 同级；
   - `source=appdata`/`temp`：`config` 与 `data` 同根（回退布局），`logs` 在根下 `logs/`。

> **数据目录不在 zip 内**：升级只替换 `PilotStd.exe`、保留 exe 同级数据目录；整目录删除
> 重解压 = 重置数据。

## 二、下载目录（启动预创建）

- **口径**：`<data_dir>/downloads`；启动时预创建，失败只写 WARNING 并继续启动
  （`_run_main._ensure_downloads_dir`）。**绝不写 exe 目录**。
- **排障**：
  - 启动日志出现 `pre-create downloads dir failed (startup continues): ...` ⇒ 多半是
    `data_dir` 所在磁盘只读/空间不足；按第一节确认 `source`，必要时把 exe 移到可写目录，
    或让回退链接管（exe 同级不可写会自动回退 `%APPDATA%/PilotStd`）。
  - 找不到下载文件：先看设置页诊断里的 `data_dir`，不要再去 exe 目录找（历史版本
    v0.263.0 及以前可能残留在 `exe 同级/downloads`，可手工迁移到 `<data_dir>/downloads`）。
- **回滚**：代码回退 `pilotstd/ui/main_window/parts/_run_main.py` 即可；无数据迁移。

## 三、网络探测（企业网封端口 / 误判离线）

### 3.1 现象与判据

- 状态栏显示离线（红条「离线模式（只读）」），但浏览器/其它程序能上网；
- `<log_dir>/app.log` 中网络状态机持续 `network state changed: offline (system_offline)`；
- 环境常见于企业网：默认探测目标 `223.5.5.5:443`、`1.1.1.1:443` 的 443 被防火墙拦截
  （或只放行 HTTP 代理/内网地址）。

### 3.2 改探测目标/超时/周期（配置键，**推荐**）

编辑解析后的 `config.json`（位置 = 设置页诊断的 `config_dir`；便携态 `exe 同级/config/config.json`）：

```json
{
  "network.probe_targets": ["10.1.2.3:8080", "intranet.example:443"],
  "network.probe_timeout_seconds": 3.0,
  "network.probe_interval_seconds": 10.0
}
```

要点：

- `network.probe_targets`：列表，每项 `"host:port"` 字符串或 `{"host": "10.1.2.3", "port": 8080}`；
  **任一连通即判在线**；重复项自动去重；非法条目跳过并 WARNING。
- `network.probe_timeout_seconds`：单目标 TCP 连接超时，默认 `1.5`；内网/慢链路可放宽到 3~5s。
- `network.probe_interval_seconds`：后台探测间隔，默认 `5.0`；低于 `1.0` 会被夹到 1s（防高频探测）。
- **非法/空配置回退默认并 WARNING**（日志可见 `network.probe_* invalid ... fallback`），
  不会让网络底座静默失效。
- **改完需重启应用**：网络服务在 `MainWindow._setup_network()` 首次创建时取配置快照，
  运行期不热更新（有意：避免探测参数抖动）。
- 也可用横幅「重试」按钮：清空站点失败集合并立即探测一次（不改探测目标）。

### 3.3 验证

1. 重启后 `<log_dir>/app.log` 应出现网络状态回到 `online (ok)`（连续成功 2 次才撤销
   `degraded(recovering)`，属抗抖动的正常延迟）；
2. 状态栏标签回到「在线」、横幅消失；
3. 若仍离线，用 PowerShell 手工验证目标是否可达：
   `Test-NetConnection 10.1.2.3 -Port 8080`（或 `tnc`）。

### 3.4 相关但不相邻的参数

- `network.timeout`（默认 30s）是**业务请求**超时（`core/config/paths.get_network_timeout`），
  与探测超时不是一回事；误判离线只改 `network.probe_*`。
- 站点失败导致的 `degraded`（黄条）由查询/下载结果反馈驱动，600s 无新失败自动衰减；
  与系统探测目标无关。

## 四、本地检索运行期指标文件（0.284.0 起）

- **用途**：记录本地 PDF 全文检索的脱敏运行期指标（查询词长/单字短词标记、耗时、命中页/返回条数、来源 `win`/`web` 等；不落查询原文、路径或标准号），用于 FTS 评估阈值的只读判定。指标不是 SQLite 表，不写 `win_query_history` 或业务表。
- **默认位置**：`<data_dir>/metrics/local_pdf_search_metrics.jsonl`。
  - **便携态（`source=portable`）**：`PilotStd.exe` 同级的 `data\metrics\local_pdf_search_metrics.jsonl`（即 `<exe同级>\data\metrics\local_pdf_search_metrics.jsonl`）。
  - **回退态**：exe 同级不可写时按第一节顺序回退，`source=appdata` 为 `%APPDATA%\PilotStd\metrics\local_pdf_search_metrics.jsonl`，`source=temp` 为 `%TEMP%\PilotStd\metrics\local_pdf_search_metrics.jsonl`。
  - **怎么确认**：应用内 设置 → 存储 → **数据目录诊断** 查看 `data_dir`；文件就在 `<data_dir>\metrics\` 下。启动日志 `portable data dir resolved: source=... root=...` 可辅助判断。
- **覆盖方式**：环境变量 `PILOTSTD_LOCAL_PDF_SEARCH_METRICS_FILE`，或只读 CLI `archive-pdf-search-metrics --metrics-file <路径>`（仅指定读取对象）。
- **只读查看**：`PilotStd.exe --cli archive-pdf-search-metrics --format text`（或 `--format json`）；读指标文件与 DB 规模，**不创建/不修改** DB 与指标文件；无 DB 时 `assessment.scale.available=false`（`unavailable_reason` 说明原因），仍可做频率/时延判定。
- **运维**：append-only，**无自动轮转/清理**；保留记录供 7 天滚动窗口分析；回收由人工管理（不属临时目录清理范围时不要误删）。

### 3.5 回滚

删掉/还原 `network.probe_*` 三个键即回到默认探测（重启生效）；或回退代码。无数据迁移。

## 四、`.env`（便携配置来源）

- **位置**：`<config_dir>/.env`。便携态 = `exe 同级/config/.env`；回退态 = 回退根 `.env`
  （如 `%APPDATA%/PilotStd/.env`）。开发态额外回退仓库根 `.env`。
- **优先级**：**系统环境变量 > `.env`**（`load_dotenv(override=False)`）。若改了 `.env`
  不生效，先 `echo $env:SUPERUSER` / 检查系统环境变量/启动脚本是否已设置同名变量。
- **加载时机**：路径解析之后、日志/配置/`SUPERUSER` 初始化之前（`main.py::
  _bootstrap_paths_and_env`），因此 `.env` 可以设置 `SUPERUSER` 等启动期变量。
- **文件缺失**：静默（正常状态）；**读取失败**：stderr `[warn] load env file failed: ...`，
  启动继续。
- **不再读取的位置**：onefile 的 `_MEIPASS/.env` 与 exe 同级旧位置（历史实现
  `os.path.dirname(__file__)/.env` 在 onefile 下恒指向 `_MEIPASS`，exe 同级 `.env` 永不生效）。
- **回滚**：代码回退 `main.py`；`.env` 文件本身无副作用（只读进进程环境）。

## 五、自更新写 exe 目录（本次不改，明确边界）

`pilotstd/ui/workers/update_download.py` 仍把新 exe 写到 exe 目录：自更新必须替换 exe 本身，
写入位置受更新机制约束。目录不可写时应用已有「换到可写目录」提示；Authenticode 签名
验证为后续 P3 项，不属本手册的便携数据路径问题。

## 六、一键回归（改完配置/升级后自查）

1. 设置 → 存储 → 数据目录诊断：`source` 与三目录符合预期、可写性正常；
2. 状态栏网络为在线（企业网按第三节改过探测目标后）；
3. `<data_dir>/downloads` 存在；
4. 启动日志无 `pre-create downloads dir failed` / `network.probe_* invalid` WARNING；
5. 需要自动化证据时：`python -m pytest tests/unit/platform/test_network_probe_config.py
   tests/test_main_boot_paths.py tests/gui/test_run_main.py tests/gui/test_network_banner.py -q`。
