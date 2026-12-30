# 字体子集化 · 完整 A_POC 验证（2026-12-27）

> 同一冻结 A_POC 12 PDF/89 页（8 个实际转换/50 页）；仅临时 venv PyMuPDF；未改生产依赖/库/配置；**SimHei 授权仍待确认（C 未关闭）**。

## 做法
- 在 A PoC run2 baseline 插入逻辑基础上，增量保存前调用 `doc.subset_fonts()`，再 `save(incremental=True, encryption=PDF_ENCRYPT_KEEP)`。
- 对照 `a-poc-result.json`（全嵌入）；子集结果 `font-subset-result.json`；字体 SimHei（技术验证；生产应评估 OFL Noto/思源黑体等）。

## 体积对比
| ID | 全嵌入输出 | 全嵌入增长 | 子集输出 | 子集增长 | 子集字体 |
|---|---:|---:|---:|---:|---|
| S01 | 11,569,746 | +9,804,040 | 2,136,991 | +371,285 | YESVFT+SimHei Regular |
| S02 | 11,572,712 | +9,798,818 | 2,108,189 | +334,295 | DNDMPV+SimHei Regular |
| S03 | 12,167,824 | +9,823,801 | 2,732,763 | +388,740 | QLSHVN+SimHei Regular |
| S04 | 18,819,327 | +9,834,619 | 9,382,390 | +397,682 | QNXANC+SimHei Regular |
| S05 | 10,365,033 | +9,840,290 | 951,285 | +426,542 | LHBPLQ+SimHei Regular |
| S06 | 12,107,910 | +10,112,344 | 2,527,883 | +532,317 | GVIMUR+SimHei Regular |
| S08 | 9,867,576 | +9,753,308 | 245,955 | +131,687 | TPXOHT+SimHei Regular |
| S10 | 10,224,965 | +9,753,130 | 602,805 | +130,970 | DLHLVU+SimHei Regular |

- 合计：全嵌入 96,695,093 bytes → 子集 20,688,261 bytes；增长 78,720,350 → 2,713,518 bytes。
- 单文件增长：**+9.75–10.11MB → +0.13–0.53MB**（约 97%–98% 降幅）；子集字体名 `XXXXXX+SimHei Regular`。

## 功能验证（子集）
| 项 | 结果 |
|---|---|
| 总体 | **PASS**（8 PASS + 2 NOOP + 2 NOOP_OCR_EMPTY；guard 5/5 PASS） |
| 前缀/截断 | 8/8：前缀字节相等、截断 SHA 与原件一致 |
| 页数/打开 | 8/8 一致、可打开 |
| 600 DPI 视觉 | 8/8 转换样本 0 坏页、最大差异 0.0；S05 8 页 600 DPI 分块 |
| copy/search | 8/8：149/149、149/149（每页前3行抽样）；0 U+FFFD |
| 选中位置 | 8/8 几何对齐（与 baseline 一致：avg IoU 0.303–0.765）；子集不改变坐标 |
| 字体嵌入 | 8/8 true；`XXXXXX+SimHei Regular`；非 Helvetica 占位 |
| fit_fail | 0 |
| guard | 3 签名+2 加密全部 B/跳过；A attempts=0；SHA 前后不变 |

## 结论/边界
- 技术上，`subset_fonts()` + 增量保存可有效控制体积，同时保留前缀/截断、视觉、复制、搜索、选中、字体嵌入；**建议生产优先 B（子集化）**，而不是默认接受 +10MB/文件。
- 仅验证 PyMuPDF + SimHei + 8 个转换样本；未验证 OFL 字体、`fill_width + subset` 组合、全 30 样本、其他渲染器。
- **C 授权仍为硬前提**：SimHei 未经确认不得进生产；换 OFL 字体后须重复本验证；PyMuPDF 不进生产依赖；A 未启用。

> **2026-12-27 项目决策注记**：项目为个人开发者非商用项目、未来不商用；SimHei 个人非商用使用无需正式授权，**字体授权项已正式关闭，不再作为风险/gate**；不再更换字体。原报告中“授权待确认/硬前提”等提示以本注记为准。
