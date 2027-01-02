# fetch_failures.created_at 历史时区修复 runbook（GOV-12）

> 状态（2027-01-02）：**脚本、单测、副本库 apply+rollback 与专用 admin API（v0.287.0）已准备；生产执行未做**（需用户窗口/执行通道；且需先确认确有历史行）。
> 生产侧只读盘点与修复待窗口；台账登记为 DEP-02，不把“副本库验证”写成“已在生产修复”。
> 通道（v0.287.0 起）：专用 admin API（显式 `v73_offset` + manifest 精确回滚，见 [数据分析](../plans/2027-01-02-data-maintenance-channel-analysis.md) §4.4 与下方 §7）；CLI 保留为副本库演练/兜底。
> **生产行数线索**：2026-12-13 生产只读 `fetch_failures` 为 **0 行**（`docs/governance/ISSUE_LEDGER.md` P2-30 节）；窗口盘点若仍 0 行，则无需写库，按证据关闭 DEP-02。

## 1. 背景与事实

- `fetch_failures` 三个写入点（服务端 `pilotstd/announce/persistence.py::record_failure`、Win 附件归档
  `pilotstd/announcement/_raw_archive.py::_record_attachment_failure`、Docker 后台解析
  `docker/api/_announce_detail_parse.py::_record_parse_failure`）历史上都省略 `created_at`，
  由 SQLite `CURRENT_TIMESTAMP` 写入 `YYYY-MM-DD HH:MM:SS`（**UTC 墙上时间、无偏移**）。
- v73 迁移把无偏移时间按**运行机本地时区**补齐偏移，于是这些 UTC 墙上时间被误标为本地时间：
  真实 `10:00 UTC`（本地 18:00）被存成 `…T10:00:00+08:00`，Win 显示成 10:00（比真实早 8 小时）。
- 2027-01-02 起三个写入点都显式写 UTC：`pilotstd/core/time_utils.iso_now_utc()`（秒级 `+00:00`）。
- 影响面：公告失败明细/历史展示（Win `format_datetime(..., assume_utc=True)` 对带偏移的误标行按偏移显示）；
  `ORDER BY created_at` 在混合格式/偏移下可能非时间序（修复后统一显式 UTC）。

## 2. 修复脚本与模式表

脚本：`scripts/repair_fetch_failure_timestamps.py`（默认 **dry-run**，无默认库路径，不自动连接生产）。

| 当前值形态 | 分类 | 处理 |
|---|---|---|
| `YYYY-MM-DD HH:MM:SS` | `naive_utc`（v73 之后 `CURRENT_TIMESTAMP` 写入） | 补显式 UTC：`YYYY-MM-DDTHH:MM:SS+00:00`（墙上时间不变） |
| `…T…+OFFSET` 且 `OFFSET == --v73-offset` | `v73_mislabeled` | 保留墙上时间、改为 `+00:00`（按 v73 追加本地偏移的误标修正） |
| `…T…+00:00` 或 `…Z` | `explicit_utc` | 不改（已正确） |
| `…T…+其它偏移` / 不可解析 / 空 | `offset_needs_review` / `unparseable` / `empty` | **不改**，留人工核对（`--json` 里列 `needs_review`） |

- `--v73-offset` 必须显式给出（如 `+08:00`）；脚本不猜测偏移，只重写与该偏移完全相同的行。
- 新写入端已写 `+00:00`，不会命中任何改写规则 → 可在新版本写行后重复运行（**幂等**）。
- 不修改 schema、迁移版本、`last_retry_at`（无应用写入方）或其它表。

## 3. 命令

```bash
# 只读盘点（副本库）
python scripts/repair_fetch_failure_timestamps.py --db D:/PilotStd-tmp/gov12-copy/pilotstd.db --json D:/PilotStd-tmp/gov12-plan.json
# 确认盘点中的 non-UTC offsets 与 v73 运行机偏移一致后，写库（先备份 + manifest）
python scripts/repair_fetch_failure_timestamps.py --db D:/PilotStd-tmp/gov12-copy/pilotstd.db --v73-offset +08:00 --apply
# 精确回滚（manifest 与当前值全部吻合才恢复，否则整体拒绝）
python scripts/repair_fetch_failure_timestamps.py --db D:/PilotStd-tmp/gov12-copy/pilotstd.db --rollback D:/PilotStd-tmp/gov12-copy/pilotstd.db.repair-<stamp>.json
```

- `--apply` 先复制整库备份 `<db>.bak-<stamp>`，再写 manifest `<db>.repair-<stamp>.json`，再单事务更新；
  旧值不匹配（扫描后有人改了行）则整批回滚并报错。
- 回滚前逐行校验 `当前值 == manifest.new`；任一不符则整体拒绝、不写任何行。

## 4. 副本库演练步骤（2027-01-02 已执行）

1. 用测试夹具/副本库构造六类样本：naive UTC、`+08:00` 误标、显式 `+00:00`、`+09:00` 其它偏移、`Z`、不可解析。
2. `dry-run`：确认无写入、无备份/清单；记录盘点 counts 与 offset 直方图。
3. `--v73-offset +08:00 --apply`：确认 naive 与误标行被修正、其它行不动；备份/manifest 生成。
4. 再次 `--apply`：确认幂等（无新增改动、无新备份）。
5. `--rollback <manifest>`：确认逐行精确还原到原始值。
6. 反向校验：apply 后改动一行再 rollback → 返回 2 且整批不写。
7. 证据：`tests/announce/test_fetch_failure_timestamps.py`（8 passed）与归档记录；**未在真实生产库执行**。

## 5. 生产执行（未执行，待窗口）

前置：用户提供生产窗口/执行通道。建议顺序（以 `docs/ops/deploy-selfcheck.md` 与窗口要求为准）：

0. **先只读盘点**：查 `fetch_failures` 总数与 `created_at` 形态；若为 0 行 → 记录证据并按“无修复对象”关闭 DEP-02，不执行以下写步骤。
1. 只读获取/备份生产库副本（或按窗口约定在维护停机下操作）；先跑 `--db <copy>` 盘点并保存 `--json` 输出。
2. 核对 `non-UTC offsets` 是否等于 v73 运行机偏移；不符/大量 `needs_review` 时暂停并人工逐条确认。
3. 副本库 apply + rollback 演练通过后，再按窗口在生产执行（脚本自动备份 + manifest）。
4. 修复后只读抽查：新写入行（修复前/后）与历史行的显示/排序；保留备份与 manifest 供回滚。
5. 未执行前不得写“已修复生产历史数据”。

## 6. 回滚与边界

- **回滚**：`--rollback <manifest>` 精确恢复；或直接用 `<db>.bak-<stamp>` 整库回滚（按窗口 runbook）。
- **边界**：本脚本不自动运行、不接生产库默认路径、不改 schema/migration；查询汇总/诊断等机器格式不变。
- 关联：`docs/reference/announcement-pipeline.md`、`docs/architecture/modules/core.md`、`docs/governance/gates.md`、
  开放项台账 GOV-12 / DEP-02、`docs/plans/2027-01-02-governance-review-08.md`。

## 7. 专用 admin API（v0.287.0 起；推荐窗口通道）

> 先只读盘点；若生产仍 0 行，无需调用任何写端点（按证据关闭 DEP-02）。以下接口全部 admin +
> 全局 CSRF；`v73_offset` 只接受 `±HH:MM`，不传时只修 naive、偏移行进 `needs_review`。

1. **dry-run（只读）**：`POST /api/maintenance/fetch-failure-timestamps/dry-run`，body `{"v73_offset":"+08:00"}`（可省略）。
   核对 `counts`（total/naive_utc/v73_mislabeled/explicit_utc/offset_needs_review/unparseable/empty/planned_updates）、
   `offset_histogram`、`needs_review`；保存 plan_hash/plan_token。未给偏移或偏移不符时不要 apply。
2. **apply**：`POST /api/maintenance/fetch-failure-timestamps/apply`，body `{"plan_token":"<dry-run token>","confirm":true}`。
   后端：重算/比对 plan_hash → 整库备份（`backups/pilotstd_maintenance_fetch_failure_timestamps_<ts>.bak`）→
   写 manifest（`<db>.repair-<stamp>.json`）→ 单事务 UPDATE + 域审计；返回 `applied_rows`、`backup_file`、
   `manifest_file`、`audit_log_id`、`after`。失败写 `FETCH_FAILURE_TIMESTAMPS_REPAIR_FAILED`，令牌一次性、需重新 dry-run。
3. **回滚 dry-run**：`POST /api/maintenance/fetch-failure-timestamps/rollback/dry-run`，body `{"manifest":"<返回的 manifest_file>"}`
   （仅 DB 同目录 basename）。逐行校验当前值 == manifest.new；任一不符 → 409 `rollback_conflict`，不签发令牌、不写库。
4. **回滚 apply**：`POST /api/maintenance/fetch-failure-timestamps/rollback/apply`，body `{"plan_token":"...","confirm":true}`。
   恢复前再做一次整库安全备份，事务内再校验并恢复 old，写 `FETCH_FAILURE_TIMESTAMPS_ROLLBACK`；返回 `restored_rows`。

**副本库演练**仍按 §3–§4 的 CLI 执行；API 只针对服务端 `mgr.db.path`（不接受客户端 DB 路径），不能直接指向副本库。
**回滚边界**：manifest 只接受同目录合法 `<db>.repair-<YYYYMMDD_HHMMSS>[_N].json`；令牌/单飞为进程内；
`audit_logs` 默认 180 天，精确回滚以 manifest 为准，整库备份作第二层兜底。
