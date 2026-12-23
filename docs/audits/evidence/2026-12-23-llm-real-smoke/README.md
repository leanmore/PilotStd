# T3 · 真实 LLM 冒烟（DeepSeek）证据（2026-12-23 准备 / 2026-12-24 实跑）

> **结论：真实 LLM 冒烟已执行并通过（仅仓库合成样例）：DeepSeek `deepseek-chat`、`temperature=0`、`https://api.deepseek.com` → review completed、2 条 finding 全部过硬校验、预算/日志/结算一致；无金集、真实制度质量仍未验证。**
> 凭据只在进程环境变量中短暂存在，未写入本目录/日志/仓库；证据只记录 base_url 的 host 与 model，不含 key。
> 任务包 V1 三线之一；T1（Win OCR 发布）与 T2（制度 OCR）不在本目录。

## 1. 真实运行摘要（r4，最终证据）

- 脚本：`scripts/compliance_llm_real_smoke.py --mode run --max-calls 10 --out …/real-deepseek-2026-12-24-r4.json`
- 临时 PathSet/DB/存储；不启动 app/调度/采集；`temporary_env=true`、`production_writes=false`、`scheduler_started=false`。
- endpoint host `api.deepseek.com`（`https://api.deepseek.com`；P3 拼 `/chat/completions`，未重复 `/v1`）；model `deepseek-chat`；provider `openai_compatible`；temperature 0；预算 `max_calls_per_day=10`、`max_tokens_per_day=200000`、`max_output_tokens=1024`。
- 合成 fixture：`tests/fixtures/compliance/policies/smoke_policy_synthetic.txt`，sha256 `3ba5f995…f55756`，2 条款（**合成冲突样例**：公司无需许可即可生产 / 未取得许可也可生产且无需责令改正）。
- 结果：`status=completed`、`real_call=true`、`review_status=completed`、`completed=true`、`incomplete_reasons=[]`。
- 覆盖：`total_items=2`、`finding=2`、`reviewed_ok=0`、`unverifiable=0`、`invalid_output=0`、`failed=0`、`pending=0`、`terminal=2`。
- findings：2 条 `conflict`、`severity=high`、`review_status=pending`、`confidence_raw=0.95`、`confidence_effective=0.95`、`partial_coverage=false`；quote_policy/quote_legal 逐字匹配制度/冻结依据，`source_url` 与快照一致。
- `llm_call_log`（每次调用 1 行）：2 行 `status=ok`、`error_code=""`、`usage_source=provider`、`cached=0`；input tokens `621/625`，output `194/203`；latency `2961/3347 ms`。
- 预算：`llm_daily_budget` → `calls_used=2`、`tokens_used=1643`（= 621+194+625+203），上限 calls 10 / tokens 200000；无 `budget_exceeded`；预占按字符估算 `2816/2822` tokens（含 max_output 1024），结算回实际 1643；口径见 `token-estimate.json`。
- 缓存：临时新库首次调用 `cached=false`（符合设计：无既有缓存条目；未测 cache-hit；本次未把缓存命中当通过条件）。
- 人工质量评（AI-assisted，非独立人工签字）：`manual-quality-review-deepseek.json` → 2/2 finding 判读正确、引文逐字、无越界引用、建议可操作；**overall pass（仅合成冒烟）**；无金集，召回/精确/误报仍 `unverified`。

## 2. 真实运行过程与无效输出处理（如实记录）

| 运行 | fixture / prompt | 结果 | 说明 |
|---|---|---|---|
| r1 `real-deepseek-2026-12-24.json` | 旧 fixture（两条均为合规表述，非冲突） / v1 | completed；2 ok；reviewed_ok=1、unverifiable=1、finding=0 | 流程/预算/日志通过，但**没有 finding**，无法验证 finding 硬校验；说明旧合成样例不含冲突，不是放宽校验的理由 |
| r2 `…-r2.json` | 合成冲突 fixture / v1 | incomplete；`invalid_output=2`、`policy_clause_not_found`（2/2） | **invalid_output 率 100%**：v1 prompt 只给 `policy_clause` 文本与 `basis_snapshots`，没有给 `policy_clause_id`；模型只能猜测 → P3 硬校验拒绝。**属于 prompt/schema 缺陷，不是模型能力结论；未放宽硬校验** |
| r3 `…-r3.json` | 合成冲突 fixture / **v2** | completed；2 ok；finding=2、invalid_output=0；2 条 conflict | 修复后通过；finding 过硬校验 |
| r4 `…-r4.json` | 合成冲突 fixture / v2；证据补充 finding 文本字段 | completed；2 ok；finding=2、invalid_output=0 | **最终证据**；人工质量评依据 |

### prompt 修复（在分支上，不改硬校验）
- 新增 `pilotstd/llm/prompts/review_basis_v2.json`（v1 保留给既有通用测试/历史）：`required_variables` 增 `policy_clause_id`；system 明确要求 `findings[].policy_clause_id` 必须逐字等于 `data.policy_clause_id`，snapshot/legal/source_url 必须取自对应快照。
- `pilotstd/compliance/reviewer.py`：`PROMPT_VERSION="v2"`；`build_request` variables 增 `policy_clause_id=str(policy_clause["id"])`；新 review 的 `prompt_set_version=review_basis@v2`，旧 review 的 v1 历史不变。
- 新增回归 `tests/unit/compliance/test_p4_prompt_v2.py`：锁真实 ID 进入变量、prompt 版本 v2、渲染内容含 ID；`test_p4_review.py` 等通过。
- **未改** P3 结构化硬校验/P4 二次核对/quote 逐字规则/预算/日志语义。

## 3. 安全与防泄漏

- 凭据仅 `PILOTSTD_LLM_API_KEY` 环境变量（运行命令时临时设置，结束即 unset）；未写入 config（临时 `config.json` 的 `llm.api_key=""`）、未写本目录/日志/transcript/回复；证据只记 endpoint host `api.deepseek.com` 与 model。
- 只发送仓库固定合成 fixture；脚本无 `--file` 参数；不发送真实制度/生产数据；云端仅收到合成制度 + 测试 seed 法规文本。
- 临时 PathSet/DB/存储；不 import `docker.app`、不启动任何调度/采集、不写生产。
- 证据中 finding 文本只来自合成 fixture/合成依据；不含 prompt 全文、响应原文或密钥。测试用假 key 与本次实跑均验证无 `api_key` 字段/值落盘。
- 调用统计：r1–r4 合计 8 次真实请求（每次独立临时库、每库上限 10 calls；合计低于 10）；合计 provider tokens 5786（r1 1058 + r2 1433 + r3 1652 + r4 1643）。无超额/无生产调用。

## 4. 证据文件

- `preflight-deepseek.json`：preflight ready（credential_present=true、host=api.deepseek.com、model=deepseek-chat、no_network=true）。
- `real-deepseek-2026-12-24.json`（r1 无 finding）、`…-r2.json`（v1 invalid_output）、`…-r3.json`（v2 通过）、`…-r4.json`（最终，含 finding 文本）。
- `manual-quality-review-deepseek.json`：填充后的质量评（reviewer=AI-assisted，非独立人工；合成冒烟范围）。
- `token-estimate.json`：离线估算 vs 实际 provider usage 对照（无网络）。
- `transcript.md`：命令/退出码/结果摘要（无密钥）。
- `preflight.json`/`run-blocked.json`/`mock-selfcheck.json`/`manual-quality-review.template.json`：准备阶段证据（保留）。
- 代码/测试：`scripts/compliance_llm_real_smoke.py`（增 finding 文本字段，合成专用）、`pilotstd/compliance/reviewer.py`、`pilotstd/llm/prompts/review_basis_v2.json`、`tests/unit/compliance/test_p4_prompt_v2.py`、fixture 更新为冲突样例。

## 5. 未验证 / 边界

- **无用户金集**：真实制度召回率/精确率/误报率仍 `unverified`；本次 2/2 仅是对合成样例的冒烟判读，不代表真实制度质量，不宣称准确率。
- 真实长文/多条款/多轮重试/超时/限流/云端错误码、云端计费与数据保留、提示注入对抗、缓存命中（本次仅 cache miss）、多进程预算并发未验证。
- DeepSeek 真实调用已发生（合成数据）；生产仍 `llm.enabled=false`，未部署、未开调度；本轮证据不改变生产默认关闭边界。
