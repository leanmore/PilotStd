# 归档 PDF A PoC + 阈值原型 · 冻结样本集（2026-12-27）

> 状态：样本集已冻结，供 A PoC / 阈值原型使用；**不是实施结果，未写归档库/DB/配置**。样本二进制在临时目录，未提交仓库。

## 1. 样本源与副本位置

- 来源环境：**开发机**（不是 Web/Docker，不代表目标库）。样本源目录：`D:\标准`（只读扫描/复制，未修改）。
- 副本目录：`C:\Temp\archive-pdf-poc-20261227\samples`；guard 副本目录：`C:\Temp\archive-pdf-poc-20261227\guard`。
- 来源仅是开发机候选 PDF 库的只读样本池；不写入归档库，不改配置/DB，不将其路径写入代码或方案目标。

## 2. 冻结规模与约束

- 总样本：**30 个 PDF / 630 页**（30 个不同 SHA-256；全部未加密、未签名结构；大小合计 60241000 bytes）。
- A PoC 组：**12 个 PDF / 89 页**（未加密/未签名；纯扫描 6、混合页 4、原生文本 2；其中低文字量页 53 页）。
- 阈值原型组：**30 个 PDF / 630 页**（含 A PoC 12 个；低文字量页（<50 有效字符）252 页，覆盖封面、图纸、表格、低文字量课件、原生文本/混合页）。
- 全部样本逐文件 SHA-256 固化于 `sample-manifest.json`（及 `samples.sha256`）；**评估前冻结，不中途换样**；如样本失效/不足，停止并报告，另行重冻结。

## 3. A PoC 样本清单（12 个 / 89 页）

| ID | 覆盖标签 | 页数 | 文本判定 | 低文字页 | 原文件名 |
|---|---|---:|---|---:|---|
| S01 | 纯扫描/安全文化指南 | 7 | scanned_like | 7 | AQ 9004-2025 企业安全文化建设指南.pdf |
| S02 | 纯扫描/重大危险源包保 | 8 | scanned_like | 8 | AQ 3072-2026 危险化学品重大危险源安全包保责任管理要求.pdf |
| S03 | 纯扫描/隐患判定准则 | 9 | scanned_like | 9 | AQ 3067-2026 化工和危险化学品生产经营企业重大生产安全事故隐患判定准则.pdf |
| S04 | 纯扫描/安全绳 | 8 | scanned_like | 8 | GB 24543-2009 坠落防护 安全绳.pdf |
| S05 | 纯扫描/绝热技术通则 | 8 | scanned_like | 8 | GBT 4272-2008 设备及管道绝热技术通则.pdf |
| S06 | 纯扫描/吊车性能表 | 8 | scanned_like | 8 | 徐工50T吊车性能表.pdf |
| S07 | 混合页/管道元件公称尺寸 | 6 | mixed_like | 2 | GBT 1047-2019 管道元件 公称尺寸的定义和选用.pdf |
| S08 | 混合页/管道材料设计条件 | 5 | mixed_like | 1 | HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf |
| S09 | 混合页/征求意见稿 | 10 | mixed_like | 1 | 危险化学品企业重大危险源安全包保责任管理要求 （征求意见稿）.pdf |
| S10 | 混合页/SHS 常压容器 | 9 | mixed_like | 1 | SHS 1011-2004 钢制圆筒形常压容器维护检修规程.pdf |
| S11 | 原生文本/碳素结构钢 | 5 | text_like | 0 | GBT 3274-2017 碳素结构钢和低合金结构钢热轧钢板和钢带.pdf |
| S12 | 原生文本/压力容器公称直径 | 6 | text_like | 0 | GBT 9019-2015 压力容器公称直径.pdf |

## 4. 阈值原型样本清单（30 个 / 630 页）

| ID | 覆盖标签 | 页数 | 文本判定 | 低文字页 | A_POC |
|---|---|---:|---|---:|:---:|
| S01 | 纯扫描/安全文化指南 | 7 | scanned_like | 7 | ✓ |
| S02 | 纯扫描/重大危险源包保 | 8 | scanned_like | 8 | ✓ |
| S03 | 纯扫描/隐患判定准则 | 9 | scanned_like | 9 | ✓ |
| S04 | 纯扫描/安全绳 | 8 | scanned_like | 8 | ✓ |
| S05 | 纯扫描/绝热技术通则 | 8 | scanned_like | 8 | ✓ |
| S06 | 纯扫描/吊车性能表 | 8 | scanned_like | 8 | ✓ |
| S07 | 混合页/管道元件公称尺寸 | 6 | mixed_like | 2 | ✓ |
| S08 | 混合页/管道材料设计条件 | 5 | mixed_like | 1 | ✓ |
| S09 | 混合页/征求意见稿 | 10 | mixed_like | 1 | ✓ |
| S10 | 混合页/SHS 常压容器 | 9 | mixed_like | 1 | ✓ |
| S11 | 原生文本/碳素结构钢 | 5 | text_like | 0 | ✓ |
| S12 | 原生文本/压力容器公称直径 | 6 | text_like | 0 | ✓ |
| S13 | 图纸/压力表安装图集 | 23 | scanned_like | 23 |  |
| S14 | 图纸/悬挂运输设备轨道 | 90 | scanned_like | 90 |  |
| S15 | 图纸/风管支吊架 | 61 | scanned_like | 61 |  |
| S16 | 表格/汽车吊性能表 | 15 | mixed_like | 4 |  |
| S17 | 表格/25T 吊车 | 2 | text_like | 0 |  |
| S18 | 表格/70T 吊车 | 2 | text_like | 0 |  |
| S19 | 混合页/GB 6441 征求意见 | 63 | mixed_like | 4 |  |
| S20 | 混合页/GB/T 16425 征求意见 | 58 | mixed_like | 2 |  |
| S21 | 低文字量课件/设备完好性 | 27 | mixed_like | 4 |  |
| S22 | 低文字量课件/变更管理 | 21 | mixed_like | 2 |  |
| S23 | 低文字量课件/安全生产责任制 | 22 | mixed_like | 2 |  |
| S24 | 原生文本/管道布置设计规范 | 32 | text_like | 0 |  |
| S25 | 混合页/内浮顶储罐检修 | 15 | mixed_like | 3 |  |
| S26 | 混合页/设备润滑管理制度 | 21 | mixed_like | 1 |  |
| S27 | 原生文本/脱脂工程施工 | 39 | mixed_like | 1 |  |
| S28 | 混合页/涡轮机油 | 16 | mixed_like | 2 |  |
| S29 | 原生文本/消防接口 | 7 | text_like | 0 |  |
| S30 | 原生文本/特种设备安全监察条例 | 27 | text_like | 0 |  |

## 5. 签名/加密 guard 样本（只做拦截验收，不进入 A）

| ID | 类型 | 原文件名 | 要求 |
|---|---|---|---|
| GS-01 | signed | GB 1499.2-2024 钢筋混凝土用钢 第2部分-热轧带肋钢筋.pdf | 只读检测；A 尝试数=0；不修改 |
| GS-02 | signed | GB 17440-2025 粮食加工、储运系统粉尘防爆安全规范.pdf | 只读检测；A 尝试数=0；不修改 |
| GS-03 | signed | GB 17681-2024 危险化学品重大危险源安全监控技术规范.pdf | 只读检测；A 尝试数=0；不修改 |
| GE-01 | encrypted | ANSI C78.81-2003.pdf | 只读检测；A 尝试数=0；不修改 |
| GE-02 | encrypted | GB 26131-2010 硝酸工业污染物排放标准.pdf | 只读检测；A 尝试数=0；不修改 |

## 6. SHA 固化与复核

- `sample-manifest.json` SHA-256：`113e7775bd17fd8cc5e11eab67a2b071dc4d11f9b52197893fa142f37601bbaa`
- `guard-manifest.json` SHA-256：`e5cd8e7141deb3d943476a2d3cfd6005e532e9f8b20e1bec38dfaf905a26654f`
- 可用 `samples.sha256` / `guard-samples.sha256` 对副本复核；源文件 SHA 与副本一致（复制时校验）。
- 样本副本是 PoC 的工作副本（A PoC 会修改副本）；**源归档件始终只读**；副本与哈希清单分离，不提交样本 PDF。

## 7. 边界与下一步

- 本证据只冻结样本；**尚未运行 A PoC 或阈值原型**；未改代码/配置/库/DB；未引入 PyMuPDF。
- 任务包：`docs/plans/2026-12-27-archive-pdf-a-poc-task-package.md`、`2026-12-27-archive-pdf-threshold-prototype-task-package.md`。
- 样本来自开发机候选库；若后续在 Web/其他实例做验证，须按该实例配置另行只读取样并重新冻结，不沿用本机路径/数量。

## 8. 残余验证产物（2026-12-27 后续，v1.16）

- `a-poc-result.run1.json` / `a-poc-result.json`：A PoC 诊断失败与最终 PASS（8 PASS + 2 NOOP + 2 NOOP_OCR_EMPTY；guard 5/5）。
- `threshold-result.json` / `threshold-report.md`：阈值 v1（30 PDF/630 页；HAS_TEXT 391 / EXEMPT 184 / OCR_REQUIRED 55）。
- `threshold-v2-result.json` / `threshold-v2-report.md`：阈值 v2 `body_text_line_union_v2` + 空白页规则（HAS_TEXT 390 / EXEMPT 185 / OCR_REQUIRED 47 / EXEMPT_BLANK 8；8 空白页、S18 p2 纠正；OTHER 26 低文字页仍 HAS_TEXT）。
- `typography-probe-result.json` / `typography-probe-report.md` / `typography-fill-width-visual.json`：选择框排版探针（fill_width 中位 IoU 0.38→0.58；fit/copy/search/600 DPI 视觉无退化；仍 <0.7；1/149 竖排边界例外）。
- `font-subset-result.json` / `font-subset-report.md`：完整 A_POC 字体子集化（增长 +9.75–10.11MB → +0.13–0.53MB；前缀/视觉/copy/search/选中/嵌入通过；SimHei 授权仍待确认）。
- `scripts/*.py.txt`：PoC/阈值 v1/v2/排版/子集化脚本快照（文本，非生产代码；因仓库 G-010/G-012 对 .py 的约束归档为 .txt，避免误当生产模块）。
- 当前路径：B 先落地（任务包 `docs/plans/2026-12-27-archive-pdf-b-channel-task-package.md`，v1.19 第一实现切片已实现，见 §10）；A 保持 PoC/条件准入；生产写入器/授权/产品确认并行，不作为上述技术验证前置；未写真实库/DB/配置。

- `morph-probe-result.json` / `morph-visual.json` / `morph-probe-report.md`：路径一 morph 水平缩放（morph_095 中位 IoU 0.938、均值 0.897、fit/copy/search 全过、600 DPI 视觉 0；144/149≥0.7；5 例外=4 竖排+1 大标题；按中位/均值目标达成，未启动路径二）。

## 9. v1.18 决策与组合验证（2026-12-27）

- **morph + subset_fonts 兼容性**：`morph-subset-result.json` / `morph-subset-report.md`（morph_095 + subset；8 转换样本/50 页；IoU 同 morph_095，fit=0、copy/search 149/149、600 DPI 视觉 0、前缀/截断 8/8；总输出 96,759,597→20,752,765 bytes，增长 78,784,854→2,778,022 bytes；单文件增长 +9.75–10.15MB→+0.13–0.57MB）。
- **字体授权关闭**：项目方决定个人非商用、未来不商用；SimHei 个人非商用无需正式授权，不更换字体、不作为 gate/风险项；`font-subset-report.md`/`morph-probe-report.md` 已加决策注记。
- **选择框标准（自定）**：中位/均值 IoU≥0.7；逐行例外记录、不要求 100%；morph_095 达标（中位 0.938/均值 0.897；144/149≥0.7；5 例外=4 竖排+1 大标题）；路径一为排版候选，路径二未启动（除非要求逐行全≥0.7或专项）。
- **路径**：B 先落地（v1.19 第一实现切片已实现，见 §10）；A 保持 PoC/条件准入；生产 writer 未定；本轮仅证据/文档/实验，未写生产代码/真实 DB/配置，未 push/合并。

## 10. B 通道第一实现切片与真实只读试跑（2026-12-27，v1.19）

- 实现：`pilotstd/archive_pdf/b_{config,guard,extract,classify,repository,channel}.py`；原文件只读、guard 路由、正文/OCR/空白判定、文本索引、状态收口；不新增迁移、不引入 PyMuPDF 生产依赖；契约 v0.4 §7 / 方案 v1.19 §5.3。
- 真实试跑：冻结 A_POC 12 样本（89 页）+ guard 5（3 签名/2 加密，252 页），临时库 `C:\Temp\archive-pdf-b-slice-20261227\b-slice.db`，真实 RapidOCR/ONNX，配置快照 `dfeda4fb8c2fe7dc...`、`index_version=b-text-v1:dfeda4fb8c2fe7dc`、`ocr_dpi=200`、`ocr_max_side=2400`；逐项源 SHA 前后复核。
- 结果：**17/17 COMPLETED/B/INDEXED**；A_POC 索引 86 / OCR 53 / 空白豁免 3 / 失败 0（64,231 字符，371.2s）；guard 索引 240 / OCR 11 / 空白豁免 12 / 失败 0（272,601 字符，50.7s）；合计 341 页、索引 326、OCR 64、空白豁免 15、失败 0、336,832 字符、422.1s；全部源 SHA 不变；无 A 结果。
- guard：GS-01/02/03 均 `signature_detected=true`、`render_allowed=true`（23 页，索引 19/20/18，空白豁免 4/3/5，OCR 0）；GE-01/02 均 `encryption_detected=true`、`render_allowed=true`（权限 4294967236/4294965956；173/10 页全部索引；GE-01 OCR 11、GE-02 OCR 0）。
- 覆盖/差异：B 索引全部非空白页（含 6 个扫描封面）；S12 的 5 个低文字页用 PDFium 正文行统计落入 OCR；因此 A_POC OCR 53 页（v2 OCR 42 + 6 封面 + S12 5 页）；真实样本未覆盖需口令/禁提取/仅提取禁渲染/部分失败（单测夹具覆盖）。
- 产物：`b-channel-slice-result.json`、`b-channel-slice-report.md`、`b-channel-slice-run.log.txt`、`scripts/run_b_slice.py.txt`。试跑使用临时副本/临时库，未写真实库/配置/生产，未把样本 PDF 复制进仓库；日志/报告不含 OCR 正文。
- 边界（v1.19 当时）：检索接入/异步队列/进行中 lease 恢复/历史回填/生产部署未做；guard 标记未落 DB 列；B 的 DRAWING/TABLE/FORM/OTHER 豁免未实现；A 仍为 PoC/条件准入。v1.20 已补本地正文检索与异步队列第一版，见 §11。

## 11. 本地正文检索入口 + 归档后异步队列（2026-12-27，v1.20）

- 实现：`pilotstd/archive_pdf/b_{settings,queue,worker,search}.py`；`docker/api/{query_aggregate,archive_pdf}.py`；`pilotstd/manager/facade/_archive_pdf_hook.py`（`register_moved_standards` 内入队）；Docker/Win worker 启动钩子；`web/src/components/AggregateLocalPdfHits.vue` + 聚合页接入；配置键进入 `FACTORY_DEFAULTS`；无新增迁移。
- 真实路径验证（临时库 + 冻结副本）：S01/S08/S12/GS-01 经 `enqueue_archived_paths` 入队 4 个 PENDING，worker 真实 RapidOCR 消费；**4/4 COMPLETED/B/INDEXED**、失败 0、源 SHA 不变；41 页中索引 37、OCR 12、空白豁免 4；耗时 78.5s。
- 检索：`企业安全文化` 5 命中（S01）、`热轧带肋钢筋` 5（GS-01）、`公称直径` 13（S12+GS-01）、不存在词 0；本地 PDF 路由 HTTP 200、`inline; filename="S01.pdf"`、`no-store`、返回字节与源一致（1,765,706 bytes）。
- 验证边界（v1.20 当时）：本验证直接调用入队函数，未走完整 `archive_standards` 文件搬移（归档钩子调用有单测）；未写 `file_index` 元数据（命中 standard_number/name/status 为空，元数据 join 由单测覆盖）；未覆盖 Win 聚合入口/FTS/合并排序/队列自动重试/PROCESSING lease；不写真实库/配置/生产。v1.21 已补完整 `archive_standards`→入队→worker→检索/聚合/打开链路与元数据 join 实测，见 §12。
- 产物：`retrieval-queue-result.json`、`retrieval-queue-report.md`、`retrieval-queue-run.log.txt`、`scripts/run_retrieval_queue_validation.py.txt`；方案 v1.20 §5.5、契约 v0.5 §8、任务包 `2026-12-27-archive-pdf-retrieval-queue-task-package.md`。

## 12. 完整归档 → 自动入队 → worker 端到端验证（2026-12-27，v1.21）

- 实现无变化：本批不改产品代码/契约/迁移，只补真实验证与自动化回归；实现仍为 `5707eb97`。
- 方法：临时实例（`C:\Temp\archive-pdf-archive-e2e-20261227`，临时 config/data/library/DB）；真实 `StandardManager.scan_directory` 扫描 4 份冻结样本的 inbox 副本，再走真实 `archive_standards(notify=False, 系统上下文)` 搬移与归档钩子入队；随后真实 `start_queue_worker`（默认 RapidOCR，验证中 poll 0.5s）消费；最后验证本地检索、`/aggregate`、本地 PDF 打开。
- 归档/入队：扫描 4；**moved=4/failed=0**（0.08s）；自动入队 **4 个 PENDING、0 attempt、0 索引行**；4 个 lineage ACTIVE；`file_index` 写入 4 行真实元数据（AQ 9004-2025、GB 1499.2-2024、GB/T 9019-2015、HG/T 20646.4-1999，均“现行”）；inbox 清空。
- worker：**4/4 COMPLETED/B/INDEXED**、失败 0、每作业 attempt=1；41 页索引 37、OCR 12、空白豁免 4、索引字符 24,854；worker 72.03s、端到端 73.89s；目标 SHA 与冻结原件一致，冻结原件未变。
- 检索/接口：`企业安全文化` 5、`热轧带肋钢筋` 5、`公称直径` 13、`管道材料` 5、不存在词 0；命中均带真实元数据与含词片段（证据不落正文片段）、无路径字段；`/aggregate` 200、外部空结果下 `local_pdf_hits=5`；4 个本地 PDF 路由均 200/`application/pdf`/inline/`no-store`/字节一致。
- 回归：新增 `tests/unit/archive_pdf/test_archive_pdf_archive_e2e.py`（真实 OrganizerService + 归档钩子 + 队列消费 + 检索；1 passed）；`tests/unit/archive_pdf` 合计 **95 passed**。
- 验证边界：仍为临时实例；本次走 `notify=False` 批量归档路径（默认路径共用同一钩子调用点，通知发送不在验证范围）；`/aggregate` 外部站点为空替身、未挂真实认证中间件；未覆盖目标部署实例、Win 真实入口、Web 构建产物、FTS、合并排序/高亮、队列自动重试、PROCESSING lease、全量 30 样本、真实库/配置/生产部署；不 push/合并。
- 产物：`archive-e2e-result.json`、`archive-e2e-report.md`、`archive-e2e-run.log.txt`、`scripts/run_archive_queue_e2e_validation.py.txt`；方案 v1.21 §5.6。

## 13. B 全量 30 样本 / 页型豁免评估（2026-12-27，v1.22）

- 性质：评估轮，不改生产代码/schema/契约语义/配置/索引；B 实际行为保持现行规则；候选页型豁免只写证据 JSON，不写 DB/索引。
- 方法：30 份冻结副本（630 页）、阈值 v2 参考页型；每样本独立子进程 + 独立临时 DB 串行调用现有 `index_pdf`；超时 1500s、RSS 2GB、总耗时 3600s 告警/7200s 上限；每样本落检查点；无 worker/队列（v1.21 已单独验证）。
- 实际结果：**30/30 评估完成**（0 超时/0 OOM/0 EVAL_ERROR）；B **28 COMPLETED + 2 PARTIAL**，全部 `result_type=B`；630 页中 `HAS_TEXT=385`、`OCR_REQUIRED=237`、OCR 尝试 237/成功 234/失败 3、空白豁免 8、索引页 **619**、索引字符 **514,226**；S25 p5、S28 p2/p4 为 SCAN 页 `OCR_EMPTY_UNEXPECTED`，对应 S25/S28 `PARTIAL/B/PARTIALLY_INDEXED`。
- 候选：**179 页** = DRAWING 174（S13 23/S14 90/S15 61）+ TABLE 4（S16）+ OTHER 1（S23）+ FORM 0；候选页全部 OCR 成功、全部索引、无 0 行；若假设豁免会移除 **154,890 字符（30.12%）**、索引页 619→440、索引字符 514,226→359,336、OCR 页 237→58，但 3 个 SCAN 失败仍在；候选字符中位 682、最小 112、最大 2,369。
- 结论：**不采纳页型豁免，维持现行 B 行为**；DRAWING/TABLE/OTHER 不豁免，FORM 样本 0 页不结论；无生产页型分类器，参考标签为 PoC 口径；后续若重访需独立任务（分类器 + 标注样本 + 相关性/损失门槛 + FORM 补样）。详见 `b-full-30-samples-report.md`。
- 运行资源：逐样本耗时和 1,266.07s、墙钟 21m07s；最大 S14 461.65s；最大 RSS 919.5MB（S04），未触发超时/OOM；源文件 SHA 全部不变。
- 测试/门禁：新增 `tests/unit/archive_pdf/test_archive_pdf_b_full30_evidence.py` 4 例；`tests/unit/archive_pdf` **99 passed**；所选检索/归档回归 **178 passed**；迁移回归 **141 passed**；`check_all.sh --fast --guards --ci` **exit 0**（仅 2 条既有 LANG 警告）；`git diff --name-only 3c4649b2 -- pilotstd docker web scripts` 为空。
- 产物：`b-full-30-samples-result.json`（395KB，无正文）、`b-full-30-samples-report.md`、`b-full-30-progress-checkpoint.json`、`b-full-30-preflight.json`、`b-full-30-run.log.txt`、`scripts/run_b_full30_exemption_eval.py.txt`；方案 v1.22 §5.7、契约 v0.6 验证记录、B 任务包 v0.2 §7、执行边界 v1.2。
