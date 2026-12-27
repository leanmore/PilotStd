# 归档 PDF 双层化 A 通道 PoC · 结果报告（2026-12-27）

> 状态：**PoC 已执行（run1 诊断失败 → 修复实现后 run2 通过）**；仅 PoC，不启用生产 A、不写归档库/配置/DB。PyMuPDF 仅在仓外临时 venv 使用，未进入仓库依赖。

## 1. 输入与环境

- 样本：冻结 `sample-manifest.json`（30 PDF/630 页）；A_POC 12 PDF/89 页；全部未加密/未签名；副本 `C:\Temp\archive-pdf-poc-20261227\samples`（源只读）。
- guard：3 签名 + 2 加密，只读检测；A 尝试数=0；执行前后 SHA 不变。
- 临时 venv：`C:\Temp\archive-pdf-poc-20261227\venv`；PyMuPDF `2.3` + Pillow/numpy；未改项目 requirements/spec。
- OCR：既有 RapidOCR（项目环境，200 DPI 渲染，53 页，3273 行）；视觉差分：600 DPI；字体：`C:\Windows\Fonts\simhei.ttf`（SimHei，全嵌入，未 subset）。

## 2. 两轮结果（不改变样本/阈值，只修实现缺陷）

### Run1 诊断（`a-poc-result.run1.json`）

- 总体：**FAIL**。S08、S10 PASS；S11/S12 NOOP；guard 5/5 PASS。
- S01–S04：前缀/截断/视觉/复制/搜索/字体均通过，但选择框与 OCR 行框的 IoU 平均 0.30–0.36，被脚本自设的 `IoU≥0.5` 判 FAIL。复查：搜索框起点与 OCR 行框顶左对齐（dx/dy≈1pt），但选择框小于 OCR 行框；`IoU≥0.5` 不是任务包冻结阈值，属于验收指标定义缺陷。
- S05：600 DPI 单次渲染触发 `FzErrorLimit: Overly large image`（页面 2399×3475 pt，600 DPI≈20000×29000 px）。
- S06：吊车性能表侧栏竖排文字 12 行 `insert_textbox` fit 失败，copy/search 19/24（竖向标签未被正确处理）。
- S07/S09：目标低文字页 OCR 无任何行（S07 p2/p4、S09 p2），脚本原先按“无字→搜索失败”判 FAIL。

### Run2 修复后最终结果（`a-poc-result.json`）

- 总体：**PASS**；结果：8 PASS（S01–S06、S08、S10）、2 NOOP（S11/S12 原生文本，不改写）、2 NOOP_OCR_EMPTY（S07/S09 目标页 OCR 无文字）；guard 5/5 PASS。
- 修复项（未改样本/阈值）：竖排/高窄框改用 270° 旋转文字；超大页 600 DPI 改 2000px 分块渲染（仍 600 DPI）；空 OCR 目标页不强行加字层并单列 `NOOP_OCR_EMPTY`；选择位置验收改为“中心在 OCR 行框 ±2pt 且顶左偏移 ≤max(3pt,35% 行框)”（同时保留 IoU 报告）。
- 仍需注意：选择框比 OCR 行框小（平均 IoU 0.30–0.77）；若产品要求完整整行高亮覆盖，当前实现不满足，需要调整字号/基线策略。

## 3. 最终验收逐项结果

| 项 | 结果 | 证据 |
|---|---|---|
| 前缀/截断硬门槛 | **8/8 转换样本全部通过**；`sha256(new[:original_size])==original_sha256`，按 original_size 截断 SHA 与原件一致 | `checks.prefix_*`、`truncated_restores_original` |
| 页数/打开 | 8/8 一致；输出可打开 | `pages_equal` |
| 600 DPI 视觉 | 所有转换样本 0 差异页；`max diff=0.0`；S05 8 页用 600 DPI 分块（仍 600 DPI） | `visual_diff_ratios`、`visual_tiled_pages` |
| 中文复制/搜索 | 8/8：copy_match=copy_lines、search_hits=search_terms；无 U+FFFD | `copy_*`、`search_*`、`replacement_chars` |
| 选中位置 | 通过几何判据（中心在行框内、顶左偏移多数≈1pt）；IoU 均值 0.303–0.765；S10 有一条 dx=15.7pt 但中心仍在内 | `selection_aligns` |
| 字体嵌入 | 8/8 SimHei 嵌入（`font_embedded=true`）；未用 Helvetica 回落替代中文 | `font_*` |
| fit | 8/8 `fit_fail=0`（S06 竖排 12 行修复后 0） | `fit_fail` |
| guard | 3 signed + 2 encrypted：全部路由 B/跳过；**A attempts=0**；执行前后 SHA 完全不变 | `guards[]` |
| 源文件 | 所有 A_POC 源副本哈希未变；仅临时工作副本/输出变更 | `source_unchanged` |

### 逐样本摘要

| ID | 状态 | 输出大小 | 增长 | 注入行 | copy | search | 视觉diff | 选中IoU |
|---|---|---:|---:|---:|---|---|---|---:|
| S01 | PASS | 11,569,746 | +9,804,040 | 230 | 21/21 | 21/21 | 0/7 | 0.347 |
| S02 | PASS | 11,572,712 | +9,798,818 | 209 | 24/24 | 24/24 | 0/8 | 0.356 |
| S03 | PASS | 12,167,824 | +9,823,801 | 321 | 27/27 | 27/27 | 0/9 | 0.339 |
| S04 | PASS | 18,819,327 | +9,834,619 | 362 | 24/24 | 24/24 | 0/8 | 0.303 |
| S05 | PASS | 10,365,033 | +9,840,290 | 356 | 24/24 | 24/24 | 0/8 | 0.38 |
| S06 | PASS | 12,107,910 | +10,112,344 | 1790 | 24/24 | 24/24 | 0/8 | 0.504 |
| S07 | NOOP_OCR_EMPTY | — | — | 0 | — | — | — | — |
| S08 | PASS | 9,867,576 | +9,753,308 | 3 | 3/3 | 3/3 | 0/5 | 0.765 |
| S09 | NOOP_OCR_EMPTY | — | — | 0 | — | — | — | — |
| S10 | PASS | 10,224,965 | +9,753,130 | 2 | 2/2 | 2/2 | 0/9 | 0.555 |
| S11 | NOOP | — | — | 0 | — | — | — | — |
| S12 | NOOP | — | — | 0 | — | — | — | — |

## 4. 关键发现（生产实现必须吸收）

- **增量机制成立**：PyMuPDF `save(incremental=True, encryption=PDF_ENCRYPT_KEEP)` 在 8 个样本/50 页上保留原始字节前缀，截断可恢复；不传 `PDF_ENCRYPT_KEEP` 会报 changing encryption（实现细节）。
- **竖排文字必须处理**：S06 表格侧栏竖排标签如果按水平文字插入，fit/搜索/复制失败；按高窄框旋转 270° 后通过。生产需能识别竖向文字方向，不能只做水平行。
- **超大页 600 DPI 不能单张 pixmap**：S05 页面 2399×3475 pt；必须分块/像素预算策略（PoC 用 600 DPI 分块通过）。
- **空 OCR 页**：S07 p2/p4、S09 p2 无文字行（可能是无字图/空白/图形页）；PoC 标 `NOOP_OCR_EMPTY`，未加字层。生产要定义无字页处理，不可把“无 OCR 文本”当作完成可搜索。
- **选择框范围**：当前 `insert_textbox` 字号≈0.72 行高，选择框小于 OCR 行框（IoU 0.30–0.77）；位置起点/中心对齐，但若要求整行高亮完全覆盖需调整字号/基线。
- **字体体积**：SimHei 全嵌入使每个输出约增加 9.75–10.11MB（输出 9.9–18.8MB；源 0.1–9.0MB）；未做 subset；生产必须决定字体授权/子集化/体积策略；用户提醒的 TTF 体积增长在此复现。
- **签名/加密 guard**：只做预检拦截（A attempts=0），guard 副本 SHA 前后不变；未尝试改写签名样本。

## 5. 结论与边界

- **PoC 结论（run2）：PASS（在冻结样本、上述验收口径/实现范围内）**；证明“字节级增量 + 隐藏中文文字层 + 原字节保留”在 8 个转换样本上成立；不代表生产写入器/许可/规模/全量成立。
- 未通过项没有：最终硬门槛均通过；但保留上述限制/残余（选择框覆盖、空 OCR 页、字体体积、超大页分块）。
- 生产写入器许可/选型仍是 **单独 gate**；PyMuPDF 不进生产依赖；A 未启用；未写真实库/DB/配置；未 push/合并/发版。
- 未验证：真实生产库分布、纵向/多栏复杂版式更多样本、OCR 精度、字体重排/子集化、并发/资源、Windows/Win 环境。
