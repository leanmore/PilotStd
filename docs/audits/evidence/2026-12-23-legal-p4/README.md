# 法规合规 P4 合规审查 MVP 验收证据（2026-12-23）

> 状态：**P4 合规审查 MVP 后端闭环收口（按已批任务包 + 三条追加口径）；P4 是 MVP 内部后端/TestClient 闭环，不等于 P5、不等于合规审查上线、未验证真实法律质量。**
> 分支 `feat/legal-p4-mvp`（基于 P3 `b287f638`）；schema **100**（9 表）；**未合并 main、未部署、未写生产、未开调度、未接 P5 UI/Win**。
> Task0 证据：`docs/audits/evidence/2026-12-23-legal-p4-task0/`。

## 1. 交付清单

- **迁移** `pilotstd/core/db/_migrate_compliance_p4.py`（v100，动态下一号）：`policy_document`、`policy_clause`、`compliance_review`、`compliance_review_item`、`compliance_finding`、`compliance_basis_snapshot`、`compliance_basis_text`、`legal_obligation`、`compliance_obligation_check`；不改 `llm_*`/`legal_*`/标准表；`legal_obligation`/`compliance_obligation_check` 标灰空表、不计覆盖。
- **新包 `pilotstd/compliance/`**（G-057 `CORE_PACKAGES` 增 `compliance`）：`policy_parser`（docx/pdf/txt 条款树；扫描件/坏文件不造条款）、`storage`（受管 sha256 路径/魔数/大小校验）、`scope`、`basis` + `online`（本地法规优先；标准/在线 provider 显式注入，默认不注入/不联网；四闸复用 `check_document_basis`/`check_standard_basis`）、`snapshot`（canonical 内容寻址 + 冻结快照）、`reviewer`（`ValidationContext` 只从真实 DB+冻结快照；P4 二次核对）、`repository`、`service`、`report`、`events`。
- **API** `docker/api/compliance.py`：`POST /api/compliance/policies`（multipart admin）、`POST /api/compliance/reviews`、`GET /api/compliance/reviews/{id}`、`POST /api/compliance/reviews/{id}/retry`、`PATCH /api/compliance/findings/{id}/review`、`POST /api/compliance/admin/reconcile-basis`、`POST /api/compliance/admin/annual-review`；全部 admin-only（G-051），写端点 `write_audit`（G-043）；不接 P5 UI/Win。
- **Task0**：`tests/fixtures/compliance/policies/` 样例（docx/pdf/txt/scan 探针）、`tests/fixtures/compliance/gold_set/template.json`、`docs/audits/evidence/2026-12-23-legal-p4-task0/{README,ocr,adoption-basis}.md`、`task0-probe.json`。
- **文档**：`docs/architecture.md`（v100）、`docs/architecture/modules/core.md`（199→200）、`docs/onboarding/{08,18,20,27}`、`docs/testing/testing-baseline.md`、`docs/governance/gates.md`/README、`capabilities_registry`（重生成）、P4 任务包执行版、本 README。

## 2. 逐条验收（A1–A12）

| # | 验收 | 结果 | 证据/测试 |
|---|---|---|---|
| A1 | 真实上传→审查→报告全链路 | ✓ | `tests/test_compliance_api.py`：TestClient + 真实 FastAPI 路由 + AuthMiddleware/CSRF + 临时 SQLite；真实 DOCX/PDF/TXT 上传、创建 review、GET 报告、人工复核、审计；真实样件 `tests/fixtures/compliance/policies/` |
| A2 | 100% 条款有状态 | ✓ | `compliance_review_item` 每条款一条（`UNIQUE(review_id,policy_clause_id)`）；review 测试 coverage 六态求和=总条款数；缺 item/重复 item → 不完整 |
| A3 | 非现行/过期/未生效/未知依据 0 引用 | ✓ | `test_p4_basis.py`：status 废止、witness 过期、generation stale、L1、scope 不匹配全部 0 候选；finding 二次核对强制 `status_at_review=现行` + 冻结快照 URL/legal_clause_id/引文；不引用本次快照集之外（`basis_snapshot_not_in_item`） |
| A4 | 快照可还原/内容寻址 | ✓ | `compliance_basis_text` 只增不改（同 hash 不同文本报 `basis_text_hash_conflict`）；snapshot text_hash→全文一致；重试不重复冻结；报告依据原文/URL/status/witness/generation/coverage 可复现；来源变化不删快照 |
| A5 | 无金集标未验证 | ✓ | 报告 `quality.gold_set_status=missing`、`recall/precision/false_positive_rate=unverified`；任务包/Task0 明确不宣称 80%/20%；模板非金集 |
| A6 | 源文件/报告不泄密 + P3 llm_call_log 关联 | ✓ | 报告/日志/错误无 `stored_path`、api_key、prompt/system、variables、provider 原响应体、cache dump、堆栈；`llm_call_log` 只短元数据；每次成功/失败 attempt 带 `review_id/review_item_id`；报告 `llm_calls` 只摘要；finding.llm_call_log_id 关联最近 ok/cache_hit 日志；无依据 item 不调 LLM |
| A7 | 失败路径不假完成 | ✓ | `test_p4_review.py`：disabled/budget_exceeded/provider_error/config_error→failed、invalid_output→invalid_output；review incomplete；retry 复用冻结快照、attempt_count+1、无重复 snapshot/finding；成功后才 completed；P3 outcome 不吞/不误映射 |
| A8 | pending/人工复核/报告完整性 | ✓ | 全部 finding 初始 pending；仅人工 `pending→confirmed/rejected/fixed`；非法转移 409；rejected/fixed 不改 item `finding`、review 仍 completed；`partial_coverage` raw0.8→effective0.7（0.1/档）必须人工；报告逐条列条款/依据原文/URL/建议/confidence/复核/覆盖；无终局法律结论；缺 item/非终态/0 条款→incomplete |
| A9 | 事件驱动/年度 | ✓ | `test_p4_events.py`：状态废止、generation bump、文本变、witness 过期→反查标 `basis_outdated_at/needs_rereview`；快照不改；旧 review retry 409；新 review `supersedes_review_id`；年度 365 天/从未完成→due，建 pending 新 review；**无调度注册**、不改抓取表 |
| A10 | 边界/安全/迁移 | ✓ | 扩展名/魔数/空/超限/坏 DOCX/无文本层 PDF→失败或 unverifiable、0 条款、不能开审/不能 completed；扫描件不造条款；v100 九表/索引/唯一约束/幂等/备份 rollback、旧表行数不变；P3 回归 |
| A11 | Task0 证据 | ✓ | `docs/audits/evidence/2026-12-23-legal-p4-task0/`：样例 hash/解析状态、金集 missing 模板、OCR 探针（空文本、不造条款）、adoption 来源未验证清单；详见 README §5 |
| A12 | 门禁/回归 | ✓ | 见 §7（最终执行回填） |

## 3. 三条追加口径落实

1. **verdict 映射写死**：`ok/cache_hit` 后 P4 先取 payload，仅 `no_issue/potential_issue/unverifiable`；`no_issue` findings 必须空→`reviewed_ok`；`potential_issue` ≥1→`finding`（全部 pending）；`unverifiable` 仅允许 unverifiable 类→`unverifiable`；三种以外→invalid_output；`ok` 不等于 `reviewed_ok`。测试 `test_verdict_mapping_no_issue_unverifiable_potential`、`test_failed_outcomes_nonterminal_incomplete_and_retry`。
2. **冻结快照唯一引用来源**：`recheck_findings` 对每条 finding 强制 `basis_snapshot_id ∈ 本次 item 快照集`、`legal_clause_id` 与快照一致、`source_url` 等于快照、`status_at_review=现行`、`quote_legal` 逐字来自快照 canonical 文本、`quote_policy` 逐字来自制度条款；任一不符整条不落库（invalid_output），无部分 finding。`compliance_basis_text` 内容寻址只增不改，同 hash 不同文本抛冲突。测试 `test_p4_recheck_rejects_*`、`test_legal_candidate_allowed_and_snapshot_frozen_content_addressed`。
3. **人工 rejected/fixed 不改历史**：item 保持 `finding`，不回退 `reviewed_ok`；review.completed 不受复核影响；重审新建 review（`supersedes_review_id`）；旧 review 标 `basis_outdated_at/needs_rereview`、禁止旧 retry，快照/历史报告不篡改。测试 `test_manual_review_transitions_and_partial_coverage_penalty`、`test_basis_change_marks_old_review_and_preserves_snapshot`。

**其他口径**：0 条款/解析失败绝对不能 `completed`（`completeness` + 测试）；标准仅官方全文+URL+scope/adoption 证据齐备才冻结/出 finding；在线 provider 默认不注入、仅本地无依据时显式现查、只写 P4 live 快照；事件/年度不注册调度；P4 只做后端 API，不接 P5 UI/Win。

## 4. 离线 smoke（`p4-smoke-result.json`）

- 临时库 + `sample_policy.docx` + MockProvider，无网络：
  - 上传 3 条款 → review completed；findings 2 pending + unverifiable 1（第三条无关键词依据→unverifiable，不造 finding）；quality unverified。
  - 人工 rejected：item 仍 `finding`；review 仍 completed。
  - 状态改废止 → `reconcile_basis_outdated` 标 `basis_outdated_at`、`needs_rereview=true`；快照不变；旧 retry 被 `basis_outdated_review` 拒绝。
  - disabled LLM：item failed `llm_disabled`、review incomplete、0 finding、0 cache、日志 status `disabled`。
- 说明：仅证明离线状态机/闸门/留痕/报告；不证明真实 LLM/法律质量。

## 5. Task0 摘录

- 制度样例：`sample_policy.docx`（3 条）、`sample_policy.pdf`（2 Article→全文 1 条）、`sample_policy.txt`（1.1/1.2/2.1→3 条）、`scan_probe.pdf`（unverifiable/0 条）。
- 金集：**missing**；模板仅输入格式；质量一律 unverified；不宣称 ≥80% 召回/≤20% 误报。
- OCR：探针显示无文本层 PDF 空文本，未调用 OCR；P4 不启用 OCR，只标 unverifiable/失败，不造条款。
- adoption：现有 gate 5 类 basis 口径已核对；真实企业声明/合同/法规引用来源**未联网验证**，P4 默认无标准 provider；不自动放行推荐性标准。详见 Task0 README/ocr.md/adoption-basis.md。

## 6. 未验证/边界（如实挂账）

- 真实用户制度金集/召回误报（missing → unverified）；真实 OCR 复用；真实标准 adoption 来源与在线适配器可用性；真实云端/Ollama LLM 输出质量；长文档/超大批量/并发/多进程/长跑；真实浏览器/P5 UI/Win；生产部署/迁移演练（仅临时库副本 apply+rollback）。
- `obligation_missing`/`procedure_gap` 未启用、空表、不计覆盖；`legal_obligation`/`compliance_obligation_check` 空表。
- P4 完成只表示后端 MVP 闭环；**不等于 P5、不等于合规审查上线、不输出终局法律结论**。未合并 main、未部署、未写生产、未开调度。

## 7. 最终测试/门禁/提交回填

- **P4 测试**：`pytest tests/unit/compliance tests/test_compliance_api.py -q` → **32 passed**（41.92s；迁移/输入/依据/审查/报告/事件 30 + 真实 HTTP e2e 2）。
- **综合回归**：P4 + P3（含 P3 62）+ secrets/settings + 法务/CLI + 迁移（latest/full/blank）+ gate AST/arch/config + 公告 → **491 passed**（228.23s）。修复 P3 v99 迁移回滚测试对“当前版本号”的硬编码（改为重放 v99 并校验 99 不在恢复后版本集合，版本动态后仍成立）。
- **Local 门禁**：`bash scripts/check_all.sh --fast --guards --local` → exit **0**。
- **CI 严格模式**：`bash scripts/check_all.sh --fast --guards --ci` → exit **0**（含 docs-compliance 严格块/module doc mappings）。
- **专项**：G-064 `violations=0` PASS；G-010 `PASS: All files within size limits`；G-012 阻断 0（仅 1 条既有风格 LANG 警告）；G-047 0 新增硬编码；G-050 通过；G-048 核心模块计数=200；G-052 文档事实 0 违规（路由 171/表 76/配置键 226/事件 47）；G-043 P4 6 个敏感写端点全部登记+审计；G-051 `routes=188 write_without_admin=0`；L1 mypy `Success: no issues found in 767 source files`。
- **Web**：P4 不改 `web/`（不接 P5 UI/Win）；本地门禁中 `vue-tsc` PASS；未重跑 Web 四件套（无前端改动）。
- **提交**：`feat/legal-p4-mvp`（基于 `b287f638`），提交与 push 结果见最终汇报；**未合并 main、未部署、未写生产、未开调度**。
