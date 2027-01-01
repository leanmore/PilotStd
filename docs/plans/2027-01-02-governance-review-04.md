# 治理运行观察记录 · 第四轮（2027-01-02）

> 使用 `docs/templates/governance-review.md` 填写。窗口：v0.285.0 发布（PR #299/#300/#301）与 REL-01 真实 Release 端到端验证。生产部署待窗口，未执行。

## 基本信息

| 项 | 内容 |
|---|---|
| 记录日期/窗口 | 2027-01-02（Asia/Shanghai）；v0.285.0 发布窗口 |
| 覆盖 PR/任务 | #299 发布准备（v0.285.0）；#300 CI 环境隔离修复；#301 自动生成发布记录 PR；Release Record run `53169628774` |
| 记录人 | 本轮执行/复核 |
| 适用范围 | 版本/tag/Release、发布记录自动化（REL-01）、后端 CI 测试隔离、生产只读状态；不含生产部署/回填 |

## 1. 运行了什么

- **事前**：`docs/audits/evidence/2027-01-01-release-v0.285.0-prep/README.md`（范围/验证/发布后验证/边界）、CHANGELOG v0.285.0、VERSION/`__version__` 三处一致；提前确认 `version.py --release`、`bump_version.py --check`、`changlog` 一致性。
- **事中**：main CI `version` job 以 VERSION 前跳判定 bump，创建 annotated tag `v0.285.0`；docker/exe 构建并发布 Release；Release Record workflow 自动触发、读取事实、创建 PR、启用 auto-merge；PR #299/#300/#301 走正常 PR/必需检查（必需检查为 `test-frontend`、`deep-gate-check`）。
- **事后**：核对 Release 页、tag→commit、资产大小/digest、Release Record 记录内容、PR #301 的 App 身份/auto-merge/合并提交；只读生产 `/api/health`；复核已合并记录文件。
- **没有样本**：生产部署与部署后验收（无生产执行通道/窗口）；真实浏览器路径；多 worker/CLI 并发；长跑/强杀续跑；Win 打包收集等（仍按 GOV-09..GOV-13 边界）。

## 2. 观察到的事实（带证据）

| 观察 | 事实/证据 | 影响 |
|---|---|---|
| 发布链真实成功 | main CI run **`53166356404`**（commit `b7b535ac`）：version/docker/exe 等全部 success；tag `v0.285.0`（annotated tag 对象 `0f3e37d0…` → commit `b7b535ac…`）；Release published `2027-01-01T16:58:33Z`（Asia/Shanghai 2027-01-02 00:58:33），draft=false/prerelease=false；资产 `PilotStd-v0.285.0-win64.zip` size **247,873,519**、digest `sha256:a9880aa79dc591bda1f920915663179b01a63da99abc40477225406aeaeb21ff` | “已发布”有 Release 页与资产证据；不是只以 CI 绿宣称 |
| REL-01 真实端到端成功 | Release Record run **`53169628774`** completed/success；PR **#301** 由 `pilotstd-release-recorder[bot]` 创建；`auto_merge` 由该 App 启用；PR 仅新增 `docs/audits/evidence/2027-01-02-release-v0.285.0.md`（50 行）；必需检查通过后 auto-merge 于 `2027-01-01T17:02:13Z` 合并（merge `856407c1…`）；记录内容核对 Release/tag/commit/VERSION/15 个 CI 作业/资产 digest 与 Release API 一致 | **REL-01 关闭**：此前“真实 Release 的记录 PR 未验证”的边界已消除；auto-merge 按必需检查生效，未绕过保护 |
| auto-merge 只等必需检查 | PR #301 合并时 `test-gui-*`/`test-backend` 等非必需检查仍在运行；合并后 main CI run `53170086512`（`856407c1`）继续验证合并提交（记录时进行中） | 这是现有分支保护口径：必需检查决定合并；非必需检查不回滚已合并文档 PR。不是新门禁缺陷，但发布记录 PR 的完整 CI 结果要看合并后 main CI；后续可评估是否让记录 PR 等待全部检查（未在本轮变更） |
| 发布链在 `#298`/`#299` 被真实测试隔离问题阻断 | #298 merged `91212a87`：main CI `test-backend` 失败 2 项（`tests/test_api_archive_pdf_backfill.py` 真实临时库用例）；#299 修 API 测试后 merged `ee0ceae4`：main CI 又失败 2 项（`tests/unit/archive_pdf/test_archive_pdf_b_web_backfill.py`，本地模拟 5 failed）；根因均为 CI 全局 `STANDARD_ROOT=/tmp/standards` 与 Web 回填 CLI 口径 env 优先叠加，测试未清 env | PR #299 的 fast tier `test-backend` 绿但 main full 失败：新测试文件默认进 full，PR fast 未覆盖；价值是 main full 安全网有效，代价是发布被延迟一轮 |
| 测试隔离修复验证 | #299/#300 为两个 GOV-06 测试文件加 autouse `monkeypatch.delenv("STANDARD_ROOT")`；本地设置 STANDARD_ROOT 模拟 CI 后两个文件 **32 passed**；#300 merged `b7b535ac` 后 main CI 全绿并成功发布 | 修复在正确层（测试隔离），未改 CLI/Web 的 env 优先语义；后续新增测试需注意 CI 全局 env |
| 生产仍未部署 | 只读 `http://192.168.1.18:9028/api/health`（记录时）：`version=6d17740d…`（v0.284.0）、`schema_version=101`、`status=ok`；本机无 `docker` CLI、`\\192.168.1.18` 共享不可达（`nas_share=False`）、无生产执行通道 | 不能写“已部署 v0.285.0”；新增 DEP-01（待用户窗口/执行通道）；部署后需按 runbook 验收与回滚 |
| 次要观察 | `actions/create-github-app-token@v3` 对 `app-id` 发出弃用警告（建议 `client-id`），但 App 令牌签发/撤销/PR/auto-merge 全链路成功 | 不阻断；后续升级 action 时可评估改为 `client-id`（需确认 App Client ID Secret），不改变现有 Secret 语义 |

## 3. 判断：问题出在哪一层

- [x] **规则/门禁被真实运行且有效**：main CI 失败被 `test-backend` 抓到；PR fast 层绿但 main full 抓到了新测试的环境依赖；Release Record/必需检查/分支保护真实运行。
- [x] **承载物缺口（测试隔离约定）**：CI 全局 `STANDARD_ROOT` 是既有环境事实，但新增 GOV-06 测试没有先查/清该 env；需要把“测试隔离 CI 全局 env”写入经验/测试约定（`docs/ci-lessons.md`），并评估 fast/full 分层覆盖（GOV-14）。
- [x] **发布流程按既定口径运行**：auto-merge 在必需检查通过时合并；非必需检查随后在 main CI 覆盖，符合现有保护规则；记录 PR 的完整检查结果以合并后 main CI 为准。
- [ ] 规则缺失：不新增门禁；Release Record、必需检查、版本门禁均已按既有规则工作。
- [ ] 外部环境/任务类型变化：真实 Release 是首次样本，暴露 fast/full 覆盖与环境隔离问题；已登记 DEP-01/GOV-14，不改门禁语义。

## 4. 修正决定

| 观察/根因 | 修正动作 | 改变的承载物 | 负责人/触发条件 | 证据 |
|---|---|---|---|---|
| GOV-06 测试未隔离 CI STANDARD_ROOT | 修复两个测试文件的 autouse env 隔离；保留 CLI/Web env 优先语义 | `tests/test_api_archive_pdf_backfill.py`、`tests/unit/archive_pdf/test_archive_pdf_b_web_backfill.py`（#299/#300） | 已修复 | 模拟 CI env：32 passed；main CI `b7b535ac` 成功 |
| 新测试文件在 PR fast 未覆盖、main full 才暴露 | 登记 GOV-14：下一次 CI 测试分层复核时评估将关键新测试纳入 fast 或要求 `ci:full`；本轮不改 tier 选择 | 开放项台账 GOV-14；`docs/ci-lessons.md` 记录 CI 全局 STANDARD_ROOT 与测试隔离教训 | 下一次 CI 分层复核 | 本记录、GOV-14 |
| 真实 Release 自动记录已验证 | 关闭 REL-01；记录 run/PR/merge/file/digest；Release Record 文档标注端到端已验 | 开放项台账（REL-01 → 已清）；`docs/reference/release-record-automation.md`/review-04 | 本次 v0.285.0；后续 Release 继续观察 | PR #301、run `53169628774`、记录文件 |
| 生产部署未执行 | 登记 DEP-01（待窗口/执行通道）；不把发布写成部署；只读 health 记录生产仍 v0.284.0 | 开放项台账 DEP-01 | 用户提供生产窗口/通道后，按 runbook 部署 + `/api/health` + 只读探针 + 回滚边界记录 | 本记录、health 探测 |
| auto-merge 只等必需检查 | 不调整现有保护；记录观察，后续如希望记录 PR 等全部检查再评估规则/流程 | 本记录；不新增门禁 | 若用户/维护者要求记录 PR 全量检查后再合并时 | PR #301 合并时检查状态 |
| `app-id` 弃用警告 | 记录观察，暂不更换 Secret/action 输入；功能已成功 | 本记录 / 后续 action 升级评估 | 下次升级 `create-github-app-token` 时 | Release Record run 日志 |

- 本轮不调整的项及理由：不改 Branch protection/required checks（属于仓库设置，需用户决定）；不改 Release Record 触发条件（已验证真实 Release 成功创建 PR）；不为生产部署临时绕过通道/凭据；不把独立窗口需求伪装为本地验证。
- 仍开放项：GOV-09..GOV-13、GOV-14、DEP-01；GOV-07 持续复核。
- 下一次观察重点：生产部署窗口与部署后验证；下一次正式 Release 的 Release Record 重复运行/幂等；GOV-14 fast/full 分层评估；GOV-09..GOV-12 的 Win 剩余日期项。

## 5. 结论

- **规则/承载物是否在真实任务中被使用**：是。Release 准备、tag/Release、Release Record、必需检查、auto-merge、PR/main CI 全部真实运行；测试失败被 main full 抓到并修正。
- **是否减少同类问题/提前发现时点**：门禁在发布前拦住了测试环境缺口（尽管发生在 main full 而非 PR fast）；Release Record 自动记录从想法变为真实合并的记录文件，REL-01 关闭；生产部署仍未验证（DEP-01），不能写“部署完成”。
- **什么情况下需要重新审视本框架**：下一次 Release 记录失败/重复；生产部署发现发布资产或迁移问题；fast/full 分层再次让 PR 与 main 结果漂移；GOV-14/GOV-07 触发复核。
