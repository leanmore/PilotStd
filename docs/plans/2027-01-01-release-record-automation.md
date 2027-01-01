# 功能接入/改造设计说明：Release 后自动生成发布记录

> 按 `docs/templates/feature-intake.md` 填写；本轮是把用户早先提出、历史上未实现的“Release 后自动生成入库记录”落地。

## 基本信息

| 项 | 内容 |
|---|---|
| 任务/问题 | 每次正式 Release 后，人工补写 `docs/audits/evidence/*-release-v*.md` 记录易漏、时点滞后、格式不一；历史 `v0.284.0` 记录为人工 PR #283 补充 |
| 日期/负责人 | 2027-01-01 / 本轮执行 |
| 涉及端 | [ ] Web [ ] Win [ ] 通知 [ ] API/CLI [x] CI/自动化 + 文档 |
| 预计发版口径 | 基础设施（`feat(ci)` 不触发版本 bump）；不改 VERSION/tag/Release 资产/生产；记录本身作为 docs-only PR 进入 main |

## 1. 目标与非目标

- 目标：正式 Release 发布后，自动读取 Release、tag、发布提交、VERSION 与 CI 作业事实，生成 `docs/audits/evidence/<上海日期>-release-v<版本>.md`，由 GitHub App 令牌创建分支与 docs-only PR，并在必需检查通过后按 auto-merge 设置完成。
- 可观察结果：
  - 每次正式 Release 产生一条格式统一的记录 PR；记录含 Release/tag/提交、资产大小与 digest、CI run 与各作业结论、生成时间与边界；
  - 预发布/草稿、无 bump 的 main push、tag 不指向本次提交、同版本已有记录或 PR → 跳过，不开重复 PR；
  - 手工 `workflow_dispatch` 默认 dry-run，只生成/展示记录，不创建分支/PR；
  - 记录 PR 的身份是 GitHub App，必需检查由 PR CI 真实执行，不绕过分支保护。
- 明确不做：
  - 不修改 VERSION、不打 tag、不创建/修改 Release 或资产、不部署生产、不执行历史回填；
  - 不记录 pre-release（用户决策：只记录正式 Release）、不记录草稿；
  - 不替代质量判断、不把“已记录”写成“已部署”；
  - 不在仓库内创建/持有 GitHub App 私钥；App 由用户在 GitHub 网页创建安装，私钥只存 Actions Secrets。

## 2. 现有能力与入口盘点

| 能力 | 现有入口 | 说明 |
|---|---|---|
| 正式发布 | `.github/workflows/ci.yml` 的 `version`/`exe` job → tag + `softprops/action-gh-release@v3` | CI 用仓库 `GITHUB_TOKEN` 发 Release；GitHub 不为 `GITHUB_TOKEN` 触发 `release` 事件 |
| 发布记录 | `docs/audits/evidence/<日期>-release-v<版本>.md`（v0.282.0/v0.283.0/v0.284.0 为人工） | 无自动生成实现；历史无 `release-record` workflow/脚本 |
| 旧自动 PR 先例 | 已删除的 `trinity-auto-update.yml`（2026-07-31 删除） | `workflow_run` + PAT + `peter-evans/create-pull-request@v6` 更新能力矩阵；无 auto-merge；因“不需要云端 bot”移除。本轮重新引入 bot 依赖，属有意识决策（用户已同意 GitHub App） |
| 仓库设置 | `allow_auto_merge` 已由用户确认开启；main 保护要求 PR + 必需检查 | 当前 App 权限 `Contents: RW`、`Pull requests: RW`、`Metadata: R`；Secrets `RELEASE_RECORD_APP_ID`、`RELEASE_RECORD_APP_PRIVATE_KEY` 已配置（用户名下网页操作） |

- 无新用户入口；不改入口地图；不新增 Web/Win 页面。
- 相关历史：`docs/audits/evidence/2027-01-01-release-v0.284.0.md`、`docs/ci-lessons.md` 中发布链记录。

## 3. 入口决策

- [x] 不新增用户入口（仅 CI/自动化 + 文档）：Release Record workflow 与 `scripts/release_record.py`；用户不操作界面。
- 唯一触发入口：`workflow_run`（`CI/CD` 完成、main push 成功）+ 手工 `workflow_dispatch`（默认 dry-run）。
- 为什么不用 `release` 事件：CI 用 `GITHUB_TOKEN` 创建 Release，GitHub 不会因此触发 `release` workflow；改用 `workflow_run` 并在脚本内核对 Release/tag/VERSION/CI run 的提交一致性。
- 为什么不改 `ci.yml` 内嵌 job：保持发布流水线小 diff，记录失败不阻塞/不改变发布链；单独 workflow 也便于 dry-run 与重跑。
- 设置/运维 IA：不涉及。

## 4. 影响面

| 面 | 是否影响 | 具体文件/路由/页面/接口 | 处理 |
|---|---|---|---|
| Web/Win 页面 | 否 | 无 | 不触碰 |
| CI/workflow | 是 | 新增 `.github/workflows/release-record.yml`；不改 `ci.yml` | `workflow_run` + `workflow_dispatch`；只读 workflow 权限；App token 仅用于记录 PR |
| 脚本 | 是 | 新增 `scripts/release_record.py`（API/编排/PR）、`scripts/release_record_render.py`（纯 Markdown 渲染） | 标准库；可单测；`ruff`/G-010/G-064 通过 |
| 测试 | 是 | 新增 `tests/test_release_record.py`（11 例） | 假 GitHub 客户端覆盖 dry-run、预发布、tag 不匹配、已有记录/PR、创建 PR/auto-merge、auto-merge 失败降级；workflow 契约 |
| API/后端/DB | 否 | 不使用生产 API；只读 GitHub API | 不改后端 |
| 数据/权限 | 否 | 仅写入仓库 docs 路径 + 记录 PR | 不改生产库/资产 |
| 文档/治理 | 是 | 本说明、`docs/reference/release-record-automation.md`、`docs/governance/gates.md` + `README.md`（G-031）、开放项 REL-01 | 新 workflow 记录版本历史；G-031 联动 |

## 5. 文案与 i18n

- 记录 Markdown 为中文内部审计文档，不是用户界面；不新增 Web/Win i18n key。
- 自动生成记录只写事实与边界；PR 标题/提交为 `docs(release): record v<版本> release`（避开 G-013 关键词与用户要求的 `merge/合并`）。
- G-047（Python i18n 硬编码）扫描范围不含 `scripts/`；但仍避免无意义日志中文/乱码，错误信息清晰。

## 6. 数据、API 与可观测性

- 读取：Releases API（tag 对应 Release、`prerelease`/`draft`、`published_at`、资产、digest）、Git refs/tags API（annotated/lightweight tag → commit）、Contents API（发布提交的 `VERSION`、已有记录）、Actions API（run + jobs）、Commits API（发布提交标题）。
- 写入：GitHub App installation token；创建 `release-record/v<版本>` 分支（若残留则重置到 main）、PUT 记录文件、创建 PR；GraphQL `enablePullRequestAutoMerge`。
- 幂等：`docs/audits/evidence/*-release-v<版本>.md` 已存在，或该分支已有任意状态 PR → 跳过；dry-run 故意绕过已有记录/PR 检查以便演练。
- 观察：workflow step summary 输出跳过原因 / dry-run 全文 / PR 链接；workflow 失败红；auto-merge 启用失败则保留 PR 并在 summary 明确警告。
- 回滚：回退 workflow + 两个脚本 + 测试即可；删除 App 安装/Secrets 可立即撤销机器人能力；已合并的自动记录为普通文档，可单独 revert。

## 6.5 非功能、安全与无障碍

- 安全：App 最小权限（Contents RW、Pull requests RW、Metadata R）；workflow `GITHUB_TOKEN` 只读（contents/actions/checks/pull-requests: read）；私钥只在 Secrets；脚本不打印 token；PR 走正常必需检查与分支保护，不绕过。
- 成本：每次 main CI 成功触发一次轻量 job；无 bump/旧 tag 时只调用少量 API 后跳过；GitHub App 令牌由官方 action 生成并默认在 job 结束撤销。
- 失败降级：Release 尚未可见时对“tag 已指向本次提交”的情况有限等待（120s）；CI 失败/未成功不记录；auto-merge 失败不丢 PR，改为提示人工处理。
- 无障碍：不涉及界面。

## 7. 验收与验证

- 单测：`pytest tests/test_release_record.py -q` → 11 passed（假客户端，不联网）。
- 真实 API（只读）dry-run：对 `v0.284.0`（提交 `6d17740d95421284037589d41c7f41098b9d7612`，run `53081429543`）生成记录到临时目录；核对 Release published `2027-01-01T03:41:50Z`、资产 size `247,848,076`、digest `sha256:d46bcbdf…`、15 个 CI 作业、VERSION `0.284.0`；未创建分支/PR（dry-run）。
- 真实路径：合并后通过 `workflow_dispatch` 对 `v0.284.0` 再跑 dry-run（验证 App token 生成与真实 Actions 环境）；下一次正式 Release（REL-01）验证自动触发 → 记录 PR → CI → auto-merge 端到端。
- 门禁：`ruff`、G-010、G-064、G-031（gates/README 同步）、pytest、完整本地门禁。

## 8. 事前门禁预检与发版

- 预计触发：G-031（workflow + scripts → gates.md/README）、G-010（脚本规模）、G-064（why 注释）、G-056（文档死链）、G-037（不改 AGENTS/index 触发项）、G-040/G-047（不影响 UI/Python i18n 范围）、security-scan、repo-compliance、完整 PR/main CI。
- `feat(ci)` 属基础设施范围（`scripts/version.py` 的 INFRA_SCOPES），不触发版本 bump；不产生新 tag/Release。
- 注意：自动记录 workflow 自身首次运行需要下一次正式 Release 才能端到端验证；本轮不伪造新 Release。

## 9. 收口

- **实现与决定的差异**：无范围变化。按决定采用 `workflow_run` 触发、GitHub App 令牌、只记录正式 Release、auto-merge 仅在必需检查通过后启用；未改 `ci.yml`、VERSION/tag/Release 资产/后端/生产。
- **实现结果**：新增 `.github/workflows/release-record.yml`、`scripts/release_record.py`（API/编排/PR）、`scripts/release_record_render.py`（纯 Markdown 渲染）、`tests/test_release_record.py`（11 例）；`docs/reference/release-record-automation.md` 与 `docs/ci-lessons.md` 记录触发原因/使用/排查；`gates.md` v2.86 与治理 README 同步；台账新增 REL-01。
- **验证**：`pytest tests/test_release_record.py -q` → 11 passed；真实 GitHub API 只读 dry-run 对 `v0.284.0` 生成记录，核对 `published_at=2027-01-01T03:41:50Z`、资产 size `247,848,076`、digest `sha256:d46bcbdfc82b9ced75748731a746bc322dbc2f728269d313ded344e23f4e7885`、CI run `53081429543`、15 个作业、`VERSION=0.284.0`；未创建分支/PR。`ruff`、G-010、G-012、G-050、G-064、G-031、docs_sync_check、完整本地门禁 `check_all.sh --fast --guards --ci` → **exit 0**。
- **尚未完成/边界**：自动 PR 与 auto-merge 的真实 Release 端到端待下一次正式发布（REL-01）；本轮只验证到单测 + 真实 API dry-run。`feat(ci)` 属基础设施范围，不触发版本 bump；不产生新 tag/Release。
- **仍开放**：REL-01（真实 Release 首次端到端）、GOV-03 余项、GOV-04/05/06 等按台账顺序继续。
