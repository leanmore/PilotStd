# P4 Task 0 证据（2026-12-23）

> 状态：Task 0 已交付；**未获得用户制度金集**，无真实 OCR 验证，无真实在线/云端调用。P4 MVP 按已批口径继续：无金集 → 质量标 `unverified`。

## 1. 制度样例（T0-1）

离线生成的公开-safe 样件位于 `tests/fixtures/compliance/policies/`（非真实公司制度）：

| 文件 | 用途 | 解析结果 |
|---|---|---|
| `sample_policy.docx` | 章/条制度样例（3 条款） | parsed，3 条 |
| `sample_policy.pdf` | 带文本层 PDF（2 个 Article） | parsed，1 条（英文无“第 X 条”结构，按既有全文兜底） |
| `sample_policy.txt` | 1.1/1.2/2.1 编号树 | parsed，3 条 |
| `scan_probe.pdf` | 无文本层扫描负例 | unverifiable，0 条（不造条款） |

实测哈希/解析状态见 [task0-probe.json](task0-probe.json)（`task0-probe.json` 由真实 `parse_policy` 生成，未联网）。

## 2. 标注金集（T0-2）

- **当前状态：missing（未提供）**。模板见 `tests/fixtures/compliance/gold_set/template.json`（`compliance_gold_set_v1`）；模板不是金集。
- 金集最低要求：每份制度**全部条款**、`expected_issue` 正反例齐全、issue_type/basis_ref/quote、标注人+复核人+版本；否则召回分母不全。
- 计算口径：`recall=TP/(TP+FN)`、`FP/(TP+FP)` 误报率（precision=`TP/(TP+FP)`），目标 ≥80% / ≤20% 仅待验证；**无金集一律 `quality.recall/precision/false_positive_rate = "unverified"`**，不得写达标。
- 合成 fixture 仅用于功能测试，不冒充用户金集。

## 3. OCR 复用可行性（T0-3）

- 复核现有公告侧 `_attachment_parser.parse_attachment_text` 对 `scan_probe.pdf`（无文本层）实测：`text_len=0`（见 `task0-probe.json` 的 `announcement_attachment_parser_on_scan`）；未调用任何付费 OCR provider。
- 结论：**P4 MVP 不启用 OCR**；扫描 PDF/图片只标 `parse_status=unverifiable`，`clause_count=0`、不创建条款/不建虚假 item；解析失败/扫描件不可 `completed`。
- OCR 复用可行性（准确率、表格/公章/页码结构、逐字引文可靠性、凭据/成本/预算）仍为**未验证**；验证通过并经审后另案开启。详见 [ocr.md](ocr.md)。

## 4. 标准 adoption basis 取证来源（T0-4）

- 现有 `resolve_standard_scope` 允许 5 类 `adoption_basis`：`law_reference`、`mandatory_standard_reference`、`enterprise_declaration`、`contract`、`enterprise_document`；必须同时有非空 `adoption_evidence`，否则推荐性标准被 gate 拒绝。
- Task 0 只读核对代码与方案，**未联网验证任何真实企业声明/合同/法规引用样本**；P4 不内置任何标准全文/URL/adoption 来源，不自动放行；需由 `StandardBasisProvider` 显式提供官方全文+URL+scope 证据，或用户提供 adoption 证据。详见 [adoption-basis.md](adoption-basis.md)。

## 5. 结论与挂账

- Task 0 完成的是：样例、模板、探测证据、来源口径与未验证清单。
- 未完成/未验证：真实用户制度金集、真实 OCR 准确率、真实标准 adoption 取证来源与在线适配器可用性、真实云端/Ollama 质量。以上均不得写成已验证；P4 收口证据按此如实挂账。
