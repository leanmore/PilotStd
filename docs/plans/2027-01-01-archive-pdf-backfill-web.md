# 功能接入/改造设计说明：历史 PDF 回填 Web 控制/监控（GOV-06）

> 按 `docs/templates/feature-intake.md` 填写；对应治理开放项 GOV-06。
> 依据入口地图：运行状态/受控维护操作属于“运行与维护”，不新开页面/路由。

## 基本信息

| 项 | 内容 |
|---|---|
| 任务/问题 | GOV-06：历史 PDF 全文回填（`archive-pdf-backfill`）只有服务器 CLI，Web 无控制/监控入口；需要在不新开页面/路由的前提下提供 admin 的只读监控、dry-run、受控 start/stop |
| 日期/负责人 | 2027-01-01 / 本轮执行（GOV-06） |
| 涉及端 | [x] Web [ ] Win [ ] 通知 [ ] API/CLI（新增 Web 控制端点，复用 CLI 核心；不改 CLI 语义） [x] 文档 |
| 预计发版口径 | Web 运维能力新增（admin）；不改 `VERSION`、不改 DB/schema；合并后随主线下一版本生效，不单独发版；不执行真实生产回填 |

## 1. 目标与非目标

- 目标：
  - 管理员在 `/monitor/tasks?tab=maintenance` 查看历史 PDF 回填的覆盖率、状态文件/最近报告摘要与当前是否运行；
  - 管理员触发只读 dry-run（`ReadOnlyDatabase` + `run_backfill(dry_run=True)`）获取脱敏候选/已选计数，不写 DB、不写 state；
  - 管理员在二次确认后启动后台回填（`Database(db_path)` + `run_backfill(dry_run=False)`，默认续跑），可请求停止；单飞拒绝重复启动；后台线程不阻塞 HTTP；
  - 完成/失败/停止落盘状态/报告供监控；start/stop（及拒绝/失败尝试）写明确审计；复用现有 admin + CSRF + 审计体系；
  - 前端卡片与 `MaintenanceOpsCard`、`CacheMaintenance` 并列；三语完整、样式走 token、组件卸载清理定时器；无新路由/标签/页面。
- 可观察结果：
  - 状态卡片展示 `total/indexed/unindexed` PDF、pages/chars、jobs 计数，以及 state/report 摘要；
  - dry-run 返回候选/已选/排除计数与覆盖率，DB 行数/文件/状态文件不变；
  - 运行中按钮状态、轮询与停止可用；重复 start 返回 409 `already_running`；
  - 完成后报告/状态文件落盘；失败有状态/错误码；停止在文件边界生效并可续跑。
- 明确不做：
  - 不新增路由/侧栏入口/独立页面；不新增 Win 界面（GOV-05 另项）；
  - 不改变 CLI `archive-pdf-backfill` 参数、退出码、默认 state 命名、报告契约与核心 `run_backfill` 语义；
  - 不改后端表结构/迁移/配置键/权限中间件/CSRF；不绕过 admin；不新增维护 op 框架合同；
  - 不接受客户端传入任意 DB/库根/脚本/state/report 路径；不返回 PDF 正文/片段/凭据/服务器路径；
  - 不在本轮执行真实生产回填/部署/重启生产；不碰通知/日期/其它开放项；
  - 不承诺多 worker/多副本或 CLI 与 Web 并发互斥（当前部署为单 uvicorn 进程，见 §6.5/§8）。

## 2. 现有能力与入口盘点

| 能力 | Web 现有入口 | Win 现有入口 | 后端 API/CLI | 备注 |
|---|---|---|---|---|
| 历史 PDF 回填执行 | **无**（GOV-06 开放项） | 无 Win 页面；打包 CLI 可跑同命令 | CLI `archive-pdf-backfill`（`pilotstd/cli/commands/archive_pdf.py`）→ `pilotstd/archive_pdf/b_backfill.py::run_backfill` | dry-run/state/stop_event/limit/batch_size/min_interval 已有；不改 CLI |
| 覆盖率/作业状态 | `/aggregate` 本地结果区只读覆盖率；`/api/query/aggregate` 的 `stats.local_pdf_coverage` | Win 本地面板有同类覆盖摘要 | `pilotstd/archive_pdf/b_coverage.py::local_pdf_coverage` | 仅聚合查询响应中出现，不能读 state/report/当前运行 |
| 维护操作 | `/monitor/tasks?tab=maintenance`（`MaintenanceOpsCard`） | 无对应 | `/api/maintenance/ops` | 现成维护主入口；新增回填卡片并列，不复制维护操作框架 |
| 缓存维护 | 同上（`CacheMaintenance`） | 无对应 | `/api/cache/stats`、`/api/cache/cleanup` | 同属维护标签，保持独立卡片 |
| 本地 PDF 打开 | `GET /api/query/local-pdf/{lineage_id}` | Win 本地查看器 | `docker/api/archive_pdf.py` | 只读；不用于回填控制 |

- 相关现有安全/审计模式：`@require_role("admin")`（`docker/auth.py`）、`AuthMiddleware` 全局 CSRF（写方法）、`write_audit`（`pilotstd/core/audit.py`）、`client_ip`/`audit_actor_id`（`maintenance.py`/`cache.py` 同款）。
- 入口地图：`docs/reference/ui-surface-map.md` 第 44 行（历史 PDF 全量回填）与“生产回填的当前结论”需更新为维护标签内的 Web 卡片。

## 3. 入口决策

- [x] **升级**现有入口/组件，使其承载新能力；不新开页面/路由。
- 唯一主入口：`/monitor/tasks?tab=maintenance` 内的 `ArchivePdfBackfillCard`（与 `MaintenanceOpsCard`、`CacheMaintenance` 并列）。
- 旧入口：CLI `archive-pdf-backfill` 保留，语义不变；Web 默认复用同一 state 文件（`<db>.backfill-state.json`）以支持跨端续跑；不删除/不隐藏 CLI。
- 设置页不参与；不新增侧栏/标签；Win 仍无对应界面（GOV-05 另项，如实登记）。
- 不把回填包装成 `MaintenanceOp`（维护 op 框架是 dry-run→plan_token→同步 apply；回填是长时后台任务、需要 start/stop/进度监控与断点续跑），但复用同一维护页、同一 admin/CSRF/审计/三语模式。

## 4. 影响面

| 面 | 是否影响 | 具体文件/路由/页面/接口 | 处理 |
|---|---|---|---|
| Web 页面/组件 | 是 | 新增 `web/src/components/ArchivePdfBackfillCard.vue`；`web/src/views/MonitorTasksView.vue` 维护标签并列渲染；新增 `web/src/api/archivePdfBackfill.ts` | 复用 `AppCard`/`AppButton`/`Tag` 与 token；不新增路由 |
| Win 页面/对话框 | 否 | 无 | 不触碰（GOV-05） |
| 通知/消息 | 否 | 无 | 回填不发送通知，不新增通知事件 |
| API/CLI | 是（仅新增 Web 控制端点） | 新增 `docker/api/archive_pdf_backfill.py`：`GET /api/maintenance/archive-pdf-backfill/status`、`POST .../dry-run`、`POST .../start`、`POST .../stop`；`docker/api/maintenance.py` include；CLI 零改动 | 全部 admin；POST 走全局 CSRF；start/stop 写审计 |
| 数据/Schema/迁移 | 否（仅既有回填写入） | 无 schema/迁移/配置键；start 经既有 `index_pdf` 写 `archive_pdf_*` 五表（与 CLI 相同）；新增服务器侧运行文件：`<db>.backfill-report.json`、`<db>.backfill-web-status.json`；state 仍为 `<db>.backfill-state.json` | state 默认同名兼容 CLI；报告/状态文件仅服务器读写 |
| 权限/审计/任务历史 | 是（新增控制端点审计） | `ARCHIVE_PDF_BACKFILL_START` / `ARCHIVE_PDF_BACKFILL_START_REJECTED` / `ARCHIVE_PDF_BACKFILL_STOP` / `ARCHIVE_PDF_BACKFILL_STOP_FAILED`；不新接任务历史/通知 | admin + CSRF 沿用全局；审计 detail 不含路径/正文/密钥 |
| 文档/入口地图 | 是 | `docs/reference/ui-surface-map.md`、`docs/architecture.md`、`docs/architecture/modules/monitor.md`、`docs/architecture/modules/maintenance.md`、`docs/onboarding/08-known-boundaries.md`、本文件、路由计数文档（`03/19/20`） | 同步入口/契约/边界/计数；**不改** `docs/plans/2027-01-01-governance-open-items.md`（root 统一回写） |

## 5. 文案与 i18n

- 新增 key 族：`monitor_tasks.backfill.*`（zh-CN / zh-TW / en 三语同提交）：
  - 标题/说明、按钮（`dry_run`/`start`/`stop`/`refresh`）、二次确认提示与确认/取消、运行状态（idle/running/completed/failed/stopped/interrupted/stopping）；
  - 覆盖率摘要/作业计数、state 摘要、report 摘要、dry-run 结果、时间字段标签、错误码（`already_running`/`confirmation_required`/`db_not_found`/`library_root_missing`/`config_invalid`/`dry_run_failed`/`start_failed`/`stop_failed`/`status_failed`/`backfill_failed`/generic）与操作成功提示。
- 复用现有 `common.cancel`、`monitor_tasks.refresh`、`monitor_tasks.loading`；不改变既有 `settings.cache.*`/`maintenance.*` 文案含义。
- 时间显示走当前 `vue-i18n locale`（`new Date(iso).toLocaleString(locale.value)`），不写死 `zh-CN`；后端只返回机器码/ISO 时间/计数，不返回用户可见中文；错误文案由前端 key 映射。
- 是否需要先写文案 key：是；先写三语 locale，再写组件。

## 6. 数据、API 与可观测性

### 6.1 API 契约（全部 admin + 全局 CSRF；写方法 POST）

| 方法/路径 | 请求 | 响应摘要 | 审计/副作用 |
|---|---|---|---|
| `GET /api/maintenance/archive-pdf-backfill/status` | 无参数（不接受路径） | `running` + `run{status,running,run_id,started_at,finished_at,updated_at,stop_requested,error_code}` + `coverage{total_active_pdfs,indexed_active_pdfs,unindexed_active_pdfs,indexed_pages,indexed_chars,jobs}`（DB 异常为 `null`）+ `state{found,run_id,started_at,updated_at,overall}` + `report{found,generated_at,dry_run,run_id,selection,run,overall,db_counts}` | 只读；不写审计；不返回路径/items/正文 |
| `POST /api/maintenance/archive-pdf-backfill/dry-run` | 无 body（客户端路径字段不接受） | `dry_run=true` + `generated_at` + `selection{file_index_rows,active_pdf_rows,candidates,selected,resumed,excluded}` + `coverage`（可 null） | 只读：`ReadOnlyDatabase` + `run_backfill(dry_run=True)`；不写 DB/state/status/report；不写审计 |
| `POST /api/maintenance/archive-pdf-backfill/start` | `{"confirm": true}`（`extra=forbid`，不接受 DB/库根/脚本路径） | `{"started": true, "reason": ""}`；缺少 confirm→422 `confirmation_required`；已在跑→409 `already_running`；前置失败→409 `db_not_found`/`library_root_missing`/`config_invalid`；启动异常→500 `start_failed` | 后台线程；写 status/state/report；审计 `ARCHIVE_PDF_BACKFILL_START`（成功）/`ARCHIVE_PDF_BACKFILL_START_REJECTED`（拒绝/失败） |
| `POST /api/maintenance/archive-pdf-backfill/stop` | 无 body | `{"stop_requested": bool, "running": bool}`；未运行也返回 200（`false`），不做错误分支 | 只设置 stop_event（不阻塞 HTTP）；审计 `ARCHIVE_PDF_BACKFILL_STOP`；异常→500 `stop_failed` + `ARCHIVE_PDF_BACKFILL_STOP_FAILED` |

- 所有错误体沿用现有维护模式：`{"detail":{"code","message_key":"monitor_tasks.backfill.error.<code>","detail"}}`；`detail` 只含机器码/安全说明，不含路径。
- **来源不可由客户端指定**：`db_path` 从 `mgr.db.path` 取；B 配置从 `mgr.cfg` 经 `config_from_settings` 取；库根按 CLI 同口径（`STANDARD_ROOT` → `storage.root_dir` → 默认）解析；state/report/status 路径由 `db_path` 派生。API 不提供任何路径参数/字段。
- **响应脱敏**：status/dry-run 不返回 `db_path`、`library_root`、`state_file`、items、文件路径/文件名、PDF 正文/片段、错误堆栈；state/report 原始文件只由后端读取并抽取白名单字段；`error_code` 为固定机器码，完整异常只写服务器日志。

### 6.2 后台执行与单飞

- 新核心模块 `pilotstd/archive_pdf/b_web_backfill.py`：`BackfillController` 负责单飞（进程内互斥）、后台线程、stop_event、状态/报告落盘与状态摘要；API 模块只做鉴权/CSRF/审计/模型映射。
- 启动：校验 DB 存在、库根为目录、配置可组装后，单飞获取失败→`already_running`；写初始 running 状态；`threading.Thread(daemon=True)` 执行，HTTP 立即返回。后台线程使用独立 `Database(db_path)`，调用既有 `run_backfill(..., dry_run=False, fresh=False, stop_event=event, state_path=<db>.backfill-state.json, ...)`；默认批次/限速沿用 `b_backfill.DEFAULT_*`；不传客户端参数。
- 停止：`stop()` 只置事件，worker 在文件边界（及可中断限速等待）退出，返回报告 `run.interrupted=true`；最终 status=`stopped`（否则 `completed`）；state 已逐项原子落盘，可续跑。
- 失败：worker 捕获异常，`logger.exception` 记录完整栈，状态文件写 `failed` + `error_code="backfill_failed"`，不返回异常文本给前端；保留上一次成功报告，不把失败伪装成完成。
- 状态文件：`<db_path>.backfill-web-status.json`，原子写（同目录临时文件 + `os.replace`），字段仅 `schema_version/kind/status/run_id/started_at/finished_at/updated_at/error_code/stop_requested`。进程重启后若文件仍为 `running`，status 端点按 `interrupted` 展示（不误报运行中），state 文件保留可续跑。
- 报告文件：`<db>.backfill-report.json`，原子写 Web 运行返回的脱敏报告（与 CLI `--report` 同结构）；仅用于后端抽取摘要，不作为 API 原样返回。
- **单飞范围与部署假设**：当前 `docker/entrypoint.sh` 以 `uvicorn docker.app:app --host 0.0.0.0 --port 9028` 启动（无 `--workers`），现有部署为单进程；本单飞锁是进程内 `threading` 互斥，只保证单个 Web 进程内不会双跑。多 worker/多副本部署或 CLI 与 Web 同时运行时**不提供跨进程互斥**；如未来扩多 worker，必须改用 DB/文件级锁（如迁移锁/lease 模式）后再启用本能力。运维规则：不要在 Web 回填运行期间另起 CLI 回填同一 DB（两者共享 state 文件）；进程退出/被 kill 时 daemon worker 停止，但断点在 state 文件，可安全续跑。此边界写入 `docs/architecture/modules/monitor.md`、`docs/onboarding/08-known-boundaries.md` 与本文件。
- dry-run：只打开 `ReadOnlyDatabase(db_path)`，调用 `run_backfill(..., dry_run=True, state_path=None)`；不写 state/report/status，不创建作业/文本索引；关闭连接后返回白名单摘要 + coverage。不写审计（与既有维护 dry-run 同口径）。

### 6.3 状态摘要字段

- `coverage`：沿用 `local_pdf_coverage()` 的 `total_active_pdfs/indexed_active_pdfs/unindexed_active_pdfs/indexed_pages/indexed_chars/jobs`（jobs 固定 6 状态键）。
- `state.overall`：`known_candidates/attempted/indexed_candidates/completed/partial/skipped/failed/in_progress/candidate_coverage{count,known,label,ratio}/indexed_coverage{...}/pages_total/pages_indexed/pages_ocr/pages_exempt/pages_failed/text_rows/index_chars/failed_pages_count/first_started_at/last_finished_at`；与 `b_backfill._overall` 同口径但**不返回 failed_pages 明细/items**。
- `report`：仅 `generated_at/dry_run/run_id/selection/run/overall/db_counts`，其中 selection 去 IDs、overall 去 failed_pages 明细、db_counts 仅计数。
- 时间字段为 ISO 字符串；前端按当前 locale 显示。

### 6.4 回滚

- 代码回滚：删除新 API 路由/卡片/核心模块即可；CLI 与既有聚合页不受影响。Web 运行产生的 state 是 CLI 同款断点；report/status 文件为新增运行文件，可在确认无运行后人工清理（无自动清理；不写库，不影响业务表）。已完成的回填索引写入与 CLI 完全同源（既有 `index_pdf` 五表），回滚代码不回滚已索引内容；如需撤销按既有 archive_pdf 数据边界处理（本批不自动删除）。
- 单飞：进程重启/停止后内存状态清空；状态文件残留 `running` 被 status 视为 `interrupted`；不自动重启回填。

### 6.5 非功能、安全与无障碍

- 后台线程不占请求线程；状态轮询 5s（仅组件可见时）；组件卸载清定时器；状态摘要读取为小 JSON + 一次覆盖 SQL；state/report 读取失败降级为空摘要，不影响其他维护卡片。
- 权限：四端点全部 `@require_role("admin")`；POST 走全局 `AuthMiddleware` CSRF；不新增白名单/旁路；不信任客户端路径；审计 detail 仅 `from_ip`、动作结果/安全 reason，不含路径/正文/密钥。
- 前端：`AppCard`/`AppButton`/`Tag`；按钮 loading/disabled；二次确认明确长时/可停止/续跑；错误 toast + 状态区错误提示；状态用文字+颜色双编码；i18n 全覆盖；样式 token；不新增视觉字面量。
- 单进程假设与不写生产：本批只本地临时 DB/测试验证；不部署、不对生产执行回填（GOV-06 的生产执行仍按窗口/人工通道另行处理）。

## 7. 验收与验证

- 后端（临时 DB + TestClient/假服务；不写生产）：
  - 权限：四端点无 token→401、user→403、admin 无 CSRF 的 POST→403、admin+CSRF→200；GET 不需 CSRF。
  - dry-run：只读；DB 行数/状态文件/报告/状态文件不变；返回候选/已选/排除计数；不泄露路径/items/正文。
  - 单飞：并发/连续 start 第二次 409 `already_running`；stop 在文件边界生效；完成后 status=`completed`、报告/状态落盘；失败 status=`failed` + 安全 `error_code`；重启残留 running → `interrupted`。
  - 来源：客户端传入 `db_path`/`library_root` 等字段被拒/忽略；实际使用 server 侧 `mgr.db.path`/配置。
  - 审计：start/stop 及拒绝/失败路径写对应审计且 detail 无敏感路径；dry-run/status 不写审计。
- 前端：组件/页面集成测试覆盖加载状态、覆盖率/state/report 展示、dry-run、二次确认取消/确认、start/stop/refresh、轮询与卸载清理、错误 toast、三语切换；`MonitorTasksView` 维护标签并列挂载真实卡片。
- 门禁：目标 pytest、相关 archive_pdf/CLI 回归；后端 ruff/mypy；`vue-tsc`/eslint/`vitest`/`build`；`check_all.sh --fast --guards --ci`；新增路由后 `check_docs_drift --fix` 同步计数。
- 真实路径（需 root/验证环境，未在本批执行）：admin 登录 `/monitor/tasks?tab=maintenance`，查看覆盖率/状态；检查候选；确认开始；观察轮询/停止/续跑；刷新/深链；真实生产回填不在本批（不写生产）。

## 8. 事前门禁预检与发版

- 预计触发：G-010（新增 Python/API/Vue 文件行数）、G-012/G-040/G-047（注释/i18n/硬编码）、G-043（新 POST 路由审计接线；未登记敏感清单时不阻断，但本实现仍写 `write_audit`）、G-051（新写端点显式 admin + 前端调用匹配）、G-052/docs-drift（新增 4 条 `/api` 路径与计数声明）、G-055（新 Vue token）、G-064（Python/TS why 注释）、G-027（`defineOptions`）、G-031（若改 `scripts/`；预计不改脚本）、后端 ruff/mypy、前端四件套、完整 `check_all.sh --fast --guards --ci`。
- 新路由为 4 条：唯一 API 路径/route×method/router 模块计数由 `check_docs_drift --fix` 实测回填（预计 52→53 router、174→178 唯一路径、192→196 route×method）；以脚本输出为准。
- 不改 `VERSION`；`feat(archive-pdf)`/`refactor` 提交按仓库流程，不单独发版；无生产部署/回填窗口。

## 9. 收口

- **实现与设计说明的差异**：
  - 为守 G-010（新文件 ≤400 有效行），后端把白名单摘要/运行文件读取拆到
    `pilotstd/archive_pdf/b_web_summary.py`，前端把状态/轮询/确认/动作拆到
    `web/src/composables/useArchivePdfBackfill.ts`；`b_web_backfill.py`、`b_web_summary.py`、
    `docker/api/archive_pdf_backfill.py`、`ArchivePdfBackfillCard.vue`、`useArchivePdfBackfill.ts`
    均 ≤400 有效行。
  - 端点/契约与 §6.1 一致；实现细节：`state.failed_pages_count` 在报告只有 `failed_pages` 明细时按
    明细数兜底（不误算成 0）；`paths_for` 用 `abspath+normpath` 与 `Database.path`/CLI 默认对齐；
    顶层 `status.run` 是运行信息（status/running/run_id/…），报告计数在 `report.run`。
  - 前端未复用页面级 `monitor_tasks.refresh`/`monitor_tasks.loading`，新增
    `monitor_tasks.backfill.refresh`/`loading`（避免与页面级刷新/加载语义混用）；取消按钮复用
    `common.cancel`。PrimeVue `Tag` 为 `inheritAttrs:false`，运行状态外包一层带 `data-test` 的
    `span` 便于测试定位。
  - 真实 start 集成测试在本地替换 `b_channel.extract_document` 规避未安装的原生 `pypdfium2`
    （guard、事务落库、state/report 全走真实实现）；CI 后端作业安装 `docker/requirements-docker.txt`。
  - `_read_json` 对缺失/损坏文件按“未找到”降级并写 info（不刷 warning），满足 G-050 不新增静默吞错。
- **验证结果**（2027-01-01 本地）：
  - 后端新增：`python -m pytest tests/unit/archive_pdf/test_archive_pdf_b_web_backfill.py tests/test_api_archive_pdf_backfill.py -q`
    → **32 passed**（9 控制器 + 23 API/集成）。
  - 后端回归：`tests/test_api_maintenance_ops.py`、`tests/test_cache_auth.py` 通过；`tests/cli/test_archive_pdf_backfill_cli.py`、
    `tests/unit/archive_pdf/test_archive_pdf_b_backfill.py`、`test_archive_pdf_b_coverage.py`、
    `test_archive_pdf_b_channel.py` 本地失败均因未安装原生 `pypdfium2`（实测 `failure=pdfium_dependency_missing`），
    不是本改动引起；本地无法复验这些真实 B 索引用例。
  - 前端：目标 vitest（API 6 + 卡片 16 + MonitorTasksView 15）**37 passed**；全量 `npx vitest run`
    **191 files / 1648 tests passed**；`npx vue-tsc -p tsconfig.app.json --noEmit` 0 error；
    `npx vue-tsc -b` + `npx vite build`（`CI=1`、`VITE_SUPERUSER_USERNAME=superadmin`）成功；
    `npx eslint src` **0 errors**（398 warnings 为既有，无新增 error）。
  - 门禁：G-010 PASS；G-064 全仓 0 违规；G-055 PASS；G-040 0 违规；G-047 PASS；G-027 PASS；
    G-051（routes=196/calls=127/write_without_admin=0/unmatched=0）；G-043 PASS；G-050 PASS；
    G-012 comments PASS；docs drift PASS（178 唯一路径、53 router、196 route×method）；
    `bash scripts/check_all.sh --fast --guards --ci` **exit 0**（日志 `D:\PilotStd-tmp\gov06-check-all-2.log`）。
  - 未验证：真实生产回填、真实后端浏览器路径、多 worker/CLI 并发、Web 启动后的长时间运行与真正
    中断恢复未验证（不写生产）。
- **承载物更新**：
  - 新增：`pilotstd/archive_pdf/b_web_backfill.py`、`pilotstd/archive_pdf/b_web_summary.py`、
    `docker/api/archive_pdf_backfill.py`、`web/src/api/archivePdfBackfill.ts`、
    `web/src/composables/useArchivePdfBackfill.ts`、`web/src/components/ArchivePdfBackfillCard.vue`、
    `web/src/api/archivePdfBackfill.test.ts`、`web/src/components/ArchivePdfBackfillCard.test.ts`、
    `tests/unit/archive_pdf/test_archive_pdf_b_web_backfill.py`、`tests/test_api_archive_pdf_backfill.py`、本文件。
  - 修改：`docker/api/maintenance.py`、`web/src/views/MonitorTasksView.vue` 与测试、三语 locale。
  - 文档：`docs/architecture.md`（GOV-06 节）、`docs/architecture/modules/monitor.md`、
    `docs/architecture/modules/maintenance.md`、`docs/reference/ui-surface-map.md`、
    `docs/onboarding/08-known-boundaries.md`；计数 `docs/onboarding/{03-architecture,19-web-win-inventory,20-api-route-inventory}.md`
    （drift --fix；19 的 API 模块 17→21）。
  - 未改 `docs/plans/2027-01-01-governance-open-items.md`（root 统一回写）、`VERSION`、`scripts/`、生产配置/容器。
- **尚未完成/边界**：真实生产回填/部署、真实后端浏览器路径、多 worker/CLI 并发互斥均未验证；见 §6.2/§7。
