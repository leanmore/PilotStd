# Task 0 OCR 复用可行性记录

- 样本：`tests/fixtures/compliance/policies/scan_probe.pdf`（无文本层 PDF，570 bytes）。
- 实测：`parse_policy("scan_probe.pdf", ...)` → `parse_status=unverifiable`、`error_code=no_text_or_clauses`、`clauses=[]`；`parse_attachment_text` 返回空文本（`text_len=0`），未触发 OCR。
- 现有 OCR 复用可行性（扫描件准确率、表格/公章/条款结构恢复、逐字引文是否可保证、耗时/费用、密钥/预算）**未验证**；本批未联网也未调用任何真实 OCR。
- P4 MVP 决策：扫描件只标 `unverifiable`/解析失败，不造条款；不得因“有 OCR 服务”就默认放行。验证通过并经审后再另案启用。
- 验收锁：`tests/unit/compliance/test_p4_input.py::test_scanned_pdf_and_corrupt_docx_no_fabricated_clauses`。

## 2026-12-23 T2 另案更新

- 用户任务包 V1 · T2 已按“验证通过并经审后再另案启用”执行：制度扫描件 OCR 接通（质量门通过：结构 6/6、引文逐字 6/6、干扰 0、2 页中位 11.74s ≤30s）；证据见 `docs/audits/evidence/2026-12-23-legal-p5-ocr/README.md`，使用说明 `docs/onboarding/33-legal-compliance-usage.md` §3.1。
- 本文件上文为 P4 Task0 历史记录（当时未启用 OCR）；T2 仅覆盖其合成 300dpi 样例质量门范围；真实多样扫描/金集/Win 本地（待 T1）仍挂账，不改变“未验证不写成已验证”的口径。

