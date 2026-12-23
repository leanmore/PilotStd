# 法规合规 T2 · 制度扫描件 OCR 接通质量证据（2026-12-23）

> 分支：`feat/legal-p5-entry`（基于 P5 `438642c9`；不合并 main、不 tag、不 Release、不写生产/不开调度）。
> 结论：**质量门通过 → 制度扫描 PDF 在显式 OCR 配置下接通公告域 OCR（本地依赖可用时本地优先；云端按既有 `ocr.*` 配置与回退）。** 这是 P4 Task 0 所留“验证通过并经审后再另案启用”的另案；未接通范围/未验证边界见 §5。
> 关联：P4 Task 0 [ocr.md](../2026-12-23-legal-p4-task0/ocr.md)；使用说明 [33-legal-compliance-usage.md](../../../onboarding/33-legal-compliance-usage.md)。

## 1. 实测样本与可复现性

- 样例：`tests/fixtures/compliance/policies/scan_policy_sample.pdf`（680,444 bytes，SHA256 `5655540d9cb3ac4b68aab105fe2204e3ab8c2e5a15fe0ac4b515a63f5ad6dab5`，2 页，300dpi 图像型 PDF，**无文本层**）。
- 生成脚本：`tests/fixtures/compliance/policies/generate_scan_policy_sample.py`（Windows SimSun/SimHei；合成“××公司安全生产管理制度”，6 条；含页眉、页脚、页码、附表表格、红色公章；无真实公司数据）。
- 实测脚本：`run_ocr_benchmark.py`（真实 `create_ocr_provider`/`LocalOcrProvider`/`_ocr_pdf` + `parse_policy` + `ComplianceService.upload_policy`；临时模型/DB；不联网）。
- 原始输出：`ocr-metrics.json`（全指标）、`ocr-raw.md`（原始 OCR）、`ocr-cleaned.md`（清理后主文）、`red-phase.md`（改测试后旧实现失败）、`green-phase.md`（实现后 18 passed）。
- 运行命令：`python docs/audits/evidence/2026-12-23-legal-p5-ocr/run_ocr_benchmark.py`（本机 `D:\PilotStd\.venv\Scripts\python.exe`；`PYTHONIOENCODING=utf-8`）。

## 2. 质量门结果（全过）

| 门 | 指标 | 实测 | 门槛/口径 | 结果 |
|---|---|---|---|---|
| G1 条款结构 | 期望 6 条 / 恢复 6 条 `第一条`…`第六条`（顺序一致、假条款头 0） | **6/6 = 100%**；false headers=0 | 必须 100%（结构错会错配依据） | ✅ |
| G2 引文逐字性 | 期望条款句在 OCR 条款文本中按**既有** `normalize_quote_text`（仅折叠空白，不删标点/不做字符级或模糊替换）逐字命中 | **6/6 = 100%**（错字“隐惠”/错标点不被接受） | 必须 100%；不放松 P4 硬校验 | ✅ |
| G3 表格/公章/页眉页脚 | 原始 OCR 识别到页眉（`公司文件`）、页脚（`共2页`）、表格（`检查项目`）、公章（`管理专用`；章被误识为“事”）；清理后条款中干扰 token = **0**；表格/公章未成为条款 | 0 污染；6 条款；附表边界截断 14 行；移除 5 行页眉/页脚 | 条款内零干扰；表格/公章不得成为条款 | ✅ |
| G4 单份耗时 | 2 页 A4、300dpi、本机 CPU 本地 OCR；2 次实测 | `[11.668s, 11.819s]`，中位 **11.74s**（含原始 OCR 实测 12.04s） | ≤30s（交互上传；留约 2–3x 余量） | ✅ |
| G5 结果状态 | `parse_status=parsed`、`error_code=""`、6 条款入库（服务冒烟 `policy_clause=6`） | 6 条 | parsed 且入库 | ✅ |

> 结论依据：G1/G2 100% 且零干扰/零假头 + 耗时 11.74s ≤30s → `quality_gate.passed=true`（见 `ocr-metrics.json`）。**阈值没有 P4 既有数字，本批采用保守明确门槛并写明依据；不是为绿放宽。**
> 引文口径：**未改** `reviewer.py` 的 `normalize_quote_text`/`p4_quote_policy_not_verbatim`；quote 必须逐字子串（仅空白折叠）。OCR 文本即制度正文的识别结果，不把 OCR 猜测或模糊纠错写回条款；G2 证明本样例 6 句在 OCR 文本中可逐字支撑。

## 3. 实现与接入点

- 新增 `pilotstd/compliance/policy_ocr.py`：从既有 `ocr.*` 配置构造公告域 provider（`create_ocr_provider`，沿用 provider/回退/预算计数语义），调用公告域 `_ocr_pdf`；默认 300dpi / max_side 4000（制度小字保标点；可用 `ocr.local_scale`/`ocr.local_max_side` 覆盖，不新增设置键）；**超时 120s** 线程等待 + 异常/超时/空文本/不可用收敛短码；清理页眉/页脚/重复短行，在 `附表/附件/附录` 边界截断；不联网、不下载模型（模型随 RapidOCR wheel）。
- `policy_parser.parse_policy(..., ocr_config=None, ocr_data_dir="", ocr_timeout=120)`：仅“无文本层 PDF”分支调用；`ocr_config=None` 保持 P4 原语义（`unverifiable/no_text_or_clauses`）；OCR 成功且通过结构闸（至少一个第X条/点分编号）才 `parsed`；否则 `unverifiable` + OCR 短码，0 条款。
- `ComplianceService` 增可选 `ocr_config`/`ocr_data_dir`（默认 None → P4 行为）；`upload_policy` 透传。真实 Web API `_service` 与 CLI `_service` 显式传本机 `ConfigManager`，复用既有 `ocr.*` 配置与云/本地回退；未新增迁移/设置键/API 路由/调度。
- 错误短码：`ocr_unavailable`（无 provider）、`ocr_failed`（异常，仅类型名，不带消息/密钥/路径）、`ocr_timeout`、`ocr_empty`、`ocr_quality_insufficient`（无条款结构）；均为 `parse_status=unverifiable`、0 条款、不可开审。日志只记 provider/字符数/耗时/清理计数，不记原文/密钥。

## 4. 测试（先红后绿）

- **先红**：`test_p4_ocr.py` 与改后的 `test_p4_input.py` 在旧实现上 collection error（`policy_ocr` 不存在 / 无 OCR 参数）；见 `red-phase.md`。
- **后绿**：`pytest tests/unit/compliance/test_p4_ocr.py tests/unit/compliance/test_p4_input.py` → **18 passed**；见 `green-phase.md`。
- 覆盖：OCR 触发/结构恢复/引文严格性、清理与附表截断、未配置保持 P4、不可用/空/超时/异常短码、质量闸拒绝无结构文本、服务上传入库/阻断开审、配置映射；所有真实模型调用只出现在本证据脚本，CI 单测用 fake provider 保证可重复（既有 OCR 单测缺依赖时 importorskip 口径不变）。
- 回归：`pytest tests/unit/compliance tests/test_compliance_api.py tests/cli/test_compliance_cli.py tests/test_ocr_local_provider.py tests/test_ocr_fallback.py tests/unit/announcement/test_ocr_factory.py` → **69 passed**；其中合规/API/CLI **52**（P5/P4 原 39 + T2 新增 13）；`check_all.sh --fast --guards --ci` → **exit 0**（含 ruff/mypy/G-010/G-012/G-047/G-064/G-055 等）。

## 5. 边界 / 未验证（如实挂账）

- **Win**：T2 依赖公告域 OCR 工厂；**T1 修复发布前 Win 打包 exe 的本地依赖仍缺失**（本地不可用），只有配置了云端 OCR 时才云端可用；无云凭据时 `ocr_unavailable`（不会假 parsed）。T1 修复并重新发布后本地 OCR 恢复；Web/Docker（含 rapidocr/pypdfium2）正常。**不宣称 Win 已可用。**
- 样例为合成、清晰 300dpi 扫描；**未验证**真实手机拍/倾斜/低分辨率/重压缩、公章遮挡正文且无附表标记、跨页表格、手写批注、多栏/竖排、英文/数字混排、多页长文（>2 页）；附表/表格按 `附表/附件/附录` 边界不进入主文条款；若表格/公章无该边界，可能并入末条（本批仅记录，不启用该场景的保证）。
- 未验证真实用户制度金集/跨领域条款多样性；质量始终 `unverified`（无金集），OCR 接通不等于质量达标；未调用云端 OCR（无凭据；既有 OCR fallback/预算测试不回归）；未验证 OCR 月度计数/付费额度；未验证超时线程在真实挂起网络调用下的资源释放（daemon 线程；短码已收敛）。
- 第四条含后续无编号正文（公司各部门…/违反本制度…），按既有 `parse_text_clauses` 行为并入该条；不改变 P4 条款切分语义，也未据此提高结构指标。
- 本批不改 P1–P4 已验证语义（除 OCR 验证后另案启用扫描件解析；原 OCR 未启用行为在未注入 OCR 配置时保持）。
