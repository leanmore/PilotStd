# 治理运行观察记录 · 第十轮（2027-01-02）

> 使用 `docs/templates/governance-review.md` 填写。窗口：v0.286.0 最终发布（PR #309/#310）、Release Record 第二次端到端与治理链收口。**生产部署与历史时钟修复仍待窗口**（DEP-01/DEP-02）。

## 基本信息

| 项 | 内容 |
|---|---|
| 记录日期/窗口 | 2027-01-02（Asia/Shanghai）；v0.285.0→v0.286.0 发布窗口 |
| 覆盖 PR/任务 | #299–#309（v0.285.0→v0.286.0 治理链）、Release Record run `53198861945` / PR #310、Release v0.286.0 |
| 记录人 | 本轮执行/复核 |
| 适用范围 | 版本/tag/Release、Release Record 自动记录、治理台账/归档收口、生产只读状态；不含生产部署/历史时钟修复 |

## 1. 运行了什么

- **事前**：发布准备 PR #309（`VERSION` 前跳 0.286.0、CHANGELOG 顶部 `## v0.286.0 (2027-01-02)`、`__init__`、`docs/audits/evidence/2027-01-02-release-v0.286.0-prep/README.md`）；核对自 v0.285.0 起的 PR #301–#308 与 main CI 事实；发布前只读生产 `/api/health`。
- **事中**：PR #309 CI **13 success / 3 skipped / clean** → 合并 `eaa5fe2d`；main CI run **`53195632795`**：`version (release gate)` 创建 annotated tag `v0.286.0`（tag 对象 `e9df2c65…` → commit `eaa5fe2d…`）、docker/exe success、`Release v0.286.0` 发布；`Release Record` run **`53198861945`** success → GitHub App 创建 PR **#310** 并启用 auto-merge。
- **事后**：核对 Release 页/hash/资产大小与 digest、tag→commit、Release Record 记录字段、PR #310 仅新增 50 行记录文件与 auto-merge 合并；同步 main；再次只读生产 `/api/health`。
- **没有样本**：生产部署与部署后验收（DEP-01）；生产历史时钟修复（DEP-02）；真实 Windows 人工视觉/打包收集、真实浏览器路径、多 worker/CLI 并发、Web 长跑/强杀续跑。

## 2. 观察到的事实（带证据）

| 观察 | 事实/证据 | 影响 |
|---|---|---|
| v0.286.0 发布成功 | Release **v0.286.0**，`draft=false`、`prerelease=false`，published **`2027-01-01T20:59:45Z`**（Asia/Shanghai **2027-01-02 04:59:45**）；资产 `PilotStd-v0.286.0-win64.zip`，**247,882,720 bytes**，digest **`sha256:8f857ca000b48fd25b468c901ac476d5d98294948ea81d9e6834f0b9bff282b9`**；tag `v0.286.0`（annotated `e9df2c65…` → `eaa5fe2d…`）；main CI run `53195632795` **success** | 发布以 Release 页为事实；准备记录不预写资产与 digest |
| Release Record 第二次端到端成功 | run **`53198861945`** success；App `pilotstd-release-recorder[bot]` 创建 PR **#310** `docs(release): record v0.286.0 release`（仅新增 `docs/audits/evidence/2027-01-02-release-v0.286.0.md` 50 行）；auto-merge 于 **`2027-01-01T21:03:32Z`** 合并（merge commit **`12ad72f0…`**）；记录内容与 Release/CI 事实一致（发布时间/tag→commit/资产大小+digest/CI run） | REL-01 自动化再次验证；记录文件入库 |
| 发布前 main CI 覆盖链 | GOV-13 `f0acd16e`、GOV-14 `963ec485`、GOV-10 `bcbc64fc`、GOV-12 `36f4183b` 均 **success**（14 success / 2–3 skipped）；GOV-11 `5182325a` 与 GOV-09 `53193663794` 被后续 push 取消（concurrency cancel-in-progress）；发布 run `53195632795`（含两者）验证合并态 **success** | 发布提交包含全部已合并治理改动；main CI 最终以发布 run 为准 |
| 治理开放项收口 | GOV-01..GOV-14 中仅 **GOV-07（持续复核）** 保持持续复核；REL-01 关闭；GOV-09..GOV-14 本轮全部关闭；新增 DEP-01（生产部署待窗口）、DEP-02（`fetch_failures` 历史时钟修复待窗口） | 代码/治理项无遗留开放缺陷；剩余为窗口项与持续复核 |
| 生产未部署 | 发布前只读 `http://192.168.1.18:9028/api/health`（2027-01-02 04:16:50 +08:00）：`version=6d17740d…`（v0.284.0）、`schema_version=101`、`status=ok`；本机无 docker CLI、NAS 共享不可达、无生产执行通道 | 不能写“已部署 v0.286.0”；DEP-01 保持待窗口 |
| 历史修复未执行 | GOV-12 修复脚本/runbook 已交付，副本库 apply+rollback 实测证据 `D:\PilotStd-archive\gov12-repair-evidence-20270102.txt`；生产只读盘点/修复未执行 | 不能写“已修复生产历史数据”；DEP-02 保持待窗口 |

## 3. 判断：问题出在哪一层

- [x] **规则/门禁被真实运行且有效**：发布 PR 走正常必需检查；main CI `version` job 以 `VERSION` 前跳判定 bump 并创建 tag；docker/exe 构建门禁；Release Record 第二次真实端到端；PR #310 auto-merge 等必需检查通过后合并。
- [x] **发布链按既定口径运行**：Release 页/资产/digest/记录文件一致；记录文件只记录事实，不改 VERSION/tag/资产/生产。
- [ ] 规则缺失：不新增门禁；Release Record 触发（`workflow_run`）、必需检查与发布门禁均按既有规则工作。
- [ ] 外部环境/任务类型变化：生产部署/历史修复需用户窗口（DEP-01/DEP-02）。

## 4. 修正决定

| 观察/根因 | 修正动作 | 改变的承载物 | 负责人/触发条件 | 证据 |
|---|---|---|---|---|
| v0.286.0 已发布、自动记录已合并 | 归档发布事实、Release Record 与 PR #310；确认记录文件入库 | 本记录、归档、开放项台账（DEP-01 目标版本更新为 v0.286.0） | 本次发布 | Release 页、run `53195632795`/`53198861945`、PR #310、记录文件 |
| 生产部署未执行 | 保持 DEP-01 待窗口；不把发布写成部署；部署后以 `/api/health` 的 `version=0.286.0`/schema 为准 | 开放项台账 DEP-01、`docs/ops/deploy-selfcheck.md`、`release-rollback.md` | 用户提供生产窗口/执行通道后按 runbook 部署、只读探针、记录证据；失败回滚 | 发布前 health 探测 |
| 生产历史时钟修复未执行 | 保持 DEP-02 待窗口；runbook 已交付（副本库 apply+rollback 已验证） | 开放项台账 DEP-02、`docs/ops/repair-fetch-failure-timestamps.md` | 用户窗口：先只读盘点→副本库→备份+apply→验证/保留回滚 | 副本证据、review-08 |
| GOV-07 持续复核 | 保持持续复核；本记录与 review-01..10、发布链即本轮复核证据；下次版本/季度/重复问题触发规则来源/阶段/载体复核 | 生命周期文档、治理 README、开放项台账 | 持续 | 本记录、历史记录 |

- 本轮不调整的项及理由：不改分支保护/必需检查；不改 Release Record 触发条件（两次真实端到端均成功）；不为生产部署临时绕过通道/凭据；不把 DEP-01/DEP-02 伪装为本地验证；不新增门禁。
- 仍开放项：GOV-07（持续复核）、DEP-01（v0.286.0 生产部署待窗口）、DEP-02（`fetch_failures` 历史时钟修复待窗口）。
- 下一次观察重点：用户窗口后的生产部署与 `/api/health` 验收（version=0.286.0/schema）、历史时钟修复只读盘点与执行、下一次正式 Release 的 Release Record 幂等/重复运行。

## 5. 结论

- **规则/承载物是否在真实任务中被使用**：是。v0.286.0 发布、Release Record 自动化、必需检查与 auto-merge、PR/main CI 全部真实运行；发布记录由 App 生成并入库。
- **是否减少同类问题/提前发现时点**：发布链连续两次（v0.285.0、v0.286.0）稳定可重复；GOV-01..GOV-14 代码/治理项（除 GOV-07 持续复核）全部收口；**生产部署与生产历史时钟修复仍未验证**（DEP-01/DEP-02），不能写“已部署/已修复生产”。
- **什么情况下需要重新审视本框架**：生产部署或历史修复发现资产/迁移/数据问题；Release Record 失败或重复创建 PR；GOV-14 分层再次让 PR 与 main 结果漂移；GOV-07 触发复核。
