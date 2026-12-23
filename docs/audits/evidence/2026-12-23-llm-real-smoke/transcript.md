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
