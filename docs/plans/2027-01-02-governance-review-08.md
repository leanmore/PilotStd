# 治理运行观察记录 · 第八轮（2027-01-02）

> 使用 `docs/templates/governance-review.md` 填写。窗口：GOV-12 `fetch_failures.created_at` 显式 UTC 写入与历史修复方案（本 PR）。**生产历史数据修复未执行**（待窗口，DEP-02）。

## 基本信息

| 项 | 内容 |
|---|---|
| 记录日期/窗口 | 2027-01-02（Asia/Shanghai）；GOV-12 小批次（代码/脚本/副本库验证） |
| 覆盖 PR/任务 | 本 PR（GOV-12，拆自 GOV-03 审计 A7；数据层） |
| 记录人 | 本轮执行/复核 |
| 适用范围 | `fetch_failures.created_at` 写入语义、历史 v73 误标修复脚本与副本库验证；不含生产执行（DEP-02 待窗口）、不含其它表时间列 |

## 1. 运行了什么

- **事前**：读审计 A7、`pilotstd/announce/persistence.py`、`pilotstd/announcement/_raw_archive.py`、`docker/api/_announce_detail_parse.py`、`pilotstd/core/db/_migrate_v73_normalize_timestamps.py`、`pilotstd/core/db/_migrate_v16_v49.py` 中 `fetch_failures` schema；查 `git log -S 'INSERT INTO fetch_failures'` 确认最早写入点（`e4efbd54`）起就一直省略 `created_at`。
- **事中**：新增 `time_utils.iso_now_utc()`；三个写入点显式写 `created_at`（`+00:00`）；新增 `scripts/repair_fetch_failure_timestamps.py`（dry-run 默认、`--v73-offset` 显式确认、`--apply` 备份+manifest、`--rollback` 精确恢复）。
- **事后**：新测试 8 passed（三写入点 + 修复脚本）；相关后端回归 93 + 11 passed；在 `D:\PilotStd-tmp\gov12-repair-evidence` 副本库真实执行 CLI：dry-run → apply(2 rows) → 幂等(0) → rollback(2 rows) 并留存输出；完整本地门禁与 PR CI 见归档。
- **没有样本**：**真实生产库/生产历史数据**（无执行通道，未执行）；生产 v73 偏移未知（脚本要求显式 `--v73-offset`，不猜测）；其它表的时间列；Web 失败时间展示格式（仍显示 raw `created_at`，不在本轮改动）。

## 2. 观察到的事实（带证据）

| 观察 | 事实/证据 | 影响 |
|---|---|---|
| 三个写入点历史都省略 `created_at` | 服务端 `persistence.record_failure`、Win `_raw_archive._record_attachment_failure`、Docker `_announce_detail_parse._record_parse_failure` 的 INSERT 均不含 `created_at`；`git log` 最早 `e4efbd54` 即如此 | 新行由 SQLite `CURRENT_TIMESTAMP` 写 UTC naive；v73 统一补本地偏移后，`fetch_failures` 的 UTC 墙上时间被误标为本地时间 |
| 误标影响显示/排序 | v73 把 `2026-12-01 10:00:00`（UTC）→ `2026-12-01T10:00:00+08:00`；Win `format_datetime(..., assume_utc=True)` 对带偏移值按偏移显示 → 显示 10:00（真实本地应 18:00，早 8 小时）；`ORDER BY created_at` 在 naive/offset 混合时可能非时间序 | 历史数据需要修复；新写入必须显式 UTC 才能避免继续产生误标 |
| 显式 UTC 写入可验证 | `time_utils.iso_now_utc()` 返回秒级 `+00:00`；三个写入点测试断言 `parse_iso(...).utcoffset()==0`；服务端 `record_failure` 仍按文案分类 reason_code（"网络超时" → `timeout`） | 新行语义明确、可排序；不改表结构/迁移版本 |
| 修复脚本副本库实测 | `D:\PilotStd-tmp\gov12-repair-evidence\evidence.txt`：6 类样本（naive UTC / v73 +08:00 / 显式 +00:00 / +09:00 / Z / 不可解析）；dry-run planned 2；apply 2 rows（backup `pilotstd.db.bak-20270102_031515`、manifest `pilotstd.db.repair-20270102_031515.json`）；再次 apply planned 0；rollback restored 2 rows 精确还原；+09:00 与不可解析未动 | naive 与 v73 误标可确定性修复；其它偏移不猜测；备份+manifest 可回滚 |
| 回滚保护 | 单测 `test_rollback_refuses_when_row_changed`：apply 后改动一行再 rollback → 返回 2、整批不写、快照不变；`--apply` 带旧值条件，扫描后行变更则整体回滚 | 回滚/写入不会在半途覆盖变化中的数据 |
| 生产未执行 | DEP-01（部署）与 DEP-02（历史数据修复）均开放；只读 `/api/health` 仍 v0.284.0（`6d17740d…`）、schema 101、status ok；本机无生产 DB/执行通道 | 不能写“已修复生产历史数据”；需用户窗口后按 runbook 先只读盘点再执行 |

## 3. 判断：问题出在哪一层

- [x] **规则/门禁被真实运行且有效**：审计 A7 已登记；本轮按审计落地，未新增/放宽门禁；G-031 要求文档同步在本地 pre-commit 真实拦截并已补。
- [x] **承载物缺口**：时间工具缺显式 UTC 入口；三个写入点依赖 SQLite 默认值（UTC naive）；缺历史修复与回滚方案；已补 `iso_now_utc()`、显式写入、脚本与 runbook。
- [ ] 规则缺失：不新增门禁；时间约定由 `time_utils` 与 `docs/ops/repair-fetch-failure-timestamps.md` 承载。
- [ ] 外部环境/任务类型变化：生产修复需窗口属 DEP-02（流程边界，不是代码缺口）。

## 4. 修正决定

| 观察/根因 | 修正动作 | 改变的承载物 | 负责人/触发条件 | 证据 |
|---|---|---|---|---|
| 三写入点依赖 CURRENT_TIMESTAMP（UTC naive） | 新增 `iso_now_utc()`；三处 INSERT 显式 `created_at=+00:00` | `pilotstd/core/time_utils.py`、`pilotstd/announce/persistence.py`、`pilotstd/announcement/_raw_archive.py`、`docker/api/_announce_detail_parse.py`、`core.md`、`announcement-pipeline.md`、`architecture.md` | 本 PR | 新测试 8 passed；相关回归 104 passed |
| v73 历史误标 / 后续新行格式不一致 | 新增可回滚修复脚本：dry-run 默认、`--v73-offset` 显式确认、`--apply` 备份+manifest、`--rollback` 精确恢复；副本库 CLI 实测 | `scripts/repair_fetch_failure_timestamps.py`、`docs/ops/repair-fetch-failure-timestamps.md`、`gates.md`、`announcement-pipeline.md` | 本 PR | 副本证据 `evidence.txt`；单测 |
| 生产历史数据修复未执行 | 登记 DEP-02（待窗口/执行通道）：先只读盘点/副本库，再按 runbook 执行；不写“已修复生产” | 开放项台账 DEP-02；ops runbook | 用户提供生产窗口/执行通道后 | 只读 health；本记录 |

- 本轮不调整的项及理由：不改 schema/迁移版本（修复是数据值，不是结构）；不改 v73 迁移本身（已历史执行）；不自动启动修复/不自动连生产；不改 Web 失败时间显示（仍 raw `created_at`，显示口径另案）；不改 `last_retry_at`（无应用写入方）。
- 仍开放项：GOV-07（持续复核）、GOV-09（通知语言/日期/历史 body）、DEP-01（v0.285.0 生产部署待窗口）、DEP-02（`fetch_failures` 历史修复待窗口）。
- 下一次观察重点：GOV-09 通知；生产窗口（部署 + 历史修复只读盘点/执行）；下一次 Release 的 Release Record。

## 5. 结论

- **规则/承载物是否在真实任务中被使用**：是。审计 A7 与 v73/写入点源码被逐项核对；三个写入点改为显式 UTC；修复脚本在副本库完成 dry-run/apply/幂等/rollback 实测；G-031 在 pre-commit 拦截并补齐文档。
- **是否减少同类问题/提前发现时点**：新写入不再产生 UTC naive/误标；历史误标有确定性、可回滚的修复路径；GOV-12 代码/方案部分关闭。**生产历史数据尚未修复**（DEP-02），不能写成已完成。
- **什么情况下需要重新审视本框架**：v73 偏移无法确认/盘点出现大量 `needs_review`；生产执行发现修复脚本假设不成立；其它表出现同类 v73 误标（需另立盘点，不扩大本轮范围）。
