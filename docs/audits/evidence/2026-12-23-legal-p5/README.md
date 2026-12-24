# 法规合规 P5 入口与收尾验收证据（2026-12-23）

> 状态：**P5 Web + CLI 入口已实现并验证；终态停在整合分支 + 一个 PR + 版本 bump 准备 + CI 绿；未合并 main、未 tag、未 Release、未部署、未写生产、未开合规调度。**
> 基线：P4 `1ea7c060`；分支 `feat/legal-p5-entry`；schema 仍 100（无新迁移）；Win 不做合规 UI（边界见使用说明）。
> 使用说明：`docs/onboarding/33-legal-compliance-usage.md`；Task0/P4 证据：`docs/audits/evidence/2026-12-23-legal-p4{,-task0}/`。

## 1. 交付清单

- **Web 完整入口**：`/compliance`（admin-only；侧边栏 8.5；非 admin 403/菜单隐藏）；`ComplianceView` + `components/compliance/{ComplianceUploadCard,ComplianceReportPanel,ComplianceFindingCard,ComplianceAnnualPanel}` + `api/compliance.ts` + `utils/complianceErrors.ts`；三语 locale；`router.test` 同步（14 侧栏）。
- **CLI 无头入口**：`pilotstd/cli/commands/compliance.py`（`compliance review/report/retry/finding/annual-due/reconcile-basis/status`）；写操作 `write_audit`；退出码 0/2/1；`tests/cli/test_compliance_cli.py`；`scripts/compliance_cli_evidence.py` 真实 main() 临时 DB 证据。
- **仅 3 个 admin 只读 GET**：`GET /api/compliance/reviews`、`GET /api/compliance/admin/annual-due`（+suggested_scope/has_scope）、`GET /api/compliance/admin/status`；实现 `pilotstd/compliance/p5_read.py`；不改 P4 写/校验/预算/快照/报告结构；不改 P4 `POST /admin/annual-review` 语义；年度按最近 scope 走既有 `POST /reviews`（trigger=annual）；无历史 scope `has_scope=false` 必须用户填。
- **真实浏览器 e2e**：`scripts/compliance_e2e_server.py`（临时 PathSet/DB/seed admin+法规/MockProvider；真实 uvicorn 启动 `docker.app:app`）、`web/playwright.compliance.config.ts`、`web/e2e/compliance-review.spec.ts`；真实 Vite + 真实 uvicorn + Chromium；模拟无云端、无生产、无合规调度。
- **Win**：本批不做合规 UI（理由/边界写入使用说明/08/27/本证据）；既有 Win 功能未改。
- **P4 适配修正（非语义）**：`ComplianceService` 兼容 `ConfigManager`（真实 API/CLI 默认注入不能再 `dict(ConfigManager)`）；`_public_llm_config` 用 get 判缺键；不改变已验证业务语义，P4 回归全绿。
- **文档/证据**：`docs/onboarding/33-legal-compliance-usage.md`（使用/免责/健康/边界/故障）、`docs/architecture.md`、`architecture/modules/core.md`（200）、`08/18?（无迁移）/19/20/27/03`、`testing-baseline`、`docs/governance/gates.md`/README、`capabilities_registry`、本目录。

## 2. 真实浏览器与 CLI 证据

- **Playwright（真实 Chromium，非 route mock）**：`web/e2e/compliance-review.spec.ts` → **1 passed（47.2s）**；真实上传 `sample_policy.docx` → scope `manufacturing` → 审查 completed → 报告断言（免责声明/质量未验证/义务灰显/条款原文/依据原文+URL/状态/见证/partial 0.8→0.7）→ 人工确认 finding（刷新后 `已确认`，item 仍 `finding`，review 仍 completed）→ e2e 夹具切 disabled → 新 TXT 审查 `incomplete / failed / llm_disabled`（无“通过/已合规”）；无 pageerror。截图：
  - `browser-report-pending.png`（报告 + 待复核 finding）
  - `browser-finding-confirmed.png`（人工确认后）
  - `browser-disabled-incomplete.png`（disabled/incomplete 真实态）
- **CLI 真实入口**（`scripts/compliance_cli_evidence.py` 临时 host_paths/DB/MockProvider；真实 `pilotstd.cli.commands.main()`）：review exit 0；report/status/annual-due exit 0；`cli-review.json`/`cli-report.json`/`cli-status.json`/`cli-annual-due.json`，**不含 api_key/stored_path**；transcript `cli-transcript.md`。
- **说明**：e2e 夹具启动真实 app 会运行既有应用调度/监控线程（临时 DB/config，P1/P2/任务开关关闭；无任何 compliance 调度）；夹具注入动态 MockProvider 仅用于产生 finding；生产仍默认 disabled、真实云端未调用；上述不是生产/上线证据。

## 3. 报告措辞/错误态验收（三条钉死）

| 口径 | 实现/测试 |
|---|---|
| completed=流程完整≠合规；reviewed_ok 不写“通过”；不出现“已合规/审查通过” | `ComplianceReportPanel` 显示 `completed · 流程完整（不代表合规）` + 固定免责声明 + `reviewed_ok` 文案“模型未发现问题（非通过）”；`router`/View/ReportPanel 测试断言不含“已合规/审查通过”；真实浏览器 `body` 断言 |
| 无金集显示「质量未验证（无标注金集）」不计算/不宣称召回/误报；义务反查灰显不计覆盖 | ReportPanel/View 固定显示；`quality.recall/precision/false_positive_rate=unverified`；`coverage.obligations` 灰显/`counted_in_coverage=false`；单元 + 浏览器断言 |
| invalid_output 文案；incomplete 原因；basis_outdated 禁 retry/提示重审；partial 强制人工；错误码不显示 `[object Object]` | `ComplianceReportPanel.test.ts` 断言 invalid_output/incomplete/retry、basis_outdated 无 retry+rereview；`complianceErrors.test.ts` + View 测试断言映射且无 `[object Object]`；`FindingCard` partial 徽章/0.1 降档/无自动确认；浏览器断言 partial + confirmed |
| 结算/历史 | `compliance.review_state.*` 映射；finding 仅 pending 显示操作；rejected/fixed 不改写 item `finding`/review completed（P4 测试 + P5 报告） |

## 4. 自动化测试

- **P5/P4 后端测试**（`tests/unit/compliance` + `tests/test_compliance_api.py` + `tests/cli/test_compliance_cli.py`）：**39 passed**（30 + 4 + 5；含 P4 32 + P5 只读 API 2 + CLI 5；最终命令见 §7）。
- **综合回归**：P4/P3/法务/CLI/迁移/公告/gate AST + P5 新增 → 见 §7（最终执行回填）。
- **Web 四件套**：type-check exit 0；lint exit 0（0 errors）；Vitest 全量 见 §7；Vite build exit 0。
- **真实浏览器**：1 passed（47.2s，真实 Vite+uvicorn+Chromium）。
- **门禁**：local/CI exit 0（见 §7）；G-064 violations=0；G-055 PASS；G-010 PASS；G-048=200；G-052 0；G-051 `write_without_admin=0`；G-043 不回归；G-027/G-012/G-047/G-050 通过。
- **P4 回归**：原 32 + 综合回归保持；无新迁移/无新设置键；P3 设置 tab 测试适配 P3 新增 `llm`（12→13，P3 遗留测试滞后，非语义变更）；P4 API ConfigManager 构造缺陷修复（非语义）。

## 5. 健康检查输出

- 真实浏览器/CLI status：`api_ready=true`、`schema_version=100`、`llm_enabled=false/true`（取决于配置）、`llm_provider=mock`、`storage_ready=true`、`obligations_enabled=false`、`scheduler_registered=false`、`gold_set_status=missing`、`quality=unverified`；不含 api_key/base_url/内部路径。
- `/api/health` 仍为既有接口（version/schema_version）；使用说明文档写检查命令/异常处置。

## 6. 未验证 / 边界（沿用 P4 挂账）

- 无用户制度金集（质量始终 unverified；不宣称召回/误报）；OCR 未启用/未验证；真实标准 adoption 来源未验证；在线 provider 真实适配器未验证；真实云端/Ollama 未调用/质量未验；多进程/超大批量/长跑未验；Win 无合规 UI；真实生产部署/Release 演练未做。
- `obligation_missing`/`procedure_gap` 仍灰显不启用；P5 完成不等于合规审查上线/P5 以外的 Win/生产；Release 只以 Release 页可见为准。
- 真实浏览器证据为临时 DB/seed/MockProvider；真实 app 既有调度线程在临时 DB 中启动（无 compliance 调度）；不写生产/不联网采集。

## 7. 最终测试/门禁/整合回填

- **P5/P4 后端测试**：`pytest tests/unit/compliance tests/test_compliance_api.py tests/cli/test_compliance_cli.py -q` → **39 passed**（48.80s）。
- **综合回归**：P4/P3/法务/CLI/迁移/公告/gate AST + P5 新增 → **498 passed**（295.66s）；P4 原 32 + 综合 491 保持（新增 P5 API 2 + CLI 5）。
- **Web 四件套**：`vue-tsc -p tsconfig.app.json --noEmit` exit 0；`eslint src` exit 0（0 errors）；`vitest run` **178 files / 1530 tests passed**（131.34s）；`vite build` exit 0。
- **真实浏览器**：`playwright test --config playwright.compliance.config.ts e2e/compliance-review.spec.ts` → **1 passed**（47.2s；真实 Vite+uvicorn+Chromium；截图三张）。
- **CLI 真实入口**：`scripts/compliance_cli_evidence.py` → review/report/status/annual-due 全部 exit 0；无 api_key/stored_path；输出见本目录 `cli-*.json`/`cli-transcript.md`。
- **Local 门禁**：`check_all.sh --fast --guards --local` → exit **0**。
- **CI 严格模式**：`check_all.sh --fast --guards --ci` → exit **0**。
- **专项**：G-064 0 违规；G-055 PASS（A=0，B/C 基线内）；G-010 PASS；G-012 阻断 0；G-027 通过；G-047 0 新增；G-050 通过；G-048=200；G-052 0 违规（路由 173/表 76/配置键 226/事件 47）；G-043 不回归；G-051 `write_without_admin=0`；mypy 769 files 无问题；提交钩子通过。
- **整合**：见 §8（最终整合/PR/CI/版本 bump 状态；**未合并 main、未 Release**）。

## 8. 整合准备与 PR 状态

- **P5 分支**：`feat/legal-p5-entry@438642c9`（基于 P4 `1ea7c060`），已 push。
- **整合分支**：`feat/legal-compliance-integration`（从 `origin/main@4d55d4ef` 建并 fast-forward/重放 P5；main 未动；6 个 stacked 提交已在链上，无需 schema 重编号；若 main 再前进需按最新重验）。
- **版本准备**：`scripts/bump_version.py --apply` → `0.282.0`；`bump_version --check --base 0.281.0` 通过（VERSION/`pilotstd/__init__.py`/CHANGELOG 三处一致）；整合分支提交 `9058937b`（证据更新后以 PR head 为准）。
- **单个 PR**：[PR #271](https://github.com/leanmore/PilotStd/pull/271) `feat/legal-compliance-integration → main`；未合并、未 tag、未 Release；等最终放行。
- **PR CI（代码 head `cee0753c`）**：**全绿**，run [51311571634](https://github.com/leanmore/PilotStd/actions/runs/51311571634) `conclusion=success`；`lint-fast`、`test-backend`、`test-frontend`、`security-scan`、`repo-compliance`、`test-e2e`、`e2e-coverage`、`test-gui-unit (0/1/2)`、`test-gui-coverage`、`frontend-e2e`、`deep-gate-check` 全部 success；`version`/`exe`/`docker` 按 PR 事件设计 skipped。PR `mergeable=true`、`mergeable_state=clean`；`main` 仍 `4d55d4ef`（未推进）；**未合并**。
- **证据最终提交**：本 README 回填为 docs-only 提交，会触发 PR CI 对最终 head 的 docs-only 复验（结果见 PR #271 checks；不改变代码 head `cee0753c` 的全绿证据）。
- **PR CI 修复记录**：① API 合同门禁 → P4/P5 全部 10 个合规路由补 `response_model=dict[str,Any]`（无业务变化；新增路由合同测试）；② Bandit HIGH → P2-A `samr.py` 路径标识 SHA1 加 `usedforsecurity=False`（摘要值不变）；③ G-063 → `retire_ast_whitelist` 登记 P3 `llm/cache.py::evict_cache`（仅本地缓存损坏项清理，非证据/retention）；④ pip-audit → Pillow `CVE-2026-137940` 无修复版本，按已有 ignore 模式显式登记理由（仅 ImageMath 路径，项目未使用；待修复版复查）；⑤ repo-compliance → 证据 `cli-transcript.txt` 改 `.md`；⑥ `test-gui-unit(0)` 为既有 Qt teardown 竞态（PendingQueryDialog 删除 model 后 `SmartDialogInterceptor.eventFilter` 仍收到事件）；rerun 仍失败后最小加固 tests/gui/helpers/dialog_handler.py（仅捕获已删除包装对象 RuntimeError，不隐藏业务异常），本地用例通过、待 CI 重验。
- **合并纪律**：合并前确认当前 `main` push CI 已跑完、无并发取消；本 P5 收口不执行合并/Release；`已发布` 只以 Release 页可见为准。
