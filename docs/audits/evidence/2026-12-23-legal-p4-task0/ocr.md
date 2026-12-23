# Task 0 OCR 复用可行性记录

- 样本：`tests/fixtures/compliance/policies/scan_probe.pdf`（无文本层 PDF，570 bytes）。
- 实测：`parse_policy("scan_probe.pdf", ...)` → `parse_status=unverifiable`、`error_code=no_text_or_clauses`、`clauses=[]`；`parse_attachment_text` 返回空文本（`text_len=0`），未触发 OCR。
- 现有 OCR 复用可行性（扫描件准确率、表格/公章/条款结构恢复、逐字引文是否可保证、耗时/费用、密钥/预算）**未验证**；本批未联网也未调用任何真实 OCR。
- P4 MVP 决策：扫描件只标 `unverifiable`/解析失败，不造条款；不得因“有 OCR 服务”就默认放行。验证通过并经审后再另案启用。
- 验收锁：`tests/unit/compliance/test_p4_input.py::test_scanned_pdf_and_corrupt_docx_no_fabricated_clauses`。
