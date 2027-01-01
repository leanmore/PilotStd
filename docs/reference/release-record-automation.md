# Release 自动记录（Release Record）

> 正式 Release 发布后自动生成发布记录，并用 GitHub App 身份创建 docs-only PR。实现见 `.github/workflows/release-record.yml`、`scripts/release_record.py`、`scripts/release_record_render.py`。

## 为什么不监听 `release` 事件

`ci.yml` 的 `version`/`exe` job 使用仓库自带 `GITHUB_TOKEN` 打 tag、发布 Release；GitHub 对 `GITHUB_TOKEN` 执行的动作不会再触发新的 workflow 事件（防递归）。因此本 workflow 监听 **`CI/CD` 完成**（`workflow_run`，main、成功、push），再在脚本里核对 Release、tag、发布提交与 CI run 的提交一致性。

## 触发与判定

- 自动触发：`CI/CD` 在 main 的 push run 成功完成。无版本 bump 的 main push / 定时 / PR run 不记录。
- 手工触发：Actions → **Release Record** → **Run workflow**。`dry_run` 默认 `true`（只生成并显示，不建分支/PR）。
- 记录条件（全部满足才创建 PR）：
  1. `tag = v<VERSION>`（或手工指定 `tag`）对应的 Release 存在；
  2. Release 为正式版：`draft=false`、`prerelease=false`（用户决定只记录正式 Release）；
  3. tag 解引用后的 commit 等于本次 `workflow_run.head_sha`（或手工 `expected_head_sha`）；无 bump 时 tag 指向旧提交，会因此跳过；
  4. 发布提交内 `VERSION` 与 tag 版本一致；
  5. 发布提交存在成功的 `CI/CD` run（手工可传 `run_id`）；
  6. 同一版本在 `docs/audits/evidence/` 下没有 `*-release-v<版本>.md`，且 `release-record/v<版本>` 没有历史 PR（含已关闭）；
  7. 非 dry-run 才执行第 6 条；dry-run 故意绕过已有记录/PR 检查，用于演练旧版本。

若 tag 已指向本次提交但 Release 暂不可见（例如发布刚结束），自动运行最多等待 120 秒；手动运行不等待。

## 生成内容

文件路径：`docs/audits/evidence/<Asia/Shanghai 日期>-release-v<版本>.md`。

记录包含：Release（draft/prerelease、发布时间、链接）、tag → commit、发布提交标题、`VERSION` 锚点、CI run、资产生成大小与 digest、各 CI 作业结论、生成时间，以及边界说明。事实全部来自 GitHub API；记录明确声明不替代质量判断、不代表已部署生产或已执行回填。

## GitHub App 与仓库配置

由维护者在 GitHub 网页创建并安装 GitHub App（不随仓库分发私钥）：

| 项 | 值/要求 |
|---|---|
| 仓库权限 | `Contents: Read and write`、`Pull requests: Read and write`、`Metadata: Read-only`（强制）；其他权限 No access |
| 安装范围 | 仅安装到 `leanmore/PilotStd` |
| Secrets（Repository secrets） | `RELEASE_RECORD_APP_ID`（App ID 数字）、`RELEASE_RECORD_APP_PRIVATE_KEY`（`.pem` 私钥全文） |
| 仓库设置 | `allow_auto_merge=true`（用户 2027-01-01 确认按默认开启）；main 保护要求 PR + 必需检查 |
| 决策 | 只记录正式 Release；auto-merge 仅在必需检查通过后由 GitHub 完成，不绕过保护 |

workflow 用 `actions/create-github-app-token@v3` 依据 App ID/私钥换取短期 installation token（job 结束自动撤销）。`GITHUB_TOKEN` 只申请 `contents/actions/checks/pull-requests: read` 用于读取事实；写分支、写文件、开 PR、启用 auto-merge 都使用 App 令牌。私钥不写入仓库、不打印到日志；如泄露，在 App 设置页撤销私钥/卸载 App，并更新 Secret。

> 该 App 的 Secrets 只对 Release Record 生效；不用于绕过 PR/必需检查。若要停止自动化，删除 workflow 或卸载 App 即可。

## 分支、PR 与 auto-merge

- 分支：`release-record/v<版本>`；若上次失败残留分支但没有 PR，会重置到当前 main 后再写记录；已有任意状态 PR 时跳过，等待人工处理。
- PR 标题/提交：`docs(release): record v<版本> release`；只新增记录文件，不改 VERSION/tag/Release 资产/代码。
- PR 由 GitHub App 创建，因此会正常触发 PR CI；必需检查通过后，脚本尝试 GraphQL `enablePullRequestAutoMerge`，使用仓库的 auto-merge 设置。若 auto-merge 启用失败：PR 仍保留，step summary 给出警告，人工合并即可（不会丢失记录）。
- **真实端到端已验证（2027-01-02，v0.285.0）**：main CI `53166356404` 成功后 workflow_run `53169628774` 自动触发；GitHub App 创建 PR #301，仅新增 `docs/audits/evidence/2027-01-02-release-v0.285.0.md`；必需检查通过后 auto-merge 于 2027-01-01T17:02:13Z 合并（`856407c1`）。记录内容与 Release/CI 事实核对一致；REL-01 关闭。后续正式 Release 继续观察幂等/失败分支（见 `docs/plans/2027-01-02-governance-review-04.md`）。

## 手动 dry-run 示例

GitHub UI：Actions → Release Record → Run workflow：

- `tag`：`v0.284.0`
- `expected_head_sha`：`6d17740d95421284037589d41c7f41098b9d7612`（Release 对应提交）
- `run_id`：`53081429543`
- `dry_run`：保持勾选

该次运行仍会生成 App token（验证 Secrets/安装），但脚本不创建分支/PR；step summary 会显示拟写入文件与完整记录。实际 dry-run 输出已核对：Release `v0.284.0`、资产 `PilotStd-v0.284.0-win64.zip`（247,848,076 bytes，digest `sha256:d46bcbdfc82b9ced75748731a746bc322dbc2f728269d313ded344e23f4e7885`）、run `53081429543` 成功、15 个 CI 作业全部 success。

本地只读 dry-run（需要只读 GitHub token；不写仓库/PR）：

```powershell
$env:GITHUB_TOKEN = '<可读 token>'
$env:RELEASE_RECORD_TOKEN = $env:GITHUB_TOKEN
python scripts/release_record.py --repo leanmore/PilotStd --tag v0.284.0 `
  --head-sha 6d17740d95421284037589d41c7f41098b9d7612 --run-id 53081429543 `
  --dry-run --output-dir D:\PilotStd-tmp\release-record-dryrun
```

## 常见跳过原因与排查

| step summary 显示 | 含义/处理 |
|---|---|
| `tag vX 指向 ...，不是本次提交 ...` | 本次 main push 没有 bump 版本，或 tag 指向旧提交；正常跳过 |
| `预发布或草稿 Release 不记录` | 按决策只记录正式 Release；无需处理 |
| `记录已存在` / `记录 PR 已存在` | 幂等跳过；如需重做，先处理已有记录/PR（不要重复开 PR） |
| `没有找到成功的 CI run` / `CI run ... 结论为 ...` | 发布链异常；先排查该 Release 对应 CI run，不能伪造记录 |
| `Release vX 与发布提交 VERSION=... 不一致` | 版本锚点矛盾；人工核对 VERSION/CHANGELOG/tag 后再处理 |
| `auto-merge 未启用` | PR 已创建；检查仓库 `allow_auto_merge`、分支保护或 App 权限，或人工合并 |
| `无法读取 ... VERSION` / API 错误 | 检查 GitHub API 状态、App 安装与 Secrets、workflow 权限；失败会红，不会静默成功 |

## 回滚与维护

- 禁用自动记录：删除/改名 `.github/workflows/release-record.yml`，或在仓库卸载 App；记录 PR 不会自动重建。
- 撤销身份：GitHub App 设置页删除 App / 撤销私钥；仓库 Actions Secrets 删除两个 Secret。
- 已合并记录是普通 Markdown，可按版本单独 `git revert`；不影响 VERSION/tag/Release。
- 历史手工记录（v0.282.0、v0.283.0、v0.284.0）保留原样；自动记录不覆盖已有文件。

## 关联

- [设计说明](../plans/2027-01-01-release-record-automation.md)
- [治理开放项台账](../plans/2027-01-01-governance-open-items.md)（REL-01 已清；DEP-01 生产部署待窗口）
- [门禁清单](../governance/gates.md)（v2.86 记录）
