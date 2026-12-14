# 0.274.21 部署与部署后数据动作（2026-12-14）

> 部署由用户执行；数据动作全部走 admin maintenance op（带 dry-run 令牌/备份/审计）。
> 所有写入前先 dry-run 核对计数；不符就停，不手工 SQL。

## 0. 部署前核对

1. 用户完成 0.274.21 部署（镜像/容器）。
2. `GET /api/health`：`version` 为 0.274.21 对应提交、`schema_version=91`。
3. 确认没有其他 `root_relocation` / `attachment_url_backfill` apply 并发运行。

## 9. 建目录 → 库根 900 条归位

### 9.1 建目录（`root_dirs_init`）

```text
POST /api/maintenance/ops/root_dirs_init/dry-run   body: {}
→ 预期 missing 为 3 个目录（工程资料、工程资料/图纸、参考资料；标准图集/征求意见稿/吊车性能
   生产已存在）；以 dry-run 实际清单为准
POST /api/maintenance/ops/root_dirs_init/apply
body: {"plan_token":"<dry-run token>","confirm":true}
→ 预期 applied_rows=3（只建缺失项）；审计 ROOT_DIRS_INIT
```

### 9.2 归位 dry-run（先看 900 条去向）

```text
POST /api/maintenance/ops/root_relocation/dry-run   body: {}
→ 预期 counts: relocatable=900, skipped_by_rule=0, undecidable=0, conflict=0, dup_at_target=0
   预期 retire_count=1；items 列出 900 条（目标分布：
   工程资料 813 / 工程资料/图纸 41 / 标准图集 3 / 征求意见稿 11 /
   吊车性能 3 / 参考资料 28 / _quarantine/retention/<日期> 1）
```

核对 `items` 中 0 字节文件 `NB 47065.1-2018 容器支座 第1部分` 的 `action=retire`；
其余 899 条为 `action=move`。**任何计数或目标不符：停，不 apply。**

### 9.3 归位 apply（即同时完成第 12 项空文件 retire）

```text
POST /api/maintenance/ops/root_relocation/apply
body: {"plan_token":"<dry-run token>","confirm":true}
→ 预期 applied_rows=900；审计 ROOT_RELOCATION_APPLY；intents done=900 / failed=0
```

验证（只读）：

- 库根直接文件 = 0（目录不算）。
- `file_index` 缺件 = 0；`doc_index` 缺件 = 0（0 字节文件行 `status='missing'`，不按 active 计缺件）。
- 库内孤儿 = 0；drift 四项全 0（排除 `_quarantine`/`.recycle`）。
- 0 字节文件位于 `_quarantine/retention/<日期>/NB 47065.1-2018 容器支座 第1部分`。
- 如需撤销：`POST /api/maintenance/root-relocation/rollback/dry-run`（按本次 plan_hash）→
  `.../rollback/apply`；900 条（含 retire 项）可还原。

## 10. attachment_url 回填（`attachment_url_backfill` op）

```text
POST /api/maintenance/ops/attachment_url_backfill/dry-run   body: {}
→ 2026-12-14 实际：op counts.total=411（支持文档后缀；文件名精确匹配），
  matched=401 / unmatched=10 / ambiguous=0。另按 612 个非 HTML 附件独立复核：
  401 matched / 211 unmatched / 0 ambiguous（201 个 `.bin` 全部 unmatched；其命名
  `YYYY年第N号_总第M号` 与 DB `YYYY年第N号(总第M号)` 不同，归一化会产生 175 ambiguous，
  不猜）。记录 matched / unmatched / ambiguous 三项（先人工过目）
POST /api/maintenance/ops/attachment_url_backfill/apply
body: {"plan_token":"<dry-run token>","confirm":true}
→ 预期 applied_rows=matched 数；审计 ATTACHMENT_URL_BACKFILL；导出 backfills/attachment_url_*.json
```

再次 dry-run：`matched=0`，unmatched/ambiguous 保持原清单（不猜、不覆盖）。
若 apply 后 `announcements.attachment_url` 与磁盘附件一致，进入下一步。

## 11. 备份演练重跑

```text
POST /api/maintenance/backup-drill/run   body: {}
→ 预期 report.ok=true, reason=ok, integrity_check=ok
GET /api/maintenance/backup-drill/report → 同一报告
```

本次修复：`standards.code/name` 为空不再判 `sample_invalid`（生产空 code 714 行 /
空 name 14 行是合法数据态）；失败原因若不是 `ok`，记录 reason 并停。

## 12. 空文件 retire 核对

第 9 步的 `root_relocation` 已把 0 字节文件以 `action=retire` 移入隔离区并把
`doc_index` 行标 `missing`。只读核对：

```text
SELECT status, missing_at FROM doc_index WHERE path LIKE '%NB 47065.1-2018 容器支座 第1部分';
SELECT COUNT(*) FROM file_index WHERE file_path LIKE '/standards/%' AND file_path NOT LIKE '/standards/%/%';
```

预期：`status='missing'` 且 `missing_at` 非空；根文件计数 0。若未完成，停并回报。

## 13-15. 只读未验证项（同一窗口做）

- P2-11：`SELECT COUNT(*) FROM standard_validity` → 预期 1193；畸形键（前导空格/WORD）0。
- P2-31：`SELECT source_type, COUNT(*) FROM announcement_record GROUP BY source_type` →
  预期仅 `网页解析` 236199。
- P1-08：人工测试 71 项仍按用户裁定推迟，台账标“未验”，不伪报。

## 终验口径

- `/api/health`: version 正确、schema 91。
- `root` 直接文件 0；缺件 0；孤儿 0；`data-reconcile` drift 0。
- 备份演练 report `ok=true`。
- attachment_url 回填 dry-run 分布已过目，apply 后 matched=0。
- main run success + Release 页含资产 + 镜像已推，三者齐才可写“已发布”。
