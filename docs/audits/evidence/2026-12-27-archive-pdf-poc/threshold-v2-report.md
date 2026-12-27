# 阈值原型 v2 · body_text_line_union_v2（2026-12-27）

> 同一冻结 30 PDF/630 页；未改样本/生产配置/DB；v1 结果保留。

## 变化

- v1 `blocks_bbox_sum_v1`：文本块 bbox 面积和，未扣重叠/页眉页脚。
- v2 `body_text_line_union_v2`：去页码、重复短行（≥max(3,ceil(pages*0.5))页）、页眉/页脚 5% 带；**正文行 bbox 并集（扣重叠）/页面面积**。
- `EXEMPT_BLANK`：有效字符<10 且 72DPI 非白像素比例≤0.001；空白页单独豁免；非空白 OCR 0 行不得自动豁免。

## v1 vs v2

| 判定 | v1 | v2 |
|---|---:|---:|
| HAS_TEXT | 391 | 390 |
| EXEMPT | 184 | 185 |
| OCR_REQUIRED | 55 | 47 |
| EXEMPT_BLANK | 0（未单列） | 8 |

- 变化页：9（8 个 EXEMPT_BLANK：S07 p2/p4、S09 p2、S19 p2/6/24、S20 p2/6；S18 p2 TABLE：v1 3.30%→v2 0.396% → EXEMPT）；低文字<50 仍 272。

## v2 分页型
| 页型 | 页数 | 低文字 | EXEMPT | EXEMPT_BLANK | OCR_REQUIRED |
|---|---:|---:|---:|---:|---:|
| COVER | 21 | 9 | 6 | 0 | 0 |
| SCAN | 45 | 45 | 0 | 0 | 45 |
| BLANK | 8 | 8 | 0 | 8 | 0 |
| TEXT | 288 | 0 | 0 | 0 | 0 |
| DRAWING | 174 | 174 | 174 | 0 | 0 |
| TABLE | 19 | 5 | 5 | 0 | 0 |
| MIXED | 5 | 5 | 0 | 0 | 2 |
| OTHER | 70 | 26 | 0 | 0 | 0 |

## 发现

- 空白页：8 页识别为 BLANK/EXEMPT_BLANK（A_POC 中 S07 p2/p4、S09 p2；200 DPI 非白像素均为 0），OCR_REQUIRED 55→47。
- TABLE：低文字 5 页全部 EXEMPT（v1 为 4）；S18 p2 纠正。
- **OTHER 26 个低文字页仍为 HAS_TEXT**（正文行并集覆盖约1.5–4%，有效字符 3–47）：它们是低文字量课件，非 OCR 失败；是否统一豁免需业务/下一轮规则决定。
- DRAWING 174 全 EXEMPT；SCAN 45（排除空白）全 OCR_REQUIRED；COVER 21 中 6 EXEMPT。
- 覆盖率算法仍只做行 bbox 并集，未细分表格线/多栏/图块；v2 仍为候选口径，未写生产配置。

## 结论
- 采纳 `EXEMPT_BLANK`/`blank_page` 与 `EXEMPT` 的原因分离；空白页不计入可搜索目标分子/分母，单独统计。
- 建议保留字符阈值 50、覆盖率≥1% 为候选；OTHER 与覆盖率算法下一轮再评审；v2 结果只用于阈值配置评审。
