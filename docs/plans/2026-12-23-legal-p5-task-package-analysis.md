# 法规合规 P5 入口与收尾 · 任务包分析

> 2026-12-23（Asia/Shanghai）｜ **状态：审阅通过（六点照批 + 三条钉死口径）；已按批准在 `feat/legal-p5-entry` 执行并收口（执行版）；证据见 `docs/audits/evidence/2026-12-23-legal-p5/README.md`。**
> 基线：P4 收口 `1ea7c060`（`origin/feat/legal-p4-mvp`，基于 P3 `b287f638`）；新隔离 worktree `D:\PilotStd-wt\legal-compliance-p5`、分支 `feat/legal-p5-entry`（基于 `1ea7c060`）。整项整合在 P5 验收后另建 `feat/legal-compliance-integration`。
> 已查阅：`docs/plans/2026-12-22-legal-compliance-plan-v6.4.md` §6/§7/§8/§9（P5=入口与收尾）、P4 任务包与验收证据、`web/src/router.ts`/`router.test.ts`/`AppLayout` 权限与侧边栏、`web/src/api/http.ts` 与现有 API 模块、`web/src/views/*` 与三语 locale、`web/playwright.config.ts`/`e2e/*`、`pilotstd/cli/commands/{__init__,legal}.py`、`docker/api/compliance.py`、`pilotstd/compliance/{service,report,events}.py`、`docs/onboarding/{03,08,18,19,20,27}`、`.github/workflows/ci.yml`（version/tag/release/frontend-e2e）、`scripts/{bump_version,version}.py`、Win/PyQt6 入口与现有 CLI/Win 清单。

> **执行版追加口径（用户 2026-12-23 批准）**：① 报告措辞：completed=流程完整≠合规；reviewed_ok 不写“通过”；不出现“已合规/审查通过”；无金集显示「质量未验证（无标注金集）」且不计算/不宣称召回率/误报率；义务反查灰显不计覆盖；② 错误态必须可见：invalid_output 写「模型输出未通过硬校验，未生成 finding，不代表无问题」；incomplete 列原因；basis_outdated 禁 retry 提示重审；partial_coverage 强制人工复核；错误码不得显示 `[object Object]`；③ 整合分支不得丢任何既有验证：P1–P4 回归照跑、bump_version --check、PR CI 绿后再注意 main push CI 并发纪律；已发布只以 Release 页可见为准。均已落实现/测试/文档。

## 0. 结论与推荐范围

**推荐**：**Web 为完整正式入口（必须）**；**CLI 为真实可跑的无头入口（做）**；**Win 本批不新增独立合规审查页（不做，明确挂账）**。理由：

- 合规审查是管理端工作流（上传制度、看长报告、逐条人工复核、年度/重审清单），Web 已有 Auth/CSRF/设置/三语/组件/路由权限与真实浏览器 e2e 基础；**不能只交 TestClient/组件测试**，必须有真实浏览器走真实后端。
- CLI 复用 P4 `ComplianceService` 做上传/审查/报告/复核/事件，给无浏览器/批处理/运维一条真实可跑路径；成本低且不复制 Web 逻辑。Win 现有 PyQt6 主窗口是查询/下载/归档桌面端，新增上传/报告/复核/年度整套 UI 会产生第二套状态机入口与打包 hiddenimports/截图验收负担，且 v6.4 P5 是“**按需**”；Web 已完整覆盖，CLI 覆盖无头；因此 Win 保持现有功能、不冒充已接入合规审查；后续确有离线桌面需求单独立项（不擅自做减法：P5 交付的是已声明的 Web+CLI 入口，Win 边界明确写出）。
- P5 **不改 P1–P4 已验证语义**、不加表/不改 schema（仍 100）、不新增 `llm.*`/设置键、不注册调度、不写生产。为让 Web 有历史列表/年度清单/健康状态，**仅新增 3 个只读 admin GET 适配端点**（不改任何 P4 写/状态/校验/预算/报告语义）：
  1. `GET /api/compliance/reviews`：review 列表摘要（id/policy id+title/status/completed/basis_outdated/needs_rereview/created/completed/计数）；无正文/密钥/路径。
  2. `GET /api/compliance/admin/annual-due`：包装现有 `events.annual_review_due`，附 `suggested_scope`（该制度最近一次 review 的 scope）与最近 review id；只读。
  3. `GET /api/compliance/admin/status`：健康就绪信息（schema_version、llm_enabled/provider/model、storage_ready、obligations_enabled=false、scheduler_registered=false、gold_set_status=missing、api_ready）；绝不返回 api_key/base_url 凭据/路径。
  - 年度复核：Web 用 `annual-due` 的 `suggested_scope` 调既有 `POST /api/compliance/reviews`（`trigger_type=annual`，run=true 或 false+retry）；不改变 P4 `POST /admin/annual-review` 语义（仍保留，P4 测试不动）。无历史 scope 的 due 项要求用户在页面填 scope，不以空 scope 假装年审。
  - 重审：既有 `POST /reviews` + `trigger_type=basis_outdated` + `supersedes_review_id`；旧报告只读保留；不改写旧记录。
  - 只读 GET 全部 `@require_role("admin")`；无新写端点、无需新增 G-043 写审计项；G-051 仍须 0 缺口；路由/文档计数动态更新（预计 171→174 唯一路径、188→191 route×method、router 模块仍 51）。

**P5 结束状态（请审确认）**：按本包交付 `feat/legal-p5-entry`（Web+CLI+只读适配+文档+真实浏览器证据）；验收后创建 `feat/legal-compliance-integration`（基于最新 `origin/main` 合并 P5）+ **一个 PR** + 版本 bump 准备 + PR CI 绿；**不执行合并 main、不打 tag、不发 Release/不部署/不写生产**——最终合并/Release 等你在 P5 收口报告后明确放行（遵守本批“仍不合并 main”边界；如你希望 P5 直接完成合并/Release，请在审包时明确授权）。

## 1. 用户入口

### 1.1 Web（完整入口，必须）

- **路由**：`/compliance`（名称 `ComplianceReview`），`meta: { titleKey: 'nav.compliance', icon: 'pi pi-file-check', showInSidebar: true, sidebarOrder: 8.5, permission: 'admin' }`；侧边栏仅 admin 可见，普通用户直接访问跳 `/403`；页面内所有 API 401/403 有明确错误态（不白屏）。同步更新 `router.test.ts`（EXPECTED_PATHS、admin 路由、sidebar 13→14、sidebarOrder 唯一）与 `web/src/locales/{zh-CN,en,zh-TW}.json`（`nav.compliance` + `compliance.*`）。
- **组件拆分**（避免单文件膨胀；全部走 i18n，不硬编码中文；复用 PrimeVue/现有样式变量）：
  - `web/src/api/compliance.ts`：类型 + `uploadPolicy`（FormData 字段 `file` + `title`）、`listReviews`、`getReport`、`createReview`、`retryReview`、`reviewFinding`、`getAnnualDue`、`createAnnualReview`（复用 POST /reviews）、`getStatus`；不新增 axios 实例，复用 `http`（CSRF/401/Abort 语义）。
  - `web/src/utils/complianceErrors.ts`：把 FastAPI `detail`（`{code}`/字符串）/网络错误映射为 i18n 文案；绝不显示 `[object Object]`；保留短 `code` 供支持。
  - `web/src/views/ComplianceView.vue`：页面壳（状态条/免责声明/上传与范围/历史选择/报告/年度/健康）。
  - `web/src/components/compliance/ComplianceUploadCard.vue`：文件选择（accept `.docx,.pdf,.txt`）、标题、scope 五字段（行业/地区/企业类型/产品/业务，逗号分隔标签，至少一项非空）；可选标准采标证据行（standard_number、adoption_basis 下拉、adoption_evidence 文本）；上传/解析结果；解析失败/扫描件显示原因且禁用“开始审查”。
  - `web/src/components/compliance/ComplianceReportPanel.vue`：状态/覆盖/质量/免责声明/逐条 items/findings/basis/LLM 调用摘要/复核按钮/重试/重审。下设 `ComplianceFindingCard.vue`（finding + basis + 人工复核）与 `ComplianceCoverageCards.vue`（覆盖统计/质量）可独立测试。
  - `web/src/components/compliance/ComplianceAnnualPanel.vue`：年度 due 清单（policy/title/last completed/reason/suggested_scope）、逐项“发起年度复核”、无 scope 时范围表单；另含“依据反查/标记依据过期”管理动作（调既有 `/admin/reconcile-basis`，二次确认，结果只显示命中数量）。
- **主流程**：
  1. 上传制度（FormData `file`，docx/pdf/txt；≤20MB）→ 显示 `parse_status`/`clause_count`/短错误码；扫描件/损坏→红色“解析失败/未验证，不生成条款，不能审查”；成功后进入范围+开始审查。
  2. 范围表单（至少一项 scope；standard_adoptions 可选；提交前校验）。点“开始审查”→ `POST /api/compliance/reviews`（同步；按钮 loading 防重；显示阻塞错误：未解析 409、LLM 未启用/config/预算等最终在 report 中如实展示）。
  3. 报告：默认选中刚生成的 review；左侧/上方历史列表（`GET /reviews`）可切换；展示状态、覆盖、质量、items、findings、basis、llm 调用摘要。
  4. 人工复核：finding 初始 `pending`；只有 pending 显示“确认 / 驳回 / 已修复”按钮 + 可选备注；请求后以返回 report 刷新；终态不显示按钮；非法转移给出映射错误；`partial_coverage` 显示“部分覆盖·须人工复核”且无自动确认入口。
  5. 重试/重审：存在 `pending/invalid_output/failed` item 且非 basis_outdated → 显示“重试未完成项”（POST retry）；`basis_outdated_at/needs_rereview` → 禁用 retry，显示“依据可能过期”+“发起重审”（POST reviews，`trigger_type=basis_outdated`, `supersedes_review_id=旧id`, 原 scope）；年度 due → 年度面板创建新 `trigger_type=annual` review（原 scope；无则先填）。
  6. LLM 未启用/配置不完整：report 显示 `failed`+`llm_disabled`/`llm_config_incomplete`，提示并提供“前往设置→LLM”链接（`/settings?tab=llm`，admin）；不把 failed 显示成通过。
- **前端权限/类型/错误态**：
  - 类型：`ItemState = pending|reviewed_ok|finding|unverifiable|invalid_output|failed`；`ReviewStatus = pending|running|incomplete|completed|failed`；`FindingReviewStatus = pending|confirmed|rejected|fixed`；`IssueType` 含 conflict/outdated_reference/unverifiable/obligation_missing/procedure_gap（UI 对后两者不显示为已启用）；`ComplianceReport` 对应 P4 JSON（review/policy/coverage/items/findings/llm_calls/quality/disclaimer）；`BasisSnapshot` 含 text/URL/status_at_review/adopted_witness/usable_until/based_on_generation/coverage_annotation/partial_coverage/live_checked_at；`quality` 的 `unverified` 用字符串字面类型。
  - **错误态映射必须可见且不可误读**：`invalid_output` = “模型输出未通过硬校验，未生成 finding；可重试，不代表无问题”；`failed` 按 error_code 映射（`llm_disabled`→设置未启用；`llm_config_incomplete`→配置不完整；`llm_daily_call_budget_exceeded`/token→当日预算耗尽；`timeout`/`network_error`/`http_429/http_5xx`→Provider 调用失败；`no_usable_basis` 为 item=unverifiable 非 failed；`p4_payload_mismatch`/`p4_*`→输出与冻结快照不符已整条拒绝）；`incomplete` = 流程未完成，列 reasons（`pending_items`/`invalid_output_items`/`failed_items`/`policy_not_parsed`/`no_policy_clauses`/`item_coverage_mismatch`）；`invalid_finding_transition`/`basis_outdated_review`/`nothing_to_retry`/上传 4xx 逐个映射；网络/5xx 显示通用可读错误+重试；所有错误都走可见 `.err-msg`/banner，不只 toast。
  - **禁止文案**：不得出现“已合规/合规通过/审查通过/无风险”；`reviewed_ok` 只能写“模型未发现问题（仍需人工判断）”；`completed` 固定写“流程完成 ≠ 合规结论”；`unverifiable` 写“依据不足/无法判断，未通过”。

### 1.2 CLI（真实无头入口，做）

- 新增 `pilotstd/cli/commands/compliance.py`，在 `pilotstd/cli/commands/__init__.py` 注册顶层 `compliance` 子命令（`python -m pilotstd.cli.commands compliance ...`；与既有 `legal` 同主入口）；写操作写 `write_audit`（短元数据，不记原文/密钥）。
- 最小命令集（真实可跑、不依赖 Web/HTTP）：
  - `compliance review --file <docx|pdf|txt> --scope-json '<json>' [--title] [--format text|json]`：上传+parse+同步审查；输出报告摘要/完整 JSON；**退出码：0=completed；2=incomplete（如 LLM 未启用/预算/失败，明确未完成）；1=参数/业务/IO 错误**。`--scope-file` 可替代 JSON 内联。
  - `compliance report --review-id <id> [--format text|json]`。
  - `compliance retry --review-id <id>`；`compliance finding --finding-id <id> --action confirmed|rejected|fixed [--note ...]`。
  - `compliance annual-due [--format]`；`compliance reconcile-basis`；`compliance status`（只读健康）。
- CLI 用真实 P4 `ComplianceService`/`ConfigManager`/临时或本机 DB（测试 monkeypatch `_get_db`/`_load_config` 用临时库；不碰生产）；`--data-dir` 不新增；证据用临时 host_paths 包装脚本（同 P1 CLI 证据惯例）。不修改 P4 service 语义。
- 测试 `tests/cli/test_compliance_cli.py`：真实 main() 派发、上传 fixture、review 成功/disabled exit 2、report JSON、finding 复核、非法 transition、no secrets/原文 in logs、audit action 记录；CLI 不进 G-043 路由扫描（无 HTTP 路由）。

### 1.3 Win（本批不做独立合规 UI；明确边界）

- **判断**：P5 不新增 Win 合规审查页面/上传/报告/复核 UI，也不改 Win 打包 spec/能力书；Win 继续既有查询/下载/归档/公告/设置等功能。合规审查请用 Web；无头/批量用 CLI。
- 理由：v6.4 P5 为“入口按需”；Win 是 PyQt6 桌面端且无 Web 的文档上传/长报告/复核交互基础；再做第二套会复制 P4 状态机入口、引入 PyInstaller hiddenimports/截图/真机验收与维护分叉；当前不宣称 Win 已接入合规审查。该边界写入使用说明/证据；如后续要离线桌面审查，单独立项评估。

### 1.4 只读适配（不改变 P4 语义）

- 仅新增 §0 的 3 个 admin GET；不新增/修改写端点、DB 表/迁移、校验/预算/缓存/报告结构、`llm_call_log`、P1/P2 抓取语义；原 P4 32 测试 + 综合 491 必须继续全绿。
- `GET /reviews` 列表只返回安全摘要；`GET /admin/annual-due` 返回既有 due + `suggested_scope`（读取最近 review scope，无则 `null`）+ `has_scope`；`GET /admin/status` 只读 health；全部 admin + 不返回原文/密钥/内部路径。G-051 检查；不纳入 G-043 写审计（非状态变更）。

## 2. 报告呈现（Web 必须完整；CLI JSON 同 P4 报告）

- **全局**：顶部固定免责声明「辅助审查工具，不构成法律意见/终局结论；finding 须人工复核；未验证项不改写为已验证」；`review.completed` 只表示**流程完整**，不是合规通过。
- **状态区**：review 状态徽标（completed/incomplete/pending/running/failed）；`incomplete` 显红/橙 banner + `incomplete_reasons` 可读映射；`basis_outdated_at`→“依据可能过期，旧报告仅作历史参考”；`needs_rereview`→提示重审；`quality.gold_set_status=missing`→醒目“质量未验证（无标注金集）· 不计算/不宣称召回率或误报率”；`coverage.obligations` 灰“义务反查未启用/未验证，不计覆盖”。
- **覆盖统计**：总条款数、`reviewed_ok/finding/unverifiable/invalid_output/failed/pending` 七数、terminal/incomplete、findings 总数、复核分布 pending/confirmed/rejected/fixed；`completed` 仅在全部终态时显示；不得把 `invalid_output`/`failed`/`pending` 归入通过。
- **逐条制度条款**：clause_no/path、**原文全文**、item state 徽标 + verdict、错误码可读说明、attempt_count、llm 调用摘要（attempt/status/error_code/token/latency，无 prompt/密钥）；每条款恰一条；不按“只看 finding”折叠掉 `reviewed_ok/unverifiable/invalid_output/failed`。
- **finding**：issue_type/severity、quote_policy/quote_legal、reason、suggestion、`confidence_raw` 与 `confidence_effective`（partial 显示 penalty 与降档说明）、`partial_coverage` 徽标“部分覆盖·须人工复核”、`review_status`（pending/confirmed/rejected/fixed）、reviewer/reviewed_at/note；仅 pending 可操作；rejected/fixed 仍显示 item=`finding` 与复核结论，不显示“通过”。
- **依据快照**：每条 basis 原文全文、`source_url` 可点击（`target="_blank" rel="noopener noreferrer"`，不执行 HTML）、`text_hash`、`status_at_review`、`evidence_level`、`adopted_witness`、`usable_until_at_review`、`based_on_generation_at_review`、`coverage_annotation`、`partial_coverage`、`live_checked_at`、`status_checked_at`/`text_obtained_at`、`metadata` 的 adoption/gate 短说明；非现行状态不会进快照，旧报告只靠 `basis_outdated` 提示；不把“审查时现行”写成“现在仍现行”。
- **LLM 调用**：仅 P4 `llm_calls` 摘要；`cached`、`usage_source` 可见；无 prompt/variables/响应体/密钥。
- **重试/重审/年度**：非终态有重试；basis_outdated 有重审（supersedes）；年度 due 清单可见并可按原 scope 发起年度 review；无金集/OCR/adoption/在线/obligations 的未验证提示固定展示。

## 3. 真实浏览器端到端 + 四件套 + 后端回归 + 门禁

- **真实浏览器**：Playwright Chromium 对 **真实 Vite dev server + 真实 uvicorn `docker.app:app`**（**不是 route mock/TestClient**）；隔离临时 `PathSet`（config/data/logs/backups 全部临时目录）、临时 SQLite、临时配置 `llm.enabled=true, provider=mock`（零真实出站）、seed 现行法规+L2 证据+新鲜 witness/generation；seed admin/user；无生产库/无真实云端。
  - 新增 P5 浏览器测试基础设施：`scripts/compliance_e2e_server.py`（临时 PathSet+seed+uvicorn 启动；现有 app 的 P1/P2 采集/任务配置关闭，避免外网动作；不注册任何 P5 调度）；`web/playwright.compliance.config.ts`（Playwright 同时起真实后端 9028 + Vite 5173，`VITE_API_TARGET` 指临时后端；Chromium 已可用）；`web/e2e/compliance-review.spec.ts`。
  - **真实浏览器步骤**：登录 admin → 打开 `/compliance` → 上传真实 `sample_policy.docx` → 选 scope（行业 manufacturing）→ 开始审查 → 等待报告 completed → 断言免责声明/质量未验证/覆盖/finding pending/依据原文+URL+status/witness/coverage → 对第一条 finding 点“确认”并填备注 → 刷新/重取确认 confirmed 且 item 仍 finding、review 仍 completed → 截图 `docs/audits/evidence/2026-12-23-legal-p5/`（报告、复核后、incomplete/disabled 或 outdated 提示至少一张）；普通用户访问 `/compliance`→403 并测。
  - **失败态真实浏览器**：临时配置/种子切 `llm.enabled=false` 或低预算/非法输出：报告显示 `failed`/`invalid_output`/`incomplete` 且无“通过/合规”；或 `basis_outdated`：状态变更+管理调用/或种子旧 review 标过期→UI 提示重审、retry 禁用；以真实浏览器断言（至少 disabled/incomplete 一例）。
  - 说明：真实后端启动会走既有应用启动流程（含既有调度/监控）；e2e 临时配置关闭 P1/P2/任务开关、仅本地 temp DB；**不新增/不依赖任何 compliance 调度**；不把 e2e 任务写进生产/主库。
- **前端四件套**：`vue-tsc -p tsconfig.app.json --noEmit`；`eslint src`；`vitest run`（新增 API/types/error util/ComplianceView/components/router/i18n 测试 + 现有全套）；`vite build`。新增测试至少覆盖：上传 FormData 字段/端点；列表/报告/复核/重试/年度 API 路径；所有状态与错误映射；不出现“合规通过”；partial/quality/outdated 显示；非 admin 路由/API；i18n 三语 key 对齐。
- **后端回归**：`tests/unit/compliance` + `tests/test_compliance_api.py`（P4 32 例）+ 新增 P5 read adapter/API 测试 + `tests/unit/llm` 62 + settings/secrets + 法务/CLI/迁移/公告（原 491 综合）；P4 语义不变；v100 不新增迁移；若改 `docker/api/compliance.py` 只增 GET，G-051 admin=0 缺口；`docs/onboarding/20` 路由/文档计数更新（171→174、188→191）。
- **门禁**：`check_all --fast --guards --local` 与 `--ci` exit 0；G-010/G-012/G-047/G-050/G-064/G-048/G-052/G-043(不回归)/G-051/G-018/G-055(新视觉文案)/G-031(脚本若改)/E-1 capabilities；提交钩子；新增 CLI/Web 文件守 G-010/G-012/G-064。
- **CLI 真实路径**：用临时 host_paths 包装运行 `python -m pilotstd.cli.commands compliance review --file tests/fixtures/compliance/policies/sample_policy.docx --scope-json '{"industry":["manufacturing"]}' --format json`（临时 DB/配置 mock）；断言 exit 0/报告；`finding` 复核；disabled 配置 exit 2；保存 transcript/JSON 证据。另跑 `compliance report` / `annual-due` / `status` 真实入口。

## 4. 文档回写 / 免责声明 / 健康检查 / 证据

- 新增 `docs/onboarding/33-legal-compliance-usage.md`：入口（Web `/compliance`、CLI 命令、Win 不做说明）；LLM 设置（默认 disabled，`/settings?tab=llm`，需管理员显式开启；Mock/OpenAI 兼容；环境变量/密钥不显示）；上传格式/大小/扫描件限制；scope 含义与标准采证；工作流与状态/错误码字典；报告阅读与人工复核；重试/重审/年度；免责声明（非法律意见、completed≠合规、quality unverified、obligations grey、人工必须复核）；健康检查（见下）；未验证边界（P4 挂账原样保留）；故障排查（LLM disabled/config/budget/provider、无依据、非法输出、解析失败）。
- 健康检查：`GET /api/health`（schema_version=100）+ 新 `GET /api/compliance/admin/status`（schema_version、llm_enabled/provider/model、storage_ready、obligations_enabled=false、scheduler_registered=false、gold_set_status=missing、api_ready；不回显 key/base_url/路径）；文档写命令/期望值/异常处置；不调用真实 LLM/不写库。
- 文档同步：`docs/onboarding/README.md`、`docs/index.md`（新文档）、`docs/architecture.md`（P5 入口/只读适配/边界）、`docs/architecture/modules/ui`（若新视图）、`docs/onboarding/03-architecture`（views 22→23/API 模块 16→17/路由数）、`19-web-win-inventory`、`20-api-route-inventory`（+3 路径/方法对；更新门户计数）、`08-known-boundaries`、`27-implementation-log`、`docs/testing/testing-baseline`、`docs/onboarding/24-ui-action-matrix`（新写动作）、`docs/governance`（若脚本/门禁变；预计仅 docs 计数，不改 G-043/G-051 脚本）、`capabilities_registry` 重生成（如能力清单变化）；`check_docs_drift` 0。
- 证据 `docs/audits/evidence/2026-12-23-legal-p5/README.md`：测试计数、真实浏览器截图/trace 摘要、CLI transcript、健康检查输出、四件套输出、门禁日志摘要、P4 32/综合 491 回归、未验证挂账、P1→P4 边界原文回链、整合分支/PR/CI 状态（未合并/未 Release）；不写“已发布/已上线”。

## 5. 整合方案（节点 / 依赖 / 谁等谁）

**拓扑（现状）**：`origin/main@4d55d4ef` 是 P4 分支祖先；`feat/legal-p4-mvp@1ea7c060` 的 6 个未入 main 提交链（P1 运行期/P2-A/P3/P4）线性包含在 P5 分支；`origin/main` 已含更早 P1 合并。P5 基于 `1ea7c060`，不重写历史。

**节点**

| 节点 | 内容 | 依赖/谁等谁 | 产物/门 |
|---|---|---|---|
| **N0** | P5 任务包审批（本文件） | 你审一次；不批不写码 | 批准记录 |
| **N1** | P5 实现：Web/CLI/3 只读 GET/测试/docs | 等 N0；Web 与 CLI/只读 API 可并行（不同文件），文档最后同批 | `feat/legal-p5-entry` 本地提交；不改 P1–P4 语义/无新迁移/无调度 |
| **N2** | P5 验收：Web 四件套 + 真实浏览器 e2e + CLI 真实入口 + P4 回归 + local/CI 门禁 + 证据 | 等 N1 | 证据 README/截图/CLI transcript；local/CI exit 0；push `origin/feat/legal-p5-entry` |
| **N3** | 整合分支：`git fetch`; 从最新 `origin/main` 建 `feat/legal-compliance-integration`; 合并 `feat/legal-p5-entry`（若 main 前进则解冲突，仅在整合分支处理）；核对祖先/提交链/改动面 | 等 N2；**不得早于 P5 全部验收**；`origin/main` 若移动必须重验 | 整合分支；`git log origin/main..HEAD` 含 P1→P5 全链；无越界文件；不合并 main |
| **N4** | 版本准备：`scripts/bump_version.py --apply`（当前 VERSION 0.281.0，动态取最后 tag 的下一版，预计 0.282.0；写入 VERSION/`pilotstd/__init__.py`/CHANGELOG 顶 `## vX.Y.Z`）；`bump_version.py --check --base <last-tag>`；全量回归 + local/CI + Web 四件套 + browser e2e；PR | 等 N3；版本 bump 只在整合分支，不在 P5/P1–P4 分支 | 版本三处一致；PR CI 全绿；`bump_version --check` 通过；**尚未合并** |
| **N5** | 一个 PR：`feat/legal-compliance-integration → main`；checks 全绿（repo-compliance/lint-fast/frontend/test/backend/frontend-e2e/win/docker 等按现有 CI）；不提前合、不重复多 PR | 等 N4 + 你最终放行（本批边界：不合并 main） | PR 链接、CI 全绿记录 |
| **N6** | 若你放行后合并 main：main CI `version` 校验 VERSION>last tag → 自动 tag `vX.Y.Z` → docker/Win/Release；核对 tag 是 main 祖先、Release 页可见、`/api/health` version/schema=100；只有 Release 页可见才写“已发布” | 等 N5 + 明确合并/发布授权 | Release 页、镜像、tag、健康检查证据；不写“已发布”直到可见 |
| **N7** | 回写收尾：P5 证据补 PR/CI/合并/Release 结果；`docs/onboarding/27`、`08`、`README` 更新；未验证挂账保留 | 等 N6 | 最终回写；若 Release 失败不谎报 |

**约束**：合并 main 前不得 bump/发布除整合 PR 外的任何版本；整合分支不做新功能，只做合并/版本/文档；P5 不动 `origin/main`；N6 之前任何“上线/已发布”都不写；若 main 在 N3 后前进，回到 N3 重新合并并全量验证；若 PR CI 红，不修 main，不绕过门禁。

**版本/发布口径**：当前 main `0.281.0`（tag 以 `git tag --sort=-v:refname | head` 实测为准）；下一版用 `bump_version.py --apply` 动态生成，CHANGELOG 说明 P1→P5 内容；`bump_version.py --check` 三要素（VERSION>最后 tag、CHANGELOG 顶部条目、`__init__.__version__` 一致）；Release 由 main CI 在 PR 合并后自动 tag/构建；只有 Release 页可见才写已发布。

## 6. 改动面 / 并行串行 / 风险

**新增/修改面（预计）**

- Web：`router.ts`/`router.test.ts`、`api/compliance.ts`+test、`utils/complianceErrors.ts`+test、`views/ComplianceView.vue`+test、`components/compliance/{UploadCard,ReportPanel,FindingCard,CoverageCards,AnnualPanel}.vue`+tests、三语 locale、`e2e/compliance-review.spec.ts`、`playwright.compliance.config.ts`；`router.test` 期望路径/侧栏数/admin 路径更新。
- 后端只读：`docker/api/compliance.py` +3 GET；`pilotstd/compliance/repository.py`（list policies/reviews/annual due/status 辅助，只读）；`service.py`（list/status 只读包装，不改写路径）；新增 P5 API 测试；`scripts/compliance_e2e_server.py`（浏览器 e2e 临时 harness；不进生产写路径）。
- CLI：`pilotstd/cli/commands/compliance.py`、`commands/__init__.py`（注册）、`tests/cli/test_compliance_cli.py`。
- 文档/证据：`docs/onboarding/33-legal-compliance-usage.md`、README/index、architecture/08/19/20/27/03/ui、testing-baseline、24-ui-action-matrix、证据 `docs/audits/evidence/2026-12-23-legal-p5/`、能力书重生成；不改 P1–P4 迁移/表/LLM 校验/预算/报告结构；不改 Web 现有页面（除必要的公共样式/i18n 注册）；不改 Win/PyQt6/spec。
- 预计路由 171→174 unique、188→191 route×method、router 模块 51、Web 视图 22→23、API 模块 16→17；由 `check_docs_drift` 实测回填（现在不写死最终）。

**并行/串行**：Web（API/组件/测试）与 CLI/只读 API 可并行（文件不重叠）；真实浏览器 harness 依赖 Web+后端只读/种子；文档/证据最后同批；整合/版本/PR 严格等待 P5 验收（N2）。共享文件（router/locale/api/compliance/report 使用）不并行改。

**风险/守点**：① 不能把 `completed` 写成合规/通过；② 不能漏透 `invalid_output`/`failed`/`pending`；③ 只读适配不得改 P4 报告/写语义；④ 年度 scope 使用最近 review scope、无 history 要用户填，不用空 scope 假装年审；⑤ 浏览器 e2e 隔离临时 DB/配置、MockProvider、无外部网络/无生产写；⑥ 新文案三语/i18n、无硬编码；⑦ 路由/侧栏/文档计数与 `router.test` 同步；⑧ 版本 bump 只在整合分支、Release 只在 main CI/Release 页可见后；⑨ 不提前合并 main。

## 7. L1 任务包分析 7 项

| 项 | P5 结论 |
|---|---|
| **归属（模块/目录/端点）** | Web `web/src/{api,utils,views,components/compliance,router,locales}` + `web/e2e`；只读 API `docker/api/compliance.py` + `pilotstd/compliance` 只读辅助；CLI `pilotstd/cli/commands/compliance.py`；文档/证据；集成分支/PR；不接 Win UI、不改 P1–P4 迁移/表/LLM |
| **类别聚合（同类还有多少）** | 复用现有 13 侧栏 admin 页/权限/CSRF/错误/i18n/测试；复用现有 CLI 注册与 P4 服务；不新建第二套 auth/LLM/审查状态机；新只读适配 3 个，同类读端点已在现有 API 有先例（reviews GET）；仅新增 1 个视图/约 5 组件/1 API 模块/1 CLI 模块 |
| **改动面与冲突点** | `router.ts`/`router.test.ts`、三语 locale、`docs` 计数（路由/视图/API 模块）需同步；`docker/api/compliance.py` 只增 GET，不能改 P4 写端点/报告字段；P4 测试与 491 回归必须不动语义；新 Web 文件守 G-055/G-064/G-010；CLI 需审计；浏览器 harness 不能写生产/真实网络；集成 PR 版本文件只在整合分支改 |
| **并行串行与关键路径** | N0→N1（Web 与 CLI/只读并行）→N2（四件套+浏览器+CLI+回归+门禁）→N3 整合分支→N4 版本/PR CI→N5 等放行→N6 合并/Release→N7 回写；共享文件串行；N3 后不再加功能，只解冲突/版本/证据 |
| **验收方式（真实路径）** | 真实浏览器 Chromium + 真实 uvicorn（临时 DB/配置/MockProvider）上传→审查→报告→人工复核；Web 四件套；CLI 真实 `python -m pilotstd.cli.commands compliance ...`；后端 P4 32+综合 491 回归；新只读 API 测试；迁移不新增、v100 回归；真实 HTTP/真实路由/真实 DB；不用 route mock/TestClient 代替浏览器 |
| **门禁预检** | G-010（新组件/CLI/测试规模；Web 无 Python 行数但 ESLint/TS 严格）、G-012/G-064（新 Py 文件 why 注释）、G-047/G-055（三语/无硬编码）、G-050、G-048/G-052（文档/计数/路由）、G-051（3 GET admin；写端点 0 缺口）、G-043（P4 写端点回归）、G-018/G-031（若 docs/scripts 变）、E-1 capabilities；local + `--ci`；Web 四件套；提交钩子；`check_docs_drift` |
| **发版口径** | P5 分支不 bump/不合并 main/不部署/不写生产/不开调度；P5 验收后建整合分支 + 一个 PR + 版本 bump 准备 + PR CI 绿；合并 main/tag/Release 等你在 P5 报告后放行（本批边界）；只有 Release 页可见才写“已发布”；Win 合规 UI 不在本批 |

## 8. 验收（A1–A11）

| # | 验收项 | 判定 |
|---|---|---|
| A1 | Web 真实入口 | `/compliance` admin 菜单/路由可见；普通用户 403；真实后端返回报告；非 TestClient/非 route mock |
| A2 | 真实浏览器全链路 | Playwright 真实 Chromium：上传真实 DOCX→scope→审查→报告 completed→人工确认 finding→刷新后 confirmed；另有 disabled/incomplete 或 basis_outdated 浏览器态；截图/trace 证据 |
| A3 | 报告完整 | 每 clause 原文/状态；每条 finding 引文/建议/confidence raw+effective/复核状态；basis 原文/URL/status/witness/usable_until/generation/coverage/live；覆盖七态+复核分布；`completed=`流程完成≠合规；quality 未验证；obligations 灰；免责声明 |
| A4 | 状态/错误如实 | `invalid_output/failed/pending/incomplete` 可见且不可误读；error_code 映射无 `[object Object]`；LLM disabled 引导设置；partial 强制人工；非现行/过期/未验证提示可见 |
| A5 | 重试/重审/年度 | 非终态重试；basis_outdated 禁 retry+supersedes 重审；年度 due 清单+按 scope 创建 annual review；无 scope 不假装年审；无调度 |
| A6 | CLI 真实路径 | `python -m pilotstd.cli.commands compliance review/report/finding/...` 临时 DB 真跑；exit 0/2/1；JSON 同 P4 报告；审计；无密钥/原文泄漏；证据 transcript |
| A7 | 前端四件套 | type-check/lint/test/build 全过；新增测试覆盖 API/类型/错误映射/视图/路由/i18n；三语 key 对齐 |
| A8 | 后端回归/门禁 | P4 32 + 综合 491 保持；新增只读 API/CLI 测试；local/CI exit 0；G-064 0；G-051；G-048/G-052 counts；G-043 不回归；E-1；提交钩子 |
| A9 | 文档/健康/证据 | `33-legal-compliance-usage.md`（使用、免责、健康、边界、CLI/Win 说明）；健康检查 `admin/status`+`/api/health` 文档与输出；证据 README 完整；P1→P4 挂账原样；docs drift 0 |
| A10 | 整合准备 | 整合分支从最新 main 合并 P5；祖先/链检查；版本 bump 三处+CHANGELOG；`bump_version --check`；单个 PR、CI 绿；**未合并 main/未 tag/未 Release**（待放行） |
| A11 | 边界不回归 | 不改 P1–P4 已验证语义/迁移/表/预算/校验/报告结构；不注册调度；不写生产；不接 Win；不声称真实云端/OCR/adoption/金集已验证；Release 页未可见前不写已发布 |

## 9. 待你一次审示（批准后按包执行）

1. **入口范围**：Web 完整入口 + CLI 无头真实入口；**Win 本批不做合规 UI**（明确边界，后续单独立项）——是否同意？
2. **只读适配**：为 Web 历史/年度/健康新增 3 个 admin GET（reviews 列表、annual-due+suggested_scope、admin/status）；只增不改 P4 写/校验/报告语义；年度复核按最近 scope 走既有 `POST /reviews`（`trigger_type=annual`），不改 P4 `POST /admin/annual-review` 语义——是否同意？
3. **P5 终态/整合**：P5 实现+验收后建 `feat/legal-compliance-integration`、单个 PR、版本 bump 准备、PR CI 绿；**仍不合并 main、不 tag、不 Release、不部署**，等你 P5 报告后放行合并/Release——是否符合边界？如要 P5 直接合并/Release 请明确授权。
4. **真实浏览器证据**：Playwright Chromium + 真实 uvicorn + 临时 DB/MockProvider + seed 法规夹具（非 route mock）；另含 disabled/incomplete 或 basis_outdated 浏览器态；CLI 真实入口临时 DB 证据——是否接受？
5. **年度无历史 scope**：要求用户页面填 scope、不用空 scope 假装年审——是否同意？
6. **不新增迁移/设置键/调度/Win 打包/真实云端**：P5 只加入口、只读适配、文档与整合准备——是否同意？

## 10. 未验证/不做（P5 收口如实挂账，沿用 P4）

- 无用户制度金集（quality 始终 `unverified`，不宣称召回/误报）；OCR 未启用/未验证；真实标准 adoption 来源未验证；在线 provider 真实适配器未验证；真实云端/Ollama 未调用/质量未验证；多进程/超大批量/长跑未验；P5 未做 Win 合规 UI；真实生产部署/Release 演练未做（只做本地临时 DB/整合 PR CI）；`obligation_missing`/`procedure_gap` 仍标灰不启用。
- P5 完成只代表 **Web+CLI 入口与整合准备就绪**，不代表合规审查上线/法律质量已验证；Release 页未可见前不写已发布。

## 11. 执行结果（审阅通过后收口，2026-12-23）

- 分支 `feat/legal-p5-entry` 基于 `1ea7c060`；Web `/compliance` + CLI `compliance` + 3 个只读 admin GET + 三语/文档/证据；Win 不做；无新迁移/设置键/合规调度；仅修 P4 默认 API/CLI 构造兼容 ConfigManager（非语义）。
- 真实浏览器 Playwright（真实 Vite+uvicorn+临时 DB/MockProvider）1 passed（47.2s）；CLI 真实 main() review/report/status/annual-due 均 exit 0；截图 3 张 + CLI JSON。
- 测试：P5/P4 后端 39 passed；综合回归 498 passed；Web 四件套全过（178 files/1530 tests）；local/CI 门禁 exit 0；G-064 0；G-055/G-010/G-012/G-027/G-047/G-050/G-051/G-043 回归通过；G-048=200；G-052=0。
- 整合：`feat/legal-compliance-integration`（基于 origin/main `4d55d4ef`，P5 提交合入/重放；当前 main 未动，祖先关系成立，无需 schema 重编号；若整合前 main 推进须按最新重验）；版本 bump 准备 + 单个 PR + CI 绿；**不合并 main、不 tag、不 Release**，等最终放行；Release 仅以 Release 页可见为准。
- 未验证：真实金集/OCR/adoption/在线/云端质量、超大批量/多进程/长跑、Win 合规 UI、生产部署/Release 演练；`obligation_missing`/`procedure_gap` 标灰；P5 完成不等于合规审查上线。
