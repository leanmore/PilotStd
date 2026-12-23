# 法规合规 P3 LLM 接口层验收证据（2026-12-23）

> 状态：**P3 LLM 接口层开发收口（按用户五点确认 + 三条新增硬约束）；P3 是内部接口，不是合规审查上线；P4 未实现。**
> 分支：`feat/legal-p3-llm`（基于 P2-A 收口 `202d808a`）；schema **99**（新增 v99 三表）；**未合并 main、未部署、未写生产、未开调度、未真实调用云端 LLM**。

## 1. 交付清单

- **新包 `pilotstd/llm/`**（加入 `CORE_PACKAGES`，G-057 纯逻辑约束）：`models.py`（`LlmRequest` / `LlmResponse` / `LlmCallOutcome` / `ValidationContext`）、`provider.py`（`LlmProvider` Protocol + `DisabledProvider`）、`mock.py`（零网络 `MockProvider`）、`openai_compatible.py`（`base_url` 切换、单次出站、错误短码）、`registry.py`、`prompts.py` + `prompts/review_basis_v1.json`、`structured.py`、`budget.py`、`cache.py`、`audit.py`、`outcomes.py`、`service.py`。
- **迁移** `pilotstd/core/db/_migrate_llm.py`（v99，动态下一个可用号；当前 98→99）：`llm_call_log`、`llm_daily_budget`、`llm_cache`；不建 P4 表、不改 `legal_*`/标准表/旧迁移。
- **配置/密钥**：`defaults.py` 增 9 个 `llm.*` 键（`enabled=false` 默认）；`settings_schema_llm.py` + `settings_schema.py` 注册 `llm` tab/9 字段（`llm.api_key` 为 `FIELD_PASSWORD`）；`secrets.py` 的 `EXPLICIT_SECRET_KEYS`/`ENV_NAMES` 增 `llm.api_key`（`PILOTSTD_LLM_API_KEY` 优先、`OPENAI_API_KEY` 兼容）。
- **API/设置页**：`docker/api/settings.py` GET 增 `llm`（api_key 掩码）、PUT mappings 增 `llm`（沿用 `apply_settings_payload`/`write_audit`）；`PUT /api/settings` 纳入 G-043 `SENSITIVE_ROUTES`；`_settings_sites.py` 拆出站点聚合守 G-010；Web `SettingsView`/`SETTINGS_TAB_KEYS`/`SettingsTabSchema`/三语言 locale 增 LLM tab（动态 Password 组件，无手写明文输入）。
- **文档**：`docs/architecture.md`（Schema v99）、`docs/architecture/modules/core.md`（计数 197→199）、`docs/onboarding/08/18/27`、`docs/governance/gates.md`/README、`docs/plans/2026-12-23-legal-p3-task-package-analysis.md`（执行版）、本 README。

## 2. 用户 7 点验收

| 点 | 结果 | 证据 |
|---|---|---|
| 1 契约/Provider | ✓ | `tests/unit/llm/test_provider.py`：Mock 零网络；OpenAI 兼容 POST `/chat/completions`、Bearer、`response_format=json_object`、usage；两个 base_url 同一代码分别命中；`DisabledProvider` 显式错误。 |
| 2 结构化硬校验 | ✓ | `tests/unit/llm/test_structured.py`：必填/类型/枚举/未知字段；ID 真实/属于本次请求/快照状态现行/source_url 一致；引文仅空白规范化后逐字子串；终局词只扫 verdict；非法 corpus 100% 不 ok 且无部分交付。 |
| 3 双预算/缓存 | ✓ | `budget.py` BEGIN IMMEDIATE 原子预占/结算；`test_budget_reservation_atomic_no_oversell` 4 线程仅 1 成功；calls/token 上限、0 视禁用、重试逐 attempt 预占、失败按预占计费；`cache_key` 含 prompt 版本/哈希、schema、basis hash、输入 hash、模型配置（不含 key），换 base_url/模型/温度/max_tokens 键变；仅校验通过 payload 入缓存、命中零出站/零预算并复验。 |
| 4 留痕/密钥/设置 | ✓ | `llm_call_log` 记 token/耗时/失败/attempt/哈希；不存 payload/prompt 原文/变量/响应体/密钥（成功/非法/失败测试断言）；`llm.cache.payload_json` 仅本地缓存、不是日志；secrets 加密/掩码/env 优先级/审计只键名；设置页真实 admin PUT/GET/掩码/G-043。 |
| 5 默认关闭/出站 0 | ✓ | `llm.enabled=false` 绝对优先（即使注入 Provider）；disabled 与 mock 不创建 httpx.Client；openai 缺配置 `config_error` 不出站；无 LLM 调度/import 时联网。 |
| 6 验收 | ✓ | `tests/unit/llm` 62 例；非法输出 corpus、关闭/ mock 出站 0、base_url 切换、预算原子性、迁移 apply+rollback、web type-check/lint/test/build；`p3-smoke-result.json`。 |
| 7 P4 使用边界 | ✓（契约） | P3 不建 P4 表/不写 compliance_*/不确认 finding/不判报告完成；P3 返回 `LlmCallOutcome` status/error_code/validation_errors，P4 负责映射 `invalid_output`/pending finding/报告完整性；依据闸门与快照由 P4 构建 `ValidationContext`。**P4 未实现，不宣称合规审查上线。** |

## 3. 用户三条新增硬约束（实现与测试）

1. **verdict × findings 相容**：`no_issue → findings=[]`；`potential_issue → findings≥1`；`unverifiable → findings=[] 或仅 issue_type=unverifiable`。测试 `test_verdict_findings_compatibility_matrix` + invalid corpus（`no_issue_with_findings` / `potential_issue_without_findings` / `unverifiable_finding_type`）。
2. **`legal_clause_id=null` 的 finding**：仍必须 `basis_snapshot_id` 必填、`quote_legal` 为对应快照 `text` 逐字子串；测试 `test_legal_clause_id_null_still_requires_snapshot_and_verbatim_quote`、`test_null_legal_clause_id_does_not_allow_forged_finding_without_snapshot`；无依据快照的 unverifiable 项只作 P4 item 状态，不得伪造 finding（prompt + 校验器规则 + 文档）。
3. **终局词/引文**：RE `TERMINAL_WORDS` 只扫 `verdict`；`quote_legal`/`quote_policy`/`reason`/`suggestion` 含“违法”必须通过（`test_quote_policy_with_terminal_word_is_not_misfired`、合法正例）；引文只 `normalize_quote_text` 空白折叠后连续子串，无模糊/标点删除（`test_whitespace_normalized_quote_allowed_but_no_fuzzy_punctuation_match`）。`obligation_missing`/`procedure_gap` 保留枚举但 P4 未验证前标灰不启用。
- **日志脱敏**：日志测试断言 `llm_call_log` 不含引文/条款原文/响应体/密钥；`llm_cache.payload_json` 是本地缓存（可含模型输出引文），与日志严格分离；真实 smoke 日志只含短元数据。
- **预算原子性**：`ThreadPoolExecutor` 4 并发仅 1 个预占成功；失败错误码明确；重试 2 attempts 各自预占/日志，预算不足时第二次预算门停止。

## 4. 离线验证证据（`p3-smoke-result.json`）

- 临时库、无真实网络：
  - `llm.enabled=false` + `provider=openai_compatible` + base_url/model 配齐：outcome `disabled`、`error_code=llm_disabled`、**outbound_attempts=0**、无预算/缓存。
  - enabled=true + MockProvider：`ok`（1 finding）→ 同请求第二次 `cache_hit`、`cached=true`；cache_count=1；预算 calls=1 tokens=7。
  - 非法输出（缺 `quote_legal`）：`invalid_output`、`has_payload=false`、errors 含 `missing_required_field`/`quote_legal_not_substring`；不落缓存。
  - base_url 切换：`http://127.0.0.1:11434/v1` → `.../chat/completions`；`https://api.openai.com/v1` → `.../chat/completions`；同一 Provider 代码，只改配置（MockTransport 记录，无真实联网）。
- 说明：此证据不证明真实云端输出质量或真实 Provider 可用性；生产默认关闭，不自动联网。

## 5. 测试/门禁（最终执行回填）

- `tests/unit/llm`：**62 passed**（16.69s）。
- `tests/test_secrets_governance.py` + `test_settings_scope_gate.py` + `test_settings_e2e_consistency.py`：**30 passed**（新增 LLM 掩码/加密/env/审计/G-018 schema/G-043）。
- 综合回归（含 P3/settings/secrets/法务/CLI/迁移/公告/门禁 AST）：**459 passed**（127.23s）；全量运行与门禁见 §7。
- Web 四件套：`vue-tsc -p tsconfig.app.json --noEmit` exit 0；`eslint src` exit 0（0 errors）；`vitest run src/views/SettingsView.test.ts src/components/SettingsTabSchema.test.ts` 15 passed；`vite build` exit 0。

## 6. 未验证/挂账边界

- **未真实调用云端/本地 Ollama 兼容服务**：Provider 仅 MockTransport 验证；真实网络/密钥/响应格式差异未验；不自动联网。
- **P4 未实现**：无 `compliance_review`/`compliance_review_item`/`compliance_finding`/`compliance_basis_snapshot` 表与状态机；P3 不写 finding/不标报告完成；P4 映射（invalid_output/pending）由后续实现。
- token 估算为字符上界、非精确 tokenizer；单次 Provider 不守 `max_tokens` 时实际可能超预占（后续调用被预算门阻断）；预算原子性依赖单进程/SQLite 事务，多进程/多实例需另案。
- `llm_cache` 无 TTL；键含 prompt 版本/哈希、basis hash、输入 hash、模型配置，变化即失效；`payload_json` 可能含制度引文（本地缓存，不是日志）。
- P4 未验证前 `obligation_missing`/`procedure_gap` 标灰不启用；无真实 LLM 标注金集/输出质量验收；真实浏览器设置页手工验收未做（类型/组件/构建已自动验证）。
- 不合并 main、不部署、不写生产、不开调度；P3 收口不等于 P4/合规审查上线。

## 7. 最终测试/门禁/提交回填

- **P3 单测**：`pytest tests/unit/llm -q` → **62 passed**（16.69s）。
- **secrets/settings**：`pytest tests/test_secrets_governance.py tests/test_settings_scope_gate.py tests/test_settings_e2e_consistency.py -q` → **30 passed**（8.35s）。
- **综合回归**：P3 + secrets/settings + 法务 + CLI + 迁移（latest/full/blank）+ gate AST/arch/config + 公告 95 → **459 passed**（127.23s）。
- **迁移**：`pytest tests/unit/llm/test_llm_migration.py tests/test_migrations_latest_schema.py tests/test_migrations_full.py tests/test_migrations_blank_db.py` → **130 passed**（v99 apply + 备份 rollback 通过；旧表行数不变）。
- **Local 门禁**：`bash scripts/check_all.sh --fast --guards --local` → exit **0**。
- **CI 严格模式**：`bash scripts/check_all.sh --fast --guards --ci` → exit **0**。
- **专项**：`scripts/check_g_064_intent_comments.py` → `violations=0` PASS；G-010 → `PASS: All files within size limits`；G-048 核心模块计数已同步 197→199；G-052 文档事实 0 违规（表数 67/迁移模块 55/配置键 226/事件 47）；G-012/G-047/G-050 通过。
- **Web 四件套**：`vue-tsc -p tsconfig.app.json --noEmit` exit 0；`eslint src` exit 0（0 errors；既有 warnings）；`vitest run src/views/SettingsView.test.ts src/components/SettingsTabSchema.test.ts` **15 passed**；`vite build` exit 0。
- **重要口径**：P3 测试仅使用 MockProvider/MockTransport/临时库，无真实云端调用；P4 表与审查状态机未实现；`obligation_missing`/`procedure_gap` 保留枚举、P4 未验证前不启用；未合并 main、未部署、未写生产、未开调度。
