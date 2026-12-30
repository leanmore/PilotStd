# B 通道第一实现切片 · 真实只读试跑（2026-12-27）

> 范围：冻结 A_POC 12 样本（89 页）+ guard 5（3 签名/2 加密，252 页）；临时库 + 真实 RapidOCR/ONNX；原文件只读、逐项 SHA 复核；不写真实库/配置/生产。

## 1. 方法与配置

- 入口：`pilotstd/archive_pdf/b_channel.py::index_pdf`；临时库 `C:\Temp\archive-pdf-b-slice-20261227\b-slice.db`（schema v101 自动迁移）；样本/guard 为 `C:\Temp\archive-pdf-poc-20261227` 的冻结副本。
- 配置快照：`config_snapshot_hash=dfeda4fb8c2fe7dca7b6112fdcae67e71f3382c5970bd64933e2c3ec49c19bbf`；`index_version=b-text-v1:dfeda4fb8c2fe7dc`；`ocr_dpi=200`、`ocr_max_side=2400`、`ocr_max_pages=200`、`min_ocr_score=0.5`；其余阈值与阈值 v2 同口径（见 result JSON `config`）。
- 逐项记录 job/attempt/页结果/索引与源 SHA；脚本 `scripts/run_b_slice.py.txt`；运行输出 `b-channel-slice-run.log.txt`（pypdf 解析告警与进度，不含 OCR 正文）。
- 本切片口径：不做 DRAWING/TABLE/FORM/OTHER 页型豁免；首页低文字非空白页仍 OCR（封面不豁免）；仅空白页 `EXEMPT/blank_page`；非空白 OCR 0 行失败；仅允许提取、无打印位时只索引已有文字层（真实 guard 均允许渲染）。

## 2. 汇总

| 组 | 样本 | 页 | 已索引 | OCR 页 | 空白豁免 | 失败 | 索引字符 | 耗时(s) | 源 SHA 不变 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| A_POC 12 | 12 | 89 | 86 | 53 | 3 | 0 | 64,231 | 371.2 | True |
| guard 5 | 5 | 252 | 240 | 11 | 12 | 0 | 272,601 | 50.7 | True |
| 合计 | 17 | 341 | 326 | 64 | 15 | 0 | 336,832 | 421.9 | True |

- 状态：A_POC 12/12 COMPLETED、guard 5/5 COMPLETED；全部 `result_type=B`、`index_state=INDEXED`、`failure_code=None`；全部源文件前后 SHA-256 一致。
- 总墙钟耗时：422.1s（OCR 64 页，约 6.6s/OCR 页，含引擎加载与其他页抽取）。

## 3. A_POC 12 逐样本

| ID | 页 | 已索引 | OCR | 空白豁免 | 失败 | 索引字符 | 状态 | 耗时(s) |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| S01 | 7 | 7 | 7 | 0 | 0 | 4,878 | COMPLETED/INDEXED | 50.6 |
| S02 | 8 | 8 | 8 | 0 | 0 | 4,221 | COMPLETED/INDEXED | 49.9 |
| S03 | 9 | 9 | 9 | 0 | 0 | 6,521 | COMPLETED/INDEXED | 67.2 |
| S04 | 8 | 8 | 8 | 0 | 0 | 5,848 | COMPLETED/INDEXED | 64.2 |
| S05 | 8 | 8 | 8 | 0 | 0 | 6,723 | COMPLETED/INDEXED | 70.1 |
| S06 | 8 | 8 | 8 | 0 | 0 | 11,253 | COMPLETED/INDEXED | 49.5 |
| S07 | 6 | 4 | 0 | 2 | 0 | 2,039 | COMPLETED/INDEXED | 0.2 |
| S08 | 5 | 5 | 0 | 0 | 0 | 1,738 | COMPLETED/INDEXED | 0.1 |
| S09 | 10 | 9 | 0 | 1 | 0 | 11,205 | COMPLETED/INDEXED | 0.8 |
| S10 | 9 | 9 | 0 | 0 | 0 | 4,409 | COMPLETED/INDEXED | 0.2 |
| S11 | 5 | 5 | 0 | 0 | 0 | 3,223 | COMPLETED/INDEXED | 0.2 |
| S12 | 6 | 6 | 5 | 0 | 0 | 2,173 | COMPLETED/INDEXED | 18.2 |

- S01–S06 纯扫描：48 页全部 OCR/入索引（含 6 个扫描封面；按 B 搜索优先口径封面不豁免）。
- S07/S09：3 个空白页 `OTHER+EXEMPT+blank_page`；其余页有文字层直接索引。
- S08/S10/S11：已有文字层直接索引，无 OCR。
- S12：6 页中 1 页 HAS_TEXT、5 页因 B 的 PDFium 正文行统计（有效字符 3–27、覆盖率 0.01%–0.68%）进入 OCR，全部成功；与 v2 manifest 的 low_text_pages=[] 不同，见 §5 差异。

## 4. guard 5 逐项

| ID | 类型 | 页 | 已索引 | OCR | 空白豁免 | 失败 | 索引字符 | 签名/加密检测 | 权限/渲染 | 状态 | 耗时(s) |
|---|---|---:|---:|---:|---:|---:|---:|---|---|---|---:|
| GS-01 | signed | 23 | 19 | 0 | 4 | 0 | 16,065 | 签名=True 加密=False | 权限=None 渲染=True | COMPLETED/INDEXED | 0.5 |
| GS-02 | signed | 23 | 20 | 0 | 3 | 0 | 31,974 | 签名=True 加密=False | 权限=None 渲染=True | COMPLETED/INDEXED | 2.1 |
| GS-03 | signed | 23 | 18 | 0 | 5 | 0 | 34,700 | 签名=True 加密=False | 权限=None 渲染=True | COMPLETED/INDEXED | 2.8 |
| GE-01 | encrypted | 173 | 173 | 11 | 0 | 0 | 181,628 | 签名=False 加密=True | 权限=4294967236 渲染=True | COMPLETED/INDEXED | 45.2 |
| GE-02 | encrypted | 10 | 10 | 0 | 0 | 0 | 8,234 | 签名=False 加密=True | 权限=4294965956 渲染=True | COMPLETED/INDEXED | 0.1 |

- GS-01/02/03（签名）：23 页，索引 19/20/18，空白豁免 4/3/5，OCR 0；原文件 SHA 不变；全部走 B 只读。
- GE-01/02（加密）：空用户口令可读且权限允许提取/渲染；173/10 页全部索引；GE-01 有 11 个低文字页 OCR；SHA 不变。
- 真实 guard 样本未覆盖“需口令/禁提取/仅提取禁渲染/部分失败”；这些由单元测试夹具覆盖。

## 5. 与阈值 v2/A_POC 的差异

- A_POC 阈值 v2：HAS_TEXT 38 / OCR_REQUIRED 42 / EXEMPT 6（封面）/ EXEMPT_BLANK 3。B 最终：索引 86（全部非空白页）、OCR 53、空白豁免 3、失败 0。
- 多出的 OCR = 6 个扫描封面（B 不沿用 A 的封面豁免） + S12 5 个低文字页（B 用 PDFium 文本行/覆盖率；v2 用 PyMuPDF+manifest 口径判为 HAS_TEXT）。B 均 OCR 成功并索引；这是 B 的搜索优先口径，不改 A PoC 结论。
- B 首切片不做 DRAWING/TABLE/FORM/OTHER 豁免；本批 A_POC 未出现需豁免的图纸/表格样本（全部为纯扫描/混合/原生文本），因此真实差异只表现为封面与 S12；DRAWING/表格页的 OCR 成本需在 30 样本后续验证/页型规则评审时评估。

## 6. 结论与边界

- **结论**：B 通道第一实现切片在冻结 A_POC + guard 上真实只读跑通：17/17 COMPLETED、失败 0、全部源 SHA 不变；有文字层/扫描（含封面）页均得到文本索引；签名/加密 guard 正确路由；空白页豁免；无 A 结果。
- **未验证/未做**：真实需口令/禁提取/仅提取禁渲染/部分失败样本（单测覆盖）；30 样本全量（尤其 DRAWING/TABLE）；检索接入、归档后异步队列/调度、进行中 lease 恢复、历史回填、A 生产写入器、真实库/配置/生产部署；guard 标记/BLANK 页型未落 DB 列；不 push/合并。
- 产物：`b-channel-slice-result.json`（逐项 SHA/状态/计数/guard/配置）、本报告、`b-channel-slice-run.log.txt`、`scripts/run_b_slice.py.txt`。
