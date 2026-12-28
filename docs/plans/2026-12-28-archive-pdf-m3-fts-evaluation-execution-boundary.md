# EXECUTION_BOUNDARY · M3 FTS 评估

- 版本：v1.1（2026-12-28 完成；v1.0 为执行前定稿）
- 状态：**已完成（评估轮；结论见 §9 与 m3-fts-report.md）**；证据目录 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m3/`
- 基线：`3a496ad2`（M2 里程碑；生产代码与 `a3fec5e3` 相同）；主线任务包 v1.2、方案 v1.24、契约 v0.6
- 目标：重建 30 样本合并临时库，对 **现有 LIKE 检索** 与 **FTS5 trigram 方案** 做对照评估，产出完整评估报告与“是否值得另立实现评估”的结论。**本事项不做生产实现。**
- 性质：开发机评估；**不改生产代码/schema/契约/配置/依赖**，不写 FTS 到契约；不写真实库/生产；不 push/合并。证据不落 OCR 正文/片段/PDF 字节（片段只记长度；查询词、标准号/页码/ID/耗时/体积可记录）。

## 1. 范围与隔离

- 临时根：`C:\Temp\pilotstd-m3-fts-20261228\`（即 `%TEMP%` 下；DB、sample 库副本、合成库、日志、脚本、进度检查点均在临时根内；**不提交**）。
  - `library/`：30 份冻结样本的只读副本（按 `sample-manifest.json` 的 `source_rel_path` 真实文件名落盘；同名冲突时加 `Sxx__` 前缀并记录）。
  - `corpus-30.db`：30 样本合并真实 B 索引库（评估语料）。
  - `synthetic-10x.db` / `synthetic-50x.db` 及各自 `synlib-10x/` / `synlib-50x/`：合成放大语料。
  - `fts-*.db`：各规模 DB 的 FTS 副本（建 FTS5 表）；原始基线库保持无 FTS 表。
  - `sentinel.db`：独立小型哨兵契约库（语义/边界，不参与指标汇总）。
  - `eval/`：脚本与原始输出（脱敏后进证据）。
- 冻结样本：`C:\Temp\archive-pdf-poc-20261227\samples\S01.pdf…S30.pdf` + 清单 `docs/audits/evidence/2026-12-27-archive-pdf-poc/sample-manifest.json`（30 份/630 页）。**只读**：复制到 `library/` 后核对副本 SHA 与清单一致；结束后复核冻结源与副本 SHA 不变。不修改样本。
- 基线代码：在 `D:\PilotStd-wt\archive-pdf-model`（HEAD 应为 `3a496ad2`）用 `D:\PilotStd\.venv\Scripts\python.exe` 运行临时评估脚本（`sys.path` 指向工作树）；不读取真实 `.env`；不启动真实 `data/`、不触碰真实库/配置。
- 允许新增：本规格、M3 证据（报告/JSON/脱敏日志/脚本归档）、plans 版本回写、证据 README、实施日志、测试基线、架构验证记录；**禁止修改** `pilotstd/`、`docker/`、`web/`、`scripts/`、依赖与 schema。
- 已知生产检索口径（对照基线）：
  - 空白拆词去重最多 8 个；全词 AND；LIKE 转义 `%`/`_`/`\`；仅当前身份（`archive_pdf_text_index.current_sha256 = archive_pdf_lineage.current_sha256`）、`file_status='ACTIVE'`、本机文件存在；`fetch_limit = min(200, max(limit*8, limit))`（默认 `limit=20` → 160）在**页去重之前**截断；SQL 按 `indexed_at DESC, id DESC`；应用层按 `(lineage_id, page_no)` 去重取最新命中行、按词频 + 标准号/名称加权打分、排序 `(-score, standard_number, page_no, lineage_id)`、取 `limit`。`snippet_chars=120`。
  - 已知特征（须显式测量而非假定）：① 160 行窗口在去重前，放大语料会截断候选；② 同 `current_sha256` 多 `index_version` 时，最新版本不命中而旧版本命中，旧行仍可能被返回；③ LIKE 仅 ASCII 大小写不敏感，非 ASCII 大小写敏感；④ FTS trigram `case_sensitive 0` 为 Unicode 大小写折叠，可能比 LIKE 宽；`remove_diacritics 0`。

## 2. 30 样本合并库重建（真实 B，不重新实现）

1. 预检：核对样本清单 SHA、30 份样本文件、FTS5/trigram 可用（`sqlite3.sqlite_version`、`ENABLE_FTS5`）、磁盘余量（>5GB）、旧 4 样本库可作 harness 自检；记录 HEAD。
2. 建 `library/`：按清单复制 30 个 PDF（原始文件名；冲突加 `Sxx__`），记录冻结源与副本 SHA；源不变。
3. 建 `corpus-30.db`：用 `Database(db_path)` 初始化 schema（v101）；为 30 份文件 seed `file_index`（`file_path` = 副本绝对路径；解析 `source_rel_path` 文件名得到 logical_code/number/year/part/std_name；不可解析则留默认空值；`status='现行'`、`file_status='active'`；`scanned_at=now`）。**说明**：这是评估用元数据 seed（来自文件名解析），不是真实扫描/归档产物；30 行均登记，供标准号/名称 join 与加权，两臂共用。
4. 逐样本（S01→S30）调用现有 `index_pdf(db, pdf, config_from_settings(None), batch_id=f"m3-<sid>")`：每个样本独立子进程（隔离内存/异常），父进程串行驱动、单样本超时 1500s、每样本写检查点 `progress.json`、可断点续跑（按 `archive_pdf_job` 中 batch_id 终态跳过）；子进程结束关闭 DB。配置快照期望 `dfeda4fb8c2fe7dca7b6112fdcae67e71f3382c5970bd64933e2c3ec49c19bbf`；不传 OCR 注入（真实 RapidOCR）。记录 per-sample 耗时/状态/页/index 字符/失败码；日志只记摘要。
5. 完成后核对并记录：30/30 有终态 job；B 状态分布、`result_type=B`、index_state、`archive_pdf_text_index` 行数/字符数、页数、OCR 尝试/成功/失败、FAILED/PARTIAL 样本；与已知 30 样本基线（28 COMPLETED + 2 PARTIAL、619 索引页、514,226 字符、3 个 SCAN OCR 失败）对照，**如实记录任何偏差**；若出现评估级异常（超时/崩溃/样本 SHA 变化/环境缺失）停止并汇报，不把偏差当正常。
6. 记录 total build 墙钟、最大单样本耗时、DB 文件大小（含 WAL 状态）；`PRAGMA integrity_check`；`ANALYZE` 可选（若执行则记录）。

## 3. 对照臂与 FTS 口径

- **LIKE-prod**：直接调用生产 `pilotstd.archive_pdf.b_search.search_local_pdf_text(db, q, limit=20, snippet_chars=120)`，端到端计时；另以同 SQL 测 SQL-only。
- **LIKE-exhaustive**（真值/无窗口）：复制同语义 SQL，仅去掉 `LIMIT fetch_limit`；其余（当前身份/ACTIVE/文件存在/排序/去重/评分/排序/limit）与生产相同。用于候选集合一致性、召回与窗口损失测量（**非生产行为**，不用于对外接口）。
- **FTS-all**：副本 DB 建 external-content FTS5 表 `archive_pdf_text_fts`：`content='archive_pdf_text_index'`、`content_rowid='id'`、`tokenize='trigram case_sensitive 0 remove_diacritics 0'`；`INSERT INTO archive_pdf_text_fts(archive_pdf_text_fts) VALUES('rebuild')`。查询 `MATCH` 取全部匹配（无 160 窗口），再以与 LIKE 相同的身份/ACTIVE/存在/去重/评分/排序/limit 后处理；用于与 LIKE-exhaustive 的集合/排序一致性。
- **FTS-prodlike**：FTS 匹配后仍套 `fetch_limit`（默认 160）+ 相同后处理；用于生产窗口下的时延与 top-k 对比。
- **FTS-bm25**（可选探索）：仅 30 样本，`ORDER BY bm25(...)` 取 top-k，与现有评分排序做重叠观察；**不做相关性/质量结论**，不据此推荐。
- **短词回退**：若去重后任一词 Unicode 长度 <3，则整条查询回退 LIKE（`FTS-all` 回退 `LIKE-exhaustive`；`FTS-prodlike` 回退 `LIKE-prod`）；记录回退查询数，不对短词做 FTS 错误结论。
- FTS 查询构造：每个词以双引号包成 phrase、词内 `"` 双写；词间 `AND`；不把 LIKE 转义反斜杠带入 FTS；保持 8 词上限/去重/空白拆分与生产一致。
- 两臂均使用同一 `file_index` 元数据、同一 `limit=20`、`snippet_chars=120`；评分/排序/去重函数由评估脚本复用生产辅助函数（`_query_terms`/`_escape_like`/`_standard_number`/`_snippet` 等）或等价实现，并以 LIKE-prod 对拍自检。

## 4. 查询集（37 条，执行前冻结）

- 分类与数量：中文长词（≥3 字）12；中文短词（1–2 字，回退）6；多词（全≥3 字）5；多词混短词（回退）3；ASCII/标准号 5；通配符/LIKE 转义 3；真正负例 3。共 **37** 条。
- 负例与通配符查询须用 `LIKE-exhaustive` 预探测确认（野生 `%`/`_` 应作为字面量；若存在真实 `%`/`_` 匹配则改选明确负例并记录）；执行前把完整查询清单、分类、回退标记、`LIKE-exhaustive` 命中数冻结进 `m3-fts-result.json`。后续不得因结果走势临时替换查询。
- 指标：
  - 集合一致性：`LIKE-exhaustive` vs `FTS-all` 的 recall/precision、对称差数量、缺失/新增页（限前 20 条列出）；按查询与汇总。
  - 生产口径：`LIKE-prod` vs `LIKE-exhaustive`、`FTS-prodlike` vs `LIKE-prod` 的集合召回/精确、Top-k retention@5/10/20、有序列表完全一致率、top-k 重叠（记录 k=20 默认）；排序相关（同集合内 Spearman 可选）。
  - 时延：每臂端到端与 SQL-only 的 p50/p95（ms），按查询与汇总；warmup 1 次后测量；30 样本 10 次重复、10x 5 次、50x 3 次（若某规模总耗时超 20 分钟，记录并对该规模采用分层代表性子集——7 类各≥1，不得只挑有利查询，并在报告标注）。
  - 建索引：`rebuild` 耗时；DB 体积（VACUUM 前/后文件字节、`page_count`×`page_size`；`ENABLE_DBSTAT_VTAB` 未启用，不能按表拆字节，口径如实记录）；FTS 表行数。
- **哨兵契约库**（独立 `sentinel.db`，人工构造 ~10 行文本，不参与指标）：引号/操作符（`AND`/`OR`/`NOT`/`NEAR`/`*`/括号）、`%`/`_`/`\` 字面量、Unicode 大小写（`café`/`CAFÉ`）与变音（`cafe` vs `café`）、3 字符边界与 2 字符回退、多词 AND、8 词上限/重复词、同 `current_sha256` 多 `index_version` 旧版本命中、缺失文件、`file_status='MISSING'`、无 `file_index` 元数据、空/空白查询；逐项记录预期/两臂实测/差异分类。

## 5. 合成放大语料（10x / 50x，明确标注合成）

- 对 30 样本 corpus 做文档级复制：每规模总副本数 N=10/50（含原始 30）；每个副本为每个原始文档新建 26 位 `lineage_id`、新 `current_path`（`synlib-<scale>/repXX/<basename>`，**硬链接** PDF；若硬链接不可用则记录并停止/改用复制并说明）、新 `file_index` 行与复制全部 `archive_pdf_text_index` 行（同 `current_sha256`/`index_version`/文本/`indexed_at`）；`archive_pdf_lineage` 其它身份字段按原值复制。独立 DB（`synthetic-10x.db`/`synthetic-50x.db`），`integrity_check` 与计数核对（docs/pages/rows 应 ≈N×基线；若基线有 619 页则 10x=6,190、50x=30,950）。
- 合成 manifest（临时 + 证据摘要）：scale、replica 数、docs/pages/text rows/file_index counts、hardlink 方式、DB 大小/哈希、耗时；**明确“合成数据仅测趋势，不代表真实库”**。
- 合成库同样跑 37 条查询与各臂（重复次数按 §4）；重点观察：LIKE-prod 160 窗口截断与召回损失、FTS-prodlike 是否同样受限、FTS-all 集合一致性、时延/建索引随规模走势。

## 6. 证据与版本

- 产物（`docs/audits/evidence/2026-12-27-archive-pdf-mainline/m3/`）：
  - `m3-fts-report.md`（完整评估报告：结论、方法、语料重建结果、FTS 口径、集合/召回/排序、时延、体积/建索引、合成趋势、哨兵差异、边界与未验证、采用建议/条件）。
  - `m3-fts-result.json`（脱敏：baseline/HEAD、corpus manifest/计数/状态（无正文）、查询集与分类、各臂每查询指标（集合仅计数/差异 ID-页码、timings 聚合与每查询 p50/p95）、FTS 建表耗时/体积、合成 manifest 摘要、哨兵结果、结论标记；**不含 text/snippet/PDF 字节**）。
  - `m3-sentinel-result.json`（哨兵逐项结果）。
  - `m3-corpus-manifest.json`（30 样本计数/状态/耗时/DB 元信息，无正文）。
  - `m3-run.log.txt`（脱敏日志：重建进度摘要、评估进度/异常；无正文/路径敏感信息仅临时库路径）。
  - `scripts/` 下评估脚本归档（`.py.txt`），可复跑；临时口令/真实路径不写入。
- 版本/文档：M3 规格 v1.0→v1.1；方案 v1.24→v1.25（§5.10 + §11/§13）；契约 v0.6 不变（不写 FTS）；主线任务包保持 v1.2（M3+M4 合并里程碑，M4 完成后升 v1.3；M3 结果先记入本规格/方案/证据）；证据 README、实施日志、测试基线、架构验证记录同步；跑 `tests/unit/archive_pdf`、`tests/test_query_aggregate_local.py`、`check_all.sh --fast --guards --ci`；确认生产代码零改动；提交 M3（不 push/合并）；同步主工作区 `docs/plans`。
- 测试：无生产代码改动；M3 为评估轮，不新增生产测试；可新增证据契约测试？**本事项不要求，且不改 tests/**（避免范围外改动）；由门禁/人工复核。

## 7. 失败/停止条件

- 30 样本重建无法完成：冻结样本 SHA 不符/样本缺失/OCR 环境不可用/连续失败/磁盘或内存不足 → 停止并汇报；出现评估级异常（超时/崩溃）如实记录；
- 重建结果与已知基线出现重大偏差且无法解释（例如大面积失败/索引行数显著不符）→ 停止核因；
- FTS5/trigram 不可用或行为与预期严重不符、需改生产代码/schema/依赖/契约才能评估 → 停止；
- 合成库生成/硬链接/计数校验失败 → 修复 harness 后重跑；若环境限制导致无法放大 → 记录并评估是否降级为 10x（不静默放弃 50x）；
- 任何触碰真实库/真实配置/生产/真实 `.env` → 立即停止；
- 证据中出现正文/片段/PDF 字节 → 立即清理并修正；不把合成数据结论说成真实库结论；不把“评估”说成“已采用/已实现”。

## 8. 自检清单（执行前）

- [x] 基线 `3a496ad2`（生产代码同 `a3fec5e3`）；只读冻结样本与 manifest 已确认；临时根隔离
- [x] 30 样本重建方式（真实 `index_pdf`、子进程、检查点/续跑、期望基线）与文件元数据 seed 口径已定
- [x] 四臂（LIKE-prod/exhaustive、FTS-all/prodlike）语义、短词回退、查询构造、评分排序复用已定
- [x] 37 条查询分类/负例预探测/冻结方式已定；哨兵项已列
- [x] 指标（集合/召回/排序/top-k/时延/建索引/体积）与合成 10x/50x 口径、硬链接与计数核对已定
- [x] 证据脱敏（无正文/片段/PDF 字节；查询词/元数据/耗时/体积可记录）与停止条件已确认
- [x] 版本回写（M3 规格 v1.1、方案 v1.25；契约不变；任务包 M4 后 v1.3）与门禁/提交口径已确认

## 9. 执行结果（2026-12-28）

- **30 样本合并库重建**：真实 B（`index_pdf`，真实 RapidOCR、默认配置）30/30 完成；**与已知基线逐项一致**：30 jobs/630 页、28 COMPLETED + 2 PARTIAL、619 索引页/514,226 字符、`HAS_TEXT=385`/`OCR_REQUIRED=237`/OCR 尝试 237/成功 234/失败 3/空白豁免 8、失败页 S25 p5 + S28 p2/p4（`OCR_EMPTY_UNEXPECTED`）、config 快照 `dfeda4fb…`；`file_index=30`（评估 seed：16 解析 + 14 无标准号）；`integrity_check=ok`；墙钟 1311.0s（21m51s），最大 S14 490.17s；源/副本 SHA 未变。证据 `m3-corpus-manifest.json`。
- **查询集冻结**：37 条（7 类；12 条短词回退；3 条负例经 LIKE-exhaustive 确认 0 命中；`100%`/`50%` 按字面量命中 4/6 页，`GB_1499` 0）；`m3-queries.json`。
- **FTS 口径**：external-content FTS5 `trigram case_sensitive 0 remove_diacritics 0`；`FTS-all` 无窗口、`FTS-prodlike` 同 160 行窗口；两臂共用现有评分/排序/limit=20；短词整条回退 LIKE。
- **一致性/排序**：FTS-all vs LIKE-exhaustive 在三规模 37/37 查询集合一致（0 缺失/0 新增）、Top-20 顺序 37/37 一致；FTS-prodlike vs LIKE-prod Top-20 37/37 一致。
- **窗口损失（主发现）**：LIKE-prod 相对 LIKE-exhaustive：30x 2/37 查询丢失 213/1,131 候选页（18.83%），Top-20 一致 35/37；10x 10/37 丢失 8,330/11,310（73.65%），Top-20 平均重叠 0.8257；50x 28/37 丢失 51,470/56,550（91.02%），Top-20 平均重叠 0.3081、一致 10/37。FTS-prodlike 窗口页数与 LIKE-prod 相同（918/2,980/5,080），FTS 不修复窗口截断。
- **时延（e2e p50/p95，ms）**：30x 全部 LIKE-prod 3.144/22.048 → FTS-prodlike 1.316/22.219（FTS 路径 2.928/6.810 → 0.833/4.750）；10x 89.388/113.424 → 10.780/111.912（FTS 路径 88.149/100.439 → 6.178/24.169）；50x 426.552/445.929 → 39.171/444.534（FTS 路径 421.997/442.491 → 26.615/70.603）。12/37 短词回退仍走 LIKE（50x 约 431–457ms，主导整体 p95）。SQL-only 见报告/JSON。
- **索引/体积**：30x rebuild 0.194s、2.95→5.22MB（1.77×）；10x 3.34s、18.18→35.30MB（1.94×）；50x 19.06s、85.88→167.63MB（1.95×，+81.75MB）；`ENABLE_DBSTAT_VTAB` 未启用，按 VACUUM 后文件字节与页数口径。
- **合成 10x/50x**：300/1,500 文档、6,190/30,950 文本行、硬链接、计数核对均 true；仅测趋势（同文档复制，不代表真实库）。
- **哨兵**：48/48 通过（13 lineage/15 行/10 file_index）；引号/操作符/通配符转义/短词回退/8 词/缺失文件/非 ACTIVE/无元数据/同页多 index_version 均符合预期；唯一语义差异为 FTS Unicode casefold 宽于 LIKE（`Café/CAFÉ/café/RÉSUMÉ` 4 例）；`remove_diacritics=0`。
- **结论**：当前 30 样本规模下**不直接采用 FTS**；当前主要瓶颈是 160 行窗口截断（FTS 不解决），短词回退仍慢，当前 LIKE 已很快；若未来规模/时延成为现实问题，**值得另立实现评估**（须与窗口/去重/排序、短词策略、索引回填/维护/体积、Unicode casefold 策略一起评估）。详见 `m3-fts-report.md` §8。
- **门禁/提交**：生产代码零改动；`tests/unit/archive_pdf` + `tests/test_query_aggregate_local.py` 与 `check_all.sh --fast --guards --ci` 见提交前结果；方案 v1.25、证据 README/实施日志/测试基线/架构验证记录同步；任务包保持 v1.2（M4 后升 v1.3）。证据：`docs/audits/evidence/2026-12-27-archive-pdf-mainline/m3/`。
