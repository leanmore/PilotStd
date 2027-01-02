# Release v0.287.0 发布准备（2027-01-02）

> 口径：本文件是**发布前**准备记录；是否已发布以 GitHub Release 页为最终事实。发布后的自动记录由 `Release Record` workflow 生成 `docs/audits/evidence/<上海日期>-release-v0.287.0.md`。

## 1. 基线与版本

- 发布准备分支：`chore/release-v0.287.0`，基于 `main`（`9987c75f`，含 PR #312–#316 全部数据维护通道与 runbook）。
- 目标版本：**0.287.0**；上一 tag `v0.286.0`（commit `eaa5fe2d`）；目标版本为前跳（本轮 PR 均为 `refactor`/`docs`，`bump_version.py --apply` 不自动 bump，由 `VERSION` 前跳触发发布）。
- 发布三处一致：`VERSION=0.287.0`、`pilotstd/__init__.py __version__="0.287.0"`、`CHANGELOG.md` 顶部 `## v0.287.0 (2027-01-02)`。
- 发布提交：`chore(release): prepare v0.287.0`（`chore` 不触发 feat/fix；由 `VERSION` 前跳使 main CI `version` job 判定 bump）。

## 2. 纳入范围（自 v0.286.0 起的 PR）

| PR | 内容 | 状态 |
|---|---|---|
| #312 | 数据维护通道与待执行数据动作分析；开放项台账新增 DEP-03..DEP-06 | 已合并 `3b6352c2` |
| #313 | P2-06/DEP-03 生产执行 runbook；DEP-02 零行门槛；A-46 状态修正（docs-only） | 已合并 `ce8d3de4`；main CI 成功（前序 run） |
| #314 | DEP-02 专用 admin API（dry-run/apply/rollback dry-run/rollback apply；显式 `v73_offset` + manifest 精确回滚）+ 核心/薄 CLI + 测试 10 例 | 已合并 `6d787357`；main CI 成功 |
| #315 | DEP-04 受控 op `announcement_backup_table_cleanup`（固定白名单两张、保留三张小表；dry-run/备份/审计）+ 测试 11 例 | 已合并 `95c32056`；其 main CI 被后续 push 取消，合并态由 #314 的 main CI 覆盖 |
| #316 | DEP-05 受控 op `root_standard_import`（库根标准 PDF 导入；意图日志/恢复/needs_review；项目指纹口径）+ 测试 17 例 | 已合并 `9987c75f`；main CI 由本发布 run 覆盖 |

> 路由计数：`docker/api/` **55** 个 router 模块、**182** 个唯一 `/api` 路径、**200** 个 route×method 对（其中 #314 新增 4 个 `fetch-failure-timestamps` 端点）。开放项台账：DEP-01 目标更新为 v0.287.0；DEP-02/03/04/05 记录 API/op/runbook 准备状态；DEP-06 暂缓待决策。

## 3. 发布前验证（已完成）

- **本地完整门禁**：各 PR 分支均运行 `bash scripts/check_all.sh --fast --guards --ci` exit 0（#314 经 G-010/G-012/G-050/G-064/retire AST 修正后通过；#315 含 Web 四件套；#316 经 G-010 拆模块、G-013 测试联动、retire AST 白名单登记后通过）。
- **PR CI**：#313/#314/#315/#316 最终均 **13 success / 3 skipped / clean**（docs-only 或非 bump 跳过 docker/exe/version）。
- **测试**：DEP-02 API 10 + 已有 CLI 8；DEP-04 11；DEP-05 17；维护 op 集合/能力书/既有回归同步通过。
- **生产只读（最后已知）**：2027-01-02 05:52:33 +08:00 `/api/health` → `version=6d17740d…`（v0.284.0）、`schema_version=101`、`status=ok`；随后本机网络不可达，未再做生产探测。**未写生产、未改容器/配置、未执行任何数据动作**。
- **文档**：`maintenance.md`（DEP-02 专用端点、DEP-04/DEP-05 op）、`docs/ops/repair-fetch-failure-timestamps.md`（§7 API）、`docs/ops/archive-pdf-backfill-production-runbook.md`、`08-known-boundaries.md`、`gates.md` v2.88/v2.89、治理 README、路由计数文档、`03-open.md` A-46 状态。

## 4. 发布后验证（待执行 / 由后续记录回写）

1. main CI `version` job 校验 `VERSION`/`CHANGELOG`/`__version__`，创建 tag `v0.287.0`；
2. docker/exe 构建完成，GitHub Release 页可见 `PilotStd-v0.287.0-win64.zip`（本文件不预写资产/digest）；
3. `Release Record` workflow 自动触发，核对 App token、生成 `docs/audits/evidence/<上海日期>-release-v0.287.0.md`、创建 PR、必需检查通过后 auto-merge；
4. **生产部署由用户执行**（目标版本 v0.287.0）；部署完成通知后：先 `/api/health` 核对 `version=0.287.0`/schema 101/status ok、只读探针（`probe_all.py`，`--creds D:\PilotStd\config\docker_creds.json`），再按 `D:\PilotStd-archive\prep-20270103\WINDOW-READINESS.md` 做只读盘点与决策项；
5. DEP-02 先只读盘点（0 行→证据关闭；>0 行→dry-run 核对 `v73_offset`→备份+API apply→验证/保留 manifest）；
6. P2-06/DEP-03 按 `docs/ops/archive-pdf-backfill-production-runbook.md` 备份→dry-run→空闲窗口→验收；DEP-04/DEP-05 由用户确认后 dry-run/apply；DEP-06 待决策。

## 5. 边界/未验证

- 未在本地重建 exe；发布资产以合并后 CI `exe` job（含 packaged selfcheck）为准。
- 数据维护通道的令牌/单飞为进程内（单 uvicorn）；多 worker/副本/CLI 并发不互斥；真实生产 dry-run/apply 未验证。
- **不得把发布记录当作“已部署生产”或“已修复/已清理生产数据”**：DEP-01..DEP-06 仍待生产窗口/用户决策；v0.287.0 未部署。
- 真实 Windows 人工视觉检查、真实浏览器路径、多 worker/CLI 并发、Web 长跑/强杀续跑等未验证（详见各设计说明与台账）。
- 治理仍开放：GOV-07（持续复核）、DEP-01（v0.287.0 生产部署待窗口）、DEP-02（先只读盘点）、DEP-03（P2-06 待窗口）、DEP-04/DEP-05（待拍板）、DEP-06（待决策）。
