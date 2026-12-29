# P2-06 历史文件全量回填 · 实施与 30 样本真实验证报告

- 日期：2026-12-29
- 分支/基线：`feat/archive-pdf-model`，HEAD `bfc97e18`；本任务改动**未提交**（不 commit/push）
- 性质：开发机隔离临时实例 + 真实 CLI + 真实 RapidOCR；**不是生产库/真实用户库全量回填**；未改 schema/迁移/契约/UI/i18n/`b_search.py`/`aggregate_search.py`；未写真实库/生产；未写 M1/M3 原临时库
- 结论：**P2-06 实施完成**——历史归档 PDF 只读文本索引回填服务 + CLI + 单测/门禁通过；冻结 30 样本新建临时历史库全量回填 **30/30 候选覆盖**（见第 4 节）；真实源 PDF 与库内副本 SHA 前后不变、`integrity_check=ok`、与 M3 基线计数一致

## 0. 已查阅（依据与口径）

- `AGENTS.md`（L0 红线、L1 流程与 6 闸门、L2 场景表、L3 参考）
- `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-residual-checklist.md`（总览、P2-06、跟踪/合并门禁规则）
- `docs/audits/evidence/2026-12-28-win-aggregate-local-hits/win-agg-report.md`（§4 限制与残余；覆盖提示/历史文件未索引现状）
- `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m3/m3-corpus-manifest.json`、`m3-fts-report.md`、`scripts/m3-build-corpus.py.txt`（30 样本基线计数、历史库构建与 seed 口径）
- `docs/architecture.md`（归档 PDF 五表与 B 通道实现切片章节，L616–L640）
- `docs/governance/gates.md`（G-010/G-012/G-047/G-050/G-064 等门禁口径）
- `pilotstd/archive_pdf/b_channel.py`（`index_pdf` 主流程与只读/幂等/终态语义）、`b_repository.py`、`b_settings.py`、`b_config.py`、`b_retry.py`、`b_extract.py`、`ids.py`、`b_search.py`（只读参考检索口径）
- `pilotstd/core/db/_migrate_archive_pdf.py`（五表 schema v101）、`_migrate_v2_v15.py`（`file_index`）、`_migrate_v85_archive_pipeline_v2.py`（`file_status`）
- `pilotstd/cli/commands/__init__.py`、`compliance.py`、`legal.py`、`_shared.py`（CLI 注册、退出码与 i18n-allow 约定）

## 1. 候选定义（唯一口径）

服务模块 `pilotstd/archive_pdf/b_backfill.py` 的 `select_candidates()` 是候选定义的唯一实现，CLI 与测试复用；候选按 `file_index.id` 升序稳定排序。

| 条件 | 说明 | 不满足时归类 |
|---|---|---|
| `file_index.file_status` 为 active（大小写不敏感，兼容历史 `active`/`ACTIVE`） | 只处理库内有效文件 | `inactive` |
| 扩展名 `.pdf`（大小写不敏感） | 只处理 PDF | `not_pdf` |
| 解析后路径位于 `--library-root` 内且为已存在普通文件 | “库内已存在”；防越界/缺件 | `outside_root` / `missing_file` |
| 当前身份尚无可用文本索引 | 当前身份 = 文件实际内容全量 SHA-256；“可用文本索引”= `archive_pdf_text_index` 中同路径血缘、`current_sha256` 等于当前身份且 `text` 非空的行（任意 `index_version`，与本地检索口径一致） | `already_indexed` |

补充排除（不自动修数据、不重复 OCR）：

- 同路径 `archive_pdf_lineage.current_sha256` 与实际内容不一致 → `identity_conflict`（B 通道会拒绝把新内容挂旧血缘，回填不越权改血缘）；
- 同路径血缘 `file_status != ACTIVE` → `lineage_inactive`（本地检索只命中 ACTIVE 血缘，需既有对账恢复）；
- 当前配置（`lineage_id + pipeline_version + config_snapshot_hash` 的 `job_key`）已有 `SKIPPED` / 最终 `FAILED`（`PERMANENT` 或次数耗尽）/ `PROCESSING` 作业 → `terminal_skipped` / `terminal_failed` / `in_progress`。

不变量与口径：

- 候选数 + 各排除数 = `file_index` 总行数；`active_pdf_rows` = 总行数 − `inactive` − `not_pdf`。
- 回填只调用既有 `b_channel.index_pdf(db, file_path, config, ocr=..., batch_id=..., clock=...)`，沿用 B 通道的只读/事务/幂等/重试/终态语义；**不新增表/迁移/配置键/契约字段**，不改 PDF。
- `file_path` 按 `file_index` 原始路径串传给 B 通道，保证新建 `archive_pdf_lineage.current_path` 与 `file_index.file_path` 一致（本地检索按两列 JOIN）。
- “已索引”以数据库当前状态为准：同路径血缘 + 当前身份存在任一 `index_version` 的可用文本行即跳过；因此有文本行的 `PARTIAL` 文档不重复 OCR，失败页保留 B 既有页级失败语义（回填不做失败页重试/改判）。
- `--limit` 只限制本次处理数，`known_candidate_ids` 保留全量候选；`candidate_coverage` = 已尝试/已知候选，`indexed_coverage` = 有文本索引/已知候选。
- 默认状态文件 `<db>.backfill-state.json`；`--dry-run` 不写 state、不建库、不迁移、不调用 `index_pdf`。

## 2. 实现与使用

### 2.1 变更文件

| 文件 | 变化 |
|---|---|
| `pilotstd/archive_pdf/b_backfill.py` | 新增（398 有效代码行）：`run_backfill()`、`select_candidates()`、`ReadOnlyDatabase`（dry-run 只读连接）、`BackfillError`、原子 state、脱敏报告、限速与批次 |
| `pilotstd/cli/commands/archive_pdf.py` | 新增（161 有效代码行）：`archive-pdf-backfill` 子命令（参数/退出码/文本+JSON 输出/`--report`/SIGINT 优雅停止） |
| `pilotstd/cli/commands/__init__.py` | 修改（207 有效代码行）：注册子命令、导出 `cmd_archive_pdf_backfill`、参数解析错误对回填命令返回 1（2 保留给“中断可续跑”） |
| `tests/unit/archive_pdf/test_archive_pdf_b_backfill.py` | 新增 10 例：候选口径/dry-run、成功/PARTIAL/SKIPPED、幂等、跨版本索引、身份冲突/血缘非 ACTIVE/终态/进行中、中断续跑、限速与批次、异常计数与重试、`--limit`、状态/参数校验 |
| `tests/cli/test_archive_pdf_backfill_cli.py` | 新增 7 例：注册/默认值、参数错返回 1、dry-run 只读 JSON、真实运行+报告/state+幂等、text 输出无路径、库缺失退出 1、退出码映射 |
| `docs/audits/evidence/2026-12-29-win-local-hits-closure/p2-06-backfill/` | 本报告、结果 JSON、报告 JSON、dry-run 报告、脱敏日志摘录、脚本副本、构建清单（脱敏） |

未改：`b_search.py`、`pilotstd/ui/**`、`pilotstd/i18n/**`、`aggregate_search.py`、schema/迁移、契约、M1/M3 临时库、真实 DB/配置/生产、其他证据目录。

### 2.2 使用方式

```powershell
# 先预览（只读：不建库、不迁移、不索引、不写 state）
python -m pilotstd.cli.commands archive-pdf-backfill --dry-run
# 预览并写脱敏 JSON 报告
python -m pilotstd.cli.commands archive-pdf-backfill --dry-run --report C:\Temp\backfill-dry.json
# 全量回填（默认 batch_size=10、相邻文件间隔 0.5s、单进程串行；默认库=应用数据目录 pilotstd.db）
python -m pilotstd.cli.commands archive-pdf-backfill --report C:\Temp\backfill-report.json
# 中断后重新执行同一命令即自动续跑；需要重新开始时加 --fresh
```

`python main.py --cli archive-pdf-backfill ...` 为等价 CLI 入口（桌面入口会先注入便携宿主路径；生产执行前请备份并申请窗口）。

| 参数 | 默认 | 说明 |
|---|---|---|
| `--db PATH` | 应用 `data` 目录下 `pilotstd.db` | 目标 SQLite 库；须已存在（非 dry-run 不创建空库） |
| `--library-root PATH` | `storage.root_dir` / `STANDARD_ROOT` / 工厂默认 | 库根；只处理其内文件（默认口径与 `paths.get_library_root` 一致，但不创建目录） |
| `--dry-run` | 关 | 只读预览候选；不索引、不写 state；显式 `--report` 仍写报告 |
| `--batch-size N` | 10 | 每批文件数；batch_id=`archive-pdf-backfill-<run_id>-bNNN` |
| `--limit N` | 不限 | 本次最多处理候选数；未处理候选仍计入覆盖率分母 |
| `--min-interval-seconds S` | 0.5 | 相邻文件最小间隔（单进程串行限速；0 关闭） |
| `--state-file PATH` | `<db>.backfill-state.json` | 断点/续跑状态文件（按库/库根/配置哈希校验，不匹配显式失败） |
| `--fresh` | 关 | 忽略已有状态文件，开始新 run_id |
| `--report PATH` | 不写 | 写脱敏 JSON 报告 |
| `--format text\|json` | text | stdout 输出格式；text 不含绝对路径/正文 |

退出码：`0` = 本次运行完成（允许 `PARTIAL`/`SKIPPED`/页级失败；dry-run 完成）；`1` = 参数/配置/IO 错误或本次存在 job 级 `FAILED` 项；`2` = 被 Ctrl-C 优雅中断（state 已保存，可续跑；优先于 1）；回填命令的参数解析错误返回 `1`，避免与中断码 `2` 混淆。

运行语义：

- **单进程/限速**：单个串行循环，不创建线程池/子进程/并发任务；`--min-interval-seconds` 在相邻文件开始前等待（默认 0.5s，Ctrl-C 时按 0.1s 片响应）。
- **批次/断点**：批次号在批次开始前先占号并落盘，续跑用新批次号，已处理文件不混入新批；每项完成即原子写 state（同目录 `.tmp` 再 `os.replace`）。
- **中断**：SIGINT 置停止事件，当前文件在 B 事务内完成后停止（不打断事务）；再次执行同命令自动续跑。崩溃/强制杀进程发生在单文件处理中时，可能留下 `PROCESSING` 作业，需走既有 B 通道恢复/对账（见 §5）。
- **失败/跳过计数**：`selection.excluded` 给出 10 类排除计数；`run`/`overall` 给出 `completed/partial/skipped/failed/in_progress`、页级与文本计数、`failed_pages`（仅页码/页型/判定/错误码）；单文件异常（B 通道抛错）记 `FAILED` + `failure_code`（`read_error` / `lineage_conflict` / `backfill_index_error`）+ `error_type`，批次继续，下次运行重试。
- **报告脱敏**：只含计数、状态、错误码、页码、文件名；递归检查禁止键 `text/snippet/content/ocr_text/raw_text/body/pdf_bytes`；不含 OCR 正文、片段、PDF 字节、凭据、桌面账号；条目不含路径（仅报告顶层 `db_path`/`library_root`/`state_file`）。
- **回滚**：本工具不删除/不改写既有索引；生产回滚以运行前数据库备份/副本恢复为准；批次前缀可定位本次 run 写入的 job/attempt。未提供自动删除命令，避免误删既有索引。
- **授权窗口**：本轮仅临时库验证；真实库全量回填需另行授权窗口、备份、耗时与容量评估（未执行）。

## 3. 自动化测试与门禁

> 测试均在项目 venv `D:\PilotStd\.venv\Scripts\python.exe` 下运行（系统 Python 缺 `pypdfium2`）；以下为完成本报告时的最终结果。

- 新增测试 **17 例全部通过**：`pytest tests/unit/archive_pdf/test_archive_pdf_b_backfill.py tests/cli/test_archive_pdf_backfill_cli.py -q` → **17 passed**（10 服务 + 7 CLI）。
- 回归：`pytest tests/unit/archive_pdf tests/cli -q` → **229 passed**（含既有 archive_pdf 与 CLI 全部用例；2 条既有 pytest 插件配置警告，不影响结果）。
- 覆盖点：dry-run 只读（`ReadOnlyDatabase` 不写 state/作业/索引）、候选口径（`active`/`ACTIVE`、`.PDF`、库外、缺失、非 PDF、已索引、身份冲突、血缘非 ACTIVE、终态跳过/失败、进行中）、成功/PARTIAL/SKIPPED、报告脱敏与失败页、幂等（第二轮 0 候选/0 新增；新增文件下轮补入）、跨 `index_version` 可用索引、`--limit` 覆盖分母、单文件异常计入失败并续跑重试、批次号/限速 sleep、中断续跑（首轮 1/3 中断 → 续跑 3/3）、状态/参数错误（异库/异配置/损坏/缺库根/缺库）。
- 静态门禁（本任务新文件）：
  - **G-010**：本任务三个文件均通过；`b_backfill.py` **398**、`cli/commands/archive_pdf.py` **161**、`cli/commands/__init__.py` **207** 有效代码行（均 <400 警告档，远低于 500 阻断档）。全仓 G-010 在收尾时因并行任务正在改的 `pilotstd/ui/pages/aggregate_local_pdf.py`（454 行，新进入警告档）而 FAIL，非本任务文件；本任务未改该文件/基线。
  - **G-012**：注释检查 PASS（0 违规、0 语言警告）；SQL 表结构检查全仓 PASS（0 不一致 / 102 条 SQL）；新增 SQL 由上述 17 例真实 DB 测试覆盖（dry-run 只读、运行、排除、失败页、计数）。
  - **G-047**：PASS（新增硬编码中文 0）；**G-050**：PASS（无新增静默吞错）；**G-015**：PASS（相对导入全部有效）。
  - **ruff**：All checks passed（5 个改动/新增文件）；`tests/test_no_bom.py`：2 passed。
  - **mypy**：新文件 0 错误；仅既有依赖缺 stub 的 5 处报错（`pypdfium2`、`rapidocr_onnxruntime`、`win32crypt`，所在文件均为既有模块，非本任务改动）。
  - **G-064**（全仓）：本任务新文件 **0 候选/0 失败**；全仓 42 处失败均在既有文件（`b_retry.py`、`b_search.py`、`b_worker.py`、`aggregate_local_pdf.py` 等），不属于 task-1 范围，未改基线。
  - `scripts/check_docs_drift.py`：全仓 4 处 `count_drift`（并行任务新增 API 路由使 onboarding 的 router/API 计数 51/173 vs 52/174），不涉及 P2-06 文档；未修改（不在范围）。
  - 未跑/不适用：G-013（本任务未 commit/stage，无暂存 diff）。

## 4. 30 样本真实全量验证

### 4.1 环境与构建

- 临时根：`C:\Temp\pilotstd-p2-06-backfill-20261229`（全新创建；未触碰 M1/M3 原临时根、真实库/配置/生产）。
- 脚本：`scripts/run-backfill-30.py.txt`（临时副本 `tools/run_backfill_30.py`）；CLI 经 `scripts/cli_runner.py.txt` 调用（先 `configure_static` 把 config/data/logs/backups/models 指向临时根，再调用真实 `pilotstd.cli.commands.main()`）。**真实 CLI 入口 + 真实 RapidOCR + 默认配置**：`config_from_settings` 从临时配置读取工厂默认值，快照哈希 `dfeda4fb8c2fe7dca7b6112fdcae67e71f3382c5970bd64933e2c3ec49c19bbf`，`index_version=b-text-v1:dfeda4fb8c2fe7dc`。
- 历史库：冻结 `samples/S01..S30.pdf` 先与 `sample-manifest.json` 的 SHA-256 逐一核对，再复制到临时 `library`；全新 `Database`（`data/pilotstd.db`）写 `file_index` 30 行（`file_status=active`；按文件名解析元数据，16 个解析成功 / 14 个退回空元数据，与 M3 seed 口径一致）；`archive_pdf_*` 五表初始全 0（**未复制 M3 任何 archive_pdf 行**）。
- dry-run（CLI）：`file_index_rows=30, active_pdf_rows=30, candidates=30, selected=30`，10 类排除计数全 0；`archive_pdf_*` 五表 0 行；state 未创建；`dry-run-report.json`。
- 全量运行参数：`--batch-size 10 --min-interval-seconds 0.5`；3 批（`batch_id` 后缀 `b000/b001/b002`，`run_id=01MB0TF08Q31B339R6HB9MJJH4`）；单进程串行；全量运行未中断。

### 4.2 精确结果

| 指标 | 结果 |
|---|---|
| 墙钟（CLI `run.elapsed_s`） | **1575.428 s（26 分 15.4 秒）**；harness 计时 1576.8 s；CLI 起始 `2026-12-29T19:55:09+08:00`，结束 `2026-12-29T20:21:25+08:00`；逐样本耗时合计 1572.65 s；最慢 S14 588.063 s |
| 候选/处理 | dry-run candidates=30；selected=30；processed=30；**candidate_coverage=30/30**；**indexed_coverage=30/30**；`--limit` 未用 |
| job 状态 | **COMPLETED 28 / PARTIAL 2 / SKIPPED 0 / FAILED 0 / in_progress 0** |
| result_type / index_state | `B` 30；`INDEXED` 28 / `PARTIALLY_INDEXED` 2 |
| 五表行数（含 file_index） | file_index 30 / lineage 30 / job 30 / attempt 30 / page_result 630 / text_index 619 |
| 文本行 / 字符 | **619 行 / 514,226 字符** |
| 页统计 | rows 630；indexed 619；HAS_TEXT 385；OCR_REQUIRED 237；EXEMPT 8；ocr_attempted 237；ocr_ok 234；ocr_failed 3 |
| 失败页 | **S25 第 5 页、S28 第 2 页、S28 第 4 页**：`page_kind=SCAN`、`decision=OCR_REQUIRED`、`ocr_status=FAILED`、`error_code=OCR_EMPTY_UNEXPECTED`、`indexed=false`（共 3 页） |
| integrity_check | **ok**；journal_mode=wal；db_bytes=2,965,504；wal_bytes=0；page_count=724；page_size=4096 |
| SHA 前后不变 | 冻结源 30/30、临时 library 副本 30/30、DB `lineage.current_sha256` 30/30 均等于 manifest SHA-256：`frozen_source_sha_unchanged=true`、`library_copy_sha_unchanged=true`、`db_lineage_identity_matches_frozen=true` |
| 候选覆盖独立核对 | dry-run candidates=30；state known=30、attempted=30、indexed=30；DB 有当前身份文本索引的血缘=30；全部 `state_items_all_have_text=true`、`all_30_covered=true`、`all_30_indexed=true` |
| 与 M3 基线比较 | **完全一致**（counts、job/result/index 状态、text、page、failed pages 全部相等）：`m3_baseline_comparison.all_match=true`，`mismatches=[]` |
| 退出码 | 0 |

### 4.3 30 样本逐条（脱敏；样本号 → file_index_id 1..30）

| 样本 | 状态 | 页数 | indexed 页 | 文本行 | 字符 | 耗时 s |
|---|---|---:|---:|---:|---:|---:|
| S01 | COMPLETED | 7 | 7 | 7 | 4,878 | 68.749 |
| S02 | COMPLETED | 8 | 8 | 8 | 4,221 | 66.583 |
| S03 | COMPLETED | 9 | 9 | 9 | 6,521 | 88.137 |
| S04 | COMPLETED | 8 | 8 | 8 | 5,848 | 82.450 |
| S05 | COMPLETED | 8 | 8 | 8 | 6,723 | 97.699 |
| S06 | COMPLETED | 8 | 8 | 8 | 11,253 | 78.418 |
| S07 | COMPLETED | 6 | 4 | 4 | 2,039 | 0.344 |
| S08 | COMPLETED | 5 | 5 | 5 | 1,738 | 0.200 |
| S09 | COMPLETED | 10 | 9 | 9 | 11,205 | 0.913 |
| S10 | COMPLETED | 9 | 9 | 9 | 4,409 | 0.275 |
| S11 | COMPLETED | 5 | 5 | 5 | 3,223 | 0.236 |
| S12 | COMPLETED | 6 | 6 | 6 | 2,173 | 25.985 |
| S13 | COMPLETED | 23 | 23 | 23 | 13,080 | 134.344 |
| S14 | COMPLETED | 90 | 90 | 90 | 88,858 | 588.063 |
| S15 | COMPLETED | 61 | 61 | 61 | 51,787 | 301.235 |
| S16 | COMPLETED | 15 | 15 | 15 | 13,299 | 12.178 |
| S17 | COMPLETED | 2 | 2 | 2 | 838 | 0.064 |
| S18 | COMPLETED | 2 | 2 | 2 | 539 | 0.072 |
| S19 | COMPLETED | 63 | 60 | 60 | 67,652 | 4.142 |
| S20 | COMPLETED | 58 | 56 | 56 | 51,703 | 1.536 |
| S21 | COMPLETED | 27 | 27 | 27 | 8,931 | 0.349 |
| S22 | COMPLETED | 21 | 21 | 21 | 4,797 | 0.225 |
| S23 | COMPLETED | 22 | 22 | 22 | 4,693 | 4.231 |
| S24 | COMPLETED | 32 | 32 | 32 | 43,866 | 1.111 |
| S25 | **PARTIAL** | 15 | 14 | 14 | 12,184 | 8.792 |
| S26 | COMPLETED | 21 | 21 | 21 | 10,443 | 0.564 |
| S27 | COMPLETED | 39 | 39 | 39 | 26,392 | 0.764 |
| S28 | **PARTIAL** | 16 | 14 | 14 | 11,440 | 3.111 |
| S29 | COMPLETED | 7 | 7 | 7 | 5,804 | 0.105 |
| S30 | COMPLETED | 27 | 27 | 27 | 33,689 | 1.776 |

> `indexed 页 < 页数` 的样本（S07/S09/S19/S20/S25/S28）含豁免页、页数/OCR 上限或 OCR 空结果失败页；失败页仅 3 页（上表 S25/S28），其余为 `EXEMPT`（空白页等）。

### 4.4 幂等复跑（真实 30 库）

- 同一 DB、同一 state 再执行一次 CLI（`--batch-size 10 --min-interval-seconds 0`，`rerun-report.json` / `rerun-cli.log`）：`selection.candidates=0`、`selected=0`、`excluded.already_indexed=30`；`run.processed=0`、`interrupted=false`、`elapsed_s=0.0`；`overall` 仍为 known=30/attempted=30/completed=28/partial=2、`candidate_coverage=30/30`、`indexed_coverage=30/30`；`run_id` 与首轮相同；退出码 0。
- 复跑前后 DB 行数完全不变（lineage 30 / job 30 / attempt 30 / page_result 630 / text_index 619）；**未新增 job/attempt/文本行，未重复 OCR**。

### 4.5 证据产物与脱敏自检

| 产物 | 内容 |
|---|---|
| `p2-06-backfill-result.json` | 脱敏结果：环境/配置哈希、dry-run 选择、墙钟/耗时、计数、页统计、失败页、30 样本逐条、SHA 核对、完整性、覆盖率、M3 基线比较、隐私自检 |
| `backfill-report.json` | 全量运行 CLI 脱敏 JSON 报告（`run`/`overall`/`items`/`db_counts`） |
| `dry-run-report.json` | 全量前 dry-run 报告（30 候选、10 类排除全 0、五表 0） |
| `rerun-report.json` | 幂等复跑报告（0 候选、30 已索引、0 新增） |
| `backfill-log-excerpt.txt` | 脱敏日志摘录（会话开始/进度/计数/失败页行；临时根替换为 `<temp-root>`；第三方库告警已剔除） |
| `build-manifest-redacted.json` | 构建清单（仅 sample_id/file_index_id/SHA/大小/页数/解析布尔；无路径） |
| `scripts/run-backfill-30.py.txt`、`scripts/cli_runner.py.txt`、`scripts/export-evidence.py.txt` | 可复现脚本副本（原始运行副本在临时根 `tools/`） |

隐私自检（由 harness/导出脚本机械执行）：`result`/`full report`/`dry report` 的禁止键命中均为 `[]`；`user_profile_path_present=false`；无 PDF 字节；无 OCR 正文/片段；日志摘录无账号路径/凭据/Token。原始临时库、完整日志、state 留在 `C:\Temp\pilotstd-p2-06-backfill-20261229`（不入库）。

## 5. 限制与未完成项

1. **验证范围**：冻结 30 样本（630 页）临时历史库，非真实生产库/真实用户库规模；生产回填需另行授权窗口、备份与资源评估。真实入口为 CLI（`configure_static` 临时宿主路径 + `main()`），**不是打包 exe / GUI 验证**。
2. **UI 提示未更新**：按 task-1 写范围约束，未改 UI/i18n（`pilotstd/ui/**`、`pilotstd/i18n/**` 归其他任务/合并门禁）；本地命中覆盖提示仍为既有静态文案“本地正文检索覆盖已处理文件；历史文件未索引”。P2-06 清单的“更新提示”若按合并门禁要求由 root 决定是否并入 P2-05/其他任务。
3. **PARTIAL 失败页不重试**：失败页由 B 通道页级失败语义决定（M3 基线同为 S25 p5、S28 p2/p4，`OCR_EMPTY_UNEXPECTED`）；本工具不改变 B 判定/重试策略；有文本行的 PARTIAL 文档视为已覆盖并跳过重跑。
4. **不自动修复数据**：`identity_conflict`（文件内容已变未对账）、`lineage_inactive`（血缘非 ACTIVE）只排除并计数，不自动改血缘/文件状态；需既有对账流程处理。
5. **崩溃恢复边界**：优雅 SIGINT 在文件边界可续跑；若在单文件 B 事务中强杀/断电，可能留下 `PROCESSING` 作业，本工具按 `in_progress` 排除，需既有 B 通道恢复/人工对账；本工具未新增跨进程锁，与既有 B worker 同时运行时依赖 job_key/状态幂等（候选会排除 `in_progress`）。
6. **回滚**：回填写入五表（血缘/作业/尝试/页结果/文本索引）；无自动删除命令，回滚按运行前备份恢复；M1/M3 原临时库未被写入。
7. **真实配置/库**：验证全部在 `C:\Temp\pilotstd-p2-06-backfill-20261229` 临时根；构建/运行前先 `configure_static` 绑定临时宿主路径（避免迁移中的 `ConfigManager()` 读写真实配置）。真实 `pilotstd.db` 未打开；真实 `data/config.json` 内容未变（构建 harness 首次未绑定临时宿主路径时曾仅更新其 mtime 并生成 `.bak`，已核对内容一致并删除 `.bak`、恢复 mtime）。
8. **未做**：真实库回填、打包 exe 真实入口、GUI/i18n 提示更新、失败页重试、自动对账、生产发布；未 commit/push。

## 6. 清单回写结论（供 root/lead）

- **P2-06 状态**：实施完成（服务 + CLI + 单测/门禁 + 30 样本真实全量验证 + 脱敏证据）；**未回写清单**（不在本任务写范围）。
- **完成标准对照**：可核对计数/状态（§4）；单测通过（§3）；失败/空/禁用降级（CLI 退出码、异常项、排除计数、dry-run 只读、无候选/已索引幂等）；历史范围/文件状态/元数据条件明确（§1）；只读回填、批处理、断点、校验、回滚与授权窗口说明（§2/§5）；证据归档（本目录）。
- **候选覆盖**：见 §4；**30/30 被尝试、30/30 有可用文本索引**；`COMPLETED 28 / PARTIAL 2 / SKIPPED 0 / FAILED 0`。
- **与 M3 基线**：计数/页/失败页一致（见 §4）；本任务未改 B 通道判定与索引语义。
- **证据路径**：`docs/audits/evidence/2026-12-29-win-local-hits-closure/p2-06-backfill/`；原始临时库/日志/state 保留在 `C:\Temp\pilotstd-p2-06-backfill-20261229`。
- **待 root 决策/回写**：清单 P2-06 状态与证据链接；覆盖提示文案更新是否由 P2-05/其他任务承接（本任务不改 UI/i18n）；合并前按全部 23 项门禁复核。
