# Release v0.286.0 发布准备（2027-01-02）

> 口径：本文件是**发布前**准备记录；是否已发布以 GitHub Release 页为最终事实。发布后的自动记录由 `Release Record` workflow 生成 `docs/audits/evidence/<上海日期>-release-v0.286.0.md`。

## 1. 基线与版本

- 发布准备分支：`chore/release-v0.286.0`，基于 `main`（`5286cf36`，含 PR #292–#308 及 v0.285.0 发布后全部治理收口）。
- 目标版本：**0.286.0**；上一 tag `v0.285.0`（commit `b7b535ac`）；目标版本为前跳（合法；自 v0.285.0 起均为 refactor/test/docs/chore 提交，`bump_version.py --apply` 不自动 bump，由 VERSION 前跳触发发布）。
- 发布三处一致：`VERSION=0.286.0`、`pilotstd/__init__.py __version__="0.286.0"`、`CHANGELOG.md` 顶部 `## v0.286.0 (2027-01-02)`。
- 发布提交：`chore(release): prepare v0.286.0`（`chore` 不触发 feat/fix；由 `VERSION` 前跳使 main CI `version` job 判定 bump）。

## 2. 纳入范围（自 v0.285.0 起的 PR）

| PR | 内容 | 状态 |
|---|---|---|
| #301 | Release Record 自动生成的 v0.285.0 发布记录（App 创建，auto-merge） | 已合并 |
| #302 | 第四轮运行观察 + REL-01 关闭 + GOV-14/DEP-01 登记 | 已合并，main CI success |
| #303 | GOV-13 Win 待确认列表 `BaseTable(0, 4)` + 守护期望 760×520 | 已合并，main CI `53177350122` success |
| #304 | GOV-14 PR fast 分层：`release-archive-ops` 分组 + 4 锚点（fast 313 / 锚点 26） | 已合并，main CI `53180579087` success |
| #305 | GOV-10 Win 业务日期显示本地化 + 导出/项目保存 raw 边界 | 已合并，main CI `53184245140` success |
| #306 | GOV-11 Win QDateEdit 显示格式跟随语言 + 日历 locale | 已合并；main CI `53187145216` 被后续 push 取消，由后续 main 验证 |
| #307 | GOV-12 `fetch_failures` 显式 UTC 写入 + 可回滚历史修复脚本/runbook（生产未执行，DEP-02） | 已合并，main CI `53189237701` success |
| #308 | GOV-09 Win 通知日期本地化 + 显式构建语言 + 历史 body 快照契约 | 已合并（`5286cf36`）；main CI `53193663794` 在准备时排队，由本次发布提交的 main run 覆盖验证合并态 |

## 3. 发布前验证（已完成）

- 各轮本地完整门禁 `bash scripts/check_all.sh --fast --guards --ci` 均 exit 0（GOV-13/14/10/11/12/09；其中 GOV-09 首轮被 G-049 `manager.py` 341>340 与 ruff import 排序拦截，移动逻辑到 `_manager_ops` 后通过；首版 GUI 回归由启动早期 `_mgr` 延迟属性触发，已改为 `_manager_if_ready()` 后通过）。
- PR CI：各 PR 最终 **13 success / 3 skipped / clean**（#303/#304/#305/#306/#308）。
- main CI：`f0acd16e`（GOV-13）、`963ec485`（GOV-14）、`bcbc64fc`（GOV-10）、`36f4183b`（GOV-12）均 **success**（14 success / 2–3 skipped）；GOV-11 `5182325a` 被后续 push 取消（concurrency cancel-in-progress），合并态由后续 main run 验证；GOV-09 `5286cf36` 的 main run `53193663794` 在准备时排队中。
- 发布前只读生产探测（2027-01-02 04:16:50，Asia/Shanghai）：`http://192.168.1.18:9028/api/health` → `version=6d17740d…`（v0.284.0）、`schema_version=101`、`status=ok`。
- 副本库证据：`D:\PilotStd-archive\gov12-repair-evidence-20270102.txt`（GOV-12 修复脚本 dry-run/apply/幂等/rollback）；**未写生产**。

## 4. 发布后验证（待执行 / 由后续记录回写）

1. main CI version job 校验 `VERSION`/`CHANGELOG`/`__version__`，创建 tag `v0.286.0`；
2. docker/exe 构建完成，GitHub Release 页可见 `PilotStd-v0.286.0-win64.zip`（本文件不预写资产/digest）；
3. `Release Record` workflow 自动触发，核对 App token、生成 `docs/audits/evidence/<上海日期>-release-v0.286.0.md`、创建 PR `release-record/v0.286.0`、必需检查通过、auto-merge 合并；
4. 生产部署：**本轮未执行**；需要生产窗口/授权与可用执行通道（DEP-01）。部署后以 `/api/health` 的 `version`/`schema_version` 为准核对，并记录健康检查与回滚边界；
5. `fetch_failures` 历史数据修复：**未执行**（DEP-02）；待窗口按 `docs/ops/repair-fetch-failure-timestamps.md` 先只读盘点/副本库演练后执行。

## 5. 边界/未验证

- 未在本地重建 exe；发布资产以合并后 CI `exe` job（含 packaged selfcheck）为准。
- 生产部署/历史时钟修复不在本轮自动动作内；不得把发布记录当作“已部署生产”或“已修复生产历史数据”。
- 真实 Windows 人工视觉检查、Win 打包产物收集新模块、真实浏览器路径、多 worker/CLI 并发、Web 长跑/强杀续跑等未验证（详见各设计说明与台账）。
- 治理仍开放：GOV-07（持续复核）、DEP-01（v0.286.0 生产部署待窗口；部署后回写）、DEP-02（`fetch_failures` 历史修复待窗口）。
