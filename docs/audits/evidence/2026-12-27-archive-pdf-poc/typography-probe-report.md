# 排版调参探针 · 选择框覆盖（2026-12-27）

> 同一冻结 A_POC 8 个实际转换样本/50 页；未改样本/阈值/schema；仅临时 venv PyMuPDF；不覆盖正式 A PoC run2 结果。

## 策略对比
| 策略 | fit_fail | copy | search | IoU均值 | IoU中位 | IoU最小–最大 | 全位置对齐 | 600DPI视觉 |
|---|---:|---|---|---:|---:|---|---|---|
| baseline_072 | 0 | 149/149 | 149/149 | 0.383 | 0.38 | 0.081–0.972 | True | 未跑 |
| height_090 | 5 | 145/149 | 145/149 | 0.536 | 0.55 | 0.081–0.972 | True | 未跑 |
| height_100 | 23 | 144/149 | 144/149 | 0.595 | 0.622 | 0.081–0.972 | True | 未跑 |
| fill_width | 0 | 149/149 | 149/149 | 0.564 | 0.58 | 0.081–0.972 | False | 0差异/0坏页 |
| fill_width_align | 0 | 149/149 | 149/149 | 0.564 | 0.58 | 0.081–0.972 | False | 未跑 |
| autofit_max | 2637 | 46/149 | 46/149 | 0.472 | 0.483 | 0.0–0.972 | False | 未跑 |

## 发现

- baseline_072：平均 0.383 / 中位 0.38；fit/copy/search 全过；位置对齐。
- **fill_width（按行框宽/高与有效字数自适应字号）**：平均 **0.564** / 中位 **0.58**（平均 +47%、中位 +53%）；fit_fail=0；copy/search 149/149；600 DPI 全页视觉差异 0.0；148/149 几何对齐，1 个竖排例外（S06 p7 dx=7.1pt，中心仍在内；阈值 0.35w=7.07pt）。
- height_090：均值 0.536，但 fit_fail 5、copy/search 145/149 → 不可接受。
- height_100：均值 0.595，但 fit_fail 23、copy/search 144/149 → 不可接受。
- autofit_max：fit_fail 2637、copy/search 46/149 → 不可接受。
- fill_width_align（竖排 rect 左移）与 fill_width 相同，未改善那 1 个例外。

## 当前能达到的效果/残余

- 技术最优可用 = `fill_width`：中位 IoU 0.38→0.58；**仍未达到 0.7 的整行覆盖目标**；若产品要求整行，需继续研究水平缩放/字体度量/基线等；若接受部分高亮，当前可进下一步。
- 视觉差异 0.0（600 DPI，8 样本；S05 8 页 600 DPI 分块）；copy/search/fit 无退化。
- 未组合 `fill_width + subset_fonts`；建议作为生产候选组合复验。
- 调参记录：方案/脚本 `scripts/typography_probe.py.txt`；结果 `typography-probe-result.json`、`typography-fill-width-visual.json`；产品需最终确认部分高亮可接受性。
