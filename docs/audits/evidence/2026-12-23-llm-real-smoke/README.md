# T3 · 真实 LLM 冒烟准备证据（2026-12-23）

> **结论：T3 准备完成（脚本/步骤文档/测试/preflight/mock 逻辑自检）；真实 LLM 冒烟未执行，阻塞于用户提供 Ollama 地址+模型名或云端凭据。不宣称真实输出质量。**
> 任务包 V1 三线之一；T1（Win OCR）与 T2（制度 OCR）独立，不在本目录。

## 1. 本批实际结果

| 项 | 结果 | 证据 |
|---|---|---|
| 脚本 | `scripts/compliance_llm_real_smoke.py`（preflight/mock_selfcheck/run；临时 PathSet/DB；固定合成 fixture；预算 10 calls / 200000 tokens；凭据只从 env 读） | 代码 + `tests/cli/test_llm_smoke_script.py`（6 passed） |
| 步骤文档 | `docs/onboarding/34-llm-real-smoke.md` | 用法/安全/证据/人工质量评/边界 |
| 本地 Ollama | **不可达**（`URLError`）；只 GET `127.0.0.1:11434` 的本机 tags 探测，未发送制度/提示/密钥 | `preflight.json` → `ollama_probe.reachable=false` |
| 凭据 | `LLM_SMOKE_BASE_URL`/`LLM_SMOKE_MODEL`/`PILOTSTD_LLM_API_KEY`/`OPENAI_API_KEY` 均未设置（只检查存在性） | `preflight.json` / `run-blocked.json` |
| `preflight` | exit 2 / **blocked**；缺 `base_url`、`model`；`no_network=true`、`real_call=false` | `preflight.json`、`transcript.md` |
| `run`（无凭据） | exit 2 / **blocked**；`real_call=false`；未创建 review、未调用 provider、未写 `llm_call_log` | `run-blocked.json` |
| `mock_selfcheck` | exit 0；provider=mock、`real_call=false`；合成 fixture 解析 2 条款；2 条 `llm_call_log`；预算 `calls_used=2`、`tokens_used=30`；`completed=true`（**仅流程/逻辑自检**） | `mock-selfcheck.json` |
| 真实 LLM 调用 | **未执行（阻塞：等用户提供 Ollama 地址/模型名或云端 key）** | `run-blocked.json` |
| 输出质量人工评 | **pending（未评）**；模板已备，不能伪造 pass | `manual-quality-review.template.json` |

## 2. 安全与防泄漏

- 临时 `PathSet`/临时 DB/临时存储；不 import `docker.app`、不启动调度/采集；`scheduler_started=false`、`production_writes=false`。
- 固定 `tests/fixtures/compliance/policies/smoke_policy_synthetic.txt`，**脚本无 `--file` 参数**；云端只可能收到合成样例；不接受真实制度。
- 凭据只从进程环境 `PILOTSTD_LLM_API_KEY`/`OPENAI_API_KEY` 读取（本地 Ollama 可无 key）；临时 `config.json` 的 `llm.api_key` 为空；不读取生产 `config.json`。
- 证据不写凭据值、不写完整 base_url（只 host/port/kind）、不写 prompt/响应正文；`llm_call_log` 只输出短元数据。测试用假 key 验证 stdout/JSON 均不含该值、无 `api_key` 字段。
- `--probe-ollama` 仅 GET 本机 本机 Ollama tags 探测地址；默认 `preflight` 零网络；`run` 无凭据时直接 blocked，不回退 mock。

## 3. 待用户提供（唯一阻塞项）

二选一：

1. **本地 Ollama**：`LLM_SMOKE_BASE_URL=http://127.0.0.1:11434/v1` + `LLM_SMOKE_MODEL=<已拉取模型名>`（无需 key；建议先预热，provider 默认单请求 60s 超时）。
2. **云端 OpenAI 兼容端点**：base_url + model + 通过环境变量 `PILOTSTD_LLM_API_KEY` 提供凭据（不要贴到对话/证据/仓库）；**只发送合成 fixture**。

拿到后执行（步骤见 `docs/onboarding/34-llm-real-smoke.md`）：

```powershell
python scripts/compliance_llm_real_smoke.py --mode run --out docs/audits/evidence/2026-12-23-llm-real-smoke/real-<endpoint>.json
```

再人工填 `manual-quality-review.json`（四项 pass/notes + overall；不达标如实写）。

## 4. 复跑与测试

- `python -m pytest tests/cli/test_llm_smoke_script.py -q` → **6 passed**（无真实网络；fake key 防泄漏；mock 自检；无凭据 blocked；预算参数校验）。
- `preflight`/`run` 无凭据输出见 `transcript.md`；原始 JSON 即证据。
- 未新增设置键/迁移/调度；不改 VERSION/CHANGELOG；不合并/PR（由 root 合并回写）。

## 5. 未验证 / 风险

- 真实 LLM 调用、真实输出结构化校验通过率、真实质量、延迟/超时、长文/多条款、云端计费与数据保留政策、多进程预算并发均 **未验证**。
- mock 自检只证明脚本接线/临时环境/日志/预算/模板工作；**不是真实 LLM 质量证据**。
- 60s 单请求超时为 P3 既有默认；本地 Ollama 冷启动可能超时（文档建议预热）；若真实端点需要更长超时，需另案评估（本批不新增设置键）。
- T3 的 blocked 不阻塞 T1/T2；也不得以本准备状态替代 T1/T2 的任何结论。
