# Release v0.284.0 发布准备证据（2026-12-31 窗口开启；2027-01-01 完成）

> 口径：本目录是**发布前**「发布准备五件套」证据；v0.284.0 是否已发布，以发布后的 GitHub Release 页为最终事实（发布结果见 [2027-01-01-release-v0.284.0.md](../2027-01-01-release-v0.284.0.md)）。生产/真实库全量回填按用户 2027-01-01 决定**待 v0.284.0 部署后**执行，本目录记录该决定与执行口径，不宣称已回填。

## 1. 基线与提交

- 发布准备分支：`chore/release-v0.284.0`（worktree 基于 `main` = `2fc6c2c5`；最后 tag `v0.283.0`）。
- 版本目标：**0.284.0**（`scripts/version.py --release --base 0.283.0` 在提交规则下计算；`bump_version.py --check --base 0.283.0` 通过）。
- 提交：
  - `4c528ff0` `chore(release): prepare v0.284.0`：`VERSION` / `pilotstd/__init__.py` `__version__` / `CHANGELOG.md` 顶部 `## v0.284.0`。
  - `3c78e360` `docs(release): record portable metrics path and backfill deferral`：运行手册补指标落盘位置；backlog 记录生产回填延后决定。
- 三处一致：`VERSION=0.284.0`、`pilotstd/__init__.py __version__="0.284.0"`、`CHANGELOG.md` 顶部 `## v0.284.0 (2026-12-31)`。

## 2. 发布准备五件套状态

| # | 项目 | 状态 | 证据/说明 |
|---|---|---|---|
| 1 | 版本号 bump | 完成 | 见 §1；`bump_version.py --check` 通过 |
| 2 | CHANGELOG | 完成 | `CHANGELOG.md` 顶部 v0.284.0 条目（归档 PDF 本地检索/回填 CLI/埋点与 FTS 阈值 CLI、迁移 checksum、Web 语言、pnpm 授权、发布治理/TEMP 迁移） |
| 3 | exe 重建复验 | 完成（本地） | 见 §3；CI 发布物以合并后 `exe` job 为准 |
| 4 | 便携版指标落盘路径确认 | 完成 | 见 §4；运行手册已给用户可见位置说明 |
| 5 | 生产/真实库全量回填记录归档 | **按用户决定延后** | 2027-01-01 用户决定：待 v0.284.0 部署后再执行；本目录 §5 记录决定与执行口径 |

## 3. exe 重建复验（至少覆盖：指标真实生成 / CLI 只读与 scale.available=false / selfcheck 与 --cli / DB 矩阵）

### 3.1 构建

- 构建源：`git archive` 干净导出 `4c528ff0`（3708 文件）；本地 Windows，Python 3.14.2 / PyInstaller 6.22.2。
- 命令：`python -m PyInstaller desktop/PilotStd.spec --noconfirm --clean --distpath <root>/dist --workpath <root>/build`。
- 结果：exit 0，231.4s（21:50:16 → 21:54:07 +08:00）；exe **282,807,687 字节**，SHA256 `eadf1a22f56c54b7a23edd83b40a2f736cb1bd771cfa558b741c53093195ce1f`。
- 证据：[build-timing.json](exe/build-timing.json)、[build-env.json](exe/build-env.json)、[build.log](exe/build.log)、[build-commit.log](exe/build-commit.log)。

### 3.2 打包产物校验与自检

- `verify_win_bundle.py dist/PilotStd.exe --expect-builders 14`：**exit 0**；PYZ 模块 3443；关键模块 33/33；构建器 14/14。见 [verify-win-bundle.log](exe/verify-win-bundle.log)、[verify-meta.json](exe/verify-meta.json)。
- `PilotStd.exe --selfcheck --report ...`（空工作目录）：**exit 0**、13.54s；`ok=true`、`version=0.284.0`、`frozen=true`、builders=14、**15/15 checks**；空 cwd 仍 0 个文件。见 [selfcheck.json](exe/selfcheck.json)、[selfcheck-meta.json](exe/selfcheck-meta.json)。
- `PilotStd.exe --cli task --format json`（新隔离 run 目录）：**exit 0**、10.41s；stdout 16 B =「暂无任务记录。」（Windows 重定向为 GBK/cp936，已转写）；无 crash_log、无 Traceback/atexit/LogHandler 痕迹。见 [cli-task-meta.json](exe/cli-task-meta.json)。

### 3.3 指标 CLI 只读与 `scale.available=false`

- **缺库分支**：`archive-pdf-search-metrics --db <不存在> --metrics-file <不存在> --format json` → **exit 0**；`assessment.scale.available=false`、`unavailable_reason=db_not_found`；未创建 DB 或指标文件。见 [metrics-cli-missing-db.json](exe/metrics-cli-missing-db.json)、[metrics-cli-missing-db-meta.json](exe/metrics-cli-missing-db-meta.json)。
- **已有 DB 分支**（新 exe 自建隔离 DB）：**exit 0**；`assessment.scale.available=true`、`text_rows=0`、`indexed_chars=0`；DB SHA 前后一致（`36df261d…`）；缺失的指标文件未被创建。见 [metrics-cli-existing-db.json](exe/metrics-cli-existing-db.json)、[metrics-cli-existing-db-meta.json](exe/metrics-cli-existing-db-meta.json)。

### 3.4 指标文件真实生成（重建 exe 的真实聚合搜索）

- 在重建 exe 的隔离 `metrics-run` 数据目录（`skip_welcome=true`、`storage.root_dir=<run>/library`、`query.aggregate.enabled=true`、`archive_pdf.search.enabled=true`）中，经 GUI「聚合搜索」输入 7 字符测试词并检索；本地检索路径真实执行并写出指标。
- 指标文件：`metrics-run\data\metrics\local_pdf_search_metrics.jsonl`（**238 字节，1 条记录**）：`schema=1`、`source=win`、`query_chars=7`、`term_count=1`、`term_lengths=[7]`、`duration_ms=43.66`、`matched_pages=0`、`returned_hits=0`、`limit=20`、`outcome=ok`；**不含查询原文**。
- exe 的只读 CLI 随后读取该文件（默认 `<data_dir>/metrics` 路径）：**exit 0**；`metrics.file_present=true`、`records_valid=1`、`records_invalid=0`；`scale.available=true`；DB SHA 前后一致（`c84a4778…`）。exe 正常关闭，进程遗留 0、crash_log 不存在、Traceback/atexit/LogHandler 0 命中。
- 证据：[exe-generated-metrics.jsonl](exe/exe-generated-metrics.jsonl)、[exe-generated-metrics-meta.json](exe/exe-generated-metrics-meta.json)、[metrics-cli-after-exe.json](exe/metrics-cli-after-exe.json)。
- 说明：隔离库未注册/索引任何 PDF（file_index=0），因此 `matched_pages=0`；本项证明 exe 的真实写入路径、脱敏字段与落盘位置，不代表真实库命中质量。

### 3.5 源码侧真实指标路径补充（非 exe，作为对照）

- 在 `4c528ff0` 上重跑既有真实指标脚本（Web TestClient 真实本地检索路由 + Win 默认回调，临时 DB）：`real_records=3`（web 1 / win 2）、合成时延触发 true、合成规模触发 true、隐私检查 PASS、`git_head=4c528ff0`。见 [source-telemetry/run-meta.json](source-telemetry/run-meta.json)、[privacy-check.json](source-telemetry/privacy-check.json)、[real-metrics.jsonl](source-telemetry/metrics/real-metrics.jsonl)、[cli-real-report.md](source-telemetry/cli/cli-real-report.md)。

### 3.6 DB 兼容矩阵（样本在隔离临时目录重建）

全部 10 个用例 **PASS**（exit 0、无 crash_log）。机器可读结果：[db-matrix.json](exe/db-matrix.json)；各用例元数据见 [exe/db-cases/](exe/db-cases/)。

| 用例 | 创建者 → 打开者 | 结果 |
|---|---|---|
| src-create / exe-create / exe-reopen | 源码/新 exe 自建/重开 | PASS |
| (a) exe-open-srccreated | 源码 `4c528ff0` → 新 exe | PASS |
| (b) src-open-execreated | 新 exe → 源码 `4c528ff0` | PASS |
| (e) src-open-newrun | 新 exe 自建最终 run DB → 源码 | PASS |
| (c) exe-open-oldsource / src-open-oldsource | 旧源码 `bfc97e18`（2026-12-29）DB → 新 exe/源码 | PASS |
| (d) exe-open-oldfrozen / src-open-oldfrozen | 旧冻结 exe `bc9d8a42`（本地 3.14.2 重建）DB → 新 exe/源码 | PASS；各 100 条自愈 WARNING |

- 旧冻结 exe `bc9d8a42` 的 DB 存储旧口径 checksum：v2 `57091127…`、v101 `c40260db…`；新 exe/源码打开后自愈为清单归一值 v2 `427910d1…`、v101 `c44e1f6b…`，`integrity_check=ok`。自愈摘录：[exe-open-oldfrozen-selfheal.log](exe/db-cases/exe-open-oldfrozen-selfheal.log)、[src-open-oldfrozen-selfheal.log](exe/db-cases/src-open-oldfrozen-selfheal.log)。
- 说明：旧 C:\Temp 样本已被阶段三清理；本次旧源码/旧冻结样本由对应旧提交重新生成（旧冻结 exe 为本地 Python 3.14.2 重建），旧冻结样本为**空库**，因此本次验证 checksum 自愈与 schema 完整性，不重复验证历史行保留（历史行保留见 2026-12-29 P1-01 证据）。

## 4. 便携版指标落盘路径确认

- 实现：`pilotstd/archive_pdf/b_search_metrics.py`（`metrics_path`，显式参数 > `PILOTSTD_LOCAL_PDF_SEARCH_METRICS_FILE` > 宿主 `<data_dir>/metrics`）+ `pilotstd/platform/portable_paths.py`（便携 `source=portable` 的 `data_dir` = exe 同级 `data`；回退 `%APPDATA%\PilotStd` / `%TEMP%\PilotStd`）。
- **默认落盘**：`<data_dir>/metrics/local_pdf_search_metrics.jsonl`。
  - 便携态（exe 同级可写）：**`PilotStd.exe` 同级的 `data\metrics\local_pdf_search_metrics.jsonl`**（本次实测即 `metrics-run\data\metrics\local_pdf_search_metrics.jsonl`）。
  - 回退态：`%APPDATA%\PilotStd\metrics\local_pdf_search_metrics.jsonl` 或 `%TEMP%\PilotStd\metrics\local_pdf_search_metrics.jsonl`。
- **用户可见说明**：`docs/ops/2026-12-04-win-portable-config-runbook.md`「四、本地检索运行期指标文件（0.284.0 起）」已写入位置、数据目录诊断、环境变量/`--metrics-file` 覆盖与只读 CLI 用法（提交 `3c78e360`）。
- 只读 CLI：`PilotStd.exe --cli archive-pdf-search-metrics --format text|json`；不创建/不修改 DB 与指标文件。

## 5. 生产/真实库全量回填（按用户决定延后）

- **决定**：用户 2026-12-31/2027-01-01 明确「**回填待 v0.284.0 部署后再做**」；本发布准备 PR **不执行、不宣称已执行**生产/真实库全量回填。该决定已登记于 `docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`「发布准备规划原则」节（提交 `3c78e360`）。
- 窗口开启时只读探测（2026-12-31 21:46 +08:00）：生产 `http://192.168.1.18:9028/api/health` → `status=ok`、`version=7ed26b18…`（v0.283.0 合并提交）、`schema_version=100`；生产尚未包含 archive-pdf（schema 101）。
- 本机无生产执行通道：`docker` CLI 不存在；`\\192.168.1.18` 共享不可达；生产部署与生产库写入历来需你的窗口/授权。
- **后续执行口径（部署 v0.284.0 后，仍需生产窗口授权）**：备份 DB → `archive-pdf-backfill --dry-run --report` 核对候选/排除与规模 → 空闲窗口运行（默认 `--batch-size 10 --min-interval-seconds 0.5`，state/report 落盘，可 `--limit` 分批续跑）→ 失败页/失败原因/`integrity_check`/源 PDF 与身份 SHA 核对 → 同参数复跑核对（候选 0/already_indexed）→ 记录归档。回滚按运行前 DB 备份恢复。
- 边界：本次仅临时 30 样本库验证（历史证据 30/30）与本目录的隔离源/ exe 复验；**真实生产/真实用户库未执行**。

## 6. 边界与限制

- 本地 exe 构建环境：Windows + Python **3.14.2** / PyInstaller **6.22.2**；CI `exe` job 使用 Python **3.12** / windows-latest。本地 exe 仅用于重建复验，**发布资产以合并后 CI `exe` job 产出为准**。
- 旧冻结 DB 自愈依赖同 Python 字节码口径；本次为本地 3.14.2 重建的旧 exe，CI 3.12 旧冻结 DB 在 3.14.2 上的自愈仍未验证（历史已记录）。
- GUI 指标验证的本地检索为 0 行索引（`matched_pages=0`），只验证写入路径/位置/脱敏字段。
- 发布/部署/生产库仍按流程：本 PR 合并后由 main 的 `version` job 校验并打 tag，`docker`/`exe` 构建后才产生 Release；发布前不得把本证据当作「已发布」。
