# 33 · 法规合规审查使用说明（P5 Web + CLI 入口）

> 版本基线：P5 `feat/legal-p5-entry`（P4 `1ea7c060`，schema 100）。**合规审查是辅助工具，不是法律意见；`completed` 只表示流程完整，不代表合规；P5 只提供 Web/CLI 入口与整合准备，不表示已上线。**
> 相关证据：`docs/audits/evidence/2026-12-23-legal-p5/`；P4 边界：`docs/audits/evidence/2026-12-23-legal-p4/README.md`。

## 1. 入口

| 入口 | 状态 | 位置 |
|---|---|---|
| Web | ✅ 完整入口 | `/compliance`，侧边栏“合规审查”，**仅 admin**；非 admin 菜单隐藏、直接访问 `/403`；API 403 |
| CLI | ✅ 无头真实入口 | `python -m pilotstd.cli.commands compliance ...`（见 §2） |
| Win | ❌ 本批不做合规 UI | 理由：避免第二套上传/长报告/复核/年度 UI 与 PyQt6 打包负担；Web 完整 + CLI 无头覆盖真实路径。Win 既有功能不变；离线桌面需求后续单独立项 |

### 1.1 Web 工作流

1. 管理员登录 → 侧边栏「合规审查」→ `/compliance`。页面顶部固定免责声明与状态条（Schema、LLM 是否启用/provider/model、存储可写、质量金集缺失、义务反查灰显、无合规调度）。
2. **上传制度**：选择 DOCX/PDF/TXT（≤20MB）→「上传并解析」→ 显示解析成功/失败或未验证及条款数。无文本层扫描 PDF 在 OCR 已配置时尝试公告域 OCR（见 §3.1）；OCR 成功且过结构闸 → parsed；OCR 不可用/失败/超时/质量不足 → 仍 unverifiable、0 条款、不能审查，并显示 `ocr_*` 短码。损坏文件 failed、不生成条款。
3. **填写范围（scope）**：行业/地区/企业类型/产品/业务至少一项（逗号分隔多个值）；可选「标准采标/引用证据」（标准号 + 依据 + 证据）。无范围不能开始；推荐性标准无采标证据不会被放行。
4. 点「开始审查」→ 同步生成审查（LLM 默认 disabled 时如实落到 `failed/incomplete`，不会假通过）。历史列表在页面中；点击“查看报告”。
5. **阅读报告**：见 §3；对每条 finding 做人工复核（确认/驳回/已修复），可填备注。
6. **重试/重审**：`incomplete` 且有 `pending/invalid_output/failed` 项可“重试未完成项”；`basis_outdated` 禁 retry，显示“依据可能过期”，点“发起重审”新建 review（`supersedes_review_id` 关联旧报告，旧报告只读保留）。
7. **年度复核**：页面底部年度清单列出到期/从未完成制度；有历史 scope 时按原范围发起年度复核（`trigger_type=annual`）；无历史 scope 必须填写行业后再发起，不以空 scope 假装年审。另有“反查依据过期”：按当前状态/文本/新鲜度/generation 反查冻结快照，只标记旧 review 依据可能过期，不改快照/报告；**不注册调度、不自动运行**。
8. LLM 设置：管理员到「设置 → LLM」（`/settings?tab=llm`）显式开启/配置；默认 `llm.enabled=false`。界面先展示启用开关与运行方式（Mock 离线自检 / OpenAI 兼容服务）；选择 OpenAI 兼容服务后才显示服务地址、模型与 API Key；采样、单次输出与每日预算收在「高级设置」中按需展开。API Key 加密/掩码，不回显；真实云端默认不调。

## 2. CLI（无头真实入口）

```bash
# 上传制度并同步审查一次；0=completed，2=incomplete，1=参数/业务/IO 错误
python -m pilotstd.cli.commands compliance review \
  --file tests/fixtures/compliance/policies/sample_policy.docx \
  --scope-json '{"industry":["manufacturing"]}' --title "XX管理制度" --format json

python -m pilotstd.cli.commands compliance report --review-id 1 --format json
python -m pilotstd.cli.commands compliance retry --review-id 1
python -m pilotstd.cli.commands compliance finding --finding-id 1 --action confirmed --note "人工确认"
python -m pilotstd.cli.commands compliance status --format json
python -m pilotstd.cli.commands compliance annual-due --format json
python -m pilotstd.cli.commands compliance reconcile-basis --format json
```

- CLI 直接复用 P4 `ComplianceService`/本机 DB/配置/LLM 设置；写操作补 `write_audit`（只 ID/hash/动作/数量，不记制度原文/密钥）；本地 CLI 为操作员入口，无 HTTP 鉴权。
- `--format json` 输出完整报告（与 Web 报告同一 P4 报告结构）；`text` 输出摘要。`review` 遇到解析失败/OCR 不可用或质量不足（未 parsed）直接退出 1；LLM disabled/预算/Provider/非法输出导致未完成退出 2，**不会把未完成报成 0**。
- 证据用临时 DB/配置（`scripts/compliance_cli_evidence.py`，不碰生产）；真实运行使用本机配置/DB。

## 3. 报告怎么读（Web 与 CLI JSON 一致）

- **`completed` 只表示流程完整，不代表合规**；`reviewed_ok` 只表示“模型未发现问题，仍需人工判断”，不是“通过”；页面/文档不使用“已合规/审查通过”作为结论。
- **状态与错误**：
  - `pending`：待审查（未完成）；`invalid_output`：**模型输出未通过硬校验，未生成 finding，不代表无问题**；`failed`：审查失败（未完成，按错误码映射）；这三类绝不算通过；`incomplete` 列出未完成原因（`pending_items`/`invalid_output_items`/`failed_items`/`policy_not_parsed`/`no_policy_clauses`/`item_coverage_mismatch` 等）。
  - `unverifiable`：依据不足/无法判断（非通过）；`finding`：存在待人工复核问题；`reviewed_ok`：模型明确 no_issue（非通过）。
  - 错误码映射：`llm_disabled`（去设置→LLM）、`llm_config_incomplete`（补配置）、`llm_daily_call_budget_exceeded`/token（预算耗尽）、`timeout/network_error/http_*`（Provider 失败）、`p4_*`（输出与冻结快照不一致已整条拒绝）、`basis_outdated_review`（旧报告重审）、`scope_*`/`policy_*`（上传/范围）；不出现 `[object Object]`。
- **覆盖统计**：条款总数、`reviewed_ok/finding/unverifiable/invalid_output/failed/pending`、终态/未完成、finding 总数与复核分布（pending/confirmed/rejected/fixed）；**义务反查灰显、不计覆盖**。
- **逐条**：制度条款原文；每条 basis 冻结原文、URL、审查时状态、见证、`usable_until`、generation、`coverage_annotation`、`live_checked_at`、text hash、adoption/gate 短说明；finding 引文、理由、建议、模型 confidence + 生效 confidence、部分覆盖标记、复核状态/人/时间/备注、LLM 调用摘要。
- **质量**：无金集固定显示「质量未验证（无标注金集）」；**不计算、不宣称召回率或误报率**；未验证项不会自动变已验证。
- **部分覆盖**：`coverage_annotation` 非空的依据对应的 finding 标 `partial_coverage`、confidence 每档降 0.1、必须人工复核；系统不自动 confirmed。
- **依据过期**：旧报告标 `basis_outdated_at`/`needs_rereview`；旧快照/旧报告保留只读，提示“依据可能过期”；重审新建 review。不要把旧报告当现行依据。
- **人工复核**：finding 初始 pending；仅人工 `pending→confirmed/rejected/fixed`；rejected/fixed 不改写历史：item 仍 `finding`、review 仍可 completed，报告展示复核结论；不回退 `reviewed_ok`；重审另建 review。

### 3.1 扫描件 OCR（T2 另案接通，2026-12-23）

- **何时触发**：只有 PDF 抽不到任何文本层时才尝试 OCR；DOCX/TXT/有文本层 PDF 不走 OCR。`parse_policy` 未注入 OCR 配置（库/测试默认）保持 P4 行为 `unverifiable/no_text_or_clauses`；真实 Web API/CLI 传本机 `ocr.*` 配置才启用，复用公告域 `create_ocr_provider`（云端优先/本地优先、云↔本地回退、既有预算计数语义），不另写 OCR、不新增设置键/迁移/调度。
- **渲染与清理**：制度扫描件默认 300dpi / 最长边 4000（可用 `ocr.local_scale`/`ocr.local_max_side` 覆盖），保句末标点；清理页眉/页脚/跨页重复短行，并在 `附表/附件/附录` 边界截断主文（附表、表格、公章不进入条款）。**不改正文用字**——OCR 识别成什么就是什么；不做模糊纠错/不造条款。
- **质量闸（实测 2 页合成 300dpi 扫描：6 条、附表表格+红色公章+页眉页脚）**：条款结构 6/6=100%（假条款头 0）；6 句按既有 `normalize_quote_text`（仅空白折叠，**不删标点/不做模糊替换**）逐字命中 6/6=100%；条款内干扰 token 0；表格/公章未成为条款；单份中位 11.74s（门槛 ≤30s）。全过 → 接通。证据：`docs/audits/evidence/2026-12-23-legal-p5-ocr/`。
- **短码**（均 `unverifiable`、0 条款、不可开审，无原文/密钥/路径泄漏）：`ocr_unavailable`（无可用 provider）、`ocr_failed`（异常）、`ocr_timeout`（默认 120s 等待）、`ocr_empty`、`ocr_quality_insufficient`（无第X条/点分编号结构）。`parse_status=parsed` 后才会生成条款；质量始终 `unverified`（无金集），OCR 接通不等于质量达标。
- **Win**：T1 修复发布前 Win 打包 exe 缺本地 OCR 依赖 → 仅配置云端 OCR 时可用；无云凭据时 `ocr_unavailable`。T1 修复并重新发布后本地恢复；**不宣称 Win 已可用**。Web/Docker（镜像含 rapidocr/pypdfium2）本地 OCR 可用。
- **未验证边界**：真实手机拍/倾斜/低分辨率/重压缩、公章遮挡正文且无附表标记、跨页表格、手写/多栏/竖排、>2 页长文、云端 OCR 付费额度、真实用户制度金集；见 T2 证据 README §5。

## 4. 健康检查与运维

```bash
curl -s http://<host>/api/health                    # version / schema_version（应=100）
curl -s -b cookie http://<host>/api/compliance/admin/status   # admin
python -m pilotstd.cli.commands compliance status --format json
```

`/api/compliance/admin/status` 只读返回：`api_ready`、`schema_version`、`llm_enabled`、`llm_provider`、`llm_model`、`storage_ready`、`obligations_enabled=false`、`scheduler_registered=false`、`gold_set_status=missing`、`quality=unverified`；**绝不返回 api_key/base_url/内部路径**。

- `llm_enabled=false`：审查项会 `failed/llm_disabled`；不要期待报告 completed，先到 LLM 设置显式启用/配置。
- 存储不可写：检查 `data/compliance` 权限/磁盘；报告不会写内部路径。
- 义务反查/调度：P4/P5 不启用义务反查、不注册合规调度；`scheduler_registered=false`；年度/重审仅用户/管理入口触发。
- 日志：`llm_call_log` 只短元数据；制度原文/报告内容只在授权 DB/报告；不要把制度原文/密钥写日志。备份/迁移按既有流程（v100；回滚用迁移前备份）。

## 5. P1→P5 边界与未验证（必须如实告知使用者）

- **P1/P2**：本地法规/标准数据取决于既有采集、双见证新鲜度/generation、同步与标准依据提供器；未采集/过期/来源停用/无 L2 证据 → 依据不会放行（item 可能 `unverifiable`）。
- **P3**：LLM 默认关闭；默认无真实云端/Ollama 调用；token 估算非精确；多进程预算未验；缓存无 TTL（键含版本/哈希/配置）。
- **P4**：无用户制度金集（质量始终 unverified，不宣称 ≥80%/≤20%）；扫描件 OCR 已按 T2 另案接通（条件/边界见 §3.1；Win 依赖 T1 修复；无金集、真实多样扫描未验证）；真实标准 adoption 来源未验证；在线 provider 默认不注入/不联网；`obligation_missing`/`procedure_gap` 标灰不启用；真实云端质量/长文档/超大批量/并发/多进程未验。
- **P5**：Win 不做合规 UI；真实浏览器证据基于临时 DB/seed/MockProvider（无真实云端/无生产）；P5 终态为 Web+CLI+只读适配；**未合并 main、未部署、未 Release**；Release 以 Release 页可见为准。真实法律质量/生产部署/长跑仍需后续验收。
- **报告只读历史**：`completed`、finding 复核结论、basis_outdated 标记都不会被人工 rejected/fixed 篡改；重审必须新 review；旧快照内容寻址只增不改。

## 6. 常见故障

| 现象 | 处理 |
|---|---|
| 报告 `failed / llm_disabled` | 管理员到设置→LLM 开启并配置 provider/base_url/model；点重试 |
| `failed / llm_config_incomplete` | 补齐 provider/base_url/model；重试 |
| `failed / llm_daily_*` | 当日 calls/token 预算耗尽；调高预算或等次日；重试 |
| `failed / timeout/network/http_*` | Provider 网络/超时/HTTP 错误；稍后重试；检查 base_url/密钥 |
| `invalid_output` | 模型输出未过硬校验，未生成 finding；重试/换模型/人工核对；不代表无问题 |
| `no_usable_basis` (unverifiable) | 检查 scope、来源启用、法规现行/L2/新鲜度、标准采标证据；无依据不会调用模型 |
| `basis_outdated_review` | 旧报告依据过期；点“发起重审”，不要 retry 旧 review |
| 上传 `policy_not_ready_for_review` | 解析失败/扫描件 OCR 不可用或质量不足/0 条款；不造条款；检查文档、OCR 配置与 `parse_error` 短码（OCR 见 §3.1） |
| 年度清单无历史 scope | 页面必须填行业（逗号分隔）后才能发起；系统不会用空 scope 冒充年审 |
| 普通用户看不到菜单/403 | 合规审查仅 admin；这是预期权限，不绕过 |
