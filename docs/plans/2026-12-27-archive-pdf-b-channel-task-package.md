# 任务包 · 归档 PDF B 通道（只读文本索引）落地

- 日期：2026-12-27
- 版本：v0.2（2026-12-27；v0.1 为第一实现切片；v0.2 追加 B 全量 30 样本页型豁免评估）
- 状态：**第一实现切片已实现；B 全量 30 样本页型豁免评估完成（不采纳页型豁免）**；B 为默认落地路径（原文件不动，不依赖增量写入器/字体嵌入）；未实施页型豁免/未接生产
- 依据：方案 v1.22、契约 v0.6（`archive_pdf_text_index`/lineage/状态模型已具备）；schema v101 骨架已提交（55fef0ea）；评估执行边界 v1.1（完成版 v1.2）
- 边界：不改归档 PDF、不引入 PyMuPDF 生产依赖；不写真实库/DB/配置；先开发机测试库，后按实例验证。

## 1. 目标

对签名、受保护（可读/权限允许）、A 预检失败降级以及其他不进入 A 的 PDF，**原文件完全不动**，只读抽取已有文字/必要 OCR，写入本地文本索引，供现有检索入口合并展示；记录原始/当前身份（相同，B 不改文件）与结果/索引状态。

## 2. 当前底座与起点

- 已具备：`archive_pdf_lineage/job/attempt/page_result/text_index` 五表（v101）；三维度/状态迁移白名单/ULID/job_key；契约 v0.3。
- 已具备的验证资产：阈值 v2 的正文行抽取/清洗/覆盖率方法（`body_text_line_union_v2`）；冻结 30 PDF/630 页样本；guard 3 签名 + 2 加密。
- 尚无：B 的文本抽取服务、文本索引写入/查询、检索接入、状态机编排；本批不写生产代码。

## 3. 第一实现切片（建议）

1. **B 文本采集（只读）**
   - 用现有 `pypdf` 抽已有文字；仅当页面无有效文字层时用现有 `pypdfium2` 渲染 + `RapidOCR`（或后续选定的本地 OCR）取文字；不引入 PyMuPDF 到生产。
   - 复用阈值 v2 的页眉/页脚/重复行/页码清理与正文行统计；记录逐页 `page_result`（`HAS_TEXT/OCR_REQUIRED/EXEMPT/EXEMPT_BLANK`、`exempt_reason`、`ocr_status`、`indexed`、错误）。
   - 只读打开；对签名/加密文件**检测即拦截**（不尝试修改）；guard 样本 SHA 前后必须不变；A 尝试数=0。
2. **文本索引写入**
   - 写入 `archive_pdf_text_index`（lineage_id、current_sha256、page_no、text、index_version、config_snapshot_hash、indexed_at）；文本可按页/段存，不存 PDF 字节。
   - 状态：`INDEXED/PARTIALLY_INDEXED/FAILED/NOT_INDEXED/NOT_NEEDED`；`BLANK` 页不写入无意义索引；空白页不计入搜索覆盖。
3. **B 作业/状态**
   - 归档完成后异步入队（不阻塞归档）；B 只用只读任务；`result_type=B`；`final_status/ index_state` 遵守契约合法组合；重试只增 attempt。
4. **检索接入（后续同批/下一批）**
   - 复用现有检索入口，不新建独立页面；本地/外部结果分开标记；基本去重；片段/命中标识/历史未索引提示/权限沿用现有体系；入口选型在接入前定。
5. **历史范围**：第一版仅新归档/新处理文件；历史全文回填另立项，UI 提示历史未索引。

## 4. 验收

- B 不修改输入 PDF：源 SHA 前后一致（对 guard/样本验证）；A 尝试数=0；
- 签名/加密/权限不允许 → 正确跳过/路由；空白页 `EXEMPT_BLANK` 单列、非空白 OCR 0 行不豁免；
- 有文字层/扫描页都能得到文本索引（在允许的样本范围内）；复制/搜索的文本与索引一致；无密钥/原文泄露到日志；
- 索引状态/失败原因可追溯；重试幂等；不阻塞归档主流程；
- 仅临时/测试库验证；不写真实库/DB；不进生产。

## 5. 不在本批

不写 A 写入器、不做 PyMuPDF 生产化、不做字体嵌入/子集化（A 另行）、不做真实库/历史回填/生产部署。

## 6. 第一实现切片结果（2026-12-27）

### 6.1 实际落地

- 新模块：`pilotstd/archive_pdf/b_config.py`（配置/快照/索引版本）、`b_guard.py`（签名/加密/权限只读检测）、`b_extract.py`（PDFium 正文行/清理/覆盖率、空白检测、RapidOCR 适配、逐页判定）、`b_classify.py`（逐页结果→终态/失败分类纯逻辑）、`b_repository.py`（血缘/作业/尝试/页结果/文本索引事务）、`b_channel.py`（`index_pdf` 编排入口与结果摘要）。
- 测试：`tests/unit/archive_pdf/` **72 passed**（原 10 + 新 62；覆盖配置校验、旧指纹一致性、正文清理/并集覆盖率、空白/扫描/OCR 成功/空结果/低置信、封面 OCR、PARTIAL/FAILED/重试、guard 签名/加密允许/需口令/禁提取/仅提取禁渲染、幂等、血缘冲突、损坏 PDF、日志不泄露 OCR 文本、收口失败回退、完成时间戳等）；迁移相关回归 **213 passed**；`check_all.sh --fast --guards --ci` exit 0。
- 口径详见契约 v0.4 §7；本轮未新增迁移，`page_kind` 空白页仍用 `OTHER+EXEMPT+blank_page` 过渡。

### 6.2 与任务包建议的差异/边界

- 正文行几何用 PDFium 文本页矩形（pypdf 不提供行级几何）；pypdf 继续负责打开/加密/权限/guard；不引入 PyMuPDF 生产依赖。
- 本切片不做 `DRAWING/TABLE/FORM/OTHER` 页型豁免（标签来自人工 manifest，无可泛化判定）；这些低文字非空白页会进入 OCR。首页低文字非空白页仍标记 `COVER` 但**同样 OCR/入索引**（不沿用 A 目标页的封面豁免；否则扫描封面的标准名称/编号会从搜索中丢失）；封面 OCR 0 行同样按 `OCR_EMPTY_UNEXPECTED` 失败。阈值 v2 的人工页型统计仍只作 PoC 对照。
- 渲染许可：加密 PDF 仅允许提取、未置打印/高质量打印位时，B 只索引已有文字层；空白检测/OCR 不执行，低文字页记 `RENDER_PERMISSION_DENIED`；全部目标页因此无法索引 → `SKIPPED/NA/NOT_NEEDED`（`render_permission_denied`），部分有文字页 → `PARTIAL/B/PARTIALLY_INDEXED`。未加密或权限允许渲染时正常 OCR。
- 本切片所有进入 B 的已索引文档统一 `result_type=B`（含原生文本/仅已有文字层文档）；是否把“无需改写”的原生文本改记 `NOOP` 待状态语义评审。源文件只读由实现（只读字节）、单测与试跑前后 SHA 复核保证；运行中外部修改未做二次 SHA 校验（下次运行由 `current_path` 冲突拒绝），后续可加收口前身份校验。
- guard 标记（签名/加密/权限位）当前未落 DB 列，只回传结果摘要 + 跳过原因；后续迁移可补。
- 进行中 lease 的过期接管未实现；崩溃遗留 `PROCESSING` 当前不自动重跑（收口异常有可重试回退）。
- 检索接入/异步队列/历史回填/生产部署不在本切片。

### 6.3 真实验证回填

- 冻结 A_POC 12 样本 + 5 guard 真实只读试跑（临时库、真实 RapidOCR、源文件前后 SHA 复核）：**17/17 COMPLETED/B/INDEXED**；A_POC 89 页（索引 86、OCR 53、空白豁免 3、失败 0，64,231 字符，371.2s）；guard 252 页（索引 240、OCR 11、空白豁免 12、失败 0，272,601 字符，50.7s）；全部源 SHA 前后一致；无 A 结果。
- guard：GS-01/02/03 均检出签名（`render_allowed=true`；23 页，索引 19/20/18，空白豁免 4/3/5，OCR 0）；GE-01/02 均检出加密并空口令允许提取/渲染（`render_allowed=true`；173/10 页全部索引，GE-01 OCR 11）。
- 差异：B 在 A_POC 上 OCR 53 页（v2 OCR 42 + 6 个扫描封面 + S12 5 个低文字页），原因是封面不豁免与 B 的 PDFium 文本行统计；真实样本未覆盖需口令/禁提取/仅提取禁渲染/部分失败（单测夹具覆盖）。
- 证据：`docs/audits/evidence/2026-12-27-archive-pdf-poc/b-channel-slice-result.json`、`b-channel-slice-report.md`、`b-channel-slice-run.log.txt`、`scripts/run_b_slice.py.txt`；试跑用临时 DB/副本，未写真实库/配置/生产。

## 7. B 全量 30 样本页型豁免评估（v0.2，2026-12-27）

- **性质与边界**：评估轮；不改生产代码/schema/契约语义/配置/归档命名；B 实际行为保持现行规则（仅空白 `blank_page` 豁免、非空白低文字页 OCR/索引、COVER 不豁免）；候选页型豁免只写脱敏证据 JSON，不写 DB/索引，不删索引；未写真实库/配置/生产，不 push/合并。
- **方法**：30 份冻结副本/630 页；参考页型来自阈值 v2 PoC（不是 B 输出、不是生产分类器；FORM=0）；每样本独立子进程 + 独立临时 DB 串行调用现有 `index_pdf`（默认配置 `dfeda4fb8c2fe7dc...`）；单样本超时 1500s、RSS 2GB、总耗时 3600s 告警/7200s 上限；每完成 1 个样本写检查点；不启用 worker/队列（v1.21 已单独验证）。
- **实际结果**：**30/30 评估完成**（0 超时/0 OOM/0 EVAL_ERROR）；B **28 COMPLETED + 2 PARTIAL**，全部 `result_type=B`，28 `INDEXED` + 2 `PARTIALLY_INDEXED`；630 页中 `HAS_TEXT=385`、`OCR_REQUIRED=237`、OCR 尝试 237/成功 234/失败 3、空白豁免 8、索引页 **619**、索引字符 **514,226**。S25 p5、S28 p2/p4 为 SCAN 页 `OCR_EMPTY_UNEXPECTED`，S25/S28 为 `PARTIAL/B/PARTIALLY_INDEXED`（job failure 字段 NULL，原因在页级）；逐样本耗时和 1,266.07s、墙钟 21m07s；最大 S14 461.65s、最大 RSS 919.5MB。
- **候选分析**：**179 页** = DRAWING 174（S13 23/S14 90/S15 61）+ TABLE 4（S16）+ OTHER 1（S23）+ FORM 0；候选页全部 OCR 成功、全部索引、无 0 行（字符 112–2,369，中位 682）；若豁免将移除 **154,890 字符（30.12%）**、索引页 619→440、字符 514,226→359,336、OCR 页 237→58，但 3 个 SCAN 失败仍在；DRAWING 174 页 OCR 文本 153,725 字符（页均 883.5）；TABLE 15/19、OTHER 69/70 已有正文。
- **结论**：**不采纳 DRAWING/TABLE/FORM/OTHER 页型豁免，维持现行 B**。候选页全部成功且含可观文本，豁免不会解决 OCR 失败、反而删除约三成索引字符；无生产页型分类器、参考标签为 PoC 口径；FORM=0 不结论。若未来重访，另立分类器/标注样本/相关性评估/损失门槛任务。
- **测试/门禁**：新增 `tests/unit/archive_pdf/test_archive_pdf_b_full30_evidence.py` 4 例；`tests/unit/archive_pdf` **99 passed**；`tests/test_query_aggregate_local.py` **5 passed**；所选检索/归档回归 **178 passed**；迁移回归 **141 passed**；`check_all.sh --fast --guards --ci` **exit 0**（仅 2 条既有 LANG 警告）；`git diff --name-only 3c4649b2 -- pilotstd docker web scripts` 为空。
- **证据**：`b-full-30-samples-result.json`、`b-full-30-samples-report.md`、`b-full-30-progress-checkpoint.json`、`b-full-30-preflight.json`、`b-full-30-run.log.txt`、`scripts/run_b_full30_exemption_eval.py.txt`；方案 v1.22 §5.7、契约 v0.6 §9、证据 README §13、执行边界 v1.2。
