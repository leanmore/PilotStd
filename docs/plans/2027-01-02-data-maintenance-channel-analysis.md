# 数据维护通道与待执行数据动作分析（2027-01-02）

> 性质：**只读分析**。未写生产库/生产文件、未改生产配置/容器、未创建新代码；生产数字均为最后已知只读值，需窗口再确认。
> 最后已知生产状态：`/api/health` → **v0.284.0**（`6d17740d…`）、schema **101**、status ok（2027-01-02 05:52 +08:00）；v0.286.0 已发布但未部署（DEP-01）。
> 回答两个问题：①除 DEP-02 外，还有哪些“因为没有渠道/窗口”没做的数据处理？②用 admin maintenance op，还是新建 API 端点？

> **实现状态（2027-01-02 v0.287.0 已发布、未部署）**：本分析的建议已落地并合并入 main——DEP-02 专用 admin API（PR #314）、DEP-04 备份表清理 op `announcement_backup_table_cleanup`（PR #315）、DEP-05 库根导入 op `root_standard_import`（PR #316）、P2-06 生产执行 runbook（PR #313）；v0.287.0 已发布（Release `2027-01-02T07:37:45Z`；tag `af21871f`）；均**未部署、未执行生产**。部署 v0.287.0 后按本分析与 `docs/ops/` runbook 执行；DEP-06 暂缓。

## 一、结论摘要

1. **仓库证据里，仍明确待生产执行的数据写入只有 2 项**：
   - **DEP-02** `fetch_failures.created_at` 历史时区修复。但 2026-12-13 生产只读该表为 **0 行**（`docs/governance/ISSUE_LEDGER.md` P2-30 节），必须先只读盘点；若仍为 0 行，**没有修复对象**，可按证据关闭，不能把“脚本未运行”写成“已修复”。
   - **P2-06 生产历史 PDF 全文回填**：这是当前真正的大项；生产 v0.284.0 已有 `archive-pdf-backfill` CLI，v0.285.0 起才有 Web 控制；生产真实库全量回填**未执行**，用户 2027-01-01 决定“待 v0.284.0 部署后再执行”。
2. **另有 2 项待用户拍板**：迁移列级备份表清理（约 46.7 万行，DB 264.48 MB）；GB/T 713.7-2023 索引缺口及同类库根散件（需先只读复核当前盘/库状态）。
3. **1 项大规模数据采集未启动（是否算待办取决于业务是否启用）**：法规合规全量采集（flk 约 31,868 条 / 约 96,245 次 HTTP，日配额 5,000 约需 20 天；SAMR 616 条；默认调度关闭、设计为部署后手动发起；生产无 run 证据）。
4. **其余多数已执行或已决定不做**：`standard_validity` 3 条脏行已于 2026-12-06 执行；`data_repair`、批次 12、`root_relocation`、`attachment_url_backfill`、`announcement_reparse`、`repair_233` 均有生产回执；`pending_resolve_local` 安全子集为 0；A-46 已确认不可恢复；Win 本地库无数据可清。**旧文档多处滞后，见 §三/§五。**
5. **通道选择结论**：
   - 无参数、由当前库状态唯一决定计划、单事务、可整库备份兜底的修复 → **admin maintenance op**（现有通用 `/api/maintenance/ops` 通道）。
   - 需要人工断言参数（如 v73 偏移）、需要逐行 manifest 精确回滚、或长时/可中断/进度监控 → **专用 admin API / 后台任务端点**（已有 `archive-pdf-backfill`、`root_relocation_rollback`、`capability_book_apply` 特例先例）。
   - **不建“通用 SQL / 任意数据处理”端点**；每个写端点保持固定语义与既有安全包络。
6. **因此，对 DEP-02 我修正原方案 1**：不建议硬塞进通用 op。推荐**专用 admin API（dry-run / apply / rollback）**，共享核心与脚本；先只读盘点——**0 行则关闭，有行再实现并执行**。若坚持让它出现在维护 op 列表，只能走 `capability_book_apply` 式特例（改通用 API/响应/Web 输入并额外做回滚路由），成本更高，不推荐。详见 §四。

## 二、待执行 / 待拍板的数据动作

| 项 | 最后已知事实（证据） | 阻塞 | 建议通道 | 下一步 |
|---|---|---|---|---|
| **DEP-02** `fetch_failures.created_at` 历史修复 | 脚本/runbook/副本 apply+rollback 已交付；生产未执行；**2026-12-13 生产只读 `fetch_failures` 0 行**（`ISSUE_LEDGER` P2-30）。v0.284.0 写入点仍会写 UTC naive，v0.286.0 起才显式 `+00:00`。 | 缺生产窗口/可达 admin 通道；修复对象可能为 0 | 专用 admin API（`v73_offset` 显式参数 + manifest 回滚）；CLI 仅作兜底 | 窗口先只读盘点（总数、分类、非 UTC 偏移直方图）；0 行→证据关闭；>0→按 §4.4 实现/执行 |
| **P2-06 生产历史 PDF 全文回填** | 仅全新临时 30 样本库验证 30/30（28 COMPLETED + 2 PARTIAL、619 页/514,226 字符、1,575.428s）；生产真实库未回填。v0.284.0 含 CLI `archive-pdf-backfill`；Web `ArchivePdfBackfillCard` 自 v0.285.0 起（生产未部署）。 | 缺窗口；Web 渠道另缺部署；长时任务 | **现有专用后台任务渠道**：v0.284.0 CLI 或部署 v0.286.0 后 Web 卡片；**不做成 op** | 备份 → dry-run → 空闲窗口运行（可续跑）→ 失败页/完整性/复跑核对；记录 state/report；执行前注意现有 Web 控制无自动备份/计划令牌绑定 |
| **迁移列级备份表清理** | `announcement_record_bak_20261120` 232,668 行、`announcement_record_bak_20261125` 233,933 行；另 `_bak_20261125_file_index_status` 776、`_bak_20261125_pending` 633、`_bak_20261125_notification_user` 2,622 行；DB 264.48 MB（<500 MB warn，2026-12-16 副本快照）。 | 待用户确认；删除即失去迁移回滚依据 | 暂无现成 op；审批后走受控 op 或窗口运维（先整库备份） | 用户决定保留/删除；若删：先整库备份，再按白名单逐表 DROP + 审计；同时确认 3 张 `_bak_*` 去留 |
| **GB/T 713.7-2023 索引缺口（含 713.1–713.6/713.8 同类）** | 2026-12-08 只读：盘上根文件 `f1d6…` 存在；`file_index` 无行；`standards id=1169` 的 `local_path` 不存在且 `sha256=e342…` ≠ 盘上 `f1d6…`；`scan_and_index` 补行要求四要素（含 sha256）全命中，hash 不一致不会自动修。**2026-12-14 `root_relocation` 的 900 条分类清单不含 713.7/713.1–713.8，且归位后库根为 0** → 当前状态与旧文档“仍在库根”不一致，需只读复核。 | 待用户口径（以哪份为准、归档入口还是库根导入 op、是否处理同族）+ 窗口 | **维护 op（新“库根导入/对账”或既有归档入口）**；不可手插 `file_index`/手搬 | 窗口只读复核 `standards id=1169`、`file_index`、盘上路径/hash；用户拍板后实现/执行 |
| **法规合规全量采集** | 设计：默认调度关闭，full 由部署后手动发起；flk 约 31,868 条（动态）/约 96,245 次 HTTP，`daily_cap=5000` 约 20 天；SAMR 616 条；容器内 CLI `python -m pilotstd.cli.commands legal sync --source flk --mode full`；生产 v0.284.0/schema 101 已有代码，但无生产 run 证据，无 Web 写端点。 | 待用户决策是否启用 + 长窗口/执行通道 | **不适用 op**；若启动需长时/可续跑任务通道（容器 CLI 或专用 admin job API） | 用户决定启动/暂不/不做；若启动：先有界 dry-run/小批验证、备份计划、配额与续跑方案，再开增量/对账 |

### 不在“生产待执行”清单（本地 / 外部 / 已决定不做）

- **ARCH-01-DATA**：仅 `C:\Temp\PilotStd-win-gui-20261219\标准库\...` 本地跑测库 1 个错名文件 + `file_index.id=1`；待单独审批的本地一次性改名；非生产，临时目录若已删则自然失效（`docs/audits/2026-12-19-win-arch01-fix.md` §4）。
- **A-46 隔离文件丢失**：61 条 `file_missing` 中仅 6 可查、恢复 0/6；已按用户拍板归档“确认丢失”，pending 留痕不核销；触发条件 = 新增适配器/映射后重取（`docs/ops/2026-11-29-a46-recovery-attempt.md`）。
- **`pending_lookup` 421 条**：2026-12-07 用户拍板只清安全子集；生产 dry-run `planned_items=0`，按“说明保留理由”结案，未 apply（`docs/plans/2026-12-07-open-items-ledger.md` H 节）。
- **附件孤儿 211 / `.bin` 等**：2026-12-14 复核为 401 matched / 211 unmatched / 201 `.bin` 全 unmatched，用户确认属预期、不猜；不处理（`docs/records/2026-12-15-027422-release-evidence.md`）。
- **`announcement_reparse` 残余 144 条公告行/1,147 行**：当前解析器逐行检查 0 行会再改；属旧噪声，不用重复 reparse 硬刷，需另立解析规则再评估（`docs/records/2026-12-16-027502-release-evidence.md` §6）。
- **Win 本地真实库附件数据**：WG-02 只读统计本地库 `announcements=0 / announcement_record=0`；无可做的历史清洗；后续数据增长再评估（`docs/reference/announcement-pipeline.md`）。
- **缓存 stale 1,057 行**：已知不清理（`docs/records/2026-12-15-027422-release-evidence.md`）。
- **P2-24 生产 restore apply**：破坏性边界；副本已验，生产 `restore_apply` 未执行但**不列为数据待办**（`docs/records/2026-12-15-027422-release-evidence.md`）。
- **Telegram 33 行历史明文通知、FTS、A 通道生产写入器、合规真实金集/质量**：已决定不回填/仅阈值触发/未立项/未验证；非待执行数据动作。

### 待只读复核（不直接当待办）

- **P2-16 `announcement_matched_without_file=220`**：main 台账只有现象与触发条件；本地未合并 `audit/ledger`（`f2252cc0`）称 12-14 `preview=0`；需窗口只读确认，不直接列为修复动作。
- **U-1/G-38 `standard_validity.last_status` 历史 NULL**：代码已改“登记/首次检查/未变化”路径，历史回填由周期检查触发；未看到 `last_status IS NULL` 的生产复核数字。窗口只读核对；若仍大量空，需一轮时效检查（生产写）。
- **生产旧 `/app/data/.jwt_secret`**：D2 只证本地已删、代码不再读写；无生产文件删除记录；属安全卫生，不是数据修复。
- **`root_consistency` / `root_consistency_repair` / `hash_trust` 的生产回执**：本地未合并分支 `audit/ledger`（`f2252cc0`）记录 `ROOT_CONSISTENCY_APPLY id=14600 applied=4`、`ROOT_CONSISTENCY_REPAIR id=15170 applied=5`、`HASH_TRUST_RECOMPUTE id=15416 applied=3`；main 台账仍多处写“生产待执行”。按已执行、不重做处理；建议窗口只读核对并合并/归档回执，避免下一份报告再误列。

## 三、已核实完成（不要重复做）

| 事项 | 生产/验证证据 | 结论 |
|---|---|---|
| **`standard_validity` 3 条脏行** | **2026-12-06 09:37 已签字 apply**：`planned_deletes=3`、`applied_rows=3`、`scanned=1196`、`clean=1193`；备份 `pilotstd_maintenance_standard_validity_dirty_cleanup_20261206_093735.bak`；`audit_log_id=12668`；id 536/1626/1627 查无；复验 planned=0（`docs/ops/2026-12-06-nas-recovery-verification.md` §三、CHANGELOG）。 | **已执行，非待办**；`08/26/27/runbook` 旧“待批准未 apply”是文档漂移，本 PR 回写 |
| P2-11 畸形 `standard_validity` 键 | 2026-11-15 生产 apply 819→813；12-06 再清 3 条脏行；12-14 只读 1193 行、前导空格/缺代号/WORD 畸形键 0 | 已完成 |
| A-40 / C3 / `superseded_by` 方向 | 11-25 批次 12 已执行（A-40 系统事件归 0；C3 `未生效`→`即将实施` 10 行；`superseded_by` 清 9,959 行/10,436 值、反填 9,510 行、残留 0） | 已完成 |
| `data_repair` | 2026-12-01 生产 apply：`planned_items=11 / planned_updates=12`、`applied_rows=12`、`audit_log_id=11903`、复跑 planned=0（`docs/ops/2026-12-01-v245-acceptance-and-repair.md` §6） | 已完成 |
| `root_dirs_init` / `root_relocation` / `attachment_url_backfill` | 2026-12-14 生产：`root_dirs_init` applied 3（audit 16167）；`root_relocation` applied 900（audit 16171，库根 900→0）；`attachment_url_backfill` applied 401（audit 16185；复跑 matched=0）（`docs/records/2026-12-14-027421-release-evidence.md`） | 已完成 |
| `root_consistency` / `root_consistency_repair` / `hash_trust` | 本地 `audit/ledger` 回执见上；2026-12-13 09:10 root repair 后实测库根 900、缺件/孤儿/重复（排除隔离后）0（`docs/ops/2026-12-12-root-repair-runbook.md`） | 按已完成；文档回执待补 |
| `announcement_reparse` | 2026-12-16 生产：183 公告/47,199 行；备份 `pilotstd_maintenance_announcement_reparse_20261216_062756.bak`；审计 183/导出 186；复跑 0 行会被当前解析器再改 | 已完成；残余 144 属旧噪声另行立项 |
| `repair_233` | 2026-12-14 生产：`applied_rows=233`（232 pending + 1 favorite）、drift=0、二次 dry-run 0/0、audit_ids=[16054,16055] | 已完成 |
| `pending_resolve_local` | 2026-12-07 生产 dry-run `planned_items=0`；按说明保留结案，未 apply | 已关闭 |
| `archive_baseline_backfill` | 基线 dry-run `disk_files=2522 / already_registered=2522 / extra_files=0` | 不需要执行 |
| `attachment_url_backfill` 未匹配 211 | 用户确认属预期、不猜、不处理 | 已决定不做 |
| A-46 | 恢复 0/6，确认丢失，pending 保留痕迹 | 已决定不投入（触发式） |

## 四、通道分析：admin maintenance op 还是专用 API

### 4.1 通用 maintenance op 已具备什么

- 入口：`GET /api/maintenance/ops`、`POST /api/maintenance/ops/{op_id}/dry-run|apply`（`docker/api/maintenance.py`）；Web 维护页 `MaintenanceOpsCard` 自动列出。
- 安全包络（`docs/architecture/modules/maintenance.md` §二）：admin + CSRF；一次性 `plan_token`（绑定 op_id + plan_hash + TTL 600s）；apply 重算/比对 plan_hash；op 级单飞锁；apply 前 `Database.backup()`（保留最近 5 份）；包络审计 + 域审计 + `task_execution_history`；单事务 + 旧值校验；after 重新计划验证幂等。
- 当前 12 个 DB op + 文件型 `capability_book_apply`；新增 op 不需要新路由/新前端，只补三语 title/desc 与文档/测试。
- **结构性限制**：
  - `MaintenanceOp` 无参数位；`plan_fn(db_path, timeout_seconds)` / `apply_fn(db_path, plan, timeout_seconds, user_id, audit_resource)` 固定签名；DB op 的 dry-run **忽略请求体**（`MaintenanceDryRunRequest` 只有文件型用的 `rounds`）。
  - 计划必须完全由当前库状态决定；apply 重算同一计划；无法传入“操作者确认的偏移/目标集合”。
  - 无 manifest 级精确回滚；域审计 detail 可放明细，但 `audit_logs` 默认保留 180 天，且不是通用回滚接口；`backup_file` 是整库、需停写恢复、会被保留策略裁剪。
  - 同步、请求内完成；TTL 600s；进程内令牌/锁；无进度/取消/断点；不适用于长时任务。

### 4.2 专用 API / 后台任务端点适合什么

| 先例 | 为什么不用通用 op | 可复用的东西 / 缺口 |
|---|---|---|
| `archive-pdf-backfill`（GOV-06，`docker/api/archive_pdf_backfill.py` + `b_web_backfill.py`） | 长时、可停止/续跑、需进度/状态、候选集随索引变化；跨数百至数千文件，不能单事务/600s | 有 admin+CSRF、start 需 confirm、单飞、状态/报告/state、stop、审计；**缺** apply 前自动备份、plan_token 绑定、任务历史 |
| `root_relocation_rollback`（`docker/api/_maintenance_rollback.py`） | 需要参数（intent_id / plan_hash）与逐条校验回滚 | 复用框架令牌/单飞原语（不注册 op）；**缺口**：专用路由未自动备份、未写包络审计/任务历史，不能照抄 |
| `capability_book_apply` | 文件型副作用（YAML 备份/热加载）；框架 DB 备份不适用 | 走 op 特例：op 自有 dry_run_op/apply_op，通用 API 按 mutates_db 分流；参数 `rounds` 存 token counts 并绑定计划；证明“token 携带参数”可行 |

### 4.3 选型矩阵

| 数据动作类别 | 推荐通道 | 理由/例子 |
|---|---|---|
| 无参数、当前库唯一决定计划、单事务、可整库备份兜底 | **通用 maintenance op** | `data_repair`、`pending_resolve_local`、`repair_233`、`attachment_url_backfill`、`validity_dirty_cleanup` |
| 需人工断言参数（偏移、目标集合、截止时间）且参数决定计划 | **专用 admin API**（参数进 token counts 并绑定 plan_hash）；若必须进 ops 列表走 op 特例 | DEP-02 的 `v73_offset`；`root_relocation_rollback` 的 intent；`capability_book_apply` 的 rounds |
| 需逐行 manifest 精确回滚、回滚前校验当前值 | **专用 apply + rollback 端点**（或既有 intent/manifest 机制） | DEP-02；root relocation intent；`data_repair` 域审计中的 old/new |
| 长时、可中断、可续跑、需进度/状态/停止 | **专用后台任务端点 + state/status** | `archive-pdf-backfill`、法规全量采集（若启动） |
| 批量删除/不可逆/依赖外部不可重算状态 | 不应自动跑；必须窗口 + 人工复核 + 整库备份 | 备份表清理；validity 脏行删除也只做已确认行 |
| 只读盘点/诊断 | 只读 GET 或只读 dry-run，不写库/审计 | 窗口前盘点 |
| 禁止 | API 内 shell 调 `scripts/`；通用 op 接任意客户端 params；自动猜偏移；长任务同步跑；绕过 admin/CSRF/审计 | — |

### 4.4 DEP-02 推荐：专用 admin API（不是通用 op）

**为什么不用通用 op**：

1. `v73_offset` 必须由操作者显式确认（脚本/runbook 的不变量“**不猜测偏移**”）；通用 DB op 的 dry-run 不收参数、apply 无法取回参数，硬塞只能：
   - A 扩展框架 `params`：改共享契约 + token + API + 测试 + Web，涉及 12 个现有 DB op；`maintenance_ops.py` 有效行 389，接近 400 警告档；
   - B 从数据自动识别唯一非 UTC 偏移：与“不猜测偏移”冲突，且 `+08:00` 误标与 `+09:00` 其它偏移并存的测试样本会暴露语义风险；
   - C 文件型/专用特例：见 D1。
2. DEP-02 的回滚语义是 **manifest 精确回滚**（校验每行当前值 == new 才恢复 old；任一不符整批拒绝），通用 op 没有 manifest 字段/通用回滚端点；框架整库备份只能作粗粒度兜底（停写恢复、丢后续写入、保留 5 份）。
3. 该表历史行可能很少（2026-12-13 为 0 行），为单点一次性动作扩框架不划算。

**推荐实现（若只读盘点确认有行）**：

- **共享核心**：把脚本的分类/扫描/汇总/apply/rollback 抽到 `pilotstd/monitor/fetch_failure_timestamps.py`（单一口径）；`scripts/repair_fetch_failure_timestamps.py` 保留为薄 CLI，现有 8 例测试继续覆盖；核心与 API 同源，禁止在 API 里复制分类规则。
- **专用端点**（`docker/api/_maintenance_fetch_failure.py`，admin + 全局 CSRF）：
  - `POST /api/maintenance/fetch-failure-timestamps/dry-run`：请求 `{"v73_offset": "+08:00"}`（可省略；严格校验 `±HH:MM`，`extra="forbid"`）；只读返回 `plan_hash`、`plan_token`（TTL 600s）、`counts`（total / naive_utc / v73_mislabeled / explicit_utc / offset_needs_review / unparseable / empty / planned_updates）、`offset_histogram`、`items`（截断）、`needs_review`；不写库/备份/manifest/审计；落 task history。
  - `POST /api/maintenance/fetch-failure-timestamps/apply`：`confirm=true` + `plan_token`；从 token `counts` 取回 `v73_offset` 重算并比对 `plan_hash`；计划为空 → `already_clean`（不备份、不写）；否则 `mgr.db.backup()` 自动备份（失败即中止）→ 写 manifest（`<db>.repair-<stamp>.json`，含 plan_hash/v73_offset/rows old/new）→ 单事务 UPDATE（`WHERE id=? AND created_at IS ?`，rowcount 校验）+ 域审计同事务 → 返回 `applied_rows`、`before/after`、`backup_file`、`manifest_file` basename。
  - `POST /api/maintenance/fetch-failure-timestamps/rollback/dry-run|apply`：参数为 manifest basename（仅 DB 同目录、拒绝 `..`/分隔符）；逐行校验当前值，任一不符整体拒绝；apply 前再做一次整库安全备份；单事务恢复 + 域审计。
  - 复用 `_issue_token/_peek_token/_pop_token/_acquire_op_lock`（不注册 `MaintenanceOp`；独立 OP_ID / lock 与 repair/rollback 互斥）；`v73_offset` 与 mode 进入 token counts 与 plan_hash；锁冲突/失败写审计与任务历史（不要复用会硬编码 resource 的 `record_op_locked`）。
- **替代 D1（仅当必须进 ops 列表/维护卡片）**：仿 `capability_book_apply` 做 op 特例：op 自有 `dry_run_op(v73_offset)`/`apply_op`，`counts` 携带参数；通用 API DB 分支按 op_id 分流并扩展请求/响应字段；Web 卡片加偏移输入；回滚仍需专用路由。改动比 C 更大，不推荐。
- **先只读盘点**：生产 window 先查 `fetch_failures` 总数、时间形态、非 UTC 偏移直方图（只读）。若 0 行/无 offset 行 → 直接以“0 行、无修复对象”关闭 DEP-02，不写库；若仅 naive 行 → 仍需确认是否统一补 `+00:00`；若存在 offset 行 → 人确认 `v73_offset` 后再 apply。
- **为什么不直接用现有 CLI**：脚本无 `plan_token`/`audit_logs`、需宿主机/容器入口；与 AGENTS“生产数据修复 dry-run → plan_token → 备份 → 审计 → 单事务”有缺口。CLI 保留作为副本库演练/兜底。

**风险**：偏移必须显式且人工核对直方图；参数必须进 token + plan_hash；manifest 持久化并返回 basename；rollback 必须全量校验后写；专用路由不能漏自动备份/审计/任务历史；进程内锁/令牌仅单 uvicorn 进程；新端点随下一次部署生效。

### 4.5 P2-06 历史 PDF 回填：保持专用后台任务渠道

- 结构上不能做 op：长时（30 样本 1,575s，生产库数百至数千 PDF 更久）、需断点续跑/停止/进度、候选集变化、逐文件部分成功、不能单事务/600s TTL。
- 现有渠道：v0.284.0（当前生产）CLI `archive-pdf-backfill`；v0.285.0+ Web 管理员卡片（`/monitor/tasks?tab=maintenance` → `ArchivePdfBackfillCard`：只读监控、dry-run、二次确认 start、stop、默认续跑）。
- 执行前：**备份整库**（现有 Web 控制没有 apply 前自动备份/plan_token 绑定，runbook 必须要求手工备份并留存）；dry-run 核对候选/排除；空闲窗口运行；完成后核对失败页、完整性、复跑候选=0；留存 state/report。完整步骤/备份/回滚/已知缺口见 [archive-pdf-backfill-production-runbook.md](../ops/archive-pdf-backfill-production-runbook.md)。
- 后续可选改进（另立）：start 前自动整库备份、运行历史/完成失败审计、CLI 与 Web 多进程互斥；不在本次分析范围。

### 4.6 法规合规全量：长时采集，先决策再选通道

- 需数天至约 20 天（flk daily_cap 5000）、可中断续跑、按来源/配额/日切暂停；不是单次 DB 修复，**不能用 op**。
- 当前只有容器内 CLI；无 admin 写端点。若确认启用合规，需要长时窗口 + 容器 CLI 通道，或另建专用 admin job API（对齐 `archive-pdf-backfill` 的 status/start/stop/state/审计模式，并补备份/任务历史）；在此之前生产无 run 证据，不应写“已采集/已同步”。

## 五、建议顺序

1. **下一个可远程/可写窗口先只读盘点（全部只读）**：`fetch_failures` 行数/形态/偏移；GB/T 713.7 当前 `standards`/`file_index`/盘上状态；备份表清单/大小；archive PDF 覆盖率与候选；legal 表是否有数据。盘点结果决定哪些项是“真待办”。
2. **P2-06 生产历史 PDF 回填**（最大真实数据动作）：先备份 → dry-run → 空闲窗口运行 → 失败页/完整性/复跑核对；v0.286.0 部署前用 CLI，部署后用 Web 卡片；记录归档。
3. **DEP-02**：先只读盘点；0 行→关闭；>0→按 §4.4 实现专用 API 并随下一次部署执行（或在部署前窗口用脚本兜底，但需说明流程例外）。
4. **用户拍板项**：备份表清理（保留/删，删前整库备份）；GB/T 713.7（以哪份为准、归档入口或新库根导入 op、是否处理同族）；法规全量（启动/暂缓/不做）；ARCH-01-DATA（本地，修/忽略）。
5. **文档回写**：本 PR 先回写 `standard_validity` 已执行与 DEP-02 零行线索；`root_consistency`/`hash_trust` 等回执待合并/核对 `audit/ledger` 后再回写；`DEP-03..06` 登记到开放项台账。

## 六、需要你拍板

| # | 事项 | 选项/建议 |
|---|---|---|
| 1 | DEP-02 通道与执行 | 建议先只读盘点；>0 行时用专用 admin API（不回退到通用 op）；0 行则证据关闭。若你坚持走维护 op 列表，请确认接受 op 特例（D1）的额外改动 |
| 2 | P2-06 回填窗口 | 现在 v0.284.0 用 CLI，还是等 v0.286.0 部署后用 Web 卡片？无论哪种都需整库备份 + 空闲窗口 |
| 3 | 迁移备份表 | 保留还是删除？删除前需整库备份并接受失去迁移回滚依据；3 张 `_bak_*` 是否一并清理 |
| 4 | GB/T 713.7 | 以盘上 `f1d6…` 还是 `standards` 记录 `e342…` 为准？走归档入口还是新增库根导入 op？是否处理 713.1–713.6/713.8 |
| 5 | 法规合规全量 | 启动 / 暂缓 / 不做？若启动，是否接受约 20 天分日配额与长时通道 |
| 6 | ARCH-01-DATA | 本地跑测库一次性改名：修 / 忽略（非生产） |

## 七、关联证据

- 开放项台账：[2027-01-01-governance-open-items.md](2027-01-01-governance-open-items.md)
- 维护操作框架与安全包络：[maintenance.md](../architecture/modules/maintenance.md)
- 代码：`pilotstd/monitor/maintenance_ops.py`、`docker/api/maintenance.py`、`docker/api/archive_pdf_backfill.py`、`pilotstd/monitor/root_relocation_rollback.py`、`pilotstd/monitor/capability_book_apply.py`、`scripts/repair_fetch_failure_timestamps.py`
- DEP-02：[repair-fetch-failure-timestamps.md](../ops/repair-fetch-failure-timestamps.md)、[GOV-12 review](2027-01-02-governance-review-08.md)、`fetch_failures` 生产 0 行见 `docs/governance/ISSUE_LEDGER.md` P2-30 节
- P2-06：[2027-01-01-archive-pdf-backfill-web.md](2027-01-01-archive-pdf-backfill-web.md)、[08 边界](../onboarding/08-known-boundaries.md)（历史回填边界）、`docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`（2027-01-01 用户决定）
- 备份表：[2026-11-30-data-integrity-remediation.md](../ops/2026-11-30-data-integrity-remediation.md)、[batch12-superseded-by-rule-a-execution.md](../ops/batch12-superseded-by-rule-a-execution.md)、`docs/audits/evidence/2026-12-16-performance/reconcile-report-summary.json`
- GB/T 713.7：[2026-12-08-gb7137-index-rootcause.md](../ops/2026-12-08-gb7137-index-rootcause.md)、[2026-12-14-root-classification.md](../ops/2026-12-14-root-classification.md)、[manager.md](../architecture/modules/manager.md)「scan_and_index 补行」
- 脏行已执行：[2026-12-06-nas-recovery-verification.md](../ops/2026-12-06-nas-recovery-verification.md) §三
- 法规：[legal-compliance-plan-v6.4.md](2026-12-22-legal-compliance-plan-v6.4.md)、[08 边界](../onboarding/08-known-boundaries.md)「法规合规扩展」
- 历史回执（本地未合并分支 `audit/ledger` `f2252cc0`）：`git show f2252cc0 -- docs/governance/ISSUE_LEDGER.md`
