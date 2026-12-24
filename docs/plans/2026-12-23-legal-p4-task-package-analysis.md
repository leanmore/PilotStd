# 法规合规 P4 合规审查 MVP · 任务包分析

> 2026-12-23（Asia/Shanghai）｜ **状态：审阅通过（八点确认 + 三条补充口径）；已按批准在 `feat/legal-p4-mvp` 执行并收口（执行版）；证据见 `docs/audits/evidence/2026-12-23-legal-p4/README.md`。**
> 基线：`feat/legal-p3-llm@b287f638`（P3 已验收）；拟建隔离 worktree `D:\PilotStd-wt\legal-compliance-p4`、分支 `feat/legal-p4-mvp`。**不合并 main、不部署、不写生产、不开调度；P4 不接 P5 的 Win/Web 入口。**
> 已查阅：`docs/plans/2026-12-22-legal-compliance-plan-v6.4.md` §3.2/§5.8/§6/§7（含 v6.4 S1/S2/S4 与 P4 批次定义）、v5.14 §6.1–6.5（审查状态机/召回/义务反查/事件链）、`docs/plans/2026-12-23-legal-p3-task-package-analysis.md`、P3 验收证据、`pilotstd/legal/{freshness,basis_gate,standard_basis,docx_clauses,models}.py`、`pilotstd/llm/{service,structured,models}.py`、`pilotstd/llm/prompts/review_basis_v1.json`、`pilotstd/announcement/_attachment_parser.py`、`docker/api/upload.py`。

> **执行版追加口径（用户 2026-12-23 审阅确认）**：① `ok/cache_hit` 必须按校验后 verdict 映射：`no_issue→reviewed_ok`（findings 空）、`potential_issue→finding`（≥1 pending）、`unverifiable→unverifiable`；`ok` 不等于 `reviewed_ok`，三种以外 verdict 拒绝；② 冻结快照是唯一引用来源：finding 的引文/URL/status 逐一对照该 `compliance_basis_snapshot`，不得引用本次快照集之外的依据，`compliance_basis_text` 同 hash 同内容、只增不改不删；③ 人工 rejected/fixed 不改写历史：item 保持 `finding`、`review.completed` 不受复核影响，重审另建 review（`supersedes_review_id`），旧报告标 `basis_outdated` 而非篡改；④ 0 条款/解析失败绝对不能 `completed`。均已落实现与测试。

## 0. 结论与范围

**目标**：在 P4 后端完成「制度上传 → 条款树 → 逐条依据检索/闸门 → 冻结快照 → P3 LlmService 审查 → finding（全部 pending）→ 人工复核 → 可复现报告」的最小完整闭环，并提供事件驱动/年度复核的反查与标记能力。**P4 只做后端服务与最小 API（供 TestClient/后续 P5 使用）；不写 P5 页面/Win/Web 入口。**

**In scope**

1. schema v100（动态，当前 99→100）新增 9 张 P4 表；`llm_call_log`/`llm_cache` 不重写，只通过 `review_id`/`review_item_id` 关联。
2. policy docx/pdf/txt 上传、安全落盘、PolicyParser 条款树；扫描件 OCR 未验证前只标解析失败/`unverifiable`，不造条款。
3. `BasisRetriever`：本地库优先 + 在线查询适配器接口（默认不自动联网）；适用性 scope；复用 `check_document_basis`/`check_standard_basis` 四闸；冻结内容寻址快照；`coverage_annotation` 处置。
4. 只调用 P3 `LlmService`：`ValidationContext` 只从真实 DB + 本次冻结快照构建；P3 只返回校验结果；outcome 到 item 状态映射；日志通过 `review_id`/`review_item_id` 关联。
5. 报告：全部 finding 初始 `pending`，不输出终局法律结论；人工复核 `pending→confirmed/rejected/fixed`；完整性闸门；覆盖统计；召回/误报在无金集时标「未验证」。
6. 事件驱动/年度：从 `compliance_basis_snapshot` 反查旧 review；标 `basis_outdated`/`needs_rereview`；年度到期清单与重审；**不注册调度**（提供可调用服务/管理入口）。
7. Task 0 先做：制度样例、标注金集模板/采集、扫描件 OCR 复用可行性、标准 adoption basis 取证来源。

**Out of scope / 不宣称**

- 不做 P5 的 Web/Win UI、SIP/通知、P5 入口集成；P4 API 只给后端/TestClient/后续 P5 用。
- 不真实调用云端/Ollama；P4 测试只用 `MockProvider`/`MockTransport`；生产默认仍 `llm.enabled=false`。
- 不启用 `obligation_missing`/`procedure_gap`：表先建、MVP 不抽取/不检查/不计入覆盖、报告标灰。
- 不自动启用 OCR；不把扫描件/解析失败伪装成条款；不造依据/不造 finding。
- 不自动确认 finding、不出“合规/违法/通过”终局结论；不修改 P1/P2 抓取层状态与证据表；现查不回写抓取层。
- 不合并 main、不部署、不写生产、不注册调度任务、不改 `feat/legal-p3-llm` 已验收实现（P4 只读/调用 P3）。

## 1. 数据模型（schema v100；9 张新表）

### 1.1 迁移约定

- 新增 `pilotstd/core/db/_migrate_compliance_p4.py`，`@migration(100)`；版本动态分配：若整合时 `CURRENT_SCHEMA_VERSION` 已推进，按当时下一号分配，**不改旧迁移**。本分析按当前 99→100。
- 全部 `CREATE TABLE/INDEX IF NOT EXISTS`；不改 `llm_call_log`/`llm_daily_budget`/`llm_cache`、`legal_*`、`standard*`、`compliance_*` 既有表（当前不存在）。
- 新表按依赖顺序建：`policy_document` → `policy_clause` → `compliance_basis_text` → `compliance_review` → `compliance_review_item` → `compliance_basis_snapshot` → `compliance_finding` → `legal_obligation` → `compliance_obligation_check`。
- 历史不可变/可恢复：快照、basis 文本、finding、llm 日志均不因后续状态变化被删改；P4 不提供删 review/policy 的 API；FK 以 `RESTRICT` 为主（`policy_clause` 随 policy_document 删除而 cascade，仅限未审查文档）。`legal_clause_id`/`standards` 来源字段**不做 FK**，避免来源表演进删改快照；以冻结文本+hash 为准。
- 回滚：迁移前自动备份，停 P4 服务/无写入后恢复 v99 备份；副本库测试 apply + rollback，旧表行数不变；不提供一个“自动 DROP P4 表”的回滚迁移（会丢审查证据）。
- 迁移测试：幂等、表/列/索引存在、9 表计数、FK/唯一约束、`CURRENT_SCHEMA_VERSION >= 100`、备份恢复后无 P4 表且旧表不变。

### 1.2 表字段（数据库列语义；时间均 ISO 本地字符串）

#### `policy_document`（制度文件；上传源文件不交给 LLM）

`id PK`；`title`；`original_filename`（仅基名，去路径）；`file_ext`（`docx/pdf/txt` CHECK）；`file_sha256` UNIQUE；`size_bytes`；`stored_path`（服务端受管路径，**不进报告/日志/LLM**）；`parse_status`（`pending/parsed/failed/unverifiable`）；`parse_error`（短码，不存堆栈）；`clause_count`；`doc_no`；`issuer`；`effective_date`；`meta_json`；`created_at`；`updated_at`。

#### `policy_clause`（条款树；100% 条款状态的主键来源）

`id PK`；`policy_document_id` FK→policy_document ON DELETE CASCADE；`parent_id` FK→policy_clause ON DELETE SET NULL；`clause_no`；`level`；`path`（如“第一章/第一条”，可读定位）；`text`（原文，未经模糊改写）；`text_hash`（`sha256(text)`，与 P1 `ParsedClause.text_hash` 同口径）；`page_no`（PDF 可空）；`ordinal`；`created_at`；`UNIQUE(policy_document_id, ordinal)`；索引 `(policy_document_id, parent_id)`。P4 不修改条款正文；审核报告以 `policy_clause` 行为准。

#### `compliance_review`（一次审查；报告可复现的冻结边界）

`id PK`；`policy_document_id` FK→policy_document ON DELETE RESTRICT；`status`（`pending/running/incomplete/completed/failed`）；`trigger_type`（`manual/basis_outdated/annual`，默认 `manual`）；`supersedes_review_id` FK→compliance_review ON DELETE SET NULL；`scope_json`（审查范围，规范化后）；`scope_hash`；`prompt_set_version`；`model_config_json`（仅 provider/base_url/model/temperature/max_tokens 等公开配置，**绝不存 api_key**）；`basis_snapshot_hash`（本次审查冻结快照集聚合哈希，便于复现）；`coverage_json`（覆盖统计）；`total_items`；`basis_outdated_at`；`basis_outdated_reason`；`needs_rereview`；`created_at`；`started_at`；`completed_at`；`updated_at`。
- `status=completed` 只表示“审查流程完整结束”，不是“合规通过”；`basis_outdated_at` 是独立过期标记（旧报告仍保留历史 completed，但报告显著提示“依据可能过期”，并阻止对旧 review 的 retry；重审建新 review 并 `supersedes_review_id` 关联）。
- `scope_json` 建议字段：`industry[]`、`region[]`、`enterprise_type[]`、`product[]`、`business[]`、`standard_adoptions[]`（每项 `{standard_number, adoption_basis, adoption_evidence}`）。无明确 scope/证据时保守不放行（见 §3.1）。

#### `compliance_review_item`（每条制度条款恰好一条当前 item；状态机 §1.3）

`id PK`；`review_id` FK→compliance_review ON DELETE RESTRICT；`policy_clause_id` FK→policy_clause ON DELETE RESTRICT；`state`（`pending/reviewed_ok/finding/unverifiable/invalid_output/failed` CHECK）；`verdict`（`''/no_issue/potential_issue/unverifiable`）；`error_code`（短码：`llm_disabled`、`invalid_json`、`llm_daily_call_budget_exceeded`、`no_usable_basis` 等）；`attempt_count`（P4 逻辑审查次数，非 P3 内部出站次数）；`terminal_at`；`created_at`；`updated_at`；`UNIQUE(review_id, policy_clause_id)`；索引 `(review_id, state)`。
- `item.id` 必须在调用 LLM 前存在，才能写进 P3 `LlmRequest.review_item_id`；`review_id` 同理。
- `invalid_output`/`failed` 为**非终态**；重试前清当前错误、转回 `pending` 再调用；不重复落 finding/snapshot。`finding` 即使人工全部 rejected 也不回退为 `reviewed_ok`（`reviewed_ok` 只表示“模型明确 no_issue”）。

#### `compliance_basis_text`（内容寻址；只增不改不删）

`text_hash` TEXT PK（`sha256(canonical_text)`）；`text`（canonical 全文）；`char_count`；`created_at`。
- canonical：`normalize_quote_text(text)`（复用 P3 同一空白规范化口径）；存储 canonical 文本；`text_hash` 只由 canonical 文本算；相同 hash 必须文本一致，首次写入后不可 UPDATE/DELETE；写入用 `INSERT OR IGNORE` + 同文本校验，冲突报错不覆盖。
- 与 `legal_clause.text_hash` 的关系：P1 的 `text_hash` 是 raw `sha256(text)`，P4 不改它；P4 快照另存 `legal_clause_text_hash`（来源 P1 hash）到 metadata，并用 canonical `text_hash` 做内容寻址/还原；两者都可追溯，不混为同一 hash 口径。

#### `compliance_basis_snapshot`（本次审查对该条款冻结的每条依据；报告依据原文/URL/状态的唯一来源）

`id PK`；`review_id` FK→compliance_review ON DELETE RESTRICT；`review_item_id` FK→compliance_review_item ON DELETE RESTRICT；`policy_clause_id` FK→policy_clause ON DELETE RESTRICT；`basis_kind`（`legal/standard/online`）；`source_site`；`source_id`（法规 document id / 标准号）；`legal_document_id`（可空）；`legal_clause_id`（可空，非法条 ID；**无 FK**）；`clause_no`；`standard_number`（可空）；`text_hash` FK→compliance_basis_text ON DELETE RESTRICT；`source_url`；`status_at_review`（必须 `现行` 才落快照）；`evidence_level`；`adopted_witness`（`detail/list/standard/live`）；`usable_until_at_review`；`based_on_generation_at_review`；`coverage_annotation`（原样冻结）；`partial_coverage`（由 annotation/闸门派生）；`live_checked_at`（现查才有）；`status_checked_at`/`text_obtained_at`；`response_sha256`（在线响应哈希，可空）；`metadata_json`（`legal_clause_text_hash`、scope 证据、adoption 证据/来源、gate_reason 等）；`frozen_at`；索引 `(legal_clause_id)`、`(source_site, source_id)`、`(review_id, review_item_id)`；唯一键防止重试重复：`(review_item_id, basis_kind, source_site, source_id, text_hash)`（`legal_clause_id` 为可空时以 `ifnull(...,'')` 表达式或应用层去重）。
- 快照冻结后不受后续 `usable_until`/状态/文本变化影响；旧依据变化只标 `basis_outdated`，不改写快照。

#### `compliance_finding`（模型 finding；初始全部 pending；P4 不写终局结论）

`id PK`；`review_id` FK→compliance_review ON DELETE RESTRICT；`review_item_id` FK→compliance_review_item ON DELETE RESTRICT；`policy_clause_id` FK→policy_clause ON DELETE RESTRICT；`legal_clause_id`（可空，须等于关联快照的 `legal_clause_id`）；`basis_snapshot_id` FK→compliance_basis_snapshot ON DELETE RESTRICT；`issue_type`（表 CHECK 保留 P3 全枚举；**P4 MVP 服务层只允许 `conflict/outdated_reference/unverifiable`**，拒绝 `obligation_missing/procedure_gap`）；`severity`；`quote_policy`；`quote_legal`；`source_url`；`reason`；`suggestion`；`confidence_raw`；`confidence_penalty`（0/1）；`confidence_effective`（`max(0, raw - 0.1*penalty)`；一档=0.1，报告两者都显示）；`partial_coverage`；`review_status`（`pending/confirmed/rejected/fixed`，默认 `pending`）；`reviewer`；`review_note`；`reviewed_at`；`llm_call_log_id`（可空，P4 成功调用关联的 `llm_call_log.id`）；`created_at`；`updated_at`；索引 `(review_id, review_status)`、`(review_item_id)`；唯一 `(review_item_id, basis_snapshot_id, issue_type, quote_policy, quote_legal)` 防重试重复。
- `legal_clause_id`/`source_url`/引文均来自 P3 已硬校验 payload；P4 再核对一次（详见 §4.3），不一致则整条不落库并 item `failed`/`invalid_output`（保守）。
- `partial_coverage=1` 的 finding：必须人工复核；MVP 无任何自动 confirmed 路径；报告显式披露 `coverage_annotation`。

#### `legal_obligation`（义务清单；P4 建表但 MVP 不启用抽取）

`id PK`；`review_id` FK→compliance_review ON DELETE RESTRICT；`basis_snapshot_id` FK→compliance_basis_snapshot ON DELETE RESTRICT；`source_clause_id`（可空）；`obligation_key`；`obligation_text`；`modality`；`extraction_version`；`created_at`；`UNIQUE(review_id, basis_snapshot_id, obligation_key)`。MVP 不写入（功能开关/常量 `OBLIGATIONS_ENABLED=False`，报告标“未启用/未验证”）。

#### `compliance_obligation_check`（义务反查结果；P4 建表但 MVP 不启用）

`id PK`；`review_id` FK；`obligation_id` FK→legal_obligation；`policy_clause_id`（可空 FK）；`coverage_result`（`covered/missing/unclear`）；`matched_policy_clause_ids_json`；`finding_id`（可空 FK）；`check_version`；`created_at`。MVP 不写入、不参与覆盖统计。

#### 与 P3 表的关系

- `llm_call_log.review_id/review_item_id` 是 P3 已建 nullable 占位（无 FK）；P4 调用前先创建 review/item，后由 `LlmService` 写日志，可反查。P4 不增加 `llm_call_log` 列/表、不写 `llm_cache`/`llm_daily_budget`（仅由 P3 Service 写）。
- 不新增 `compliance_review_item` 上的 LLM 原文/响应体字段；只保留 `error_code` 短码、`llm_call_log_id`、attempt 计数。P3 的 `llm_cache.payload_json` 仍是本地缓存，不是 P4 报告/日志。

### 1.3 状态机（显式；实现与测试逐条锁）

**item.state**

| 当前 | 事件 | 下一状态 | 说明 |
|---|---|---|---|
| （新建） | review 创建 | `pending` | 每条 clause 一行；100% 条款有 item |
| `pending` | 闸门后无可用依据（0 快照） | `unverifiable` | 不调 LLM；`error_code=no_usable_basis`/`basis_gate_*`；终态 |
| `pending` | P3 outcome `ok`/`cache_hit` + verdict `no_issue` | `reviewed_ok` | 无 finding；终态 |
| `pending` | P3 outcome `ok`/`cache_hit` + verdict `potential_issue` | `finding` | 至少 1 条 finding 初始 `pending`；终态 |
| `pending` | P3 outcome `ok`/`cache_hit` + verdict `unverifiable` | `unverifiable` | 允许空或仅 `unverifiable` 类 finding；若带则落 pending finding；终态 |
| `pending` | P3 outcome `invalid_output` | `invalid_output` | 无 finding/无缓存；非终态、可重试 |
| `pending` | P3 outcome `budget_exceeded/provider_error/disabled/config_error` 或意外异常 | `failed` | 记短 `error_code`；无 finding；非终态、可重试 |
| `invalid_output`/`failed` | 显式 retry（预算/配置/Provider 恢复后） | `pending`（`attempt_count+1`）→ 再按结果落态 | 重试复用已冻结 basis 快照；不重复 finding/snapshot；`needs_rereview=1` 的旧 review 不允许 retry |
| `finding` | 人工复核 finding | item 仍 `finding` | finding 的 `review_status: pending→confirmed/rejected/fixed`；不回退 `reviewed_ok` |
| `reviewed_ok`/`unverifiable`/`finding` | retry | 不允许 | 终态；需重审建新 review |

**终态集合** `TERMINAL = {reviewed_ok, finding, unverifiable}`；**非终态** `{pending, invalid_output, failed}`。

**review.status**

- `pending`：已建 review + items，尚未运行；`running`：正在逐条处理；`completed` **仅当**：`policy_document.parse_status='parsed'` 且 `clause_count>0` 且 `items` 数 = clause 数 且所有 item ∈ TERMINAL 且无 pending/invalid_output/failed；否则 `incomplete`。解析失败/无条款/DB 致命错误可建 `failed`/`incomplete`，绝不可 `completed`。
- `basis_outdated_at` 非空不改变历史 `completed` 语义，但报告/列表必须显著提示“依据可能过期”；`needs_rereview=1`；重审建新 review（`supersedes_review_id`），旧快照/报告保持不可变。
- 任何 item 缺状态、数量不齐、任何非终态、解析失败、未冻结 basis 却存在 finding → 测试必须判 `completed=False` 且报告 `incomplete`。

**finding.review_status**：`pending → confirmed | rejected | fixed`（三选一，终态；非法跳转 400/409 且不写；`reviewer`/`reviewed_at` 必填；`partial_coverage=1` 不允许系统自动 confirmed，仅人工动作可置；`review_note` 仅报告展示，不进日志）。

## 2. 制度输入：上传 → PolicyParser → 条款树

### 2.1 上传与存储

- P4 最小 API：`POST /api/compliance/policies`（multipart `file`，可选 `title`）；admin 鉴权（沿用现有真实 AuthMiddleware/角色；P5 再扩展权限/前端）。`POST /api/compliance/reviews` 支持 `{policy_document_id, scope, trigger_type}`，P4 MVP 可同步跑完；另提供 `GET /api/compliance/reviews/{id}` 报告、`POST /api/compliance/reviews/{id}/retry`、`PATCH /api/compliance/findings/{id}/review`。
- 只接受 `docx/pdf/txt`；扩展名 + 文件魔数双验（docx 为 ZIP、PDF `%PDF`、txt 文本/BOM/编码探测）；拒绝空文件、超限（建议 20MB，服务端常量）、路径名/控制字符；**不执行宏/脚本**；上传文件名只保留基名用于展示，实际路径由服务端按 `sha256` 生成（如 `data/compliance/policies/<sha256前2>/<sha256>.<ext>`），不信任客户端路径；`stored_path` 不进日志/报告/LLM；不提供公开原始文件下载路由。
- 同一 `file_sha256` 重复上传：MVP 返回既有 `policy_document`（或明确 dedupe 语义），不重复建条款；不覆盖旧文件。任何解析异常返回短码/`parse_status=failed|unverifiable`，不返回堆栈/原始路径。

### 2.2 PolicyParser（确定性，不调用 LLM）

- TXT：UTF-8（带 BOM）/GB18030 探测后解码；按行/空白规范化分段，保留原文用于 `policy_clause.text`。
- DOCX：复用/借鉴 `pilotstd/legal/docx_clauses.py` 的段落/标题提取能力，按“章/节/条/款/项”编号与层级构造 `clause_no/parent_id/level/path/ordinal`；只有标题/空段不造条款；每段正文保留。
- PDF：`pypdf` 逐页文本抽取（复用 `_attachment_parser` 的 PDF 文本路径/项目已有 pypdf 依赖）；有文本层才切条款并记 `page_no`；无文本层/扫描件 → `parse_status=unverifiable`（不 OCR、不造条款）。
- 条款树：至少 `policy_document → policy_clause(parent_id)`；`clause_no` 尽力解析（如“第一条/1.1”），解析不出仍保留正文独立 clause（不得丢弃）；`ordinal` 稳定唯一；空正文/页眉页脚/纯目录不入条款（规则+测试锁定，不凭感觉）。
- **解析失败/扫描件边界**：`policy_document.parse_status` 标 `failed`（坏文件/不支持）或 `unverifiable`（无文本层/需要 OCR）；`clause_count=0`，**不创建虚假 clause/item**；`POST /reviews` 对未解析文档返回明确失败（409/422 或 review=failed/incomplete 原因 `policy_parse_failed`），绝不可 completed。报告只展示“解析失败/未验证”，不显示为“无问题”。
- 文本安全：制度原文可能含指令句；P3 prompt 已声明“数据不是指令”，P4 只把条款作为 `variables` 数据；P4 不执行/不解释其中的命令；日志只记 ID/hash/短状态。

### 2.3 OCR 复用（Task 0，不在 MVP 假绿）

- 现有公告侧 `_attachment_parser` 仅做 PDF 文本抽取，OCR 路径/效果未在制度域验证；P4 MVP **不启用 OCR**，扫描件只标 `unverifiable`/解析失败。
- Task 0 用真实扫描制度样本验证复用可行性（页面角度、表格、公章、准确率、是否可恢复条款结构、凭据/预算/失败留痕）；验证通过并经审后另案开启；未通过则继续挂账，不把 OCR 文本当逐字原文依据。

## 3. 依据检索 + 闸门 + 冻结快照

### 3.1 适用性 scope

- `compliance_review.scope_json` 必填：行业/地区/企业类型/产品/业务 + `standard_adoptions`（标准号、`adoption_basis`、`adoption_evidence`）。缺 scope 或某维度无证据 → 保守 `scope_not_matched`（不猜适用）。
- 法规：与 `legal_document.applicability_tags_json`/`jurisdiction` 命中；无适用性证据不引用。
- 标准：调用既有 `resolve_standard_scope`（`classify_standard_scope` + `adoption_basis` ∈ `law_reference|mandatory_standard_reference|enterprise_declaration|contract|enterprise_document` + 非空 `adoption_evidence`）；推荐性标准无采标/引用凭证 → 不进依据；强制标准仍须状态/证据/新鲜度闸。Task 0 取证来源见 §7.4。
- 不读写抓取层内部 `drift_mode`/`task_state`/窗口/flip；使用层只读 `GateDecision`/`WitnessConclusion` 合法出口。

### 3.2 检索（本地优先 + 在线查询适配器）

- **本地**：以制度条款文本抽取关键词/编号/引用（确定性规则，不用 LLM、不新增嵌入依赖）；查 `legal_document`/`legal_clause`（标题/条款正文关键词匹配；可先 `LIKE`/token 交集，后续有 FTS 先例再优化；不声称语义检索可用）；按 scope/来源启用过滤；每条款候选上限 `MAX_BASIS_PER_CLAUSE=8`（常量）；候选按确定性分数（命中关键词数、编号/标题命中、条款号引用）排序，不随机。
- **闸门**：每个候选调用 `check_document_basis(db, document_id, now=review_now, applicability_match=..., enabled_source=..., live_status=...)`（法规）或 `check_standard_basis(db, standard_number, now=..., scope_override/scope_evidence/adoption_basis/adoption_evidence, applicability_match=..., enabled_source=..., live_status=...)`（标准）。**只放行 `GateDecision.allowed=True`**；`ok_partial` 可放行但复制 `partial_coverage/requires_human_review/confidence_penalty`。
- **在线查询/适配器**：抽象 `OnlineBasisProvider` 协议（`lookup(policy_clause, scope, now) -> [candidate]`）；`QueryAdapterOnlineProvider` 复用现有 `query` 适配器注册表/法规官方 detail 客户端，只在本地闸门失败（`stale_witness`/`not_found` 等）且显式开启时尝试；默认注入 `NullOnlineProvider`（**不自动联网**）。成功候选仍须满足 status=现行、官方全文/L2、scope；写入**仅 P4 的 `compliance_basis_snapshot`**（`basis_kind=online`、`adopted_witness=live`、`live_checked_at`、`response_sha256`），**不回写** `legal_*`/`standard*`/抓取层；失败/超时 → item `unverifiable`，不静默引用。在线请求有独立 P4 上限/超时/留痕（不占抓取层 daily_cap）。P4 默认测试用 fake/MockTransport；真实在线适配器可用性 Task 0/联调记录，不能绿了就称已普遍可用。
- 候选集合为空或闸门全拒 → item `unverifiable`（`no_usable_basis`/gate reason 摘要），**不调用 P3 LLM**，不造 finding；报告披露“依据不足”。

### 3.3 冻结 `compliance_basis_snapshot`（每个 item 一组，≤8）

- 仅对 allowed 候选：取官方/本地 L2 条款全文 + `source_url`；canonical 化 → `text_hash` → 写入 `compliance_basis_text`（内容寻址，只增不改）；写 snapshot（`status_at_review` 必须现行、evidence_level、adopted_witness、usable_until、based_on_generation、coverage_annotation、partial_coverage、live_checked_at、metadata_json`）。
- 非现行/未生效/被代替/未知/过期/无适用性证据 → 不进快照（测试逐类 0 引用）；`source_url` 为空/文本缺失不能进快照。
- `coverage_annotation` 非 null → snapshot `partial_coverage=1`；该依据的 finding 必须 `partial_coverage=1`、`confidence_penalty=1`、报告披露“部分覆盖/漏检窗口”、强制人工复核；不得写“已完全核验”，不得自动 confirmed。annotation 不改 allowed。
- 快照必须可还原：按 `text_hash` 回查 `compliance_basis_text.text` 全量一致；`metadata_json` 含来源/时间/哈希/gate 依据；测试删除/变更来源表行后快照仍在（FK/无 FK 设计保证），报告不依赖重查。
- **标准依据**：接入 `check_standard_basis` 同一闸门；仅当存在官方全文、非空 `source_url`、有效 scope/adoption 证据（Task 0）时冻结 `basis_kind=standard` 快照，`legal_clause_id=null`（P3 已支持 null + 快照 + 逐字 quote）。无全文/URL/采标证据 → 不入依据、不造 standard finding；Task 0 前不得宣称标准依据已覆盖。

## 4. 用 P3 `LlmService`（不另写 LLM 调用）

### 4.1 构建 `ValidationContext`（只从真实 DB + 本次冻结快照）

- `PolicyClauseView(clause_id=str(policy_clause.id), text=policy_clause.text)`。
- `basis_snapshots`：仅本次 item 的 frozen snapshot 行 → `BasisSnapshotView(snapshot_id=str(snapshot.id), legal_clause_id=str(legal_clause_id) if not null else None, text=compliance_basis_text.text, source_url=snapshot.source_url, status_at_review=snapshot.status_at_review)`。
- `known_legal_clause_ids`：仅本次快照集中非空 legal_clause_id 集合（不传全库，防引用未冻结法条）。
- 不同 item 的 context 不混入其他条款依据；P3 只看到本次冻结快照，不能读 P4 表。

### 4.2 `LlmRequest`（每次 P4 逻辑审查一次；P3 内部最多 1 次重试）

- `prompt_key="review_basis"`、`prompt_version="v1"`、`response_schema="review_finding_v1"`。
- `variables={"policy_clause": policy_clause.text, "basis_snapshots": JSON字符串（snapshot_id/legal_clause_id/quote 可用文本/source_url/status_at_review）}`；只含冻结快照、不含 scope/config/密钥/文件路径。
- `policy_clause_id=str(policy_clause.id)`、`review_id=review.id`、`review_item_id=item.id`；`basis_snapshot_hash` = 对本次排序后的 snapshot id + text_hash + 冻结元数据做 SHA-256（与 P4 review 记录一致）；`temperature/max_tokens` 由 P3 配置/请求默认。
- 调用 `LlmService.complete(req, context)`；P4 不直接调用 httpx/Provider，不自行写 prompt/重试/校验/缓存/预算；只读 `LlmCallOutcome.status/payload/error_code/validation_errors/response/cached`。
- P3 默认关闭：P4 不自动启用、不改配置；`enabled=false` → `disabled` → item `failed`；测试用 MockProvider/`provider=mock`；真实云端不调用。

### 4.3 outcome → item 状态与落库顺序

| P3 outcome | item.state | P4 落库 |
|---|---|---|
| `ok`/`cache_hit` + verdict `no_issue` | `reviewed_ok` | 0 finding；记 `verdict`；终态 |
| `ok`/`cache_hit` + `potential_issue` | `finding` | 每条 payload finding 先二次核对（policy_clause_id=context、snapshot 属于本 item、legal_clause_id 与快照一致、quote 子串、source_url 一致、issue_type∈MVP），全部通过才**单事务**写 finding（`pending`）+ item；任一不符不落部分 finding，按 `invalid_output` 处理 |
| `ok`/`cache_hit` + `unverifiable` | `unverifiable` | 无 finding 或仅 `issue_type=unverifiable` 的 pending finding（按 payload）；不判通过 |
| `invalid_output` | `invalid_output` | 不写 finding/不写缓存（P3 保证）；记短 `error_code`；`validation_errors` 仅计数/短码，不存正文 |
| `budget_exceeded` | `failed` | 记 `error_code`（如 `llm_daily_call_budget_exceeded`）；不写 finding；报告 incomplete；预算恢复后可 retry |
| `provider_error` | `failed` | 记短 `error_code`（如 `timeout/http_429`）；无 finding；可 retry |
| `disabled` | `failed` | `error_code=llm_disabled`；不出站；可重试需显式启用 |
| `config_error` | `failed` | `error_code` 短码（`llm_config_incomplete`/模板/上下文缺失）；不出站；可 retry 需修正配置 |
| 意外 P4 异常 | `failed` | 短码如 `p4_internal_error`；只记类型短码，不存堆栈原文；review incomplete |

- **关联**：`ok`/`cache_hit` 后按 `(review_id, review_item_id, status IN ('ok','cache_hit'))` 取最近 `llm_call_log.id`（P3 每次 attempt 日志都有 review/item），写 finding.`llm_call_log_id`/报告 llm_calls 摘要；P3 已保证每次失败/重试 attempt 各一行；P4 不补写/不改写日志。关联测试：每个尝试过的 item 的日志 review_id/review_item_id 对得上；无依据 item 无 LLM 日志（或 disabled 时仅 disabled 行）。
- **idempotency**：同一 item 重试复用冻结快照，不重复 snapshot/文本；finding 写入前查 `(review_item_id, basis_snapshot_id, issue_type, quote_policy, quote_legal)` 或单事务替换非终态结果；只有 item 从非终态重试成功才落 finding；终态不得重跑覆盖。
- **P3 校验失败/边界**：P4 不自行修 payload、不把 `invalid_output` 当 `no_issue`、不把预算/provider/disabled 当 `reviewed_ok`；`issue_type=obligation_missing/procedure_gap` 即使 P3 允许，P4 MVP 直接拒绝（标灰未验证），不计覆盖。

## 5. 报告、人工复核与完整性闸门

### 5.1 报告（`GET /api/compliance/reviews/{id}`，admin；不允许匿名）

- 顶层：review（id/status/trigger/created/completed/basis_outdated_at/reason/needs_rereview/prompt_set_version/model_config 公开字段/scope）、policy（title/filename/sha256/parse_status/clause_count；**无 stored_path**）、coverage、items[]、findings[]、llm_calls[]、quality、disclaimer、incomplete_reasons[]。
- 逐条 item：条款原文、clause_no/path、state、verdict、error_code、findings（若有）；finding：issue_type/severity、quote_policy、quote_legal、reason、suggestion、confidence_raw/effective、review_status、reviewer/reviewed_at/note、partial_coverage、basis 快照（原文、URL、status_at_review、adopted_witness、usable_until、based_on_generation、coverage_annotation、live_checked_at、text_hash）、llm 日志摘要。
- 覆盖统计：**总条款数、reviewed_ok/finding/unverifiable/invalid_output/failed/pending 各计数**；`terminal_count`、`incomplete_count`；`obligations: "未启用/未验证（不计入覆盖）"`；`basis_outdated` 标志。
- 质量：`gold_set_status: "missing"` → `recall/precision/false_positive_rate: "未验证"`（不得写达标）；有金集才按 §7.2 计算并注明样本/版本。
- 免责声明：辅助工具输出，**不构成法律意见/终局结论**；finding 全部初始 pending，人工复核后才有 confirmed/rejected/fixed；报告不输出“合规/违法/通过”。
- 报告是授权业务内容，包含制度/依据原文（必要）；但**绝不包含** `stored_path`、prompt/system/user 原文、variables、原始响应 body、`llm_cache.payload_json` 原始 dump、API key、provider 响应头、堆栈；`llm_call_log` 仅摘要（attempt/status/error_code/latency/token；不含原文/密钥）。P4 日志只记 review/item ID、hash、短码；上传/异常不把原文/路径写日志。

### 5.2 人工复核

- `PATCH /api/compliance/findings/{id}/review` body `{action: confirmed|rejected|fixed, note?}`；admin；现状态必须 `pending`；写 `review_status/reviewer/reviewed_at/note/updated_at` + `write_audit`（只 ID/action，不含原文/密钥）；非法状态/跳转返回 400/409 不写；`partial_coverage=1` 仍只允许人工动作，不存在自动 confirmed。
- 报告重算：finding 计数按 `review_status` 分组；item.state 不变（保留“曾发现问题”事实），不把 rejected 改写成 reviewed_ok；报告仍显示 `finding` 数量 + 复核分布。
- 复核后不能改 LLM 引文/依据/快照；可另记 note；重新审查需新 review。

### 5.3 完成闸门

- `completed` 当且仅当：`parse_status='parsed'` + `clause_count>0` + `items` 覆盖全部 clause 且数量相等 + 每个 item ∈ `{reviewed_ok, finding, unverifiable}` + 无 `pending/invalid_output/failed` + 每个 finding 有合法关联快照；否则 `incomplete` 并在 `incomplete_reasons[]` 列明（未审/失败/无效输出/解析失败/缺 item）。
- `completed` 只表示流程完整，不代表无问题/合规；`evidence 存在性` 与 `新鲜度` 分开：快照须有 L2 正面证据（存在性）且审查时 gate 放行（freshness/generation/usable_until）；旧快照不因后续过期失效，只标 `basis_outdated`。
- 验收强制：人为把任一 item 置非终态/删一 item/让 basis 非现行 → 报告必须 incomplete 且无限 completed。

## 6. 事件驱动 / 年度复核

- **反查索引**：`compliance_basis_snapshot(legal_clause_id)`、`(source_site, source_id)`、`text_hash` + `review_id/review_item_id`；`compliance_review.basis_outdated_at/needs_rereview`；`compliance_review.supersedes_review_id`。
- **事件入口（不注册调度）**：P4 提供
  - `reconcile_basis_outdated(db, now=...)`：扫描所有未标过期的 review 快照，与当前权威事实比较：当前 `check_document_basis`/`check_standard_basis` 不再 allowed、`status_at_review` 与当前状态不一致、来源 `state_generation` 与快照 `based_on_generation_at_review` 不一致、同 `legal_clause_id` 的当前文本 `text_hash` 变化、标准公告/标准依据 generation 变化 → 命中则标记引用它的 review（`basis_outdated_at/reason/needs_rereview=1`）；只更新 review 标记，**不改快照/文本/finding/报告正文**；幂等。
  - `mark_basis_outdated_for_*` 精确入口（按 legal_clause_id/source/standard），供 P1/P2 同步完成后的调用方/运维/后续 P5 调用；P4 不修改 `legal_*`/`standard*` 抓取写入路径，不注册 scheduler；测试用状态翻转/标准 generation bump 后调用验证反查。
  - 管理入口：`POST /api/compliance/admin/reconcile-basis`（admin + audit）供真实入口/测试手动触发；不自动定时。
- **重审**：旧 review 被标 `basis_outdated`；P4 禁止其 retry；`POST /api/compliance/reviews` 可带 `supersedes_review_id` 新 review（`trigger_type=basis_outdated`），新快照重新冻结；旧报告保留并提示“依据可能过期”。`finding` 不因 basis 变化自动改 confirmed/rejected；旧 finding 是否复核由人决定。
- **年度**：`annual_review_due(db, now)`：对每份已解析制度，若无 completed review 或最近 completed 早于 365 天（常量）→ 到期列表；`POST /api/compliance/admin/annual-review`（admin）可为到期制度创建 `trigger_type=annual` 的新 review（不自动执行/不注册调度；可只创建 pending 供后续）；报告/覆盖显示年度状态；测试用固定 `now`。
- **不夸大**：主动检测依赖调用 reconcile/调用方事件；无调度时不是后台自动实时；报告/文档注明“需触发”；不修改 P1/P2 状态机/抓取表；`drift_mode` 等仍只在抓取层。

## 7. Task 0（P4 先做；先交付证据再写实现）

### 7.1 制度样例（T0-1）

- 收集/构造公开-safe 样例：至少 DOCX/PDF/TXT 各 1，覆盖章节/条/款、跨条引用、标准引用、扫描 PDF（作为负例/OCR 探针）；放 `tests/fixtures/compliance/policies/`（不含真实公司敏感制度；附件来源/许可记录）。
- 记录每份文件 sha256、格式、页数/字数、期望条款树（用于解析回归）；不把样例当质量金集。

### 7.2 标注金集（T0-2；无金集 → 质量标「未验证」）

- 金集要求（用户提供或授权后采集）：每份制度**全部条款**；逐条标注是否存在问题（conflict/outdated_reference/…）、对应依据条款/快照、问题描述/证据、标注人/复核人/版本；双人/复核；未发现问题也要标（否则召回分母不完整）。
- 计算口径（v5.14）：`recall = TP / (TP + FN)`，FN=金集全部真实问题中系统未发现；`false_positive_rate = FP / (TP + FP)`（或明确 precision=TP/(TP+FP)）；≥80% 召回 / ≤20% 误报沿用待验证目标，**仅金集存在且版本锁定后才可写“达到/未达到”**；MVP 交付时若无金集，报告/证据一律 `quality=未验证`，不写达标。
- 金集 JSON schema/样例 template 与校验脚本放 `tests/fixtures/compliance/gold_set/`；合成 fixture 只用于测试计算/完整性，不冒充用户金集。

### 7.3 OCR 复用可行性（T0-3）

- 样本：扫描版制度 PDF（文字不可抽取）；跑现有 OCR/公告附件路径，记录文本可得率、条款结构恢复率、准确率/引文可用性、耗时/成本/失败模式、是否满足“逐字引文”要求；证据落 `docs/audits/evidence/2026-12-23-legal-p4-task0/ocr.md` + 原始输出（不含敏感原文/密钥）。
- 结论未通过 → P4 不启用 OCR（当前默认就是只标 `unverifiable`/失败）；不把 OCR 结果当逐字原文，不造条款。

### 7.4 标准 adoption basis 取证来源（T0-4）

- 核实四类可审计来源：① `law_reference`：法规/强标引用 → 从 `legal_clause`/文本条款取证（URL/时间/原文）；② `mandatory_standard_reference`：强制标准引用 → 标准正文/官方公告；③ `enterprise_declaration`：企业标准信息公共服务平台自我声明（官方页面/编号/时间/快照）；④ `contract`/`enterprise_document`：合同/制度自身引用 → 用户提供原文+hash+定位（无来源不采信）。
- 输出：可用来源清单、样本证据表、哪些仅“未验证”；`resolve_standard_scope` 需要 `adoption_basis+adoption_evidence`，无证据不得把推荐性标准说成强制/适用；P4 标准快照 `metadata_json` 冻结来源证据；不可用来源 → 不入依据/unverifiable。

## 8. 验收（真实路径、可测、无假绿）

> 目标：真实 TestClient（真实 FastAPI 路由 + AuthMiddleware + 临时 SQLite 走完整迁移）上传真实 DOCX/PDF/TXT → 审查 → 报告；测试 LLM 用 P3 `MockProvider`/`MockTransport`（无真实云端）；basis 用临时库 seed 的现行法规/快照夹具（不写生产）；P4 新逻辑单测 + 全链路 e2e 均跑。

| # | 验收项 | 判定/测试 |
|---|---|---|
| A1 | 真实上传→审查→报告全链路 | TestClient 登录 admin → multipart 上传真实 DOCX/PDF/TXT（样例）→ 创建 review（同步/重试入口）→ GET 报告；HTTP 200 且 report/items/findings/coverage/quality 完整；真实路由与 DB 落库（非直接函数绕过）；至少 3 种格式；无真实网络 |
| A2 | 100% 条款有状态 | `policy_clause` 每条恰一 `compliance_review_item`；count 相等；每条 state ∈ 枚举；无缺失；报告与 DB 一致；覆盖计数求和=总条款数 |
| A3 | 非现行/过期/未生效/未知依据 0 引用 | seed 非现行、未知、未生效、过期 witness、generation stale、scope 不匹配、无 L2、无 URL 候选；断言 0 snapshot/0 finding 引用；每个 finding basis `status_at_review=现行` + gate 当时 allowed + 快照可取全文 + 引文子串；非现行候选不得成为 basis |
| A4 | 快照可还原 | snapshot.text_hash → compliance_basis_text 全文一致；报告 basis 原文/URL/status/adopted_witness/usable_until/generation/coverage 可复现；来源表变更/归档后快照仍可读；`text_hash` 稳定；内容寻址表只增不改 |
| A5 | 无金集标未验证 | `gold_set_status=missing` 时 recall/precision/false_positive 为「未验证」；不得出现 80%/20%/达标；有 fixture gold set 的测试只验证计算，不称真实金集 |
| A6 | 源文件/报告不泄密 + P3 日志关联 | 报告/日志/错误响应不含 API key、prompt/system/user、variables、provider 原响应体、`stored_path`、堆栈；`llm_call_log` 只短元数据；每成功/失败 attempt 的 review_id/review_item_id 可反查；无依据 item 0 LLM 日志；`llm_cache` payload 不入报告/日志 |
| A7 | 失败路径不假完成 | `invalid_output/budget_exceeded/provider_error/disabled/config_error` → 对应 `invalid_output/failed`；review `incomplete` 且无限 `completed`；恢复/重试后成功才终态；P3 outcome 不被吞/不误映射 no_issue；重试幂等无重复 finding/snapshot |
| A8 | finding/人工复核/报告完整性 | all findings 初始 `pending`；`confirmed/rejected/fixed` 仅人工合法转移；partial_coverage finding 必 `partial_coverage=1`、confidence 降档、非自动 confirmed；报告逐条制度条款+依据原文/URL/建议/confidence/复核状态/覆盖统计；无终局法律结论；created completed 仅 TERMINAL 全覆盖；任何非终态/缺项 → incomplete |
| A9 | 事件/年度 | 状态变/标准公告 generation bump → 从 snapshot 反查旧 review，标 basis_outdated+needs_rereview，快照不改；旧 review retry 被拒；可建 supersedes 新 review；annual due 365 天/无 completed → 到期，创建 annual review；不注册调度（检查 scheduler 无新增 job） |
| A10 | 边界/安全/迁移 | 扩展名/魔数/超限/恶意文件名/损坏 docx/无文本 PDF/零条款 → parse failed/unverifiable，不造 clause/item，review 不 completed；ocr 未验证不启用；FK/唯一约束/只增不改测试；v100 apply+备份 rollback 测试；旧表行数不变；P3 62 例回归全绿 |
| A11 | Task 0 证据 | `docs/audits/evidence/2026-12-23-legal-p4-task0/` README：样例清单/hash、金集状态（无则缺失）、OCR 可行性结论、adoption 来源清单；无证据不宣称已验证 |
| A12 | 门禁/回归 | `pytest tests/unit/compliance tests/test_compliance_*.py`（e2e/迁移/安全）全绿；P3/settings/secrets/迁移/公告回归；`check_all --fast --guards --local` 与 `--ci` exit 0；G-010/G-012/G-047/G-064/G-048/G-052/G-043/G-018 等通过（见 §10） |

**真实路径命令（实现时跑并落证据）**：`pytest tests/test_compliance_e2e.py -q`（TestClient 真实路由 + 临库 + 真实样件）→ 记录 HTTP 请求/响应摘要、DB 计数、snapshot hash、报告摘录；不写生产/不真实联网。

## 9. 改动面、实施顺序与并行串行

### 9.1 拟新增/修改（P4 执行时，当前只读分析不改）

**新增**

- `pilotstd/core/db/_migrate_compliance_p4.py`（v100，9 表）；`pilotstd/core/config/defaults.py`/`settings_schema*` **不新增**配置（P4 常量/服务参数；若后续确需线上开关另审批，不夹带）。
- `pilotstd/compliance/`（纯逻辑包，建议加入 G-057 `CORE_PACKAGES`）：`models.py`、`repository.py`、`storage.py`、`policy_parser.py`、`scope.py`、`basis_retriever.py`、`online_basis.py`、`snapshot.py`、`validation_context.py`、`reviewer.py`、`findings.py`、`report.py`、`events.py`、`state.py`、`service.py`（必要时拆 `_` helper 守 G-010；不新建 Mixin）。
- `docker/api/compliance.py`（最小后端路由/上传/复核/报告/管理事件；admin；不接前端）、路由挂载点（`docker/app.py` 或现有 router 注册）；P4 独立 `tests/test_compliance_e2e.py`、`tests/unit/compliance/`、`tests/fixtures/compliance/`。
- Task0 证据/模板：`docs/audits/evidence/2026-12-23-legal-p4-task0/` 或 `.../2026-12-23-legal-p4/`（按 P4 收口日期动态）；`tests/fixtures/compliance/gold_set/`。
- 文档：`docs/architecture.md`（v100 9 表/流程/边界）、`docs/architecture/modules/core.md`（核心 .py +1 → 200）、`docs/onboarding/18-schema-migrations.md`（表 67→76、迁移模块 55→56、业务表 69→78，实际以 `check_docs_drift` 为准）、`docs/onboarding/08-known-boundaries.md`、`27-implementation-log.md`、`docs/testing/testing-baseline.md`、`docs/governance/gates.md`/README（若 P4 路由入 G-043 敏感清单/敏感路由审计）、`docs/onboarding/20-api-route-inventory.md`、`docs/governance/capabilities_registry.md`（按生成器）、P4 证据 README。

**可能修改（最小）**

- `scripts/check_sensitive_endpoint_audit.py`：P4 上传/建 review/重试/人工复核/管理事件若属敏感状态变更，登记 `SENSITIVE_ROUTES` + 路由内 `write_audit`（只 ID/action/短结果，不记原文/密钥）；同步 gates/README。
- `scripts/check_arch_layers.py`：`CORE_PACKAGES` 增 `compliance`（若引入）。
- `docker/app.py`/router 注册、`docs/onboarding/20-api-route-inventory.md`（若新增路由）；不改 P3 `pilotstd/llm/**`（除非发现 P3 缺陷，另列并先审；不在 P4 偷改已验收语义）。
- 不改 Web（四件套无需跑，除非误触）；不改 P1/P2 抓取写入/状态机（事件只用 P4 reconcile/调用方入口）；不改 `legal_*`/`standard*` 表。

### 9.2 顺序（关键路径；Task0 先做）

1. **P4-0 Task 0**：样例/金集模板/OCR 可行性/adoption 来源（先交证据；无金集标未验证）。
2. **P4-1**：迁移 v100（9 表）+ 状态机/常量/仓储 + 迁移 apply/rollback 测试。
3. **P4-2**：PolicyParser/上传存储 + 解析/安全测试；与 P4-1 可并行（文件不重叠，等迁移表存在后集成）。
4. **P4-3**：scope + BasisRetriever + 闸门 + snapshot/内容寻址 + 测试（依赖 P4-1 表；与 P4-2 可并行）。
5. **P4-4**：ValidationContext + Reviewer 映射 + P3 Mock 集成 + 日志关联/幂等测试（依赖 P4-3）。
6. **P4-5**：报告 + 人工复核 + 完整性闸门 + TestClient e2e（依赖 P4-2/4）。
7. **P4-6**：事件反查/年度 + 边界测试（依赖 P4-3/5；可与 P4-5 尾段并行但同文件串行）。
8. **P4-7**：全量回归/门禁/证据/文档/commit/push。

**同类问题扫描**：上传安全类（扩展名/魔数/大小/路径/压缩炸弹/编码/损坏）、状态枚举类（每个 P3 outcome、每个 item state、每个 review status）、依据闸门类（status/evidence/freshness/generation/scope/partial/no-basis/online 各失败原因）、不泄漏类（报告/日志/错误/审计/cache）、完成闸门类（缺 item/非终态/解析失败/0 条款/重试/旧 review）。

## 10. L1 任务包分析 7 项

| 项 | P4 结论 |
|---|---|
| **归属（模块/目录/端点）** | 纯逻辑 `pilotstd/compliance/`；迁移 `pilotstd/core/db/_migrate_compliance_p4.py`；最小 API `docker/api/compliance.py`（`/api/compliance/...`，admin）与路由注册；数据 `policy_document/policy_clause/compliance_review/compliance_review_item/compliance_finding/compliance_basis_snapshot/compliance_basis_text/legal_obligation/compliance_obligation_check`；不接 P5 UI/Win |
| **类别聚合（同类还有多少）** | P4 新审查域首次落地；复用已有 P1 `legal_*` 状态/新鲜度/gate、P2 标准 gate、P3 LLM 契约/预算/校验/日志；同类基础能力（DOCX/PDF 解析、上传鉴权、审计、设置）已有先例；不新建第二套 LLM/OCR/抓取状态机。新建 9 表/1 迁移，不是 9 个零散补丁 |
| **改动面与冲突点** | 新文件为主；与 P3 接口只读调用（不改 `pilotstd/llm/**`）；迁移号 100 需与整合时 main 当前号动态核对；`core.md`/schema/route 计数与 G-048/G-052；`docker/app.py` 路由注册/`20-api-route-inventory`；G-043 审计（P4 状态变更路由）；P1/P2 仅只读 gate/表；`web/` 不动；`stored_path`/原文/密钥泄漏风险点集中报告/日志/错误/审计 |
| **并行串行与关键路径** | Task0（先，研究/样例可并行）→ 迁移+仓储（关键）→ 解析器与 basis（可并行、不同文件）→ Reviewer（依赖快照/上下文）→ 报告/人工复核/e2e（依赖前两者）→ 事件/年度（依赖快照/报告）→ 回归/门禁/证据；共享文件（repository/state/service/report/API）串行；测试/证据可与实现并行但最后一起跑 |
| **验收方式（真实路径）** | §8 A1–A12：TestClient 真实上传 DOCX/PDF/TXT→审查→报告；临时 SQLite 走完整迁移+seed 合法/非法依据；真实路由/Auth/DB，不绕过；数据类副本库 apply+rollback；MockProvider/MockTransport 零真实网络；P3 62 例回归 |
| **门禁预检** | 预计新增：G-010（新文件 ≤400 有效行/函数 ≤80）、G-012（注释密度≥3%）、G-064（why 注释 0 违规）、G-047（中文 i18n/资源）、G-050（不静默吞错）、G-048/G-052（core .py 199→200；表/迁移/配置/路由计数用脚本实测）、G-043（状态变更路由审计；`SENSITIVE_ROUTES`/gates 同步）、G-033（ADR 如需）、`check_arch_layers`（新增 compliance 包）、G-018/G-043 若触配置/敏感路由；文档同批回写；`check_all --fast --guards --local` + `--ci`；提交钩子；全量回归 |
| **发版口径** | P4 为独立 feat 分支批次（`feat/legal-p4-mvp`，基于 `b287f638` 或整合后的合法基线）；不合并 main、不部署、不写生产、不开调度、不接 P5；任务包一次执行完，收口一次汇报；P4 完成只表示“合规审查 MVP 内部后端闭环”，**不等于合规审查上线/P5 完成/P4 法律质量已验证** |

## 11. 待审确认点（请一次审示；批准后按此包执行）

1. **P4 9 表 + v100**：是否需要调整表名/字段（尤其 `policy_document`/`policy_clause` 进入 P4 轻量上传表，而非复用标准上传）？默认 9 表全部建，`legal_obligation`/`compliance_obligation_check` MVP 空表标灰。
2. **状态映射**：`budget_exceeded/provider_error/disabled/config_error → item=failed`（非终态可重试），`invalid_output → invalid_output`；人工 rejected 不回退 `reviewed_ok`；`review.completed` 只表示流程完整。确认此语义。
3. **报告/人工复核**：finding 全部 pending；`pending→confirmed/rejected/fixed` 仅人工；`completed` 可包含 pending finding（报告展示复核分布）；`partial_coverage` 人工降档 `0.1/档`。确认。
4. **标准依据**：MVP 法规依据全链路；标准走同一 gate，但仅当官方全文+URL+scope/adoption 证据齐备才冻结/出 finding；否则 unverifiable；Task 0 先查 adoption 取证来源。确认不因“推荐性标准没证据”强行放行。
5. **在线查询**：实现 `OnlineBasisProvider` 适配接口（默认关闭/不自动联网），本地 gate 失败时可经显式 provider 现查并只写 P4 快照；真实在线适配器可用性 Task 0/联调标注，不用其充当测试绿。确认此默认保守口径。
6. **事件/年度**：P4 提供 `reconcile_basis_outdated`/管理入口/调用方 hook 与 annual 清单/建 pending 新 review，**不注册调度**；不修改 P1/P2 抓取表/写入路径。确认“可触发、非后台自动”的边界。
7. **API 入口**：P4 最小 admin-only backend API（含 TestClient e2e），不写 Web/Win/P5 UI；同步执行；后续 P5 接 UI/权限/异步。确认。
8. **Task 0 金集**：当前无用户制度金集；P4 不伪造金集、不宣称 80%/20% 达标，报告质量标“未验证”；需要用户提供样例/标注或授权采集（见 §7）。确认。

## 12. 未验证/明确不做（随 P4 收口如实挂账）

- 真实云端/Ollama LLM 质量、真实标准/法规在线源可用性、OCR 效果、真实金集召回/误报（无金集 → 未验证）。
- 多进程/多实例预算与并发重试、超长制度/大批量/异步任务、长时间年度运行、真实浏览器/P5 UI、部署/生产迁移回滚演练（只在副本库）。
- `obligation_missing`/`procedure_gap` 未验证不启用；`legal_obligation`/`compliance_obligation_check` 空表、不计覆盖。
- P4 完成不等于 P5/合规审查上线；不合并 main、不部署、不写生产、不开调度。

## 13. 执行结果（审阅通过后收口，2026-12-23）

- 分支 `feat/legal-p4-mvp` 基于 `b287f638`；schema v100（9 表）；不改 llm/legal/标准表；P4 后端闭环+最小 admin-only API e2e；Task0 证据已交；不接 P5 UI/Win、不合并 main、不部署、不写生产、不注册调度。
- 测试：P4 32 passed；综合回归 491 passed；Local/CI 门禁 exit 0；G-064 0；G-048=200；G-052=0；G-043/G-051 通过；证据见 `docs/audits/evidence/2026-12-23-legal-p4/README.md` 与 `p4-smoke-result.json`。
- 未验证：真实用户金集/OCR/adoption/在线/云端质量、超大批量/多进程/长跑、P5 UI/真实浏览器、生产部署演练；`obligation_missing`/`procedure_gap` 标灰不启用；P4 完成不等于 P5/合规审查上线。