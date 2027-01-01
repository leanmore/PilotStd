# Release v0.285.0 发布准备（2027-01-01）

> 口径：本文件是**发布前**准备记录；是否已发布以 GitHub Release 页为最终事实。发布后的自动记录由 `Release Record` workflow 生成 `docs/audits/evidence/<日期>-release-v0.285.0.md`（REL-01 真实端到端验证）。

## 1. 基线与版本

- 发布准备分支：`chore/release-v0.285.0`，基于 `main`（含 PR #292–#298，已含 GOV-06）。
- 目标版本：**0.285.0**；上一 tag `v0.284.0`。
- 发布三处一致：`VERSION=0.285.0`、`pilotstd/__init__.py __version__="0.285.0"`、`CHANGELOG.md` 顶部 `## v0.285.0 (2027-01-01)`。
- 发布提交：`chore(release): prepare v0.285.0`（`chore` 不单独触发 feat/fix 规则；由 `VERSION` 前跳使 main CI `version` job 判定 bump）。

## 2. 纳入范围（PR）

| PR | 内容 | 状态 |
|---|---|---|
| #292 | 设置页 Schema 布局通用化（GOV-08） | 已合并，main CI 成功 |
| #293 | 本地任务历史 ISO/显示期格式化 + 运行维护标签 route query（GOV-01/02） | 已合并，main CI 成功 |
| #294 | Release Record 自动记录 workflow/脚本/测试（REL-01 待真实 Release） | 已合并，main CI 成功 |
| #295 | Win UI 用户可见日期/时间显示本地化（GOV-03a） | 已合并（#296 合并后的 main CI 覆盖） |
| #296 | 缓存容量配置与维护操作拆分（GOV-04） | 已合并，main CI 成功 |
| #297 | 第三轮运行观察 + GOV-05 平台边界决策 + 环境规则 | 已合并，main CI 成功 |
| #298 | 历史 PDF 回填 Web 控制/监控（GOV-06） | 已合并；PR CI 13 success / 3 skipped；main CI 见发布后记录 |

## 3. 发布前验证（已完成）

- 各轮本地完整门禁 `bash scripts/check_all.sh --fast --guards --ci` 均 exit 0；日志见 `D:\PilotStd-archive\` 对应 `*-local-gate.txt`。
- PR CI：各 PR 13 success / 3 skipped / clean；main CI：`53140509137`（#292）、`53143843285`（#293）、`53146810137`（#294）、`53150904251`（#296，含 #295）、`53153913632`（#297）均为 success。
- Release Record：
  - 对 `v0.284.0` 的真实 GitHub API 只读 dry-run 生成记录，核对资产 digest/CI 作业/VERSION（详见 `D:\PilotStd-archive\governance-lifecycle-and-operations-consolidation-20270101.md`）。
  - 首次真实自动触发 run `53149207691`：App token 成功、job 结束撤销，脚本正确跳过（旧 tag 未指向本次提交）；被取消 CI 触发的 run `53150936588` 跳过。
  - **真实正式 Release 的记录 PR + auto-merge 尚未端到端**（REL-01），由本版本发布触发验证。
- GOV-06：新增后端 32 passed；全量 vitest 191 files / 1648 tests passed；完整本地门禁 exit 0（日志 `D:\PilotStd-archive\gov06-final-local-gate.txt`）。
- 发布前只读生产探测（2027-01-01 23:09，Asia/Shanghai）：`http://192.168.1.18:9028/api/health` → `version=6d17740d…`（v0.284.0）、`schema_version=101`、`status=ok`。

## 4. 发布后验证（待执行 / 由后续记录回写）

1. main CI version job 校验 `VERSION`/`CHANGELOG`/`__version__`，创建 tag `v0.285.0`；
2. docker/exe 构建完成，GitHub Release 页可见 `PilotStd-v0.285.0-win64.zip`（本文件不预写资产/digest）；
3. `Release Record` workflow 自动触发，核对：App token、生成 `docs/audits/evidence/<上海日期>-release-v0.285.0.md`、创建 PR `release-record/v0.285.0`、必需检查通过、auto-merge 合并（REL-01）；
4. 生产部署：**本轮未执行**；需要生产窗口/授权与可用执行通道（本机无生产执行通道）。部署后以 `/api/health` 的 `version`/`schema_version` 为准核对，并记录健康检查与回滚边界。

## 5. 边界/未验证

- 未在本地重建 exe；发布资产以合并后 CI `exe` job（含 packaged selfcheck）为准。
- 真实浏览器路径、Win 打包产物收集新模块、多 worker/CLI 并发、Web 长跑/强杀续跑、真实生产回填等仍未验证；详见 `docs/plans/2027-01-01-governance-review-03.md`、各设计说明与 GOV-09..GOV-13、REL-01。
- 生产部署/生产回填不在本轮自动动作内；不得把发布记录当作“已部署生产”或“已执行回填”。
