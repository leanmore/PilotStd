# 34 · 合规真实 LLM 冒烟（T3 准备；真实调用待用户提供端点/模型/凭据）

> 本页是 **P3/P4 真实 LLM 冒烟的准备手册**，不是“真实 LLM 已验收”的声明。  
> 当前批次：**真实调用未执行（blocked）**——本机没有 Ollama 地址/模型，也没有提供云端凭据；只完成脚本/preflight/mock 逻辑自检。证据见 `docs/audits/evidence/2026-12-23-llm-real-smoke/`。

## 1. 目的与红线

- 目标：用**一份合成的小制度**在临时库跑一次真实 `openai_compatible` 审查，观察 `llm_call_log`、预算消耗、结构化硬校验结果，并留人工质量评。
- **只允许合成样例**：脚本固定读取 `tests/fixtures/compliance/policies/smoke_policy_synthetic.txt`，**不接受任意 `--file`/政策文本参数**；云端只发这份合成样例，绝不发真实制度文件。
- **不碰生产**：脚本只建临时 `PathSet`/临时 DB/临时存储，不 import `docker.app`、不启动调度/采集、不读生产 `config.json`、不写生产库/配置。
- **凭据不落盘**：真实运行只从进程环境读取（`PILOTSTD_LLM_API_KEY` 或 `OPENAI_API_KEY`）；不写进临时配置、不打印、不进证据；只在预检报告里给布尔值。
- **真实调用不做默认**：`preflight`/`mock_selfcheck` 默认零网络；无凭据时 `run` 直接 `blocked`（exit 2），绝不回退 mock 假装真实。
- **预算小**：默认 `max_calls_per_day=10`、`max_tokens_per_day=200000`、`max_tokens=1024`，仅本次临时库有效；不改设置键/默认值。
- **不自动判质量**：`completed` 仅流程完整；人工质量评模板 `manual-quality-review.template.json` 需人填（status 保持 pending）。

## 2. 当前批次实测（2026-12-23）

| 检查 | 结果 |
|---|---|
| 本地 Ollama 进程/`127.0.0.1:11434` 的本机 tags 探测 | 不可达（`URLError`；仅探测本机 本机 Ollama tags 探测地址，未发送任何制度/提示/密钥） |
| `LLM_SMOKE_BASE_URL` / `LLM_SMOKE_MODEL` / `PILOTSTD_LLM_API_KEY` / `OPENAI_API_KEY` | 均未设置（只检查存在性，不打印值） |
| `--mode preflight --probe-ollama` | exit **2 / blocked**；缺 `base_url`、`model` |
| `--mode run` | exit **2 / blocked**；`real_call=false`、`no_network=true`；未创建 review、未写 `llm_call_log` |
| `--mode mock_selfcheck` | exit **0**；`real_call=false`、`provider=mock`；合成 fixture 解析 2 条款、2 条 `llm_call_log`、预算 `calls_used=2`；**仅逻辑自检，非真实模型质量** |
| 真实 LLM 质量 | **未验证 / 等用户提供**（无 Ollama 地址/模型名或云端凭据） |

## 3. 使用步骤（拿到凭据后）

### 3.1 本地 Ollama（推荐先跑；无需 key）

```powershell
# 前置：本机已运行 Ollama 且已拉取模型；示例模型名按实际替换
# ollama pull qwen2.5:7b; ollama serve
$env:PYTHONIOENCODING = "utf-8"
$env:LLM_SMOKE_BASE_URL = "http://127.0.0.1:11434/v1"   # OpenAI 兼容路径，注意 /v1
$env:LLM_SMOKE_MODEL = "qwen2.5:7b"                    # 按实际模型名

python scripts/compliance_llm_real_smoke.py --mode preflight --probe-ollama
python scripts/compliance_llm_real_smoke.py --mode preflight
python scripts/compliance_llm_real_smoke.py --mode run `
  --out docs/audits/evidence/2026-12-23-llm-real-smoke/real-ollama.json
```

首次调用可能包含模型加载时间；当前 provider 默认单请求 60 秒超时；建议先 `ollama run <model> "ok"` 预热后再跑。只发送合成 fixture。

### 3.2 云端 OpenAI 兼容端点（只发合成样例）

```powershell
$env:PYTHONIOENCODING = "utf-8"
$env:LLM_SMOKE_BASE_URL = "https://<your-endpoint>/v1"
$env:LLM_SMOKE_MODEL = "<model-name>"
$env:PILOTSTD_LLM_API_KEY = "<secret>"   # 只经环境变量；不要贴到对话/命令记录/证据/仓库

python scripts/compliance_llm_real_smoke.py --mode preflight
python scripts/compliance_llm_real_smoke.py --mode run `
  --out docs/audits/evidence/2026-12-23-llm-real-smoke/real-cloud.json
# 结束清理环境变量（PowerShell）：Remove-Item Env:PILOTSTD_LLM_API_KEY
```

云端凭据缺失时 `preflight`/`run` 都明确 `missing=["credential"]`，不发起网络。云端 HTTP 非 200 / 超时 / 非法输出会按 P3 既有语义进 `llm_call_log`、报告可能 `incomplete/invalid_output`；脚本不掩盖，仍输出证据。

### 3.3 逻辑自检（不联网，可随时复跑）

```powershell
python scripts/compliance_llm_real_smoke.py --mode mock_selfcheck `
  --out docs/audits/evidence/2026-12-23-llm-real-smoke/mock-selfcheck.json
```

`mock_selfcheck` 用临时 DB + 固定合成 fixture 走完整 P4 流程（provider=`mock`，零网络），只验证临时环境/日志/预算/模板接线；**不要把它当真实 LLM 证据**。

## 4. 脚本输出与证据

- `--mode preflight`：`status=ready|blocked`、`missing`、`endpoint.kind=local|cloud|invalid`（只给 host/port，不给完整 URL）、`credential_present`、预算、`ollama_probe`（仅 `--probe-ollama`）。不创建 DB、不调用模型。
- `--mode run`：真实调用（只合成样例）后输出报告摘要、`llm_call_log_rows`（只短元数据：id/attempt/provider/model/cached/tokens/latency/status/error_code/created_at，不含 prompt/响应/密钥）、`budget_usage`、`structured_validation`（coverage、逐项 state、调用状态、是否有 `invalid_output`）、`manual_quality_review` 模板；`status=completed|incomplete|blocked`。
- 退出码：`preflight` ready 0 / blocked 2；`mock_selfcheck` completed 0 / 否则 1；`run` completed 0 / incomplete 2 / blocked 2；参数/IO 错误 1。  
  **`completed` 只表示审查流程完整，不代表合规或输出质量达标。**
- 证据：`preflight.json`、`run-blocked.json`、`mock-selfcheck.json`、`manual-quality-review.template.json`、`transcript.md`；真实运行后再落 `real-*.json` 并人工填质量评。

## 5. 人工质量评怎么填（真实 run 后）

1. 打开本次 `real-*.json` 的 `manual_quality_review`，复制为 `manual-quality-review.json`（或填写同名字段）。
2. 逐项填 `verdict_accuracy` / `quote_support` / `unsupported_claims` / `usefulness`（`pass=true|false` + `notes`），并填 `reviewer`、`reviewed_at`、`overall`。
3. 特别核对：
   - 模型 verdict 与制度/依据是否相符；
   - finding 引文是否逐字来自制度/依据（P4 硬校验是否拒绝不合法引用；`invalid_output` 是否如实显示）；
   - 是否存在依据不支持/臆造的结论；
   - 输出对人工是否有用（不把 `completed` 当质量通过）。
4. **质量不达标就写不达标**，不要为绿而填 pass；无真实运行则保持 `pending`。

## 6. 边界与未验证

- 本批只做准备与 mock 逻辑自检；**真实 LLM（Ollama/云端）未调用、真实输出质量未验证**，等用户提供 Ollama 地址/模型名或云端 key。
- 脚本不新增设置键/迁移/调度；不改 P3/P4/P5 业务语义；不把真实制度发送到云端；不读取生产密钥/配置。
- 未验证：真实端点延迟/超时、模型上下文长度、长制度/多条款、多进程预算并发、真实云端计费与数据保留政策、人工质量评本身。
- T1（Win 本地 OCR）与 T2（制度 OCR）独立推进；T3 不阻塞它们，也不以 T3 的准备状态替代它们的结果。
