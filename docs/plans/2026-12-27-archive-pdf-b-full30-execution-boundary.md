# EXECUTION_BOUNDARY.md — B 全量 30 样本 / 页型豁免评估执行边界规格

> 版本：**v1.2（已批准并执行，2026-12-27）**
> 版本记录：v1.0-draft 初稿 → v1.1 审改稿（2026-12-27 审核通过）→ v1.2 记录执行完成与版本升级，**执行边界未改变**。
> 代码基线：`3c4649b2`（`feat/archive-pdf-model`）
> 执行目标：**在 B 现行行为不变的前提下**，完成 30 个冻结样本的全量基线运行、候选页型豁免的离线影响评估，产出脱敏证据、结论建议与文档回写。
> 性质：**评估轮，不是功能实现轮**。不实施页型豁免、不改生产代码、不改 schema/契约语义、不写真实库/配置/生产、不 push/合并。
> 依据：执行时方案 v1.21/契约 v0.5；执行后回写方案 v1.22、契约 v0.6（数据模型语义未变）、B 任务包 v0.2；冻结 `sample-manifest.json`（SHA-256 `113e7775...`）、阈值 v2 证据 `threshold-v2-result.json`。
> 执行结果（2026-12-27）：30/30 评估完成；B 28 COMPLETED + 2 PARTIAL；索引 619 页/514,226 字符；候选 179 页（DRAWING 174、TABLE 4、OTHER 1、FORM 0）全部 OCR 成功；若豁免会移除 154,890 字符（30.12%）；**结论：不采纳页型豁免、维持现行 B**。详见 `b-full-30-samples-report.md` 与 `b-full-30-samples-result.json`。

---

## 0. 审改摘要（v1.1 相对 v1.0-draft）

1. **定位纠正**：初稿一方面禁止改生产代码，另一方面又要求 B 按页型豁免、写入 `pdf_page_index` / `exempted=True`；但现行 schema v101 没有这两处表/字段，B 也没有页型分类/豁免逻辑。本规格把本轮定为**评估轮**：B 只按现行规则运行，页型豁免只做离线候选分析，不写入 DB/索引。
2. **术语纠正**：30 样本的参考页型来自阈值 v2 的 PoC 标注（`pages_records[].page_kind`），**不是 B 的输出**；`FORM` 在 30 样本中 **0 页**；`OTHER` 是 S21–S23 低文字量培训课件 70 页，不是封面/目录/空白；`COVER` 21 页、`BLANK` 8 页按现行决策分别处理（封面不豁免、空白已豁免）。
3. **规则纠正**：删除“文本字符数 <50 且图形元素占比 >80%”及“OCR 后无法形成有效语义段落”等当前不可测/不可复现的判定。候选豁免只按：**参考页型 ∈ {DRAWING, TABLE, FORM, OTHER} 且 B 页决策为 `OCR_REQUIRED`**（即只对低文字、原本会 OCR 的页做假设豁免分析）；已有正文层的 TABLE/OTHER 页不进入候选。
4. **预检事实**（只读、空 OCR、不改文件；**不是最终结果**）：30/30 冻结副本 SHA 一致，630 页；B 初步判定 `HAS_TEXT=385 / OCR_REQUIRED=237 / EXEMPT=8`；候选 **179 页**（DRAWING 174、TABLE 4、OTHER 1、FORM 0）；其余 OCR 58 页为 COVER 6、SCAN 45、TEXT 5、MIXED 2，不属候选。
5. **超时/失败纠正**：120s 单样本超时会杀掉 23/90/61 页的 S13/S14/S15；单样本超时改 **1500s**，OOM 上限 **2GB**，总耗时 3600s **只告警**（另设 7200s 硬上限）。评估级 `EVAL_TIMEOUT/EVAL_OOM` 只写证据，不伪造 DB 的 `TIMEOUT/OOM` 状态；B 正常的 `PARTIAL/FAILED` 是评估对象，不按“连续 3 个失败”中止。
6. **运行方式纠正**：每样本独立子进程 + 独立临时 DB，直接调用现有 `index_pdf`（串行，同一时刻一个）；不启 worker、不经过队列。超时/内存由父进程隔离；队列路径已由 v1.21 端到端验证，本轮不重复验证。
7. **检查点纠正**：每 5 个样本不够，S14 可能长跑；改为**每完成 1 个样本**落盘 `b-full-30-progress-checkpoint.json`，恢复时校验样本结果与 SHA。
8. **交付/白名单纠正**：修正主工作区路径；本评估属于 **B 通道任务包**（不是检索/队列任务包）；补 evidence README、实施日志、测试基线；新增测试是**结果证据契约/基线回归测试**，不写“尚未实现的豁免规则”的假测试。

---

## 1. 范围边界

### 1.1 允许修改的模块/文件（白名单）

| 路径 | 允许操作 |
|---|---|
| `tests/unit/archive_pdf/` | 新增评估结果契约测试/必要的基线回归测试；修改范围限本评估所需 |
| `docs/audits/evidence/2026-12-27-archive-pdf-poc/`（含 `scripts/`） | 新增 `b-full-30-*` 结果/报告/检查点/脚本；更新本目录 `README.md` |
| `docs/plans/2026-12-27-archive-pdf-double-layer-top-level.md` | 回写方案版本号（v1.22）与评估结论章节（§5.7） |
| `docs/plans/2026-12-27-archive-pdf-data-model-contract-v0.1.md` | 追加 v0.5 验证注记（不改契约语义） |
| `docs/plans/2026-12-27-archive-pdf-b-channel-task-package.md` | 追加本轮执行记录（§7） |
| `docs/onboarding/27-implementation-log.md` | 追加本轮实施/验证记录 |
| `docs/testing/testing-baseline.md` | 追加测试增量与门禁结果 |
| `D:\PilotStd\docs\plans\` | 仅同步上述 plans 文件；**不覆盖主工作区其他 dirty 文件** |

> 不涉及生产模块、API、Web、`scripts/` 生产工具、数据库/迁移。执行结束用 `git diff --name-only 3c4649b2 -- pilotstd docker web scripts` 验证为空（只允许 docs/tests 变更）。

### 1.2 明确禁止项

- 不改 `pilotstd/`、`docker/`、`web/`、`scripts/` 生产代码；不改 B 的抽取/分类/OCR/索引逻辑。
- 不改 schema、不新增迁移（保持 v101）；不改契约语义；不改归档命名/`FileMover` 规则；不改 `FACTORY_DEFAULTS`/真实配置。
- 不写真实库/真实 DB/真实标准库；不访问生产环境；不 push、不合并；不改冻结样本、不归档/移动样本。
- 不把候选豁免写入 `archive_pdf_page_result`/`archive_pdf_text_index`，不删除既有索引；不实现页型分类器。
- 证据/日志/报告不落 OCR 正文、片段正文、PDF 字节或密钥；只保留元数据、计数、长度、布尔值。
- 不新增依赖/不安装包（内存监控使用现有 `psutil`）。
- 不修改本轮规格；若需改变评估定位/白名单，按 §4 停下来确认。

### 1.3 样本范围

- 30 份冻结副本：`C:\Temp\archive-pdf-poc-20261227\samples\S01.pdf` … `S30.pdf`；清单与 SHA 见 `sample-manifest.json` 及附录 A（30/630 页；副本原始文件不进入仓库）。
- 样本与 `sample-manifest.json` 逐文件 SHA-256 一致（预检已验证 30/30）；运行前后再次校验，任何不一致立即停止。
- 参考页型：`threshold-v2-result.json` 的 `pages_records`，按 `(id, page_no)` 与 30 样本/630 页一一对应（预检 630/630 匹配）；它是 PoC 的样本标签/启发式口径，**不是生产分类器**。
- 不把样本归档、搬移或改名为归档文件；每样本按原样读取，独立评估。运行顺序固定 S01 → S30。
- 样本集含 3 份图纸（S13–S15，174 页）、3 份表格（S16–S18，19 页）、3 份低文字量课件（S21–S23，70 页）；**无 FORM 页样本**，不改变冻结样本集。

### 1.4 非目标

- 不落地 DRAWING/TABLE/FORM/OTHER 的生产豁免规则，不做自动页型识别/分类器，不改阈值默认值。
- 不改 OCR/检索引擎、不做 FTS/合并排序/重试/lease；不评估生产实例/真实库；不做历史回填。
- 不把本样本集的分布外推到全库（样本含较多图纸/课件，非随机抽样）；结论只用于规则评审。

---

## 2. 行为边界

### 2.1 现行 B 行为（基线，不改）

- 运行：使用 `b_settings.config_from_settings(None)`（即 `FACTORY_DEFAULTS`）与现有 `index_pdf`；配置快照应为 `dfeda4fb8c2fe7dca7b6112fdcae67e71f3382c5970bd64933e2c3ec49c19bbf`；OCR 参数 `ocr_dpi=200`、`ocr_max_side=2400`、`ocr_max_pages=200`、`min_ocr_score=0.5`，不允许按样本调整。
- 现行页级规则（`pilotstd/archive_pdf/b_extract.py`）：
  - `HAS_TEXT`：有效字符 ≥50 或正文行并集覆盖率 ≥1%；写入索引（保留原始文本行）。
  - `OCR_REQUIRED`：非空白且低于上述阈值；首页低文字标 `COVER`，仍进入 OCR/索引；其余标 `SCAN` 或 `MIXED`。
  - `EXEMPT`：**仅空白页**（低文字页 72 DPI 非白像素比例 ≤ 阈值），`page_kind=OTHER`、`exempt_reason=blank_page`、`indexed=0`、不写文本索引。
  - **不做** DRAWING/TABLE/FORM/OTHER 页型豁免；B 当前不会输出 `page_kind ∈ {DRAWING, TABLE, FORM}`。这些页按 `SCAN`/`MIXED`/`COVER`/`OTHER` 进入 OCR 或 `HAS_TEXT`。
- 现行表/字段：`archive_pdf_page_result`（`decision` / `exempt_reason` / `indexed` / `page_kind` / `ocr_*`）与 `archive_pdf_text_index`（`text`）。**没有** `pdf_text_index`、`pdf_page_index` 或 `exempted` 列；schema v101 的 `page_kind` CHECK 仍不含 `BLANK`，空白页过渡映射为 `OTHER`。
- 基线预检（只读、空 OCR，不落库；正式结果以执行时 B 实际输出为准）：`HAS_TEXT=385`、`OCR_REQUIRED=237`、`EXEMPT=8`（共 630 页）。OCR 实际运行后只会影响 OCR 成功/失败与索引，不会改变这三类初步判定。

### 2.2 页型参考与候选豁免（仅评估，不落地）

- 参考页型允许值：`TEXT / SCAN / MIXED / COVER / DRAWING / TABLE / FORM / OTHER / BLANK`（阈值 v2 的页面标签；FORM 实际 0 页）。
- **候选豁免**（仅证据中的假设标记）：
  `reference_kind ∈ {DRAWING, TABLE, FORM, OTHER} 且 B 页 decision == "OCR_REQUIRED"`。
  - 不豁免整类页：TABLE 19 页中 15 页、OTHER 70 页中 69 页已有正文（B 判 `HAS_TEXT`/已豁免），不能把它们从索引删掉；只评估 B 原本会 OCR 的低文字候选页。
  - `COVER`（21 页，其中 B 会 OCR 6 页）按既有决策不豁免；`BLANK`（8 页）已由 B 豁免；`TEXT/SCAN/MIXED` 不在页型候选中（SCAN 是扫描正文，仍应 OCR）。
  - 预检候选：**179 页** = DRAWING 174（S13 23 / S14 90 / S15 61）+ TABLE 4（S16）+ OTHER 1（S23）+ FORM 0。若假设豁免，OCR 页会从 237 降到 58；这是预检推断，正式影响以实际 OCR 结果为准。
- **不采用**“文本字符数 <50 且图形元素占比 >80%”：B 不计算“图形元素占比”；唯一接近的 72 DPI 非白像素比例在阈值 v2 中 DRAWING 为 2.55%–30.21%、SCAN 为 0.17%–20.13%，没有 >80% 的页，也不能区分图形与扫描文字。该阈值不可执行且会误导。
- 不采用“OCR 后无法形成有效语义段落”作自动判定：当前 B 无该指标；只记录客观结果（OCR 0 行/失败、OCR 字符数、索引字符数、耗时等），语义/价值判断留给报告讨论，证据不落正文。
- **不实际跳过 OCR**：基线仍对 237 个 `OCR_REQUIRED` 页执行 OCR，才能测得“如果豁免会损失多少文本/失败多少页”；候选标记只在结果 JSON 中，DB/索引/检索保持现行 B 结果。
- 参考标签不是生产分类器：报告必须明确，即使候选分析支持豁免方向，也不能据此直接上线；自动页型识别/阈值/配置属于后续独立实现任务（需另行授权与测试）。

### 2.3 失败处理策略

| 情况 | 识别 | 记录 | 处理 |
|---|---|---|---|
| 预检失败：manifest/页数/参考标签不一致、样本副本缺失或 SHA 不符 | 运行前 | `preflight_error` | **立即停止**，不开始评估 |
| 配置快照哈希不等于预期 | 运行前/子进程 | `config_hash` | **立即停止**；不写 B 的 `FAILED` |
| 运行中源文件缺失 | 父进程/子进程 | `SKIPPED/source_unavailable`（评估级，不建 B job） | 记录、继续；报告单列；若重复出现按评估级异常处理 |
| 单样本 B 终态 `COMPLETED/PARTIAL/SKIPPED/FAILED`（含 OCR 空结果、OCR 失败、页数上限、解析失败等） | 子进程正常返回 | 实际 `status/result_type/index_state/failure_code/failure_kind/skip_reason` | **记录并继续**；样本内容失败（含连续）不触发“连续 3 个失败”中止 |
| 依赖缺失（PDFium/OCR）或未知 failure_code | 子进程返回 | `error` | **立即停止**（环境/规格外问题） |
| B 出现非预期 `page_kind`，或参考页型不在允许集合 | 运行/聚合 | `error` | **立即停止** |
| 单样本超时（>1500s） | 父进程看门狗 | `eval_status=EVAL_TIMEOUT`；不伪造 B 结果 | 杀子进程并清理；继续；**连续 3 个评估级失败**则停止 |
| 单样本内存 >2GB | `psutil` 采样 | `eval_status=EVAL_OOM` | 杀子进程并清理；继续；**连续 3 个评估级失败**则停止 |
| 子进程崩溃、结果 JSON 缺失/不一致 | 父进程 | `eval_status=EVAL_ERROR` | 继续；**连续 3 个评估级失败**则停止 |
| 血缘冲突 | 不适用（每样本独立临时 DB） | — | 若异常出现：按 `EVAL_ERROR` 处理；不改共享 DB |
| 全量总耗时 >3600s | 父进程 | `warnings` | 仅告警，继续；达到 **7200s 硬上限**仍未完成则停止并输出已有证据/未完成清单 |
| 正式证据含正文、样本 SHA 变化、越界代码改动 | 后检 | `postcheck_failed` | **不提交**；修复/重跑，按 §4 处理 |

- “连续 3 个样本失败”仅指**评估级/环境级失败**（`EVAL_TIMEOUT`、`EVAL_OOM`、`EVAL_ERROR`、运行中源缺失）；B 的样本内容失败是评估对象，记录并继续。
- 不向 DB 写 `TIMEOUT`/`OOM` 等 schema 不支持的 job 状态；评估级结果只留在证据 JSON。子进程被杀的临时 DB 不纳入正式样本结果。
- 全量为 30 个样本；允许个别样本因超时/OOM/失败未完成，报告必须列出并说明对结论的影响；不得用 29 个样本冒充 30 个。

### 2.4 并发与资源

- **串行**：同一时刻只有一个样本子进程（并发=1）；每样本独立临时目录/临时 DB；子进程内直接调用现有 `index_pdf`（不启动 worker 线程、不经过队列）。
- 原因：队列在 v1.21 已通过真实端到端验证；本轮若要捕获单样本超时/OOM 并继续，需要在进程边界隔离。杀掉一个 worker 会留下 `PROCESSING` 等状态；用独立子进程可把评估级结果只写入证据，不污染 B 状态机。
- 超时：单样本 **1500s**（预检 237 OCR 页；v1.19 实测约 6.6s/OCR 页；S14 最多 90 OCR 页；120s 会误杀候选图纸）；OOM：**2GB RSS/子进程**，`psutil` 0.5s 采样；总耗时 3600s 告警、7200s 硬上限。
- 子进程结束后关闭临时 DB、删除临时目录；父进程保留脱敏 JSON 与日志，不把临时 DB 带入仓库。
- 样本文档只读：打开/渲染/OCR 不写原文件；运行前后 SHA 与冻结清单比对。

---

## 3. 质量门禁边界

### 3.1 硬门禁（失败即停）

- `tests/unit/archive_pdf/` 全量通过（含新增结果契约/基线测试；不得删除/放宽既有用例）。
- `tests/test_query_aggregate_local.py` 全量通过。
- `bash scripts/check_all.sh --fast --guards --ci` **exit 0**；只允许既有 2 条 LANG 警告（`pilotstd/archive_pdf/state.py`、`pilotstd/monitor/root_relocation.py`），新增告警视为失败。
- 预检/后检（§3.4）全部通过；`git diff --name-only 3c4649b2 -- pilotstd docker web scripts` 为空（无生产代码改动）。
- 不做 Web 四件套（本轮无前端改动）；不改迁移，故迁移回归非本轮硬门禁。

### 3.2 性能/资源基线

| 指标 | 规格 | 超过时 |
|---|---|---|
| 单样本耗时 | **1500s** | 终止该样本，`EVAL_TIMEOUT`，继续 |
| 单样本内存 | **2GB RSS** | 终止该样本，`EVAL_OOM`，继续 |
| 全量总耗时 | 3600s 告警；7200s 硬上限 | 1h 仅告警；2h 停止并输出已完成证据/未完成清单 |
| 单样本页数 | 无上限（最高 S14=90 页） | 记录即可 |
| 并发 | 1（逐样本串行） | 不允许并行 |

- 预检估算：237 OCR 页；按 v1.19 实测约 6.6s/OCR 页，预计全量约 25–40 分钟；以实测为准。若发生个别超时/OOM，报告“已完成/未完成/影响”，不视为门禁通过。

### 3.3 证据产出要求

每样本必须落一行（数组元素）；JSON 形状如下（数字/状态为占位，不是结果）：

```json
{
  "sample_id": "S13",
  "standard_number": "—（图集 01R405）",
  "total_pages": 23,
  "indexed_pages": 23,
  "ocr_pages": 23,
  "exempted_pages": 0,
  "exempted_types": [],
  "index_chars": 0,
  "duration_seconds": 0.0,
  "status": "COMPLETED",
  "result_type": "B",
  "index_state": "INDEXED",
  "failure_code": null,
  "failure_kind": null,
  "skip_reason": null,
  "eval_status": "COMPLETED",
  "source_sha_unchanged": true,
  "frozen_sha_match": true,
  "config_snapshot_hash": "<64-hex>",
  "reference_page_kinds": {"DRAWING": 23},
  "candidate": {
    "would_exempt_pages": 23,
    "would_exempt_ocr_pages": 23,
    "index_chars_at_risk": 0,
    "by_kind": {"DRAWING": 23}
  },
  "pages": [
    {
      "page_no": 1,
      "reference_kind": "DRAWING",
      "b_page_kind": "SCAN",
      "b_decision": "OCR_REQUIRED",
      "exempt_reason": null,
      "ocr_attempted": true,
      "ocr_status": "OK",
      "indexed": true,
      "index_chars": 0,
      "error_code": null,
      "candidate_would_exempt": true,
      "candidate_reason": "reference_kind:DRAWING+B_decision:OCR_REQUIRED"
    }
  ]
}
```

- `status`/`result_type`/`index_state`/`failure_code`/`failure_kind`/`skip_reason` 是 **B 实际值**；`eval_status` 是评估级（`COMPLETED` / `EVAL_TIMEOUT` / `EVAL_OOM` / `EVAL_ERROR` / `SKIPPED`）。`exempted_pages/types` 只含 B 实际豁免（当前只可能是空白页）；`candidate.*` 是假设分析，不得与 B 实际值混写。
- `pages[].index_chars` 为该页索引文本字符数；OCR 页可为 OCR 过滤后的字符数；`pages[].reference_kind` 为阈值 v2 参考标签；`pages[].candidate_would_exempt` 仅按 §2.2 规则计算。
- 顶层 JSON：`schema_version`、`code_baseline`、`created_at`、`manifest_sha256`、`config_snapshot_hash`、`samples_count`、`pages_total`、`b_summary`、`candidate_summary`、`samples`、`warnings`、`aborted`（如发生）。
- 脱敏：不得出现 `text`、`snippet`、OCR 行内容、PDF 字节或完整正文；允许计数、长度、布尔、状态、页型、SHA、标准号、文件名。`source_sha_unchanged`/`frozen_sha_match` 必须为 true；任何 false 进入后检失败。
- 证据文件：
  - 结果：`b-full-30-samples-result.json`
  - 进度：`b-full-30-progress-checkpoint.json`
  - 报告：`b-full-30-samples-report.md`
  - 脚本：`scripts/run_b_full30_exemption_eval.py.txt`（实际执行脚本可在 `%TEMP%`，归档为 `.py.txt`）
- 报告模板见附录 B。

### 3.4 预检/后检

- **预检**（开始前）：30 个副本存在且 SHA = manifest；总页数 630；参考标签 630/630 覆盖；允许页型集合/`FORM=0` 已记录；配置快照哈希等于预期；`pypdfium2`/RapidOCR/`psutil` 可用。结果写入报告和日志；任一失败立即停止。
- **后检**（结束后）：30 个样本结果（允许评估级未完成但必须单列）；`pages_total=630` 与实际结果一致；B 实际/候选统计可从页面数据复算；`source_sha_unchanged` 和 `frozen_sha_match` 全部 true；无正文/片段泄漏；无生产代码改动；测试与门禁通过；检查点与结果一致。
- **预检事实/预估**（仅用于校准，不作为最终结论）：30/30 SHA 一致；630 页；B 初步 `HAS_TEXT 385 / OCR_REQUIRED 237 / EXEMPT 8`；候选 179 页（DRAWING 174、TABLE 4、OTHER 1、FORM 0）；候选页若豁免，OCR 页从 237 降至 58。

### 3.5 门禁命令

```bash
bash scripts/check_all.sh --fast --guards --ci
```

- exit 0 视为通过；仅允许既有 2 条 LANG 警告；新增警告视为失败。
- 另跑 `tests/unit/archive_pdf`、`tests/test_query_aggregate_local.py`（可合并为一次 pytest）。

---

## 4. 决策边界

### 4.1 允许自主决策

- 评估脚本/父进程/子进程实现细节、临时目录组织、JSON 字段顺序、日志格式。
- 检查点实现为“每样本落盘”（优于每 5 个）；恢复时清理未完成临时目录。
- 报告措辞与在允许文件内的章节位置；对规格模糊点按“最保守解释”处理并写入报告/日志。
- 在硬门禁范围内补齐基线/证据契约测试的实现方式（不新增生产逻辑）。

### 4.2 必须停下来问（越界即停）

立即暂停，给出“问题描述 + 建议方案 + 等待拍板”：

- 需要改 schema/新增迁移、改契约语义、改归档命名规则、写真实配置/真实库/生产。
- 需要改生产代码（含实现任何页型豁免、页型分类器、改 B 阈值/配置默认值）、新增生产依赖、push/合并。
- 预检/运行中出现：参考页型不在允许集合、B `page_kind` 非预期、B failure_code 未知、依赖缺失、配置哈希不符、样本 SHA/页数/参考标签不一致。
- 连续 3 个评估级失败（`EVAL_TIMEOUT`/`EVAL_OOM`/`EVAL_ERROR` 或重复运行中源缺失）。
- 正式证据出现正文/片段、样本文档被改动、越界代码改动；或 7200s 硬上限仍需继续。
- 任何会改变既定决策的问题（封面豁免、空白规则、TABLE/OTHER 已有正文档、FORM 样本缺失等）。

### 4.3 不触发停止的已知情形

- `FORM` 参考页 0 页：**样本不足，按未验证记录，不阻断**；不编造 FORM 结论，不改样本集。
- COVER/BLANK/TEXT/SCAN/MIXED 是已知控制页型，不是“新页型”。
- B 返回 `PARTIAL/FAILED/SKIPPED`（含 `OCR_EMPTY_UNEXPECTED` 等）属于样本证据，不停止；仅记录并继续。
- 候选数为 0 或某页型候选不足：记录“样本不足/无候选”，不停止。
- 总耗时超过 3600s 仅告警；到 7200s 才按越界停止。

---

## 5. 进度与中断边界

### 5.1 检查点

- **每完成 1 个样本**写入 `docs/audits/evidence/2026-12-27-archive-pdf-poc/b-full-30-progress-checkpoint.json`（要求 ≥ 每 5 个；实际每样本，避免 S14 长跑丢进度）。
- 内容：`completed`（已完成 sample_id + 结果摘要/校验和）、`completed_count`、`current_stats`（实际 B 与候选汇总）、`remaining`（未完成 sample_id）、`last_update`、`config_snapshot_hash`、`manifest_sha256`。
- 每个完成样本的脱敏 JSON 先写入临时目录的 `samples/Sxx.json`，检查点引用其校验和；完成后聚合进最终结果。
- 超时/OOM/失败也写入检查点（带 `eval_status`），避免无限重试同一故障样本。

### 5.2 中断恢复

- 启动时若存在检查点，逐项验证已完成样本的结果 JSON、SHA、配置哈希；全部有效才跳过（不重复执行）。
- 清理未完成样本的临时 DB/目录；已完成样本结果保留。中断时正运行的样本整样本重跑（不在 OCR 中途恢复）。
- 若检查点/样本结果损坏、缺失或 SHA 变化，按 §4 处理（不静默重跑/覆盖）；建议保留旧证据副本后重跑对应样本。
- 恢复后继续从剩余样本执行；最终报告注明是否发生过恢复/重跑。
- 结束或停止时保留检查点与未完成清单；不把未完成样本写成成功。

### 5.3 最终交付物清单

- [ ] 评估报告：`docs/audits/evidence/2026-12-27-archive-pdf-poc/b-full-30-samples-report.md`
- [ ] 脱敏结果 JSON：`docs/audits/evidence/2026-12-27-archive-pdf-poc/b-full-30-samples-result.json`（含 30 样本与页面级计数）
- [ ] 进度检查点：`docs/audits/evidence/2026-12-27-archive-pdf-poc/b-full-30-progress-checkpoint.json`
- [ ] 评估脚本归档：`docs/audits/evidence/2026-12-27-archive-pdf-poc/scripts/run_b_full30_exemption_eval.py.txt`
- [ ] 方案回写：`docs/plans/2026-12-27-archive-pdf-double-layer-top-level.md`（版本号 v1.22；新增 §5.7 评估结论）
- [ ] 契约注记：`docs/plans/2026-12-27-archive-pdf-data-model-contract-v0.1.md`（追加 v0.5 验证注记，不改语义）
- [ ] B 任务包更新：`docs/plans/2026-12-27-archive-pdf-b-channel-task-package.md`（§7 执行记录）
- [ ] 证据索引更新：`docs/audits/evidence/2026-12-27-archive-pdf-poc/README.md`（§13）
- [ ] 实施日志/测试基线：`docs/onboarding/27-implementation-log.md`、`docs/testing/testing-baseline.md`
- [ ] 新增测试：`tests/unit/archive_pdf/test_archive_pdf_b_full30_evidence.py`（结果 30/630 契约、候选计数一致性、SHA 标志、无正文泄漏；不测试未实现的豁免规则）
- [ ] 主工作区同步：`D:\PilotStd\docs\plans\` 对应 plans 文件已更新
- [ ] 门禁：`tests/unit/archive_pdf`、`tests/test_query_aggregate_local.py` 通过；`check_all.sh --fast --guards --ci` exit 0
- [ ] 后检：无生产代码改动、无真实 DB/配置、样本 SHA 不变、检查点/结果一致
- [ ] 不 push、不合并（除非另行授权）

---

## 附录 A：30 样本清单

- 清单源：`docs/audits/evidence/2026-12-27-archive-pdf-poc/sample-manifest.json`（文件 SHA-256 `113e7775bd17fd8cc5e11eab67a2b071dc4d11f9b52197893fa142f37601bbaa`）；副本目录：`C:\Temp\archive-pdf-poc-20261227\samples`；**30 个副本均未复制进仓库**。
- 2026-12-27 预检：30/30 存在，SHA 全部匹配，合计 630 页；标准号按文件名/解析器推导；`—` 表示非标准号文件（表/图集/征求意见稿/条例等，具体见括号）。`SHS`/`SH` 等保持原文件名写法；`S19`/`S20` 为无年份征求意见稿；`S21–S23` 为 AQ/T 3034-2022 培训课件。
- 参考页型来自 `threshold-v2-result.json.pages_records`，仅用于候选分析，不是 B 输出。

| 样本 | 标准号/标识 | 页数 | 冻结 SHA-256 | 来源相对路径 | 副本 |
|---|---|---:|---|---|---|
| S01 | AQ 9004-2025 | 7 | `6d0b64b987b15a904f51b46822582f6282b74b1dc9bf9b74dd2d49532b4d95e3` | `AQ 安全生产\AQ 9004-2025 企业安全文化建设指南.pdf` | `S01.pdf` |
| S02 | AQ 3072-2026 | 8 | `349abb8d697cdfae1d299a99879767e6cc07c8171796fa0f80768497202fe509` | `AQ 安全生产\AQ 3072-2026 危险化学品重大危险源安全包保责任管理要求.pdf` | `S02.pdf` |
| S03 | AQ 3067-2026 | 9 | `b2df271f61ac0b121e952b0fe890adaa85751df677a986de60fb7fa927016b89` | `AQ 安全生产\AQ 3067-2026 化工和危险化学品生产经营企业重大生产安全事故隐患判定准则.pdf` | `S03.pdf` |
| S04 | GB 24543-2009 | 8 | `61c6da13a201fcba625dfb0a99868f6f110d68dcbbef2de9fb32b422b34cecff` | `GB 24543-2009 坠落防护 安全绳.pdf` | `S04.pdf` |
| S05 | GB/T 4272-2008 | 8 | `e8780aaa060e430bc224d111fcd1707421dac08354aa4b8193a7a19301316292` | `GB 国家标准\过期作废\GBT 4272-2008 设备及管道绝热技术通则.pdf` | `S05.pdf` |
| S06 | —（吊车性能表） | 8 | `92f294913deddc34fd7b95cfff23d0453f0832ff709c52ffdaab341d6b23252a` | `吊车性能\徐工50T吊车性能表.pdf` | `S06.pdf` |
| S07 | GB/T 1047-2019 | 6 | `e64db49f1e6829851647a7e5ad6ee8671e9f6ee6d805be22f20b65972962f4c6` | `GB 国家标准\GBT 1047-2019 管道元件 公称尺寸的定义和选用.pdf` | `S07.pdf` |
| S08 | HG/T 20646.4-1999 | 5 | `c1e75b03bde1e30ba3455327688bbecb7238a67d01e844f8a34669f6ec1481dc` | `HG 化工\HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf` | `S08.pdf` |
| S09 | —（征求意见稿） | 10 | `6feb302059663b25c90f928e7f65b28c5d9b2d21c5631b8215c2ee6d9855dd87` | `征求意见稿\危险化学品企业重大危险源安全包保责任管理要求 （征求意见稿）.pdf` | `S09.pdf` |
| S10 | SHS 1011-2004 | 9 | `b716cb2d5d3b38e1942e6c022b3494ac94723b8932ca0cbb7072690defa57152` | `SH 石油化工\SHS 1011-2004 钢制圆筒形常压容器维护检修规程.pdf` | `S10.pdf` |
| S11 | GB/T 3274-2017 | 5 | `d0bc418307c3d6d18021ec97eeba4432324494232a55a0d9abcf35c350d38c5e` | `GB 国家标准\GBT 3274-2017 碳素结构钢和低合金结构钢热轧钢板和钢带.pdf` | `S11.pdf` |
| S12 | GB/T 9019-2015 | 6 | `968c4749af82de386278cff23590ecee9b1fcd93e94a154c7838e5f57ae5fe91` | `GB 国家标准\GBT 9019-2015 压力容器公称直径.pdf` | `S12.pdf` |
| S13 | —（图集 01R405） | 23 | `78975c30214ea44dad9ec9ab2b4957347b7484e9305aba9c63c13a73220554bb` | `标准图集\01R405-压力表安装图集.PDF` | `S13.pdf` |
| S14 | —（图集 05G359-3） | 90 | `35b04829408599d09507de7305b11fe07d98aa507204b1f8cff7ef42a006c431` | `标准图集\05G359-3悬挂运输设备轨道.pdf` | `S14.pdf` |
| S15 | —（图集 08K132） | 61 | `ea432adc379983c86411c6d6e698ca0e21efe2fdb2fee73103678979cc395352` | `标准图集\08K132金属、非金属风管支吊架.pdf` | `S15.pdf` |
| S16 | —（汽车吊性能表） | 15 | `6199d0c0482882944ff578462db62d387c43a82d5613b14c3a61afc3015c2a97` | `吊车性能\20吨至500吨各型汽车式吊车起重性能表.pdf` | `S16.pdf` |
| S17 | —（25T 汽车吊性能表） | 2 | `fa8e41620472d4b1740faea8fbc2023437c12e992d0c14dbef28ec1436f4f48b` | `吊车性能\25T汽车吊性能表.pdf` | `S17.pdf` |
| S18 | —（70T 汽车起重机性能表） | 2 | `1c76b4534716a184de5e13063c43eb5a3c5c9cb2e19385893d3d3f895ca46f4a` | `吊车性能\70吨汽车起重机性能表.pdf` | `S18.pdf` |
| S19 | GB 6441（征求意见稿，未标年份） | 63 | `597c775feb581d8e906ca74628335b991a0f12f2b31d6c78f65d1e53d0c61952` | `征求意见稿\GB 6441 生产安全事故分类与编码 征求意见稿.pdf` | `S19.pdf` |
| S20 | GB/T 16425（征求意见稿，未标年份） | 58 | `530267e24bc6f46f4e6442ba6c810e623f0a10e7df7031e28aa84a1c99948139` | `征求意见稿\GBT 16425 可燃性粉尘爆炸风险评估及特性参数测定方法 征求意见稿.pdf` | `S20.pdf` |
| S21 | AQ/T 3034-2022（培训课件 10） | 27 | `b5063bf15d823b2cc7ea4719e9daee2cc15a6d39c331e0e7220c0e7437cd7baa` | `培训课件\AQT3034-2022化工过程安全管理导则培训课件\10.设备完好性管理.pdf` | `S21.pdf` |
| S22 | AQ/T 3034-2022（培训课件 15） | 21 | `1da9c1075b6713c560a7a74708e02993736fc9ff55de5c391dcf97283d3db0ef` | `培训课件\AQT3034-2022化工过程安全管理导则培训课件\15.变更管理.pdf` | `S22.pdf` |
| S23 | AQ/T 3034-2022（培训课件 2） | 22 | `f8d1a5b9c497abef02b94f1a6388df213541facaec85bc3478c538d2c1f5e384` | `培训课件\AQT3034-2022化工过程安全管理导则培训课件\2.安全生产责任制.pdf` | `S23.pdf` |
| S24 | SH 3012-2011 | 32 | `0f3dcd6893b0fa09013d9be4e7a6008427fb6b4db6d99b6f694197872c17a24c` | `SH 石油化工\SH 3012-2011 石油化工金属管道布置设计规范.pdf` | `S24.pdf` |
| S25 | AQ 3058-2023 | 15 | `049ca7981df0596159a26004806df52358e2d8692ec1ca1b59e9b4694fdcea4b` | `AQ 安全生产\AQ 3058-2023 内浮顶储罐检修安全规范.pdf` | `S25.pdf` |
| S26 | SHS 1002-2004 | 21 | `e1a391ac1f49f283a419b6a7e99f9562afa1bb4d3a39ccc2e4ea038f07d85c73` | `SH 石油化工\SHS 1002-2004 石油化工设备润滑管理制度.pdf` | `S26.pdf` |
| S27 | HG 20202-2014 | 39 | `9c42af8f895df4f0fe97b36bdd2e1dcf16452819dfe9b2c7fd7557bdc2aa013e` | `HG 化工\HG 20202-2014 脱脂工程施工及验收规范.pdf` | `S27.pdf` |
| S28 | GB 11120-2011 | 16 | `00296d35d50913ad24cd56d3fb50fd0ccb31405afe621bfdced138a876c95e90` | `GB 国家标准\GB 11120-2011 涡轮机油.pdf` | `S28.pdf` |
| S29 | GB 12514.1-2005 | 7 | `122fc804b68cb3f44330fa776d969421a0c22546b351573bbd49711710d577b2` | `GB 国家标准\GB 12514.1-2005 消防接口 第1部分-消防接口通用技术条件.pdf` | `S29.pdf` |
| S30 | —（特种设备安全监察条例 2009 修订版） | 27 | `9c22d590bb7617feee02b1e4784a67b4effda742269edb753f1982123d936cfd` | `特种设备安全监察条例 2009年修订版.pdf` | `S30.pdf` |

### A.1 参考页型分布（阈值 v2，仅供候选分析）

| 样本 | 页数 | 参考页型 |
|---|---:|---|
| S01 | 7 | COVER:1, SCAN:6 |
| S02 | 8 | COVER:1, SCAN:7 |
| S03 | 9 | COVER:1, SCAN:8 |
| S04 | 8 | COVER:1, SCAN:7 |
| S05 | 8 | COVER:1, SCAN:7 |
| S06 | 8 | COVER:1, SCAN:7 |
| S07 | 6 | BLANK:2, COVER:1, TEXT:3 |
| S08 | 5 | COVER:1, TEXT:4 |
| S09 | 10 | BLANK:1, COVER:1, TEXT:8 |
| S10 | 9 | COVER:1, TEXT:8 |
| S11 | 5 | COVER:1, TEXT:4 |
| S12 | 6 | COVER:1, TEXT:5 |
| S13 | 23 | DRAWING:23 |
| S14 | 90 | DRAWING:90 |
| S15 | 61 | DRAWING:61 |
| S16 | 15 | TABLE:15 |
| S17 | 2 | TABLE:2 |
| S18 | 2 | TABLE:2 |
| S19 | 63 | BLANK:3, COVER:1, MIXED:1, TEXT:58 |
| S20 | 58 | BLANK:2, COVER:1, TEXT:55 |
| S21 | 27 | OTHER:27 |
| S22 | 21 | OTHER:21 |
| S23 | 22 | OTHER:22 |
| S24 | 32 | COVER:1, MIXED:1, TEXT:30 |
| S25 | 15 | COVER:1, MIXED:2, SCAN:1, TEXT:11 |
| S26 | 21 | COVER:1, TEXT:20 |
| S27 | 39 | COVER:1, MIXED:1, TEXT:37 |
| S28 | 16 | COVER:1, SCAN:2, TEXT:13 |
| S29 | 7 | COVER:1, TEXT:6 |
| S30 | 27 | COVER:1, TEXT:26 |

合计：**630 页**；`DRAWING=174`（S13–S15）、`TABLE=19`（S16–S18）、`OTHER=70`（S21–S23）、`COVER=21`、`BLANK=8`、`TEXT=288`、`SCAN=45`、`MIXED=5`、**`FORM=0`**。`FORM` 无样本，无法做经验评估；不改变冻结样本集，报告必须标“未验证”。

---

## 附录 B：报告模板

```markdown
# B 全量 30 样本页型豁免评估报告（2026-12-27）

> 结论一句话：……；本轮仅供评审，不改变 B 行为/索引，不实施页型豁免。
> 基线：3c4649b2 + 本评估提交；配置快照 …；样本 30/630；真实运行/临时库。

## 0. 结论摘要
- 现行 B 行为：……
- DRAWING / TABLE / FORM / OTHER 候选结论（逐类）：
  - DRAWING：……
  - TABLE：……
  - FORM：样本 0 页，未验证，不结论。
  - OTHER：……
- 是否建议后续实现页型豁免：……（需另立实现任务；本轮不改生产）
- 关键限制/残余风险：……

## 1. 范围与未改声明
- 代码基线/提交；本轮无生产代码/schema/契约/配置/索引改动。
- 样本来源、冻结 SHA、参考标签来源（阈值 v2 PoC，不是 B 输出/生产分类器）。
- 运行方式（逐样本子进程 + 独立临时 DB；直接 `index_pdf`；串行；无 worker/队列）。
- 未做事项。

## 2. 方法与预检
- 参考页型 -> 候选规则（reference kind ∈ {DRAWING,TABLE,FORM,OTHER} 且 B `OCR_REQUIRED`）。
- 预检：30/30 SHA、630 页、参考覆盖 630/630、配置哈希、依赖；预检 B 决策（HAS_TEXT/OCR_REQUIRED/EXEMPT）。
- 为什么不用“图形占比 >80%”/“有效语义段落”（不可测/不成立，见规格 §2.2）。
- 超时/内存/失败/检查点规则。

## 3. 总体结果
- 实际完成/未完成/超时/OOM/失败数量；总耗时。
- B 实际汇总：状态/result_type/index_state、页决策、索引页、OCR 页、空白豁免、索引字符。
- 候选汇总：候选页数/占比、按页型；候选页 OCR 字符/失败/0 行；若豁免的 OCR 页下降（如 237→58）。
- 与预检的差异：……

## 4. 分页型评估
| 参考页型 | 参考页数 | B HAS_TEXT | B OCR_REQUIRED | B EXEMPT | 候选页 | 候选 OCR 字符 | 候选 OCR 空/失败 | 结论/建议 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| DRAWING | | | | | | | | |
| TABLE | | | | | | | | |
| FORM | 0 | — | — | — | 0 | — | — | 样本不足，未验证 |
| OTHER | | | | | | | | |
| COVER（控制） | | | | | — | — | — | 按现行决策不豁免 |
| BLANK（控制） | | | | | — | — | — | 已由 B 空白豁免 |
| 合计 | 630 | | | | | | | |

- 逐类解释：OCR 产出（字符数、空/失败）、会被移除的索引文本、耗时占比、风险；TABLE/OTHER 已有正文页为何不在候选。

## 5. 候选豁免影响与风险
- 收益：OCR 页数/预计耗时减少；避免 OCR 0 行失败/无意义 OCR。
- 代价：会丢失的索引字符/页数/潜在检索内容；候选页的命中样例（如有，不落正文，只写数量/类型）。
- 可部署性：无生产页型分类器；参考标签不是算法；不能直接上线；后续实现需分类规则/阈值/测试/评审。
- 对照：COVER 不豁免、BLANK 已豁免、TABLE/OTHER 正文档保留。

## 6. 逐样本结果
| 样本 | 标准号/标识 | 页 | B 状态 | 索引页 | OCR 页 | 空白豁免 | 索引字符 | 候选页 | 耗时 | 备注 |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---|

（或引用结果 JSON；报告不得含正文）

## 7. 失败/超时/异常
- 失败/跳过/超时/OOM 样本清单、原因、影响、是否重跑；连续 3 评估级失败是否发生。
- 无失败也明确写“0”。

## 8. 结论与建议
- 对 DRAWING/TABLE/FORM/OTHER 的逐项建议（建议/不建议/样本不足）。
- 是否进入“页型豁免实现”后续任务；需要的分类器/门槛/验收/回滚；本轮不落地。
- 若维持现状：说明为何现行 B 全 OCR/索引更稳妥。

## 9. 验证与门禁
- `tests/unit/archive_pdf`、`tests/test_query_aggregate_local.py`、新证据契约测试的结果。
- `check_all.sh --fast --guards --ci` exit；LANG 警告；无生产代码改动/无正文泄漏/样本 SHA 校验。

## 10. 限制与未验证
- 样本非随机、图纸/课件占比高，不能外推全库；FORM=0；无生产分类器；阈值/语言/旋转等；仅 OCR 计数无法完整评价语义价值。
- 候选分析是假设，不是实际豁免结果；实际索引仍包含候选页文本。

## 11. 产物
- 结果 JSON、报告、检查点、脚本、测试、plans/日志/测试基线；不 push/合并。
```
