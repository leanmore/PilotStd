# P3《任务包分析》：LLM 接口层（契约 / 硬校验 / 双预算 / 留痕 / P4 接线）

> 2026-12-23（Asia/Shanghai）｜ **状态：审阅通过（2026-12-23，五点确认 + 三条新增硬约束）；已按 A0→A7 执行完成为 P3 执行版；证据见 `docs/audits/evidence/2026-12-23-legal-p3/README.md`。**
> 基线：`feat/legal-compliance-p1@202d808a`（P2-A 收口；schema **98**；`origin/main@4d55d4ef` 未动）。
> 依据：v5.1 §5（v5.14 §5.1–§5.2）、v6.4 §3.2/§4.2/§5.8/§7/§8/§9、P2 收口证据；并查阅现有 `secrets.py`、`settings_schema.py`、`docker/api/settings.py`、`SettingsView.vue`/`SettingsTabSchema.vue`、G-018/G-043/G-052/G-057 门禁与相关测试。
> 审阅通过后拟在新隔离 worktree `D:\PilotStd-wt\legal-compliance-p3`、分支 `feat/legal-p3-llm`（基于 `202d808a`）实施；**不合并 main、不部署、不自动联网**。

> **执行版追加口径（用户 2026-12-23 审阅确认）**：① `no_issue` 必须空 findings、`potential_issue` 至少一条、`unverifiable` 允许空或仅 `unverifiable` 类；② `legal_clause_id=null` 仍必须 `basis_snapshot_id` + `quote_legal` 逐字子串，无依据快照的 unverifiable 只作 item 状态不得伪造 finding；③ `obligation_missing`/`procedure_gap` 保留枚举但 P4 未验证前不启用（标灰）；④ 预算每次 attempt 各预占 1 call+token、最多 1 次重试（共 2 次出站）、原子预占不超卖；⑤ `llm.api_key` 入 secrets SSOT（`PILOTSTD_LLM_API_KEY` 优先/`OPENAI_API_KEY` 兼容）、`PUT /api/settings` 纳入 G-043；⑥ `llm.enabled=false` 任何路径不出站、数值键必须同时在 defaults+schema；日志绝不出现 `llm_cache.payload_json`/prompt 原文/变量/响应体/密钥。上述均已落实现与测试。

## 0. 一句话目标与明确不做

建立**只读、可插拔、可审计的 LLM 接口层**：Provider 协议 + Mock/OpenAI 兼容实现、结构化硬校验、日调用/日 token 双预算、缓存键与 `llm_call_log` 留痕、secrets SSOT 与设置页；默认关闭/mock 时**出站恒为 0**，必须显式开启。

**P3 不做**：不建 `compliance_review`/`compliance_finding`/`compliance_basis_snapshot` 等 P4 表；不做制度解析、依据检索、依据闸门、快照冻结、finding 落库、人工复核、报告完整性/状态机（P4）；不做 P4 报告；不调用任何真实云端 LLM（Mock 验收；真实 provider 仅实现代码与 MockTransport 测试）；不改 `legal_*` 抓取/有效性/标准链。

## 1. 按用户 7 点设计

### 1.1 契约：`LlmRequest` / `LlmResponse` / `LlmProvider` / 两个 provider + disabled

拟新增纯逻辑包 `pilotstd/llm/`（不注册 `ALL_ADAPTERS`、不注册标准能力书）：

```text
pilotstd/llm/
├── models.py              # LlmRequest / LlmResponse / LlmCallOutcome / 错误类型 / ValidationContext
├── provider.py            # LlmProvider Protocol + DisabledProvider
├── mock.py                # MockProvider（零网络）
├── openai_compatible.py   # OpenAICompatibleProvider（base_url 可切换）
├── registry.py            # build_provider(config)；无副作用、不 import 时联网
├── prompts.py             # prompt_key+version 模板注册、render、prompt_hash；不可信文本作数据字段
├── structured.py          # 结构化硬校验（见 1.2）
├── budget.py              # 双预算预占/结算；超限显式停止
├── cache.py               # cache_key 构造 + llm_cache 读写
├── audit.py               # llm_call_log 写入（仅元数据）
└── service.py             # LlmService.complete：配置门→预算→缓存→Provider→校验→日志
```

```python
@dataclass(frozen=True, slots=True)
class LlmRequest:
    prompt_key: str                       # 版本化模板名，如 "review_basis"
    prompt_version: str                   # 如 "v1"；必须与注册模板一致
    response_schema: str                  # 如 "review_finding_v1"
    variables: Mapping[str, str]          # 仅必要条款/依据文本等不可信数据，不放密钥
    basis_snapshot_hash: str              # P4 冻结依据快照的哈希；P3 只作缓存/审计维度
    policy_clause_id: str = ""            # P4 审查目标条款 ID
    review_id: int | None = None          # P4 关联；P3 只写入 llm_call_log，不建外键
    review_item_id: int | None = None
    temperature: float | None = None      # None=用配置值；实际生效值进缓存键
    max_tokens: int | None = None         # None=用配置值

@dataclass(frozen=True, slots=True)
class LlmResponse:
    provider: str
    model: str
    payload: dict[str, Any]               # Provider 解析后的 JSON 对象（尚未通过硬校验）
    prompt_hash: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    cached: bool = False
    cache_key: str = ""
    usage_source: str = "provider"        # provider | estimated | reserved

class LlmProvider(Protocol):
    name: str
    def is_available(self) -> bool: ...
    def complete(self, req: LlmRequest) -> LlmResponse: ...  # 单次出站；异常显式抛类型错误
```

- **`DisabledProvider`**：`is_available()=False`；`complete()` 抛 `LlmDisabledError`，显式报错、绝不联网。
- **`MockProvider`**：零 HTTP；测试可注入固定 payload 或 `Callable[[LlmRequest], dict]`，可注入 token 数；默认返回可校验的 `{"verdict":"no_issue","findings":[]}`；`complete()` 不影响网络。
- **`OpenAICompatibleProvider`**：`httpx` POST `{base_url}/chat/completions`；`base_url` 经 ConfigManager 读取，**换 base_url 只改配置、不改代码**；`Authorization: Bearer <api_key>` 仅在密钥非空时发送；`model`、`messages`、`temperature`、`max_tokens`、`response_format={"type":"json_object"}`；严格解析 `choices[0].message.content` JSON。超时/HTTP/网络错误映射为 `LlmProviderError(error_code, retryable)`，异常不带响应正文、不带 URL query、不带密钥。`base_url` 为空/非 http(s)/含 userinfo 或 query 时显式 `config_error`，不出站。
- **有界重试**：Provider `complete()` 是**单次出站**；由 `LlmService` 对 `retryable` 错误做有界重试（默认最多 1 次，仅 408/429/5xx/超时/网络）。这样**每次实际出站都经过同一预算预占与 `llm_call_log`**，不存在 Provider 内部隐藏重试绕过预算的路径。是否接受“重试在 service 而非 provider，以满足强预算”作为本批口径，请审。
- **错误分类（P4 据此映射状态）**：`ok` / `cache_hit` / `invalid_output` / `provider_error` / `budget_exceeded` / `disabled` / `config_error`。`LlmCallOutcome` 携带 `status`、`payload`（仅 ok/cache_hit）、`error_code`、`validation_errors`、`response`。错误码只存短码，不存原文/响应体。

### 1.2 结构化硬校验（`structured.py`，纯逻辑、可单测）

**输出 schema v1（`review_finding_v1`，P4 后续直接消费）**：

```json
{
  "verdict": "no_issue | potential_issue | unverifiable",
  "findings": [{
    "policy_clause_id": "…",
    "legal_clause_id": "… | null",
    "basis_snapshot_id": "…",
    "issue_type": "conflict | obligation_missing | outdated_reference | procedure_gap | unverifiable",
    "severity": "low | medium | high",
    "quote_policy": "制度条款逐字引文",
    "quote_legal": "依据快照逐字引文",
    "source_url": "https://…",
    "reason": "…",
    "suggestion": "…",
    "confidence": 0.0
  }]
}
```

校验器接收 `LlmRequest`、`payload` 与调用方构建的权威 `ValidationContext`（**不信任模型给出的任何事实**）：

```python
@dataclass(frozen=True, slots=True)
class BasisSnapshotView:
    snapshot_id: str
    legal_clause_id: str | None
    text: str                     # 冻结快照全文（不是当前 legal_clause 可被更新的文本）
    source_url: str
    status_at_review: str         # 冻结时状态；必须为现行

@dataclass(frozen=True, slots=True)
class ValidationContext:
    policy_clause: PolicyClauseView        # clause_id + text（P4 从真实制度条款构建）
    basis_snapshots: Mapping[str, BasisSnapshotView]  # 只含本次请求允许的依据快照
    known_legal_clause_ids: frozenset[str]  # P4 从真实 legal_clause 表读取
```

- **必填与类型**：顶层只允许 `verdict`/`findings`；每个 finding 的上述字段全部必填（`legal_clause_id` 必须存在但可为 null）；未知字段、类型不符、空字符串、`confidence` 非 bool 数值且不在 `[0,1]` → `invalid_output`。
- **ID 真实存在且属于本次请求**：
  - `policy_clause_id` 必须等于 `context.policy_clause.clause_id`（P4 只从真实制度条款建 context；不存在则不发起请求）；
  - `legal_clause_id` 非 null 时必须存在于 `context.known_legal_clause_ids`（真实 `legal_clause`），且等于对应快照的 `legal_clause_id`；快照无 legal ID 时不得伪造非 null；
  - `basis_snapshot_id` 必须在 `context.basis_snapshots`（本次请求的冻结依据集合）；不能引用其它历史快照；
  - `source_url` 必须与对应快照的 `source_url` 完全一致；`status_at_review` 非现行 → `basis_status_not_current`（P4 依据闸门已先过滤，P3 再 fail-closed 一次）。
- **引文逐字子串（不模糊）**：新增公共 `normalize_quote_text()`（与条款清洗共用规则：`NBSP/全角空格→空格`、换行/连续空白折叠、首尾裁剪；**不做**标点删除、同义改写、大小写/全半角字符级替换、模糊匹配）。对快照/条款全文与引文施加同一规范化后，`quote_policy` 非空且为 `context.policy_clause.text` 的连续子串；`quote_legal` 非空且为对应快照 `text` 的连续子串。允许跨行仅因空白折叠；不满足 → `quote_policy_not_substring` / `quote_legal_not_substring`。
- **终局词只作用于 `verdict`**：`verdict` 必须为枚举值；仅当 `verdict` 字符串出现终局法律结论词（拟 `违法 / 违规 / 不合规 / 不合法 / 合法 / 合规 / 无效 / 废止 / 失效 / 构成犯罪 / 应受处罚 / 应予处罚 / 处罚`）时记 `terminal_word_in_verdict`。**绝不扫描** `quote_policy`、`quote_legal`、`reason`、`suggestion` 或输入原文；因此 `quote_legal="违法行为…"`、`suggestion="建议整改，避免违法行为"` 均为合法输出；`verdict="构成违法"` 为 `invalid_output`。终局词表作为常量并单测锁定，审阅可调整。
- **整体丢弃**：任一 finding/字段错误 → 整个响应 `invalid_output`，**不保留部分 findings、不写缓存、不交给 P4 落 finding**；错误码与字段路径进 `validation_errors`（只放字段/错误码，不放原文）；P4 映射为 `compliance_review_item.state=invalid_output`（P4 后续实现）；预算内可由调用方重试。无自动“静默丢弃”或自动改写。
- **JSON 失败**：Provider 返回 200 但 content 非 JSON/空/缺少 choices → `invalid_output`（不是 provider_error）；网络/HTTP 错误才是 `provider_error`。
- **提示词注入边界**：`variables` 文本（制度/法规/依据）只作为不可信数据字段进入 user content；系统指令模板固定、不拼接任何来源文本；schema 约束不强求后端遵守，仍由本层硬校验兜底。

### 1.3 双预算与缓存

**配置（v6.4 §8 原键，不新增无关键）**：`llm.max_calls_per_day=200`、`llm.max_tokens_per_day=2000000`（另有 `llm.max_tokens=4096` 单次输出上限、`llm.temperature=0`）。

**持久化（P3 新迁移，拟 `llm_daily_budget`）**：`(day, scope='all')` 主键，`calls_used`、`tokens_used`、`updated_at`。与本项目 `legal_daily_budget` 同风格但**独立表/独立预算**，不占用法规抓取配额。

**每次实际出站前（含重试）**：
1. 计算预占 `estimated_prompt_tokens + effective_max_tokens`（上限式估算；`usage` 缺失时记录 `usage_source=estimated`，不伪装成真实 token）；
2. `BEGIN IMMEDIATE` 事务内检查：`calls_used+1 > max_calls_per_day` 或 `tokens_used+reserved > max_tokens_per_day` → 回滚、不调用 Provider、返回 `budget_exceeded`（错误码 `llm_daily_call_budget_exceeded` / `llm_daily_token_budget_exceeded`），写 `llm_call_log(status=budget_exceeded, tokens=0)`；**显式停止，绝不静默继续/自动改用 mock**；
3. 足够则原子 `+1 call`、预占 tokens，再出站；响应后按 Provider usage（优先）或估算结算 `actual - reserved` 差额；失败且无 usage 时按预占保守计费；若某 Provider 不守 `max_tokens` 导致实际超出，记录真实用量并让后续调用触发耗尽（单次外部超额不承诺可拦截，列为边界）。
4. 预算为 0 视为不可调用（显式 `budget_exceeded`），不把 0 当无限；日切按本地日期 `YYYY-MM-DD`（与现有 `legal_daily_budget` 口径一致，需在测试锁定时区）。
5. `cache_hit` 不占调用/token 预算，不写临时预占，仅写 `llm_call_log(status=cache_hit, cached=1, tokens=0)`。`disabled`/`config_error` 不出站、不占预算。

**缓存键（`build_cache_key`，SHA-256 规范 JSON）**必须包含：
- `prompt_key`、`prompt_version`、渲染后的 `prompt_hash`；
- `response_schema`（及 schema 版本）；
- `basis_snapshot_hash`；
- 输入标识/内容哈希：`policy_clause_id` + `variables` 规范化哈希（防止不同制度条款同依据快照碰撞）；
- **模型配置**：`provider`、规范化 `base_url`（去 userinfo/query）、`model`、生效 `temperature`、生效 `max_tokens`；**不含 `api_key`**。
- 任一维度变化 → 新键；`llm_call_log.cache_key` 只存哈希，不存原文。换 `base_url` 时键也变化（不误用旧 Provider 的缓存）。

**缓存表**：拟 `llm_cache`（`cache_key` PK、prompt_key/version、basis_snapshot_hash、provider/model、`payload_json`、created_at/last_used_at/hit_count）。**只存通过结构化硬校验的模型输出**；失败/非法输出不缓存；命中时重新做硬校验（损坏/不兼容→驱逐并按未命中处理）；不存 prompt/输入原文/API key。是否持久化响应缓存（而非仅内存）请审。
**日志与缓存分离**：`llm_call_log` 永不存 `payload`/prompt 变量/API key；`llm_cache` 只存可复用模型输出，不是日志。

### 1.4 留痕、secrets SSOT、设置页与 G-018/G-043

**新表 `llm_call_log`（P3 迁移新增；每次调用/被拒绝的调用尝试一行）**：

```text
id INTEGER PK, review_id INTEGER NULL, review_item_id INTEGER NULL,
attempt INTEGER NOT NULL DEFAULT 1,
provider TEXT NOT NULL, model TEXT NOT NULL DEFAULT '',
prompt_key TEXT NOT NULL DEFAULT '', prompt_version TEXT NOT NULL DEFAULT '',
prompt_hash TEXT NOT NULL DEFAULT '', basis_snapshot_hash TEXT NOT NULL DEFAULT '',
cache_key TEXT NOT NULL DEFAULT '',
cached INTEGER NOT NULL DEFAULT 0,
input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
usage_source TEXT NOT NULL DEFAULT '', latency_ms INTEGER NOT NULL DEFAULT 0,
status TEXT NOT NULL, error_code TEXT NOT NULL DEFAULT '',
created_at TEXT NOT NULL
```

- 记 token（输入/输出/usage_source）、耗时、`status`（含 `invalid_output`/`provider_error`/`budget_exceeded`/`disabled`/`config_error`/`cache_hit`）、`error_code`、attempt、关联 review/item（可空）、prompt/basis/cache 哈希；**不记** messages/prompt 原文/`variables`/响应正文/`api_key`/`Authorization`/带签名 URL；错误文本只短码与异常类型，不存外部响应 body。`llm_call_log` 写入失败要显式告警但不伪造成功（日志失败不阻断业务，需可观测，沿用 audit 旁路边界）。
- `review_id`/`review_item_id` 在 P3 中仅 nullable 整数、无外键（P4 表尚未建）；P4 调用时传入；P3 不写 P4 表。

**secrets SSOT**：只改 `pilotstd/core/config/secrets.py`：
- `EXPLICIT_SECRET_KEYS` 增加 `llm.api_key`；
- `ENV_NAMES["llm.api_key"]` 拟 `("PILOTSTD_LLM_API_KEY", "OPENAI_API_KEY")`（新名优先；环境变量仅读取，不回写 config）；
- 复用 `is_secret_key`/`resolve_secret`/`mask_secret`/`apply_settings_payload`；Provider 不自行读环境、不另建密钥清单；日志/异常/审计绝不包含明文。
- 已有 `tests/test_secrets_governance.py`：新增 `llm.api_key` 加密落盘、env 覆盖、掩码、不打印/不回显、`SETTINGS_SECRET_WRITE` 审计只含键名测试。

**设置页 + 配置**：
- `defaults.py` 新增：`llm.enabled=false`、`llm.provider="mock"`、`llm.base_url=""`、`llm.model=""`、`llm.api_key=""`、`llm.temperature=0`、`llm.max_tokens=4096`、`llm.max_calls_per_day=200`、`llm.max_tokens_per_day=2000000`。
- `settings_schema.py`：新增 `llm` tab；`enabled` toggle、`provider` select（mock/openai_compatible）、`base_url`/`model` input、`api_key` **`FIELD_PASSWORD`**、`temperature`/`max_tokens`/`max_calls_per_day`/`max_tokens_per_day` number；`scope="server"`、consumer 指向 `pilotstd/llm` 消费点；help 文本明确“默认关闭；开启云端会外发制度条款原文”；中文元数据按 G-047 `i18n-allow`。
- `docker/api/settings.py`：`SystemSettingsResponse` 增加 `llm: dict`；`get_settings` 返回 `llm.api_key=mask_secret(resolve_secret(cfg,"llm.api_key"))`（明文绝不回显）；`put_settings` mappings 增加 `"llm": "llm"`；沿用 `apply_settings_payload`（掩码/留空=不改、null=清除、明文仅进内存并由 ConfigManager 加密落盘）；`secret_report` 自动把 `llm.api_key` 记入 `SETTINGS_SECRET_WRITE`，`write_audit` 只记键名/类别，不记值。
- Web：`web/src/views/SettingsView.vue` 增加 `llm` tab label / `tabComponentMap` 映射到 `SettingsTabSchema`；`web/src/views/settings/constants.ts` `SETTINGS_TAB_KEYS` 加 `llm`；三语言 `zh-CN/en/zh-TW.json` 加 `settings.tabs.llm` 与 schema 标题文案；`SettingsTabSchema.vue` `LABEL_KEYS` 可加 `llm` 键（或走 fallback）；`DynamicSettingField.vue` 已支持 `FIELD_PASSWORD` → `type="password"`，不新增手写字段。
- **G-018**：动态 Password 组件+后端掩码+不回显测试；补 schema `field_type=password` 断言；`GET /api/settings` 返回 `***`（不得出现明文）。
- **G-043**：`PUT /api/settings` 已有 `write_audit` 与 `secret_report`，但当前不在 `SENSITIVE_ROUTES`。P3 拟把 `"PUT /api/settings": "S1 LLM API Key/通知/OCR 等敏感设置写入"` 加入 `scripts/check_sensitive_endpoint_audit.py::SENSITIVE_ROUTES`，让 G-043 真正校验该路径（按 AGENTS 同步 `docs/governance/gates.md` / `README`）；扩展 `test_settings_secret_write_requires_admin_and_audits` 用 `llm.api_key` 走真实 admin 鉴权、审计与掩码；不新增未审计写端点。

### 1.5 默认：disabled/mock → 出站 0；必须显式开启，不自动联网

- 默认 `llm.enabled=false` → `build_provider` 返回 `DisabledProvider`；`LlmService.complete` 在任何 HTTP/预算/Provider 之前返回/记录 `disabled`（无网络；不自动回退 mock/云端）。
- `enabled=true` 且 `provider="mock"` → `MockProvider`，仍然**出站=0**。
- `enabled=true` 且 `provider="openai_compatible"`：只有 `base_url` 与 `model` 显式配置齐全才构造 HTTP Provider；缺配置→`config_error`，不出站；未知 provider→`config_error`；无“导入即联网/启动即探活/自动发现 endpoint”。
- 无 LLM 调度任务、无后台自动调用；只有显式 `LlmService.complete` 可触发；P3 不新增定时任务。
- 验收用 `httpx.MockTransport` 计数 + “任何网络调用即抛错”的 transport 断言：disabled 与 mock 两种配置下 outbound count = 0；只有显式 openai_compatible 测试路径才会“出站”（到 MockTransport，不是真实网络）。

### 1.6 验收（Mock 单测为主；不真实调用云端）

1. **契约/Provider**：`MockProvider` 单测；`OpenAICompatibleProvider` 使用 `httpx.MockTransport` 验证 POST URL `/chat/completions`、Bearer header、model/messages/schema、JSON 解析、usage、超时/429/500 错误映射；**两个不同 `base_url` 仅改配置、同一 provider 代码分别命中两个 endpoint**。
2. **结构化硬校验（非法输出 100% 丢弃）**：逐字段缺省/错型/未知字段/ID 不存在/ID 不在本次依据/状态非现行/source_url 不符/引文非子串/空引文/终局词在 verdict/JSON 非对象/空 findings 规则等参数化 corpus；每条断言 `status="invalid_output"`、`error_code` 非空、`payload` 不交付、无 `llm_cache` 写入、`llm_call_log.status=invalid_output`；**终局词反例**：`quote_legal`/`quote_policy`/`suggestion`/`reason` 含“违法”必须通过（不得误杀原文）；`verdict` 含终局词必须 invalid。P4 尚未建，因此“标 invalid_output”在 P3 体现为 outcome/日志；P4 接线后映射 `compliance_review_item.state=invalid_output`。
3. **双预算**：调用数达上限、token 预占超上限、恰好用满边界、重试占用、失败计费、预算 0、缓存命中不耗预算；每例断言超限时 outbound count 不再增加、`status=budget_exceeded`、`error_code` 明确、P4 将保持未审（不写无问题）；用事务/并发测试验证预占不超卖（可在单进程内多线程或顺序模拟；跨进程边界注明）。
4. **缓存键**：分别改 `prompt_version`、`prompt_hash`、`basis_snapshot_hash`、`provider`/`base_url`/`model`/`temperature`/`max_tokens`/`response_schema` 时 key 必须变化；改 `api_key` 不应改变 key 且绝不出现在 key/日志；相同输入命中缓存→不再出站、`cache_hit` 日志、无预算消耗；非法输出不入缓存。
5. **关闭出站 0**：`llm.enabled=false`、`llm.enabled=true+provider=mock`、`openai_compatible` 但缺 base_url/model 三种情况均断言 outbound=0；无自动联网/无导入时请求。
6. **日志/密钥/审计**：成功/失败/invalid_output/provider_error/budget_exceeded/disabled/cache_hit 都有 `llm_call_log`（含 token、latency、status、error_code）；表中/日志/审计/GET settings/异常字符串不出现 prompt 原文、条款原文、响应正文、`api_key`、Authorization；`llm.api_key` 加密落盘、掩码回显、仅键名审计；`test_secrets_governance`/G-018/G-043 通过。
7. **设置页真实路径**：真实 `PUT /api/settings`（admin）保存 `llm.api_key`/开关/provider/base_url → `GET /api/settings` 掩码、`SETTINGS_SECRET_WRITE` 审计、`SettingsTabSchema`/schema 含 `llm` tab、`llm.api_key` field_type=password；`SettingsView` 构建与测试。前端变更按 AGENTS 四件套（type-check/lint/test/build）。
8. **迁移**：当前 schema 98 → 下一版（落地时动态，预计 99）新增 `llm_call_log`/`llm_daily_budget`/`llm_cache`；临时副本库 apply + 备份 rollback，旧表行数/schema 对象不变；动态版本测试，不写死。
9. **非目标**：不测真实云端、不测 P4 报告状态机；MockProvider 通过不等于真实模型合规结论；P3 不宣称 P4 完成。

### 1.7 P4 将来怎么用（LLM 只读、只出 pending finding；闸门/快照/报告完整性不在 LLM 手里）

- **P4 先做**（P3 之外）：上传/解析制度 → 依据检索 → 依据闸门（`check_document_basis`/`check_standard_basis`）→ 冻结 `compliance_basis_snapshot`（内容寻址全文+hash+status_at_review+source_url）→ 组 `ValidationContext` 与 `LlmRequest`（带 `basis_snapshot_hash`、`policy_clause_id`、`review_id`/`review_item_id`）→ 调 `LlmService.complete`。
- **P3 返回**：`LlmCallOutcome` + 唯一 `llm_call_log` 行；`ok/cache_hit` 的 payload 已过硬校验、可交给 P4；`invalid_output` / `budget_exceeded` / `provider_error` / `disabled` / `config_error` 由 P4 映射到 `pending/failed/invalid_output`（具体状态由 P4 状态机定），**不能**被当 `reviewed_ok`/无问题。
- **P4 落库**：仅当 P3 `ok/cache_hit` 且通过 P4 自己的再次闸门/快照一致性检查后，P4 在**自己的事务**里写 `compliance_finding`（初始 `review_status='pending'`；`verdict=no_issue` 才可为 `reviewed_ok`；`potential_issue` findings 必须 pending）；P3 不写 finding/review/snapshot、不改 `legal_validity`/`standard_validity`。
- **P3 不做**依据选择、依据闸门、快照冻结/内容寻址、现行性判断、人工确认/报告完整性、`completed` 判定；`ValidationContext` 由 P4 从真实 DB/冻结快照构建（`known_legal_clause_ids` 来自真实 `legal_clause`；`basis_snapshots` 仅本次允许集合）；P3 只做硬校验，不替 P4 放行。
- **可复现**：P4 负责把 `prompt_set_version`、`llm_config_snapshot`、`basis_snapshot_hash`、输入快照全文落库；P3 的 `prompt_hash`/`cache_key`/`llm_call_log` 只是审计与缓存辅助；temperature=0 也不承诺云端逐字复现，报告只能标“输入快照可复现”。
- **事件驱动重审**：后续由 P4 监听 `legal_validity`/标准公告/generation 变化，从 `compliance_basis_snapshot` 反查旧 finding/report；P3 不负责该链路。

## 2. 任务包分析（L1 七项）

### 2.1 归属（模块/目录/端点/表）

- 新纯逻辑包：`pilotstd/llm/`（加入 `scripts/check_arch_layers.py::CORE_PACKAGES`；受 G-057 纯逻辑 import 约束，**禁止** PyQt6/FastAPI/docker/pilotstd.ui/pilotstd.platform；不注册 `ALL_ADAPTERS`/标准能力书）。
- 迁移：`pilotstd/core/db/_migrate_llm.py` + `_constants.py`/`migrations.py` 注册（当前 98，下一版动态）；**新增表** `llm_call_log`、`llm_daily_budget`、`llm_cache`；不建 P4 表、不改既有表。
- 配置/密钥：`pilotstd/core/config/{defaults,settings_schema,secrets}.py`。
- API：复用 `docker/api/settings.py` 的 `GET/PUT /api/settings` 与 `/api/settings/schema`/`metadata`（admin）；不新增未授权路由；`PUT` 已有 `write_audit`，拟纳入 G-043 `SENSITIVE_ROUTES`。
- Web 设置页：`web/src/views/SettingsView.vue`、`views/settings/constants.ts`、`components/SettingsTabSchema.vue`（可选 label）、三语言 locale；不新增独立页面。
- 测试：`tests/unit/llm/`（契约/provider/structured/budget/cache/audit/service/迁移/设置）；现有 `tests/test_secrets_governance.py`、`tests/test_settings_*`、G-018/G-043 回归；无真实云端测试。

### 2.2 类别聚合（同类问题一次扫全）

- **所有出站**：仅 `OpenAICompatibleProvider` 可持有 `httpx` 客户端；`MockProvider`/`DisabledProvider` 零网络；`LlmService` 是唯一调用入口；不新增 scheduler/background/import-time 网络。
- **所有失败**：`invalid_output`（JSON/shape/ID/引文/终局词）、`provider_error`（网络/HTTP/超时/鉴权）、`budget_exceeded`、`disabled`、`config_error`、缓存异常；统一落 `llm_call_log`，无静默 pass/return。
- **所有字段**：schema 必填/类型/枚举/未知字段/ID/引文/status/source_url 全量硬校验；不靠模型自报；任一错误整条丢弃。
- **所有设置**：9 个 `llm.*` 键全部进 defaults+schema+GET/PUT；`llm.api_key` 走 secrets SSOT/加密/掩码/审计；没有第二份密钥/默认值清单。
- **所有缓存维度**：prompt 版本/哈希、basis 快照 hash、输入、模型配置、schema；缓存只写校验通过 payload；cache hit 预算/日志一致。
- **所有预算路径**：首呼、重试、失败、invalid、cache、disabled、cap=0、跨日；同一预占/结算函数，禁止旁路。
- 本轮无既有 LLM 代码可复用；P3 新包；P4 未实现不混入。

### 2.3 改动面与冲突点

- 新增：`pilotstd/llm/*`；`tests/unit/llm/*`；迁移/迁移测试；本分析及 P3 任务包/证据/ADR（如 G-033 要求，拟登记 Accepted ADR，编号动态）。
- 小改：`core/config/{defaults,settings_schema,secrets}.py`；`docker/api/settings.py`；`web/src/views/SettingsView.vue`、`constants.ts`、`SettingsTabSchema.vue`（若加 label）、`locales/{zh-CN,en,zh-TW}.json`；`scripts/check_arch_layers.py`、`scripts/check_sensitive_endpoint_audit.py`（若加入 settings 路由）；文档 `architecture.md`、`architecture/modules/core.md`（新迁移文件 +1）、`onboarding/08/27/18-schema`、`testing/testing-baseline`、`governance/gates.md`→`README`（改脚本时）、`capabilities_registry.md`（重生成）；`docs/plans/2026-12-23-legal-p3-task-package-analysis.md`（本文件）。
- 冲突/风险：`defaults.py`/`settings_schema.py`/`secrets.py` 是共享热点，P2 收口后无未提交改动（HEAD `202d808a`），P3 新 worktree 基于该提交避免与 P2 收口混写；`docker/api/settings.py` 与 `SettingsView.vue` 已有大量 schema/路由测试，必须同步 GET/PUT/schema/locale 四侧避免 `test_settings_e2e_consistency`/`test_settings_scope_gate` 失败；新迁移会改变表数/迁移数/`CORE_PACKAGES` 文档计数，需 G-052/G-048 同批；改 G-043 脚本触发 gates.md→README 联动；G-010：`service.py`/`structured.py`/`settings.py` 需拆小文件守行数；G-012/G-064 新文件中文 docstring/why 注释；G-047 中文 help/错误码用 `i18n-allow` 或英文码；G-040/055 前端新增文案/样式走 locale/令牌；不要修改 P1/P2 的 legal 表/标准链/抓取预算。
- 不动：`standards`/`standard_validity`/`legal_*` 主数据与迁移；P4 表；生产库/调度/密钥文件。

### 2.4 并行串行与关键路径

| 节点 | 交付 | 依赖 | 写范围（拟定） |
|---|---|---|---|
| A0 审阅 | 本分析确认口径/契约/schema；用户批准前不写码 | — | 仅本文件 |
| A1 迁移/DB | `_migrate_llm.py` + 三表 + 动态版本 + 副本 apply/rollback 测试 | A0 | `core/db`、迁移测试、docs 计数 |
| A2 契约/Provider | `models/provider/mock/openai_compatible/registry/prompts` + MockTransport/base_url/出站0 测试 | A0；可与 A1 并行（不碰 DB） | `pilotstd/llm/{models,provider,mock,openai_compatible,registry,prompts}.py`、tests |
| A3 结构化校验 | `structured.py` + `normalize_quote_text` + invalid corpus/终局词/引文测试 | A2 的 models/context 定稿 | `pilotstd/llm/structured.py`、`legal/normalization.py`（小改）、tests |
| A4 预算/缓存/日志 | `budget/cache/audit` + 双预算/缓存键/日志/失败路径测试；用 A1 表 | A1、A2 | `pilotstd/llm/{budget,cache,audit}.py`、tests |
| A5 Service/设置 | `service.py` 编排；secrets/settings schema/API/web tab/locale/权限/审计/G-018/G-043 | A2–A4；A1 配置键 | `pilotstd/llm/service.py`、config、docker settings、web settings、scripts 敏感清单、tests |
| A6 P4 接线契约 | P4 usage/状态映射/ValidationContext builder 接口约定与文档；不实现 P4 | A3–A5 | `docs/plans/...`、P3 契约测试 |
| A7 收口 | 全套测试、本地/CI 门禁、证据、commit/push（不合并/不部署） | A1–A6 | 文档/证据/提交 |

- 关键路径：**A0 审阅 → A1/A2 → A3+A4 → A5 → A7**；A1 与 A2 可并行（独立写范围），A3/A4 在契约冻结后可并行不同文件；同一 worktree 建议单写者串行合并以免 `defaults/secrets/settings` 与测试冲突。P4 不纳入 P3 实施，避免关键路径膨胀。
- 每个节点先失败测试后实现；每次提交前跑门禁；不把 P3 当 P4。

### 2.5 验收方式（真实路径）

- **真实迁移路径**：temp 库由 v98 建库 → apply v99（动态版本）→ 校验三表/旧表行数不变 → 备份恢复回 98；`tests/test_migrations_full.py`/`latest_schema`/`blank_db` 回归；不写死版本。
- **真实设置路径**：FastAPI TestClient admin 登录 → `PUT /api/settings` 写 `llm.*`（含 api_key）→ `GET /api/settings` 掩码；`GET /api/settings/schema`/metadata 返回 `llm` tab；`SETTINGS_SECRET_WRITE` 审计只含键名；`GET /api/settings`/审计/日志无明文；非 admin 被拒；G-018/G-043 与 `test_settings_e2e_consistency`/`test_settings_scope_gate`/`test_secrets_governance` 全过。
- **真实 Service 路径（无外部网络）**：temp DB + `ConfigManager` + `LlmService.complete`（MockProvider）→ 行落 `llm_call_log`/`llm_cache`/`llm_daily_budget`；覆盖成功/非法/预算/缓存；`disabled`/`mock` 下 `httpx` outbound=0。
- **base_url 切换**：`OpenAICompatibleProvider` + `httpx.MockTransport`；配置 A/B base_url 分别请求各自 `/chat/completions`，业务代码不变；校验请求头/体/返回解析；不真实联网。
- **前端四件套**：`web` 的 type-check/lint/test/build（若改动 Vue/locale）；设置页 schema 渲染/密码输入测试。
- **不做的验收**：真实云端调用、真实 LLM 效果/标注金集（P4）、真实生产调度/长期预算、P4 报告完整性。

### 2.6 门禁预检（实现批必须逐项过）

- G-010 有效行/函数 ≤80/文件 ≤400（新文件拆分：models/provider/structured/budget/cache/audit/service 小模块；`settings.py` 已有大文件不得再膨胀，新增尽量以 schema 驱动；如必须改大文件先评估）；
- G-012 中文 docstring/注释密度；G-064 守卫/异常/config_switch 紧邻 why 注释；G-050 禁止静默吞错（except 需日志/显式状态）；G-047 中文硬编码（schema help/错误码用 `# i18n-allow` 或英文枚举码）；G-040/G-055 前端中文文案走 locale/设计令牌；
- G-018 密码字段掩码；G-043 `PUT /api/settings` 纳入敏感清单并 `write_audit`；G-051 权限矩阵（复用 admin 路由）；G-012 SQL schema 校验（新表名/列出现在迁移）；
- G-052 文档漂移：新 `llm.*` 配置键必须在 defaults；`/api/...` 文档引用真实路由；表数/迁移模块数/COUNT_CLAIMS 更新（`scripts/check_docs_drift.py --fix` 后人工核）；
- G-048 `pilotstd/core` 模块数 +1（新迁移）；G-057 `CORE_PACKAGES`/架构层；G-033 ADR（如触发架构变更，登记 Accepted ADR）；G-037 文档触发；G-032/G-056 文档健康/死链；
- 改 `scripts/check_sensitive_endpoint_audit.py` 时同步 `docs/governance/gates.md`→`README`；重跑 `scripts/generate_capabilities.py`；迁移版本与 `docs/onboarding/18-schema-migrations.md`/`architecture.md` 同步；
- 门禁命令：`bash scripts/check_all.sh --fast --guards --local` 与 `--ci` 严格模式、G-064 专项、ruff/mypy、web 四件套；不绕过/不新增无理由 noqa/skip。

### 2.7 发版口径

- **P3 是内部接口批次，不单独发版/不部署/不合并 main**；拟在新分支 `feat/legal-p3-llm` 基于 `202d808a` 开发，P3 收口后停留在 feat；不改变默认行为（`llm.enabled=false`）因此不会给生产造成损失，但**没有 P4 就没有用户可用的合规审查价值**，不得宣称“P3 完成=合规审查上线”。
- 预计 **1 个 feat 批次（可拆 A1 迁移、A2–A6 接口 2 个提交）**；在 P4（上传/依据/快照/finding/报告）与 P5（入口）集成后，才按版本发布流程合并 main；P3 单独合并会留下无消费者的设置页/表，不建议。
- 本批无版本号/tag/Release 变更；与 P2-A 收口提交关系：基于 `202d808a`，不改 P1/P2 已发布 main。

## 3. 待审确认点（批准后按此直接做）

1. **表与 schema**：新增 `llm_call_log`、`llm_daily_budget`、`llm_cache` 三表；`review_id`/`review_item_id` 为 P3 nullable 占位、无 FK；迁移版本落地时动态（当前 98→预计 99）。是否同意？
2. **结构化 schema/终局词**：`verdict ∈ {no_issue,potential_issue,unverifiable}`；`findings` 字段/`issue_type`/`severity`/`confidence` 如 §1.2；终局词仅扫 `verdict`、词表如 §1.2；`quote_*` 仅空白规范化后精确子串，不做模糊；`legal_clause_id` 可 null 但非 null 必须真实且匹配快照；`status_at_review` 非现行即 invalid。是否同意？
3. **预算/重试/缓存**：Provider 单次出站、Service 有界重试（默认最多 1 次），每次出站预占调用+token；失败无 usage 按预占保守计费；`max_* = 0` 视为禁用；缓存只存硬校验通过的 payload 并在命中时复验；`cache_key` 含 prompt 版本/哈希、basis 快照 hash、输入 hash、模型配置（不含 key），换 base_url 键变。是否同意？
4. **设置/密钥**：`llm.*` 9 个 v6.4 键；`llm.api_key` 入 `secrets.py` `EXPLICIT_SECRET_KEYS`/`ENV_NAMES`（`PILOTSTD_LLM_API_KEY` 优先，`OPENAI_API_KEY` 兼容）；settings tab 默认 admin；`PUT /api/settings` 加入 G-043 `SENSITIVE_ROUTES`。是否同意？
5. **边界**：P3 只做接口层，不真实调云端；真实 provider smoke 留待有显式凭据/明确指令后；P4 的 `review_item.state=invalid_output`/findings/report 状态机不在 P3 实现；不合并 main、不部署。是否同意？

> 若上述 1–5 批准，直接按 §2.4 实施并回写本分析为执行版 + P3 任务包/证据；当前工作树仅新增本分析文件，未改代码、未提交、未推送。

## 4. 执行结果（审阅通过后 A0→A7 收口，2026-12-23）

- **分支/基线**：`feat/legal-p3-llm` @ 基于 `202d808a`；schema 99；不合并 main、不部署、不写生产、不开调度。
- **A1**：`_migrate_llm.py`（`llm_call_log`/`llm_daily_budget`/`llm_cache`）；副本 apply+备份 rollback 测试；旧表不变。`CORE_PACKAGES` 增 `llm`；`settings_schema_llm.py` 为 `core` 新增 .py → 架构计数 197→199。
- **A2/A3/A4/A5**：`pilotstd/llm/` 全套（契约/Provider/硬校验/双预算/缓存/日志/Service/outcomes/prompts）；9 个 `llm.*` 默认键、`llm.api_key` secrets、LLM 设置 tab、G-018 密码组件/掩码、G-043 `PUT /api/settings` 纳入敏感清单；web 设置页/三语言。
- **A6/P4 边界**：P3 只交付接口与 `LlmCallOutcome`；P4 表/审查流程/报告完整性未实现；`ValidationContext` 由 P4 将来从真实 DB/冻结快照构建。`obligation_missing`/`procedure_gap` 保留枚举、P4 未验证前标灰。
- **验收**：`docs/audits/evidence/2026-12-23-legal-p3/README.md`；离线 smoke `p3-smoke-result.json`（disabled outbound=0、mock ok/cache_hit、invalid_output 丢弃、base_url 切换）；最终测试/门禁数字见证据 README §7。
- **未验证**：真实云端/本地兼容服务、P4 映射、真实 LLM 质量、多进程预算、长跑；不宣称合规审查上线。