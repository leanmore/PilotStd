# 模块文档：受控维护操作（Maintenance）

| 属性 | 值 |
|------|-----|
| 模块路径 | `pilotstd/monitor/maintenance_ops.py`、`maintenance_lock_audit.py`、`maintenance_data_repair.py`、`pilotstd/monitor/data_repair.py`、`pilotstd/monitor/data_repair_match.py`、`pilotstd/monitor/pending_resolve.py`、`pilotstd/monitor/validity_dirty_cleanup.py`、`pilotstd/monitor/backup_table_cleanup.py`、`pilotstd/monitor/repair_233_op.py`（核心 `pilotstd/manager/repair_233.py`）、`pilotstd/monitor/root_relocation.py` + `root_relocation_recovery.py` + `root_file_rules.py` + `root_dirs_init.py`、`pilotstd/monitor/root_standard_import.py` + `root_standard_import_classify.py` + `root_standard_import_apply.py` + `root_standard_import_ledger.py` + `root_standard_import_journal.py`、`pilotstd/monitor/attachment_backfill_op.py`、`pilotstd/monitor/announcement_reparse_op.py`、`pilotstd/monitor/capability_book_apply.py`（文件型 op）+ `capability_book_writer.py` / `capability_measurement.py`（写层/输入层拆分） |
| 职责 | 把"运维数据修复"提升为**可注册、可干跑、可审计、可回滚**的维护操作，经 admin API 远程执行 |
| 入口 | `docker/api/maintenance.py`（`/api/maintenance/ops*`）、`docker/api/maintenance_upload.py`（`/api/maintenance/uploads/{run_id}`）、`docker/api/archive_pdf_backfill.py`（`/api/maintenance/archive-pdf-backfill/*`，同前缀但非维护 op，见下）、离线薄壳 `scripts/ops/data_reconcile_repair.py`、全链路 runner `scripts/ops/run_capability_measurement_round.py`（测量→转换→upload→dry-run→显式 apply） |
| 状态 | 活跃（v0.236.0 首批 `data_repair`；v0.259.0 新增 `pending_resolve_local`；v0.267.0 新增 `standard_validity_dirty_cleanup`；v0.271.0 新增**文件型** `capability_book_apply`；v0.272.0 能力书版本号/启动覆盖/测量随镜像/上传接口；0.274.20 新增 `repair_233`；0.274.21 新增 `root_dirs_init`、`attachment_url_backfill`；2026-12-07 全链路 runner + 能力书备份保留 5 份；2026-12-15 新增 `announcement_reparse`；2027-01-02 新增 `root_standard_import`（库根标准 PDF 受控导入，生产未执行）与 `announcement_backup_table_cleanup`（DEP-04 受控通道，**仅准备**，生产未执行）） |

> **为什么存在**：0.234 的离线修复脚本只能在容器内执行（`python scripts/ops/data_reconcile_repair.py`）。
> 运维方没有 NAS 的 Docker/SSH 通道时**无法 apply**，而生产已确认有 93 项可修漂移
> （92 `favorite_done_path` + 1 双表改指 `favorite_orphan_record`）。本模块在不放弃
> "干跑默认 / 单事务 / 审计 / 幂等"这四条 0.234 安全语义的前提下，把执行通道搬到 admin API。

> **同前缀但非维护 op 的端点（GOV-06，2027-01-01）**：`docker/api/archive_pdf_backfill.py`
> 经 `docker/api/maintenance.py` include，提供 `/api/maintenance/archive-pdf-backfill/` 下的 status/dry-run/start/stop
> （全部 admin + CSRF + 审计；start 需 `confirm=true`，后台单飞、可请求停止）。它**不注册**进
> `MaintenanceOp` 框架，不走 `plan_token`/apply 前自动备份；契约与并发边界见
> `docs/architecture/modules/monitor.md`「历史 PDF 回填 Web 控制」。

> **同前缀但非维护 op 的端点（DEP-02，v0.287.0）**：`docker/api/_maintenance_fetch_failure.py` 与
> `_maintenance_fetch_failure_rollback.py` 经 `docker/api/maintenance.py` include，提供
> `/api/maintenance/fetch-failure-timestamps/dry-run`、`/api/maintenance/fetch-failure-timestamps/apply`、
> `/api/maintenance/fetch-failure-timestamps/rollback/dry-run`、`/api/maintenance/fetch-failure-timestamps/rollback/apply`。它**不注册**
> 为 `MaintenanceOp`：`v73_offset` 必须由操作者显式传入（不猜偏移），且需要 manifest 精确回滚；
> 但复用框架的 `plan_token`/单飞锁原语，并在路由层显式补齐自动备份、域审计与回滚。契约见本文末
> 「`fetch_failure_timestamps` 专用端点」。

## 一、契约：MaintenanceOp

维护操作 = 注册表里的一个 `MaintenanceOp`（`pilotstd/monitor/maintenance_ops.py`），
不是散落的一次性端点。字段即契约：

| 字段 | 含义 | 前端/审计用途 |
|------|------|---------------|
| `op_id` | 稳定标识（如 `data_repair`） | 路径参数、审计 detail、i18n 键后缀 |
| `risk_level` | `low` / `medium` / `high` | 前端风险徽标；`high` 应额外人工复核 |
| `mutates_db` | 是否写库 | 为 `false` 时框架 apply 直接 422 拒绝；**文件型 op** 由 API 层按此字段分流到 op 内 apply（见 v0.271.0 节） |
| `backup_required` | apply 前是否强制备份 | `true` 时备份失败即中止（不降级） |
| `dry_run_supported` | 是否支持干跑 | 列表展示；`false` 时 dry-run 422 |
| `timeout_seconds` | SQL 执行预算（秒） | 挂 `sqlite3` 进度处理器，超时中止 |
| `categories` | 操作覆盖的数据类别 | 展示/审计辅助 |

回调（框架以关键字调用，便于扩展）：

- `plan_fn(db_path, timeout_seconds) -> dict`：**只读**生成计划；
- `render_fn(plan) -> dict`：计划 → API 视图（`plan_hash` / `counts` / 截断后的明细）；
- `apply_fn(db_path, plan, timeout_seconds, user_id, audit_resource) -> dict`：
  单事务应用 + 同事务域审计，返回 `{applied_rows, audit_log_id}`。

扩展方式：`register_op(MaintenanceOp(...))`（重复 `op_id` 默认拒绝）。当前导入期注册 **14 个 DB op**：
`data_repair`（0.236.0）、`pending_resolve_local`（0.259.0，实现拆到
`pilotstd/monitor/pending_resolve.py` 守 G-010）、`standard_validity_dirty_cleanup`
（0.267.0，实现拆到 `pilotstd/monitor/validity_dirty_cleanup.py`）、
`archive_baseline_backfill`（0.274.8）、`root_relocation`（0.274.9）、
`root_consistency`（0.274.13）、`root_consistency_repair`（0.274.14）、
`hash_trust`（0.274.15）、`repair_233`（0.274.20，实现拆到
`pilotstd/monitor/repair_233_op.py`，核心复用 `pilotstd/manager/repair_233.py`）、
`root_dirs_init`（0.274.21）、`attachment_url_backfill`（0.274.21）、
`announcement_reparse`（2026-12-15）、`announcement_backup_table_cleanup`
（2027-01-02，实现拆到 `pilotstd/monitor/backup_table_cleanup.py`，DEP-04 受控通道，风险 high）与
`root_standard_import`（2027-01-02，实现拆到 `pilotstd/monitor/root_standard_import*.py`，
库根标准 PDF 受控导入，风险 high）。
另有文件型 `capability_book_apply`（0.271.0，实现拆到
`pilotstd/monitor/capability_book_apply.py` 及写层/输入层两个子模块）：**注册时机**为
**`docker/app.py` 的 lifespan** 调 `capability_book_apply.ensure_registered()`
（失败只 `logger.error` 继续启动，幂等），因此不启动 lifespan 的测试/工具链看到的是上述
14 个 DB op（0.274.20 前为 8 个；0.274.21 增 `root_dirs_init`、`attachment_url_backfill`；2026-12-15 增 `announcement_reparse`；2027-01-02 增 `root_standard_import`、`announcement_backup_table_cleanup`）。

## 库根归位 `root_relocation`（0.274.9）

- dry-run 五类互斥：`relocatable / skipped_by_rule / undecidable / conflict / dup_at_target`；
  `sum == 库根直接文件数`，apply 后库根 = 原数 − relocatable。
- 只移动根直接文件；目标目录必须来自 `get_folder_name()` 且已存在（不新建）；同名不同内容
  conflict、同 sha256 dup_at_target、无法解析/无登记 undecidable，均不移动。
- 0.274.21（P2-17）：`root_file_rules.classify_root_file` 先按 0 字节/`45000CV`/图集号/
  3503·3543 表格/征求意见稿/吊车性能给出确定性目标；解析失败但属资料扩展名的进 `参考资料/`；
  0 字节文件以 `action=retire` 进 `_quarantine/retention/<日期>/` 并把对应索引标 `missing`
  （隔离区不登记）；apply 时创建隔离日期目录。公开视图附 `retire_count`，五类 counts 口径不变。
- 目标目录由 `root_dirs_init` op 幂等创建（dry-run 列缺失目录，apply mkdir + `ROOT_DIRS_INIT`
  审计）；`root_relocation` 仍要求普通目标目录已存在。

## 公告附件回填 `attachment_url_backfill`（0.274.21）

- dry-run 扫描 `<data>/announcements` 附件并按 `announce_no` 匹配 `attachment_url` 为空的公告行，
  返回 `matched / unmatched / ambiguous` 分布与截断明细；apply 先导出逐行 old/new/basis JSON，
  再按 `id + attachment_url 为空` UPDATE（并发幂等），写 `ATTACHMENT_URL_BACKFILL` 审计。
- 离线脚本 `scripts/ops/backfill_attachment_url.py` 共用 `pilotstd/announcement/attachment_backfill.py`
  同一套 `build_plan`/`apply_plan`；op 只是把执行通道搬到 admin API。回归：
  `tests/test_attachment_backfill_op_027421.py`。
- 事务边界：`root_relocation_intents` 写意图（pending）→ 移动（moved）→ 同事务改
  `file_index`+`standards.local_path` 或 `doc_index`（ledger_updated）→ done；失败按意图回退。
  恢复覆盖 `pending/moved/ledger_updated`：仅源在→rolled_back，仅目标在→回退源并改账，
  双存在/双缺失→failed 留人工；`docker/app.py` 启动在归档对账前调用
  `root_relocation_recovery.recover_pending_from_db`。回滚按 plan_hash 倒序。

## 公告重解析 `announcement_reparse`（2026-12-15）

- 解析器修复（WPS 废止日期、名称日期尾巴清理）发布后，对 `std_name` 含 `废止/作废` 或日期
  尾巴的公告做 dry-run：只读查询并返回公告数、受影响行数、计划哈希与截断明细。
- apply 逐公告先 `export_records_before_delete` 导出旧行并写 `ANNOUNCEMENT_REPARSE_EXPORT`
  审计，再调用既有 `reparse_from_source`（其自带重解析审计/导出契约）；任一导出失败则不继续。
- 框架仍执行写前自动备份、单飞锁、包络审计与 task history；回归：
  `tests/test_announcement_reparse_op_20261215.py`。生产 apply 需部署后用户窗口。

## 一致性收口 `root_consistency`（0.274.13）

- P2-19 replace：根上正本替换库内同名旧版，旧版进 `_quarantine/root_consistency/`；
- P2-20 rename：`T 未知行业(T)` → `T 团体标准`，目录 + file_index/doc_index/standards 同步；
- schema 91 `root_consistency_intents`，逐条可回滚；复用通用 ops dry-run/apply 路由。

## 库根标准 PDF 导入 `root_standard_import`（2027-01-02）

- **背景**：`GB/T 713.7-2023` 等标准 PDF 在标准库根、`file_index` 无行；`standards`
  旧记录 `local_path` 已不存在且 `sha256`（项目统一混合指纹 `hash_file_content`）与盘上不同。
  `scan_and_index` 四要素（含 hash）全命中才补行/修路径，hash 不一致不会自动修。本 op 只提供
  “只读盘点 → 人工确认 → 受控导入”通道，**不假设生产当前盘/库状态**；生产执行状态见本节末。
  入口：通用受控 ops 路由 `POST /api/maintenance/ops/{op_id}/dry-run` 与
  `POST /api/maintenance/ops/{op_id}/apply`（`op_id=root_standard_import`；admin + CSRF +
  `confirm=true` + `plan_token`；高风险、需备份、超时 300s）。
- **扫描范围**：只扫库根**直接** `.pdf` 文件（不递归目录/不跟符号链接，隐藏/临时文件跳过，
  非 PDF 只计数）；只处理可解析的标准 PDF。目标目录 = `get_folder_name(logical_code)`，
  **必须已存在**（不新建）；目标文件名沿用库根源文件名（不改名，与 `root_relocation` 同口径）。
- **允许动作**：
  - `new_import`：解析完整、目标目录存在、目标无同名冲突、`file_index` 无源/目标行、
    `standards` 无同名同大小/同 hash/路径候选 → move + `file_index` upsert + `standards` 登记
    （`scan_status='indexed'`、`local_path=target`，与归档 + scan 收敛终态一致）。
  - `replace_stale`：恰好一条 `standards` 行、code+name+size 相同、旧 `local_path` 为空或
    不存在、无其它同 hash 副本/候选、目标空闲 → move + **原位更新**该行
    `sha256/size/local_path/scan_status`（id/code/name 不变）+ `file_index` upsert；
    `basis` 明示 `same_code_name_size` / `old_path_missing`（或 `old_path_empty`）/
    `root_hash_differs_from_record`（若 hash 相同则 `hash_matches_old_record`，仅改指路径）/
    `unique_standard_row` / `no_other_same_hash_copy` / `target_free`，供人工确认。
  - `recover_intent`：上次 apply 崩在 COMMIT 前（意图在、文件已到目标、DB 未提交）→
    把文件移回源、写 `ROOT_STANDARD_IMPORT_RECOVER` 审计；回滚后重新 dry-run 再导入。
  - `skip`：源路径已有同 hash active 行、同 hash 已在活路径、目标已有同内容（`dup_at_target`）。
  - `needs_review`（apply 不碰）：`parse_failed/parse_insufficient`、`target_dir_missing`、
    `target_conflict`、`target_indexed`、`multiple_standard_rows`、`standard_size_mismatch`、
    `standard_name_mismatch`（同代号、同标题/同分册但名称不同，含大小不同）、
    `standard_path_alive`（旧路径仍存在）、
    `standard_path_conflict`、`same_hash_*`、
    `file_index_source_state`、意图日志歧义/损坏等。
- **计数口径**：`scanned_files = ignored_non_pdf + skipped_hidden + journal_covered_files +
  standard_pdfs`；`standard_pdfs = new_import + replace_stale + skipped +
  (needs_review − journal_needs_review)`；`planned_updates = new_import + replace_stale +
  recover_intent`；`journal_resolved` 为已收敛意图数（不计可执行）。
- **apply 与回滚**：框架自动备份 + 令牌哈希 + 单飞锁 + 包络审计。`apply_plan` 先处理
  `recover_intent`，再单事务 `BEGIN IMMEDIATE` 内重算 import 哈希（计划变了 → 409
  `plan_stale`）→ 写意图日志 → 逐文件校验源存在/目标空闲/目标目录在/源 sha256 →
  move + 目标端复验 → 同事务 upsert `file_index` + 新建/原位更新 `standards` +
  `ROOT_STANDARD_IMPORT` 汇总审计 → COMMIT。任一失败：ROLLBACK DB、按意图把已移动文件
  移回源并复验、移除已回滚意图、写 `ROOT_STANDARD_IMPORT_RECOVER`
  （`rolled_back_after_apply_failure`）；回移失败则保留意图，dry-run 以 `recover_intent` /
  `needs_review` 暴露，不静默留半状态。审计 detail 只含 plan_hash/计数/动作/文件名/行号，
  不含正文与完整路径清单。
- **恢复边界（不加 schema）**：意图日志为 `<data>/maintenance/root_standard_import_journal.json`
  （与 DB 同数据目录，先写 `.tmp` 再 `os.replace`，不依赖有保留期的审计表）。状态：
  `committed`（DB 两本账与文件均到目标）只计 `journal_resolved`；`rollback` →
  `recover_intent`；`cleanup`（DB 未提交、源仍在）视为已回滚，下次 apply 清理；
  `ambiguous`（源/目标双在或双无、hash 不符、日志损坏）→ `needs_review`，且 apply 拒绝
  任何新导入，需人工核对。崩溃窗口是“写意图后、DB COMMIT 前”：DB 自动回滚、文件可能
  已在目标，由 `recover_intent` 移回；**不自动补账**（保守）。本 op 不做启动自动恢复，
  残留须在下一次 dry-run 可见后 apply；多进程/多副本不共享进程锁与日志锁，适用单容器
  单写者；库根/DB 迁移后路径不匹配按 `ambiguous` 交人工。
- **与既有 op 边界**：`root_relocation` 只归位已有账本登记的散件；`root_consistency` 处理
  旧版仍存在的“替换”；`scan_and_index` 四要素全命中才补行/修路径；本 op 不改扫描口径、
  不手插 `file_index`、不删除旧 `standards` 行、不扩大到资料/图集或其它目录。
  回归：`tests/test_root_standard_import_op.py`（17 项：new/replace/713.1–713.8/歧义/skip/
  dry-run 零写入/apply+备份+审计/幂等/plan stale/失败回滚/崩溃恢复/日志歧义与损坏）。
- **生产执行状态**：**未执行**（截至 2027-01-02，本批只做本地开发/测试/提交）。窗口需先
  dry-run 复核盘上文件、`standards` 旧行（含 id=1169）、`file_index` 与目标目录，确认
  `basis` 后再 apply；不重做 2026-12-08 的只读结论，生产盘/库当前状态以窗口 dry-run 为准。

## 归位回滚 `root_relocation_rollback`（0.274.11）

- `POST /api/maintenance/root-relocation/rollback/dry-run`：`intent_id` 单条或 `plan_hash` 整批，
  只列“文件从哪到哪、账怎么改”，签发一次性令牌。
- `POST .../rollback/apply`：`plan_token`+`confirm`；文件 target→source、校验 sha256、
  同事务复原两本账、写 `ROOT_RELOCATION_ROLLBACK` 审计。
- 幂等：第二次同条返回 `already_rolled_back`；整批按 id 倒序，失败即停，已回滚条目保留。
框架与各 op 相互独立，新增 op 不改既有 op 行为。

### 本批 op：data_repair

`pilotstd/monitor/data_repair.py` 是 0.234 修复逻辑的**核心抽取**（脚本与 OP 同源）：

1. `favorite_done_path`：`favorite_downloads.status='done'` 但 `local_path` 悬空
   → 「标准号 + 名称」在 `file_index` 找**唯一**现存文件，改写 `local_path`；
2. `favorite_orphan_record`：`record_id` 指向已删除 `announcement_record`
   → 按归一标准号找**唯一**存活行，`favorite_downloads` + `user_favorites` **同事务**改指；
3. `announcement_matched_without_file`：**只观察不修复**（需人工确认索引行为何消失）。

硬约束：**不删除任何行、不改 `status`、不动 `file_index`**；只做"改指到已存在对象"。

### v0.259.0 新 op：pending_resolve_local（待确认安全子集核销）

生产实证（`docs/ops/2026-12-03-pending-drift-inventory.md`）：`pending_lookup` 811 行 pending
中 719 行读侧 `in_local_index=true`，但**不能整批核销**——多数是「本地是旧版 / 待确认是新版」
而非重复。本 op 只核销**安全子集**：`same_year_part_same` + `local_newer`，再排除
`reason IN ('file_missing','archive_conflict')`（生产预期 **391** 条）。实现在
`pilotstd/monitor/pending_resolve.py`（`data_repair` 的同构拆分：计划/应用/哈希/超时看门狗）。

**契约字段**：`op_id=pending_resolve_local`、`mutates_db=true`、`backup_required=true`、
`dry_run_supported=true`、`risk_level=medium`、`timeout_seconds=120`、
`categories=("same_year_part_same","local_newer")`。

**安全判据（不得第三套归一化）**：

1. 标准号键 `(归一化代号, 编号)` 直接复用 `reconcile_checks._announce_match_key`
   ——与 `matcher._find_in_file_index` 写 `matched`、读侧 `in_local_index` 同口径；
2. 索引键空间/行级 `(year, part)` 复用 `reconcile_checks._index_year_parts`
   （`_index_match_keys` 的同一实现底座；`part=-1` 表示无分部）；
3. 分类按优先级（命中即停）：

| 分类 | 条件 | 动作 |
|------|------|------|
| `unparsable` | 标准号不可解析 / 键非法 | 排除（计数） |
| `no_index_match` | 索引无同键行（`in_local_index=false`） | 排除（计数） |
| `pending_year_unknown` | 待确认年份缺失（解析 year=0） | 排除（计数） |
| `same_year_part_same` | 索引存在同年**且同分部** | **候选核销** |
| `same_year_diff_part` | 索引存在同年但分部不同 | 排除，留人工 |
| `local_newer` | 无同年、索引最大年份 > 待确认年份 | **候选核销** |
| `local_older_pending_newer` | 无同年、索引最大年份 < 待确认年份 | **绝不核销**（核销=新版永不下载） |
| `index_year_unknown` | 匹配键存在但索引行年份全缺失 | 排除（计数） |

4. 原因排除：`file_missing` / `archive_conflict` 不核销（本地索引"有"不代表真的已入库）；
   空 `reason` 归一为 `pending` 可纳入。

**dry-run 计划结构**（确定性，按 `standard_number, id` 排序）：

- `items[]`：`standard_number` / `name`（行内 `found_name→std_name→final_name`，仅展示）/
  `category` / `reason`（归一后）/ `source_site`——**不含路径**；
- `counts`：`planned_items`、`planned_updates`（= planned_items，一行一次 UPDATE）、`checked`
  （pending 总数）、`by_category`、`by_reason`、`excluded.{by_category, by_reason,
  local_older_pending_newer}`（后者显式计数）；
- `plan_hash`：只哈希 `(id, standard_number, category)` 排序后的 JSON（sha256），同一数据多次
  dry-run 稳定；数据一变即失效（409 `plan_stale`）。

**apply 语义（全有或全无）**：

- 框架先重算计划比对 `plan_hash`；进入事务 `BEGIN IMMEDIATE` 后**再用同一 `build_plan` 重算**
  比对一次（防 dry-run→备份→事务之间的 TOCTOU）；
- 任一行不再是 `pending`、或计划集合/分类不一致 → `PlanStaleError`（409 `plan_stale`）整体回滚，
  **不采用"跳过并计数"**（避免"部分核销"这种不可回滚的中间态）；
- `UPDATE pending_lookup SET status='resolved_local_index', resolved_at=? WHERE id=? AND status='pending'`
  （**新状态机字符串**；不删行、不改 `reason`、不覆盖 `archive_conflict`/`file_missing` 行）；
- 域审计 `audit_logs`（action=`PENDING_RESOLVE_LOCAL`）与 UPDATE 同事务，detail 只放
  `plan_hash` / `counts`（by_category 等），不落标准号清单或路径；
- 返回 `applied_rows` + `audit_log_id`；应用后重新计划应为 0（幂等收敛）。

**回滚**：行保留且状态是新字符串，一条 SQL 即可逆：
`UPDATE pending_lookup SET status='pending', resolved_at='' WHERE status='resolved_local_index'`
（维护窗口内单事务 + 审计；见运行手册 §5）。

### v0.267.0 新 op：standard_validity_dirty_cleanup（标准有效性脏数据清洗）

生产空名 12 条中 3 条是**无意义脏记录**（不是「站点未收录」的标准号），用户拍板：**不猜标准号、
不改其他行**，动作只有「删除该 `standard_validity` 行」。实现在
`pilotstd/monitor/validity_dirty_cleanup.py`（与 `pending_resolve` 同构：计划/应用/哈希/看门狗）。

**契约字段**：`op_id=standard_validity_dirty_cleanup`、`mutates_db=true`、`backup_required=true`、
`dry_run_supported=true`、`risk_level=medium`、`timeout_seconds=120`、`categories=PATTERNS`。

**已知损坏模式（命中即候选；正常标准号必带字母，不命中）**：

| 模式 | 判据 | 生产样本 |
|------|------|----------|
| `dirty_whitespace` | 原值有前导/尾随空白 | `" 19001-2020"` |
| `dirty_word_prefix` | 去空白后以 `WORD ` 开头（文件名文档属性词，不是代号） | `WORD 3503-2017` |
| `dirty_missing_code_only_digits` | 去空白后仅数字段（无任何代号） | `19001-2020` |

**dry-run 计划结构**（确定性，按 `id` 排序）：`items[]` = `id` / `standard_number`（原值原样）/
`pattern` / `action=delete_row`；`counts` = `planned_deletes`、`planned_updates`（=planned_deletes，
框架据此判收敛）、`scanned`、`clean`（正常行计数，证明不误伤）、`by_pattern`；`plan_hash` 只哈希
`(id, standard_number, action)`。

**apply 语义（全有或全无）**：框架重算计划比对 `plan_hash` → 事务 `BEGIN IMMEDIATE` 内**再重算**
一次（TOCTOU 双保险）→ 逐行 `DELETE standard_validity WHERE id=? AND standard_number=?` 且
`rowcount==1`，否则 `PlanStaleError` 整体回滚；域审计 `STANDARD_VALIDITY_DIRTY_CLEANUP` 与 DELETE
同事务；apply 前由框架 `Database.backup()` 自动备份；应用后重新计划为 0（幂等收敛）。

**回滚**：用响应 `backup_file` 从 apply 前自动备份恢复（停服替换库文件，框架既有流程）；
域审计 detail 只存 `plan_hash`/`counts`，不含行明细。**不自动 apply**：先 dry-run，用户批准后再带
`plan_token` + `confirm=true` 执行（运行手册 `docs/ops/2026-12-05-name-backfill-ops-runbook.md`）。

### v0.271.0 新 op：capability_book_apply（文件型 op，能力书受控回写）

**背景**：`config/site_capabilities.yaml` 是挂在宿主卷上的**手写 SSOT**，能力书回写长期只能
手工 `cp`（镜像内改文件随重启丢失，且无 dry-run/备份/审计）。本 op 把「两轮实测 → 聚合 →
写回 YAML → 热加载」提升为受控维护操作；**不自动 apply**，先 dry-run 人工批准。

**为什么是"文件型 op"**：现有框架 apply 以「写库 + `Database.backup()`」为前提
（`mutates_db=false` 的 op 被框架 apply 直接 422）。主控 2026-12-06 拍板：**框架一行不改**，
文件备份/写回/审计/热加载全部在 op 内，框架继续提供单飞锁 / 一次性 `plan_token` /
任务执行历史原语；`docker/api/maintenance.py` 的通用端点按 `mutates_db` 分流：
文件型 op 的 dry-run/apply 调用 op 内实现（`capability_book_apply.dry_run_op` /
`apply_op`），DB op 路径不变。

**契约字段**：`op_id=capability_book_apply`、`mutates_db=false`（写文件）、
`backup_required=false`（**文件型 op 不触发 DB 备份**；op 内做 YAML 文件备份）、
`dry_run_supported=true`、`risk_level=medium`、`timeout_seconds=300`、
`categories=("measurement_a","measurement_b","measurement_aggregate")`。

**输入契约（`rounds`）**：`rounds=[id1, id2]` = 两个实测 JSON 标识（`rounds[0]` 为较早一轮，
按 `finished_at` 校验顺序与 ≥6h 间隔），读取时**卷优先、镜像回退**：数据卷
`<data_dir>/capability_measurements/<run_id>.json`（Docker `/app/data/...`）优先；卷无该文件时
用镜像内置 `pilotstd/data/capability_measurements/<run_id>.json`（Docker `/app/pilotstd/data/...`）；
两处同名但 hash 不同 → 422 `measurement_conflict`（报两个路径，不猜）。文件结构/时间戳契约/
轮次先后见 `pilotstd/monitor/capability_measurement.py` 模块文档与
`docs/ops/capability-measurements.md`。

**聚合规则（唯一实现 `aggregate_status`）**：两轮都 exact → exact/稳定；一 exact 一 semi
（或都 semi）→ semi/不稳定；任一 miss → miss/不稳定；任一轮缺失该站 → **不写该站**。
写回只动 `status.*`：`measurement_status=measured`、`measured_at`（**较晚一轮**）、
`sample_size`、`measurement_a`/`measurement_b`（每块带 `run_id`/`started_at`/`finished_at`/
`inferred` + 计数 + 样本量/实测日期；**a=较早、b=较晚，按 `finished_at` 而非字段名排序**）、
`measurement_aggregate={status, unstable}`；**不改**路由字段（含 `historical_hit_rate`）
与站点集。

**dry-run**：只读（不写 YAML/实测文件、不 touch mtime、不写审计），返回
`plan_hash`/`plan_token`/`expires_in_seconds`/`sites_changed`/`sites_unchanged`/`unstable`/
`missing`/`unknown`/`diff`（按站点/字段 before-after）；令牌 `counts` 内绑定 `rounds`，
apply 据此重算同一计划（否则 409 `plan_stale`）。API 请求体：
`{"rounds": ["<较早一轮>", "<较晚一轮>"]}`（可选 body；DB op 忽略；聚合内部按 `finished_at`
排序，输出 `measurement_a`=较早、`measurement_b`=较晚）。

**apply（op 内，全有或全无）**：

1. 校验令牌存在/归属/TTL（框架 `_peek_token`）→ 单飞锁（框架 `_acquire_op_lock`）→
   消费令牌（一次性）→ 重算计划比对 `plan_hash`（不一致 409 `plan_stale`）；
2. 计划为空 → `already_clean=true`（不备份、不写盘、不 reload，**也不 bump 版本**）；
3. **文件备份** `site_capabilities.yaml.bak.<YYYYMMDDHHMMSS>`（同秒冲突追加 `-N`，
   `copy2` 逐字节）；
4. 计算并写入顶层 `book_version = max(当前, 镜像)+1`（v0.272.0）：`max` 按
   `(YYYYMMDD, N)` 比较；同日 N 递增、跨日重置 N=1；镜像取
   `/app/config-defaults/site_capabilities.yaml`（`CAPABILITY_IMAGE_PATH` 可覆盖），取不到 →
   退回「当前+1」，两者都无 → 当日 `.1`；保证回写后版本 **> 镜像版本**，重启 bootstrap 不覆盖；
5. ruamel round-trip 写 `.tmp`（保注释/顺序/行尾/双引号，头标记
   `# 由 capability_book_apply 生成，勿手改` 幂等）→ `os.replace` 原子替换；
6. **强制热加载** `reload_routing_service(path, force=True)`（失败 → 恢复 `.bak` →
   回滚 reload → 500 `reload_failed`）；
7. 域审计 `CAPABILITY_BOOK_APPLY`（detail 只含 `plan_hash`/`sites_changed`/`unstable`/
   `rounds`/`backup_path`/`reloaded`/`book_version_before`/`book_version_after`/
   `duration_ms`/`from_ip`）；
8. 返回 `{applied, already_clean, applied_rows, backup_path, audit_id, reloaded, plan_hash,
   before, after, duration_ms, book_version_before, book_version_after}`（API 响应模型保留既有
   字段，新增版本字段供 op 层/测试断言）。

**失败与回滚**：写盘前备份；写盘/热加载任一步失败自动用 `.bak` 原子恢复（含版本号回滚）并
返回 5xx，同时写 `CAPABILITY_BOOK_APPLY_FAILED` 审计；文件回滚失败升级为 500
`backup_restore_failed`（不静默）。人工回滚 = 用响应 `backup_path` 覆盖能力书；查询引擎
`get_routing_service()` 下次调用按 mtime 自动重载（无需重启容器）。

**错误码（文件型 op 增量）**：422 `rounds_required` / `rounds_invalid` /
`rounds_order_invalid` / `rounds_interval_too_short` / `measurement_missing` /
`measurement_invalid` / `measurement_conflict`（卷/镜像同名 hash 不同）；
500 `yaml_writer_unavailable` / `yaml_read_failed` /
`yaml_write_failed` / `backup_failed` / `backup_restore_failed` / `reload_failed` /
`config_unavailable` / `site_not_found`；409 语义与框架一致（`plan_token_*` /
`plan_stale` / `op_locked`）。

**测试**：`tests/test_capability_book_apply.py`（注册/dry-run/apply/失败回滚/版本回写/API）、
`tests/test_capability_book_writer.py`（24 站点 round-trip/原子写/备份恢复/顶层版本写入）、
`tests/test_capability_measurement.py`（聚合 6 组合/时间戳契约/双源读取）。

### v0.272.0：能力书版本号 + 测量 JSON 随镜像 + upload（配置与数据进生产）

**能力书启动比对**（`docker/bootstrap_capabilities.py`，纯 PyYAML/stdlib，entrypoint 在
DB 初始化前以 root 调用）：

| 场景 | 行为 |
|---|---|
| 卷缺失 + 镜像合法 | 建目录/播种/日志（`seeded`） |
| 卷缺失 + 镜像非法 | **拒绝启动**（唯一 fail-fast，exit 1） |
| 镜像 `book_version` > 卷 | 备份 `<yaml>.bak.<YYYYMMDDHHMMSS>` → 覆盖 → 日志 `old -> new`（`updated`） |
| 镜像 <= 卷（含旧卷无版本按 0） | 不动（旧卷无版本会被合法镜像覆盖） |
| 同版本但内容 sha256 不同 | ERROR 日志，继续用卷（`kept`） |
| 任一侧 `book_version` 非法 | ERROR 日志，继续用卷（`kept`） |

播种/IO 失败只记 ERROR 继续启动（不扩大到唯一 fail-fast 条件）。`/api/health` 新增只读
`capability_book: {version, source(volume|image|none), valid}`（卷优先、镜像回退，不写库、
不阻塞健康检查）。

**实测 JSON 随镜像 + 双源读取**：镜像内置
`pilotstd/data/capability_measurements/*.json`（`COPY pilotstd/` 覆盖）；启动时**只补不覆盖**
播种到 `<data_dir>/capability_measurements/`（同名同 hash 跳过、不同 hash ERROR 保留卷）。
读取顺序：卷 → 镜像；两处同名 hash 不同 → `measurement_conflict`。仓库提交的是**转换后的
程序契约 JSON**（由 `scripts/ops/convert_capability_measurements.py` 从 DSH raw 生成，raw 不入库）。

**上传接口** `POST /api/maintenance/uploads/{run_id}`：admin + CSRF；`run_id` 白名单
`[A-Za-z0-9._-]`（拒绝 `..`/路径分隔符）；body 为单轮 measurement JSON（若带 `run_id`
必须与路径一致），复用 `capability_measurement.load_round_from_bytes` 结构校验；同名同 hash →
幂等成功（`duplicate=true`，不重写）；同名不同 hash → **409 `measurement_exists`**（不覆盖证据）；
同目录 `.tmp` + `os.replace` 原子写 `<data_dir>/capability_measurements/<run_id>.json`；
审计 `CAPABILITY_MEASUREMENT_UPLOAD`。**不新增表/迁移**。

## 二、安全包络（6 层）

| # | 层 | 实现 | 失败语义 |
|---|----|------|---------|
| 1 | 授权 | `@require_role("admin")`（G-051）+ 既有 CSRF 中间件（`X-CSRF-Token`） | 401 / 403 |
| 2 | 干跑计划令牌 | `POST dry-run` 签发一次性 `plan_token`：绑定 `op_id` + `plan_hash`（sha256，只覆盖真实 UPDATE 项）+ TTL 600s | 409 `plan_token_invalid` / `plan_token_expired` / `plan_token_mismatch` |
| 3 | 执行前重算计划 | apply 用当前库**重新生成计划**并与令牌里的 `plan_hash` 比对；不一致即数据已变 | 409 `plan_stale`（要求重新 dry-run） |
| 4 | 单飞锁 | 同一 `op_id` 同时只允许一个 apply（进程内 `threading.Lock`，非阻塞获取）；占用时另写失败包络审计与 `skipped` 任务历史 | 409 `op_locked` |
| 5 | apply 前自动备份 | DB op：`backup_required` 时先 `Database.backup()` 到 `<data>/backups/pilotstd_maintenance_<op>_<ts>.bak`，失败即中止；**文件型 op**：op 内 `copy2` 备份目标 YAML 为 `<yaml>.bak.<YYYYMMDDHHMMSS>`，写盘/热加载失败自动恢复 | 500 `backup_failed` / `backup_unavailable` / `backup_restore_failed` |
| 6 | 审计 + 观测 | 包络审计 `MAINTENANCE_OP_APPLY` / `_FAILED`；域审计按 op（`DATA_RECONCILE_REPAIR` / `PENDING_RESOLVE_LOCAL` / `STANDARD_VALIDITY_DIRTY_CLEANUP` / `BACKUP_TABLE_CLEANUP` / `repair_233` 的 `PENDING_MISSING_CONFIRMED` + `FAVORITE_UNSUPPORTED`，均**与写操作同一事务**；**文件型 op** 为 `CAPABILITY_BOOK_APPLY` / `_FAILED`，op 内写、成功后含 `backup_path`/`reloaded`）；`task_execution_history` 落 `maintenance_op_dry_run` / `maintenance_op_apply`（`trigger=manual`） | — |

**审计 detail 只放元信息**：`op_id` / `plan_hash` / `before` / `after` 计数 / `applied_rows` /
`duration_ms` / `backup_file` / `from_ip` / `outcome`；**不放**计划明细（路径清单属业务数据）。

**域审计为什么在事务内**：`audit_logs` 行与 UPDATE 同事务提交 ⇒ "审计行存在 ⇔ 修复已提交"，
回滚时不会留下"改了但没记录"或"记录了但没改"。包络审计在框架层（事务外），
记录的是"这次远程请求的处理结果"，两者职责不同、刻意并存。

### 超时

`timeout_seconds` 通过 `sqlite3.Connection.set_progress_handler` 实现：每 1000 条 VM 指令
检查一次 monotonic 截止时刻，超时让 SQLite 中止当前语句（抛 `OperationalError: interrupted`
→ 框架映射 500 `apply_timeout`，事务回滚）。这是**SQL 级**看门狗，不会粗暴杀线程。

## 三、执行流程

### dry-run

```
POST /api/maintenance/ops/{op_id}/dry-run
  → admin + CSRF
  → observe_task_run("maintenance_op_dry_run", trigger=manual)   # 成功/异常都落 task_execution_history
  → op.plan_fn(db_path, timeout)                                 # 只读连接（mode=ro / query_only）
  → op.render_fn(plan)                                           # plan_hash + counts + 明细（截断）
  → 签发 plan_token（进程内存储，600s TTL，最多 128 个，过期淘汰）
  → 200 {plan_hash, plan_token, expires_in_seconds, counts, items, unresolved, observed}
```

dry-run **不写库、不写审计**；计划哈希只覆盖 UPDATE 项（未决/观察项随时间窗口变化，
纳入哈希会让合法令牌因无关数据变动而失效）。

### apply

```
POST /api/maintenance/ops/{op_id}/apply  {plan_token, confirm:true}
  → admin + CSRF；confirm!=true → 422 confirmation_required
  → get_op(op_id) —— 未知 op → 404 op_not_found
  → _peek_token：存在/归属/TTL 校验
   → 单飞锁（非阻塞）—— 占用则 409 op_locked（令牌未被消费，可重试）；
       并写 MAINTENANCE_OP_APPLY_FAILED 审计 + task history skipped(locked)
  → _pop_token：一次性消费（并发重复提交后到者 409）
  → observe_task_run("maintenance_op_apply")
      → op.plan_fn 重新生成计划 → plan_hash 与令牌不一致 → 409 plan_stale
      → 计划为空 → already_clean=true（不备份、不开事务、不写域审计）
      → backup_required → backup_fn()（失败即中止）
      → op.apply_fn：BEGIN IMMEDIATE → 逐行 UPDATE（rowcount==1 校验）+ 域审计 → COMMIT
      → 应用后重新生成计划 → after 计数（应为 0，证明幂等收敛）
  → 包络审计（成功/失败都写，含 from_ip）
  → 200 {before, after, applied_rows, already_clean, backup_file, audit_log_id,
         audit_ids（多域审计 op，如 repair_233；单域审计 op 为空数组）, duration_ms}
```

失败路径：令牌校验失败 → 409，**不写包络审计**（请求被执行前拒绝）；锁冲突 → 409，
仍写 `MAINTENANCE_OP_APPLY_FAILED` 审计与 `task_execution_history` 的 `skipped` 记录
（0.275.3 V4-05）；
进入执行后的失败（数据漂移、备份失败、单事务回滚、超时）→ 500/409 + `MAINTENANCE_OP_APPLY_FAILED`
审计 + `task_execution_history` 的 `error` 记录。

## 四、API 契约

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/api/maintenance/ops` | admin | 列出 op 契约（只读，无审计） |
| POST | `/api/maintenance/ops/{op_id}/dry-run` | admin + CSRF | 生成计划 + 签发令牌（只读，无审计，落 task history） |
| POST | `/api/maintenance/ops/{op_id}/apply` | admin + CSRF | 执行（写端点：令牌 + 锁 + 备份 + 审计 + task history） |

`apply` 请求体：`{"plan_token": "<dry-run 返回>", "confirm": true}`。

dry-run 可选请求体（v0.271.0）：`{"rounds": ["<round1>", "<round2>"]}`——仅文件型 op
（`mutates_db=false`）使用；DB op 传空/不传保持旧行为。文件型 op 的 dry-run 响应额外含
`sites_changed`/`sites_unchanged`/`unstable`/`missing`/`unknown`/`rounds`/`diff`/
`diff_truncated`，apply 响应额外含 `applied`/`backup_path`/`audit_id`/`reloaded`（其余字段默认值，
DB op 契约不变）。

错误响应统一为 `{"detail": {"code", "message_key", "detail"}}`（`message_key` 供前端 i18n）：

| HTTP | `code` | 语义 |
|------|--------|------|
| 401 | — | 未登录（中间件） |
| 403 | — | 非 admin / 缺 CSRF（中间件/鉴权装饰器） |
| 404 | `op_not_found` | 未注册的 `op_id` |
| 409 | `plan_token_invalid` | 令牌不存在/已消费 |
| 409 | `plan_token_expired` | 超过 600s TTL |
| 409 | `plan_token_mismatch` | 令牌属于另一个 op |
| 409 | `plan_stale` | 令牌计划哈希与当前数据不一致（要求重新 dry-run） |
| 409 | `op_locked` | 同一 op 已有 apply 在执行 |
| 409 | `plan_conflict` | 单事务内 `rowcount!=1`（已回滚；并发写导致的计划失效） |
| 422 | `confirmation_required` | `confirm` 不为 true |
| 422 | `dry_run_unsupported` / `apply_not_supported` | op 契约不允许该动作 |
| 500 | `backup_failed` / `backup_unavailable` | 自动备份失败（未改库） |
| 500 | `apply_timeout` | SQL 超时（已回滚） |
| 500 | `apply_failed` / `dry_run_failed` / `database_unavailable` | 其他受控失败 |

## 五、观测

- **审计**（`audit_logs`）：`MAINTENANCE_OP_APPLY`（`outcome` = `applied` / `noop`）、
  `MAINTENANCE_OP_APPLY_FAILED`（`error_code`）；域审计按 op 区分——`data_repair` 为
  `DATA_RECONCILE_REPAIR`（detail 含完整计划，是回滚依据），`pending_resolve_local` 为
  `PENDING_RESOLVE_LOCAL`（detail 只含 `plan_hash` 与计数分类，不含标准号清单），
   `standard_validity_dirty_cleanup` 为 `STANDARD_VALIDITY_DIRTY_CLEANUP`（detail 只含
  `plan_hash` 与计数，不含行明细）；`announcement_backup_table_cleanup` 为
  `BACKUP_TABLE_CLEANUP`（detail 只含 `plan_hash`、counts、表名与行数，不含行数据）；
  `repair_233` 为 `PENDING_MISSING_CONFIRMED` +
  `FAVORITE_UNSUPPORTED`（由 `apply_233` 逐组先写，detail 含行号/前值，不含文件路径）；
  文件型 `capability_book_apply` 为
  `CAPABILITY_BOOK_APPLY` / `_FAILED`（detail 含 `plan_hash`/`sites_changed`/`unstable`/
  `rounds`/`backup_path`/`reloaded`/`from_ip`，不含 YAML 全量内容）。
- **任务执行历史**（`task_execution_history`）：`maintenance_op_dry_run` /
  `maintenance_op_apply`，`trigger=manual`，status `success` / `error`，`error_message` 由
  `task_history` 统一截断到 1000 字符；`/monitor/tasks` 可见（任务名已登记三语映射）。
- **不新增日志表**。

## 六、手动维护操作通知链路（0.247.0 加固）

> 背景：手动操作"结果通知"必须与定时路径同口径，否则生产验收拿不到级别证据
> （`auto_backup` 校验未通过应为 `error`）。演练本体在 `pilotstd/manager/backup_drill.py`，
> 端点包装在 `docker/api/maintenance.py`；本模块文档记录两边的通知契约。

### 取用口径（唯一入口）

`docker/api/maintenance.py::resolve_notification_mgr(mgr)`：公开属性 `mgr.notification_mgr` 优先，
回退 `mgr._core.notification_mgr`，两者皆无返回 None。

**禁止**在手动端点另写 `getattr(mgr, "notification_mgr", None)`：门面（`StandardManager`）靠
`BaseFacade._CORE_PROXY_WHITELIST` 代理该属性，门面重构或换成只暴露 `_core` 的适配层/替身时，
这类写法会**静默**得到 None，下游 `run_backup_drill` 的 `_send_notification` 直接 return，
表现为"报告已落盘、通知行零条"（成功与失败都无线索）。

### 各手动端点语义

| 端点 | 是否通知 | 口径 |
|------|----------|------|
| `POST /api/maintenance/backup-drill/run` | 是 | 复用 `auto_backup` 事件的 `mode=drill` 分支；`ok=false` → `error`、`ok=true` → `info`。与定时演练调用同一 `run_backup_drill`，通知载荷逐字段一致 |
| `POST /api/maintenance/ops/{op_id}/apply` | 否（审计 + 任务历史） | 维护操作框架的观测出口是包络/域审计与 `task_execution_history`；不新增群消息（避免"点一次按钮=一条群消息"） |
| `POST /api/monitor/data-reconcile/run` | 否（产品明确静默） | 端点 docstring 已声明"只返回结果、不额外发通知，避免噪声"；周巡检 cron 才汇总通知 |
| `POST /api/backup/create` | 否（仅审计） | 手动备份写 `BACKUP_CREATE` / `BACKUP_CREATE_FAILED` 审计；同秒并发按 `-N` 后缀唯一命名（0.275.3 C-01）；定时 `auto_backup` 才走通知链 |
| `POST /api/backup/restore/dry-run` | 否（只读预检） | 仅管理员；返回检查项与一次性令牌，不写库/不移动文件 |
| `POST /api/backup/restore/apply` | 否（审计 + 回滚） | 仅管理员 + CSRF + `confirm=true` + 令牌；成功写 `BACKUP_RESTORE`，失败/回滚写 `BACKUP_RESTORE_FAILED` / `BACKUP_RESTORE_ROLLBACK`；恢复前强制安全备份 |

### 验证

- API 层：`tests/test_api_backup_drill.py::TestResolveNotificationMgr`（公开属性优先 / `_core` 兜底 /
  都无返回 None / `StandardManager` 代理形态）与 `test_manual_drill_notifies_via_core_fallback`
  （断言 `send_event` 被调用且载荷 `mode=drill, success=False`）。
- 端到端：`tests/test_backup_drill.py::TestManualTriggerNotificationChain`（手动/定时载荷逐字段一致；
  临时库 + 真实 `NotificationManager` 落 `auto_backup` 且 `level=error` 的通知行）。

## 七、回滚手册（摘要）

1. **未 apply**：无需回滚；重新 dry-run 看计数即可。
2. **apply 失败**：单事务已 `ROLLBACK`，数据未变；按错误码处理（`plan_stale` → 重新 dry-run）。
3. **apply 成功但需回退**：用 `backup_file`（`<data>/backups/pilotstd_maintenance_data_repair_*.bak`）
   恢复；**先停写（维护窗口）**，再 `sqlite3 <db> ".restore '<backup>'"` 或停容器替换文件；
   WAL 模式下必须连 `-wal`/`-shm` 一起处理。逐步操作见
   `docs/ops/2026-11-30-maintenance-ops-runbook.md`。
4. **只回退单行**：`data_repair` 按域审计 detail 的 `plans[].updates[]`（`old`/`new`/`row_id`）
   逐条反向 UPDATE，仍走单事务 + 审计；`pending_resolve_local` 因保留原行，直接
   `UPDATE pending_lookup SET status='pending', resolved_at='' WHERE id=?` 单行回滚（或按
   `status='resolved_local_index'` 整批回滚）。
5. **文件型 op（能力书回写）**：apply 成功但需回退 → 用响应 `backup_path`
   （`<config>/site_capabilities.yaml.bak.<YYYYMMDDHHMMSS>`）覆盖能力书；查询引擎按 mtime
   自动热加载，无需重启容器。apply 失败时 op 已自动恢复备份，只需按错误码处理
   （`plan_stale` → 重新 dry-run；`reload_failed` → 查看路由服务日志后重试）。
6. **迁移备份表清理 `announcement_backup_table_cleanup`**：`DROP TABLE` 不可逆，只能用
   apply 前自动备份 `backup_file` 恢复（停写后替换库文件及 `-wal`/`-shm`）；域审计只留
   `plan_hash`/counts/表名/行数，**无法按行回滚**。DROP 后空间进入 SQLite freelist，磁盘
   文件不会自动缩小；需要回收空间另走既有 `POST /api/monitor/db-health/vacuum`（带 confirm，
   不在本 op 的事务内）。

## 八、遗留风险与后续扩展点

| 风险 | 现状 | 后续 |
|------|------|------|
| 令牌/单飞锁是**进程内**状态 | 单容器部署足够；多副本/多 worker 时令牌可能落到另一进程 → 409 `plan_token_invalid`；锁不跨进程 | 需要时改为 DB 表或文件锁（`<data>/maintenance/`），契约不变 |
| 进程重启丢失令牌 | dry-run 后重启 → apply 409，重新 dry-run 即可 | 同上，可与持久化令牌一起做 |
| `timeout_seconds` 只约束 SQL | Python 侧纯计算（名称归一）不受进度处理器约束 | 大库匹配可加游标分页或预算检查 |
| 备份文件保留（2026-12-07 起已纳入） | 能力书 `<config>/site_capabilities.yaml.bak.*` 与 DB 定时备份统一**最近 5 份**：DB 由 `backup_paths.prune_old_backups`（`BACKUP_KEEP=5`，mtime 倒序、迁移快照豁免）；能力书由 `docker/bootstrap_capabilities.py::_prune_capability_backups` 在每次成功备份后裁剪（只匹配 `<卷名>.bak.*`，未知文件/迁移快照不删） | op apply 产生的 `.bak` 在下一次容器启动时纳入同一裁剪；**apply 路径不各自实现保留**（唯一 prune 点 = bootstrap），避免两套规则 |
| dry-run 观察项依赖时间窗口 | `announcement_matched_without_file` 用 30 天窗口/5000 行上限，与周巡检同口径 | 保持同源，改口径时同批改两处 |
| `data_repair` 的匹配规则仍是启发式 | 唯一候选才改指；无候选/多候选进 `unresolved` | 新类别按同一 contract 注册新 op，不动本 op |
| `pending_resolve_local` 的分类依赖"索引年份/分部" | 索引行年份为空 → `index_year_unknown` 排除；分部号命名差异（`GB 4053.3` vs `GB 4053`）按不同分部处理（保守） | 若生产后续确认分部命名口径，改 `_classify_year_part` 并同批改文档 |
| 核销后 pending 行保留在新状态 | 消费侧（`GET /api/pending`、Win/Web 卡片）只查 `status='pending'`，新状态自然不展示；**是否在维护页展示 `resolved_local_index` 属于后续 UI 需求** | 需要审计视图时经只读 API 暴露，不在本 op 内改 UI |
| `local_newer` 仍是启发式（本地有更新版本 ≠ 待确认那版已入库） | 生产 11 条中 7 条进入安全子集；用户批准仅核销安全子集并抽样复核 | 后续可要求「另存原始 pending 快照」或人工抽查后再核销 |

**后续候选 op**（不在本批）：`vacuum_db`（已有 `/api/monitor/db-health/vacuum`）、
`backfill_missing_index`（需下载链配合，默认只观察）、`notification_log_purge`（已有 cron）。

## 九、相关文档

- 运行手册：`docs/ops/2026-11-30-maintenance-ops-runbook.md`
- 实测文件契约（时间戳/双源/上传）：`docs/ops/capability-measurements.md`
- 能力书版本/边界：`docs/onboarding/08-known-boundaries.md`（能力书版本与测量双源小节）
- 0.234 修复语义与生产取证：`docs/ops/2026-11-30-data-integrity-remediation.md`
- 周巡检（只报告侧）：`docs/architecture/modules/monitor.md`
- 门禁登记：`docs/governance/gates.md`（v2.67）

## archive_baseline_backfill（归档管道 v2，2026-12-09）

- 模块：pilotstd/monitor/archive_baseline_backfill.py，注册进 maintenance_ops；
- dry-run：只读扫库，输出 standard/doc/manual 三类计数、已登记/回收站跳过数、计划项（含 path/sha256/size）；
- apply：框架自动备份 + plan_token + 审计；只 INSERT 缺失登记，幂等；不改文件、不碰 .recycle；
- 回滚：数据库自动备份恢复即可；op 自身不动文件。

## 一致性账本修复 `root_consistency_repair`（0.274.14）

一次性修复 P2-22：删除 3 条根 `file_index` 行；2 条新 hash standards 指向目标；
2 条旧 content standards 退役（NULL+pending）；1 条 standards 更新新 hash/size/path。
dry-run/apply 幂等，走通用 ops 路由。

> **0.274.16 隔离区不登记**：`root_consistency._replace` 移旧版到 `_quarantine` 时删除
> 该路径的 `file_index` 行；`archive_reconcile` 启动时清历史隔离登记并写
> `QUARANTINE_INDEX_REMOVED`。修复后库内登记 1127 + doc 1392 = 2519（与盘上跳过隔离区一致）；
> `duplicate_sha256` 同时排除 `_quarantine` 作防御。

## Hash 可信 `hash_trust`（0.274.15）

- dry-run：全量（分页/分批）比对 `file_index.file_hash` 与磁盘实际 sha256，列不一致清单；
- apply：按磁盘重算并回写 `file_hash`；审计 `HASH_TRUST_RECOMPUTE`；
- 缺件只计 `missing`，不计 hash 不一致；不改下载/查询/归档既有行为。

## 233 漂移修复 `repair_233`（0.274.20）

把 0.274.17 的 233 漂移定点修复（`pilotstd/manager/repair_233.py`，离线薄壳
`scripts/ops/repair_233.py`）暴露为维护操作，用户经 API 即可执行，无需容器 shell。
本 op **不复制修复判据**：判据/审计仍由核心模块的 `preview_233` / `apply_233` 承担，
`pilotstd/monitor/repair_233_op.py` 只做 `db_path` 适配、计划哈希与单事务包装。

**契约字段**：`op_id=repair_233`、`mutates_db=true`、`backup_required=true`、
`dry_run_supported=true`、`risk_level=medium`、`timeout_seconds=120`、
`categories=("pending_missing_unmarked","favorite_stale_non_terminal")`。

**两组目标**（与周巡检 `reconcile_checks` 同一实现）：

- pending 组：`status='pending'`、`file_path` 非空、文件不存在且 `reason != 'file_missing'`
  → 只 `UPDATE reason='file_missing'`（不改 `status`/`file_path`，不删行）；
- favorite 组：仅目标编号（默认 123）的非终态行 → `status='abandoned'`、
  `reason_code='no_adapter_for_type'`、`updated_at=datetime('now')`（不批量改其它行）。

**dry-run**：只读，返回待确认组可修数（生产 232）、收藏组可修数（生产 1）、
`drift_before`（实测）与 `drift_after`（预测）、待确认行号清单（截断上限 500，供核对不落路径）、
计划总数（planned_updates = pending + favorite）；框架签发 `plan_token`。`plan_hash` 只覆盖
pending 行号集合 + favorite 编号/可修性 + `stale_days`，同一数据重复 dry-run 稳定。

**apply（全有或全无）**：框架重算计划比对 `plan_hash` → `BEGIN IMMEDIATE` 内**再重算**
一次（TOCTOU 双保险）→ 调用 `apply_233`（每组先写域审计再 UPDATE）→ COMMIT。
域审计动作沿用核心模块：`PENDING_MISSING_CONFIRMED` / `FAVORITE_UNSUPPORTED`；
本 op **不再重复写同一动作**，框架另有包络审计。返回：

- `applied_rows`（pending + favorite 实际更新数）、`before` / `after` 计数；
- `audit_ids`（两条域审计 id，按写入顺序）与兼容字段 `audit_log_id`（最后一条）；
- `after.drift_after`（应用后实测漂移，应为 0）；无 DELETE、无文件移动。

**幂等**：第二次 dry-run 两组计划数均 0；带空计划令牌 apply 时框架直接
`already_clean=true`（不备份、不写域审计）。**回滚**：`pending_lookup.reason` 可按域审计
detail 的 `ids` 反写；目标收藏行按 `previous_status`/`previous_reason_code` 恢复，或用
apply 前自动备份整体恢复（停写窗口）。

## 迁移列级备份表清理 `announcement_backup_table_cleanup`（DEP-04，2027-01-02）

> **未执行状态**：截至 2027-01-02，本 op 仅在本地分支实现并通过临时库测试；**未部署、未在
> 生产执行 dry-run/apply、未删除任何表**。窗口期流程固定为「部署 → dry-run 只读盘点 → 用户
> 确认 → 带 `plan_token` + `confirm=true` apply」。本次改动未连接生产。

- **背景**：`superseded_by` 方向迁移留下两张列级备份表（分析快照 `announcement_record_bak_20261120`
  232,668 行、`announcement_record_bak_20261125` 233,933 行；2026-12-16 副本快照 DB 264.48 MB）。
  用户已同意：先只读盘点/看 dry-run；若批准删除，只删这两张，保留 3 张小型
  `_bak_20261125_file_index_status`（776）/`_bak_20261125_pending`（633）/
  `_bak_20261125_notification_user`（2,622）。实际行数以 dry-run 实测为准。
- **契约字段**：`op_id=announcement_backup_table_cleanup`、`mutates_db=true`、
  `backup_required=true`、`dry_run_supported=true`、`risk_level=high`、`timeout_seconds=120`、
  `categories=("drop_table",)`；实现 `pilotstd/monitor/backup_table_cleanup.py`，由通用
  `/api/maintenance/ops*` 路由自动暴露（无新路由）；apply 仍由框架强制 `plan_token` +
  `confirm=true` + 单飞锁 + 自动备份 + 包络审计。
- **固定白名单**：`ALLOWED_TABLES` 仅 `announcement_record_bak_20261120`、
  `announcement_record_bak_20261125`；**无表名参数**，客户端不能传表名。计划项若出现白名单外
  表名或 action 非 `drop_table` → 拒绝执行（`plan_stale`），不 DROP 任何表。
- **dry-run（只读）**：查 `sqlite_master` 判断白名单表是否存在，存在则 `COUNT(*)`；`counts`
  含 `planned_tables`、`planned_updates`（=待删表数，框架据此判非空）、`rows_total`、
  `tables`（`name/rows/action=drop_table`）、`db_size_mb`（主库+WAL 实际文件大小）、
  `free_pages`（freelist 页数）、`preserved_tables`（3 张小表 `name/rows/action=keep` 只读盘点）、
  `preserved_rows_total`；`plan_hash` = 仅对 planned 项 `(name, rows, action)` 按表名排序后
  规范 JSON 的 sha256。两张表都不存在 → `planned_updates=0`（已清理），不报错。
  通用响应模型会把 `items` 归一为 `MaintenancePlanItem`，**表名/行数以 `counts.tables` 为准**。
- **apply**：框架先重算计划比对 `plan_hash`；`BEGIN IMMEDIATE` 内再重算一次（TOCTOU 双保险）；
  仅 `DROP TABLE` 白名单内且存在于计划的表；域审计 `BACKUP_TABLE_CLEANUP` 与 DROP 同事务，
  detail 只放 `plan_hash`/`counts`/表名/行数（不落行数据）；`applied_rows` = 删除表的总行数；
  返回 `before`/`after`（after 由应用后重新计划得到，应为 0）。任一步失败 → 事务 `ROLLBACK`，
  数据与审计都不落；计划漂移 → 409 `plan_stale`。空计划 apply → `already_clean=true`
  （不备份、不写域审计）。
- **备份与回滚**：框架在 apply 前调用 `Database.backup()`（响应 `backup_file`）；备份文件包含
  删除前两张表的全部行（测试已断言），失败即中止（`backup_unavailable`/`backup_failed`）。
  回滚 = 用该备份恢复库文件（§七.6）；`DROP TABLE` 不可逆且审计不含行数据，不能按行回滚。
- **边界**：只删白名单两张表；**不碰** 3 张 `_bak_*` 小表、公告/索引/审计等其它表；不提供任意
  表名参数；不执行 `VACUUM`（DROP 后空间进 freelist，磁盘回收另行处理）。清理只能走本 op：
  `POST /api/query` 是标准检索查询接口；管理员 SQL 端点 `POST /query`
  （`docker/api/admin_db.py`）的 `DROP TABLE` 白名单（`_ALLOWED_TABLES`）不含这两张备份表，
  **不能经 `/query` DROP 它们**。注意 `/query` 的既有边界仍允许带 `WHERE` 的 DELETE/UPDATE
  等写操作，但那会绕开本 op 的令牌/自动备份/域审计——窗口期必须明确禁止用 `/query` 对这两张
  备份表做任何写操作，只用本 op。
- **测试**：`tests/test_backup_table_cleanup_op.py`（dry-run 只读/计数/哈希、空计划幂等、
  apply 只删白名单两张 + 自动备份内含原表 + 域/包络审计、保留表与无关表不动、plan_stale
  与事务内重算、白名单外计划项拒绝、API token+confirm）。
## `fetch_failure_timestamps` 专用端点（DEP-02，v0.287.0）

**为什么不是通用 op**：`v73_offset` 需显式人工确认（脚本/runbook 不猜偏移）；通用 DB op 的
dry-run 不收参数、apply 无法取回参数；`plan_token` 需同时绑定偏移与计划行；且本动作需要
逐行 manifest 精确回滚（通用 op 只有整库备份）。因此走专用 admin API，共享核心抽到
`pilotstd/monitor/fetch_failure_timestamps.py` + `fetch_failure_timestamps_rollback.py`；
`scripts/repair_fetch_failure_timestamps.py` 保留为薄 CLI 壳（参数/退出码/备份/manifest 兼容）。

**核心语义**：
- 只改 `fetch_failures.created_at`：`YYYY-MM-DD HH:MM:SS`（naive UTC）→ 同日 `T...+00:00`；
  `…+OFFSET` 且 `OFFSET == v73_offset` → 保留墙上时间改 `+00:00`；显式 UTC/`Z`/其它偏移/不可解析/空
  不改（其它偏移与不可解析进入 `needs_review`）；
- `v73_offset` 只接受 `±HH:MM`（可省略；省略时只修 naive，偏移行留 review）；不猜偏移；
- dry-run/apply 均重算同一计划并比对 `plan_hash`（覆盖 `v73_offset` + 待改行 `(id, old, new, kind)`）；
  事务内再次重算，逐行 `WHERE id=? AND created_at IS ?`，`rowcount!=1` 整批回滚；
- apply：路由先整库备份（`<data>/backups/pilotstd_maintenance_fetch_failure_timestamps_<ts>.bak`）→
  core 写 manifest（`<db>.repair-<YYYYMMDD_HHMMSS>.json`，含 plan_hash/v73_offset/rows old-new）→
  单事务 UPDATE + 域审计 `FETCH_FAILURE_TIMESTAMPS_REPAIR`（与 UPDATE 同事务）；失败写
  `FETCH_FAILURE_TIMESTAMPS_REPAIR_FAILED`；
- rollback：`rollback/dry-run` 校验 manifest 当前值全部 == `new`（任一不符 409 `rollback_conflict`，不写）；
  `rollback/apply` 恢复前再做一次整库安全备份，事务内再次校验并恢复 old，写 `FETCH_FAILURE_TIMESTAMPS_ROLLBACK`；
- 令牌/单飞复用 `maintenance_ops._issue_token/_peek_token/_pop_token/_acquire_op_lock`（sentinel
  `fetch_failure_timestamps`，不注册进 ops 列表；repair/rollback 共用一把锁与 OP_ID，`counts.mode`
  区分模式；repair token 不能用于 rollback）；dry-run/apply 落 `maintenance_op_dry_run/apply` 任务历史；
- 错误体沿用 `code/detail`；已知 maintenance 码带 `message_key`；新增码 `invalid_v73_offset`、
  `rollback_conflict`、`manifest_invalid`、`manifest_not_found` 不带 UI 文案（本端点无 Web 卡片）。

**API 契约**（全部 admin + 全局 CSRF；不接受 DB 路径/凭据）：

| 方法/路径 | 请求 | 响应摘要 |
|---|---|---|
| `POST /api/maintenance/fetch-failure-timestamps/dry-run` | `{"v73_offset":"+08:00"}`（可省略，`extra=forbid`） | `plan_hash/plan_token/expires_in_seconds/v73_offset/counts/offset_histogram/items/needs_review`（明细截断 200） |
| `POST /api/maintenance/fetch-failure-timestamps/apply` | `{"plan_token":"...","confirm":true}` | `before/after/applied_rows/already_clean/backup_file/manifest_file/audit_log_id/duration_ms` |
| `POST /api/maintenance/fetch-failure-timestamps/rollback/dry-run` | `{"manifest":"<db>.repair-<stamp>.json"}`（仅 DB 同目录 basename） | `plan_hash/plan_token/manifest/counts/items` |
| `POST /api/maintenance/fetch-failure-timestamps/rollback/apply` | `{"plan_token":"...","confirm":true}` | `restored_rows/backup_file/audit_log_id` |

**边界**：令牌/单飞/锁为进程内（单 uvicorn 进程；重启丢令牌、多 worker 不互斥）；manifest 只接受
DB 同目录合法 basename（拒绝路径分隔符/`..`/跨库）；不删行、不改其它列/表/schema；域审计 detail
只放 `plan_hash/v73_offset/counts/manifest_file`，不放业务值；`audit_logs` 默认保留 180 天，精确回滚
以 manifest 文件为准。测试：`tests/test_api_fetch_failure_timestamps.py`（10 例）+
`tests/announce/test_fetch_failure_timestamps.py`（8 例，CLI/写入点）。
