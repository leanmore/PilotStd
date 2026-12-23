# T3 真实 LLM 冒烟 · 执行记录（2026-12-23）

> 结论：**真实冒烟未执行（阻塞：等用户提供 Ollama 地址/模型名或云端凭据）**。本批只完成安全准备、preflight 与 mock 逻辑自检；不把 mock 当真实结果，不宣称真实质量。

## 命令与退出码

```powershell
$env:PYTHONIOENCODING="utf-8"
python scripts/compliance_llm_real_smoke.py --mode preflight --probe-ollama --out docs/audits/evidence/2026-12-23-llm-real-smoke/preflight.json
# exit 2 (blocked)
python scripts/compliance_llm_real_smoke.py --mode run --out docs/audits/evidence/2026-12-23-llm-real-smoke/run-blocked.json
# exit 2 (blocked; real_call=false; no network)
python scripts/compliance_llm_real_smoke.py --mode mock_selfcheck --out docs/audits/evidence/2026-12-23-llm-real-smoke/mock-selfcheck.json
# exit 0 (mock logic self-check only; NOT real)
```

## preflight 摘要

- status: **blocked**；real_call: **false**；no_network: **false**
- missing: `base_url, model`
- credential_present: `false`；endpoint.kind: `invalid`
- 本地 Ollama 探测（仅 GET 本机 Ollama tags 探测地址，未发送制度/提示/密钥）: reachable=`false`, error_type=`URLError`
- 预算上限: max_calls_per_day=`10`, max_tokens_per_day=`200000`, max_output_tokens=`1024`

## run 阻塞摘要

- status: **blocked**；real_call: **false**；no_network: **true**
- 未创建 review/未调用 provider/未写 llm_call_log；缺 base_url/model（若云端还须凭据）。

## mock 自检（仅逻辑，非真实）

- provider=mock；real_call=false；completed=`true`；review_status=`completed`
- 合成 fixture: `tests/fixtures/compliance/policies/smoke_policy_synthetic.txt`；sha256=`422366bde2723340f9048aedacfc117f96e13edc3ca796b858fb2df07368751d`；clauses=`2`
- llm_call_log 行数=`2`；budget calls_used=`2`、tokens_used=`30`
- 结构化校验 coverage: `{"total_items": 2, "reviewed_ok": 2, "finding": 0, "unverifiable": 0, "invalid_output": 0, "failed": 0, "pending": 0, "terminal": 2}`
- 人工质量评: **pending（等待真实运行后人工填写；本批未评）**；模板见 `manual-quality-review.template.json`。

## 待用户提供（阻塞项）

- 本地 Ollama：地址（如 `http://127.0.0.1:11434/v1`）+ 模型名；无需 key。
- 或云端 OpenAI 兼容端点：base_url + model + 凭据（通过环境变量 `PILOTSTD_LLM_API_KEY` 提供；不要贴到对话/证据/仓库）。
- 云端只允许发送本合成 fixture；不得发真实制度文件。

> 原始 stdout 的 JSON 与落盘 JSON 一致；敏感值从不打印/落盘。`preflight.json` 里无 api_key 字段；Ollama 探测无任何制度内容发送。

---

## 2026-12-24 · 真实 DeepSeek 实跑（用户提供端点/模型/凭据；key 不记录）

```powershell
$env:PILOTSTD_LLM_API_KEY = "<redacted: only env>"   # 运行后立即 unset；不落文件/日志
$env:LLM_SMOKE_BASE_URL = "https://api.deepseek.com"
$env:LLM_SMOKE_MODEL = "deepseek-chat"
python scripts/compliance_llm_real_smoke.py --mode preflight --out .../preflight-deepseek.json   # exit 0 / ready
python scripts/compliance_llm_real_smoke.py --mode run --max-calls 10 --out .../real-deepseek-2026-12-24.json      # r1 exit 0, completed, finding 0
# 改合成 fixture 为明确冲突；r2 exit 2: invalid_output 2/2 policy_clause_not_found（v1 缺 policy_clause_id）
# prompt v2 修复后：
python scripts/compliance_llm_real_smoke.py --mode run --max-calls 10 --out .../real-deepseek-2026-12-24-r3.json  # exit 0, finding 2
python scripts/compliance_llm_real_smoke.py --mode run --max-calls 10 --out .../real-deepseek-2026-12-24-r4.json  # exit 0, final
```

- preflight：ready；endpoint host=api.deepseek.com；model=deepseek-chat；credential_present=true；no_network=true；预算 10/200000/1024。
- r1：completed；2 ok；reviewed_ok=1、unverifiable=1、finding=0；输入 517/515，输出 13/13；latency 2546/2337ms；tokens_used=1058。
- r2（v1 + 冲突 fixture）：exit 2；incomplete；invalid_output=2、`policy_clause_not_found`（2/2）；input 515/519，output 197/202，latency 2915/2771ms，tokens_used=1433。诊断：v1 prompt 没给 `policy_clause_id` → 模型猜 ID → 硬校验拒绝；未放宽校验。
- prompt v2：`review_basis_v2.json`（required `policy_clause_id` + system 逐字使用真实 ID）；`PROMPT_VERSION=v2`；`build_request` 加 `policy_clause_id`；`test_p4_prompt_v2.py` 1 passed。
- r3（v2）：exit 0；completed；2 ok；finding=2、invalid_output=0；input 621/625，output 197/209，latency 2877/2974ms，tokens_used=1652。
- r4（v2，final）：exit 0；completed；coverage finding=2/invalid_output=0/failed=0/pending=0/terminal=2；2 findings conflict/high/pending，quote 逐字、confidence 0.95/0.95、source_url 一致；2 ok 行 input 621/625、output 194/203、latency 2961/3347ms、cached=false、usage_source=provider；budget calls 2/10、tokens 1643（=实际和）；人工质量评见 `manual-quality-review-deepseek.json`（AI-assisted；合成冒烟；非金集/非独立人工）。
- 凭据检查：证据/日志/transcript/仓库均不含 key；只记录 host/model；运行后 env 已清除。