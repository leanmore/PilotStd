# 本地 PDF 检索运行期埋点与 FTS 阈值判定 · 证据（2026-12-30）

- 代码提交：`feat/archive-pdf-model` @ `c193b9ad`（`feat(archive-pdf): add local search telemetry and FTS threshold CLI`）；本目录为随后归档的证据/文档提交。
- 范围：实现用户 2026-12-30 要求的运行期埋点（查询词长/单字短词标记、时间戳、耗时、命中页/结果规模、Win/Web 来源；**不记录查询词原文**）与只读阈值判定 CLI；记录/阈值口径见 `docs/plans/2026-12-30-archive-pdf-legacy-items-analysis.md` §3、`docs/plans/2026-12-30-archive-pdf-followup-research.md` §B.5。
- 结论：**真实 Web/Win 路径各产生脱敏记录；CLI 真实读取并汇总，真实样本未触发阈值；合成单字时延/合成规模两种阈值场景均按预期触发；隐私检查 PASS；未 push/合并/部署/写生产库**。

## 1. 运行方式（真实路径 + 明确标注的合成数据）

脚本：[scripts/telemetry_evidence.py.txt](scripts/telemetry_evidence.py.txt)。在仓库根目录运行：

```powershell
& 'D:\PilotStd\.venv\Scripts\python.exe' -X utf8 `
  'docs\audits\evidence\2026-12-30-fts-telemetry\scripts\telemetry_evidence.py.txt' `
  'docs\audits\evidence\2026-12-30-fts-telemetry'
```

| 部分 | 路径 / 数据 | 是否真实 |
|---|---|---|
| Web 记录 | FastAPI TestClient 调真实 `GET /api/query/aggregate`；外部聚合为离线替身；本地检索/真实临时 DB/真实 B 索引不 mock；查询 `Article 1` | 真实路由 + 真实本地检索（外部替身） |
| Win 记录 | 真实 `LocalPdfHitsPanel._build_search_fn` 默认回调（不创建窗口）；真实临时 DB；单字 `1`（命中）与单字 `龘`（无命中，用于证明原文不落盘） | 真实默认回调（窗口/线程路径由 pytest-qt 覆盖） |
| 指标落盘 | 临时环境变量 `PILOTSTD_LOCAL_PDF_SEARCH_METRICS_FILE` 指向临时文件；归档副本见 `metrics/real-metrics.jsonl` | 真实写入 |
| CLI | 真实子进程 `python -m pilotstd.cli.commands archive-pdf-search-metrics --metrics-file ... --db ... --format ...` | 真实 CLI；DB 只读 |
| 合成单字时延 | 40 条合成指标记录（当前/上一 7 天窗口各 20 条；各 18×100ms + 2×1200ms；无查询原文） | **合成**（仅验证阈值判定） |
| 合成规模 | 同一临时库追加 25,000 条文本索引行（总 25,001 行；不改真实 PDF/生产） | **合成**（仅验证规模触发与只读） |

临时根位于系统临时目录、不写入证据；未读取/写入真实用户库、真实配置或生产。Web 部分不是真实 uvicorn+Chromium 启动（真实浏览器证据见既有 `win-final/`、`web-e2e/` 与本轮 API 测试）；Win 窗口/worker 路径由 `tests/gui/test_aggregate_local_pdf.py` 新增用例覆盖。

## 2. 结果

> 2026-12-30 合并后补记：CLI 报告原生成在 `reports/` 目录（被仓库 `.gitignore` 的 `reports/` 规则忽略），首发合并时遗漏；现已迁至 `cli/` 并纳入跟踪，生成脚本同步改为 `cli/`。真实日志/摘要与 JSON 报告均在 `cli/`、`metrics/`；不新增历史 `.txt` 证据。

| 产物 | 内容 | 结果 |
|---|---|---|
| [metrics/real-metrics.jsonl](metrics/real-metrics.jsonl) | 3 条真实记录：1 条 web、2 条 win；含 `query_chars`/`term_count`/`term_lengths`/`is_single_char`/`is_short_word`/`duration_ms`/`matched_pages`/`returned_hits`/`limit`/`outcome`/`ts`/`source` | 单字 `1` 命中 1 页；无命中单字 `0` 页；Web `Article 1` 命中 1 页；无原文/片段/路径 |
| [cli/cli-real-report.json](cli/cli-real-report.json)、[.txt](cli/cli-real-report.md) | 真实记录汇总：当前窗口 3（win=2、web=1）；单字 2 条；单字时延 p95 5.826ms；单字命中页 p95 1 页；规模 1 行/123 字符 | `triggered=false`；`notes=insufficient_single_char_samples_for_p95,insufficient_frequency_sample_or_hit_data`；未虚构触发 |
| [cli/cli-synthetic-threshold-report.json](cli/cli-synthetic-threshold-report.json) | 合成：40 条单字记录；当前/上一窗口 p95 均 1,200ms（样本各 20；无 >1,500ms 单条） | `triggered=true`；`reasons=[single_char_p95_gt_1000ms_two_consecutive_windows]`；建议 `start_fts_evaluation`（非自动切换） |
| [cli/cli-synthetic-scale-report.json](cli/cli-synthetic-scale-report.json) | 合成：25,001 行；指标文件不存在 | `triggered=true`；`reasons=[scale_text_rows_at_least_25000]`；指标文件保持不存在、未创建；DB SHA-256 前后一致（`run-meta.json`） |
| [run-meta.json](run-meta.json) | Git/环境/真实与合成部分/DB 哈希/限制 | 代码提交绑定 `c193b9ad`；`db_unchanged=true` |
| [privacy-check.json](privacy-check.json) | 指标/CLI 输出不含 `Article`、`sample_policy.pdf`、`龘`、临时根路径；记录键为 13 个特征/计数键 | `PASS` |
| [privacy-scan.json](privacy-scan.json) | 本轮新增两份证据目录 + 变更文档的组合扫描（29 个文本文件）：真实账号/凭据/OCR 0 命中；查询原文探针 0 命中；路径/actor 命中均为签核检查项/脚本自检字面量 | `PASS` |

真实记录的关键字段（节选，完整见 JSONL）：

```json
{"schema":1,"ts":"2026-12-30T21:04:36+08:00","source":"web","query_chars":9,"term_count":2,"term_lengths":[7,1],"is_single_char":false,"is_short_word":true,"duration_ms":5.399,"matched_pages":1,"returned_hits":1,"limit":20,"outcome":"ok"}
{"schema":1,"ts":"2026-12-30T21:04:36+08:00","source":"win","query_chars":1,"term_count":1,"term_lengths":[1],"is_single_char":true,"is_short_word":true,"duration_ms":5.826,"matched_pages":1,"returned_hits":1,"limit":20,"outcome":"ok"}
```

## 3. 测试与门禁

- 新增测试：核心 24 项（`test_archive_pdf_b_search_metrics.py` 8 项、`test_archive_pdf_b_search_thresholds.py` 10 项、`test_archive_pdf_search_metrics_cli.py` 6 项）+ 既有 `tests/test_query_aggregate_local.py`（Web 来源）与 `tests/gui/test_aggregate_local_pdf.py`（Win 来源）各 1 项集成用例；`tests/conftest.py` 统一隔离指标文件。
- 定向套件：`tests/unit/archive_pdf tests/cli tests/test_query_aggregate_local.py tests/gui/test_aggregate_local_pdf*.py`，日志 [tests/targeted-pytest.log.txt](tests/targeted-pytest.log.txt)（**310 passed**；最终提交代码复跑）。
- 新增核心测试覆盖：查询特征/来源/命中页 vs 返回规模、无原文与无路径、超时/取消/错误 outcome、写盘失败不阻断检索、坏行容错、线程并发写入、环境/显式/默认路径优先级、窗口边界与来源分项、nearest-rank p95、连续两窗口与单窗口、1,000/1,500ms 与样本门槛、频率占比/日均/命中页门槛、规模 OR 边界、CLI JSON/文本/缺失 DB/缺表/坏行/编码错误/非法窗口、只读 DB 不变。
- 门禁：`bash scripts/check_all.sh --fast --guards --ci` 在代码/文档完成后复跑 **exit 0**（文档漂移 0、G-056 死链 0，见 [gates-summary.json](gates-summary.json)）；代码提交前门禁已通过（含 G-010/G-012/G-047/G-050）。
- 既有 `npm run test:native` 失败与本轮无关；本轮未改 `web/`。

## 4. 限制与未做

- 真实样本仅 3 条，不能代表真实使用分布；运行期数据需待实际部署/使用后积累。7 天窗口阈值在真实数据不足 20 个单字样本时明确不判定，不用小样本触发。
- 单字时延 p95 口径包含 ok/timeout/cancelled/error 的实际耗时；命中页/结果规模只统计 ok；频率占比/日均包含全部 outcome。阈值操作化定义（命中页 p95≥1,000 页且样本≥20；占比需总检索≥20）属本轮新增口径，见遗留项分析 §3；后续可按真实数据评审调整，但不静默更改。
- 指标为同步 best-effort 追加 + flush/fsync，**不进入 `duration_ms`**，但位于检索返回前的请求路径上；极端慢盘可能增加请求尾延迟；写失败只告警、不影响检索。无自动轮转/清理（append-only）；以 7 天窗口分析为主，旧记录保留供历史复核。
- 写入以**进程内线程锁**串行化；同目录多进程/多实例同时写同一文件未做并发压测（默认 Win/Web 各自独立数据目录；Web 若多 worker 共用 data_dir，依赖 OS 追加原子性与逐行小写入，后续如多 worker 部署应先验证/改用单写者）。
- 指标文件默认 `data_dir/metrics/local_pdf_search_metrics.jsonl`，与 `win_query_history`（DB 表）及 `b_search` 日志分离；无 schema 迁移、无 API 响应字段、无配置键变更。便携 exe 的 `data_dir` 由既有 `host_paths` 决定。
- **打包 exe 尚未包含本轮埋点/新 CLI**；既有 `04308ba1` 打包 exe 是 2026-12-30 补测时的产物。合并/发布前若需 exe 含此功能，需从最终提交重新打包并复验（`collect_submodules` 会自动收集新模块）。
- 本轮未重做真实 uvicorn/Chromium 或 CUA；Web/Win 真实路径由真实路由/默认回调 + 既有真实浏览器/CUA 证据 + 自动化测试组合覆盖。

## 5. 相关记录

- 用户 2026-12-30 第二轮要求：决策记录 v1.3（D-06）、清单 v1.3 §八、收口报告 v1.3 §10。
- 阈值口径与两个遗留项：`docs/plans/2026-12-30-archive-pdf-legacy-items-analysis.md`、`docs/plans/2026-12-30-archive-pdf-followup-research.md` §B.5。
- 既有真实浏览器/CUA 证据：`docs/audits/evidence/2026-12-29-win-local-hits-closure/`、`docs/audits/evidence/2026-12-30-screen-reader/`。
