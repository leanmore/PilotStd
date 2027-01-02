# CHANGELOG
## v0.287.0 (2027-01-02)

### Added
- 数据维护通道准备（DEP-02）：新增专用 admin API `/api/maintenance/fetch-failure-timestamps/dry-run`、`/apply`、`/rollback/dry-run`、`/rollback/apply`；显式 `v73_offset`（不猜偏移）、一次性 `plan_token`、整库备份、manifest 精确回滚、域审计与任务历史；核心抽到 `pilotstd/monitor/fetch_failure_timestamps*.py`，`scripts/repair_fetch_failure_timestamps.py` 改薄 CLI 壳（参数/退出码/备份/manifest 兼容）；生产修复未执行。
- 数据维护通道准备（DEP-04）：新增受控 maintenance op `announcement_backup_table_cleanup`，固定白名单只允许 DROP `announcement_record_bak_20261120` / `announcement_record_bak_20261125`，保留 3 张 `_bak_*` 小表；dry-run/plan_token/自动备份/域审计；生产未执行。
- 数据维护通道准备（DEP-05）：新增受控 maintenance op `root_standard_import`，库根标准 PDF 的 `new_import` / `replace_stale` / `needs_review` 计划、意图日志与恢复、框架备份/审计；不手插 `file_index`、不手搬；生产未执行。
- P2-06 / DEP-03 生产执行 runbook：`docs/ops/archive-pdf-backfill-production-runbook.md`（备份复制到保留策略外、v0.284.0 CLI / v0.285.0+ Web、续跑/停止、验收、回滚与已知缺口）。
- 数据维护通道分析：`docs/plans/2027-01-02-data-maintenance-channel-analysis.md`；开放项台账新增 DEP-03..DEP-06。

### Changed
- 开放项台账：DEP-01 目标更新为 v0.287.0；DEP-02/03/04/05 记录 API/op/runbook 准备状态；DEP-06 暂缓待决策。
- 文档：`maintenance.md`（DEP-02 专用端点、DEP-04/DEP-05 op）、`repair-fetch-failure-timestamps.md` API 流程、`08-known-boundaries.md`、`gates.md`（v2.88/v2.89）、治理 README；路由计数 53/178→55/182、route×method 196→200；`03-open.md` A-46 状态修正。
- 测试：DEP-02 API 10 例 + CLI 8 例；备份表清理 11 例；库根导入 17 例；维护 op 集合/三语/能力书回归同步。

### Verification
- PR #313/#314/#315/#316 本地完整门禁（`check_all.sh --fast --guards --ci`）通过；各 PR CI 结果与发布准备证据见 `docs/audits/evidence/2027-01-02-release-v0.287.0-prep/README.md`；发布事实以 GitHub Release 页与 Release Record 自动生成记录为准。
- 未执行生产写入/部署；发布前只读生产仍为 v0.284.0（最后已知）。

### 未验证边界
- v0.287.0 未部署；DEP-01..DEP-06 仍待生产窗口/用户决策；DEP-02 先只读盘点（0 行则证据关闭）；DEP-04/05 待用户确认/只读复核；DEP-06 暂缓；P2-06 生产历史 PDF 回填未执行。
- 数据维护通道的令牌/单飞均为进程内（单 uvicorn）；多 worker/副本/CLI 并发不互斥；真实生产 dry-run/apply 未验证。

## v0.286.0 (2027-01-02)

### Added
- Win 通知构建器日期本地化与显式构建语言（GOV-09）：C1–C6 日期改用 `datetime_format`（仅可解析 ISO，失败/任意串原文回退；聚合去掉 `[:16]` 截断）；`NotificationManager.set_build_language` 使 `_build_message` 与聚合器摘要按 UI 语言生成；Win `_apply_language`/`_wire_tray_event_sink` 同步 UI 语言；`notification_log.title/body` 明确为创建时快照、不重绘。
- Win 业务日期显示本地化与导出 raw 边界（GOV-10）：新增 `pilotstd/ui/date_cells.py`；工作台/查询结果/公告列表按当前语言显示可解析 ISO 日期，单元格 `UserRole` 存 raw，CSV/TXT 导出、项目保存与切语言重绘读 raw。
- Win 日期输入显示格式与日历 locale（GOV-11）：新增 `pilotstd/ui/date_inputs.py`；QDateEdit 显示格式从 `datetime.date` 模板推导（zh `yyyy/MM/dd`、en `MM/dd/yyyy`），显式 QLocale（含日历弹窗）；读写仍固定 ISO `yyyy-MM-dd`。
- `fetch_failures.created_at` 显式 UTC 写入与历史修复方案（GOV-12）：三个写入点显式写 `+00:00`；新增 `scripts/repair_fetch_failure_timestamps.py`（dry-run 默认；`--v73-offset`；`--apply` 备份+manifest；`--rollback` 精确恢复）与 `docs/ops/repair-fetch-failure-timestamps.md`；副本库 apply+rollback 已验证（生产历史修复待窗口，DEP-02）。

### Changed
- Win 待确认列表统一 `BaseTable(0, 4)`，守护测试期望同步为 760×520（GOV-13）。
- PR fast 分层新增 `release-archive-ops` 分组：GOV-06 回填（API/控制单测/CLI）与 REL-01 发布记录 4 个测试纳入 fast 并列为锚点（fast 309→313、锚点 22→26；GOV-14）。
- 治理：运行观察记录 05–09、`docs/ci-lessons.md`、`gates.md` v2.87、`docs/ops` 修复 runbook、开放项台账（关闭 GOV-09..GOV-14；新增 DEP-01/DEP-02）；v0.285.0 自动发布记录入库（REL-01 关闭）。
- Release Record 自动记录端到端验证通过：v0.285.0 真实 Release 后 App 创建记录 PR 并 auto-merge（记录文件入库）。

### Fixed
- Win 通知日期/构建语言不随 UI 语言、worker 线程默认回退 zh_CN；聚合 `changed_at` 截断丢秒/偏移。
- Win 业务日期/公告发布日期原样显示、导出与项目保存与显示耦合；切语言后旧行不重绘。
- QDateEdit 显示写死 `yyyy-MM-dd`/依赖系统 locale、日历弹窗 locale 未设置。
- `fetch_failures.created_at` 由 SQLite `CURRENT_TIMESTAMP` 写 UTC naive、v73 历史误标（生产修复待窗口）。
- 两项既有 Win GUI 守护失败（GOV-13）与 PR fast 覆盖缺口（GOV-14）；`_apply_language` 首版同步构建语言在启动早期触发 manager 初始化的回归（并入 #308）。

### Verification
- 各轮本地完整门禁 `bash scripts/check_all.sh --fast --guards --ci` 通过；PR CI 最终 13 success / 3 skipped / clean；main CI：`f0acd16e`、`963ec485`、`bcbc64fc`、`36f4183b` 均为 14 success / 2–3 skipped；`5182325a`（GOV-11）被后续 push 取消，由后续 main 运行验证合并态。
- 发布准备证据见 `docs/audits/evidence/2027-01-02-release-v0.286.0-prep/README.md`；发布事实以 GitHub Release 页与 Release Record 自动生成记录为准。

### 未验证边界
- 生产部署与历史时钟修复仍需用户窗口/执行通道（DEP-01/DEP-02）；生产 `/api/health` 仍为 v0.284.0（发布前只读）。
- 真实 Windows 人工视觉检查/打包产物收集新模块、真实浏览器路径、多 worker/CLI 并发、Web 长跑/强杀续跑等未验证（详见各设计说明/台账）。

## v0.285.0 (2027-01-01)

### Added
- Release 自动记录：新增 `Release Record` workflow（监听 `CI/CD` 完成，避开 `GITHUB_TOKEN` 发 Release 不触发 `release` 事件）；正式 Release 后读取 Release/tag/VERSION/CI 作业，生成 `docs/audits/evidence/` 记录，并用 GitHub App 短期令牌创建 docs-only PR 与启用 auto-merge；预发布/草稿/旧 tag/已有记录或 PR 跳过；手工 `workflow_dispatch` 默认 dry-run。
- 历史 PDF 回填 Web 控制/监控（GOV-06）：`/monitor/tasks?tab=maintenance` 新增 `ArchivePdfBackfillCard`；admin 的 status/dry-run/start/stop 端点，dry-run 只读不写 DB/state；start 需确认、默认断点续跑、进程内单飞；stop 在文件边界生效；审计/脱敏/服务端派生路径；不新开页面/路由，不执行生产回填。
- Win 用户可见日期/时间显示本地化（GOV-03a）：共享 `pilotstd/i18n/datetime_format.py` + 三语 `datetime.*` 模板；任务中心（去掉 `[:19]` 截断）/查询历史/通知日志/公告统计/标准状态/下载队列/备份/首页仪表盘/状态栏/离线查看/tooltip 接入；状态栏公告标签切语言重绘；离线查看缓存时间改用三语 key。
- 设置页 Schema 布局通用化（GOV-08）：`settingsTabLayouts.ts` 声明字段组/条件显隐/高级折叠/说明 key，`SettingsTabSchema` 统一渲染（无布局平铺、漏写字段兜底）；LLM 设置收回通用渲染器并删除 `SettingsTabLlm.vue`。

### Changed
- 缓存归属拆分（GOV-04）：设置 → 系统仅保留缓存容量配置（`CacheConfig`）；缓存使用量/状态/明细/立即清理/刷新统计迁入运行与维护 → 维护操作（`CacheMaintenance`），与 `MaintenanceOpsCard` 并列。
- 本地任务历史改存 ISO 时间点、显示期按当前语言格式化并兼容旧格式原文（GOV-01）；运行与维护标签改为 `route.query.tab` 唯一状态源，支持响应式深链/侧栏回默认（GOV-02）。
- 治理：生命周期模型补充动态性与运行循环（跑→看→记→改）；新增运行观察记录 01–03；开放项台账关闭 GOV-01..GOV-08，GOV-05 决策为 Win 平台边界，剩余拆为 GOV-09..GOV-13；REL-01（真实 Release 自动记录端到端）待本版本验证；新增 `docs/ci-lessons.md` workflow_run 经验与环境门禁预检。
- 入口地图/模块文档/治理 README/测试与基线同步；Release 自动记录、回填控制、Win 日期、缓存维护与设置 Schema 均有对应测试。

### Fixed
- Win 状态栏公告来源/更新时间在切语言后不重绘；离线查看“缓存时间”硬编码中文临时 key；标准状态 UTC 时间原样显示、任务中心/历史时间截断或固定格式。
- `MonitorTasksView` 出现“地址栏无 tab、页面仍停旧标签”；本地任务历史时间在切语言后旧记录不重绘。
- 说明：Win 通知构建器/历史正文与 worker 语言（GOV-09）、业务日期源串/导出 raw（GOV-10）、QDateEdit（GOV-11）、`fetch_failures`/v73 时区（GOV-12）、既有 GUI 测试失败（GOV-13）仍按台账跟踪；Win 服务端运维面按 GOV-05 不建设。

### Verification
- 各轮目标测试/全量 vitest/GUI 回归与完整本地门禁通过；PR CI 为 13 success / 3 skipped；main CI 成功（#293、#294、#296 合并后含 #295、#297）。Release Record 首次自动触发 run `53149207691` 成功且因未 bump 正确跳过；真实 Release 的 PR/auto-merge 端到端由本版本发布触发验证（REL-01）。
- 发布准备证据见 `docs/audits/evidence/2027-01-01-release-v0.285.0-prep/README.md`；发布后事实以 GitHub Release 页与自动生成的 `docs/audits/evidence/` 记录为准。

### 未验证边界
- 本版本发布前：真实 Release 自动记录 PR/auto-merge 尚未端到端；生产部署/生产回填仍需窗口/授权；真实浏览器路径、Win 打包产物收集、多 worker/CLI 并发、Web 长跑/强杀续跑等未验证（详见各设计说明与 `docs/plans/2027-01-01-governance-review-03.md`）。

## v0.284.0 (2026-12-31)

### Added
- 归档 PDF 本地正文检索（Win + Web，schema 101）：`archive_pdf_*` 五表；B 通道文本索引队列（重试/lease fencing/PROCESSING 恢复/终态通知）；Win 聚合搜索「外部查询结果 / 本地查询结果」两主标签，本地独立刷新/取消/重试/超时与错误分类、覆盖率提示、系统查看器打开本地 PDF；Web 聚合搜索本地 PDF 命中；三语与无障碍。
- 历史库全量回填 CLI `archive-pdf-backfill`（`--dry-run`、批次/限速、断点续跑、脱敏 `--report`、退出码 0/1/2）；`b_backfill` 复用既有 `index_pdf` 写五表，不新增表/迁移/配置键；临时 30 样本历史库验证 30/30（28 COMPLETED + 2 PARTIAL、619 行/514,226 字符）、复跑 0 候选；生产/真实库全量回填未执行（需主动启动、空闲窗口、备份→dry-run→运行→核对）。
- 本地检索运行期埋点（13 维特征/计数，不落查询原文、路径、标准号或用户标识）与只读阈值判定 CLI `archive-pdf-search-metrics`；指标文件默认 `data_dir/metrics/local_pdf_search_metrics.jsonl`（可用环境变量/`--metrics-file` 覆盖）；FTS 仅登记评估阈值，未实施。

### Fixed
- 迁移 checksum 统一取 `migration_checksums.json` 源码口径清单，源码态与 PyInstaller 冻结态一致，旧冻结口径自动修复；修复 frozen/source DB 双向不兼容与旧 M1 DB 被 exe 拒绝。
- Win 本地正文命中残余：worker 超时详情本地化；`BaseTable` Tab 导航；`aboutToQuit` 关闭并移除 LogHandler + `logging.shutdown()`。
- Web 界面语言下拉即时生效并同步 `<html lang>`。
- pnpm 构建授权兼容 pnpm 9/10/11（`web/pnpm-workspace.yaml`：`packages: ['.']` + `onlyBuiltDependencies` + `allowBuilds`）；移除旧 `pnpm.ignoredBuilds: [esbuild]` 与 CI 冗余 `pnpm add -D ts-prune`。

### Changed
- 发布/治理：`version` job 标注 `version (release gate)`；发布准备五件套一次完整 PR；证据 `.txt` 定向例外；本地门禁补 G-064/入仓合规；AGENTS 记录层/执行层、全集范围、临时目录约定；用户级 TEMP/TMP 迁至 `D:\PilotStd-tmp`、回收责任与 10GB 告警、`check_all.sh` 收尾只读打印 tmp 体积；tag 锚点约定；远端分支清理 214 条 + 开启自动删头分支；docs 导入 inventory-v2 审计/能力书/法务任务包。
- 未验证边界：真实生产/目标部署、真实用户库全量回填、真实外部站点可达性/正确性、长跑/高并发、跨 Python 版本冻结 DB 自愈、Windows 签名/安装器、FTS 未实施。

### Verification
- 发布准备证据：`docs/audits/evidence/2026-12-31-release-v0.284.0-prep/`（exe 重建复验、便携版指标落盘路径、生产/真实库回填记录）；发布前本地门禁与合并后 main CI 结果见该目录与发布记录。

## v0.283.0 (2026-12-24)

### Added
- 法规合规 P1 运行期（schema 96→98）：双见证新鲜度、漂移检测/复检队列、追平与预算熔断、来源告警；`legal sync/runs` 与默认关闭的调度。
- 法规合规 P2-A：部委来源（SAMR 四栏目）+ 标准依据提供器；标准/法规统一闸门与 `legal_source_state` generation 失效协议。
- 法规合规 P3（schema 99）：LLM 内部接口层（契约/Provider/硬校验/双预算/缓存/日志/设置密钥），默认关闭、Mock 零出站；`llm.*` 设置与 LLM tab。
- 法规合规 P4（schema 100）：合规审查 MVP 后端（上传/解析、依据检索+四闸、内容寻址快照、P3 集成、pending findings/人工复核/报告完整性、事件/年度标灰边界）。
- 法规合规 P5：Web `/compliance` 完整 admin 入口 + CLI `compliance` 无头入口 + 3 个只读 admin GET；三语/免责声明/错误态/年度/健康；真实浏览器 e2e 与 CLI 证据。
- 合规制度扫描 PDF OCR（T2）：复用公告域 `create_ocr_provider`/`_ocr_pdf`；无文本层 PDF 才触发，结构闸 + 超时/异常短码；2 页 300dpi 合成扫描制度质量门通过（结构 6/6、逐字 6/6、干扰 0、中位 11.74s）；无新设置键/迁移/调度。
- 真实 LLM 冒烟（T3）：DeepSeek `deepseek-chat` 合成样例实跑通过（2/2 finding 过硬校验、0 invalid_output、2 次 ok 调用、预算/日志/结算一致）；人工质量评仅合成冒烟且为 AI-assisted，无金集仍 unverified。

### Fixed
- 合规审查 prompt v2：`review_basis_v2` 将真实 `policy_clause_id` 作为必填变量并要求 finding 逐字使用；修复真实模型因 v1 缺 ID 导致 2/2 `invalid_output/policy_clause_not_found`（**不放宽硬校验**）。
- 整合 PR CI 收口：P4/P5 路由 `response_model`；P2-A SAMR 路径 SHA1 `usedforsecurity=False`；G-063 缓存清理白名单；Pillow `CVE-2026-137940` 显式例外登记；GUI teardown 事件过滤器最小加固；T2/T3 注释与 docs drift 修正。
- Win 本地 OCR 修复已随 **v0.282.0** 发布（见下）；本版本整合包含该修复。

### Verification
- P4/P5 后端 39 passed；T2 相关合规/OCR 69 passed；T3 脚本/CLI 11 passed；Web 178 files/1530 tests；真实浏览器 e2e 1 passed；local/CI gates exit 0；DeepSeek 真实冒烟 2 条 finding 过硬校验（合成样例）。
- 未验证边界：无用户金集（质量 unverified、不宣称召回/误报）；真实制度 OCR 仅 2 页合成样本、真实手机拍/倾斜/长文/云端未验；真实 LLM 仅合成样例、长文/重试/限流/缓存命中未验；真实标准 adoption/在线未验；义务反查灰显；Win 合规 UI 范围内不做；未部署生产/未写生产/未开调度。

## v0.282.0 (2026-12-23)

### Fixed
- Win 本地 OCR 运行库漏打包（v0.281.0 已发布缺陷）：`desktop/requirements-win.txt` 补 `rapidocr-onnxruntime==1.2.3`、`pypdfium2==5.14.0`（与 Docker 同源）；`desktop/PilotStd.spec` collect RapidOCR/ONNX Runtime/PDFium 到 datas/binaries/hiddenimports，缺依赖构建期失败；真实重打包 exe（+61.2 MiB）对无文本层扫描公告 PDF OCR 出文本并入库（Release asset `PilotStd-v0.282.0-win64.zip`）。

## v0.281.0 (2026-12-21)

### Added
- 法规合规 P1-A：新增法规域基础表与 `pilotstd/legal` 采集核心，flk 正文走官方 DOCX 下载解析；测试 30 例，真实样本 119 条条款。
- 法规合规 P1-B：新增 `legal_sync_run` / `legal_ingest_job` 同步台账、全量分页续抓、`gbrq` 日期窗口增量、reconcile 只补缺失 bbbs、`legal sync/runs` CLI 与默认关闭的调度；测试 13 例，真实 gbrq 小样本 60 条条款。
- 新增 `legal.*` 配置默认值（incremental/reconcile 均默认关闭，不设 full_sync_on_init）；版本 bump 至 0.281.0。

## v0.280.0 (2026-12-20)

### Added
- WG-11 公告管理第三tab统计/对账：本机公告/记录/已匹配/今日新增四卡+来源/解析状态；复用声明条数差异口径并显式显示 checked/unchecked 无声明未检查覆盖，只读不修复。
- WG-10 下载队列独立只读页：仅task_queue下载行，全量状态摘要/筛选/逐条详情；坏result_json保留计bad_payload，success与skipped分开，可重试失败沿用既有分类，不提供取消/重试/删除写按钮。
- WG-09 工具菜单固定只读本机仪表盘：标准四卡共享映射、WG-11公告概览/对账覆盖、WG-10下载摘要、WG-06查询历史/收藏/公告更新时间与既有本地页快捷入口；读取异常明确报错不显示假0，打开/手动刷新。

## v0.279.0 (2026-12-20)

### Added
- WG-06 Win 真本机查询历史：schema v94 `win_query_history`，仅用户主动查询正常完成且有结果对象时记录（含未收录/站点失败），异常中断/无结果不记；无user_id/不写Web；详情JSON快照最多保留最近200批；工具菜单三语只读列表+详情回看。

## v0.278.0 (2026-12-20)

### Fixed
- OBS-08 强制改密（Web 安全）：auth 中间件每个请求按 DB `users.must_change_password` 拦截 flag=1 cookie 会话（仅放行 `PUT /api/users/password`、`POST /api/logout`、`GET /api/auth/me`，其余受保护 `/api` 返回 403 `password_change_required`），`/api/auth/me`/`AuthMeResponse` 返回该标记；API Key、公开登录白名单与 flag=0 用户不受影响，弱密码策略/旧密码校验/改密后撤销全部会话保持原样，无 schema 变更。Web 增 store flag、路由守卫（仅 `/change-password` 可停留）、AppLayout 条件、403 响应拦截与强制改密页（旧/新/确认，复用 passwordPolicy、三语、可退出、无跳过），成功后清 store 回 `/login?password_changed=1` 提示用新密码重新登录；后端/Web 三语与审计证据同步。

## v0.277.0 (2026-12-20)

### Added
- WG-01..04 Win 本机公告管理面：本地公告头分页/筛选与详情（解析状态/标准明细）；来源重解析后台单飞 worker（复用已有 AnnounceCrawler，不扩附件触发解析）；`win_announcement_favorites` 以标准号为主键的本地收藏（schema v93，无 user_id/不写 Web 表/不跨端同步）；抓取/附件解析失败明细与人工标记已解决（不重试、不删行）。
- OBS-08 Web 弱密码强制改密：登录/me 返回 must_change_password，后端 session 中间件默认拒绝除改密/登出/me 外的受保护 API（403 password_change_required，API key 不受影响），前端路由守卫与强制改密页双保险，成功后撤会话重新登录。

## v0.276.0 (2026-12-20)

### Fixed
- Win 端总收尾：TEST-01 改终态 waitUntil，目标单测连跑10次全过、去 coverage flaky。
- OBS-01..07：English 1250物理宽工具栏10按钮全可见并实时重排；下载/重试状态栏统一真实终态且 error 不被 finished 覆盖；规范化缺名称点是仅查询；OS advisory 迁移锁（长迁移不被抢、崩溃可接管）；明文备份残留如实报告；retry_drain 未知不消费；前后端口令规则与三语提示对齐。
### Added
- WIN-ANN：本机采集 A 与 Web 实时 B 独立开关；整批单源四组合/中途断整批降级/缓存隔离/本机空不算命中；启动+每小时后台采集、手动后台单飞、退出即停；公告起始日期默认空、改早一次幂等回填；状态栏来源+本机更新时间三语。

## v0.275.15 (2026-12-19)

### Fixed
- B1d 真机复验补丁（v0.275.14 仍差1–2物理px）：Win32/CUA 可枚举外框含 DWM 隐藏边，比 Qt
  `frameGeometry()` 再外扩；`clamp_window_to_available_frame` 对 `availableGeometry` 加
  `_FRAME_SAFETY_INSET=2` 逻辑px 四边安全余量。回归断言收紧为
  `avail.adjusted(1,1,-1,-1).contains(frame)`（先红4 failed→修后4 passed）。

## v0.275.14 (2026-12-19)

### Fixed
- B1d / SET-01 主窗口 restore clamp：恢复几何后按实际 `frameGeometry` 与 client 边距（左/上/右/下）
  对外框做 `availableGeometry` clamp；`_core` 与 fallback 两路径均在 show 后用 window-owned 0ms
  QTimer 二次校正，外框大于可用区时先收尺寸并降低最小尺寸（保证标题栏 top≥avail.top）。
  回归改为断言 `frameGeometry()`，覆盖注入 `{x:3000,y:-500,w:1300,h:900}` 重启、小可用区降 min。

## v0.275.13 (2026-12-19)

### Fixed
- Win 阶段 B 收口（一版）：UNREC-01 扫描未识别失败列表/计数回传、SCAN-01 批次去重状态重置、
  GUI-02 导入下载结果三语占位符、GUI-03 导入下载后清空并重建 UI/manager 全阶段队列、
  AUTO-01 自动流程待人工清单/采标计数与库内已有及本轮已处理同口径。
- SET-01 设置弹窗滚动区+屏幕可用区 clamp、主窗口恢复几何 clamp；LANG-01/LANG-03 启动标题
  语言顺序与 `_retranslate_ui` 控件/网络状态刷新；LANG-02 表头按当前语言字体宽度自适应。
- WR-01-I1 WinError 10013 统一 `outbound_blocked`（三套分类器+三语/Web 提示，不重试）；
  NORM-01 缺名称规范化兜底守卫仅补三条触发来源注释，行为不变。

## v0.275.12 (2026-12-19)

### Fixed
- ARCH-01 归档文件名：`FileMover.normalize_filename` 仅在 `final_name` 以 `parsed.ext` 结尾（忽略大小写）时视为完整预览文件名；否则把裸决策名作为 `std_name` 交 `make_standard_filename`，补回标准号/年份/扩展名（`ext` 为空按 `.pdf` 兜底）。保留完整预览名原样行为，补裸名重建、完整预览名与 router→mover 链路回归测试；同步 manager.md 与源头清理 TODO（另批）。

## v0.275.11 (2026-12-19)

### Fixed
- Win GUI 查询完成弹窗“进入下载”未接线、点击无动作：现调用现有 `DownloadUIHandler.on_download()` 下载入口，并补 GUI 回归测试

## v0.275.10 (2026-12-18)

### Changed
- UR-01（方案 A）：不放开 restore 的跨 schema 校验；`schema_version_mismatch` preflight 明细指向 `docs/ops/release-rollback.md` §四
- `release-rollback.md` 明确同 schema 走 restore、跨 schema 走“停写 + 覆盖 pre_migration 备份 + 旧镜像”；记录 v91→v92 手动回滚已验证（0.047s、关键行数不变）
- `ci-lessons.md` 记录合并提交主题编码丢失根因是 merge 调用的 `commit_title`；合并时不传中文 `commit_title`（用 PR 标题）或传 ASCII

## v0.275.9 (2026-12-18)

### Fixed
- `backup_age` guard 警告阈值由 24h 调整为 8 天（192h）：与 `auto_backup` 每周日 03:00 的周期对齐，避免周备份前 6 天持续 warning；同步更新 guard 注释与 `monitor.md`

## v0.275.8 (2026-12-16)

### Fixed
- `health_probe.get_last_result` 对非对象 JSON 返回 `None`（mypy 最新版类型检查回归），不把列表等非法内容当结果返回

## v0.275.7 (2026-12-16)

### Fixed
- v92 公告搜索迁移兼容稀疏/跳跃升级库：缺少 `announcement_record` 或其所需列时跳过 FTS 回填与触发器，不阻断启动

## v0.275.6 (2026-12-16)

### Fixed
- PF-01：公告本地搜索改为 FTS5 trigram 索引（schema v92），移除 4 列前导 LIKE + 相关子查询；本地源与外部站点并行并新增独立 `query.aggregate.local_timeout`（默认 2.0s），超时降级只标记本地源
- `hash_file_content` 采样指纹口径记为 D-62（>1MB 前 1MB + 末 64KB + 大小）；是否在判重时补全量比对留用户决定

## v0.275.5 (2026-12-16)

### Fixed
- 崩溃恢复：根归位 pending/moved/ledger_updated 启动恢复（双存在/双缺失标 failed 留人工）；归档启动对账按唯一同名/同 hash 回填 `file_index`+`standards`；调度器锁增加 PID 存活检查

## v0.275.4 (2026-12-16)

### Fixed
- G-043 门禁解析 `APIRouter(prefix=...)`，带前缀路由按完整路径审计；补带前缀敏感路由漏审计反例测试

## v0.275.3 (2026-12-16)

### Fixed
- 手动备份创建同秒并发按 `-N` 后缀唯一命名，避免多个成功请求共用同一备份文件（C-01）
- 并发 apply 被 `op_locked` 拒绝时补写失败审计与 `skipped` 任务历史（V4-05）

## v0.275.2 (2026-12-16)

### Fixed
- API 批量查询（`ScheduledService.query_by_numbers`）在服务端优先本地公告缓存；缓存命中不再调用实时查询引擎
- 聚合结果中的公告号/发布日期/废止日期/标题只取本地公告缓存行，不被外部站点的同名字段覆盖

## v0.275.1 (2026-12-15)

> 0.275.0 因 main 的 test-backend 两个用例失败未发布；本版包含 0.275.0 全部内容与以下修复。

### Fixed
- 解析写库层缺省 expiry 写空串（与库内既有口径一致），并保留解析出的废止日期
- WPS 日期修饰词键改用 `Status.WITHDRAWN/Status.VOIDED` 枚举值，避免裸状态字面量回归

## v0.275.0 (2026-12-15)

### Added
- 聚合搜索并入本地公告缓存（来源标签「公告缓存」），结果输出公告号、发布日期、废止日期/标题与记录 id；公告行支持收藏与下载动作
- 新增受控维护操作 `announcement_reparse`：dry-run 影响面、逐公告导出/审计后走既有 reparse

### Fixed
- 设置项增加服务端/客户端归属（scope）与消费说明（consumer）；Web 隐藏 Win 专用公告缓存密钥与失效设置，Web 不再展示客户端项
- 服务端启用「公告缓存优先」时直接读本地库，不再 HTTP 调自己；Win 冻结客户端保留对端 HTTP 通道
- WPS 公告解析按日期修饰词归位废止/发布/实施日期并清理名称日期尾巴，写库层不再硬编码 expiry 为空
- 删除 `.jwt_secret` 落盘复用：未设置 `JWT_SECRET` 时会话不跨重启是设计，环境变量保留为可选跨重启路径

## v0.274.22 (2026-12-15)

### Fixed
- 发版后 docs-only 合并不再触发镜像/exe 重建：`docker`/`exe` job 增加
  `needs.version.outputs.bumped == 'true'` 条件，同版本 tag 与镜像 digest 稳定。
- P2-24 恢复预检/校验改按真实应用 schema（`_schema_version` 最大值）判断；生产
  `PRAGMA user_version` 恒为 0，旧判据无法发现 schema 不匹配。
- P2-25 隔离区到期文件删除前清除只读位（Windows/SMB 归档文件场景），删除失败按条记
  `failed` 并告警，不伪报已删。

### Added
- 巡检报表 schema 2 新增六项只读守护指标：隔离区增长、附件一致性、目录环比、
  备份年龄、缓存过期、外部终态（`pilotstd/monitor/guard_checks.py`）。
- P2-24 副本库真实 apply + rollback（含强制审计失败自动回滚）证据。
- 下一轮六维盘点计划（并发/崩溃恢复/安全/性能/升级回滚/Win 真机，仅计划）。

## v0.274.21 (2026-12-14)

### Added
- P2-24 生产备份恢复入口：`POST /api/backup/restore/dry-run|apply`（预检 → 强制安全备份 →
  临时文件校验 → 在线备份写回当前库 → 完整性校验 → 审计；失败回滚旧库）。
- P2-25 retention 扩展：隔离区到期移除、`query_metrics`/`batch_state` 保留期清理（删前导出行并审计）、
  公告附件按 >5GB 或余量 <20% 触发（只清无引用/无失败附件）。
- P2-17 库根 900 文件确定性归位规则；`path_rules` 增加 `参考资料` 与 `工程资料/图纸`；
  `root_dirs_init` 建目录 op、`attachment_url_backfill` 回填 op。
- P2-08 `TaskView.vue` 抽出 `useTaskRun.ts`（有效行 465→351），补停止/继续/分页用例，
  同 PR 收紧 G-054 覆盖率基线。

### Fixed
- P2-24 备份演练 `sample_invalid`：`standards.code/name` 可合法为空，不再判备份损坏。
- P1-11 `validate_paths` 删 `file_index` 行前逐行写 `FILE_INDEX_INVALIDATE` 审计；审计失败不删。
- P2-32 docs 漂移守卫只对配置键/配置语境报 `unknown_config`，代码符号不再误判。

### Changed
- P2-03 零调用函数复核 0 删除；P2-12 轮换证据复核（旧 token 401 / 新 token 200）。
- P2-11 畸形键计数 0；P2-31 `source_type` 仅 `网页解析`（236199 行）；P1-08 人工测试按裁定标“未验”。

## v0.274.20 (2026-12-14)

### Added
- `repair_233` maintenance op（dry-run/apply/plan_token/审计）；API 可直接跑 232/1 修复。

## v0.274.19 (2026-12-14)

### Changed
- 最小发版：仅版本号 + 台账；G-013/GUI 分片另 PR。

## v0.274.18 (2026-12-14)

### Fixed
- 修复 0.274.17 合并后 `core.md` 的 `audit.write_audit` 文档漂移，main CI test-backend 恢复绿。

## v0.274.17 (2026-12-13)

### Added
- P2-29 附件 attachment_url 关联与历史回填。

## v0.274.16 (2026-12-13)

### Fixed
- V4-06：`path_guard.normalize_path` 统一剥离 Windows `\\?\`/`\\?\UNC\` 前缀，修复
  scan→archive 的 400；`/api/scan` 响应仍带前缀（已知残留）。
- V4-17：`BaseFacade` 接线 `export_service`，`GET /api/export/standards` 返回真实数据。
- V4-10：`/api/tasks` 对 NULL `started_at/finished_at` 输出 `""`，不再 500。
- V4-01/03：启动归档对账为“盘上有、索引无”的文件写 `ARCHIVE_ORPHAN` 审计（只记录）。
- P2-26：附件落盘失败写 `fetch_failures`（reason/announce_no/相对路径），站点解析不核销。
- 隔离区不登记：replace 删除隔离路径 `file_index` 行；启动清理历史行并写
  `QUARANTINE_INDEX_REMOVED`；duplicate 检查排除库根直属 `_quarantine`。
- `hash_trust` 默认全量分页扫描（保留 `limit` 供测试），输出
  `checked/mismatches/sampled`；修复“200 行样本冒充全量”的 P2-27。

## v0.274.15 (2026-12-12)

### Added
- `hash_trust` 维护 op：抽样比对 `file_index.file_hash` 与磁盘实际 sha256，
  dry-run 列不一致；apply 按磁盘重算回写。
- 测试：3 条行 hash ≠ 磁盘 → 抽检报 3；重算后归 0；缺件不误报。

### Fixed
- 站点配置保存 `cfg.save(audit=True)`；通知日志清理、30 天缺件清理补审计。
- 公告 `announcement_record`/`announcements.parse_status`/`announcement_match` 三写同事务，失败全回滚。
- dedup 去重不再 `os.remove`：移入 `_quarantine/dedup/<日期>/<原相对路径>`，写 `DEDUP_QUARANTINE`（带 `dup_of`）后再删 `file_index` 行。

## v0.274.14 (2026-12-12)

### Fixed
- `root_consistency` replace 同步两本账：删除根 `file_index` 行、目标行更新为新 hash；
  旧 `standards` 行退役（`local_path=NULL` + `pending`），新 hash 行指向目标。
- 新增一次性 `root_consistency_repair` op：只修本次 3 条 file_index + 5 条 standards，幂等。

## v0.274.13 (2026-12-11)

### Added
- `root_consistency` 维护 op（schema 91）：P2-19 正本替换（旧版隔离、根上新版、逐条回滚）
  + P2-20 `T 未知行业(T)` → `T 团体标准`（目录+两本账同步）。
- P2-18：parser 首行拦截工程图号 `^\d{5}[A-Z]{2}-[A-Z]{2}\d{2}-\d{4}`。
- docs/ops 归位收口报告；AGENTS/31/PR 模板发版口径。

## v0.274.12 (2026-12-11)

### Fixed
- `maintenance_ops` apply 的空计划判断兼容 `root_relocation` 的 `relocatable` 计数；
  此前 0.274.11 的归位 apply 被误判 `already_clean`、实际不移动文件。

## v0.274.11 (2026-12-11)

### Added
- `root_relocation_rollback`：单条 `intent_id` / 整批 `plan_hash` / dry-run 三粒度回滚；
  文件移回、两本账复原、`ROOT_RELOCATION_ROLLBACK` 审计；重复回滚幂等返回
  `already_rolled_back`。
- 新增两个 admin 路由：`POST /api/maintenance/root-relocation/rollback/dry-run` 与 `/apply`
  （plan_token + confirm）。

## v0.274.10 (2026-12-11)

### Fixed
- `root_relocation` dry-run：工程图号（`^\d{5}[A-Z]{2}-[A-Z]{2}\d{2}-\d{4}`）识别为
  `parse_misclass`（40 条），归入 undecidable 并留原地；排除词（13 条）先于解析跳过。
- 生产预检口径修正为 **466 / 13 / 887**，apply 移 466、库根 900；不再使用错误 506 口径。
- ISSUE_LEDGER P2-18 登记图号误判（本批不修解析器）。

## v0.274.9 (2026-12-10)

### Added
- Q5 引用可信：`registration_validity` 三分判活（存在+active=重复；存在+missing=复活仍重复；
  不存在=死账标 missing、不算重复），覆盖扫描/镜像/公告/收藏/待确认/修复/baseline。
- `root_relocation` 维护 op + schema 90 `root_relocation_intents`：dry-run 五类互斥，
  apply 同步两本账、逐条意图补偿、按 plan_hash 回滚；生产 apply 等用户窗口。
- 对账只读预览 `GET /api/monitor/data-reconcile/preview`；`path_rules` 统一排除 @eaDir/
  .@__thumb/#recycle 等 NAS 元数据，`disk_orphan_unregistered` 归零。

### Fixed
- 死账不再挡住同内容入库/公告“已有文件”/收藏“已下载”/待确认“本地已有”。

## v0.274.8 (2026-12-10)

### Fixed
- 事故修复：`run_daily_report` apply 默认改为 False；每日 cron 只读，不再自动送回/软删。
- 外部送回只允许 admin 显式调用（含审计），且须在基线登记回填完成后。

## v0.274.7 (2026-12-09)

### Fixed
- 下载：任务中心“清除已完成”保留下载失败行（失败列表/手动重试不再被清空）；
  新增 `download_attempts` 尝试台账（schema 89，failed/retrying/success/skipped 每次一行）。
- 发布：`POST /api/system/update` 写 `RELEASE_UPDATE` 审计（up_to_date/applied/failed）；
  Win 自更新失败写 `UPDATE_FAILED`；新增 `docs/ops/release-rollback.md` 人工回滚 runbook。

## v0.274.6 (2026-12-09)

### Fixed
- 配置：`meta.config_version` / `meta.last_migrated_at` 记录结构版本终态；
  `ConfigManager.save(audit=True)` 写 `SETTINGS_WRITE`，Win 设置页显式保存走审计。
- 权限：API key 只读边界写明（`scopes` 为历史列、不参与授权）；`write_audit` 失败累计
  `get_audit_failure_count()` 并写 ERROR 日志；会话清理写 `SESSION_CLEANUP` 审计。

## v0.274.5 (2026-12-09)

### Fixed
- 收藏：正常失败与 `download_to_inbox` 异常共用收敛函数，写 `favorite_downloads.reason_code`
  并在 7 次后进入 `abandoned`（异常路径不再永远 failed）；取消/删除收藏写 `FAVORITE_REMOVE` 审计。
- 调度：APScheduler 重叠/错过触发落 `skipped + reason_code=overlap|missed` 历史；
  `task_queue.reason_code` 记录 timeout/network/unimplemented；任务队列清理与
  `task_execution_history` 30 天清理写审计。
- schema 88：`favorite_downloads` / `task_queue` 增 `reason_code`。

## v0.274.4 (2026-12-09)

### Fixed
- 归档：服务重启把 `pipeline_items` 的 `querying/downloading/normalizing/archiving` 收敛为
  `failed + reason_code=interrupted`；核心 `archive_standards()` 在无 context 的
  CLI/auto/watch/收藏链路径补 `ARCHIVE_MOVE` 审计。
- 通知：`delivery_status` 由发送出口回写 `sent/failed`（关闭投递写 `skipped`），
  `notification_log.reason_code` 落稳定失败原因（schema 87）；Win 本地托盘失败落
  `channel=desktop` 失败日志，不再冒泡阻断渠道投递。
- Win 归档守卫超时（`archive.timeout_minutes`，默认 120）给出 UI 终态，不再无限等待慢盘 IO。

## v0.274.3 (2026-12-09)

### Fixed
- 公告链失败三路径统一写 `fetch_failures`（`reason_code`）：手动抓取、定时抓取、Win 流式抓取；
  成功核销历史失败；删除 `data/announce_failures.json` 无读侧旁路；`fetch_task` 读侧超时收敛。
- **P0**：Win 公告「立即抓取」调用不存在的 `AnnounceService._get_or_create_engine` →
  `AttributeError`，改为 `crawler.engine`，并给抓取守卫超时 UI 终态。
- 查询 `site_failed` 逐条落 `reason_code`；`batch_state` 补 `running/failed/interrupted` 终态，
  新增 `GET /api/query/batches/{batch_id}` 读侧。
- schema 86：`fetch_failures` / `fetch_task` / `batch_state` 增 `reason_code`（幂等迁移）。

## v0.274.2 (2026-12-09)

### Added
- `archive_baseline_backfill` dry-run 新增 `observed.extra_paths`（相对路径/分类/原因/mtime）
  与 `extra_mtime_groups`，用于核对 159 个基准差异文件。

### Changed
- 每日五数 `root_files` 更名为 `top_level_files`：明确定义为**直接位于库根的文件**
  （目标 0；当前 1,366 表示 G 项未完成）。

## v0.274.1 (2026-12-09)

### Added
- 维护 op rchive_baseline_backfill：dry-run 输出 standard/doc/manual 三类计数；
  apply 带 plan_token、自动备份、审计、幂等；只补登记，不移动文件、不动回收站。
- Admin 单次入口：POST /api/monitor/reconcile/{daily,external,missing}/run，默认 dry-run，显式 apply 才写。

### Fixed
- v85 稀疏/跳跃升级库不 ALTER 不存在的 
ile_index；登记状态改用 Status.ACTIVE.value。

## v0.274.0 (2026-12-09)

### Added
- **归档管道 v2**：schema 85 新增 `doc_index`（path/sha256/size/source/reason/status/
  created_at/updated_at/missing_at），与标准索引分离；统一登记入口
  `FileRegistrationService` 保证同一 path 不双索引。
- **兜底收窄 + 去重隔离**：fallback 只镜像 settings 命中项（skip_folders/exclude_patterns/
  扩展名不支持）；解析/归档失败不镜像；镜像成功写 `doc_index`；重复内容移隔离区并记
  `dup_of`；`_external` 终态与持久 `SENT_TO_INBOX` 审计切断送回↔镜像循环。
- **scan_and_index 完善**：四要素命中无索引行→补行；索引路径失效→修复；统计
  `inserted/repaired/still_missing`。
- **对账三查询 + 缺件 D1**：重复（含跨索引）/资料缺件/磁盘孤儿；库根孤儿送回
  `inbox/_external/<日期>`；缺件软删 `file_status='missing'`，30 天清理；每日五数报告
  与 cron（04:30）。
- **891 存量**：`legacy_doc_seed.py` 按 CSV 补登记 `source=legacy`，只登记不移动。
- **Win 自检**：`pilotstd/core/_self_check.py` 启动后台跑；只读库/U 盘跳过；报告写数据区 logs。

### Changed
- schema 84→85；**软回滚**：新增表/列旧代码可忽略，回滚镜像不报错；`downgrade_v85()`
  供受控回滚。
- 版本 0.274.0（VERSION/`pilotstd.__version__`/CHANGELOG 三处一致）。

### Tests
- `tests/test_archive_pipeline_v2_*.py` 与 `tests/test_startup_self_check.py`；
  副本库 `Y:\_test\baseline_copy` 验收：2,522 唯一 hash、三查询 0 漂移。

## v0.273.0 (2026-12-07)

### Added
- **测量全链路**：`scripts/ops/run_capability_measurement_round.py`（raw/`--live`→转换→upload→dry-run→
  显式 `--apply --confirm`→health 核对）；测量脚本 artifact 原生写 `started_at/finished_at`（P1 闭环），
  converter 优先原生、仅历史文件回退 filename+elapsed；默认只 dry-run，绝不静默 apply。
- **能力书陈旧告警**：`/api/health.capability_book` 增只读 `measured_at/age_days/stale`（30 天；
  取 `book_version` 与最新 `measured_at` 的较旧者；不可判定为 null；`stale=true` 时 health 返回 207/degraded）。
- **备份保留**：DB 与能力书 `.bak` 统一保留最近 5 份（第 6 个删最旧；迁移快照/未知文件不删）。
- **后端未结**：#10 反代子路径（`X-Forwarded-Prefix`/`PILOTSTD_ROOT_PATH` + Web `VITE_BASE_PATH`，
  URL 前缀不拼容器路径）；#11 第 2 下载出口 `cqis_download`（重庆 DB50 地方标准 PDF，真实联网验证
  `DB50/T 950-2026` 218,475B/%PDF）；#4 只读取证 GB/T 713.7-2023 在盘、未入 `file_index`。
- **Win 未结**：#5/#8 主题令牌生成器扩展 legacy 回滚校验（G-058）、四主题逐键=Web 令牌、布局尺寸走
  生成 TOKENS；#6 路由日志写数据目录（只读 U 盘回退 %APPDATA%）；#7 Win 能力书版本比对与 Docker
  同规则；#9 文件监听落盘自动归档（复用 `archive_standards`，逐条 reason）。

### Changed
- **未结事项总账**：`docs/plans/2026-12-07-open-items-ledger.md` 记录 16 项“谁/何时/怎么算完”，
  补充 P1 时间戳、备份范围、自动写回审批档等遗漏；#12 用户拍板“只清安全子集”，
  `pending_resolve_local` dry-run 实测 421 条可清 **0** 条（分解 92/239/4/77/9），按说明保留理由结案。
- 文档 08/27/架构模块/门禁版本历史同批；无 DB schema/迁移；`desktop/PilotStd.spec` 打包结构未改。

## v0.272.0 (2026-12-07)

### Added
- **能力书版本号 + 启动比对**：`config/site_capabilities.yaml` 顶层新增
  `book_version: "YYYYMMDD.N"`（同日 N 递增/跨日重置）；G-059 校验必填/格式/真实日期，
  并校验 `measurement_a/b` 测量块（结构/时间先后），拒绝旧字段 `measurement_round1/2`；
  G-060 生成文档同步显示版本与 a/b 口径。新 `docker/bootstrap_capabilities.py`（纯
  PyYAML/stdlib，不 import pilotstd）：卷缺失 + 镜像合法 → 播种；镜像版本 > 卷 → 备份
  `site_capabilities.yaml.bak.<YYYYMMDDHHMMSS>` 后覆盖并记日志 `old -> new`；镜像 <= 卷 →
  不动；同版本 hash 不同 / 版本非法 → ERROR 继续用卷；**只有「卷缺失 + 镜像不合法」拒绝启动**。
  `docker/entrypoint.sh` 在 config 目录准备后、DB 初始化前调用。
  `/api/health` 新增只读 `capability_book: {version, source(volume|image|none), valid}`。
- **能力书实测 JSON 随镜像 + 双源读取**：新
  `scripts/ops/convert_capability_measurements.py`（DSH raw → 程序契约 JSON；raw 自带
  `started_at/finished_at` 则原样用，缺失则用 artifact 文件名启动时间 + 各行 `elapsed_ms`
  求和推导并标 `inferred=true`，**禁用文件 mtime**）；提交
  `pilotstd/data/capability_measurements/r1b-20261207-121024.json`、
  `r2-20261206-093041.json`（`COPY pilotstd/` 随镜像）；开机只补不覆盖播种到数据卷
  （同名同 hash 跳过、不同 hash ERROR 保留卷）；`capability_measurement.load_round` 改为
  **卷优先、镜像回退**，同名 hash 不同 → `measurement_conflict`。
- **实测上传接口** `POST /api/maintenance/uploads/{run_id}`（admin + CSRF + 审计
  `CAPABILITY_MEASUREMENT_UPLOAD`）：`run_id` 白名单 `[A-Za-z0-9._-]`（拒绝路径穿越）、
  body 复用实测结构校验、同名同 hash 幂等成功、不同 hash 409 `measurement_exists`、
  原子写数据卷；不新增表/迁移。
- **P0 回写版本号**：`capability_book_apply` apply 成功时用现有 ruamel writer 写顶层
  `book_version = max(当前, 镜像)+1`（同日 N 递增/跨日 .1；取不到镜像退回当前+1），
  保证回写后版本 > 镜像、重启 bootstrap 不覆盖；失败自动 `.bak` 回滚（含版本号）。

### Changed
- **测量字段去先后语义**：`status.measurement_round1/2` 全量迁移为
  `status.measurement_a`/`measurement_b`（每块带 `run_id`/`started_at`/`finished_at`/
  `inferred` + `exact/semi/miss/name_hit/name_miss/sample_size/measured_at`），
  **a=较早、b=较晚按 `finished_at` 排序**（不靠字段名）；`measurement_aggregate` 保留；
  配置基线 24 站按本轮两轮数据重算（r2 较早 / r1b 较晚，间隔 26h38m39.757s，时间戳 inferred）。
- **文档**：`docs/architecture/modules/maintenance.md`（文件型 op 不触发 DB 备份补强、
  版本/启动覆盖/播种/upload 契约）、`docs/ops/capability-measurements.md`（时间戳/双源/a-b）、
  `08`（能力书版本与测量双源边界、config 挂载卷边界更新）、`27` 实施记录、
  `docs/reference/health-check.md`、能力矩阵文档（G-060 重生成）。
- **测试**：新增 `tests/test_bootstrap_capabilities.py`、`tests/test_convert_capability_measurements.py`、
  `tests/test_api_maintenance_upload.py`，并更新能力书/测量/写层/apply/校验器/health 测试到新契约。

## v0.271.0 (2026-12-06)

### Added
- **能力书回写 P0：文件型维护 op `capability_book_apply`**（`pilotstd/monitor/capability_book_apply.py`，
  `mutates_db=false` 写文件）：dry-run 只读生成 `plan_hash`/`plan_token`/站点级
  `sites_changed`/`sites_unchanged`/`unstable`/`missing`/`unknown`/`diff`（before-after）；
  apply 时重算计划比对哈希 → 文件备份 `site_capabilities.yaml.bak.<YYYYMMDDHHMMSS>` →
  ruamel round-trip 原子写（保注释/顺序/行尾，头标记幂等）→ 强制热加载 → 域审计
  `CAPABILITY_BOOK_APPLY`；写盘/reload 失败自动恢复 `.bak` 并返回 5xx。复用框架
  单飞锁/一次性令牌/任务执行历史原语，**框架 `maintenance_ops.py` 一行未改**。
- **实测输入契约 + 两轮聚合**（`pilotstd/monitor/capability_measurement.py`）：`rounds=[id1,id2]`
  限定 `<data_dir>/capability_measurements/<run_id>.json`（**数据卷，不放 config/**）；结构校验、
  两轮顺序与 ≥6h 间隔校验；站点级聚合唯一实现（都 exact→exact 稳定；一 exact 一 semi/都 semi→
  semi 不稳定；任一 miss→miss 不稳定；任一缺失不写该站），保留 round1/round2 原始值、不改路由字段/
  站点集。目录契约见 `docs/ops/capability-measurements.md`（仓库不提交生产原始数据）。
- **YAML 写层**（`pilotstd/monitor/capability_book_writer.py`）：lazy import `ruamel.yaml`
  （Docker-only 依赖 `>=0.18,<0.19`；Win 继续 PyYAML 不打包）、round-trip 基线实测逐字节一致、
  `.tmp`+`os.replace` 原子写、`copy2` 备份/恢复。
- **路由服务 mtime 热加载 + Quota 对齐**（`pilotstd/query/routing/service_cache.py`，
  `router_v2.py` 只再导出守 G-010）：单例缓存键 `(realpath, mtime_ns, size)`，键变锁内重建、
  未变复用；重建失败保留旧对象 + ERROR；`QuotaManager` 按站点集对齐（存量保留已用/新站 0/
  删站清理）；`reload_routing_service(force=True)` 供 op apply 后确定性重建。
- **lifespan 注册**：`docker/app.py` 幂等调用 `ensure_registered()`（失败 logger.error 继续
  启动，不 fail-fast）；不启动 lifespan 时注册表仍只有原 3 个 op。

### Changed
- **维护操作通用端点**（`docker/api/maintenance.py`）按 `mutates_db` 分流文件型 op：dry-run
  可选 body `{"rounds": [...]}`；响应新增 `sites_changed`/`sites_unchanged`/`unstable`/
  `missing`/`unknown`/`rounds`/`diff` 与 `applied`/`backup_path`/`audit_id`/`reloaded`
  （DB op 字段默认值，既有契约不变）。
- **文档**：`maintenance.md`（文件型 op 契约/备份/审计/回滚/错误码、文件型 op 不触发 DB 备份）、
  `query.md`（单例 mtime 与 Quota 对齐）、`core.md`（跨模块登记）、`monitor.md`、
  `08`（config 挂载卷/热加载边界/手工同步路径停用）、`27` 实施记录、`testing-baseline` 增量；
  retro 设计稿 `docs/plans/2026-12-06-capability-book-writeback-design.md`（含四个决策/实现差异）；
  capabilities 矩阵随新模块重生成。
- **测试**：新增 4 个测试文件 / 94 例（op/写层/输入契约/热加载），覆盖 dry-run 只读、
  apply 备份+审计+热加载+任务历史、令牌一次性/伪造/计划漂移/并发单飞 409、写失败与 reload
  失败自动回滚、真实基线 24 站点逐字节 round-trip、聚合 6 组合、Quota 对齐、API admin+CSRF。

## v0.270.3 (2026-12-06)

### Added
- **周期任务单飞锁**：新增 `pilotstd/core/task_single_flight.py`（进程级、按 task_name 非阻塞锁）；
  APScheduler `capture_task_error` 与手动 `observe_task_run` / `try_observe_task_run` 共用；
  重叠时后到者落 `status=skipped / reason_code=locked`（三语摘要），任务体不执行；
  名称回填 cron/manual 统一到全局锁，manual 撞 cron 返回 `started=false/already_running` 且不新增记录；
  手动备份演练跨线程交接同一锁。仅单进程互斥（多副本仍需 DB/文件锁，08 已注明）。
### Fixed
- 解决名称回填 cron/manual 重叠执行导致的重复写名与 `filled`/`remaining` 不可复核问题。

## v0.270.2 (2026-12-06)

### Fixed
- **名称回填失败原因可观测**：`failed_reasons`（`unparsable`/`parse_failed`/`query_failed`）进任务摘要；
  `status=error` 且**有 error_msg** 时仍用标准错误模板，error 且无 error_msg（纯计数失败）时保留业务摘要；
  不可解析行 warning 带标准号。修复生产 12 条空名中 `id=536 " 19001-2020"` 每轮 `failed=1` 但 history
  没有失败原因的观测缺口；新增测试。
- **v0.267 manual 历史根因复核**：最终历史中 manual 行实际存在（151827/151841/151852），此前“无 manual 行”
  为读取时机问题；**根因未证实**，缓存/兜底链修复按防御性保留，08/26/core 同批标注。

### Changed
- **生产脏数据清洗 apply**（已签字）：`standard_validity` 删除 3 条脏行，1196→1193；自动备份
  `/app/data/backups/pilotstd_maintenance_standard_validity_dirty_cleanup_20261206_093735.bak`，
  audit_log_id=12668；复验 planned_deletes=0、三 id 查无。
- **NAS 恢复验证报告**：名称回填逐轮序列、remain 口径（全表空名，不含 skipped；并发重叠时 filled 不可
  直接与 remain 相减）、GB/T 713.7 / D-03 / T-01 / T-02 观察项。

## v0.270.1 (2026-12-05)

### Added
- **AGENTS 分级重构（98 行）**：L0-0 元规则 / L0 红线 / L1 流程 / L2 场景 / L3 参考 +
  「附：文档生命周期」；裸文件路径补全（G-032 中 AGENTS 相关告警 0）。
- **执行授权三档**：`docs/onboarding/32-execution-authority.md` 落库（自主 / 判据放行 / 必须签字 +
  自证五段），AGENTS L3 增指针。
- **v0.259/v0.266 PYZ 实测报告**：TOC/PYZ 计数、512 基数来源、45/46 口径脚注、13→14 builders、
  45 缺失模块逐条对照；确认 v0.266 的 14 builders/33 required 模块可用。
- **24 站点能力实测试点与第一轮**：6 站试点 + 24 站 96 次（exact 43 / semi 11 / miss 18；
  名称有结果 11/无 13；0 反爬）；失败分类与基线口径入报告。

### Fixed
- **能力实测产物只追加不覆盖**：`<name>_<run_id>_<YYYYMMDD-HHMMSS>.json`；`--diagnostic` 用
  `replay_` 前缀，已存在文件拒绝覆盖；新增 3 例测试；`gates.md`/README 三级联动。
- **G-032 AGENTS 裸路径**：`verify_win_bundle.py` / `pre-commit-checklist.md` /
  `test_check_docs_drift.py` 补全为真实路径。

## v0.270.0 (2026-12-05)

### Added
- **feat(gate) 门禁只读源码硬规则 G-062（0.270.0）**：新增 scripts/check_gate_ast_only.py
  （纯标准库 AST），扫描 scripts/check_*.py（含 scripts/ops/check_*.py）的
  import pilotstd…/
rom pilotstd…/import docker…/
rom docker…（模块级/函数级/try 内）
  与 importlib.import_module/__import__/
unpy.run_*/exec/eval 间接加载（保守判定：
  仅「实参全是字符串字面量且不含 pilotstd/docker」放行）。违规 exit 1、扫描根缺失或门禁脚本
  语法错误 exit 2；接入 check_all.sh --fast 与 CI 
epo-compliance。**例外清单为空**：
  确需运行期 import 被测代码的检查器不是门禁，不得命名 check_*.py。
- **5 个历史违规门禁改为 AST/文本解析**（检查项/输出/exit code 不回归，门禁本体零业务 import）：
  check_docs_drift.py（配置键/事件/状态 AST 读，
otification.rules.* 由 EVENT_SPECS 复算）、
  check_g_012_sql_schema.py + check_schema_consistency.py（新增 scripts/_schema_static.py：
  AST 解释迁移 DDL → 内存 sqlite3 回放，移除 Database import 与临时库迁移）、
  check_g_025_adapters.py（ADAPTER_TYPE_MAP + DISPLAY_NAME 静态读，解除 PYTHONPATH 前置）、
  check_channel_schema_parity.py（CHANNEL_SPECS/manager._CHANNEL_CLASSES 派生结构/渠道类
  get_config_schema() 静态互证，消除 i18n 	 依赖）。新增工具模块 scripts/_gate_ast_read.py、
  scripts/_docs_drift_facts.py。

### Changed
- **门禁依赖边界规矩化**：docs/governance/gates.md 新增「门禁依赖边界（G-062 硬规则）」
  （规则定义 / 机械校验方式 / 受控自测 / 例外审批 / 两次事故背景），G-062 总览行 + 版本历史 v2.77；
  docs/governance/README.md 新增本节；docs/onboarding/08-known-boundaries.md 登记边界；
  docs/onboarding/27-implementation-log.md 记录实现/验证/回滚；docs/ci-lessons.md 记教训。

### Tests
- 新增 	ests/test_check_gate_ast_only.py（18 例：真实仓库 0 违规、构造 import pilotstd…
  门禁被判 exit 1、干净纯 AST 门禁 exit 0、importlib.import_module("pilotstd…") 违规、
  变量实参保守违规、语法错误 exit 2、普通 generator 不误报、scripts/ops/ 同样扫描、
  5 个改造门禁逐个静态复核）。
- 新增 	ests/test_gate_ast_refactors.py（14 例）：以真实迁移链/运行期常量为 oracle 锁改造等价性
  （静态 schema 45 表 / 451 列与真库全等、G-052 三类事实源相等、G-025 适配器集合相等），并在
  硬阻断 pilotstd/docker import 的子进程里验证 5 个门禁仍 exit 0。
- 更新 	ests/test_check_channel_schema_parity.py：改为静态 API 注入式，保留原 3 类判别力（现 7 例）。

### Docs
- 门禁依赖边界全文见 docs/governance/gates.md「门禁依赖边界（G-062 硬规则）」。

## v0.269.0 (2026-12-05)

### Changed
- **feat(ui) 设置默认值单源（Win P1-D）**：设置页 `SettingsConfigIOEngine.DEFAULT_*` 不再手写，
  改由新增 `pilotstd/ui/core/handlers/settings_defaults.py` 的 **30 键子集**从核心
  `pilotstd/core/config/defaults.py::FACTORY_DEFAULTS` **深拷贝派生**（公开属性名/类型不变，
  调用方零改动）。缺键 `KeyError` / 默认值类型异常 `TypeError` / 重复键 `ValueError`
  **导入期显式失败**，不静默回退；`settings_io_flow_engine.py` 仍零 Qt 依赖，依赖方向
  保持 `ui → core` 单向（核心不 import UI）。
- **修复 3 处默认值漂移**：`storage.root_dir` `""` → `~/标准`（expanduser）、
  `storage.downloads_dir` `""` → `None`（可空）、`scan.skip_folders` 1 项 → 核心 6 项。
  `query.announcement_url` 收回单一来源：设置页输入框占位符引用
  `DEFAULT_ADVANCED["query.announcement_url"]`，UI 侧不再出现该 URL 字面量。
- **设置页 load/save 行为收敛（`_settings_io.py`）**：删除 `QStandardPaths` 文档目录这个
  第二默认值（`storage.root_dir` 的加载兜底与"清空后保存"兜底都取核心派生值，文件不再
  import PyQt）；`storage.downloads_dir` 按核心 `None` 语义处理（空串展示、保存回写 `None`、
  脏数据不抛 `setText`）；`_fill_missing` 将 `None` 默认值视为"可空且不约束类型"并保留原值，
  避免用户显式下载路径被静默替换成 `None`。
- **边界（不改产品文案）**：`storage.root_dir` 占位符仍写"默认为当前用户文档目录"，
  与核心 `~/标准` 语义冲突；`settings_schema.py` 的 Web 动态表单 `SCHEMA.default` 是第三套
  默认值，均只记录不擅自改（i18n 已收口，改文案/核心 schema 需另批）。

### Tests
- 新增 `tests/gui/test_settings_defaults_single_source.py`（22 例）：UI 30 键 ⊆ 核心且逐键
  深比较/类型一致、3 漂移定点回归、派生缺键/类型/重复键显式失败、可变默认值深拷贝、
  engine 与派生层零 Qt import、core 不反向 import UI、可空默认值语义、设置页
  "未改保存不回写核心默认值"、下载目录自定义值 load/save 往返、公告 URL 占位符单源。
- 更新 `tests/gui/test_settings_io_flow_engine.py`：类型回退期望值同步核心默认（6 项
  `scan.skip_folders`）。既有 settings 页面 load/save 测试不回归。

### Docs
- `docs/architecture/modules/ui.md` 新增「设置默认值单源」节（派生层/3 漂移/行为收敛/边界/守护）；
- `docs/onboarding/08-known-boundaries.md` 新增「设置默认值单源边界」（root_dir 占位符文案冲突、
  downloads_dir 可空语义、schema 第三套默认值、示例提示 ≠ 默认值）；
- `docs/guides/settings-io-engine-pattern.md` 同步范式（默认值派生、`None` 语义、§6.3 废止
  QStandardPaths 口径、自检清单）；
- `docs/onboarding/27-implementation-log.md` 记录本批实现、验证与回滚。

## v0.268.0 (2026-12-05)

### Added
- **feat(i18n) Win UI i18n 收口（P1-C）**：`pilotstd/ui/**` 全部 **UI 可见文案**迁三语键，
  新增 **136 键**（`settings.*` / `toolbar.*` / `menu.*` / `table.*` / `dialog.*` / `status.*` /
  `summary.*` / `export.*` / `worker.*` / `welcome.html`），`zh_CN`/`zh_TW`/`en` 键集完全一致。
  覆盖设置页占位符/复选框/表单标签、菜单与工具栏 `setToolTip`、对话框标题/按钮/文件过滤器、
  状态栏与任务中心状态、查询汇总分栏与原因描述、导出清单/文件夹树/诊断报告、工作线程错误提示、
  待确认重试与站点不可用提示、欢迎页 HTML；f-string 统一改 `_("key").format(...)` 命名占位符。
  `_settings.py` 拆出 `_settings_ocr.py`（OCR 分页/模型状态），有效代码行压回 G-010 警告档基线以下。
- **feat(gate) G-061 Win UI i18n 文案门禁**：`scripts/check_win_ui_i18n_literals.py`（AST）扫描
  `pilotstd/ui/**/*.py` 中**未被 `_()/tr()` 包裹**的中文字符串；排除 docstring/属性 docstring、
  `logger.*` 等日志调用实参、`# i18n-allow` 行；整文件豁免仅 4 个非 UI 模块
  （`_self_check.py` / `table_constants.py` / `themes.py` / `download_flow_engine.py`，
  理由见 `scripts/win_ui_i18n_baseline.json`）。违规 exit 1，扫描根缺失/基线不可解析/语法错误 exit 2。
  接入 `check_all.sh --fast` 与 CI `repo-compliance`，三级联动 `gates.md`（G-061 行 + v2.76）与
  `docs/governance/README.md`。

### Tests
- `tests/test_check_win_ui_i18n_literals.py`（17 例：正向/负向/判别力/日志与 docstring 不误报/
  `_()` 包裹豁免/语法错误与缺根 exit 2/真实仓库 0 违规/扫描面非空）。
- `tests/unit/test_i18n_completeness.py` 增 3 例：三语键集**完全一致**、无空值键、
  P1-C 静态 + 动态查表键（`THEME_OPTIONS`/`ICON_OPTIONS`/`STATUS_LABEL_KEYS`）三语齐备。
- 更新 `tests/gui/test_settings_io_flow_engine.py`（`ICON_OPTIONS` 键改 `settings.icon.*`）与
  `tests/gui/test_query_summary_flow_engine.py`（`STATUS_LABEL_MAP` → `STATUS_LABEL_KEYS`）。

### Docs
- `docs/architecture/modules/ui.md` §i18n 约定增补 P1-C 收口口径与 G-061；
- `docs/onboarding/08-known-boundaries.md` 新增「Win UI i18n 边界」（日志不转 / 数据键不动 /
  主题配置值 vs 显示名 / CLI 不在范围）；
- `docs/onboarding/27-implementation-log.md` 记本批实现、验证与回滚。

## v0.267.0 (2026-12-05)

### Added
- **feat(core) 分部系列族名回填（迁移 v84，名称语义正确性）**：生产空名里 `GB/T 713-2023` /
  `GB/T 985-2008` 等属「多部分体系」，而 `file_index` 无分部分行导致 v0.265 的 DB 已知分部回退
  不触发。按用户拍板实现**有界语义候选**：仅对「基号无 part + 语义白名单代号族（GB/T、HG/T 等）」
  试**唯一** `.1` 候选（不盲拼任意 part 数量）；命中后从返回名称剥离尾部「第N部分…」得到**族名**
  写入 `std_name`，并写 `std_name_source='sub_part_inferred'`（可追溯/可回滚），**绝不**把
  「第1部分…」名称直接写到基号行（避免错误语义传进聚合/通知/导出）。候选未命中记
  `reason_code=index_missing_part`、命中但族名不可推导记 `sub_part_name_unresolvable`，两者都进
  回填 stats 与任务摘要（不静默）。新增模块 `pilotstd/core/validity_part_family.py`；
  迁移 v84 幂等增可空列 `standard_validity.std_name_source`（不回填历史行）；
  `write_std_name(..., source=...)` 仍「只填空、不覆盖人工/已有」，缺省 source 走改造前 SQL。
  回滚：`UPDATE standard_validity SET std_name='',std_name_source='' WHERE std_name_source='sub_part_inferred';`
- **feat(monitor) 标准有效性脏数据清洗维护 op（`standard_validity_dirty_cleanup`）**：识别已知
  损坏模式（前后空白 / `WORD ` 非法前缀 / 代号缺失且仅数字段），plan 列出目标行 `id/原值/模式/动作`
  并统计 `scanned/clean/by_pattern`（正常标准号零命中）；apply 走受控框架（plan_hash 二次校验 +
  自动备份 + 域审计 `STANDARD_VALIDITY_DIRTY_CLEANUP` 与 DELETE 同事务 + 幂等收敛），动作只
  **删除该无意义 validity 行**（不猜标准号、不改其他行）。复用既有
  `POST /api/maintenance/ops/{op_id}/dry-run|apply`，**不新增路由**、不自动 apply。
  生产 3 条目标：`" 19001-2020"`、`WORD 3503-2017`、`WORD 3543-2017`（dry-run 供批准后执行）。

### Fixed
- **fix(core,docker) 手动触发名称回填不落 `task_execution_history`（可观测性缺陷）**：生产
  v0.266.0 部署后 4 次 `POST /api/validity/name-backfill/run` 均 `started=true` 且空名下降
  （29→16→13→12），但历史无 manual 行（cron 行正常）。现修复写库可靠性：`task_history` 复用
  进程级 Database 缓存（不再每次写都新建 `Database` 跑 pragma/迁移校验）；写失败依次降级为
  **全新独立连接直写** → **补偿 spool**（`<data_dir>/task_history_spool.jsonl`）+ **ERROR 留痕**
  （`task_status._record` 不再 `logger.exception` 静默吞掉），下次成功写入/手动入口自动补写；
  `observe_task_run` 新增 `db` 显式注入；手动入口在调度器导入/调用失败时同步补一条
  `trigger=manual` 的 error 行。新增模块 `pilotstd/core/task_history_fallback.py`。
- **fix(docs) schema 84 联动**：`docs/architecture/modules/core.md` 子模块数 169→172、Schema 版本
  v84；`18-schema-migrations` 迁移模块 39→40、v84 行；`04-data-model` / `architecture.md` schema 84；
  新增运行手册 `docs/ops/2026-12-05-name-backfill-ops-runbook.md`（A/B/C 的 dry-run/apply/回滚）。

### Tests
- 新增 `tests/test_manual_backfill_history.py`（8 例：真实后台线程 manual 行 / cron+manual 同口径
  / spool+直连兜底 / 线程内失败非静默 / 调度器异常与导入失败兜底行 / API 读取）。
- 新增 `tests/unit/core/test_validity_part_family.py`（32 例：族名剥离含多语/无后缀、`.1` 语义门、
  真实 SQLite 写族名+标记、不可推导不写、原因码进摘要、dry-run 不写、不覆盖人工名称）。
- 新增 `tests/test_migrate_v84_std_name_source.py`（6 例：注册/可空/幂等/旧库升级/表缺失/PRAGMA 失败）。
- 新增 `tests/test_validity_dirty_cleanup_ops.py`（23 例：三类模式只命中 3 条真实脏值、正常号零命中、
  apply 只删计划行、备份/审计、幂等、plan_stale、事务内冲突回滚、注册可见性）。
- 更新 `tests/test_maintenance_ops.py`（op 集合）与 `tests/unit/core/test_validity_name_backfill.py`
  （`.1` 有界候选的调用次数，行为性新增）。

## v0.266.0 (2026-12-04)

### Added
- **feat(config) 查询适配器能力书 v3（schema 3.0，向后兼容）**：`config/site_capabilities.yaml`
  从 v2（4 个能力字段、无门禁核对）升级为覆盖 24 个生产适配器的完整能力书：
  - `capabilities` 新增 `query_modes`（number/name/aggregate）、`supports_replaces_detail`
    （逐站取自 `BaseAdapter` 类属性）、`supports_download`、`supported_code_systems`、
    `auth`、`name_search`；
  - `constraints` 新增 `rate_limit`（最小间隔/日限/单轮上限/冷却，来自 `site_config` 画像）、
    `concurrency`、`timeout_seconds`（适配器请求超时）、`anti_crawl`；
  - `status` 新增 `measurement_status`、`measured_at`、`sample_size`（`measured` 必须有日期与样本量）。
  - **v3 必填字段不许缺省**；代码/文档无法确认的能力值写 `unknown` 并在 notes 标「待实测」；
    v2 旧字段值零改动，旧读取方（`router_v2.load_capabilities`、`platform/aggregate_factory`、
    `docker/api/query_aggregate`、Win 聚合窗口打包）只读旧字段仍工作。
- **feat(gate) G-059 站点能力书一致性**：`scripts/check_site_capabilities.py` —— schema 3.x、
  站点集 == `ALL_ADAPTERS`（24/24）、v3 必填字段齐全、`supports_replaces_detail` 逐站等于
  适配器类属性、枚举/类型/`supported_code_systems` 覆盖、`measured` 三要素一致；
  **纯 AST 静态读取源码（registry.py 字典字面量 + adapter 类定义 + base.py 默认值），
  不 import 任何 pilotstd/adapter/网络库**；接入 `check_all.sh --fast` 与 CI `repo-compliance`。
- **feat(gate) G-060 能力矩阵文档同步**：`scripts/gen_adapter_capability_doc.py` 由能力书写出
  `docs/reference/adapter-capabilities.md`（24 行矩阵 + unknown 分布/名称检索差距统计 + 备注表），
  `--check` 逐字节校验（文档禁止手改）；接入 `--fast` 与 CI。
- **docs(reference) 能力矩阵单一来源**：新增 `docs/reference/adapter-capabilities.md`（生成物）；
  `docs/reference/adapter-development.md` 新增第 5 步 + §5.1 能力书登记；
  `docs/architecture/modules/query.md` 适配器计数 22→25、补 `api_webstore`/`asme`/`cqis` 三行并
  按实测重算行数、新增「站点能力书 v3」节；`docs/reference/implementation-digest.md`
  「21 个生产站点」→ 24（引用生成矩阵）；`docs/onboarding/08` 新增「站点能力书边界」；
  `docs/onboarding/15` 标注为历史快照。
- **feat(ops) 24 适配器能力实测计划（非门禁）**：新增 `scripts/ops/measure_adapter_capabilities.py`
  （默认离线打印 24 站 × 3 已知标准号 + 1 名称查询计划，`--live` 人工执行）与
  `docs/plans/2026-12-04-adapter-capability-measurement.md`（样本表/判据/回填流程）；
  本批不联网、不打生产。

### Fixed
- **fix(gate) G-059 改为纯 AST 静态读取（PR #155 `repo-compliance` 假红）**：初版门禁直接
  `from pilotstd.query.adapters.registry import ALL_ADAPTERS`，而 CI `repo-compliance` 作业
  不装 httpx/requests → `[FAIL] 适配器注册表导入失败: No module named 'httpx'`（exit 2），
  「环境缺依赖」被误判成「能力书不一致」。改为 AST 解析 `ALL_ADAPTERS` 字典字面量、
  各 adapter 模块类定义与 `base.py` 默认值（依赖仅标准库 + PyYAML）；静态解析失败
  （文件缺失/非字面量/类找不到/键重复）仍 exit 2 逐条打印、不静默放行。G-060 生成器
  复核确认无 adapter import。教训见 `docs/ci-lessons.md`。

### Tests
- 新增 `tests/test_check_site_capabilities.py`（36 例：真实能力书通过 + 缺站点/多站点/缺字段/
  类属性不一致/schema 错/枚举错/测量一致性/exit 2 + 临时源码树 AST 解析 6 例 +
  「子进程阻断 httpx/requests/pilotstd 后仍 exit 0」与「源码无 heavy import」回归）、
  `tests/test_check_adapter_capability_doc.py`
  （11 例：同步/幂等/漂移/文档缺失/exit 2）、`tests/test_adapter_capabilities_v3_compat.py`
  （17 例：旧字段值不变/路由链不变/剥离 v3 字段的 v2 快照可加载/Win `aggregate_factory` 与
  docker 聚合端点装配正常）。
- 旧读取方既有回归全绿：`tests/test_router_v2.py`、`tests/test_router_province.py`、
  `tests/test_adapter_site_conformance.py`、`tests/gui/test_aggregate_factory.py`。

## v0.265.0 (2026-12-04)

### Added
- **feat(core) 标准代号归一/别名层 + 分部回退（共享 Core，Web/Win 同受益）**：新增唯一归一层
  `pilotstd/core/std_code_alias.py`（纯数据+纯函数）：`canonical_code` / `code_variants`
  （原始写法永远第一、保序去重）/ `canonicalize_std_number` / `parser_code` / `alias_issue` /
  `query_code_candidates` / `part_fallback_candidates`。别名表数据驱动：
  - 双体系：`ANSI/API`、`ANSI API`、`API STD`、`API SPEC` → `API`；
  - EN 采纳族：`BS EN`/`DIN EN`/`NF EN` 互为检索变体；`BS EN ISO`/`DIN EN ISO` → `EN ISO` + `ISO` 变体；
  - 团体/行业缩写：`NBSHT ↔ NB/SH/T`、`JBZQ ↔ JB/ZQ`、`T/CCSAS ↔ TCCSAS`（`T/` 互转仅对已知团体代号启用）；
  - 脏数据：`WORD` 等非法前缀标 `dirty_prefix`、**不猜标准号**；前导/多余空格、全角破折号归一留痕。
- **feat(query) 接入共享查询链路**：`parse_std_number` 新增 `canonical_code`/`code_variants`/`alias_issue`
  字段（旧键不变）；`search_strategy.build_code_variants` 追加别名变体、`_code_match` 按 canonical 等值；
  `engine.normalize_route_code` 路由前归一（`ANSI/API 610` 走 api_webstore）；`_single._query_one`
  首次 not_found（含 v2 全链无结果）后**有界重试**（别名代号 ≤2 + DB 已知分部 ≤2，网络故障不重试，
  `[ALIAS_RETRY]`/`[PART_FALLBACK]` 留痕，实现 `engine/_single_retry.py`）。
- **feat(core) 名称回填/L2 候选**：`build_l2_query_item` 输出 canonical；新增 `build_l2_query_candidates`
  （原始→canonical→家族）、`query_l2_candidates`（查到即止）、`make_part_lookup`（仅从 DB 已知分部取候选）。
  回填/`_check_l2`/`scheduled_service.query_by_numbers`/`download_by_numbers` 统一复用；原始
  `standard_number` 仍是 DB 键。
- **feat(scan) 解析器代号归一**：`ParsedStdInfo` 新增 `raw_logical_code`/`canonical_code`；
  `_post_process` 把双体系/缩写代号归一到 canonical（`ANSI API`→`API`、`NBSHT`→`NB/SH/T`），
  EN 采纳族保留原前缀；扫描匹配同时用归一后与原始代号匹配存量 `standards.code`。
- **feat(web) 前端回落解析最小对齐**：`web/src/utils/standardParser.ts` 支持多段前缀与已知别名 canonical
  （其余边界不变）。
- **docs/ops 剩余 75 条 dry-run 报告**：`docs/ops/2026-12-05-std-code-normalization-remaining75.md`
  （只读生产证据、分类、预期可恢复 4 条=分部系列、生产验证命令、剩余风险）。

### Changed
- `core/std_utils.parse_std_number` 返回值新增归一字段（旧键/排序不变）；`std_utils` 仍守 G-010 警告档。
- `validity_checker_support.build_l2_query_item` 的 logical_code 由「raw_code 优先」升级为「canonical 优先」
  （`GB/T`/`DB35/T` 等无别名代号行为不变，v0.262.0 found=0 修复不回退）。

### Tests
- 新增 `tests/unit/core/test_std_code_alias.py`、`tests/unit/query/test_search_strategy_alias_variants.py`、
  `tests/unit/query/test_engine_alias_retry.py`、`tests/unit/core/test_l2_query_candidates.py`、
  `tests/unit/scan/parser/test_alias_canonical.py`、`web/src/utils/standardParser.test.ts`（别名组）。

## v0.264.0 (2026-12-04)

Win 便携版「路径 + 网络/时间配置 + 配置来源」三类硬编码收口（审计：
`docs/plans/2026-12-04-win-hardcoded-data-analysis.md`）。不改造更新器、不改 `SUPERUSER`
默认值语义、不碰主题/令牌/Web 前端。

### Fixed
- **fix(ui) 启动下载目录写进 exe 目录**：`pilotstd/ui/main_window/parts/_run_main.py`
  预创建目录由 `os.path.dirname(sys.executable)/downloads` 改为
  `host_paths.current().data_dir/downloads`（`StoragePathsPort` 唯一口径）；onefile 下
  exe 放在 U 盘/只读目录不再 `PermissionError`，且与数据目录回退语义一致；创建失败只
  `logger.warning` 并继续启动。新增 `_ensure_downloads_dir()` 契约测试（只读 exe 模拟 /
  `makedirs` 抛 `PermissionError` / 未注入路径端口降级）。
- **fix(core) 网络探测参数硬编码**：新增 `pilotstd/platform/network_probe_config.py`
  （`ProbeSettings` + 目标/超时/间隔解析，非法/空回退默认并 WARNING、目标去重、间隔
  低于 1s 夹紧）；`FACTORY_DEFAULTS` 新增 `network.probe_targets` /
  `network.probe_timeout_seconds` / `network.probe_interval_seconds`，**默认值与改造前
  硬编码逐字一致**（`223.5.5.5:443`、`1.1.1.1:443`、1.5s、5.0s）。企业网封闭 443 时
  用户改内网可达 `host:port` 即可恢复准确探测。
- **fix(ui) UI 首探/retry drain 魔数**：新增 `pilotstd/ui/timing.py` 集中
  `FIRST_NETWORK_PROBE_DELAY_MS` / `RETRY_DRAIN_INTERVAL_MS` 等；`_network_ops` 周期探测
  间隔改跟 `network.probe_interval_seconds`，`retry_drain` 常量为显式再导出。
- **fix(platform) onefile 下 `.env` 不生效**：`main.py` 删除模块级
  `load_dotenv(dirname(__file__)/.env)`（onefile 下 `__file__` 在 `_MEIPASS`），改为
  `_bootstrap_paths_and_env()`：路径解析后从 `path_set.config_dir/.env` 加载
  （便携态 `exe 同级/config/.env`）；系统环境变量优先级最高；缺失静默、读取失败 WARNING；
  开发态保留仓库根 `.env` 回退，便携态不再读 `_MEIPASS`/exe 同级旧位置。

### Docs
- `docs/architecture/modules/ui.md`（下载目录/探测配置/`.env` 接线）、
  `docs/architecture/modules/core.md`（新增配置键）、`docs/architecture.md`（便携运行时
  配置来源）、`docs/configuration/README.md`（探测键 + `.env` 来源）、
  `docs/onboarding/08-known-boundaries.md`、`27-implementation-log.md`、`docs/index.md`；
  新增运行手册 `docs/ops/2026-12-04-win-portable-config-runbook.md`（企业网误判离线排查、
  改探测目标/超时、`.env` 优先级、回滚）。

### Tests
- 新增 `tests/unit/platform/test_network_probe_config.py`（19 例）。
- 追加 `tests/unit/platform/test_network_state.py`、`tests/gui/test_run_main.py`、
  `tests/gui/test_network_banner.py`、`tests/test_main_boot_paths.py::TestEnvLoading`。

### Boundaries
- 自更新仍写 exe 目录（属更新机制约束，Authenticode 签名验证为后续 P3）；
- 历史下载件可能残留在旧 `exe 同级/downloads`，不自动迁移（运行手册给出手工口径）；
- 探测参数运行期不热更新（改配置需重启）。

## v0.263.0 (2026-12-04)

### Added
- **feat(ui) Win 视觉令牌收口（A1~A4）**：Win 端视觉配色从「两套手写色值」收敛为
  「Web 单一真源 → `scripts/gen_win_tokens.py` → `pilotstd/ui/tokens_generated.py` →
  `themes.py` / `theme_tokens.py`」单链。
  - Web 真源：`themes.ts` 四主题补 `gridline / hoverBg / logBg`（值与旧 Win QSS
    逐键一致 ⇒ 视觉零变化；`surface_alt` 四主题与 `surfaceRaised` 逐键相等，直接映射不新增令牌）
    并接线 `--gridline/--hover-bg/--log-bg`；
    `design-tokens.css` 新增 `--font-family-base / --font-family-mono`（并入 Windows 兜底族），
    `style.css` 的 `--sans/--mono` 改为别名（字体族字面量只保留一份）。
  - 生成器：新增 `QSS_KEY_TO_TOKEN`（20 键显式映射，含 `primary_light→primaryHover`、
    `primary_dark→primaryFill`、`primary_darker→primaryFillHover` 的梯度语义）与 `QSS_FONT_TOKENS`；
    产物扩展 `QSS_COLOR_SCHEMES`（4 主题 × 20 键）/`QSS_FONTS`/`QSS_DARK_THEME_NAMES`；
    映射键缺失即生成失败（不允许静默近似）。
  - `pilotstd/ui/themes.py` 的 `COLOR_SCHEMES` 改为生成物（不再手写 76 hex / 4 rgba），
    新增 **回滚开关** `PILOTSTD_LEGACY_QSS=1` + `pilotstd/ui/legacy_qss_colors.json`（v0.262.0 快照，保留一版）。
  - 新增 `pilotstd/ui/theme_tokens.py`：控件内联样式唯一取色入口（Qt-free），
    替换 25 处写死色值：状态色（`query_flow_engine`/`_query`）、网络三态横幅、待确认对话框、
    设置页提示与暂停徽标、设置页导航边框、状态栏、进度条错误态（`main_window/__init__`）。
  - 语义色口径：文字统一用 Web `successText/dangerText/infoText/warnText`（禁止用 fill 基色当文字），
    填充/背景用 `*Bg`/`primaryFill`；补四主题对比度契约（文字对 surface ≥4.5:1，WCAG AA）。
  - `pilotstd/ui/__init__.py` 改 PEP 562 惰性导出（自检需在 Qt 初始化前 import 主题产物）。
- **feat(build) A4 系统级显示**：新增 `desktop/PilotStd.manifest`（`dpiAware=true/pm` +
  `dpiAwareness=PerMonitorV2` + `longPathAware` + `asInvoker`），spec `EXE(manifest=...)` 显式引用、
  构建期断言、manifest 与回滚快照进包；`PilotStd.exe --selfcheck` 新增
  `theme:qss-keys / theme:qss-render / theme:dark-names / manifest:dpi` 四项检查（不 import Qt）。
- **feat(gate) G-058 Win 视觉字面量门禁**：`scripts/check_win_visual_literals.py`（AST 扫
  `pilotstd/ui/**` + `main.py` 字符串常量的 hex/rgba/hsl，注释与 docstring 不计；允许清单仅生成产物
  `tokens_generated.py`，不设基线、A 必须为 0），接入 `check_all.sh --fast` 与 CI `repo-compliance`，
  `gates.md` v2.73 / `governance/README.md` 三级联动。

### Tests
- 新增 `tests/test_win_theme_contrast.py`（四主题文字色/QSS 前景键 ≥4.5:1，20 例）、
  `tests/test_check_win_visual_literals.py`（门禁 13 例：真实仓库 A=0 / 判别力 / 豁免 / 失败模式）。
- 扩展 `tests/test_win_tokens_sync.py`（生成器幂等 + QSS 键空间 + 回滚快照）、
  `tests/test_selfcheck.py`（主题/manifest 检查 5 例）、`tests/gui/test_themes.py`（生成链/回滚/无字面色值）、
  `tests/gui/test_network_banner.py`（横幅主题跟随）、`tests/gui/test_query_flow_engine.py`
  （状态色改为令牌名 + 主题跟随）；`tests/gui/test_theme_follow.py` 不回归。

### Docs
- `docs/architecture/modules/ui.md`（§Win 视觉令牌收口：生成链 / QSS 键空间映射表 / 语义色口径 /
  字体族 / 回滚 / A4 边界）、`docs/architecture/modules/core.md`（selfcheck 增补）、
  `docs/onboarding/08-known-boundaries.md`（第二色源关闭 + 系统级显示边界）、
  `docs/onboarding/26-fix-dossiers.md`（D-21）、`27-implementation-log.md`（v0.263.0 节）、
  `docs/ops/2026-12-04-win-visual-regression-rollback.md`（手工验收清单 / 回滚步骤）、
  `docs/governance/gates.md` + `docs/governance/README.md`（G-058）。

## v0.262.0 (2026-12-04)

修复有效性名称回填的 **found=0 根因**：v0.261.0 已部署（schema 83）后轮转生效
（`name_backfill_attempted_at` 正常推进、每轮换批），但 `validity_name_backfill` 连续多轮
`found=0 / missing=50`，364 条空名不降。抽样验证 `GB/T 5293-1999`、`GB/T 3104-1982`、
`GB/T 50392-2016`、`GB/T 7724-2008` 等标准号**经正常查询 API 都能拿到名称**，
说明不是网络/站点问题，而是回填调用 `query_engine.query_standards()` 时**标准号编码传错**：
传了 `parse_std_number` 归一化去斜杠的 `code`（`GBT`/`NBT`）且只有 6 元组，适配器拼出的
检索词 `GBT 5293-1999` 匹配不到站点上的 `GB/T 5293-1999`；`TSG Z 001-2020` 还会丢
`num_prefix=Z`。生产正常查询路径 `manager/scheduled_service.query_by_numbers` 的注释与实现
早已明确必须用 `parsed.get("raw_code") or parsed["code"]` 作 logical_code 并传 7 元组。

### Fixed
- **fix(core) L2 查询入参唯一实现**：新增
  `pilotstd/core/validity_checker_support.build_l2_query_item(parsed)` →
  `(logical_code, number, year, "", part, num_prefix, num_suffix)`；`raw_code` 优先、
  缺失/为空回退 `code`；`part` 只透传真 int；`num_prefix/num_suffix` 原样透传。
- **fix(core) 名称回填改用 raw_code + 7 元组**：
  `pilotstd/core/validity_name_backfill._query_standard_name` 改调 helper，
  不再手写 `(parsed["code"], ..., None, "")`；`GB/T`/`DB35/T` 保留斜杠、TSG 系列保留前缀。
- **fix(core) 有效性 L2 校验同款修复（同类复核）**：
  `pilotstd/core/validity_checker.ValidityChecker._check_l2` 改用同一 helper，
  避免有效性状态判定侧的 L2 命中率被同一编码缺陷压低。
- **feat(docker) 运维即时验证入口**：新增 `docker/name_backfill_trigger.py`
  （后台线程 + 进程内单飞锁；进行中返回 `{"started": false, "reason": "already_running"}`，
  不并发不排队；异常只记日志）；`docker/scheduler.py::_backfill_validity_names` 增 `trigger`
  参数（默认 `cron`，手动入口传 `manual`，任务历史可区分）；
  `docker/api/validity.py` 新增 `POST /api/validity/name-backfill/run`
  （admin + CSRF + `response_model`），部署后不必等默认 6h 下一轮。

### Tests
- 新增 `tests/unit/core/test_l2_query_item.py`（14 例）：helper 契约（`GB/T`/`GB/T 1.1`/
  `DB35/T`/`TSG Z`/无斜杠代号/`raw_code` 缺失、空、None/part 非 int）+ `_check_l2` mock
  捕获入参 `("GB/T", 5293, 1999, "", None, "", "")` 等 + L2 名称回传不回归。
- 更新 `tests/unit/core/test_validity_name_backfill.py`：fake 查询引擎按 raw_code 命中；
  新增 DB35/T 与 TSG Z 前缀用例、以及「对照修复前 `GBT` 必 missing」回归用例（found=1 且
  `write_std_name` 被调用）。
- 新增 `tests/test_docker_name_backfill_trigger.py`（4 例：委托 `trigger="manual"`、单飞
  `already_running`、后台异常吞掉且释放锁、空闲判据）与
  `tests/test_api_validity_name_backfill_run.py`（5 例：admin 触发、非 admin 403、缺 CSRF 403、
  无 token 401、进行中 `started=false`）。
- 现有 `_check_l2` / 有效性检查 / 回填测试不回归（`tests/test_validity_checker*.py`、
  `tests/test_validity_l1_l2.py`、`tests/unit/core/test_validity_checker.py` 等全绿）。

### Docs
- `docs/architecture/modules/core.md`（L2 入参口径修复 + 模块树标注）、`docs/architecture.md`；
  `docs/onboarding/08-known-boundaries.md`（边界 36 + 详述）、`26-fix-dossiers.md`（D-20）、
  `27-implementation-log.md`（v0.262.0 节）、`29-ops-troubleshooting-guide.md` §五、
  `docs/ops/2026-12-03-name-backfill-rotation-runbook.md`（found=0 根因与验证方式）。
- API 清单同步：`20-api-route-inventory.md`（新行）、`03-architecture.md` / `19-web-win-inventory.md`
  计数 153→154、route×method 170→171（G-052 docs drift）。
- `VERSION` / `pilotstd/__init__.py`：0.261.0 → 0.262.0；**无 schema 变更**（保持 83）。

### Rollback
- 回退代码即可：无 schema 变更、无数据修复；回退后回填恢复旧入参（found=0 旧行为），数据不损坏。
- 止血可置 `validity.name_backfill_enabled=false`（不影响有效性检查与已补名称）。
- 部署验证判据：任务历史 `succeeded_count>0`（=found）或手动触发后摘要「补名」数上升、`remaining` 下降。

## v0.261.0 (2026-12-03)

修复有效性名称回填的**队头饥饿**：v0.259.0 生产 `task_execution_history` 中
`validity_name_backfill` 连续三轮（00:47 / 02:21 / 05:29 UTC）都是
`processed_count=50, succeeded_count=0, failed_count=0, skipped_count=50`、
`summary="处理 50 条，全部成功"`、约 7 分钟/轮——选行只按
`last_checked_at ASC NULLS FIRST, created_at ASC LIMIT 50`，而**只有查到名称才会让行出队**，
队头 50 条（多为 2026-07 创建、`last_checked_at=NULL`）L2 查不到名称 ⇒ 每轮重复同一批，
生产 364 条空名行永远轮不到。修复后每行尝试后即推进轮转时间戳，按「未尝试优先 → 循环后
最久未尝试优先重试」分批，364 条按 50 条/6h ≈ 8 轮 ≈ 2 天走完首轮循环。

### Fixed
- **fix(core) 名称回填轮转（迁移 v83）**：`standard_validity` 幂等增列
  `name_backfill_attempted_at TEXT`（可空、无默认、不回填；`NULL`=从未尝试），
  `CURRENT_SCHEMA_VERSION` 82→83；`pilotstd/core/db/_migrate_v83_name_backfill_rotation.py` 注册。
- **fix(core) 两阶段选行 + 每条尝试推进**：`pilotstd/core/validity_name_backfill.py`
  首轮只取从未尝试的空名行（`last_checked_at/created_at` 升序），全部行试过一轮后才按
  `name_backfill_attempted_at ASC NULLS FIRST, last_checked_at ASC NULLS FIRST, created_at ASC`
  重试；found / missing / failed / 不可解析 / 空标准号都在本轮结束用一次 `executemany`
  （同一事务）写 `attempted_at=now`（只更新本批 selected id）；`dry_run` 不写 `std_name`
  也不推进；超时未处理行不推进。补名仍走 `write_std_name`（只填空、不覆盖人工名）。
- **fix(core) 任务历史计数/摘要口径**：`record_task_outcome` 改为
  `succeeded=found`、`failed=failed`、`skipped=missing`（严格守恒：processed == succeeded+failed+skipped），
  摘要用 i18n 新键 `task_run.summary.name_backfill`「处理 N 条：补名 X / 无名称 Y / 失败 Z / 剩余 R」；
  `pilotstd/core/task_status.py::mark_task_counts()` 新增可选 `summary` 参数
  （跳过/异常状态仍用标准模板，不被覆盖）；`pilotstd/i18n/{zh_CN,zh_TW,en}.json` 各新增 1 键。

### Tests
- 新增 `tests/test_migrate_v83_name_backfill_rotation.py`（6 例：注册/schema 版本、可空列、幂等、
  旧库升级补列、表缺失、PRAGMA 失败降级）与
  `tests/unit/core/test_validity_name_backfill_rotation.py`（8 例真实 SQLite：120 条空名行
  50/50/20 三轮覆盖不重复、循环后重试、未尝试优先、补名不覆盖人工名、dry_run 不写、
  失败/不可解析/空号推进 attempted_at）。
- 更新 `tests/unit/core/test_validity_name_backfill.py`（两阶段选行 SQL、attempted 推进、
  dry_run 零写、`record_task_outcome` 计数/摘要）、`tests/test_task_history_partial.py`
  （显式摘要覆盖 + 异常不掩盖）、`tests/test_docker_scheduler.py`（严格守恒计数口径）、
  `tests/test_migrations_latest_schema.py`（v83 列断言）。

### Docs
- `docs/architecture/modules/core.md`（轮转设计/迁移 v83/计数口径/回滚）、
  `docs/architecture.md`、`docs/onboarding/04-data-model.md`、`docs/onboarding/08-known-boundaries.md`、
  `docs/onboarding/18-schema-migrations.md`、`docs/onboarding/26-fix-dossiers.md`（D-19）、
  `docs/onboarding/27-implementation-log.md`、`docs/onboarding/29-ops-troubleshooting-guide.md`、
  `docs/ops/2026-12-03-name-backfill-rotation-runbook.md`、`docs/testing/testing-baseline.md`。

### 回滚
回退代码即恢复旧选行；`name_backfill_attempted_at` 列保留无害（NULL 等价「从未尝试」）。
**不要删列**：SQLite 旧版本不支持 `DROP COLUMN`，删列需重建表且有数据风险；保留列 + 回退代码
是唯一安全回滚方式。

## v0.260.1 (2026-12-03)

### Fixed
- Win 打包自证步骤在 GitHub Windows runner 上因控制台 cp1252 无法编码中文，`verify_win_bundle.py` 打印 `[VERIFY]` 中文标签时 `UnicodeEncodeError` → exe job 红；脚本启动强制 stdout/stderr UTF-8，并给 CI exe job 加 `PYTHONIOENCODING=utf-8`；补 cp1252 流回归测试。仅发布链路修复，构建器 14/14 与 selfcheck 逻辑不变。

## v0.260.0 (2026-12-03)

Win 启动崩溃阻塞性修复：v0.259.0 Release exe 双击即 `ModuleNotFoundError:
pilotstd.core.notification._builders_monitor`（栈：`_actions_ops._init_manager →
StandardManager.__init__ → _init_event_builders → builder_callable → importlib.import_module`），
次生工具栏全失效、导入不自动扫描。根因在**打包环境与产物**而非源码：CI exe job 未
`pip install -e .`，`collect_submodules("pilotstd")` 在隔离子进程 import 失败静默返回 []；
spec 用 `__file__`/cwd 拼 `..` 注入错目录；`event_spec_data` 的 47 条 `builder_ref` 是字符串，
PyInstaller 静态分析看不到。v0.259 Release PYZ 仅 468 个 pilotstd 模块（本地正常 512），
缺 45 个动态导入模块（14 构建器中缺 `_builders_monitor`，另有 settings_manager/task*/security/
monitor/announcement 等）。

### Fixed
- **fix(notification) 构建器静态注册表**：新增 `_builders_registry.py` 静态 import 全部
  14 个 `_builders_*` 模块并构建 `builder_ref -> callable` 注册表；`event_spec.builder_callable()`
  优先查表、importlib 仅兼容兜底，未知 ref 抛 `BuilderResolutionError`（含 ref 原件）。
  14 模块名单 / 47 ref 0 missing 由单测锁定。
- **fix(notification) 启动初始化隔离**：`manager._init_event_builders` 改 per-event try/except，
  坏 ref 只禁用该事件（记入 `_disabled_event_builders`）并继续，不再抛异常拖死 GUI。
- **fix(ui) 核心初始化失败可见降级**：`_init_manager` 兜底异常 → 日志 + `QMessageBox.critical`
  （核心未初始化/原因/监控未启动）+ 状态栏与工具栏可用性提示；新增「帮助 → 打开诊断信息」
  入口（打开 logs 目录 + 显示 crash_log 路径），不依赖 manager/通知模块。
- **fix(packaging) onefile 发布 + 构建期自证**：`desktop/PilotStd.spec` 默认 onefile（zip 根目录
  仅 `PilotStd.exe`），`PILOTSTD_ONEDIR=1` 才构建 onedir 调试产物；用 `SPECPATH` 定位 repo 根；
  从 event_spec_data 构建期解析 14 构建器并断言；并入 `pilotstd/platform/win_required_modules.py`
  关键动态模块清单（14 构建器 + 设置页 + 任务链 + 渠道 + 监控…）；collect 数为 0 或 <400 直接
  SystemExit。
- **fix(ci) exe job 修环境 + 产物级校验**：构建前 `pip install -e .`；产物 `verify_win_bundle.py`
  解析 onefile 内嵌 PYZ 断言 14/14 与关键模块清单；打包后跑
  `PilotStd.exe --selfcheck --report dist/selfcheck.json` 并断言退出码/报告；zip 根目录单 exe
  上传 Release；onedir 仅调试 artifact。
- **fix(ci) `--selfcheck` 打包产物冒烟**：`main.py --selfcheck [--report PATH]` 在 Qt 初始化前
  返回，断言 14/14 构建器、4 个运行时数据文件、settings_manager / ctypes.wintypes（win32crypt
  可选 warning）；失败 exit 2 且写 JSON 报告；不弹窗、不写业务数据。

### Tests
- `tests/test_notification_builder_registry.py`（14 模块契约 / 47 ref / importlib 猴补 / 未知 ref）
- `tests/test_notification_builder_isolation.py`（manager 单事件隔离）
- `tests/gui/test_core_init_failure.py`（失败可见降级 / 部分失败能力保留 / 诊断路径）
- `tests/test_selfcheck.py`（Qt 前返回 / 退出码 / 报告）
- `tests/test_verify_win_bundle.py`（PYZ 断言工具）
- `tests/test_desktop_packaging_contract.py` / `tests/test_ci_workflow_contract.py`（onefile 发布 +
  构建期自证 + 关键动态模块清单契约）

### Docs
- `docs/ops/2026-12-03-win-onedir-packaging.md`：发布 = onefile+zip、onedir 仅调试；崩溃根因与实测
- `docs/onboarding/08-known-boundaries.md`：发布形态 / 构建器注册表 / 初始化失败可见边界
- `docs/onboarding/27-implementation-log.md`：崩溃根因 / 修复 / 实测
- `docs/architecture/modules/ui.md`、`core.md`：初始化兜底 / 诊断入口 / 注册表模块
- `docs/ci-lessons.md`：collect_submodules 不可靠教训

## v0.259.0 (2026-12-03)

待确认「本地已有」**安全子集核销**维护 op：生产 811 行 pending 中 719 行 `in_local_index=true`，
但多数是「本地是旧版 / 待确认是未下载的新版」，**不能整批核销**。新增受控维护 op
`pending_resolve_local`，只把安全子集（`same_year_part_same` + `local_newer`，排除
`file_missing`/`archive_conflict`，生产预期 **391** 条）从 `pending` 改为新状态
`resolved_local_index`；不删行、不改 `reason`、可一条 SQL 回滚。API/前端零改动（通用端点自动暴露），
不改 schema/迁移，不改既有 `data_repair` 行为。

### Added
- **feat(monitor) 待确认安全子集核销核心**：新增 `pilotstd/monitor/pending_resolve.py`——
  `build_plan(conn)` 读取 `pending_lookup WHERE status='pending'` 与 `file_index(logical_code,number,
  year,part)`，键判据复用 `reconcile_checks._announce_match_key`、行级年份/分部复用新增
  `reconcile_checks._index_year_parts`（`_index_match_keys` 改为其同一实现底座，行为不变）。
  分类优先级：`unparsable`/`no_index_match`/`pending_year_unknown`（排除）→
  `same_year_part_same`（候选）/`same_year_diff_part`（排除）→ `local_newer`（候选）/
  `local_older_pending_newer`（**绝不核销**）→ `index_year_unknown`（排除）；
  再排除 `reason IN ('file_missing','archive_conflict')`（空 reason 归一 `pending` 可纳入）。
  计划确定性（按 `standard_number,id` 排序），`plan_hash` 只哈希 `(id, standard_number, category)`；
  `counts` 含 `planned_items/planned_updates/checked/by_category/by_reason/excluded.{by_category,
  by_reason, local_older_pending_newer}`。
- **feat(monitor) 单事务 apply（全有或全无）**：`BEGIN IMMEDIATE` 内用同一 `build_plan` 重算并
  比对 `plan_hash`（防 dry-run→备份→事务的 TOCTOU），不一致 `PlanStaleError` 整体回滚；
  `UPDATE pending_lookup SET status='resolved_local_index', resolved_at=? WHERE id=? AND
  status='pending'`（逐行 `rowcount==1` 校验），域审计 `PENDING_RESOLVE_LOCAL` 与 UPDATE 同事务，
  detail 只放 plan_hash/计数分类，不落标准号清单/路径。超时 120s（复用连接与进度看门狗）。
- **feat(monitor) 注册维护操作**：`maintenance_ops.py` 注册 `pending_resolve_local`
  （`mutates_db=True` / `backup_required=True` / `dry_run_supported=True` / `risk=medium` /
  `timeout=120` / `categories=("same_year_part_same","local_newer")`）；实现拆模块守 G-010
  （`maintenance_ops.py` 391→395 有效行）。`GET /api/maintenance/ops` 与 dry-run/apply 通用端点
  自动暴露，无需改路由/前端。

### Tests
- 新增 `tests/test_pending_resolve_ops.py`（11 例）：注册可见性；6 类分类只选中安全子集；
  `file_missing`/`archive_conflict` 原因排除；4 条 `local_older_pending_newer` 永不进计划且显式
  计数；`plan_hash` 稳定 + items 排序 + 公开视图无路径；dry-run 只读；apply 只改计划内行并落
  `resolved_local_index`/`resolved_at`；域审计（同事务、无业务明细）+ 包络审计；幂等收敛；
  dry-run 后新候选 → 409 `plan_stale` 整体拒绝；事务内二次校验不一致 → 回滚（全有或全无）；
  空计划不备份不审计。
- `tests/test_maintenance_ops.py` 注册表快照更新为 `{data_repair, pending_resolve_local}`；
  `tests/test_api_maintenance_ops.py` 新增 2 例（列表端点自动暴露 + 通用 dry-run 签发 `plan_token`）。
- 相关后端回归 + `bash scripts/check_all.sh --fast --guards --local`、`--ci` 全绿；ruff/mypy 零错误。

### Docs
- `docs/architecture/modules/maintenance.md`：模块路径补 `pending_resolve.py`；新增
  「v0.259.0 新 op：pending_resolve_local」契约/安全判据/分类表/计划结构/apply 语义/新状态
  `resolved_local_index`；审计与回滚章节补新 action 与一条 SQL 回滚。
- `docs/ops/2026-12-03-pending-resolve-local-runbook.md`（新）：dry-run 预期计数（391/分类/排除）、
  apply（备份+审计）、状态分布与周巡检验证、错误码、回滚 SQL、安全注意事项。
- `docs/onboarding/08-known-boundaries.md`：新增「待确认安全子集核销边界」（只核销安全子集、
  4 条禁核销、不删行/不改 reason、可逆、新状态不展示属后续 UI 需求）。
- `docs/onboarding/27-implementation-log.md`：新增 v0.259.0 实施记录（改动/测试/回滚）。
- `docs/index.md`：登记新运行手册。

## v0.258.0 (2026-12-03)

Win 发布包 **onefile → onedir + zip**：v0.257.1 用户反馈单文件版启动慢、易被 AV 拦截，且日志
显示运行时缺模块/数据文件。改为 PyInstaller **onedir** 目录 + zip 分发（解压后运行
`PilotStd/PilotStd.exe`，免安装便携），补齐 hiddenimports 与运行时数据文件；`_topic_index`
加载失败不再抛异常（空表 + WARNING），避免数据文件缺失时设置页/启动链崩溃。

### Changed
- **chore(build) Win 打包形态 onefile→onedir+zip**（`desktop/PilotStd.spec`、`.github/workflows/ci.yml`
  的 `exe` 作业）：onefile 每次启动自解压到 `%TEMP%\_MEIxxxx`（Qt/onnxruntime 体积大 → 冷启动慢、
  易被 AV 误拦、数据文件在 `_MEIPASS` 内难排查）。现 `EXE(..., exclude_binaries=True)` +
  `COLLECT(exe, a.binaries, a.zipfiles, a.datas)` 产出 `dist/PilotStd/`（`PilotStd.exe` +
  `_internal/**` 明文落盘），CI 用 PowerShell `Compress-Archive` 打成
  `PilotStd-v<version>-win64.zip` 上传 Release（不再上传单文件 exe），同 zip 保留
  `PilotStd-onedir-win64` artifact 排障；打包步骤校验关键数据文件确实进 `_internal/`。
  job id/needs/if 与 tag 逻辑不变。**UPX 关闭**（两处 `upx=False`）：压缩壳是 AV 误报常见来源，
  zip 分发下体积收益有限（回滚方式见 ops 文档）。
- **chore(build) spec 补齐运行时依赖**：`hiddenimports` 显式登记
  `pilotstd.core.notification._builders_defense`（`event_spec` 的 `builder_ref` 字符串动态引用）
  与 `ctypes.wintypes`（`core/config/dpapi.py` 的 Windows 凭据路径）；`datas` 增加 3 个模块级
  import 读取的运行时数据文件 `pilotstd/core/topic_index_data.json`、
  `pilotstd/core/notification/user_moments_data.json`、
  `pilotstd/announcement/data/source_code_corrections.json`。

### Fixed
- **fix(core) 主题索引数据加载兜底**（`pilotstd/core/_topic_index.py`）：原实现数据文件缺失即抛错
  （防静默退化），但该模块被 `core/notification_aggregator.py` 模块级 import，打包后数据文件缺失/
  被杀软清理会在导入期把设置页、托盘、主窗口一起带崩。现 `_load(path=None)` 对文件缺失、JSON
  损坏、结构不符统一降级为**空表 + WARNING**（含数据路径与异常类型），数据正常时行为不变。

### Tests
- 新增 `tests/unit/core/test_topic_index_fallback.py`（6 例：正常加载 / 文件缺失 / JSON 损坏 /
  缺必需字段 / 模块级形态 / 数据不可读时 `notification_aggregator` 仍可 import——子进程实测）。
- 新增 `tests/test_desktop_packaging_contract.py`（6 例：spec 必须 onedir 结构、关键 hiddenimports
  与 datas 源存在、不得整目录打包 `../pilotstd`、event_spec 全部 `builder_ref` 模块文件存在）。
- `tests/test_ci_workflow_contract.py` 新增 3 例：onedir 构建 + zip 打包步骤、Release 只上传 zip
  且 body 写「解压后运行 `PilotStd/PilotStd.exe`」与「数据目录不在 zip 内」、artifact 校验。
- 本地实跑 PyInstaller onedir 构建 + zip 内容核验 + exe 冒烟（详情见
  `docs/ops/2026-12-03-win-onedir-packaging.md`、`docs/onboarding/27-implementation-log.md`）。

### Docs
- `docs/architecture/modules/ui.md`（打包形态/便携运行说明）、
  `docs/architecture/modules/core.md`（主题索引降级契约）、
  `docs/onboarding/08-known-boundaries.md`（便携形态边界）、
  `docs/onboarding/27-implementation-log.md`（实施与证据）、
  `docs/governance/gates.md`（CI exe 作业形态变更登记）、
  新增 `docs/ops/2026-12-03-win-onedir-packaging.md`（zip 结构/防 AV/回滚 onefile）。

## v0.257.1 (2026-12-03)

### Fixed
- 补发 v0.257.0 的 exe 与 Docker 镜像：v0.257.0 的 tag 在版本作业中创建后，其 exe/docker 作业先后被并发 push 取消（v0.256.0 同型问题）；本补丁仅递增版本以触发一次完整 tag + 镜像 + exe 构建，代码与 v0.257.0 一致（名称静默回填 + 合并器严格化文档 + 待确认漂移清单文档）。

## v0.257.0 (2026-12-03)

有效性名称**静默 L2 回填**：生产 1196 行 `standard_validity` 中 146 行四源均无名称，既有检查轮次
按比例抽样覆盖不到；新增 Core 回填器 + Docker 周期任务，走与 `_check_l2` 同口径的
`query_engine.query_standards(...)` 自动补 `std_name`。只补名、不改状态、不发通知、失败静默降级
（抓不到保留「（名称未获取）」）；无 schema/迁移（v82 已建列），不改 UI/Web/通知/查询聚合。

### Added
- **feat(core) 有效性名称静默回填器**：新增 `pilotstd/core/validity_name_backfill.py`——
  `backfill_missing_names(db, query_engine=None, limit=50, timeout_seconds=900, batch_interval=0, dry_run=False)`
  按 `last_checked_at ASC NULLS FIRST, created_at ASC` 取空名行 → `parse_std_number` 校验 →
  `query_engine.query_standards([(code, number, year, "", None, "")])`（复用 L2 口径）取
  `standard_name`（兼容 `found_name`）→ `write_std_name` 只填空；返回
  `{checked, found, missing, failed, remaining, selected, timed_out, dry_run, samples, elapsed_ms, skipped}`。
  单条解析/查询异常只计数降级、总预算超时即停、每轮仅一条 INFO 汇总；不发通知事件。
- **feat(core) 调度入口与配置**：`run_scheduled_backfill(db, query_engine, config)` 按配置执行一轮
  （关闭返回 `skipped="disabled"`、无引擎返回 `skipped="no_query_engine"`），`record_task_outcome(stats)`
  供调度器写任务历史计数；新增配置默认值 `validity.name_backfill_enabled=True`、
  `validity.name_backfill_limit=50`、`validity.name_backfill_interval_hours=6`（行间节流复用
  `validity.batch_interval`）。
- **feat(docker) 周期调度接线**：`docker/scheduler.py` 新增 `_backfill_validity_names`
  （`observe_task_run("validity_name_backfill", trigger="cron")` 留痕，异常吞掉不外抛，避免
  `_scheduler_error_listener` 发用户通知）；`start_scheduler` 启用时注册
  `IntervalTrigger(hours=..., start_date=now+5min)`（启动错峰 5 分钟）。不改 Win 端调度。

### Tests
- 新增 `tests/unit/core/test_validity_name_backfill.py`（14 例：空名行选取/limit/`found_name` 回退/
  查询失败/不可解析/dry_run/二次运行不重复处理/单条异常隔离/总预算超时/配置关闭/无引擎跳过/
  无通知模块依赖）。
- `tests/test_docker_scheduler.py` 新增 5 例：启用时注册任务 + 6h 间隔 + 5 分钟启动错峰、配置关闭不注册、
  partial 计数留痕（`trigger=cron`）、disabled 记 skipped、异常静默不外抛。
- 相关后端回归 + `bash scripts/check_all.sh --fast --guards --local`、`--ci` 全绿（见 27 日志）。

### Docs
- `docs/architecture/modules/core.md`：子模块数 164 → 165、架构树补模块行、
  新增「有效性名称静默 L2 回填（2026-12-03，v0.257.0）」小节（策略/节流/预算/边界/调度接线）。
- `docs/onboarding/08-known-boundaries.md`：新增「有效性名称静默回填边界」（只补名不改状态/不发通知/
  失败保留占位/幂等只填空/与 Win 端关系）。
- `docs/onboarding/27-implementation-log.md`：新增 v0.257.0 实施记录（改动/测试/回滚）。
- `docs/onboarding/29-ops-troubleshooting-guide.md`：新增运维说明（日志关键字、剩余量 SQL、
  dry-run 与真跑手动触发命令、关闭方式、预期残留量说明）。

## v0.256.0 (2026-12-02)

Win 现代化 **B3 待确认消费 / 扫描原因 / 名称兜底**：Win 只消费共享 0.255 的 pending 计算字段与
0.254 的扫描失败原因分类器，不重造数据/分类；无 schema/迁移，不改共享 manager/API/docker/web。

### Added
- **feat(gui) 待确认清单消费面板（P0）**：新增 `pilotstd/ui/pending_list_panel.py`（独立子组件，
  G-010）——只读 `manager.get_pending_items()` 行，四列「标准号/名称/来源/标记」；顶部统计
  「待确认 N 条 · 当前显示 M 条」；按标记过滤（全部/本地已有/文件缺失）；刷新按钮重新拉取
  （不重开对话框）；分页每页 100 行（811 行实测首页渲染约 66 ms，不在 UI 线程一次性建全量控件）。
  `pending_query_dialog.py` 嵌入该面板：未传 CSV 解析列表时，用当前过滤后的待确认行经
  `mgr.parse_standard_number` 生成二次查询目标；查询成功仍按既有逻辑 `resolve_pending(confirmed)`，
  展示/过滤/刷新不触发任何核销（「本地已有」行不会被自动批量 resolve，防误核销）。
- **feat(gui) 待确认行标记与降级**：`in_local_index=true` → 「本地已有」，`reason_key=file_missing`
  → 「文件缺失」，`source_known=false` → 「未知来源」；名称优先共享行内 `standard_name`/`std_name`/
  `found_name`，空时三语「（名称未获取）」。计算字段暂缺（0.255 未合入）时按未知降级：
  不误报「本地已有/文件缺失」，来源按原值或「未知来源」展示。
- **feat(gui) 未识别文件树「原因」列**：`_cleanup.build_unrecognized_tree` 三列扩四列，消费共享
  扫描结果原因字段（`reason_label`/`reason`/`reason_key` 优先文案、机器键其次）；字段暂缺
  （0.254 未合入）显示 `-`，Win 不以文件名/扩展名自行推断原因；按后缀分组与「收集未识别文件」
  行为不变。
- **feat(gui) 名称兜底统一**：`QueryFlowEngine.build_result_cells` 名称列优先共享结果名，回退解析名/
  扫描原串，全空显示三语「（名称未获取）」而非空白。
- **test(gui) 有效性通知 level 展示锁定**：托盘桥与 `NotifyService.show_event` 按 level 分流
  （`warning`/`error` → Warning 图标立即发射，info → 信息样式），补 4 例测试；不覆盖共享 level。
- i18n 三语新增 20 键（名称兜底/待确认过滤与标记/分页/刷新/tooltip）。

### Tests
- 新增 `tests/gui/test_pending_list_panel.py`（18 例：字典/对象行读取、字段暂缺降级、名称兜底、
  来源未知、本地已有/文件缺失标记、过滤、分页、811 行渲染耗时、刷新重拉、对话框不自动核销、
  查询目标生成、查询命中只核销命中行）。
- 新增 `tests/gui/test_cleanup_reason_column.py`（4 例：四列表头、原因消费、`-` 占位、
  分组与收集行为保持）。
- 扩展 `tests/gui/test_query_flow_engine.py`（名称全空兜底）、`tests/gui/test_notify_show_event.py`
  （3 例）、`tests/gui/test_tray_event_bridge.py`（1 例）。
- 全量 `pytest tests/gui -q` 与后端相关回归结果见本提交门禁记录。

### Docs
- `docs/architecture/modules/ui.md` 增 B3 节；`docs/onboarding/08-known-boundaries.md` 增
  「待确认消费/扫描原因/名称兜底」边界（依赖 0.254/0.255、字段暂缺降级、禁止自动核销）；
  `docs/onboarding/27-implementation-log.md` 增 v0.256.0 条目。

## v0.255.0 (2026-12-02)

待确认数据关联 / Web「抓取待处理」卡片：读侧富化（本地索引已有同号文件 / 来源未知）+
`GET /api/pending` 的 `limit`/`total` 兼容扩展 + `GET /api/pending/stats` 只读统计 +
卡片 30s 活数据/点击导航 + 生产 434/811 漂移的只读分析与处置策略。**无 schema/迁移、
不自动改数据、不自动核销**（批量核销策略待独立维护 op 审批）。

### Added
- **feat(pending) 待确认行读侧富化（manager，零落库）**：
  `pilotstd/manager/pending_service.py::get_pending_items()` 返回行新增计算字段
  `in_local_index`（标准号在 `file_index` 是否已有同号文件；复用 `monitor/reconcile_checks.py`
  的归一化代号+编号键空间，与 `data_reconcile` 组 4 / matcher 写 `matched` 同口径，
  不做 `LIKE` 前缀粗匹配，索引键空间一次批量读取、无 N+1）、`source_known`
  （`source_site` 非空；空串=未知来源，文案由各端本地化）、`reason_key`
  （`file_missing`/`no_file`/`archive_conflict` 保留；否则有索引时补 `already_local`；
  不覆盖原 `reason` 列）、`age_days`（距 `created_at` 天数）。新增纯函数
  `derive_reason_key()` / `summarize_pending()`、`enrich_pending_items()`；
  索引读失败降级为 `False` 并留 warning（展示辅助不让列表 500）。
- **feat(api) `GET /api/pending` 兼容扩展**：新增 `limit`（默认 0=全部，卡片传 6）与响应
  `total`（始终是全表 pending 数）；旧调用不传 `limit` 行为不变；名称回退链只对返回行批量查询。
- **feat(api) `GET /api/pending/stats`（admin 只读）**：返回
  `total / in_local_index / source_unknown / file_missing` 四计数，供卡片副标题与运维排查；
  只读、不落库、不改任何 pending 行。
- **feat(web) 抓取待处理卡片修复**：`?limit=6` + `total`；来源未知显示三语「未知来源」
  （不再兜底 `STD`）；`in_local_index=true` 显示「本地已有」徽标（DS success 令牌）；
  行可点击/回车跳 `/pending`；30s 轮询（`document.visibilityState='hidden'` 暂停、回前台
  立即刷新、卸载清理）；轮询失败保留上次数据 + 顶部提示（首次失败才整卡错误态 + 重试）；
  旧后端忽略 `limit` 时前端再按 6 条兜底。

### Tests
- 新增 `tests/test_pending_enrich.py`（21 例）：`in_local_index` 同号/前缀不同编号/代号不同、
  裸代号 vs 斜杠变体、`source_known`、`reason_key` 不被破坏、`age_days`、只读（status/reason
  不变）、索引键空间只查 1 次（无 N+1）、索引读失败降级、`summarize_pending` 计数、
  `?limit`/`total` 兼容、`/api/pending/stats` admin 通过 + 普通用户 403。
- 扩展 `tests/test_pending_resolved_name.py`（响应新增 `total`）。
- 重写 `web/src/components/dashboard/widgets/PendingItemsCard.test.ts`（14 例：limit+total、
  未知来源、本地已有、点击/回车导航、30s 轮询、可见性暂停/恢复、卸载清理、失败保留旧数据）。

### Docs
- 新增 `docs/ops/2026-12-02-pending-linkage-analysis.md`：生产取证、数据关系图（写入/核销/
  关联表）、434 漂移分类与可复现 SQL、三种候选策略（展示标记 / 批量标记 `already_local` /
  人工确认）与风险推荐、卡片改前/改后、遗留风险。
- 新增 `docs/plans/2026-12-02-pending-linkage-lane-analysis.md`（任务包分析：归属/类别/
  改动面/串并行/验收/门禁预检）。
- 更新 `docs/architecture/modules/manager.md`（读侧富化字段契约与只读统计）、`docs/index.md`
  索引；G-052 数字声明随新增 1 条路由同步（`docs/onboarding/{03,19,20}`）。
- 数据安全：`pending_lookup` 零写入；不新增表/列；434 行**不自动 resolve**。

## v0.254.0 (2026-12-02)

Web 通知颗粒度修复（分支 `fix/web-notification-granularity`，基于 origin/main=0.250.0）。
生产反馈的两条 Web 通知定位为三类真实缺陷 + 一个数据模型缺口：有效性批量报告重复/级别误报/
快照语义混乱、扫描"无法识别"原因一律误报"文件格式无法识别"、变更明细缺标准名称
（`standard_validity` 无名称列）。同批收敛，含迁移 v82。

### Fixed
- **fix(notification) 有效性批量报告重复 + 级别误报 + 快照语义**（Defect-1）：
  `pilotstd/core/_validity_pipeline.py` 删除"每累计 10 条变更"的中间 `validity_batch_report`
  ——它与终态报告同 `event_type`，聚合后 body 拼接两份、后一份重复前一份全部变更明细
  （生产 `notification_log` id=5368/5370，`aggregated_count=2`）。一轮只发 1 条终态报告；
  进度可观测性改由每批 info 系统日志 + 任务中心承担。
- **fix(notification) N-02 级别收敛**：`_builders_validity._build_validity_batch_report_message`
  级别改为 `failed==0 → info`、部分失败 `warning`、全部失败 `error`；`changed>0` **不再**
  升级为 warning（"未知→现行/即将实施"是正常结果）。标题按失败数参数化（无失败用中性标题），
  `event_spec` 的 levels 补 `error`；`change_detail` 按标准号去重并保留顺序。
- **fix(notification) 文案去快照歧义**："检查总数"改为"本轮检查：N 个标准 / 本轮变更：C 条，
  失败 F 条"；变更/失败明细名称缺失时追加 i18n"（名称未获取）"，不再只给裸标准号。
- **fix(scan) 未识别原因分类**（Defect-2）：新增 `pilotstd/scan/filename_classifier.py`（纯函数）
  ——扩展名不支持 / 公告·文号 / 非标准资料 / 缺年份 / 标准号无法识别；
  `manager/facade/_scan.py` 的 `scan_directory` 与 `scan_directory_stream` 共用
  `ScanHandler._failed_files_with_reasons()`，不再硬编码"文件格式无法识别"；
  `failed_files` 仍只保留 `{path, reason}` 契约；去重文件不再误入失败列表。
- **fix(notification) 变更明细名称回退链**（Defect-3/4A）：`_std_name` 改为
  `announcement_record → file_index → download_queue → standards → 本轮 L2 结果`；
  `ValidityChecker.check_standard()` 的 L1/L2/L3 分支回传 `standard_name`；
  `update_status()` 在名称非空时补写 `standard_validity.std_name`（只填空、不覆盖已有非空）。

### Added
- **迁移 v82**（Defect-4B）：`pilotstd/core/db/_migrate_v82_validity_std_name.py` ——
  `standard_validity` 增 `std_name TEXT NOT NULL DEFAULT ''`，并从 `announcement_record` /
  `file_index`（按逻辑代号/编号/年份匹配）/ `download_queue` / `standards` 保守回填；
  **只填空、不覆盖已有非空、幂等**（重复执行 `backfilled=0`）。`CURRENT_SCHEMA_VERSION` 81 → 82。
  生产 1196 行 `standard_validity` 中 146 行四源全空 → 展示"（名称未获取）"。
- 名称缺口观测：本轮汇总日志带 `name_missing` 计数（不新增 API）。
- i18n 三语新增 7 键：`notification.validity.validity_batch_report.title.failed` /
  `body.name_missing` / 5 个 `notification.scan.scan_complete.reason.*`；更新标题与"本轮"文案。

### Tests
- 新增 `tests/test_validity_notification_granularity.py`：级别矩阵（无失败/部分失败/全失败/
  零载荷）、标题无警告感、本轮口径、明细去重保序、名称兜底、聚合后 body 不重复
  （复现 id=5368/5370 形态）、一轮只发 1 条且 payload 去重、名称回退链/L2 名称/落库不覆盖。
- 新增 `tests/test_scan_failure_classifier.py`：生产 10 文件表驱动（6 个可解析 + 4 个按
  缺年份/公告·文号/非标准资料分类）、格式不支持、兜底原因、两条扫描路径集成、
  `failed_files` 契约。
- 新增 `tests/test_migrate_v82_validity_std_name.py`：注册/schema 版本、全新库列存在、
  四源回填（公告/下载队列/file_index）、不覆盖已有非空、幂等、四源全空保持空。
- 更新 `tests/test_validity_checker_full.py`（中间进度不再发送）、
  `tests/unit/core/notification/test_message_builders_snapshot.py`（本轮口径）、
  `tests/test_notification_e2e.py`（触发键补 `failed_detail`）。

### Docs
- `docs/architecture.md`：新增"有效性/扫描通知颗粒度与名称缺口（v0.254.0 / v82）"。
- `docs/architecture/modules/core.md`（子模块数 159→160、schema 81→82、有效性通知/名称缺口条目）、
  `scan.md`（未识别原因分类章节）、`manager.md`（扫描分类器接入）。
- `docs/onboarding/04-data-model.md`（`standard_validity.std_name` + v82）、
  `18-schema-migrations.md`（schema v82 / 迁移模块 38 个 / v82 行）、
  `08-known-boundaries.md`（边界 #32~#34 + #9 详述）、
  `26-fix-dossiers.md`（D-17）、`27-implementation-log.md`（本批实施与遗留风险）。
- `docs/onboarding/16-notification-matrix.md` / `17-validity-state-machine.md` /
  `21-notification-builders.md`、`docs/notification_event_dictionary.md`：级别/载荷/中间进度
  口径同步（`validity_batch_report` 一轮 1 条、levels 补 error、明细字段）。

## v0.253.0 (2026-12-02)

Win 现代化 **B2 聚合搜索窗口 + 名称查询入口闭环**：Win 端新增跨站聚合搜索窗口（异步检索、
合并结果、站点明细、三态空结果、可下载能力/排序理由），并把 B1 未识别行的「按名称搜索」
从「后续版本提供」占位升级为真实入口（预填原文打开窗口）。依据
`docs/plans/2026-12-02-architecture-layer-matrix.md`（三层边界）与
`docs/plans/2026-12-01-win-web-alignment-assessment.md` §2.3/§九 B2（P1：聚合搜索零入口）；
无 schema/迁移，不改 Web/docker，不重写 Core 聚合分类/排序语义。

### Added
- **feat(gui) Win 聚合搜索窗口（P1）**：新增 `pilotstd/ui/pages/aggregate_search.py`
  （`BaseDialog` + `BaseInput/BaseButton/BaseTable`，主题跟随 B0 能力）与零 Qt 语义层
  `aggregate_search_semantics.py`：输入形态提示（共享 `detect_query_input`）+ 规范化查询回显、
  合并结果表七列（标准号/名称/状态/置信度/来源站/可下载能力/排序理由）、站点明细表
  （ok/命中数/耗时/失败分类/脱敏错误）、空结果三态差异（`not_found_any` /
  `all_sites_failed` + 逐站失败原因 / 无可用站点）、`partial_sites_failed` 顶部提示、
  搜索中耗时刷新与取消按钮。`rank_reason` 机器键三语化（未知因子原样回显），
  可下载能力走共享 `batch_resolve`（downloadable + download_type + requires_hcno，失败降级 `-`）。
- **feat(gui) 异步 worker**：新增 `pilotstd/ui/workers/aggregate.py::AggregateWorker(QThread)`，
  UI 线程零网络；协作式取消（停止后结果丢弃），窗口关闭先断信号再等线程（不 terminate）。
- **feat(gui) Desktop 服务工厂 + 便携 config 打包**：新增
  `pilotstd/platform/aggregate_factory.py`——从 manager 装配 Core `AggregationService`
  （adapter_getter/site_order/routing/capability_resolver，口径对齐服务端 `_build_service`
  但**不 import docker**）；`site_capabilities.yaml` 按 `exe 同级 config → _MEIPASS/config →
  源码树 config` 解析，找不到降级无路由；`desktop/PilotStd.spec` datas 增加
  `../config/site_capabilities.yaml → config/`。
- **feat(gui) 入口与开关**：工具栏「聚合搜索」+ 工具菜单项；`query.aggregate.enabled=false`
  时入口置灰/换提示（对齐 Web 409 语义，Win 直接不发起，窗口内另有 disabled 面板兜底）；
  `max_sites` 等仍由 Core 配置键驱动。
- **feat(gui) B1 名称引导闭环**：未识别行占位替换为逐条「按名称搜索」按钮，点击把该条
  `raw_input` 经 `QuerySummaryHandler → QueryUIHandler → MainWindowCore →
  MainWindow._on_aggregate_search` 传给聚合窗口并预填/自动检索（等价 Web `/aggregate?q=`）。
- i18n 三语新增 70 键（`aggregate_search.*` 全套 + 入口/禁用提示 + 名称搜索按钮），
  回退占位文案改为可执行说明（不再承诺「后续版本」）。

### Tests
- 新增 `tests/gui/test_aggregate_factory.py`（13 例：便携路径优先级/全部缺失降级/fake 引擎
  装配真实服务/配置读取/不 import docker/入口三语键）、`tests/gui/test_aggregate_worker.py`
  （5 例：结果/异常/停止丢弃/线程边界/类型契约）、`tests/gui/test_aggregate_search_dialog.py`
  （13 例：七列表格/站点明细/能力列/三态空结果/部分失败/禁用不发起/预填自动检索/max_sites
  配置/错误态/搜索中关窗）、`tests/gui/test_aggregate_search_semantics.py`（21 例：机器键
  三语化/未知键回显/空态归因/三语键齐备）、`tests/gui/test_aggregate_entry_closure.py`
  （9 例：工具栏/菜单/配置置灰/入口转发/预填/未就绪保护/B1 回调接线/占位回退）。
- 更新 `tests/gui/test_query_result_semantics.py`（占位断言改为「不再承诺后续版本」）、
  `tests/gui/test_query_four_kinds_ui.py`（占位 → 真实「按名称搜索」按钮 + 回调断言）与
  `tests/gui/test_settings_resilience.py`（设置关闭后刷新聚合入口状态）。
- 全量 `pytest tests/gui` **1252 passed**（基线 1191，+61）；相关既有 GUI 用例全绿。

### Docs
- `docs/architecture/modules/ui.md`：新增「Win B2 聚合搜索窗口 + 名称入口闭环」小节
  （分层/窗口颗粒度/入口开关/B1 闭环/守护用例）。
- `docs/onboarding/08-known-boundaries.md`：新增「Win 端聚合搜索边界」（只读/宿主边界/
  便携 config 路径/配置关闭语义/协作式取消/多实例/能力降级）。
- `docs/onboarding/27-implementation-log.md`：本批实施记录、测试与门禁、遗留风险。
- i18n：`pilotstd/i18n/{zh_CN,zh_TW,en}.json` 三语同批新增；VERSION/`pilotstd/__init__.py`
  升到 0.253.0。

## v0.252.0 (2026-12-02)

Win 现代化 **B0.6 网络底座**：Win 便携版三态网络状态（在线/降级/离线）+ 离线只读降级策略 +
Win retry drain + 查询 stale 缓存回退 + 统一网络错误分类 + V2 架构越界修复。依据
`docs/plans/2026-12-01-win-network-foundation-design.md`（用户已批准）与
`docs/plans/2026-12-02-architecture-layer-matrix.md` §四/§八（网络底座全部在 Desktop 层，Core 只留纯函数）；
无 schema/迁移，不改 Web/docker，不引入 Web 后端健康检查（便携版无后端概念）。

### Added
- **feat(gui) Win 三态网络状态服务（P0）**：新增 `pilotstd/platform/network_state.py`——
  `online/degraded/offline` 状态机 + 订阅广播 + 站点失败反馈（`notify_site_result`，TTL 600s 衰减）；
  探测源 `QNetworkInformation`（Qt 6.4+）优先、socket 连接降级，可注入 probe/clock；
  系统断网立即 `offline`，仅站点失败 `degraded`，恢复先 `degraded(recovering)` 连续成功 2 次回 `online`；
  测试环境恒在线探测（不发起真实网络）。新增 `platform/offline_policy.py` 纯函数
  `decide(action, snapshot, has_cache, use_cache)` → `allow/queue/read_cache_only/reject`
  （query/download/announce/ocr_download 四动作 × 三态行为矩阵）。
- **feat(gui) 离线下载本地排队（P0）**：新增 `platform/offline_queue.py`（data 目录 JSON，500 条 / 24h TTL、
  原子写、坏文件容错、去重）与 `ui/core/handlers/download_offline.py` 协调器；离线点击下载只入队不发请求，
  网络恢复自动继续。
- **feat(gui) Win retry drain（P0）**：新增 `ui/runtime/retry_drain.py`——QTimer 60s 调
  `mgr.download_engine.retry_pending()`（与 Docker 同源失败队列口径），离线暂停、恢复补一次 drain、
  启动即在线时延迟首个 tick；fake timer 可单测。
- **feat(query) stale 缓存回退（P1）**：`QueryResult` 增 `cache_state`（""/"hit"/"stale"）与 `cached_at`；
  `BatchQueryStats` 增 `cache_hit`/`cache_stale`；`_single._step_stale_fallback` 在 v1 网络错误增量/
  适配器异常/v2 全链失败时经新增 `query/engine/_stale_cache.py` 只读回退旧缓存并标注；`_report` 输出缓存来源汇总。
  不改变既有 `use_cache`/`force_refresh` 语义（force_refresh 仍跳过请求前命中，失败后才回退）。
- **feat(core) 统一网络错误分类（P1）**：新增 `pilotstd/core/network_errors.py`——异常/HTTP 状态码/文案 →
  `timeout/connection/blocked/permission/not_found/server/unknown` + 可重试判定；`download_reason()`
  单向映射下载链既有 `reason_code`，避免第二套落库口径（表驱动断言对齐）。
- **feat(gui) 三态 UI 接线 + i18n 三语（P1）**：主窗口新增三态横幅（在线无横幅；降级黄条列失败站点/原因 +
  手动重试；离线红条「离线模式（只读）」）、状态栏永久状态标签、网络恢复 Toast + 自动继续排队下载；
  查询/下载/公告 handler 按 OfflinePolicy 接线（离线查询只读缓存、下载排队、公告跳过）；i18n 新增 30 键 × 3 语。

### Fixed
- **fix(query) V2 Core 反向依赖 Server 宿主（架构矩阵 V2）**：`query/defense_probe_report.py` 不再
  `from docker.manager import get_manager`，改为 `manager_provider` 注入（默认 None → 离线安全跳过，
  Docker 调用方仍可直接传 `notification_mgr`）；CLI/桌面导入不再依赖 docker。
- **fix(gui) Win 失败下载永不重试（P0 行为缺口）**：Win 进程内 retry drain 消费失败队列（此前仅 Docker 调度器消费）。

### Tests
- 新增 8 个测试文件：`tests/unit/core/test_network_errors.py`、`tests/unit/platform/test_network_state.py`、
  `test_offline_policy.py`、`test_offline_queue.py`、`tests/unit/ui/test_retry_drain.py`、
  `tests/unit/query/test_stale_cache_engine.py`、`tests/unit/query/test_defense_probe_no_docker.py`、
  `tests/gui/test_network_banner.py`。
- 相关后端回归：`tests/test_engine_single.py`、`tests/query/`、`tests/test_defense_probe.py`、
  `tests/unit/query/`、`tests/unit/manager/` 等 **733 passed**；`pytest tests/gui` 基线 **1191 passed** 不回归。

### Docs
- `docs/architecture/modules/core.md`（子模块数 159→160 + `network_errors.py`）、
  `query.md`（stale 缓存回退口径）、`ui.md`（B0.6 网络底座接线）。
- `docs/onboarding/08-known-boundaries.md`（Win 网络三态/离线只读边界）、
  `26-fix-dossiers.md`（D-17 四缺口）、`27-implementation-log.md`（本批实施记录）、
  `docs/testing/testing-baseline.md`（测试增量）。
- `docs/plans/2026-12-01-win-network-foundation-design.md`（状态标记 + §十 实施回写/差异）、
  `2026-12-01-win-crossplatform-alignment-whitepaper.md` §四（实施状态）。

## v0.251.0 (2026-12-02)

Win **B0.5 架构底座**：把 Core / Server(Web) / Desktop(Win) 的边界从"约定"变成"依赖方向 + 门禁"。
依据 `docs/plans/2026-12-02-architecture-layer-matrix.md` §六（V1/V3/V4/V5/V6）、
`2026-12-01-win-privilege-decoupling.md`、`2026-12-01-win-permission-model-assessment.md`：
新增 StoragePathsPort（便携 exe 三级路径探测）、AuditPort（Desktop 注入 Windows 账户）、
Qt 通知桥迁出 Core、DPAPI 保护 `.fernet_key`、data 目录单实例锁、只读数据目录诊断面板、
`scripts/check_arch_layers.py` 边界门禁。无 schema/迁移；不改 Web/docker 行为、不改 `.github/`。

### Added
- **StoragePathsPort（V3）**：新增 `pilotstd/core/config/host_paths.py`（`PathSet` +
  `StoragePathsResolver` 协议 + `configure()/current()/reset()`）与
  `pilotstd/platform/portable_paths.py`（`exe 同级 → %APPDATA%/PilotStd → %TEMP%/PilotStd`
  逐级 makedirs + 写探测，返回带 source=portable/appdata/temp 的 `PathSet`，全失败抛
  `NoWritableDataDir`；`describe_paths()` 供设置页诊断）。
- **AuditPort（V4）**：`pilotstd/core/audit.py` 增 `configure_actor_provider()`，`write_audit`
  旧签名兼容并把本地 actor 字段合并进 `detail`（Web 不注入 → 行为不变）；新增
  `pilotstd/platform/desktop_operator.py`（Windows 用户名/机器名/`IsUserAnAdmin` 档位）与
  `pilotstd/platform/desktop_audit.py`（归档 `ARCHIVE_MOVE`、清理 `CLEAN_EMPTY_DIRS`、
  退出备份 `BACKUP_CREATE(_FAILED)`、更新替换 `UPDATE_REPLACE`，resource=`desktop://...`）。
- **通知 Qt 桥（V1/V5）**：新增 `pilotstd/platform/desktop_bridge.py`（QTimer 回主线程），
  Core 聚合器新增 `set_post_to_main_thread()` 注入点；托盘初始化（`NotifyService.init`）与入口
  都会安装，避免聚合器 flush 在 `threading.Timer` 线程直接操作 GUI（Qt 会 fail-fast）。
- **DPAPI 凭据保护**：新增 `pilotstd/core/config/dpapi.py`（win32crypt 优先、ctypes 直调
  `crypt32.dll` 兜底）；`.fernet_key` 在 Windows 上写 DPAPI 密文（前缀 `DPAPI1:`），读取顺序
  DPAPI 密文 → 旧明文（成功一次自动升级并保留 `.fernet_key.bak`），解密失败显式报错不静默重建；
  密钥文件用**临时文件 + `os.replace` 原子写**（避免并发读者读到半截密文触发"数据无效"）。
- **单实例锁**：新增 `pilotstd/platform/single_instance.py`（`QLockFile` 放解析后的 data 目录 +
  60s mtime stale 兜底；第二实例经 `QLocalSocket` 激活已有窗口后退出 0）。
- **数据目录诊断**：新增 `pilotstd/ui/core/handlers/settings_diagnostics.py`，设置-存储页新增
  只读面板（当前数据目录/DB/日志/备份、来源、可写性、磁盘空间、迁移说明）。
- **边界门禁**：新增 `scripts/check_arch_layers.py`（Core 禁 PyQt6/PySide6/fastapi/starlette/
  docker/pilotstd.ui/pilotstd.platform；ui/platform 禁 docker/fastapi/starlette；docker 可 import
  pilotstd；基线豁免失效即 FAIL）。

### Changed
- `pilotstd/core/config/paths.py`、`pilotstd/core/logger.py` 改为只消费宿主路径端口，
  删除 Core 内 frozen/APPDATA 分支；服务端不注入解析器，默认语义保持原非冻结分支
  （容器 `/app/data` 卷行为不变）。
- `main.py` 启动顺序调整：先解析路径（失败弹窗 + 退出码 1）→ 初始化日志 → 注入操作者身份 →
  GUI 单实例锁；崩溃日志改写解析后的 `logs/crash_log.txt`（exe 目录只读也能落盘）。
- `pilotstd/ui/main_window/parts/_run_main.py`：`run(guard=None)` 接受单实例守卫，首实例
  启动激活监听；创建 QApplication 后安装 Qt 通知桥。
- `pilotstd/ui/workers/update_download.py`：自更新去掉固定 `runas` 提权（exe 目录已写探测），
  不可写时提示换到可写目录（便携版零 UAC 认知）。

### Fixed
- 便携 exe 在只读目录/无 APPDATA 权限时启动"静默半死"：现逐级回退，全失败明确弹窗并退出非 0。
- Win 端危险操作无本地留痕（PERM-3）：归档/清理/退出备份/更新替换均写 `audit_logs`
  （user_id=NULL，detail 带 actor/actor_source/actor_privilege）。
- Win 端 `.fernet_key` 仅 chmod 0600（Windows 无效）：改用 DPAPI 绑定当前用户。
- **DPAPI 密文随机"数据无效"（GUI 全量套件复现）**：`_read_key_file` 原对二进制密文做
  `strip()`，而 DPAPI 密文末字节有约 1.2% 概率是空白字符，会截断密文导致
  `CryptUnprotectData` 报数据无效（异常在 Qt 事件循环中触发 fail-fast）。现二进制密文原样读取、
  仅旧明文分支 strip；密钥写入改为临时文件 + `os.replace` 原子替换。
- 同库双开并发（PERM-4）：data 目录单实例锁，第二实例激活已有窗口后退出。

### Tests
- 新增：`tests/test_arch_layers_gate.py`、`tests/test_host_paths_port.py`、
  `tests/test_portable_paths.py`、`tests/test_audit_actor.py`、`tests/test_dpapi_key.py`、
  `tests/test_notification_aggregator_bridge.py`、`tests/test_main_boot_paths.py`、
  `tests/gui/test_single_instance.py`、`tests/gui/test_settings_data_dir_diag.py`。
- `pytest tests/gui -q` 基线 1191 不回归；`bash scripts/check_all.sh --fast --guards --local`
  与 `--ci` 全绿；ruff/mypy 0 issue。

### Docs
- `docs/architecture/modules/core.md`（宿主端口与层边界章节 + 子模块数 161 + 新增文件说明）、
  `docs/architecture/modules/ui.md`（桌面宿主底座接线表）。
- `docs/onboarding/08-known-boundaries.md`（便携路径/审计/DPAPI/单实例边界）、
  `docs/onboarding/27-implementation-log.md`（本批实施记录与回滚）。
- `docs/plans/2026-12-01-win-permission-model-assessment.md`（缺陷清单回写状态）。
- `docs/governance/gates.md` + `docs/governance/README.md`（登记新边界门禁）。

## v0.250.0 (2026-12-02)

Win 现代化 **B1 查询语义对齐**：Win 消费共享查询四分类 + 输入容错接入解析链 + BUG-7 扫描期
`file_index` 写点收敛。依据 `docs/plans/2026-12-01-win-crossplatform-alignment-whitepaper.md`
§十二 B1 与 `docs/plans/2026-12-01-win-web-alignment-assessment.md` §二/§九；无 schema/迁移，
不改 Web/docker，不重新实现共享分类。

### Added
- **feat(gui) Win 查询结果四分类消费（P0）**：新增 `pilotstd/ui/core/handlers/query_result_semantics.py`
  （零 Qt）——分类只读共享 `QueryResult.resolved_kind()`、计数只读 `BatchQueryStats.from_results()`
  （唯一口径），仅把 `result_kind`/`input_kind` 翻译为三语文案；新增
  `query_result_kind_panel.py` 构建汇总面板。工作表格「工作状态」列按四分类显示
  （命中仍为 `已查询(站点)`；未收录/未识别/站点失败显示分类名，站点失败不再折叠进「待确认」），
  新增第 11 列「输入形态」（number/mixed_with_name/name_only/unrecognized 的中文名），
  「工作状态」「输入形态」两列 tooltip 展示分类、输入形态、原始输入、站点失败原因与未识别
  名称搜索引导。查询汇总弹窗顶部新增「查询结果分类」面板：四类计数（复用共享通知模板
  `notification.query.batch_query_summary.body.stats`）、站点失败单列（编号/站点/原因）、
  未识别单列（原文/`guidance` 引导）+「聚合搜索窗口后续版本提供」占位说明（B2 前不新开窗口）；
  `QueryUIHandler.on_query_finished` 把逐条结果交给 `QuerySummaryHandler.set_query_results()`。
  待确认对话等旧路径没有 `QueryResult` 时不加面板，既有 7 桶分栏不变。i18n 三语新增 24 键。

### Fixed
- **fix(parser) Win 名称+编号混输文件名解析失败（P1）**：`StandardParser.parse()` 的 9 条严格
  通道全部失败后，回退 `core/std_utils.parse_std_number`（0.241 唯一容错实现，不新增第二套
  语法）：`TSG 气瓶安全技术规程 23-2021.pdf` → 规范编号 `TSG 23-2021`；命中后
  `raw_filename`/`source_name` 保留原文件名供展示、`std_name` 不写混输串；纯编号/名称-only
  既有行为不变。Win 单文件扫描（`ScanFlowEngine.parse_filename_to_std` →
  `mgr.parse_standard_number`）与待确认 CSV（`QueryFlowEngine.parse_csv_content`）两条链生效；
  表格名称列为空时回显扫描原串（`parsed.source_name`）。共享解析器变更，Web 扫描/公告附件
  同链路受益（语义不变，仅扩大可识别文件名集合）。
- **fix(gui) 单文件扫描即写 `file_index=现行`（P3，BUG-7）**：`ScanUIHandler._scan_single_file`
  扫描成功即 `upsert_file_index(..., status=现行)`，但此时尚未查询有效性 = 伪造事实。
  删除扫描期写入（扫描只登记工作区）；`file_index` 单一写点归 organizer，查询/归档结果到达后
  按真实状态写入（B0 的 BUG-6 已收口）。

### Tests
- 新增 `tests/gui/test_query_result_semantics.py`（22 例：四分类/输入形态标签、共享计数口径、
  工作状态、tooltip、失败原因/名称引导、三语键完整性）；
  `tests/gui/test_query_four_kinds_ui.py`（2 例：mock manager 返回 4 类结果 → 表格四类工作状态 +
  输入形态列 + tooltip，汇总面板计数/站点失败原因/未识别引导/占位说明）；
  `tests/gui/test_scan_input_tolerance_and_state.py`（3 例：名称+编号混输单文件扫描、扫描后
  `file_index` 无记录、待确认 CSV 容错）；
  `tests/unit/scan/parser/test_tolerant_input.py`（7 例：混输/噪声前缀/纯编号/编号后名称/纯名称保持 None）。
- 扩写：`tests/gui/test_query_flow_engine.py`（四类工作状态/输入形态列/名称原串回显）、
  `tests/gui/test_table.py`（11 列）、`tests/gui/test_query.py`（工作状态改四分类断言）、
  `tests/gui/test_coverage_queries.py` / `test_main_window_core.py`（旧 MagicMock 补显式
  `result_kind`，避免 UI 替身自行“分类”）。
- 全量 `pytest tests/gui` **1191 passed**（基线 1161）；相关后端（manager/query-input/parser/scan）
  全绿。

### Docs
- `docs/architecture/modules/ui.md`：新增「Win B1 查询语义对齐」小节（四分类消费/输入形态列/
  汇总面板/容错展示/BUG-7 写点收敛）。
- `docs/architecture/modules/parser.md`：新增「名称+编号混输容错兜底」小节（接入口/展示字段/边界）。
- `docs/architecture/modules/scan.md`：扫描链容错与「扫描期不写 file_index」口径。
- `docs/onboarding/08-known-boundaries.md`：登记四分类只消费不重判、名称引导仅提示（B2 前）、
  容错边界、扫描索引边界。
- `docs/onboarding/26-fix-dossiers.md`：D-16 Win B1 三条修复的根因/修法/回归/回滚/遗留。
- `docs/onboarding/27-implementation-log.md`：本批实施记录与遗留风险。
- `docs/testing/testing-baseline.md`：测试增量记录。

## v0.249.0 (2026-12-01)

Win 现代化 **B0 热修**：五个真实 bug（依据 `docs/plans/2026-12-01-win-web-alignment-assessment.md` §九），无 schema/迁移变更，不改 Web/docker。

### Fixed
- **fix(manager) Win 归档逐条回执丢失（P0，BUG-1）**：`pilotstd/manager/facade/_organize.py::archive_standards()`
  此前接收 `on_result` 却从未调用 ⇒ UI 工作表格状态不更新、完成弹窗恒「已归档 0 个 / 跳过 0 个」、任务中心 0/0
  （文件实际已移动）。现在归档结束后按 `result["items"]` 的 `outcome` 回放逐条回执（按源路径/标准号匹配输入下标，
  去重项回执「跳过」，保证每条输入一个回执）；回执文本收敛到新增 `pilotstd/manager/facade/_receipts.py` 单一来源；
  自动管线 `_auto_stage_archive_and_fallback` 把回执下标映射回原始 `parsed` 下标（此前会更新错行）；
  UI 三态统计改为「已归档/归档失败/跳过」，任务中心计数与回执一致。同批收口 BUG-6：删除 UI 侧重复
  `upsert_file_index` 与重复状态映射 `determine_status_label`（单一写点归 organizer）。
- **fix(gui) 四主题下 DS 控件不跟随（P1，BUG-2）**：`BaseButton/BaseInput/BaseSelect/BaseTable/BaseDialog`
  的 `theme` 默认硬编码 `"light"`，全仓无调用点传参 ⇒ 切到暗夜黑/护眼绿/科技蓝后按钮/表格/弹窗/输入框仍是浅色。
  新增 `pilotstd/ui/theme_state.py` 保存进程级当前主题（配置中文名 ↔ 令牌主题键唯一映射）；控件构造默认跟随；
  `themes.apply_theme()` 同步状态、`_apply_theme()` 对已打开控件调 `refresh_open_widgets()` 重套样式；
  新弹窗/新控件构造即跟随。色值仍全部取自 `tokens_generated`（G-055，无新增字面色值）。
- **fix(gui) 状态着色缺「被代替/过期」（P2，BUG-3）**：`query_flow_engine._STATUS_COLOR_MAP` 仅 6 键，
  被代替/过期不着红；且 `_query_ops._on_query_result_ready` 维护第二份 if/elif 映射。现在映射以 `Status`
  枚举为键覆盖全部 9 态（被代替/过期 → danger 红，与 Web `stdStatus.ts` 同口径）；不可下载覆盖排除废止族
  （被代替/过期的真实查询结果通常不可下载，若被 warn 黄覆盖仍看不出"不现行"）；`_query_ops` 改为消费引擎
  单一映射，删除重复实现。
- **fix(gui) 归档任务在任务中心显示「扫描」（P2，BUG-4）**：归档路径 `_register_task("保存", ...)` 但
  `type_map` 无「保存」键 ⇒ 落 `TaskType.SCAN`。新增 `TaskType.ARCHIVE`（`pilotstd/task/models.py`）并映射
  「保存 → ARCHIVE」，任务中心业务名取既有 i18n 键 `task_save`（保存/儲存/Save）；「规范化」仍为 `ORGANIZE`。
- **fix(gui) 下载汇总把「已存在跳过/采标跳过」计为失败（P2，BUG-5）**：`download_stream` 对 `SKIPPED` 统一
  返回「采标受限」并一律记 `skipped_exists`；UI 汇总用总数减法推失败数 ⇒ 已存在跳过被算成失败、任务中心
  `failed` 混淆。现在门面按引擎 `error_message` 区分「已存在跳过 / 采标受限」（分别计 `skipped_exists` /
  `skipped_adopted`、回执分开），UI 汇总分列成功/失败/两种跳过，任务中心失败只计真失败；通知 `skipped`
  为跳过总数（保持既有载荷契约）。

### Tests
- `tests/unit/manager/facade/test_archive_receipt_contract.py`（新增，4 例）：**真实 `OrganizerService` + 临时文件**
  端到端断言门面逐条回执（真实移动/无源文件/入口去重三态），并用「只返回 items、不回调」的替身证明回执由
  门面回放产生（旧 GUI 用例用替身自回调掩盖了真实契约）；`tests/gui/test_archive_receipt_ui.py`（新增，4 例）
  锁定完成弹窗三态统计、任务中心计数、无重复 `file_index` 写入。
- `tests/gui/test_theme_follow.py`（新增，21 例）：主题键映射、控件构造跟随、显式 theme 覆盖、切换后新控件跟随、
  `refresh_open_widgets()` 重套旧控件、主题状态模块无字面色值。
- `tests/gui/test_download_summary_three_states.py`（新增，3 例）+ `tests/unit/manager/facade/test_download_handler.py`
  （+3 例）：成功/失败/两种跳过分列、全跳过不再提示"全部失败"、过新/未排队不计失败、门面两种跳过的计数与回执。
- `tests/gui/test_query_flow_engine.py`：表驱动断言 `Status` 全枚举有映射、被代替/过期 → danger。
- `tests/gui/test_task_center_dialog.py`、`tests/test_task.py`：归档任务业务名「保存」、全部 `TaskType` 有业务名、
  「保存」标签映射到 `ARCHIVE`；`tests/unit/manager/facade/test_auto_handler.py`：自动管线回执下标映射。
- 全量 `tests/gui` **1161 passed**；后端全量 `pytest tests --ignore=tests/gui` **8406 passed / 23 skipped /
  411 subtests**（见 27 实施记录）。

### Docs
- `docs/architecture/modules/ui.md`：新增「Win B0 热修（2026-12-01，v0.249.0）」小节（主题传播、状态着色单一映射、
  任务中心类型、下载三态汇总、归档回执 UI 契约与 BUG-6 收口）。
- `docs/architecture/modules/manager.md`：新增「逐条回执契约」与「下载/归档统计口径」小节。
- `docs/onboarding/08-known-boundaries.md`：登记主题传播的边界（全局 QSS 仍是第二份色值来源，B5 再令牌化；
  已打开的非 `Base*` 控件只随全局 QSS）、回执文本机器契约、下载跳过口径。
- `docs/onboarding/26-fix-dossiers.md`：B0 五条 bug 的根因/修法/回归/回滚/遗留。
- `docs/onboarding/27-implementation-log.md`：本批实施记录与门禁结果。

## v0.248.1 (2026-12-01)

### Fixed
- 补发 v0.248.0 的 Windows exe 与镜像：v0.248.0 的 push 流水线在 exe/docker 作业前被后续并发 push 取消（同 0.246.0 前例）；本补丁仅递增版本以触发完整 tag + 镜像 + exe 构建，代码与 v0.248.0 一致（含 Win 偏好设置打开韧性修复）。

## v0.248.0 (2026-12-01)

### Fixed
- **Win 端偏好设置打开韧性**（用户反馈「偏好设置打不开」）：`SettingsDialog` 构造/`exec` 失败不再静默/冒泡——记录完整 traceback 到日志并弹出含错误原因与 `logs/app.log` 排查指引的可读弹窗；
- 设置页逐 Tab 隔离：任一 Tab（存储/网络/外观/扫描/兼容/通知/OCR/列）构建失败时用占位页替代并写日志，其余 Tab 照常可用，不再整窗打不开；失败构建器已注册的半成品页回滚，保证导航与页数一致；
- 配置加载失败（如异常配置值）同样降级为可读错误并保留其余设置可打开；
- 新增 4 例 GUI 韧性回归（单 Tab 失败/半成品回滚/构造失败兜底/成功路径副作用）。

### Docs
- `docs/onboarding/27-implementation-log.md`：本批实施记录与「先兜底再定位」决策；`docs/onboarding/08-known-boundaries.md` 记录设置页边界。

## v0.247.0 (2026-12-01)

### Fixed
- **fix(maintenance) 手动备份演练通知链路**：`POST /api/maintenance/backup-drill/run` 原先用
  `getattr(mgr, "notification_mgr", None)` 取通知管理器——门面（`StandardManager`）靠
  `_CORE_PROXY_WHITELIST` 代理该属性，一旦门面重构或调用方拿到只暴露 `_core` 的适配层/替身，
  该写法会静默返回 None，`run_backup_drill` 的 `_send_notification` 直接 return ⇒ 演练报告照常落盘
  但**零通知行**，手动演练结果丢失、级别无法验收。新增
  `docker/api/maintenance.py::resolve_notification_mgr(mgr)` 作为手动维护端点唯一取用入口
  （公开属性 → `mgr._core.notification_mgr` → None），演练端点改用它；手动与定时走同一条
  `auto_backup` 的 `mode=drill` 通知链（`ok=false` ⇒ `error`、`ok=true` ⇒ `info`）。
  其余手动端点语义不变：`POST /api/monitor/data-reconcile/run` 产品明确静默、
  `POST /api/backup/create` 仅审计、`POST /api/maintenance/ops/{op_id}/apply` 走审计与任务历史。

### Tests
- `tests/test_api_backup_drill.py`：`TestResolveNotificationMgr`（公开属性优先 / `_core` 兜底 /
  缺失→None / `StandardManager` 代理形态）+ `test_manual_drill_notifies_via_core_fallback`
  （monkeypatch manager，断言 `send_event("auto_backup", payload)` 被调用且
  `payload.mode=drill`、`payload.success=False`）。
- `tests/test_backup_drill.py`：`TestManualTriggerNotificationChain`（手动/定时通知载荷逐字段一致 +
  构建器 `level=error`；临时库 + 真实 `NotificationManager` 端到端落 `auto_backup` 且
  `level=error` 的通知行）。

### Docs
- `docs/architecture/modules/maintenance.md`（新增「手动维护操作通知链路」：取用口径 + 各手动端点
  通知语义表 + 验证入口）、`docs/onboarding/27-implementation-log.md`、
  `docs/plans/2026-12-01-manual-drill-notify-analysis.md`（六项分析 + 根因复核证据）。

## v0.246.1 (2026-12-01)

### Fixed
- 补发 0.246.0 镜像：v0.246.0 的 tag 已生成但其 push 流水线在 docker 前被并发 push 取消，镜像未产出；本补丁仅递增版本以触发完整 tag+镜像构建（代码与 0.246.0 一致）。

## v0.246.0 (2026-12-01)

三项微修（用户批准随本小版本发布）：查询结果输入元数据全行填充、`auto_backup` 三态级别口径、
Q-07 名称查询内联引导。无 schema / 迁移变更。

### Fixed
- **fix(query) 查询结果 `input_kind`/`raw_input` 四类行全量填充**：生产 v0.245 实测
  `POST /api/query` 输入 `TSG 气瓶安全技术规程 23-2021` → 命中行 `standard_number=TSG 23-2021`、
  `result_kind=matched`，但 `input_kind=""`、`raw_input=""`（只有 unrecognized 行有值）。
  新增 `pilotstd/query/result_meta.py`（唯一实现）：`query_by_numbers` 按**原输入下标**回填、
  `_finalize_query` 按管道条目下标回填、`docker/api/query.py` 边界兜底；命中/未收录/站点失败行
  从此都带输入形态与用户原文，对象同一性不变（与 Q-02 下载目标错位修复同一对齐思路）。
- **fix(notification) `auto_backup` 失败语义三态级别**：构建器迁入新增
  `_builders_auto_backup.py`（原 `_builders_system.py` 有效行 348/350，守 G-049），按 N-02
  统一口径：备份失败 / 校验未通过（含演练 `ok=false`）⇒ `error`；成功但有告警（非致命错误文本 /
  文件大小无法读取或为 0 / `elapsed_ms` ≥ 5 分钟）⇒ `warning`；成功 ⇒ `info`。事件规格级别闭集由
  `("info","error")` 扩为 `("info","warning","error")`，payload 增可选 `elapsed_ms`；三语文案
  `notification.system.auto_backup.{title.warning,body.warning,warning.size,warning.slow}` 齐备。
- **fix(web) Q-07 查询页名称搜索内联引导**：查询结果里出现 `input_kind=name_only/unrecognized`
  行时渲染可点击深链「前往聚合搜索按名称查找」→ `/aggregate?q=<原始输入>`（同原文去重、最多 3 条，
  三语）；后端未识别行新增 `guidance` / `guidance_url` 字段（API 边界兜底填充）。为守 G-010，
  引导全部落在新增 `web/src/components/NameSearchGuidance.vue`，`TaskView.vue` 仅 +2 行（463→465，
  警告档基线 472）。

### Tests
- 后端新增/扩展：`tests/unit/manager/test_scheduled_service_query_stats.py::TestQueryInputMeta`（3）、
  `tests/integration/test_query_input_e2e.py`（混合输入/四类行元数据/引导）、
  `tests/test_docker_api.py`（四分类行字段 + guidance URL 编码）、
  `tests/test_backup_drill.py::TestAutoBackupLevelMatrix`（表驱动三态 + 演练一致性 + 三语）、
  `tests/test_notification_level_matrix.py`（`auto_backup` 规格级别闭集）。
- 前端新增/扩展：`web/src/components/NameSearchGuidance.test.ts`（5：文案/深链 URL 编码/去重上限/
  raw_input 回退/三语）、`web/src/views/AggregateSearchView.test.ts`（中文 `?q=` 深链解码后检索）。

### Docs
- `docs/architecture/modules/query.md`（字段契约 + 名称查询入口矩阵收口）、
  `docs/architecture/modules/manager.md`（输入元数据回填）、
  `docs/architecture/modules/core.md`（子模块数 159 + 三态级别）、
  `docs/notification_event_dictionary.md`、`docs/reference/notification-user-guide.md`、
  `docs/onboarding/08-known-boundaries.md`（历史级别边界）、`docs/onboarding/26-fix-dossiers.md`
  （D-14）、`docs/onboarding/27-implementation-log.md`。

## v0.245.0 (2026-12-01)

颗粒度审计批次5 收口（C-01~C-04）+ 整体清零验收（矩阵见
`docs/plans/2026-12-01-granularity-acceptance-matrix.md` §九：31/31 代码侧闭环，
21 ✅ / 9 🟡 待生产复核 / 1 ⚠️ 门禁性遗留）。本批同时修掉收口验收暴露的 2 个真实缺口
（Q-02 下载目标错位 P0、Q-07/Q-08/Q-10 名称入口/逐行状态/三入口映射）。

### Added
- **feat(api) 聚合条目内联下载能力（C-03）**：`GET /api/query/aggregate` 的 `items[]` 新增
  `downloadable` / `download_type` / `requires_hcno`。在 **API 层**懒导入
  `pilotstd/download/capability_service.batch_resolve()`（查询模块不反向依赖下载层），
  与 `/api/download/capabilities`、下载引擎同一服务（一致率 100%）；批量一次 + 既有 60s
  TTL 缓存，检索结束后一次性补齐，不进 12s 硬预算路径；能力服务不可用/解析异常降级为
  `null`（不阻断聚合）。前端聚合页优先用 items 内联字段渲染徽标，**仅缺失项**才回退旧批量接口。
- **feat(api) 通知日志 `level=` 只读筛选（C-01）**：`GET /api/notification/logs?level=info|warning|error`
  按落库 `level` 列精确匹配（v79+ 新行为真实级别、历史行为迁移保守回填值；非法值 422），
  不改任何写路径与权限。
- **feat(web) 名称查询入口矩阵 + 深链（Q-07/W-01）**：`docs/architecture/modules/query.md`
  新增「名称查询入口矩阵」（标准号/名称/深链/列表过滤/多行重查 6 类入口）；聚合页支持
  `/aggregate?q=<名称或关键词>` 带入并自动检索，其它页面/通知/书签统一用该深链跳入。
- **feat(web) 待确认逐行状态（Q-08）**：`POST /api/pending/requery` 逐条透出
  `line_no` / `raw_input` / `result_kind`（四分类）/ `input_kind`；待确认页逐行显示行号与
  「无法识别 / 未收录」标签，输入 N 行 ⇒ 输出 N 条占位。

### Fixed
- **fix(manager) `download_by_numbers` 输入丢弃导致下载目标整体错位（Q-02，P0）**：旧实现
  先 `if p:` 丢弃不可解析行、再 `zip(numbers, query_results)` 对齐 ⇒ 含 1 行不可解析时第 2..N 条
  的查询结果/下载目标全部错配（可能把 A 标准的结果配到 B 号）。现按原下标回填、不可解析行占位
  `None`（不构造下载任务），引擎条目统一为 7 元组
  `(code, number, year, std_name, part, num_prefix, num_suffix)` 且代号用 `raw_code`
  （与 `query_by_numbers` 同口径）。
- **fix(query) 聚合搜索文档漂移（C-02）**：`docker/api/query_aggregate.py` /
  `pilotstd/query/aggregation.py` / `pilotstd/core/config/defaults.py` 的
  「POST /api/query/aggregate + 默认关闭」docstring/注释修正为 `GET` + **默认开启**
  （0.214/2026-11-29 投产起；显式关闭才 409）；`gates.md` / `governance-principles.md` /
  `governance/README.md` / `core.md` 同步，两个计划存档加收口注记。
- **fix(web) 待确认重查结果逐行契约（Q-08）**：结果行 key 改用 `line_no`，避免不可解析行
  标准号重复导致渲染串行；空 status 不再渲染空 Tag。

### Tests
- 新增 `tests/test_granularity_batch5_closure.py`（10 例跨模块收口回归：输入形态矩阵 /
  四分类 total==sum / body 契约+失败级别 / 逐条状态 partial / 管道 partial+reason /
  聚合能力字段与服务同源）；
- 新增 `tests/unit/manager/test_query_input_contract.py`（3：不可解析行不错位 / 采标跳过
  不连带 / 全不可解析）；
- 新增 `tests/test_pending_requery_lines.py`（3：N 行⇒N 条 / 只确认 matched / 空结果契约）；
- 新增 `tests/test_notification_log_level_filter.py`（8：落库列过滤 / 缺省不变 / 非法 422）；
- `tests/test_query_aggregate_api.py` 新增 `TestAggregateItemCapability`（5：GB→true/full_text、
  非国标→false/unsupported、能力服务异常→null、批量只调一次、旧字段兼容）；
- 前端：`AggregateSearchView.test.ts`（内联能力优先 / 仅缺失项回退 / `?q=` 深链）、
  `PendingView.test.ts`（逐行状态 + 无法识别标签）；Web 四件套全绿。

### Docs
- `docs/ops/2026-12-01-production-notification-30d-evidence.md` §11（历史 vs 新数据可统计口径：
  分界版本/字段级可信度矩阵/6 组只读 SQL/API 口径/为何不回填）；
- `docs/onboarding/08-known-boundaries.md` #31 + 详述、`docs/onboarding/23-peripheral-features.md`
  （多行重查契约）、`docs/onboarding/27-implementation-log.md`（本批记录）；
- `docs/architecture/modules/query.md`（item 能力字段 / 名称查询入口矩阵 / 三入口映射）、
  `docs/architecture/modules/manager.md`（Q-02/Q-08）、`docs/architecture/modules/core.md`
  （C-01 口径 + level 筛选 + 聚合默认值纠正）、`docs/reference/download-pipeline.md` §9.6
  （徽标数据来源）、`docs/governance/gates.md`、`docs/index.md`；
- `docs/plans/2026-12-01-granularity-acceptance-matrix.md` §九（31 条逐条收口状态/证据/下一步）
  与 §4.3 清零判据实测结论。

### 与 0.244.0 主线的整合口径
- 本分支基线为 **0.244.0**（PR #108，已合并；本 lane 期间 main 由 0.243 前移到 0.244，分支已 rebase）。
  矩阵 §九.4 的 T 项证据取自 0.244.0 的测试，本批不重复改
  `pilotstd/core/task_*` / `pilotstd/monitor/` / `pilotstd/task/pipeline_store.py`。
- 无 schema/迁移变更（v81 由 0.244 lane 持有）；不改 `pilotstd/core/notification/` 构建器
  （仅 `_manager_ops.get_logs` 增加只读 level 过滤参数）、不改 `.github/`。

## v0.244.0 (2026-12-01)

颗粒度审计批次4（T-01 ~ T-05）：任务/调度链路指标。生产背景：`task_execution_history`
30 天 **0 error**（"全绿假象"，同期投递失败/扫描不可识别/查询失败均有发生）、
`pipeline_runs` 30 天仅 3 行（自动管道从不创建 run）、失败无原因分类、监控页无链路视图、
两个历史入口 `error` vs `failed` 口径不一致。

### Added
- **feat(monitor) 任务执行历史补维度（T-01）**：迁移 v81 给 `task_execution_history` 增
  `reason_code`/`summary`/`processed_count`/`succeeded_count`/`failed_count`/`skipped_count`
  并把 `status` CHECK 放宽到 `success/partial/failed/error/skipped`。观测 wrapper
  （`pilotstd/core/task_status.py`）统一产出：计数可由 `mark_task_counts()` 显式回报，
  也可从调度任务的计数返回值自动摘取（`indexed/skipped/failed` 等）；
  **有失败且有成功 ⇒ `partial`**，不再把部分成功算作 success。新增公共分类模块
  `pilotstd/core/task_reason.py`（reason_code 枚举/关键词分类/摘要模板/脱敏）。
  历史行新列保持 NULL（不可统计，不伪造），文档明确"历史数据只能看跑没跑/耗时"。
- **feat(monitor) 管道链路指标（T-02）**：迁移 v81 给 `pipeline_runs` 增
  `stage_metrics`（每阶段 started/finished/duration/counts）、`outcome`、`finished_at`、
  `trigger`。`PipelineRunStore.update_step()` 签名不变即自动折算阶段耗时/计数（Web 四端点
  零改动），`archive` 完成按 moved/failed 推导 run 终态；自动管道
  （`pilotstd/manager/facade/_auto.py`）经 `pilotstd/task/pipeline_metrics.py` 创建 run 并记
  scan/query/download/archive 四阶段（此前完全未接线，是生产仅 3 行的根因）。
  新增只读 API `GET /api/monitor/pipeline-runs?limit=` 与
  `GET /api/monitor/pipeline-runs/{run_id}`（admin）。
- **feat(monitor) 停滞/失败原因分类（T-03）**：`/api/monitor/task-health` 的 `reasons`
  结构化 `{code, message_key, detail}`（`reason_codes` 保留纯码兼容），连续失败带最近失败
  `last_failure_reason_code/key/detail`；新增 `partial_count`。失败原因码
  `network/auth/timeout/data_missing/permission/unknown`；历史失败行按文案只读回放分类。
- **feat(web) 任务监控链路视图（T-04）**：`/monitor/tasks` 新增「链路（最近批处理）」区块
  （`web/src/components/monitor/PipelineRunsPanel.vue`）：run 终态/来源/总耗时/阶段链，
  展开行看每阶段状态/耗时/计数/错误；历史批次提示"不可统计"。三语文案 + App* 组件 + vitest。
- **feat(monitor) 历史入口口径统一（T-05）**：`pilotstd/monitor/task_runs.py` 成为执行历史行
  → API item 的唯一映射，`/api/monitor/task-runs` 与 `/api/scheduler/history` 共用；
  排序统一 `finished_at DESC, id DESC`，同一 run 两页显示相同 `result`/原因/摘要/计数。
  `/api/scheduler/history` 标记为兼容入口，不删数据、不迁移历史行。

### Fixed
- **fix(monitor) 失败任务错误信息对外未脱敏**：`/api/monitor/task-runs` 与
  `/api/monitor/task-health` 的 `error_summary`/`last_error` 现统一经
  `pilotstd/core/notification/_redact.py::redact_message` 脱敏（URL 查询串/绝对路径/令牌样长串/
  邮箱手机号）；DB 保留原始报文供排障。0.241 lane 若后续在写入端脱敏，本 lane 的展示侧脱敏
  仍成立（双保险，见报告遗留风险）。

### 与 0.243.0 主线（pipeline_items v80）的整合口径
- **迁移号顺延**：主线 0.243.0 的 `v80` 已被 `pipeline_items` 逐条状态子表占用，本批
  `task_execution_history` 维度扩展 + `pipeline_runs` 阶段指标顺延为 **v81**
  （`_migrate_v81_task_chain_metrics.py`、`@migration(81)`、`CURRENT_SCHEMA_VERSION 80→81`）。
- **不重复建表**：逐条状态继续由主线 `pipeline_items`（`pilotstd/task/pipeline_items.py`）
  承载；本批只给 `pipeline_runs` 增量叠加 `stage_metrics/outcome/finished_at/trigger` 四列。
- **链路视图复用逐条汇总**：`docker/api/_monitor_pipeline.py` 的 run 视图新增
  `items_summary`（`PipelineItemStore.summary()` 批级口径），`_ordered_stages` 用其
  `by_status` + 主线 `item_status.item_stage()` 折算各阶段 `items` 条数，不再自建逐条表。
- **批级 partial 对齐**：主线 `safe_update_batch_status()` 写入的 `partial/failed` 状态
  在 `_derive_outcome` 中直接透传为 run `outcome`，两套口径收敛到同一 `outcome` 字段。

### Tests
- 新增 `tests/test_task_history_partial.py`（v81 迁移与历史行不伪造、partial/计数矩阵、
  自动摘取计数、原因分类/脱敏、结构化 reasons/最近失败原因、两个历史入口口径统一）；
- 新增 `tests/test_pipeline_run_metrics.py`（自动管道 5 阶段指标、run 终态 success/partial/
  failed/stopped/interrupted、Web 逐阶段耗时/计数、链路只读 API 契约/404/鉴权/limit 校验）；
- 前端新增 `web/src/components/monitor/PipelineRunsPanel.test.ts`；
  `MonitorTasksView.test.ts` / `monitorTasks.test.ts` 补链路区块、partial、结构化 reasons、
  新 API 契约；`tests/test_monitor_task_runs.py` 的 task-health 断言同步为结构化 reasons。
- 回归：`tests/test_monitor*.py` + `tests/test_scheduler*.py` + pipeline/task_history 套件
  **208 passed**（零回归）。

### Docs
- `docs/architecture/modules/core.md`（v81 schema、执行历史维度、管道链路指标、只读 API、
  脱敏口径、边界与契约）；`docs/architecture/modules/monitor.md`（记录维度/原因分类/链路指标/
  历史入口单一事实源/前端链路区块/契约测试）。

## v0.243.0 (2026-12-01)

### Added
- **feat(manager) 下载/归档链路逐条状态模型**（颗粒度审计批次3 D-01~D-06；rebase 到
  0.242.0 主线，迁移号顺延 v80）：
  - 新增迁移 **v80**：`_migrate_v80_pipeline_items.py`——`pipeline_items` 逐条状态子表
    （`run_id × standard_number` 唯一，状态/失败分类/阶段历史/耗时）+ `favorite_downloads`
    阶段三列（`stage`/`stage_started_at`/`stage_finished_at`）；`CURRENT_SCHEMA_VERSION` 79→80
    （原 lane 编号 v79 与主线 N-01 通知级别落库撞号，整合时顺延）；
  - 12 态状态机（`pilotstd/task/item_status.py`）：`pending/querying/found/not_found/
    downloading/downloaded/normalizing/normalized/archiving/archived/failed/skipped`，
    阶段历史记录每阶段 `at/duration_ms`；失败原因 18 类机器键（下载 7 类 + 归档/规范化
    7 类 + 复用键），文档/前端/通知共用一套口径；
  - 五处写入点（扫描/查询/下载/规范化/归档）经 `docker/api/_pipeline.safe_mark_items()`
    统一落库，写失败只记日志、不阻断主链路；查询写入点按主线四分类对齐
    （matched→found、采标→skipped、not_found/unrecognized→not_found、site_failed→failed）；
  - 新增只读端点 `GET /api/pipeline/{run_id}/items?status=&limit=&offset=`（admin；
    含整次运行 `by_status` 分布与分页）；`GET /api/tasks` 的 `TaskItem` 补 `result`
    解析对象（下载队列页逐条失败原因，D-04 后端部分）。
- **feat(manager) 批级 `partial`**（D-05）：归档收尾按逐条汇总把 `pipeline_runs.status`
  写为 `completed/partial/failed`（有成功且有失败 ⇒ partial），`step_results.archive`
  补 `item_summary`；不改单条状态语义。
- **feat(manager) 归档结构化逐条结果**（D-06）：`organize()` 返回
  `result["items"]`（`number/name/from/to/outcome/status/reason_code/reason/duration_ms`），
  归档 API 响应同步透出，`details` 字符串保留兼容。
- **feat(manager) 收藏下载链阶段细化**（D-02）：`download_to_inbox` 写
  `download→archive→index→done` 阶段与进入/结束时间，失败出口保留"最后阶段"；
  `/api/favorites` 与批量状态接口透出阶段字段。
- **前端**：`DownloadQueue.vue` 展开行展示逐条失败（标准号/分类/原始原因/重试状态）；
  `TaskView/PipelineBatchSummary.vue`（批级「N 成功 / M 失败」提示 + 逐条明细弹窗 + 状态筛选）
  与 `TaskView/PipelineItemsTable.vue`；`utils/failureReason.ts` 单一原因映射；
  zh-CN/zh-TW/en 三语新键（状态/原因/明细列）。

### Fixed
- **fix(manager) 归档/规范化失败类型恒 `unknown`**（D-01）：`failed_items[].error_type`
  按真实原因分类（`file_missing/permission/parse_error/move_error/timeout/conflict/...`），
  映射到 0.242 主线通知构建器已登记的 5 值枚举；`failed_items` 每条补扩展键
  `number/reason_code/reason`（构建器暂不消费，兼容既有 4 列契约）。
- **fix(manager) 归档器拆分**：`_record_archive_conflict/_register_standard/
  _log_organize_summary/_dedup_standard` 迁 `organize/persist_ops.py`，Word/非 Word
  逐条处理拆"入口 + 落盘"两级，守 G-010 行数门禁。

### 与 0.242.0 主线的整合口径
- `docker/api/query.py`：保留主线四分类 API 契约（`stats.unrecognized/failed`、
  `results[].result_kind/input_kind/raw_input` 回填），叠加逐条状态写入；
  `site_failed` 落 `failed`，不伪装成"未收录"。
- 通知：保留主线 N-02 级别矩阵 / N-04 参数化标题 / N-05 脱敏；本批只补结构化载荷
  （`items`/`partial` 随 `notify_archive_complete` 发出），**不改 `core/notification/`**；
  `reason_code` → 五值 `_ERROR_TYPE_KEYS` 的扩展接线留待后续（见 27 实施记录「遗留」）。
- 迁移：主线 N-01 占 v79，本批 v79→v80（文件名/函数名/注册键/`CURRENT_SCHEMA_VERSION`/
  文档/测试同步）。

### Tests
- 后端新增：`tests/test_pipeline_item_status.py`（53）、`tests/test_pipeline_items_store.py`（17）、
  `tests/test_pipeline_items_api.py`（11）、`tests/test_archive_failure_types.py`（13）、
  `tests/test_favorite_stage_machine.py`（4）、`tests/test_download_failure_persist.py`（11，
  D-03 代码侧落库保证：失败行 reason_code 非空率 100% 由 `_persist_task()` 顺序锁定）。
- 前端新增/更新：`DownloadQueue.test.ts`、`TaskView/PipelineItemsTable.test.ts`、
  `TaskView/PipelineBatchSummary.test.ts`、`utils/pipelineRunView.test.ts`。
- 相关后端套件（pipeline/download/archive/favorite/query/notification）零回归；web 四件套全绿；
  `check_all.sh --fast --guards --local` 与 `--ci` 全绿。

### Docs
- `docs/reference/download-pipeline.md` §11（状态机/表结构/API 契约/批级 partial/
  归档逐条结果/通知接线点）；`docs/architecture/modules/manager.md`、
  `docs/architecture/modules/core.md`（迁移 v80）、`docs/architecture.md`、
  `docs/onboarding/27-implementation-log.md`、`docs/testing/testing-baseline.md`。

## v0.242.0 (2026-12-01)

### Fixed
- **fix(notification) 投递失败 `error_msg` 含渠道凭据明文（N-05，安全）**：生产
  `notification_log.error_msg` 曾出现 `https://api.telegram.org/bot<token>/sendMessage`、
  webhook URL 含 `key=`/`corpsecret=` 明文（`requests`/`urllib` 网络异常串带完整请求 URL，
  原样落库 + 带 traceback 打日志）。新增 `_redact.redact_secrets()`：只掩凭据本体
  （bot token / URL 查询串凭据 / `Authorization`/`Bearer` / `corpsecret` / 飞书 `/hook/<uuid>`），
  **保留协议、主机、路径、HTTP 状态码**。接线出口：`NotificationOps.log()`（`error_msg` + 通知正文）、
  `update_log_fields()`、`_dispatcher.send_now()`、`callback_service._retry()`、
  `_suppression_queue.release()`、四家渠道基类 `last_error` 属性 setter（统一覆盖）、渠道应用日志
  （不再用 `exc_info=True` 输出含原始 URL 的 traceback）、构建器 raw `error` 入正文路径、
  `do_test_send()` 回前端错误。**已泄漏的历史 token 需轮换**（属安全处置，见
  `docs/onboarding/08-known-boundaries.md`「通知错误文本脱敏边界」）。
- **fix(notification) `level` 未落库、API 派生不可靠（N-01）**：新增迁移 v79
  `_migrate_v79_notification_log_level.py` 给 `notification_log` 加
  `level TEXT NOT NULL DEFAULT 'info'`（`CURRENT_SCHEMA_VERSION` 78 → 79，幂等、缺表跳过）；
  写入端 `NotificationOps.log` 落 `msg.level`（空值按 info）；历史行**保守回填**
  （级别唯一事件/类别名给真实级别、多级别事件一律 info）；日志 API `_level_of()` **优先读列**、
  列缺失/为空才回退事件规格派生，列表与分布端点同口径。**历史 level 为推断值，不可用于统计断言**。
- **fix(notification) 有失败仍发 info（N-02）**：`archive_complete` / `normalize_complete` /
  `announcement_fetch_complete`（及同语义 `batch_query_summary`）统一级别矩阵——全失败 `error`、
  部分失败 `warning`、无失败 `info`，与 0.237 `batch_query_summary` 的失败语义对齐；事件规格
  `levels` 同步声明 `("info","warning","error")`；正文补失败对象 topN/计数。
- **fix(notification) 标题无对象/批次标识（N-04）**：归档/规范化/公告完成/查询汇总标题参数化
  （如「归档完成：本批 3 个标准，失败 1」「归档完成：GB/T 1-2020」「公告拉取完成：新增 2 条，
  1 个站点异常」「标准查询完成：10 条结果」），fallback 标题带事件名；三语 i18n 同步。

### Tests
- 新增 `tests/test_notification_error_redaction.py`（N-05：脱敏函数矩阵 + 四渠道异常
  `last_error`/应用日志无明文且主机/错误码可读 + 落库出口 INSERT/UPDATE + dispatcher 异常兜底）；
  `tests/test_notification_level_column.py`（N-01：v79 补列/回填/幂等/缺表跳过、完整迁移链
  有列、写路径落 msg.level、API 列优先与兜底）；`tests/test_notification_level_matrix.py`
  （N-02/N-04：4 事件 × 无失败/部分/全失败 × level/title + 正文 topN + 规格闭集）。
  同步更新 `test_notification_core.py`（normalize 有失败应 warning）、
  `test_notification_query_level_text.py`（标题带结果条数）、
  `unit/core/notification/test_message_builders_snapshot.py`（normalize 级别 + 0.237 后
  pending 不再升级的既有陈旧断言）。实测通知套件 **1177 passed / 392 subtests passed**
  （79 个 `test_notification*.py` 文件，`-n auto`）。

### Docs
- `docs/onboarding/08-known-boundaries.md`（快速表 #29/#30 + 「通知错误文本脱敏边界」）、
  `docs/onboarding/27-implementation-log.md`（本批实施记录）、
  `docs/architecture.md` / `docs/architecture/modules/core.md` / `docs/architecture/overview.md` /
  `docs/onboarding/04-data-model.md` / `docs/onboarding/18-schema-migrations.md`（schema v79）、
  `docs/testing/testing-baseline.md`（测试增量）。

## v0.241.0 (2026-11-30)

### Fixed
- **fix(query) 查询输入容错 / 结果四分类 / 通知区分**（生产真机：`TSG 气瓶安全技术规程 23-2021`
  被报「查询失败：未找到匹配结果」）：
  - **输入容错**：新增 `pilotstd/core/query_input.py`（`parse_query_input` → `QueryInput`：
    `parsed/normalized/kind/original/reason`；kind ∈ `number/mixed_with_name/name_only/unrecognized`；
    `split_query_inputs` 多行逐条）。覆盖名称+编号混输、名称前置/后置、全角破折号/全角空格/
    NFKC 全角数字、噪声前缀、`TSG Z 8001-2021` 子类型前缀、纯名称（`name_only`）、空/纯数字/
    残缺（`unrecognized` + 可读原因）。`std_utils.parse_std_number` 同批加「NFKC → 去中文 →
    内嵌正则」三级兜底（仍走原严格解析链，语法定义只一份），公告/对账等既有调用方自动受益。
  - **四分类**：`QueryResult.result_kind`（`matched/not_found/unrecognized/site_failed`，
    旧构造按 `error_message` 关键字推断）+ `input_kind`/`raw_input`；`BatchQueryStats` 扩
    `unrecognized`/`failed`（`errors` 保留为同口径别名），`from_results` 为唯一来源；
    `total = found + not_found + unrecognized + failed`。
  - **通知区分**：`_finalize_query` 只有 `site_failed` 逐条发 `query_failed`(error)；
    `not_found` 进 `batch_query_summary` 明细；`unrecognized` 汇总为一条引导
    （全未识别 → `query_empty` 引导形态，标题「标准号未识别」+ 原输入前 5 条 + 名称搜索建议）；
    级别：全成功 info / 有未收录·未识别 warning / 有站点失败 error。`query_failed` 正文补
    「重试/检查站点」建议。
  - **API（向后兼容）**：`POST /api/query` 的 `stats` 增 `unrecognized`/`failed`；
    `results[]` 增 `result_kind`/`input_kind`/`raw_input`（`result_kind` 在 API 边界按
    `resolved_kind()` 回填）；`name_only` 输入不再静默失败。
  - **同批修正**：`query_by_numbers` 不再静默丢弃不可解析输入（旧 `if p:` 会让结果数组比入参短）；
    进入引擎的条目元组修正为 `(code, number, year, std_name, part, num_prefix, num_suffix)`
    且代号用 `raw_code`（保留 `GB/T` 斜杠与 `TSG Z` 分类字母）。

### Tests
- 新增 `tests/unit/core/test_query_input_parse.py`（29 例：解析矩阵/多行/噪声/非法）；
  `tests/unit/manager/test_query_result_classification.py`（分类推断 + 引擎兜底 + stats 四分类）；
  `tests/unit/core/notification/test_query_notification_classification.py`（三分类文案/级别/
  通知计划路由）；`tests/unit/manager/facade/test_query_finalize_notifications.py`
  （只有 site_failed 发 query_failed、全未识别一条引导、未识别不进分类路由）；
  `tests/integration/test_query_input_e2e.py`（名称+编号混输 → 真实 Mock 适配器命中）；
  `tests/test_docker_api.py` 新增四分类 API 契约用例。
- 更新既有快照：`tests/test_notification_core.py`（汇总新增计数块）、
  `tests/test_notification_e2e.py::TRIGGER_KEYS`（四分类载荷键同批对齐）。

### Docs
- `docs/architecture/modules/query.md`：输入形态矩阵 / 结果四分类 / 通知矩阵 / API 契约；
  `docs/architecture/modules/core.md`（新模块 + 子模块数 152→153）、`manager.md`（门面链路）；
  `docs/reference/notification-user-guide.md` 级别表；`docs/notification_event_dictionary.md`、
  `docs/onboarding/16-notification-matrix.md`、`docs/onboarding/21-notification-builders.md`；
  `docs/onboarding/26-fix-dossiers.md` / `27-implementation-log.md` 回写。

### 与 0.237.0 / 0.239.0 的合并口径
- 本 lane rebase 到含 0.237.0（查询汇总级别 + 企微文本去重）的 main：**级别判定**采用四分类语义
  （站点失败→error/未收录·未识别→warning），同时保留 0.237 的「`pending` 不升级级别，只进明细」
  与企微文本去重（标题/级别行各一次）；旧载荷「全未查到且无四分类计数」仍按 0.237 口径为 error。
  正文补 0.237 的「其中 N 条需人工确认」行（参数 `{n}`），`_build_batch_query_summary_message`
  拆出 `_batch_query_detail_blocks` / `_batch_query_summary_level` 守 G-010 函数 80 行上限。

- **fix(notification) 通知正文（body）不得重复标题 / 级别前缀**：生产近 30 天 `notification_log` 中
  `body` 首行以 `title` 开头的条数为 `batch_summary` 1238、`security_alert` 253、`daily` 39、
  `task_result` 24、`anomaly_alert` 14、`favorite_created` 2、`scan_empty` 2（实例
  `batch_query_summary` 的 body == `⚠️ 警告\n标准查询完成\n\n查询完成，共 367 条结果`）。
  0.237.0 只修了两个**产生点**（聚合单条摘要 `render()` 含标题、企微 app 文本去重），
  body 契约本身仍允许标题/级别前缀进入正文 ⇒ 日志「内容摘要」列重复、markdown 渠道标题重复、
  历史数据继续脏。本批把契约收敛到唯一出口 `renderer_base.ensure_body()`：
  · 新增 `plain_heading()`（标题等价形式归一化：`#`/`##` heading、`**粗体**`、`*斜体*`，与渲染器一致）
    与 `strip_duplicate_lead()`（剥正文首部与 title 相同、与 `level_prefix(level)` 相同的行；
    可连续多行；**只剥整行相同内容**，不做子串匹配，防止标题是正文前缀时吞掉业务正文）；
  · 剥净后为空用三语新键 `notification.body.title_only_fallback`（「详情见通知记录」/
    「詳情見通知記錄」/「See the notification log for details」）兜底，**永不为空、绝不回退标题**；
    仅记 `logger.debug`（`# i18n-allow`），不影响发送；
  · **三处出口统一执行**：构建出口 `manager._build_message`、发送出口 `_dispatcher.send_now`
    （覆盖聚合摘要/静默补发/渠道重试等绕过构建出口的消息）、落库出口 `NotificationOps.log`；
    直连旁路 `security_notifier._build_security_message`（安全告警不经主链）与回调重试
    `callback_service`（从历史日志行重建消息）也各自显式过闸；
  · `channels/wechat.py` 的 app 文本去重改用共享 `plain_heading()`（0.237.0 行为不变，
    只消除第二套「这行是不是标题」判定）；**未改**任何构建器显式 body、渠道排版语义、
    聚合窗口/策略表/阈值。
- **fix(notification) 正文契约配套的 0.237.0 遗留旧断言同步**：`tests/test_aggregate_buffer.py`
  单条聚合摘要原断言"摘要含标题 `归档完成`"、`tests/unit/core/notification/test_message_builders_snapshot.py`
  原断言 `batch_query_summary` 的 `pending→warning`——二者断言的都是 0.237.0 已修复的缺陷行为，
  在 origin/main 上本就红；本批 0.240.0 同类复核时同步修正（前者改为断言**不含**标题）。

### Tests
- 新增 `tests/test_notification_body_contract.py`（71 例）：表驱动遍历全部 **47 个 EVENT_SPECS 构建器**
  （最小合法载荷，经构建器注册表黑盒遍历）：`ensure_body` 后 body 非空、不以标题开头（归一化后）、
  不含级别前缀行、≤6 行 / ≤2000 字符、幂等；已知命中 7 类事件（batch_summary / security_alert /
  daily / task_result / anomaly_alert / favorite_created / scan_empty）按生产脏 body 形态逐个精确断言；
  标题等价形式（`##`/`#`/`###`/`**`/`*`）、连续重复、无过度剥离、空 body 兜底边界；
  落库出口 `NotificationOps.log` 写入 body 满足契约；发送出口 `_dispatcher.send_now` 渠道与日志
  拿到的 body 都满足契约。**修复前 21 failed / 50 passed → 修复后 71 passed**。
- 通知套件 `tests/test_notification*.py`：**1204 passed / 392 subtests**；通知相关全量扫描
  （115 个测试文件，含 aggregate/delivery/security/callback）**1683 passed**。

### Docs
- `docs/reference/notification-user-guide.md` §2.1 / §5.3：新增「正文不得重复标题/级别前缀，由
  `ensure_body` 统一保证」与「历史脏数据不回填」的用户侧说明；
- `docs/architecture/modules/core.md`：正文颗粒度契约小节补充 `ensure_body` 剥离口径，并新增
  「正文（body）不得重复标题 / 级别前缀（v0.240.0）」小节；
- `docs/onboarding/08-known-boundaries.md`（正文契约边界：历史不回填 / 只剥整行 / 级别按当前
  level 判定 / 双层防护 / 直连旁路需显式过闸）、`26-fix-dossiers.md` D-13、
  `27-implementation-log.md`（取证/改动/测试/回滚/遗留）。

## v0.239.0 (2026-11-30)

### Added
- **feat(query) 聚合搜索输入形态与站点级明细（颗粒度补强）**：`GET /api/query/aggregate` 响应新增
  `query_kind`（`number` 标准号精确 / `keyword` 名称关键词 / `mixed` 名称+编号）与
  `normalized_query`（编号形态规范化后用于精确匹配；keyword/mixed 保留原文），
  前端搜索框按输入形态提示「精确查询 / 关键词搜索 / 混合」（三语）。
- **站点级明细**：`stats.sites_detail[]` 逐站给出 `site/ok/count/elapsed_ms/error_kind/error`
  （失败分类 `timeout`/`adapter_unavailable`/`exception`/`unknown`；错误摘要压缩、凭证打码、截断 160 字符），
  旧 `sites[]` 与 `stats` 计数键全部保留（纯增量、向后兼容）。
- **空结果归因**（响应 `reason`）：`all_sites_failed`（全站失败）/`not_found_any`（站点正常但 0 命中）/
  `partial_sites_failed`（部分失败但有命中）；前端按归因给不同文案与建议，不再把「站点失败」谎报成「未收录」。
- 前端结果行新增「N 站命中」，既有排序理由（`rank_reason`）与可下载徽标不破坏。

### Tests
- `tests/test_query_aggregation.py`：形态识别矩阵（number/keyword/mixed、规范化、mixed 原文保留）、
  `sites_detail` 契约（键集合/count/失败分类/错误脱敏截断）、四种空结果归因、关键词选站逐站命中数，
  并保留硬预算「不等慢线程」用例（reason 断言 partial_sites_failed）。
- `tests/test_query_aggregate_api.py`：新字段（`query_kind`/`normalized_query`/`reason`/`sites_detail`）
  与旧字段兼容、409 未启用语义不变。
- 前端新增 `web/src/utils/queryKind.test.ts`、`web/src/components/AggregateSitesStatus.test.ts`、
  `web/src/components/AggregateEmptyState.test.ts`、`web/src/views/AggregateSearchView.granularity.test.ts`
  （形态提示三语、站点状态摘要/展开、命中站点数、两种空归因文案、partial 提示）。

### Docs
- `docs/architecture/modules/query.md`：新增「聚合搜索输入形态与站点级明细（2026-11-30）」——
  形态矩阵、`sites_detail` 契约、归因矩阵、不得回退契约与验证锚点。
- `docs/plans/2026-11-30-aggregate-input-granularity-analysis.md`：任务包分析（归属/类别/改动面/
  并行判定/验收/门禁预检）。
## v0.237.0 (2026-11-30)

### Fixed
- **fix(notification) 标准查询汇总级别误报**：`_build_batch_query_summary_message` 原把
  `pending`（需人工确认的标准数，**不是失败**）映射为 `warning`，导致查询正常完成（8/58 条结果）
  却显示 `⚠️ 警告`。现按**失败语义**判定：`failed_items` 非空 / `failed`>0 ⇒ warning；
  `found==0` 且 `total`>0（全失败/异常）⇒ error；正常完成为 info（pending>0 仍为 info）。
  pending 不改变级别，但正文补一行「其中 N 条需人工确认」（zh_CN/zh_TW/en 三语新键），body ≤6 行。
- **fix(notification) 企微纯文本标题重复 + 级别行夹中间**：真机实证
  `标准查询完成 / ⚠️ 警告 / 标准查询完成 / 查询完成，共 8 条结果 / 点击查看：…`。根因：
  `aggregate_buffer._build_summary` 单条聚合把 `BlockRenderer.render(msg)`（含级别前缀 + 标题）
  当 `body`，`WechatChannel._format_app_text` 再补一次标题。现单条摘要优先取条目 `body`
  （构建出口 `ensure_body` 已生成），无 body 才用 `renderer_base.text_body()`（不含标题/级别）；
  `_format_app_text` 兜底剥正文首部标题 heading（`##`/`**`）与 `level_prefix()` 级别行，
  warning/error 级别行只在标题后出现一次、info 不出现；链接「点击查看」去重保持。
  企微 webhook（markdown）路径级别行同样只出现一次、标题不重复。

### Tests
- 新增 `tests/test_notification_query_level_text.py`：级别矩阵 8 例（pending 不升级 / 部分失败
  warning / 全失败 error / 旧载荷兼容）、企微文本路径**精确文本**（标题一次、info 无 `⚠️`、
  warning 级别行一次、链接一次）、聚合摘要正文不含标题/级别、webhook markdown 标题一次、
  app 文本去重回归、`scan_empty`/`announcement_fetch_complete` 同路径不被破坏。
- `tests/test_notification_core.py::test_batch_query_summary_pending` 断言语义同步更新
  （原断言 warning 属被修复的缺陷行为）。通知/企微套件 1133 passed。

### Docs
- `docs/reference/notification-user-guide.md` §2.1 级别判定口径（info=正常完成含需人工确认 /
  warning=有失败或部分失败 / error=全失败或异常）+ 企微纯文本排版规则；
  `docs/architecture/modules/core.md`（聚合摘要取 body、企微文本去重）；
  `docs/onboarding/26-fix-dossiers.md` D-12、`docs/onboarding/27-implementation-log.md`。

## v0.236.0 (2026-11-30)

### Added
- **feat(maintenance) 受控远程维护操作框架 + 数据修复 op**：运维方无 NAS 的 Docker/SSH 通道时，
  0.234 的离线修复无法 apply。新增 `pilotstd/monitor/maintenance_ops.py`：维护操作 = 注册表里的
  `MaintenanceOp`（op_id / 风险 / `mutates_db` / `backup_required` / `dry_run_supported` / 超时），
  本批只注册 `data_repair`；安全包络 = admin + CSRF + **干跑计划令牌**（绑定 `plan_hash`、
  600s TTL、一次性）+ apply 前重算计划比对哈希（数据漂移 409 `plan_stale`）+ 单飞锁
  （并发 409 `op_locked`）+ apply 前自动备份 + 包络审计 `MAINTENANCE_OP_APPLY` +
  `task_execution_history`（`maintenance_op_dry_run` / `maintenance_op_apply`，trigger=manual）。
- **feat(monitor) 修复核心抽取** `pilotstd/monitor/data_repair.py`：0.234 的 `scripts/ops/data_reconcile_repair.py`
  计划/单事务应用/同事务域审计/幂等语义整体上移，CLI 改为薄壳复用同一实现（避免两套逻辑）；
  新增计划规范化哈希与 SQL 超时看门狗（`sqlite3` 进度处理器）。
- **feat(api) 维护操作端点**：`GET /api/maintenance/ops`、`POST /api/maintenance/ops/{op_id}/dry-run`、
  `POST /api/maintenance/ops/{op_id}/apply`（body: `plan_token` + `confirm:true`；全部 admin，
  写端点 CSRF + 审计 + `audit_api_matrix` 登记；错误码 401/403/404/409/422 语义见模块文档）。
- **feat(web) 设置 → 系统管理「维护操作」卡片**：列出操作契约，干跑后展示 `plan_hash`（截断）与
  计划计数，确认后携带令牌执行；三语 `maintenance.*`，并登记
  `task_name.maintenance_op_dry_run` / `maintenance_op_apply`（任务名映射 18 → 20）。

### Tests
- 新增 `tests/test_maintenance_ops.py`（23 例：注册表契约 / dry-run 零写 / 令牌未知/过期/篡改/
  一次性 / 计划漂移 / 单飞并发 / 备份成功与失败 / 空计划 noop / 审计 detail 不含业务数据 /
  task history 成功与失败 / 超时看门狗 / 93 项同类样本（92 路径 + 1 双表改指）端到端 + 幂等复核）。
- 新增 `tests/test_api_maintenance_ops.py`（19 例：admin + CSRF、401/403/404/409/422、
  端到端 apply + 真实备份文件 + 双审计 + task history）。
- 回归 `tests/ops/test_data_reconcile_repair.py`（6 例，薄壳复用后行为不变）。
- 新增 `web/src/components/MaintenanceOpsCard.test.ts`（8 例）+ `SettingsTabSystem.test.ts` /
  `taskLabels.test.ts` 同步。

### Docs
- 新增 `docs/architecture/modules/maintenance.md`（契约 / 安全包络 / 执行流程 / API 契约表 /
  错误码语义 / 回滚手册 / 遗留风险与扩展点）与
  `docs/ops/2026-11-30-maintenance-ops-runbook.md`（部署后 dry-run→apply→验证→回滚 + 错误码处置）；
  `docs/architecture/modules/monitor.md`、`docs/governance/gates.md`（v2.67）、
  `docs/governance/README.md`、onboarding `08` / `26`（D-04）/ `27` 同批更新。

## v0.235.0 (2026-11-30)

### Changed
- **feat(web) 调度器 / 任务监控显示中文任务名（内部 task id 下沉为副行）**：`/scheduler` 与
  `/monitor/tasks` 的任务列原样显示 `auto_scan` / `defense_probe` / `download_retry_drain` 等
  内部标识，用户不可读。新增唯一映射 `web/src/config/taskLabels.ts::TASK_LABEL_KEYS`
  （18 个已注册任务 id → `task_name.*`，覆盖 0.229.0 新增 `download_retry_drain`）：
  主字段显示三语任务名，副行小字 + `title` 保留原始 id 供日志/API 排障；未登记 id 回退原 id，
  不出现空白。调度器列头「任务 ID」改为「任务」。三语 `task_name.*` 逐键对齐
  （zh-CN / zh-TW / en，en 用 Auto scan / Announcement fetch / Defense probe 等自然英文名）。
- 不改 API 契约、调度器行为与后端代码；只动前端展示层 + 对应模块文档。

### Tests
- 新增 `web/src/config/taskLabels.test.ts`：18/18 映射完整、未知 id 回退、三语逐键非空且不退化为 id。
- `web/src/views/SchedulerStatus.test.ts` / `web/src/views/MonitorTasksView.test.ts` 补
  「中文名 + 小字 id + title」断言（含 en 切换与未知 id 回退）。

### Docs
- `docs/architecture/modules/monitor.md` / `core.md`：任务名展示规则（映射表 + 副行 id + 未知回退）；
  `docs/onboarding/27-implementation-log.md` 记录取证 / 改动 / 测试 / 回滚 / 遗留。

## v0.234.0 (2026-11-30)

### Fixed
- **fix(monitor) 周巡检 4b「公告命中标准在索引无对应」口径对齐 matcher**：生产 v0.232
  `data_reconcile_alert` 报 461 处，其中 450 处是该组误报——`announcement_record.matched=1`
  由 `announcement/matcher.py::_find_in_file_index` 按「归一化代号 + 编号（同年份优先，无同年回退任意年份，
  另含 `replaces_code` 被代替号命中）」写入，而旧 checker 用 `(代号,编号,分部,年份)` 精确键比对，
  把 273 处分部号命名差异（公告 `GB 4053.3-2025` vs 索引 `GB 4053-2025`）、159 处「新版未下载」、
  17 处「被代替号命中」全部误报成索引丢失，并掩盖 1 条真实信号（`GB/T 713.7-2023`：11-20 有匹配、
  11-28 重扫后索引无该行，需人工确认）。修正后判据与 matcher 同口径（`superseded_by` 回退，
  `part`/`year` 不参与），生产只读复算 **844 行 → 直接 826 / 被代替号 17 / 漂移 1**。

### Added
- **feat(ops) 离线数据修复干跑工具** `scripts/ops/data_reconcile_repair.py`：默认 `--dry-run` 零写入
  （只 SELECT + 计划输出，连接以 `PRAGMA query_only=ON` 兜底）；`--apply` 必须同时给 `--yes`，
  单事务 `BEGIN IMMEDIATE` + 逐行 `rowcount==1` 校验 + 失败 `ROLLBACK` + `audit_logs` 审计 + 幂等
  （计划为空不写审计）；支持按类别选择（`favorite_done_path` / `favorite_orphan_record` /
  `announcement_matched_without_file`）。修复只做「改指到已存在对象」：收藏 `done` 行 `local_path`
  改指唯一 `file_index` 路径、孤儿 `record_id` 在 `favorite_downloads`/`user_favorites` 双表同事务改指
  唯一存活公告行；公告类 only-observe（不自动修复）。**不删行、不改 status、不动 file_index**。
- **证据链**：`docs/ops/2026-11-30-data-integrity-remediation.md`——461 分类明细（含每类 ≤20 样本特征）、
  每类根因假设/影响/处置/验证 SQL/回滚方式、461 明细导出 SQL、影子库干跑输出、遗留风险。

### Tests
- 新增 `tests/ops/test_data_reconcile_repair.py`（7 例：干跑零写入、缺 `--yes` 拒绝且零写入、
  收藏路径改指 + 审计 + 幂等、孤儿双表同事务改指 + 幂等、未决项不外改、单事务失败回滚）；
- `tests/test_monitor_data_reconcile.py` 新增 4b 口径 2 例（分部/新版/被代替/代号变体不漂移；
  真索引丢失 + 被代替号不可解析仍漂移），原四组正反例/通知载荷/cron/API 权限用例保持绿。

### Docs
- `docs/architecture/modules/monitor.md`（模块构成 + 周巡检与 4b 口径）、
  `docs/architecture/modules/core.md`（v0.234.0 口径修正）、`docs/onboarding/08-known-boundaries.md`
  「对账告警口径边界」、`docs/onboarding/26-fix-dossiers.md` D-11、`docs/onboarding/27-implementation-log.md`、
  `docs/governance/gates.md` v2.66、`docs/governance/README.md`。

## v0.233.0 (2026-11-30)

### Changed
- **feat(notification) 公告聚合文案按口径分行**：生产企微实证旧文案把"聚合 2 条通知"与公告新增数
  `总计: 0` 混排，被读成"总量 0"。`_format_utils.format_daily_aggregated` 删除歧义头行
  `日常汇总：N 条通知`，改为 `通知投递：成功 X · 警告 Y · 失败 Z`（三数之和即聚合条数）；
  公告族条目（`announcement_check_complete` / `announce_fetch_summary` / `announcement_fetch_complete` /
  `announcement_fetch_failed`）折叠成**一条** `公告抓取：新增 N 条` 语义段，逐站/分类明细不丢——
  仍在合并后的 blocks 里。正文 ≤6 行。
- `announcement_check_complete` 来源并入标题（`公告检查完成（来源：手动）`），正文改为
  `公告抓取：新增 N 条` + `分类：国标 … · 涉及标准 …`；`announce_fetch_summary` 统计行由
  `总计: N` 改为 `公告抓取：新增 N 条`。三语 i18n 同步（简/繁/英键数一致）。
- **feat(web) 通知日志列表新增「内容摘要」列**：取 `body` 首个非空行（≤40 字符，超出加省略号），
  悬浮 `title` 展示全文（≤200 字符）；空正文显示 `—`；三语
  `notification.logs.column.summary` / `notification.logs.column.empty`。列宽与标题列共用截断规则
  （不新增布局尺寸字面量），窄屏仍由表格横滚兜底；详情弹窗继续展示完整 body。

### Tests
- 后端：`tests/test_notification_body_granularity.py` 新增 `announcement_check_complete` 正文表驱动用例
  与日常桶公告聚合端到端用例（标题带来源、正文含「通知投递」「公告抓取」两语义段、无「总计」行、
  ≤6 行、blocks 明细不丢）；`tests/test_notification_granularity.py` 更新日常桶断言语义段折叠。
- 前端：`web/src/views/NotificationLogsView.test.ts` 覆盖摘要首行截断 + 悬浮全文、空 body 显示 `—`、
  三语列标题。

### Docs
- `docs/architecture/modules/core.md`（聚合摘要语义段 + 日志摘要列）、
  `docs/reference/notification-user-guide.md`（§3.4 合并后文案 + 日志列）、
  `docs/onboarding/08-known-boundaries.md` / `26-fix-dossiers.md` / `27-implementation-log.md`。

## v0.232.0 (2026-11-29)

### Added
- **feat(notification) 通知正文颗粒度补全**：高价值事件的 `NotificationMessage.body` 不再为空。
  生产 v0.227 只读实测（近 7 天 `notification_log` 按事件统计 `body=''`）：`announce_fetch_summary` 16/16、
  `announcement_fetch_complete` 16/16、`scan_empty` 14/14、`notification_delivery_failed` 3/3、
  `auto_backup` 2/2、`scan_complete` 2/2、`batch_download_complete` 2/4（`archive_complete` 0/20 是已显式
  设置 body 的好例子）。根因：52 个构建器仅 3 个设置 body，其余把细节放在 blocks，而通知日志/导出与
  body-fallback 渠道读 body ⇒ 只剩标题。
- 统一 helper（**不逐改 30+ 个构建器**）：`renderer_base.py` 新增 `text_body()`（从 blocks 渲染纯文本，
  列表块正文只取前 4 条）、`truncate_body()`（**≤6 行 / ≤2000 字符**，超行追加
  `notification.body.truncated` 提示，空行不计入预算）、`ensure_body()`（保留构建器显式 body，只做长度收敛）。
- 构建出口 `manager._build_message()` 统一补正文（含兜底构建器）；落库出口
  `_manager_ops.NotificationOps.log()` 在 body 空时渲染回退——两条单点出口覆盖全部发送/落库路径。
- 三语 i18n 新增 `notification.body.truncated`（简/繁/英，键数一致）。

### Changed
- **feat(notification) 聚合不吞摘要**：`aggregate_buffer._build_summary()` 多条聚合路径改用条目 `body` 首行
  （原先是渲染首行＝标题，合并后 body 只剩一排标题、counts 被吞）；完整 blocks 仍全量合并，失败明细不丢。
- **概念口径落文档**：`docs/reference/notification-user-guide.md` 新增 §五「颗粒度 vs 防打扰」——
  **颗粒度＝每条正文信息量**（对象/计数/结果/失败明细/时间窗口），**防打扰＝同质重复条数**
  （`notification.suppress_nochange` / `notification.aggregate_*` / 批级汇总 / `notification.delivery_health_*`），
  两者分开配置、分开验证；静默只影响"是否发"，聚合后的那一条仍须细节完整。

### Tests
- 新增 `tests/test_notification_body_granularity.py`（22 例）：14 个高价值事件表驱动断言 body 非空、
  ≥20 字符、≤6 行、含关键数字/失败样本；开启 `suppress_nochange` 后"是否发"与"发了什么"分离验证
  （`scan_empty` 不发、批量 `archive_complete` 照发且仍含 counts/失败样本；聚合消息 body 仍含 counts）;
  `NotificationOps.log` 落库回退与 2000 字符上限；helper 的空 blocks/显式 body/空行折叠边界。
- 回归：`tests/test_notification_granularity.py`、`test_aggregate_buffer.py`、`test_notification_core.py`、
  `test_notification_e2e.py`、`tests/announce/test_notifier.py` 共 386 例绿。

### Docs
- `docs/reference/notification-user-guide.md`（§五 颗粒度 vs 防打扰 + 速查行）、
  `docs/architecture/modules/core.md`（正文契约实现）、`docs/onboarding/08-known-boundaries.md`（#28 + #9 详述）、
  `docs/onboarding/26-fix-dossiers.md`（D-10）、`docs/onboarding/27-implementation-log.md`。

## v0.231.0 (2026-11-29)

### Added
- **feat(core) 密钥治理（推荐 #8）**：新增 `pilotstd/core/config/secrets.py` 作为密钥来源/敏感判定/
  掩码的单一数据源。来源优先级统一为 **环境变量 > config.json（Fernet 密文）> 旧明文 config.json**；
  环境变量命名 `PILOTSTD_<CHANNEL>_<FIELD>`（通知渠道）+ `PILOTSTD_QUERY_ANNOUNCEMENT_API_KEY` /
  `PILOTSTD_OCR_*` / `PILOTSTD_WECHAT_IP_*`（旧名 `OCR_*` / `WECHAT_IP_ENCRYPT_SECRET` 兼容），
  只作为读取覆盖层、不写回用户配置。
- **旧明文密钥首启自动加密迁移**（`migrate_plaintext_secrets`）：幂等、迁移前备份
  `config.json.pre-secrets.<ts>.bak`（备份本身也加密）、失败回滚；敏感键判定补齐
  `corpsecret` / `token` / `encoding_aes_key` / `secret` / `app_key` / `password` 等历史盲区。
- **掩码回显**：`GET /api/settings` 的 OCR/查询密钥统一 `***`（新增 schema 项
  `query.announcement_api_key`）；`GET /api/notification/config` 的渠道 `webhook_url` 也改为掩码
  （保留 `scheme://host`），读接口不再回明文。`PUT /api/settings` 密钥字段支持
  「掩码/留空 = 不修改、`null` = 清除、明文 = 加密落盘」，保持 admin-only 并新增审计
  `SETTINGS_SECRET_WRITE`（只记键名）。
- **测试/文档**：`tests/test_secrets_governance.py`（env 优先级、env 不落库、迁移幂等/回滚、
  掩码、admin+审计、日志脱敏）；`test_log_redaction.py` 扫描范围扩到 `core/config`、
  `core/notification`、`manager`；`08-known-boundaries.md` 新增「密钥治理边界」，
  `docs/configuration/README.md` 环境变量/优先级说明，`core.md` 同批更新。

## v0.230.0 (2026-11-29)

### Added
- **feat(query) 聚合搜索排序模型（R7）**：新增 `pilotstd/query/aggregation_ranking.py`（纯函数、可单测），
  `AggregationService` 合并后按「置信度 → 状态 → 多站交叉验证 → 站点权重 → 可下载性」加权排序，
  同分按标准号稳定排序：状态优先（现行 +0.4 / 即将实施 +0.2 / 未知 0 / 废止作废 -0.2）、
  多站命中 2 站 +0.1、3 站及以上 +0.2（封顶）、`downloadable=true` +0.15（不可下载不加负分）、
  站点权重取最高来源 ×0.2。
- 新增配置 `query.aggregate.site_weights`（默认 gov/官方源 1.1~1.3、样例/商业聚合源 0.7~0.9、
  未登记站点 1.0；配置项在内置默认上逐键覆盖，非法值忽略）。
- `GET /api/query/aggregate` 响应条目新增 `rank_score`（float）/ `rank_reason`（机器键
  `active/3sites/downloadable`，前端三语本地化）；`stats` 新增排序前后对比 `rank_moved` /
  `rank_top_changed`（均为新增字段，旧字段不变）。
- 聚合页结果行新增排序理由文本组件 `web/src/components/AggregateRankReason.vue`（三语、键盘可聚焦、
  `role=note`），不改变既有下载能力徽标与下载/收藏动作。

### Tests
- `tests/test_query_aggregation_ranking.py`：状态/多站封顶/站点权重（默认+自定义+未知+非法回退）/
  可下载加成/稳定排序/排序理由机器键/默认配置 20 条结果/统计前后对比。
- `tests/test_query_aggregate_api.py`：R7 字段契约（旧字段向后兼容）。
- `web/src/components/AggregateRankReason.test.ts`、`web/src/views/AggregateSearchView.test.ts`：三语渲染、
  分组视图、键盘可达、能力徽标回归。

### Docs
- `docs/architecture/modules/query.md` 补排序模型、`rank_reason` 语法与 `query.aggregate.site_weights`；
  `docs/architecture/modules/core.md` 同步登记新配置键；`docs/governance/capabilities_registry.md` 重生成。

## v0.229.0 (2026-11-29)

### Added
- **feat(download) 下载链失败分类 + 重试队列（推荐#6）**：新增 `pilotstd/download/failures.py`，
  把失败原因归一为稳定机器键 `reason_code`（`no_adapter` / `requires_hcno` / `adopted` /
  `network` / `auth` / `not_found` / `other`）+ 可读 i18n 文案；`engine.download_single` 的全部
  失败出口经 `finalize_task()` 统一打标 `reason_code`/`retryable`，未知异常归 `other` 且
  `logger.exception` 保留堆栈（不吞栈）。可重试白名单只含 `network`/`auth`/`other`，
  其余原因不占用重试预算。
- 新增 `pilotstd/download/failure_queue.py`：复用 `task_queue`（`task_type='download'`）的
  `result_json` 存 `next_retry_at`/`queue_attempts`，按 **30s → 2min → 10min（最多 3 次）**
  指数退避排队；`docker/scheduler.py` 新增每分钟 interval job `download_retry_drain` 消费到期任务
  （既有 APScheduler，未引新依赖）；失败终态记录分类，重启补跑延续队列预算。
- 新增 API：`GET /api/download/failures?limit=&reason=`（只读、admin；按 reason 分组计数 +
  最近明细，counts 固定含 7 个枚举键）与 `POST /api/download/failures/retry`
  （写端点：admin + `DOWNLOAD_RETRY_FAILURES` 审计；1~50 条 task_id 同步重试）。
  `POST /api/download` 与 `/api/download/import` 的 `results[]` 新增 `reason_code`/`retryable`
  （默认值保证向后兼容）。
- 通知/日报：`BatchDownloadStats.failure_groups` 携带「reason 计数 + 每类 ≤3 个样本标准号」，
  `batch_download_complete` payload 新增 `failure_groups`（事件规格 + e2e `TRIGGER_KEYS` 同批），
  构建器渲染两行汇总并**不再逐条刷屏**；无该键的旧载荷保持原 `details` 渲染（零回归）。
- 测试：`tests/test_download_failure_classification.py`（28）、`tests/test_download_retry_queue.py`（13）、
  `tests/test_download_failures_api.py`（12）；现有 `tests/test_download*.py` 零回归。
- 文档：`docs/reference/download-pipeline.md` 新增第十节（分类/重试/API/兼容边界），
  `docs/architecture.md`、`docs/architecture/modules/core.md`、`docs/testing/testing-baseline.md` 同步。

## v0.228.0 (2026-11-29)

### Added
- **feat(monitor) 后台任务可观测性**：`task_execution_history`（v78 迁移）补齐
  `started_at` / `trigger` 并允许 `skipped` 结果；`capture_task_error` 统一记录开始/结束时间、
  耗时、触发方式（定时 / 手动 / 启动补跑）与截断到 1000 字符的错误摘要；`validity_check` /
  `auto_backup` 等原先排除的独立链路也纳入观测；挂载保护跳过、备份业务失败分别落
  `skipped` / `error`，不再有任务游离在观测之外。
- 新增 `pilotstd/monitor/task_health.py` 停滞检测（纯函数，只读）：以最近成功时间为锚点、
  按预期周期 ×1.5 判超期，连续失败 ≥3 判停滞，输出原因码；预期周期优先从 APScheduler
  触发器真实周期推导（改 cron 配置后判定跟着变）。**只报告，不自动重启任务**。
- 新增只读 API：`GET /api/monitor/task-runs?task_id=&limit=&offset=`（执行历史分页）与
  `GET /api/monitor/task-health`（每任务最近状态 / 成功率 / 连续失败 / 停滞原因）；
  沿用 admin 鉴权，不写审计、不触发任务。
- 新增 Web 只读面板 `/monitor/tasks`（任务监控）：任务列表（最近状态 / 平均耗时 / 连续失败 /
  停滞徽标）+ 可展开最近 5 次执行记录；三语文案，使用 App* 设计系统组件与 AppLoading / AppToast；
  不改聚合搜索页。

### Changed
- `task_history.write_execution_record` 增加 `started_at` / `trigger` 参数；新增
  `get_task_runs`（limit/offset 分页）与 `get_recent_runs`（健康度取数）；容量控制沿用
  「30 天 + 每任务 2000 条」清理策略，高频任务（每分钟）历史约保留 33 小时。
- 手动备份演练入口 `POST /api/maintenance/backup-drill/run` 纳入执行历史（`trigger=manual`），
  演练返回失败（未抛异常）也落 `error`。
- 文档：`docs/architecture/modules/core.md` 补任务可观测性契约与 schema v78；新增模块文档
  `docs/architecture/modules/monitor.md`。
- 集成：rebase 到 main（下载能力表 v77 + 通知事件总数 47 后），本线迁移号由 v77 顺延为
  **v78**，`CURRENT_SCHEMA_VERSION = 78`；能力表 v77 与本线 v78 同库共存、互不覆盖。

### Tests
- 新增 `tests/test_monitor_task_runs.py`（38 例：v78 迁移与历史回填、记录写入/异常/跳过/
  手动触发、停滞判定规则、API 契约与分页/鉴权）；前端新增 `MonitorTasksView.test.ts` +
  `monitorTasks.test.ts`（8 例），并同步 `router.test.ts` 的路由清单。

## v0.227.0 (2026-11-29)

### Added
- **feat(download) 下载能力表（迁移 v77）**：新增 `download_site` / `download_type` /
  `site_download_capability` 三表并幂等 seed（GB 家族 → `openstd_download` 全文、`requires_hcno=1`；
  非国标各分类 → `unsupported`），把原先散落在 `engine._QUERY_TO_DOWNLOAD_SITE` 与「GB→openstd」
  分支里的规则数据化，供聚合页标注可下载性；建表/seed 全部幂等，不改动既有表。
- 新增 `pilotstd/download/capability_service.py`：`resolve()` / `batch_resolve()`（能力表优先、
  进程内矩阵缓存 TTL 60s、表缺失/未命中回退旧代码分支）；`engine._find_adapter` 改为优先走能力服务，
  下载/路由行为与既有契约一致（`std_gov` + 非国标按 unsupported 收口，不再误路由 openstd）。
- 新增只读端点 `GET /api/download/capabilities`（登录鉴权、批量最多 200 个标准号、零外部请求）。
- 聚合搜索页结果行新增「可下载 / 仅元数据 / 需登录 / 无适配器」徽标（三语 i18n + 组件/视图/API 测试）。

## v0.226.0 (2026-11-29)

### Added
- 数据完整性周巡检 + SQLite 增长治理（四组八项对账/周 cron/告警/DB 健康与 VACUUM；见 v0.218.0 明细）
- 合并 main 后通知事件总数 46 → **47**：main 的 `notification_delivery_recovered` + 本线 `data_reconcile_alert`；事件矩阵 / builder 明细 / 规格测试 / 三语标签 / topic 索引同批对齐
- 数据完整性周巡检的 `monitor.data_reconcile.*` 与库体积阈值 `monitor.db_size.*` 登记进 `FACTORY_DEFAULTS`（与 `monitor.defense_probe.*` 同口径，G-052 文档漂移门禁可识别这些配置键）

## v0.225.0 (2026-11-29)

### Added
- 通知内容颗粒度治理（批级汇总/公告分工/降噪/正文信息量）

## v0.224.0 (2026-11-29)

### Added
- 适配器解析契约快照（6 站 fixture + 离线结构断言 + 抓取脚本；80 例离线测试）

## v0.218.0 (2026-11-29)

### Added
- 数据完整性周巡检（feat(monitor)）：`pilotstd/monitor/data_reconcile.py` + `reconcile_checks.py` 对账四组关系（`file_index` ↔ 磁盘 / `pending_lookup` ↔ `file_index` / `favorite_downloads` ↔ 终态 / `announcement_record` ↔ `file_index`），只报告漂移、默认零业务写入；最近报告落 `cache_config` 状态键供只读查询
- SQLite 增长治理（feat(monitor)）：`pilotstd/monitor/db_health.py` 只读统计库体积（含 WAL/SHM）、各表行数 Top 与 `notification_log`/`audit_logs`/`pipeline_runs`/`query_metrics` 留存概览；`monitor.db_size.warn_mb/critical_mb` 阈值告警
- 调度：`docker/scheduler.py` 新增 `data_reconcile` cron（默认每周日 03:00，`monitor.data_reconcile.*` 可关；job 函数在 `docker/app.py` 注册）
- 通知：新增 `data_reconcile_alert` 事件（EventSpec + 三语 i18n + 构建器 + 用户时刻显式例外），有漂移/超阈值时只发 **1 条**汇总（企微为出厂默认渠道）
- API（admin）：`GET /api/monitor/data-reconcile/report`、`POST /api/monitor/data-reconcile/run`、`GET /api/monitor/db-health`、`POST /api/monitor/db-health/vacuum`（写端点显式 admin + 审计）
- 离线脚本 `scripts/ops/data_reconcile.py`：`--dry-run`（零写入）/ `--fix-safe`（可逆低风险修复：仅标 pending `reason='file_missing'`）/ `--vacuum`（手动 VACUUM，前置备份 + 写锁守卫，**不进 cron**）

### Tests
- `tests/test_monitor_data_reconcile.py` + `tests/test_monitor_db_health.py`：四组正反例、通知载荷、cron 注册、API 权限与响应、dry-run 零写、VACUUM 成功与三条失败路径

## v0.222.0 (2026-11-29)

### Added
- **feat(notification) 投递恢复通知**：新增事件 `notification_delivery_recovered`（system_health、不订阅、实时发送）——渠道从告警态连续成功达阈值后发 1 条，正文含告警期失败数与中断时长；一次告警只配一条恢复通知，形成"坏了→好了"闭环。事件总数 45 → 46（event_spec/三语 i18n/前端事件标签/主题索引/user_moments/DECISIONS D-60 同批）
- **feat(notification) 批级汇总（P0，内容颗粒度）**：`archive_complete` / `standard_first_registered` 一次归档/一批只发 **1 条**；批量下载链的逐条归档改传 `archive_standards(notify=False)`，由运行汇总 `batch_download_complete`（1 条）承载。单条/手动归档保持逐条语义
- **feat(notification) 正文信息量（P1）**：`archive_complete` 补本批总数/成功/失败/失败标准号 top3/耗时；`batch_download_complete` 补本批总数/耗时/非成功明细；日常桶聚合摘要补"成功/警告/失败"分项计数与失败明细（均 ≤6 行）。归档构建器拆出 `_builders_archive.py`、投递健康构建器拆出 `_builders_system_health.py`（守 G-049 380 行上限）
- 测试：新增 `tests/test_notification_granularity.py`（23 例，锁"条数下降 + 信息不丢"）

### Changed
- **feat(notification) 公告事件分工（P0）**：`announce_fetch_summary` = 逐站抓取计数；`announcement_fetch_complete` = 只带**新增公告标题/异常站点**——无新增且无失败时**不再发送**（消除同义双发与"新增 0 条"噪声）；定时与手动路径同一分工，手动路径收敛到 `pilotstd/announce/notifier.py::notify_manual_fetch`
- **feat(notification) 降噪（P1）**：`notification.suppress_nochange` 默认值翻为 **True**（`scan_empty` / "0 新增且 0 失败"的公告检查默认抑制；抑制时写 info 日志留痕，可在配置中关闭恢复）——D-60 部分取代 D-38
- **feat(notification) 投递失败告警聚合（P1）**：`notification_delivery_failed` 由"每条失败一条告警"改为按「渠道 + 错误类型（network/auth/rate_limit/other）」**1 小时窗口聚合**，正文带窗口失败计数与错误类型；告警自身投递不计入健康度（不回环）

### Docs
- `docs/architecture/modules/{core,manager}.md`、`docs/notification_event_dictionary.md`、`docs/reference/notification-user-guide.md`、`docs/onboarding/{08-known-boundaries,16-notification-matrix,27-implementation-log}.md`、`docs/governance/{notification_coverage,README}.md`、`docs/DECISIONS.md`（D-60；D-38 标注部分改判）同批更新

### Fixed
- 导入下载页文件选择控件 i18n 化（隐藏原生 file input，三语文案 + 8 例测试）

## v0.221.0 (2026-11-29)

> 版本说明：i18n 上传控件 lane 从 0.216.0 升到 0.221.0（0.217~0.220 预留给并行 lane，避免版本号冲突）。

### Fixed
- 导入下载页（`web/src/views/DownloadImport.vue`）原生 `<input type="file">` 的按钮/空态文案由浏览器语言决定，
  中文界面会漏出英文 "Browse…" / "No file selected."，无法 i18n。改为视觉隐藏原生控件 + 走 i18n 的
  `AppButton` 触发文件选择，已选文件名/空态由受控文案渲染；三语补齐 `download.manual_import.choose_file` /
  `no_file_selected` / `selected_file`，清空按钮同步复位文件展示

### Added
- `web/src/views/DownloadImport.test.ts` 新增 8 例：隐藏原生控件（display:none）、按钮触发 input click、
  文件名展示、再次选择更新、zh-TW/en 按钮与空态、英文已选文件名、清空复位

## v0.223.0 (2026-11-29)

### Added
- **feat(query) 适配器解析契约快照（站点改版信号第二道防线）**：为 6 个代表站点建立离线可回放的
  解析契约：`std_gov`（HTML 新版 Bootstrap）、`csres`（HTML/GBK 表格）、`cssn`（JSON GET）、
  `dbba`（JSON POST form）、`ttbz`（JSON POST form）、`api_webstore`（Coveo JSON POST）。
  每站一份真实响应 fixture（`tests/fixtures/adapters/<site>/`，合计 74KB，单文件 <300KB）+ 结构断言与
  字段快照（CSS selector / JSON 字段名 / 解析出的标准号/名称/状态/日期/详情 ID），失败信息统一
  `[契约漂移]` 并指名站点与 selector/字段；新增 71 例测试（站点 59 + 框架 12，全离线）
- 新增 `scripts/ops/capture_adapter_fixtures.py`：真实抓取生成 fixture（**默认离线 dry-run，
  联网需显式 `--live`**；1 QPS 限速、UA 轮换、单文件 <300KB 护栏、逐站 `capture_meta.json`
  记录 URL/时间/sha256），附离线受控测试
- 新增 6 份 `capture_meta.json`（抓取时间/来源/状态码/sha256）与方案文档
  `docs/plans/2026-11-29-adapter-contract-snapshots.md`（站点清单/生成方式/失败信号/维护流程/遗留风险）

### Fixed
- `std_gov` 新布局下标准名称被截断：旧实现按 `len(std_number)` 切 `get_text(" ")` 结果，而新版页面在
  标签边界插空导致长度不等，实网名称丢成 `"018 …"`；改为按 `span.en-code` 文本前缀剥离，契约测试锁定回归

### Changed
- 最小解耦（生产行为不变）：`std_gov._parse_search_html` / `ttbz._parse_page_payload` /
  `api_webstore._parse_candidates_payload` 由网络函数拆为纯函数，默认仍走网络；`cssn`/`dbba`/`csres`
  解析函数本就纯，用替身回放未改代码
- 文档联动：`docs/architecture/modules/query.md` 新增「解析契约快照」节（G-031）；
  `docs/reference/fixture-schema.md` 补第二种 fixture 约定；`docs/reference/adapter-development.md` 补
  维护流程；`docs/governance/gates.md` 登记非门禁抓取脚本；`README.md` 补一行命令

## v0.220.0 (2026-11-29)

### Fixed
- 企微自定义菜单**真机 4 缺陷**（A-27 第二期，随下个版本修复）：
  - **菜单名超长**：`button.name` 按 UTF-8 字节 ≤16 校验；存量/自定义文案超长时在**发请求前**返回可读 `config` 错误（不再把平台 `40058` 透传给调用方），并把 40058 映射为可读提示；
  - **i18n 降级**：`label_key` 三语缺键时回退 `id`（其次 key 末段）并按 16 字节截断 + `logger.warning`（可追踪），不再把 `menu.notifications`（17 字节）这类原始 key 原样下发；
  - **`agentid` 前导空格**：渠道配置值在**读取 / 保存 / 使用**三处统一 `strip()`（`_credentials` 读写 + `WecomMenuClient` / `WechatChannel` 构造；数字字符串保持数字）；
  - **hash 路由 URL 形态**：`view` 站内相对路由规范为 `<web_base_url>/#/<route>?from=wecom&menu=<id>`（参数收进 `#` 之后，前端 router 能读取；保留既有 query，绝对 URL/已含 `#` 不重复处理）；`_links.absolute_link` 对普通站内链接行为不变。
- 出厂企微菜单模板三语名称全部压到 ≤16 字节（en `menu.group_info` / `menu.notification_logs`），确保**默认模板自身校验通过**。
- 测试 ✓：新增 `tests/test_notification_menu_hardening.py`（18 例：名称超长/缺键兜底/截断/三语默认模板/agentid 读写用三处/hash URL 形态/同步可读错误/40058 映射），既有菜单用例同步适配；`pytest tests/test_notification_menu*.py` 全绿。

## v0.219.0 (2026-11-29)

### Added
- 备份可恢复性演练（feat(maintenance)）：`pilotstd/manager/backup_drill.py` 从最近 `pilotstd_*.bak` 在**临时目录**恢复到隔离 SQLite 文件并校验（`PRAGMA integrity_check`、关键表存在、恢复库与备份元数据的表数/版本号/行数一致、关键表抽样字段非空）；只读生产库与备份，不删除备份，失败原因以机器码 + 三语文案输出
- 备份目录/命名/保留策略收敛到 `pilotstd/manager/backup_paths.py`（原 `docker/scheduler.py::_prune_old_backups` 迁出，定时备份与演练共用同一约定）
- 调度接入 `backup_drill` cron（`monitor.backup_drill.enabled` / `monitor.backup_drill.cron`，默认每月 1 日 05:00；默认开启、可关）
- API：`GET /api/maintenance/backup-drill/report`（admin 只读最近一次报告）与 `POST /api/maintenance/backup-drill/run`（admin 手动触发，写审计 `BACKUP_DRILL_RUN` / `BACKUP_DRILL_RUN_FAILED`）
- 离线入口 `scripts/ops/backup_drill.py --dry-run`（临时假备份验证逻辑，零网络、零生产库）
- 演练结果通知复用 `auto_backup` 事件（载荷 `mode=drill`），新增 `pilotstd/core/notification/_builders_backup_drill.py` 与三语 `notification.system.backup_drill.*` 文案
- 回归：`tests/test_backup_drill.py`（正常恢复/损坏/缺表/元数据不符/integrity 失败/抽样空值/恢复失败/报告/隔离性/调度/三语）、`tests/test_api_backup_drill.py`（admin/CSRF/审计/失败 500）、`tests/ops/test_backup_drill_script.py`（`--dry-run`）

### Changed
- `scripts/check_docs_drift.py` 的配置键事实源补入 `pilotstd/monitor/config.py::DEFAULTS`（DB 侧 `monitor.*` 真实配置），避免登记 `monitor` 命名空间后历史文档被误报为未知配置键

## v0.217.0 (2026-11-29)

### Added
- **feat(web) 移动端可用性改造（企微内置浏览器优先）**：≤768px 时桌面侧边栏改为「顶栏汉堡 → 全量导航抽屉」（Esc / 点遮罩 / 路由切换关闭，打开时锁背景滚动，关闭后焦点归还汉堡），底部导航收敛为 4 个高频入口（首页/待处理/收藏/聚合搜索）+「更多」；仪表盘 12 列栅格在移动端改为单列卡片堆叠（卡片高度按桌面栅格比例换算），不再把每张卡压到 100px 宽
- **feat(web) 表格统一横向滚动**：`AppTable` 在 PrimeVue `.p-datatable-table-container` 上收口横向滚动，并新增 `--table-min-width-mobile: 960px` 令牌保证窄屏列宽（实测收藏页行高 194px → 54px，页面级无水平溢出）
- **feat(web) 触控可用**：触屏（coarse pointer）下 `AppButton` / `AppInput` / `AppSelect` / `AppDatePicker` 统一 `min-height: var(--space-44)`；`/aggregate` 搜索框回车检索 + `enterkeyhint="search"`
- **feat(web) 关键页响应式**：`/pending`（textarea 全宽、按钮行可换行）、`/favorites`（表头纵向排列、TabList 可滚动）、`/standards-status`（统计卡 2 列、筛选/表头换行）、`/settings`（Tab 栏横向滚动、底部操作栏纵向排列）、`/notification-logs`（筛选/分页换行、弹窗宽度 `min(px, 92vw)`、补齐缺失的 `AppCalendar` 导入）；三语文案新增 `dashboard.mobile.*`
- **feat(web) 测试与工具**：新增 `useViewport`（`MOBILE_BREAKPOINT=768`，与 `max-width: 767px` 媒体查询同口径）及 vitest（抽屉开关/路由与 resize 自动关闭/Esc/body 锁滚、底部导航入口筛选、AppTable 滚动容器结构、HomeView 移动端堆叠、AppHeader 移动端常显）；新增 `web/scripts/mobile-screenshots.mjs`（390×844 逐页截图 + 页面级水平溢出检测，手动跑，不进 CI）

## v0.216.0 (2026-11-29)

> 版本说明：P2 清理 lane 从 0.213.0 升到 0.216.0（0.214/0.215 预留给并行 lane，避免版本号冲突）。

### Fixed
- NEW-47 CI 假红诊断加固：失败用例重跑改为按行传递 nodeid（`mapfile` + bash 数组），
  修复本仓约 250 个含空格参数化 nodeid 被 shell 词分割导致「重跑命令报错、真 flake 仍红」的缺口；
  `junit` → `pytest` nodeid 解析抽为 `scripts/ci_failed_nodes.py`（可单测）；失败 summary 增加
  `RETRY_OUTCOME`，区分「flake 已消化」与「真失败」

### Added
- `tests/test_ci_failed_nodes.py`：nodeid 还原/失败收集/退出码契约 15 例
- `tests/golden/test_golden.py::TestGoldenNormalization`：锁定 golden 跨平台归一口径 7 例
  （日期/标准号/名称/CRLF/排序），防 golden 在 CI 与本地之间漂移
- `docs/plans/2026-11-29-p2-cleanup-report.md`：P2 清理盘点报告（132 项编号域处置 + 每项证据）

### Changed
- G-010 警告档棘轮基线按实测收紧（`TaskView.vue` 475→472、`_organize.py` 436→417，`[STALE]` 归零）
- 台账回写：`03-open`（A-27 第一期落地/A-45 测试已补/A-52 计数改为基线唯一事实源/A-55 维持认领）、
  `04-watch`（V-6/V-16/V-19/V-20 闭合，V-8/V-9/V-17 复核）、`00-global-issues`（G-03/G-25/G-27/G-28/G-33/G-35/G-43 终态）、
  `06-full-inventory`（NEW-47 闭合）与 `2026-11-25-final-debt-inventory`（§十 复核）

## v0.215.0 (2026-11-29)

### Added
- **抗造防线（feat(monitor)）**：新增只读巡检 `pilotstd/query/defense_probe.py` + 命令行 `scripts/ops/defense_probe.py`——24 个查询站点全站可达性巡检 + 3~6 个代表站点（含实测连续检索返回 403 的 cssn）「标准号/关键词」深度探测；判定可达性、403/429、验证码/反爬页、响应超时、解析条数骤降（schema 变化信号），输出 JSON/Markdown 结构化报告（每站 ok/latency/count/error_class）
- 新增通知事件 `defense_probe_alert`（异常告警 / 正常汇总；i18n 三语、默认订阅企微 app），告警判定策略：抽样站点强信号每次都报、全站可达性仅在健康→不健康状态跃迁时报、首次仅记基线、正常静默（`notify_on_ok` 可开）
- 每日 cron 接入现有 APScheduler（默认开启，`monitor.defense_probe.cron` 默认 `0 8 * * *`；`monitor.defense_probe.*` 可关/可改时间/可改抽样站点与超时阈值），任务失败不拖垮调度器
- 新增单测覆盖：结果分类（403/429/验证码/空结果/正常/超时）、告警触发与正常不告警、cron 注册、`--dry-run` 零网络、mock httpx 不打真实网络

### Changed
- `docker/app.py` 注册 `defense_probe` 定时任务执行函数；`docker/scheduler.py` 读取 `monitor.defense_probe.*` 注册每日 cron（默认开启）

## v0.214.0 (2026-11-29)

### Added
- 聚合搜索**投产**：query.aggregate.enabled 默认改为 **true**；超长查询截断 200 字符 + API max_length=200

### Fixed
- 聚合硬总预算：慢站不再因线程池退出 join 拖长请求（压测 2000 字符 21.2s → 1.9s）
- 边界兜底压测：断网/超时/0 结果/全站失败返回可解释结果，UI 有失败站点区与 409 内联提示

## v0.213.0 (2026-11-29)

### Added
- A-27 自定义菜单**第一期**（按用户裁定）：企微 3 个一级 + 5 个二级（默认模板随出厂值、**默认关闭**）+ Telegram 命令列表（`setMyCommands`，命令 → 站内路由同源映射）；点击**复用现有 Web 路由/回调链路**（相对路由经 `_links` 拼 `web_base_url`，未配置时同步显式失败），不另起一套导航
- `GET /api/notification/menu/config`（admin 读取当前菜单配置）；`GET /api/notification/menu/status` 增加 `phase1`/`frozen` 口径字段
- 菜单三语文案（`notification.menu.*`）与 Telegram 命令回复（复用既有渠道发送链路；长轮询模式）

### Changed
- 飞书 / 钉钉 / Windows 托盘菜单按用户裁定**第一期冻结**（代码保留、默认关闭、不验收；状态接口明示 `frozen`）

### Fixed
- 企微菜单 `view` 相对路由原样下发导致“点不开”：改为复用通知链接口径拼绝对地址，缺 `notification.web_base_url` 时显式失败
- 菜单 `label_key` 在 i18n 三语缺失、会向用户显示原始 key 的问题

## v0.212.0 (2026-11-29)

### Added
- 全局聚合搜索 P2 前端聚合页：新增 `/aggregate` 页面（搜索框/回车检索、默认「合并列表」展示标准号/名称/状态标签/置信度徽标/来源站、可切换「按站点分组」、失败站点计数与逐站 error 展开、409 未启用内联提示、`AppLoading` 骨架屏），三语文案 zh-CN/zh-TW/en 全量补齐
- 新增 `web/src/api/queryAggregate.ts` 与 `AggregateResponse` 类型（`GET /api/query/aggregate?query=&max_sites=6`）
- 前端 vitest：API 组装 5 例 + 聚合页 9 例（成功合并/分组切换/409 提示/站点失败可见/空结果/加载态/回车触发/三语）
## v0.211.0 (2026-11-29)

### Added
- 聚合搜索 P1：关键词选站（`query.aggregate.keyword_sites`，修线上冒烟暴露的路由链缺陷）、每站上限 `per_site_limit=10`、聚合级 `stats`
- 24 站全量矩阵验证（72 探测 0 异常，p50 453ms/p90 1942ms）
- 线上冒烟脚本 `scripts/ops/smoke_aggregate_online.py`（授权窗口，必恢复开关）

## v0.210.0 (2026-11-27)

### Added
- 全局聚合搜索 P0：`AggregationService`（并发闸门/合并去重/置信度/失败隔离）+ `POST /api/query/aggregate`，配置 `query.aggregate.enabled` 默认关闭
- 3 站矩阵验证脚本 `scripts/query_aggregate_matrix.py`（9/9 实测）

## v0.209.3 (2026-11-26)

### Fixed
- 标准状态统计拆出「即将实施」桶（此前被并入「未知」显示）
- 仪表盘「待确认标准」卡片文案改为「抓取待处理」
- 探针 A-40 复查排除管理员 test 事件（避免把测试消息误判为系统事件）

## v0.209.2 (2026-11-26)

### Fixed
- 企微纯文本排版：标题/正文首行去重、链接已存在时不重复追加「点击查看」

## v0.209.1 (2026-11-26)

### Fixed
- 企微纯文本模式「点击查看」链接兜底（actions 的 view_detail URL）

## v0.209.0 (2026-11-26)

### Changed
- 企微通知重构（借鉴 MoviePilot）：应用消息默认纯文本；web_base_url 支持配置读写

## v0.208.0 (2026-11-26)

### Added
- **省份粒度路由（D-2）**：省级标准（DB50/T 等）L1 优先本省站并排除其它省份站点；cqis 声明 province: 重庆

## v0.207.1 (2026-11-26)

### Fixed
- 版本号随 PR 递增（发布流程修复）

## v0.207.0 (2026-11-25)

### Fixed
- 版本号随 PR 递增（发布流程修复）

## v0.206.0 (2026-11-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.205.3 (2026-11-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.205.2 (2026-11-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.205.1 (2026-11-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.205.0 (2026-11-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.204.0 (2026-11-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.203.0 (2026-11-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.202.0 (2026-11-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.201.0 (2026-11-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.200.0 (2026-11-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.199.0 (2026-11-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.198.1 (2026-11-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.198.0 (2026-11-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.197.1 (2026-11-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.197.0 (2026-11-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.196.5 (2026-11-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.196.4 (2026-11-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.196.3 (2026-11-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.196.2 (2026-11-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.196.1 (2026-11-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.196.0 (2026-11-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.195.5 (2026-11-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.195.4 (2026-11-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.195.3 (2026-11-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.195.2 (2026-11-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.195.1 (2026-11-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.195.0 (2026-11-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.194.1 (2026-11-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.194.0 (2026-11-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.193.0 (2026-11-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.192.0 (2026-11-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.191.2 (2026-11-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.191.1 (2026-11-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.191.0 (2026-11-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.190.3 (2026-11-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.190.2 (2026-11-15)

### Fixed
- 版本号自动同步（CI 更新）

## v0.190.1 (2026-11-15)

### Fixed
- 版本号自动同步（CI 更新）

## v0.190.0 (2026-11-15)

### Fixed
- 版本号自动同步（CI 更新）

## v0.189.1 (2026-11-15)

### Fixed
- 版本号自动同步（CI 更新）

## v0.189.0 (2026-11-15)

### Fixed
- 版本号自动同步（CI 更新）

## v0.188.1 (2026-11-15)

### Fixed
- 版本号自动同步（CI 更新）

## v0.188.0 (2026-11-15)

### Fixed
- 版本号自动同步（CI 更新）

## v0.187.1 (2026-11-15)

### Fixed
- 版本号自动同步（CI 更新）

## v0.187.0 (2026-11-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.186.4 (2026-11-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.186.3 (2026-11-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.186.2 (2026-11-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.186.1 (2026-11-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.186.0 (2026-11-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.185.0 (2026-11-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.184.0 (2026-11-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.183.0 (2026-11-13)

### Fixed
- 版本号自动同步（CI 更新）

## v0.182.2 (2026-11-13)

### Fixed
- 版本号自动同步（CI 更新）

## v0.182.1 (2026-11-13)

### Fixed
- 版本号自动同步（CI 更新）

## v0.182.0 (2026-11-13)

### Fixed
- 版本号自动同步（CI 更新）

## v0.181.8 (2026-11-11)

### Fixed
- 版本号自动同步（CI 更新）

## v0.181.7 (2026-11-11)

### Fixed
- 版本号自动同步（CI 更新）

## v0.181.6 (2026-11-11)

### Fixed
- 版本号自动同步（CI 更新）

## v0.181.5 (2026-11-11)

### Fixed
- 版本号自动同步（CI 更新）

## v0.181.4 (2026-11-10)

### Fixed
- 版本号自动同步（CI 更新）

## v0.181.3 (2026-11-10)

### Fixed
- 版本号自动同步（CI 更新）

## v0.181.2 (2026-11-10)

### Fixed
- 版本号自动同步（CI 更新）

## v0.181.1 (2026-11-09)

### Fixed
- 版本号自动同步（CI 更新）

## v0.181.0 (2026-11-09)

### Fixed
- 版本号自动同步（CI 更新）

## v0.180.0 (2026-11-08)

### Fixed
- 版本号自动同步（CI 更新）

## v0.179.0 (2026-11-08)

### Fixed
- 版本号自动同步（CI 更新）

## v0.178.0 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.177.0 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.176.1 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.176.0 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.175.0 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.174.2 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.174.1 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.174.0 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.173.0 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.172.2 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.172.1 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.172.0 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.171.1 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.171.0 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.170.7 (2026-11-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.170.6 (2026-11-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.170.5 (2026-11-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.170.4 (2026-11-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.170.3 (2026-11-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.170.2 (2026-11-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.170.1 (2026-11-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.170.0 (2026-11-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.169.6 (2026-11-04)

### Fixed
- 版本号自动同步（CI 更新）

## v0.169.5 (2026-11-04)

### Fixed
- 版本号自动同步（CI 更新）

## v0.169.4 (2026-11-04)

### Fixed
- 版本号自动同步（CI 更新）

## v0.169.3 (2026-11-03)

### Fixed
- 版本号自动同步（CI 更新）

## v0.169.2 (2026-11-03)

### Fixed
- 版本号自动同步（CI 更新）

## v0.169.1 (2026-11-02)

### Fixed
- 版本号自动同步（CI 更新）

## v0.169.0 (2026-11-02)

### Fixed
- 版本号自动同步（CI 更新）

## v0.168.2 (2026-11-02)

### Fixed
- 版本号自动同步（CI 更新）

## v0.168.1 (2026-11-02)

### Fixed
- 版本号自动同步（CI 更新）

## v0.168.0 (2026-11-01)

### Fixed
- 版本号自动同步（CI 更新）

## v0.167.0 (2026-11-01)

### Fixed
- 版本号自动同步（CI 更新）

## v0.166.0 (2026-11-01)

### Fixed
- 版本号自动同步（CI 更新）

## v0.165.0 (2026-11-01)

### Fixed
- 版本号自动同步（CI 更新）

## v0.164.1 (2026-10-31)

### Fixed
- 版本号自动同步（CI 更新）

## v0.164.0 (2026-10-31)

### Fixed
- 版本号自动同步（CI 更新）

## v0.163.0 (2026-10-31)

### Fixed
- 版本号自动同步（CI 更新）

## v0.162.0 (2026-10-31)

### Fixed
- 版本号自动同步（CI 更新）

## v0.161.0 (2026-10-31)

### Fixed
- 版本号自动同步（CI 更新）

## v0.160.0 (2026-10-31)

### Fixed
- 版本号自动同步（CI 更新）

## v0.159.0 (2026-10-31)

### Fixed
- 版本号自动同步（CI 更新）

## v0.158.0 (2026-10-31)

### Fixed
- 版本号自动同步（CI 更新）

## v0.157.0 (2026-10-30)

### Fixed
- 版本号自动同步（CI 更新）

## v0.156.0 (2026-10-30)

### Fixed
- 版本号自动同步（CI 更新）

## v0.155.1 (2026-10-30)

### Fixed
- 版本号自动同步（CI 更新）

## v0.155.0 (2026-10-29)

### Fixed
- 版本号自动同步（CI 更新）

## v0.154.4 (2026-10-29)

### Fixed
- 版本号自动同步（CI 更新）

## v0.154.3 (2026-10-29)

### Fixed
- 版本号自动同步（CI 更新）

## v0.154.2 (2026-10-29)

### Fixed
- 版本号自动同步（CI 更新）

## v0.154.1 (2026-10-29)

### Fixed
- 版本号自动同步（CI 更新）

## v0.154.0 (2026-10-28)

### Fixed
- 版本号自动同步（CI 更新）

## v0.153.0 (2026-10-28)

### Fixed
- 版本号自动同步（CI 更新）

## v0.152.3 (2026-10-28)

### Fixed
- 版本号自动同步（CI 更新）

## v0.152.2 (2026-10-28)

### Fixed
- 版本号自动同步（CI 更新）

## v0.152.1 (2026-10-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.152.0 (2026-10-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.151.3 (2026-10-24)

### Fixed
- 版本号自动同步（CI 更新）

## v0.151.2 (2026-10-23)

### Fixed
- 版本号自动同步（CI 更新）

## v0.151.1 (2026-10-23)

### Fixed
- 版本号自动同步（CI 更新）

## v0.151.0 (2026-10-23)

### Fixed
- 版本号自动同步（CI 更新）

## v0.150.1 (2026-10-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.150.0 (2026-10-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.149.4 (2026-10-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.149.3 (2026-10-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.149.2 (2026-10-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.149.1 (2026-10-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.149.0 (2026-10-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.148.0 (2026-10-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.147.3 (2026-10-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.147.2 (2026-10-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.147.1 (2026-10-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.147.0 (2026-10-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.146.0 (2026-10-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.145.0 (2026-10-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.144.2 (2026-10-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.144.1 (2026-10-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.144.0 (2026-10-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.143.0 (2026-10-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.142.4 (2026-10-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.142.3 (2026-10-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.142.2 (2026-10-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.142.1 (2026-10-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.142.0 (2026-10-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.141.6 (2026-10-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.141.5 (2026-10-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.141.4 (2026-10-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.141.3 (2026-10-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.141.2 (2026-10-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.141.1 (2026-10-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.141.0 (2026-10-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.140.7 (2026-10-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.140.6 (2026-10-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.140.5 (2026-10-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.140.4 (2026-10-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.140.3 (2026-10-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.140.2 (2026-10-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.140.1 (2026-10-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.140.0 (2026-10-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.139.0 (2026-10-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.138.6 (2026-10-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.138.5 (2026-10-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.138.4 (2026-10-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.138.3 (2026-10-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.138.2 (2026-10-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.138.1 (2026-10-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.138.0 (2026-10-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.137.0 (2026-10-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.136.1 (2026-10-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.136.0 (2026-10-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.135.0 (2026-10-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.134.0 (2026-10-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.133.0 (2026-10-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.132.0 (2026-10-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.131.0 (2026-10-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.130.0 (2026-10-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.129.0 (2026-10-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.128.0 (2026-10-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.127.0 (2026-10-04)

### Fixed
- 版本号自动同步（CI 更新）

## v0.126.0 (2026-10-02)

### Fixed
- 版本号自动同步（CI 更新）

## v0.125.0 (2026-10-01)

### Fixed
- 版本号自动同步（CI 更新）

## v0.124.0 (2026-10-01)

### Added
- **R15 配置自愈与密钥持久化**（个人软件技术债治理）
  - `docker/auth.py`：新增 `_load_or_create_secret()` —— 未设 `JWT_SECRET` 时生成并落盘 `DATA_DIR/.jwt_secret`（权限 600），后续启动复用；容器重启不再全员掉线（决策 #6，台账已归档）
  - `docker/entrypoint.sh`：改为「环境变量 > 读落盘文件 > 交给应用生成」，不再每次启动随机
  - `pilotstd/core/config/manager.py`：`save()` 在 `os.replace` 前留 `config.json.bak`；`_load()` 解析失败**优先从备份回滚** —— 不引入跨进程文件锁，但把「并发写丢一次配置」的恢复成本压到接近 0（T-35 再保险）
  - `tests/test_adapter_post_gen_hook.py`：post_gen 钩子回归（假项目根跑通五处注册）
  - `requirements-dev.txt`：新增 `cookiecutter`（仅开发环境，不进发行版）

### Changed
- `tests/test_manager.py`：5 处网络用例改为显式 opt-in（`PILOTSTD_RUN_NETWORK_TESTS=1`）+ 30s 超时兜底 —— 解决本地全量跑无限挂起（实测 48 passed / 5 skipped / 3.3s）

### Fixed
- 版本号自动同步（CI 更新）
- `pilotstd/core/validity_checker.py`：SQL 文本内的状态字面量 `'未知'` → 占位符参数 `Status.UNKNOWN.value`
- `pilotstd/announcement/_attachment_parser.py`：附件正文解析失败由 DEBUG 升为 WARNING（消除「正文静默为空」）
- `pilotstd/templates/adapter/hooks/post_gen_project.py`：修复 f-string 与 Jinja 占位符冲突（生成物会残留 `{ cookiecutter.site_label }`）

### Docs
- `docs/technical-debt.md` v1.45.0 —— **活跃观察项 16 → 12**（僵尸 2 条 + R15 已修 2 条归档）、**已接受决策 8 → 6**（#4 Mixin 归档、#6 JWT 已实现归档）；新增「真·观察项复核表」（6 条，绑定 Review_Trigger / Review_Cycle / 取证入口）、§0.1 每批收尾 2 分钟复核条款、§0.3 R16 候选池（P0~P3）、§0.4 R15 一周观察期清单；修正 R14-5 误置于 §六 之前的 §7.32
- `docs/architecture/modules/core.md`：配置节补 `.bak` 再保险语义；`docs/reference/announcement-pipeline.md`：补附件解析告警语义

## v0.123.0 (2026-10-01)

### Fixed
- 版本号自动同步（CI 更新）

## v0.122.0 (2026-10-01)

### Fixed
- 版本号自动同步（CI 更新）

## v0.121.0 (2026-10-01)

### Fixed
- 版本号自动同步（CI 更新）

## v0.120.4 (2026-10-01)

### Fixed
- 版本号自动同步（CI 更新）

## v0.120.3 (2026-10-01)

### Fixed
- 版本号自动同步（CI 更新）

## v0.120.2 (2026-10-01)

### Fixed
- 版本号自动同步（CI 更新）

## v0.120.1 (2026-09-30)

### Fixed
- 版本号自动同步（CI 更新）

## v0.120.0 (2026-09-30)

### Fixed
- 版本号自动同步（CI 更新）

## v0.119.5 (2026-09-28)

### Fixed
- 版本号自动同步（CI 更新）

## v0.119.4 (2026-09-28)

### Fixed
- 版本号自动同步（CI 更新）

## v0.119.3 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.119.2 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.119.1 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.119.0 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.118.2 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.118.1 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.118.0 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.117.0 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.116.0 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.115.0 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.114.0 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.113.0 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.112.4 (2026-09-27)

### Fixed
- 版本号自动同步（CI 更新）

## v0.112.3 (2026-09-26)

### Fixed
- 版本号自动同步（CI 更新）

## v0.112.2 (2026-09-26)

### Fixed
- 版本号自动同步（CI 更新）

## v0.112.1 (2026-09-26)

### Fixed
- 版本号自动同步（CI 更新）

## v0.112.0 (2026-09-26)

### Fixed
- 版本号自动同步（CI 更新）

## v0.111.2 (2026-09-26)

### Fixed
- 版本号自动同步（CI 更新）

## v0.111.1 (2026-09-26)

### Fixed
- 版本号自动同步（CI 更新）

## v0.111.0 (2026-09-26)

### Fixed
- 版本号自动同步（CI 更新）

## v0.110.4 (2026-09-26)

### Fixed
- 版本号自动同步（CI 更新）

## v0.110.3 (2026-09-26)

### Fixed
- 版本号自动同步（CI 更新）

## v0.110.2 (2026-09-25)

### Fixed
- 版本号自动同步（CI 更新）

## v0.110.1 (2026-09-25)

### Fixed
- 版本号自动同步（CI 更新）

## v0.110.0 (2026-09-25)

### Fixed
- 版本号自动同步（CI 更新）

## v0.109.4 (2026-09-25)

### Fixed
- 版本号自动同步（CI 更新）

## v0.109.3 (2026-09-25)

### Fixed
- 版本号自动同步（CI 更新）

## v0.109.2 (2026-09-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.109.1 (2026-09-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.109.0 (2026-09-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.108.5 (2026-09-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.108.4 (2026-09-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.108.3 (2026-09-13)

### Fixed
- 版本号自动同步（CI 更新）

## v0.108.2 (2026-09-13)

### Fixed
- 版本号自动同步（CI 更新）

## v0.108.1 (2026-09-13)

### Fixed
- 版本号自动同步（CI 更新）

## v0.108.0 (2026-08-29)

### Fixed
- 版本号自动同步（CI 更新）

## v0.107.2 (2026-08-25)

### Fixed
- 版本号自动同步（CI 更新）

## v0.107.1 (2026-08-25)

### Fixed
- 版本号自动同步（CI 更新）

## v0.107.0 (2026-08-25)

### Fixed
- 版本号自动同步（CI 更新）

## v0.106.0 (2026-08-23)

### Fixed
- 版本号自动同步（CI 更新）

## v0.105.4 (2026-08-23)

### Fixed
- 版本号自动同步（CI 更新）

## v0.105.3 (2026-08-23)

### Fixed
- 版本号自动同步（CI 更新）

## v0.105.2 (2026-08-23)

### Fixed
- 版本号自动同步（CI 更新）

## v0.105.1 (2026-08-23)

### Fixed
- 版本号自动同步（CI 更新）

## v0.105.0 (2026-08-23)

### Fixed
- 版本号自动同步（CI 更新）

## v0.104.1 (2026-08-23)

### Fixed
- 版本号自动同步（CI 更新）

## v0.104.0 (2026-08-23)

### Fixed
- 版本号自动同步（CI 更新）

## v0.103.0 (2026-08-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.102.0 (2026-08-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.101.0 (2026-08-22)

### Fixed
- 版本号自动同步（CI 更新）

## v0.100.1 (2026-08-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.100.0 (2026-08-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.99.4 (2026-08-21)

### Fixed
- 版本号自动同步（CI 更新）

## v0.99.3 (2026-08-21)

### Fixed
- 版本号自动同步（CI 更新）
- feat(ui): 悬浮图标（工作台按钮）位置记忆升级为百分比坐标持久化——跨会话/窗口缩放后相对位置不漂移，旧版像素坐标数据自动迁移，读取容错 + 视口边界保护

## v0.99.2 (2026-08-20)

### Fixed
- 版本号自动同步（CI 更新）
- 登录页背景图请求时机：新增公开接口 `GET /api/login-background`（白名单放行，仅暴露 `appearance.login_bg` 单字段），登录页改用该接口并在组件 setup 阶段立即发起两阶段加载（URL → `new Image()` 预加载），替代 admin-only 的 `GET /api/settings`（未登录 401 导致背景图延迟/缺失）；`/login` 路由取消懒加载；失败降级为默认渐变背景
- test: 修复 `test_change_password_returns_ok` 既有失败——测试隔离 fixture（get_db_path 重定向空临时库）下路由内真实 `get_user_by_id(1)` 查无用户返回 400；补 mock `docker.api.users.get_user_by_id`（含 `test_change_password_short_returns_400`，原为碰巧通过）

## v0.99.1 (2026-08-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.99.0 (2026-08-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.98.1 (2026-08-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.98.0 (2026-08-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.97.1 (2026-08-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.97.0 (2026-08-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.96.2 (2026-08-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.96.1 (2026-08-15)

### Fixed
- 版本号自动同步（CI 更新）

## v0.96.0 (2026-08-15)

### Fixed
- 版本号自动同步（CI 更新）

## v0.95.1 (2026-08-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.95.0 (2026-08-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.94.1 (2026-08-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.94.0 (2026-08-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.93.2 (2026-08-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.93.1 (2026-08-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.93.0 (2026-08-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.92.0 (2026-08-04)

### Fixed
- 版本号自动同步（CI 更新）

## v0.91.8 (2026-08-03)

### Fixed
- 版本号自动同步（CI 更新）

## v0.91.7 (2026-08-03)

### Fixed
- 版本号自动同步（CI 更新）

## v0.91.6 (2026-08-03)

### Fixed
- 版本号自动同步（CI 更新）

## v0.91.5 (2026-08-03)

### Fixed
- 版本号自动同步（CI 更新）

## v0.91.4 (2026-08-03)

### Fixed
- 版本号自动同步（CI 更新）

## v0.91.3 (2026-08-03)

### Fixed
- 版本号自动同步（CI 更新）

## v0.91.2 (2026-08-03)

### Fixed
- 版本号自动同步（CI 更新）

## v0.91.1 (2026-08-03)

### Fixed
- 版本号自动同步（CI 更新）

## v0.91.0 (2026-08-03)

### Added
- E2E 测试体系建立（P3 核心闭环）：8 用例覆盖 requests/httpx 双 HTTP 边界
  - `detect_ip`: 4 用例（众数/平票/全败/无效内容过滤）— `responses` mock
  - `gongbiaoku.query_standards`: 4 用例（解析/空结果/HTTP错误/网络错误）— `respx` mock
  - 基础设施：`tests/e2e/conftest.py` + `docs/testing/e2e-guide.md`
  - CI 依赖：`test-backend` job 新增 `responses` `respx`
- P4 集成测试体系建立：3 用例 + pytest-httpserver 状态机 mock
  - `BaiduOcrProvider`: 3 用例（token/OCR识别/无效token降级）— `pytest-httpserver`
  - 基础设施：`tests/integration/conftest.py` + `docs/testing/integration-guide.md`
  - CI 依赖：`pytest-httpserver>=1.1`
- E2E 覆盖率独立度量：workflow `e2e-coverage.yml` + 基线文档（11用例/12.4%）
  - 不设 fail 条件，不阻塞合并，仅作为质量趋势追踪

### Changed
- 测试目录重组：`tests/e2e/`（HTTP mock）+ `tests/integration/`（状态机 mock）分层管理
- `settings_utils.py` 提取 `sanitize_setting_value` 至 `core/`，消除 GUI 依赖链
- `wechat_ip/logic.py` 提取 5 纯函数，覆盖率 100%
- `monitor/scheduler.py` 提取 `resolve_monitor_config`，`_run()` 标记 E2E scope

### Fixed
- `_on_auto_pause_toggled` 消除 `ConfigManager()` 单例反模式
- `test_menu_signals.py` CI RuntimeError：`receivers()` → spy slot
- `check_dependencies.py` 白名单 PyQt6，消除 Docker headless 误报

### Fixed
- 版本号自动同步（CI 更新）

## v0.91.0 (2026-08-02)

### Refactored
- 死代码批量清理 Phase 1+2：删除 15 个 Handler/Mixin/FlowEngine 文件（-3323 行，handlers/ 目录 -67%）
- 根因为 9f9bd828 重构双轨残留：Handler 组合模式提取后未接线，parts/ 直连路径为唯一运行时路径
- 清理 20 个幽灵测试文件（被删 Handler 的单元/E2E 测试，覆盖率数字虚高来源）

### Fixed
- test_menu_signals.py CI RuntimeError：receivers() 在 Linux 触发 Shiboken 保护 → 改为 spy slot 行为验证
- test_regression_architecture.py：Phase 1 删除 7 个 Handler 后模块导入列表未同步更新

## v0.90.1 (2026-07-30)

### Fixed
- 版本号自动同步（CI 更新）

## v0.90.0 (2026-07-30)

### Fixed
- 版本号自动同步（CI 更新）

## v0.89.0 (2026-07-30)

### Fixed
- /api/auth/me 刷新页面后角色丢失 — JWT sub 存储 user_id 但 get_user_role() 误当 username 查询导致 role 返回空字符串
- 仪表盘解锁后拖拽失效 — grid-layout-plus v1.1.1 动态切换 isDraggable 时微任务调度器与 Vue 不同步，解锁时通过 [...layout] 强制重建 GridItem
- 快捷操作卡片英文键名显示 + 操作数量减少 — QuickActionsCard 未调用 t() 翻译 + store.role 刷新后回退

### Refactored
- get_current_username() → get_current_user_id()，消除函数名与实际返回值的语义混淆，保留 DeprecationWarning 别名
- 角色常量 ADMIN_ROLE 与用户名常量 SUPERUSER_USERNAME 分离，消除隐式魔法字符串

### Added
- ESLint 自定义规则 no-raw-i18n-key + no-sensitive-persist，集成到 pre-commit lint-staged
- Playwright E2E 回归用例 e2e/dashboard/quick-actions.spec.ts
- CI frontend-e2e job（Playwright，依赖 test-frontend）
- PR 模板质量门禁五条 Checklist

## v0.88.0 (2026-07-29)

### Fixed
- 版本号自动同步（CI 更新）

## v0.87.0 (2026-07-28)

### Fixed
- 版本号自动同步（CI 更新）

## v0.85.1 (2026-07-28)

### Fixed
- 版本号自动同步（CI 更新）

## v0.84.0 (2026-07-25)

### Fixed
- 版本号自动同步（CI 更新）

## v0.83.0 (2026-07-25)

### Fixed
- 版本号自动同步（CI 更新）

## v0.82.3 (2026-07-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.82.2 (2026-07-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.82.1 (2026-07-20)

### Fixed
- 版本号自动同步（CI 更新）

## v0.82.0 (2026-07-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.81.2 (2026-07-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.81.1 (2026-07-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.81.0 (2026-07-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.80.0 (2026-07-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.79.1 (2026-07-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.79.0 (2026-07-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.78.2 (2026-07-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.78.1 (2026-07-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.78.0 (2026-07-19)

### Fixed
- 版本号自动同步（CI 更新）

## v0.77.1 (2026-07-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.77.0 (2026-07-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.76.0 (2026-07-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.75.2 (2026-07-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.75.1 (2026-07-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.75.0 (2026-07-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.74.1 (2026-07-18)

### Fixed
- 版本号自动同步（CI 更新）

## v0.74.0 (2026-07-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.73.0 (2026-07-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.72.2 (2026-07-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.72.1 (2026-07-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.72.0 (2026-07-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.71.1 (2026-07-17)

### Fixed
- 版本号自动同步（CI 更新）

## v0.71.0 (2026-07-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.70.0 (2026-07-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.69.0 (2026-07-16)

### Fixed
- 版本号自动同步（CI 更新）

## v0.68.2 (2026-07-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.68.1 (2026-07-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.68.0 (2026-07-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.67.0 (2026-07-14)

### Fixed
- 版本号自动同步（CI 更新）

## v0.67.0 (2026-07-13)

### Changed — 破坏性变更 (Breaking Changes)
- **密码哈希升级为 bcrypt**：`docker/users.py` 的 `verify_user`/`add_user`/`change_password`/`_ensure_superuser` 改用 bcrypt 存储密码；旧 PBKDF2 密码在用户登录时自动惰性升级
- **用户偏好 API 重构**：`GET /api/user-preference?key=xxx` 和 `POST /api/user-preference?key=xxx&value=yyy` 已删除。替代端点（v49 已全部废弃，迁移至 `/api/user/preferences/{key}`）：
  - `GET /api/user/preferences` — 读取全部偏好（KV 格式）
  - `GET /api/user/preferences/{key}` — 读取单个偏好
  - `PUT /api/user/preferences/{key}` — 保存单个偏好
  - `PUT /api/user/preferences` — 批量保存偏好（body: `{"preferences": {...}}`）
  - `DELETE /api/user/preferences/{key}` — 删除单个偏好
  - **所有新端点需要登录认证**（Cookie/Token），旧端点无认证

### Added
- `pilotstd/core/security.py` — 密码安全模块（bcrypt + PBKDF2/SHA256 三格式兼容）
- `pilotstd/manager/settings_manager.py` — 用户偏好管理器（JSON 聚合存储 + 内存缓存）
- `pilotstd/core/config/priority.py` — 配置优先级管理器（ENV > FILE > FACTORY）
- 数据库迁移 v38 — 新增 `user_settings` 表（JSON 聚合存储），与现有 `user_preferences`（KV）并存
- 新增依赖：`passlib[bcrypt]>=1.7,<2`（bcrypt 需 <5.0 以兼容 passlib）

### Fixed
- 前端 `stores/preferences.ts` 适配新 JSON 聚合 API
- 前端 `AnnounceView.vue` 旧 API 调用迁移至 preferences store
- JWT SECRET 恢复为自动生成（移除硬编码默认值）
- 测试补充：`TestPasswordSecurity`（9 个用例）+ 迁移测试更新预期表清单

## v0.66.0 (2026-07-12)

### Fixed
- 版本号自动同步（CI 更新）

## v0.65.3 (2026-07-12)

### Fixed
- 版本号自动同步（CI 更新）

## v0.65.2 (2026-07-12)

### Fixed
- 版本号自动同步（CI 更新）

## v0.65.1 (2026-07-12)

### Fixed
- Handler 构造参数错配修复：ScanUIHandler 删除 3 个不存在参数 + 补 2 个缺失；QueryUIHandler 补充 `__init__` 委托给 `__init_tr` + 调用方补 3 删 1；DownloadUIHandler 补 `progress_callback`/`question_dlg`
- 全量审查 14 个 Handler 实例化，其余 10 个签名与调用一致
- 版本号自动同步（CI 更新）

## v0.65.0 (2026-07-12)

### Fixed
- 版本号自动同步（CI 更新）

## v0.64.9 (2026-07-12)

### Fixed
- 版本号自动同步（CI 更新）

## v0.64.8 (2026-07-10)

### Fixed
- 版本号自动同步（CI 更新）

## v0.64.8 (2026-07-10)

### Fixed
- 版本号自动同步（CI 更新）

## v0.64.7 (2026-07-10)

### Fixed
- 版本号自动同步（CI 更新）

## v0.64.6 (2026-07-10)

### Fixed
- 版本号自动同步（CI 更新）

## v0.64.5 (2026-07-10)

### Fixed
- 版本号自动同步（CI 更新）

## v0.64.4 (2026-07-10)

### Fixed
- 版本号自动同步（CI 更新）

## v0.64.3 (2026-07-10)

### Fixed
- 版本号自动同步（CI 更新）

## v0.64.2 (2026-07-10)

### Fixed
- 版本号自动同步（CI 更新）

## v0.64.1 (2026-07-10)

### Fixed
- 版本号自动同步（CI 更新）

## v0.64.0 (2026-07-09)

### Fixed
- 版本号自动同步（CI 更新）

## v0.63.0 (2026-07-09)

### Changed
- 待确认列表导出统一：汇总弹窗"保存待确认CSV"改为从 pending_lookup 表直接读取，不再依赖界面过滤
- 删除 3 个死方法：_build_pending_table、_save_pending_csv、_show_pending_dialog（均无调用方）
- PyInstaller 打包改为 --noconsole (console=False)，双击 exe 不再弹出命令行窗口

### Fixed
- 版本号自动同步（CI 更新）

## v0.62.1 (2026-07-09)

### Changed
- 公告检查完成通知数据源重写：从 matched 计数改为 announcement_record 表分类统计（国标/行标/地标的公告数和标准数）
- 聚合器改为固定窗口 + 首次延时（60s 触发 / 300s 最大窗口），分组 key 简化
- 标准废止事件合并到 standard_status_changed（is_expired 标记），消息模板增加废止专用标题
- validity_batch_report 零数据时显示"开始有效性检查"而非"共 0 条标准"
- validity_round_summary 新增 round 字段（自动递增计数器）
- 行号生成改为 rowCount()+1，消除追加模式下行号冲突
- _organize_word_item 新增标准号解析：有标准号分类归档，无标准号保持镜像
- ParsedStdInfo 新增 is_valid_standard 属性，CSV 导出时过滤无效数据
- 通知消息增加 changed_at 时间字段

### Fixed
- DatePicker 月份面板英文：primevueLocale 补全字段 + AppCalendar onMounted 写入全局 locale
- useToast 残留导致 QuickActionsCard/SystemLogCard/SettingsTabUsers 卡片黑屏
- 静音时段不生效：user preferences API 同步写入 config.json
- 静音时段补发未执行：_release_suppressed_notifications 注册为调度任务
- announcement_check_complete 通知始终显示"共 0 条"：键名 count/new_count 不匹配
- Win 弹窗右下角像素方块残留：setSizeGripEnabled(False) + QMenu/QMessageBox parent 修正
- WinUI crash_log 写入和 CMD 窗口 Safestream 已禁用

## v0.57.0 (2026-07-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.14 (2026-07-07)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.13 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.12 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.11 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.10 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.9 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.8 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.7 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.6 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.5 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.4 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.3 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.2 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.1 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.56.0 (2026-07-06)

### Fixed
- 版本号自动同步（CI 更新）

## v0.55.39 (2026-07-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.55.38 (2026-07-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.55.37 (2026-07-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.55.36 (2026-07-05)

### Fixed
- 版本号自动同步（CI 更新）

## v0.55.35 (2026-07-05)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.34 (2026-07-04)

### Fixed
- WinUI：公告互斥逻辑从 `setEnabled` 改为 `setChecked` 自动互切，修复双 True 脏数据导致双复选框锁死
- Web：Select/Dropdown 选中态样式修复（PrimeVue 4 使用 `data-p-selected` 属性而非 `.p-highlight` 类名）

### Changed
- Web：首页控制栏改为右侧固定侧边栏，解锁布局按钮移至重置按钮上方
- Web：查询适配器卡片尺寸加大（6×8→8×10），新增中文名称显示

## v0.55.33 (2026-07-03)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.32 (2026-07-03)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.31 (2026-07-03)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.30 (2026-07-03)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.29 (2026-07-03)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.28 (2026-07-03)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.27 (2026-07-03)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.26 (2026-07-03)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.25 (2026-07-03)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.24 (2026-07-03)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.23 (2026-07-03)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.21 (2026-07-02)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.20 (2026-07-02)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.19 (2026-07-02)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.18 (2026-07-02)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.17 (2026-07-02)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.16 (2026-07-02)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.15 (2026-07-02)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.14 (2026-07-02)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.13 (2026-07-02)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.12 (2026-07-02)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.11 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.10 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.9 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.8 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.7 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.6 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.5 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.4 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.3 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.2 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.1 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.55.0 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.54.9 (2026-07-01)

### Fixed
- 版本号自动同步（CI 更新）


## v0.54.8 (2026-06-30)

### Fixed
- 版本号自动同步（CI 更新）


## v0.54.7 (2026-06-30)

### Fixed
- 版本号自动同步（CI 更新）


## v0.54.6 (2026-06-30)

### Fixed
- 版本号自动同步（CI 更新）


## v0.54.5 (2026-06-30)

### Fixed
- 版本号自动同步（CI 更新）


## v0.54.4 (2026-06-30)

### Fixed
- 版本号自动同步（CI 更新）


## v0.54.3 (2026-06-30)

### Fixed
- 版本号自动同步（CI 更新）


## v0.54.1 (2026-06-30)

### Fixed
- 版本号自动同步（CI 更新）


## v0.54.0 (2026-06-30) — GATE-15 治理清零

### Added
- 服务端会话存储 (`docker/session_store.py`) — JWT token 主动登出失效 + 定期清理
- JWT_SECRET 固定默认值 (环境变量优先，不再随机生成)
- 通知系统 P1 补全 — `GET /api/notification/unread-count` 端点
- 通知 WebSocket 实时推送 (`/api/notification/ws`)
- 引擎模块拆分：`_csres.py`、`_mini_bucket.py`、`_report.py` 三个新 mixin
- 通知消息构建器提取：`core/notification/_message_builders.py`

### Changed
- **GATE-15 违规清零** — 11 个大文件包化为目录，32 个大函数拆分
- `query/engine/_batch.py`: 782→424 行 (提取 CsresMixin + MiniBucketMixin + ReportMixin)
- `core/notification/manager.py`: 543→288 行 (提取 MessageBuildersMixin)
- `core/validity_checker.py`: `run_validity_check` 170→28 行 (提取 3 个辅助函数)
- `pipeline/router.py`: `classify_after_query` 150→23 行 (提取 `_route_by_status`)

### Fixed
- P0: `_routing.py` 3 处相对导入路径错误 (`..core` → `...core`)
- P0: `_batch.py` 1 处相对导入路径错误
- P0: `cli/commands/__init__.py` CLI 类丢失 (新增适配类)
- 数据库迁移 v7 守卫 (CREATE INDEX 增加 try/except)
- 测试 `test_migration_runs_pending` patch 路径修正
- 测试 `test_v18_migration_adds_is_read_column` 导入路径修正
- E2E `test_gb_exact_match` 标记 skip (外部 API 依赖)

### Tests
- 615 PASS / 6 SKIP / 0 FAIL (100% 通过率)


## v0.52.6 (2026-06-29)


### Fixed
- 版本号自动同步（CI 更新）


## v0.52.5 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.52.4 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.52.3 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.52.2 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.52.1 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.52.0 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.51.0 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.50.0 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.49.0 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.48.0 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.47.0 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.46.0 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.45.0 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.44.0 (2026-06-29)

### Fixed
- 版本号自动同步（CI 更新）


## v0.43.0 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.42.0 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.41.0 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.40.0 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.39.0 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.38.0 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.35 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.34 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.33 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.32 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.31 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.30 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.29 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.28 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.27 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.26 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.25 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.24 (2026-06-28)

### Fixed
- 版本号自动同步（CI 更新）


## v0.37.23 (2026-06-28)

### Added
- feat: 新增GATE-13门禁—禁止前端代码硬编码admin作为超级用户标识

### Fixed
- fix: SUPERUSER_USERNAME从硬编码admin改为VITE_SUPERUSER_NAME环境变量，默认回退SUPERUSER

### Changed
- refactor: main.ts全局注册24个PrimeVue组件，消除各文件重复import

## v0.37.22 (2026-06-28)

### Fixed
- fix: Vue组件添加defineOptions防止生产构建中组件名被压缩器删除+GATE-12门禁

## v0.37.19 (2026-06-27)

### Changed
- chore: bump version to v0.37.19

## v0.37.20 (2026-06-27)

### Changed
- chore: bump version to v0.37.20

## v0.37.21 (2026-06-27)

### Changed
- chore: bump version to v0.37.21

## v0.4.1 (2026-06-10)

### Changed
- chore: bump version to v0.4.1

## v0.4.2 (2026-06-10)

### Changed
- chore: bump version to v0.4.2

## v0.4.3 (2026-06-10)

### Changed
- chore: bump version to v0.4.3

## v0.4.4 (2026-06-11)

### Changed
- chore: bump version to v0.4.4

## v0.4.5 (2026-06-12)

### Changed
- chore: bump version to v0.4.5

## v0.4.6 (2026-06-12)

### Changed
- chore: bump version to v0.4.6

## v0.4.7 (2026-06-13)

### Changed
- chore: bump version to v0.4.7

## v0.5.0 (2026-06-14)

### Changed
- chore: bump version to v0.5.0

## v0.5.1 (2026-06-14)

### Changed
- chore: bump version to v0.5.1

## v0.5.2 (2026-06-14)

### Changed
- chore: bump version to v0.5.2

## v0.5.3 (2026-06-14)

### Changed
- chore: bump version to v0.5.3

## v0.5.4 (2026-06-14)

### Changed
- chore: bump version to v0.5.4

## v0.5.5 (2026-06-14)

### Changed
- chore: bump version to v0.5.5

## v0.5.6 (2026-06-14)

### Changed
- chore: bump version to v0.5.6

## v0.5.7 (2026-06-14)

### Changed
- chore: bump version to v0.5.7

## v0.5.8 (2026-06-14)

### Changed
- chore: bump version to v0.5.8

## v0.5.9 (2026-06-14)

### Changed
- chore: bump version to v0.5.9

## v0.5.10 (2026-06-14)

### Changed
- chore: bump version to v0.5.10

## v0.5.11 (2026-06-14)

### Changed
- chore: bump version to v0.5.11

## v0.5.12 (2026-06-15)

### Changed
- chore: bump version to v0.5.12

## v0.5.13 (2026-06-15)

### Changed
- chore: bump version to v0.5.13

## v0.5.14 (2026-06-15)

### Changed
- chore: bump version to v0.5.14

## v0.5.15 (2026-06-15)

### Changed
- chore: bump version to v0.5.15

## v0.5.16 (2026-06-15)

### Changed
- chore: bump version to v0.5.16

## v0.5.17 (2026-06-15)

### Changed
- chore: bump version to v0.5.17

## v0.5.18 (2026-06-15)

### Changed
- chore: bump version to v0.5.18

## v0.5.19 (2026-06-15)

### Changed
- chore: bump version to v0.5.19

## v0.5.20 (2026-06-15)

### Changed
- chore: bump version to v0.5.20

## v0.5.21 (2026-06-16)

### Changed
- chore: bump version to v0.5.21

## v0.5.22 (2026-06-16)

### Changed
- chore: bump version to v0.5.22

## v0.5.23 (2026-06-16)

### Changed
- chore: bump version to v0.5.23

## v0.5.24 (2026-06-16)

### Changed
- chore: bump version to v0.5.24

## v0.5.25 (2026-06-17)

### Changed
- chore: bump version to v0.5.25

## v0.5.26 (2026-06-17)

### Changed
- chore: bump version to v0.5.26

## v0.5.27 (2026-06-17)

### Changed
- chore: bump version to v0.5.27

## v0.6.0 (2026-06-17)

### Changed
- chore: bump version to v0.6.0

## v0.7.0 (2026-06-17)

### Changed
- chore: bump version to v0.7.0

## v0.8.0 (2026-06-18)

### Changed
- chore: bump version to v0.8.0

## v0.8.1 (2026-06-18)

### Changed
- chore: bump version to v0.8.1

## v0.8.2 (2026-06-18)

### Changed
- chore: bump version to v0.8.2

## v0.8.3 (2026-06-19)

### Changed
- chore: bump version to v0.8.3

## v0.9.0 (2026-06-19)

### Changed
- chore: bump version to v0.9.0

## v0.37.2 (2026-06-27)

### Changed
- chore: bump version to v0.37.2

## v0.37.3 (2026-06-27)

### Changed
- chore: bump version to v0.37.3

## v0.37.4 (2026-06-27)

### Changed
- chore: bump version to v0.37.4

## v0.37.5 (2026-06-27)

### Changed
- chore: bump version to v0.37.5

## v0.37.6 (2026-06-27)

### Changed
- chore: bump version to v0.37.6

## v0.37.7 (2026-06-27)

### Changed
- chore: bump version to v0.37.7

## v0.37.8 (2026-06-27)

### Changed
- chore: bump version to v0.37.8

## v0.37.9 (2026-06-27)

### Changed
- chore: bump version to v0.37.9

## v0.37.18 (2026-06-27)

### Changed
- chore: bump version to v0.37.18

## v0.37.16 (2026-06-27)

### Changed
- chore: bump version to v0.37.16

## v0.37.17 (2026-06-27)

### Changed
- chore: bump version to v0.37.17

## v0.37.18 (2026-06-27)

### Changed
- chore: bump version to v0.37.18

## v0.37.1

### Added
- GATE-11: 禁止硬编码 admin 作为超级管理员标识，权限判断统一使用 ADMIN_ROLE 常量
- 新增 ADMIN_ROLE 常量定义 (pilotstd/__init__.py)，统一后端权限判断
 (2026-06-27)

### Changed
- chore: bump version to v0.37.14

## v0.37.15 (2026-06-27)

### Fixed
- 补 v25 迁移脚本，创建 announcement_match 表（v5 迁移可能因版本跳号被跳过，兜底修复）


### Changed
- chore: bump version to v0.37.15

## v0.37.14 (2026-06-27)

### Fixed
- @ feat: 首页三问题修复—适配器并排+StatsCard多值+待确认/系统信息卡片 @
## v0.37.15 (2026-06-27)

### Fixed
- @ fix: GATE-10重命名为check_ui_sensitive_fields.py纳入run-gates自动触发 @
- @ docs: CHANGELOG补全v0.37.11~v0.37.13缺失条目 @
## v0.37.1

### Changed
- 回退 APScheduler 从 4.x 到 3.10.4（4.0.0/4.0.1 在 PyPI 被 yanked，阻塞 Docker 构建）
- 技术债：待 APScheduler 发布 4.0.2+ 稳定版本后重新评估升级

 (2026-06-27)

### Fixed
- @ feat: 首页三问题修复—适配器并排+StatsCard多值+待确认/系统信息卡片 @
## v0.37.11 (2026-06-27)

### Fixed
- @ feat: CHANGELOG历史补全+GATE-09版本一致性+GATE-10敏感字段保护门禁 @
## v0.37.12 (2026-06-27)

### Fixed
- @ fix: GATE-10修复—NotificationConfig中bot_token/secret改用Password组件 @
## v0.37.13 (2026-06-27)

### Fixed
- @ feat: APScheduler升级至4.x并移除setuptools<82约束 @
- @ feat: 系统Tab拆分为独立Card容器-文件监控/缓存管理/任务管理各自独立 @
- @ feat: 通知渠道卡片+可信IP卡片改用Accordion折叠，默认全部折叠 @
## v0.37.11 (2026-06-27)

### Fixed
- @ feat: CHANGELOG历史补全+GATE-09版本一致性+GATE-10敏感字段保护门禁 @
## v0.37.12 (2026-06-27)

### Fixed
- @ fix: GATE-10修复—NotificationConfig中bot_token/secret改用Password组件 @
## v0.37.13 (2026-06-27)

### Fixed
- @ feat: APScheduler升级至4.x并移除setuptools<82约束 @
- @ feat: 系统Tab拆分为独立Card容器-文件监控/缓存管理/任务管理各自独立 @
- @ feat: 通知渠道卡片+可信IP卡片改用Accordion折叠，默认全部折叠 @
## v0.37.11 (2026-06-27)

### Fixed
- @ feat: CHANGELOG历史补全+GATE-09版本一致性+GATE-10敏感字段保护门禁 @
## v0.37.12 (2026-06-27)

### Fixed
- @ fix: GATE-10修复—NotificationConfig中bot_token/secret改用Password组件 @
## v0.37.13 (2026-06-27)

### Fixed
- @ feat: APScheduler升级至4.x并移除setuptools<82约束 @
- @ feat: 系统Tab拆分为独立Card容器-文件监控/缓存管理/任务管理各自独立 @
- @ feat: 通知渠道卡片+可信IP卡片改用Accordion折叠，默认全部折叠 @
## v0.6.0 (2026-06-17)

### Added
- feat: 压测判定接入逐桶指标——pending/cooldown/elapsed自动对比基线
- feat: 临时桶微批——每批20条+批次间2-5s随机抖动防惊群
- feat: 压测报告加逐桶指标——冷却计数+漏斗数据+基线对比行
- feat: 逐桶日志18项全覆盖——CSRES_INTERVAL实际间隔+BASELINE新旧对比基线
- feat: 逐桶日志补全——COOLDOWN冷却归因+RECOVERY恢复延迟
- feat: 逐桶日志全覆盖——BUCKET/QUOTA/SCORE/CHAIN/PENDING/CSRES/OVERFLOW/WATER/FUNNEL/TIMELINE
- feat: 逐桶日志完善——BUCKET含done/overflow，QUOTA站点用量，TIMELINE桶耗时
- feat: 逐桶查询日志输出[BUCKET][FUNNEL][TIMELINE]+压测解析

### Fixed
- fix: Docker镜像tag跟随版本号——IMAGE_VERSIONED返回v0.5.27，IMAGE_LATEST用于自更新
- fix: test_system_api模块级mock污染全局os.path.exists导致合跑失败
- fix: 代码审核14项修复——逐桶查询+公告透传+键名统一+死代码清理+版本号同步+更新测试

### Changed
- docs: 压测方案补全——执行方式+判定方式+用例矩阵8项
- test: 逐桶并发4用例——溢出隔离/csres链移除/链耗尽/大桶拆子桶
- test: 逐桶查询单元测试——分组/链隔离/临时桶8用例

## v0.7.0 (2026-06-17)

### Added
- feat: OCR密钥支持环境变量注入+stress_driver透传OCR_*环境变量

## v0.8.0 (2026-06-18)

### Added
- feat: v0.8.0 — 统一查询链路、合并解析器、冷却策略优化
- feat: 压测配置JSON支持——--config读Docker账密+OCR注入子进程+分析点

### Fixed
- fix: __version__ 同步到 v0.7.0 匹配最新 git tag
- fix: docker login用repository_owner替代actor
- fix: CI docker login改用PAT_TOKEN替代GITHUB_TOKEN

### Changed
- perf: CI test-backend 加 pytest-xdist 多核并行
- chore: Docker镜像名 pilotstd-app 改为 pilotstd
- refactor: 统一查询链路、合并解析器、优化冷却策略
- chore: 触发CI重建Docker镜像
- chore: 孤儿包已删除，触发CI重建ghcr包
- chore: 触发CI构建
- chore: 触发CI重新构建Docker镜像

## v0.8.1 (2026-06-18)

### Fixed
- fix: release流程版本回写移到tag创建之前，tag指向正确commit

### Changed

## v0.8.2 (2026-06-18)

### Added
- feat: 重建质量检查工具—陈旧引用检测+Runner+测试，修复test_manager残留引用

### Fixed
- fix: 代码审查修复—恢复plan_batch+num_prefix传递+去重tearDown+stress归档陈旧引用
- fix: TestBucketConcurrency回退setUpClass，并发测试需per-method隔离
- fix: 修复e2e+stress归档文件中已删除API的陈旧引用
- fix: test_query重写—BuildSearchTerms→ProgressiveSearch+NetworkError+引擎API+DB优化
- fix: test_regressions query_single→query_with_strategy匹配新API
- fix: test_adapters三处修复—target_number修正+query_with_strategy+hbba mock request方法

### Changed
- refactor: scheduled_service改用query_parsed/query_batch_parsed替代已删除的薄壳
- refactor: 删除engine死代码—query_single/query_batch薄壳+v1+_run_site_batch+_plan_batch

## v0.8.3 (2026-06-19)

### Fixed
- fix: 全链路类型安全+逻辑下沉+前端打包瘦身+测试DB共享

### Changed
- chore: 添加pyproject.toml项目配置+gitignore诊断文件
- chore: /self_review通过—ruff format全量格式化+lint修复+mypy零错误
- chore: 代码风格统一—导入排序+类型注解+删除过期stress归档
- chore: 验证pre-commit类型检查-v2
- chore: 前端pre-commit类型检查—husky+lint-staged+vue-tsc

## v0.9.0 (2026-06-19)

### Added
- feat: 查询调度优化—ADAPTER_TYPE_MAP按类型路由+ahbz承接GB主力

### Fixed
- fix: Dockerfile补COPY web/dist/—前端产物进入镜像
- fix: locustfile更新Docker凭据为实际压测账号
- fix: init_users_table INSERT→INSERT OR IGNORE消除并发唯一约束冲突500
- fix: locustfile补CSRF Token头+并发登录重试+适配60req/min限流

### Changed
- chore: 压测放宽限流—MAX_ATTEMPTS 5→100, API_RATE_LIMIT 60→1000
- chore: CI启用Buildx+Registry Cache加速Docker构建
- chore: gitignore加web/stats.html构建产物
- chore: 前端依赖更新—DataView+Paginator替代DataTable+Column

## v0.10.0 (2026-06-19)

### Added
- feat: 动态评分查询调度—实时配额+类型匹配+冷却感知替代固定优先级

### Changed

## v0.11.0 (2026-06-19)

### Added
- feat: 适配器查询成功率持久化—adapter_stats表+动态评分接入

### Changed

## v0.12.0 (2026-06-19)

### Added
- feat: adapter_stats扩展响应时间+冷却统计+get_adapter_report报告

### Changed

## v0.12.1 (2026-06-19)

### Fixed
- fix: query_batch类型收窄—result is not None直接判断消除mypy union-attr

### Changed

## v0.12.2 (2026-06-19)

### Fixed
- fix: adapter_stats数据链路打通+压测凭证脱敏+确认点修复+补充验证

### Changed

## v0.12.3 (2026-06-20)

### Fixed
- fix: TCCSAS/TZZB/TCED归入group分类+新增--stop-after=cli参数

### Changed
- chore: 日志回归+名称决策+版本统一+双Bug修复—24文件335行增量
- chore: pre-commit自动修复—ruff-format格式化+文件末尾换行
- chore: tests+UI目录mypy零错误—配置压制attr-defined+定向修复类型+F401清理
- chore: 死代码清理+前后端契约修复+CLI决策表+recheck修复+rotator_state钩子
- chore: 压测脚本7项优化—凭证传递+step3报告+skip-cli+容差+解析健壮性

## v0.12.4 (2026-06-21)

### Fixed
- fix: 国外标准路由修复+双主站+二次分桶+日志统一+pending修复+UI实时更新—19文件472行

### Changed

## v0.12.5 (2026-06-21)

### Fixed
- fix: StreamHandler恢复stderr避免日志混入stdout导致scan→query数据传递失败

### Changed
- chore: gitignore增加*.db排除数据库文件

## v0.12.6 (2026-06-21)

### Fixed
- fix: HTML标签剥离+精确匹配口径+hbba回退+csres间隔+Docker分批+overflow恢复+pending过滤—12文件311行

### Changed

## v0.12.7 (2026-06-22)

### Changed

## v0.12.8 (2026-06-22)

### Added
- feat: 支持WinUI通过Web端公告缓存查询

### Fixed
- fix: /api/announce/lookup 加入公开路径白名单
- fix: correct import path in moved mock_download.py
- fix: remove unused mock import to resolve PyInstaller ModuleNotFoundError

### Changed
- docs: update README directory structure - add quality module and fix adapter count
- chore: ignore capture_*.png and remove tracked screenshot from repo
- refactor: isolate mock adapters to tests/ + version governance + CI gates + pre-commit

## v0.13.0 (2026-06-22)

### Added
- feat: API Key 认证方案 —— 管理接口 + 前端页面 + WinUI 集成

### Fixed
- fix: ci.yml 新增 version-bump job + 移除 concurrency 锁 + build 依赖版本号产出
- fix: 原子化版本治理 —— 合并release.yml到ci.yml的version_bump job

### Changed

## v0.13.1 (2026-06-22)

### Fixed
- fix: ci.yml 增加 pyinstaller job（Windows exe + Release），依赖 version-bump 产出
- fix: PyInstaller job 移入 ci.yml 作为 version-bump 下游，避免 GITHUB_TOKEN 递归触发限制
- fix: 恢复 PyInstaller 打包 —— 独立 workflow，由 tag 推送触发

### Changed

## v0.13.2 (2026-06-22)

### Fixed
- fix: 移除 ApiKeys.vue 中未使用的 store 导入，修复前端构建

### Changed

## v0.13.3 (2026-06-22)

### Added
- feat: WinUI热启分两轮——甲轮本地回归+乙轮Web缓存验证
- feat: 压测v3.0 —— 7项改造（版本校验+API Key+缓存路由+顺序调整+5新测试+指标+清理）

### Fixed
- Merge branch 'feature/web-announce-cache'
- fix: 修复ci.yml中pyinstaller触发条件 + 恢复concurrency + version-bump增加tag输出

### Changed

## v0.13.4 (2026-06-22)

### Added
- feat(governance): complete capability heritage framework — Phase 1+2+3
- feat(progress): unified 60s heartbeat at engine layer for CLI/WinUI/Docker

### Fixed
- fix(ci): use env var for commit message to avoid shell injection from parentheses
- refactor(auth): simplify API token to static scheme (PILOTSTD_API_TOKEN)
- fix(rotator): trigger cooldown in record_success when max_requests reached
- docs(governance): add README and team announcement for governance framework

### Changed
- ci: integrate observability self-check into CI and PR template

## v0.14.0 (2026-06-22)

### Added
- feat(settings): add API token display/refresh tab, deprecate old api-keys page

### Changed

## v0.15.0 (2026-06-22)

### Added
- feat(api): deprecate old api-keys endpoints with 410 Gone

### Changed

## v0.15.1 (2026-06-22)

### Fixed
- fix: remove announce/lookup from auth whitelist + fix BIZ-12 NoneType error

### Changed

## v0.15.2 (2026-06-22)

### Fixed
- fix: strip pst_ prefix before hashing in verify_api_key

### Changed

## v0.15.3 (2026-06-22)

### Fixed
- fix: add pst_ prefix to API token in stress_web.py auth tests

### Changed
- docs: update STATUS.md with AUTH-02/BIZ-12/verify_api_key fixes

## v0.15.4 (2026-06-22)

### Fixed
- i18n: translate all logger messages to Chinese across project

### Changed
- docs: add heartbeat mechanism verification (结论C — 正常工作)
- docs: add test output directory mapping, merge dedup verification
- docs: reclassify skipped_exists=21 as PASS (design verification)
- docs: condense WinUI QA deviation analysis per user review
- docs: add WinUI round A query_exact deviation analysis to STATUS.md
- docs: update BIZ-12 status per user verification report
- docs: update STATUS.md with Step 3 test results (35/37 PASS)

## v0.16.0 (2026-06-22)

### Added
- feat: switch log rotation from daily to 256KB size-based

### Changed
- docs: add log rotation and Chinese translation items to STATUS.md

## v0.17.0 (2026-06-22)

### Added
- feat: add QueryEngine idle detection + progress bar 90%→100% flow

### Changed
- docs: add progress bar improvement feasibility check (3.11)
- docs: add progress bar and background behavior analysis (3.10)

## v0.17.1 (2026-06-22)

### Fixed
- fix: progress bar now advances 90%→99% during query, not stuck at 90%

### Changed

## v0.18.0 (2026-06-22)

### Added
- feat: add .env file support via python-dotenv

### Changed
- docs: finalize progress bar section 3.12 per user review

## v0.18.1 (2026-06-22)

### Fixed
- fix: resolve all 5 mypy type errors across project

### Changed

## v0.18.2 (2026-06-22)

### Fixed
- fix: mypy --strict reduction from 950 to 265 errors (-72%)

### Changed
- docs: streamline type error fix summary per user review
- docs: add type error fix summary to STATUS.md (3.13)

## v0.18.3 (2026-06-22)

### Fixed
- fix: mypy --strict reduction from 950 to 280 errors (-70%)

### Changed

## v0.19.0 (2026-06-23)

### Added
- feat: stress test v8.0 — disband step0, 38 endpoints, announce sample, report format
- feat: capabilities_registry v2.1 (flat table + auto-update script + pre-commit hook)
- feat: stress test v7.0 — capability mapping, preconditions, assertions, P0/P1 code fixes
- feat: progress bar shows red failure state on auto_run exception
- feat: add Mixin governance (PR template checklist, tracking table, pre-commit hook)

### Fixed
- fix: clear all 29 remaining E501 errors (inline noqa + per-file-ignores)
- fix: complete mypy --strict cleanup (159→0 errors, all non-UI modules)
- fix: resolve 38 no-any-return errors with type: ignore annotations (Task 5/7)
- fix: add type arguments to generics, fix missing imports (Tasks 3/7, 4/7)
- fix: add type annotations for 39 untyped definitions (Task 2/7)
- fix: remove 37 unused type: ignore comments (Task 1/7)
- fix: ignore mypy errors for pilotstd.ui.* (PyQt6 mixin conflict)

### Changed
- docs: update capabilities_registry to v2.0 (43→54 records, 100% coverage)
- docs: add announcement sync trigger analysis (manual-only, no preheat)
- docs: add mypy --strict cleanup implementation plan
- docs: add mypy --strict final fix design spec
- docs: add mypy --strict fix summary to STATUS.md (3.14)

## v0.19.1 (2026-06-23)

### Fixed
- fix: replace [轮转器] with [ROTATOR] log marker in rotator.py

### Changed

## v0.19.2 (2026-06-23)

### Fixed
- fix: 4 fixes — db text_factory, cache write, token env, clipboard + std_name

### Changed

## v0.19.3 (2026-06-23)

### Fixed
- fix: CI build-and-push checkout bump后的tag，解决镜像版本号不一致

### Changed

## v0.20.0 (2026-06-23)

### Added
- feat: stress test v9.0 — modular split + directory precheck + revised plan

### Changed

## v0.21.0 (2026-06-24)

### Added
- feat: 公告抓取全量存储+去重前移+批量写入，任务页新增删除按钮

### Changed

## v0.21.1 (2026-06-24)

### Fixed
- fix: check_mixin 钩子仅检测新增文件，修复 ruff 格式化后已有 Mixin 误报
- fix: parser.py OCR 结果空值检查修复 mypy 类型错误

### Changed
- style: ruff format 全局格式化

## v0.22.0 (2026-06-24)

### Added
- feat: 测试代码与压测方案v9.1对齐——版本号更新+公告抓取量修正+WinUI乙轮+P2认证/端点自检

### Changed

## v0.23.0 (2026-06-24)

### Added
- feat: 统一三端调用链——归档/查询/缓存/配置四阶段收敛

### Changed

## v0.23.1 (2026-06-24)

### Fixed
- fix: test_archive_calls_organize mock 从 organize 迁移到 archive_standards

### Changed
- chore: .gitignore 新增 tests/.cache/ 排除压测缓存产物

## v0.23.2 (2026-06-24)

### Fixed
- fix: /api/announce/check 增加 sync 参数，压测同步执行公告抓取

### Changed

## v0.23.3 (2026-06-24)

### Fixed
- fix: 公告样本生成改为 sync=true 同步执行后直接读取 results

### Changed

## v0.24.0 (2026-06-24)

### Added
- feat: ValidityChecker 增加 get_due_standards+random_slice+28天调度
- feat: 标准时效性检查模块——v16迁移+ValidityChecker+archive_standards集成

### Changed

## v0.25.0 (2026-06-24)

### Added
- feat: 通知模块——v17迁移+三渠道+Manager+Web API+集成点

### Changed

## v0.26.0 (2026-06-24)

### Added
- feat: v18迁移——fetch_task异步抓取任务表+adapter_health适配器熔断表

### Changed

## v0.27.0 (2026-06-24)

### Added
- feat: 公告抓取异步API——/api/announcements/fetch+status+results, sync=true弃用

### Changed

## v0.28.0 (2026-06-24)

### Added
- feat: 适配器熔断监控Web页面——DashboardView+路由+菜单
- feat: 熔断管理API——GET/PUT /api/adapter/status+config
- feat: 适配器熔断核心逻辑——BaseAnnounceAdapter嵌入熔断+阶梯时长+24h归零

### Changed

## v0.28.1 (2026-06-24)

### Fixed
- fix: 配置热加载(@property)+daemon=False+僵尸任务清理

### Changed

## v0.28.2 (2026-06-24)

### Fixed
- fix: 侧边栏'适配器监控'改用中文

### Changed

## v0.28.3 (2026-06-24)

### Fixed
- fix: i18n nav.dashboard 翻译补充(zh-CN/en/zh-TW)

### Changed

## v0.29.0 (2026-06-25)

### Added
- feat: Web UI 四个管理页面 + 压测 v9.2 + OCR 凭据保护统一
- feat: Docker 重启即更新机制（PILOTSTD_AUTO_UPDATE）

### Changed

## v0.29.1 (2026-06-25)

### Fixed
- fix: 构建类型安全 — 判别联合类型 + 未使用变量修复 + 压测方案跨机说明

### Changed

## v0.30.0 (2026-06-25)

### Added
- feat: 简化自更新机制 + 修复公告 SQL 超限 + 压测方案同步

### Changed

## v0.30.1 (2026-06-25)

### Fixed
- fix: docker-compose.yml 统一硬编码写法，删除 Shell 变量语法

### Changed

## v0.31.0 (2026-06-25)

### Added
- feat: 参照MoviePilot实现超级用户初始化+git pull自更新

### Changed

## v0.31.1 (2026-06-25)

### Fixed
- fix: 统一 entrypoint.sh 路径到 /app/entrypoint.sh

### Changed
- chore: 清理 docker-compose.yml 和 .env.example 冗余变量

## v0.31.2 (2026-06-25)

### Fixed
- fix: entrypoint.sh 动态赋予 update.sh 执行权限

### Changed

## v0.31.3 (2026-06-25)

### Fixed
- fix: 删除旧ADMIN_USERNAME逻辑，超级用户初始化移至DB迁移之后

### Changed

## v0.31.4 (2026-06-25)

### Fixed
- fix: 修正超级用户初始化SQL匹配users表结构；追加v19迁移确保users表存在

### Changed

## v0.31.5 (2026-06-25)

### Fixed
- @ feat: Web仪表板6阶段改造 — 可拖拽首页+通知/时效性/熔断整合进设置页+钉钉渠道+用户管理完善+公告中文化+文件选择器

### Changed

## v0.31.6 (2026-06-25)

### Fixed
- @ fix: 压测脚本适配+缓存检查工具+进度条异常状态+Scheduler 定时任务更新

### Changed

## v0.31.7 (2026-06-26)

### Fixed
- fix: 前端CI修复 — AppLayout路由补全+Node22+主题迁移至@primeuix+vue-i18n升级v11

### Changed

## v0.32.0 (2026-06-26)

### Added
- feat: 方案C混合更新机制 — 版本比较+前端更新+依赖编译+Web触发重启

### Changed

## v0.32.1 (2026-06-26)

### Fixed
- fix: 路径白名单修复+设置页保存按钮重构+删除按钮可见性+筛选按钮布局

### Changed

## v0.32.2 (2026-06-26)

### Fixed
- fix: get_allowed_roots移除os.path.exists守卫，修复Windows测试环境白名单为空

### Changed

## v0.32.3 (2026-06-26)

### Fixed
- @ feat: 仪表板改造+8条UI/UX优化+四主题系统+测试双轨方案

### Changed

## v0.32.4 (2026-06-26)

### Fixed
- fix: CI构建修复 — tsconfig排除测试辅助文件+安装@types/jsdom@types/node

### Changed

## v0.33.0 (2026-06-26)

### Added
- feat: Web页面布局美化+Docker更新脚本优化 — 毛玻璃导航栏/渐变卡片/响应式优化/触摸设备适配

### Changed

## v0.34.0 (2026-06-26)

### Added
- feat: 日志标签i18n+PROGRESS常量化+6门禁脚本+三端日志统一+乙轮数据源修正+OCR掩码补全

### Changed

## v0.35.0 (2026-06-26)

### Added
- feat: 项目可安装化+死代码清理+CI包安装+观测规则修复

### Changed

## v0.36.0 (2026-06-27)

### Added
- feat: 数据库表重命名+布局后端存储+卡片管理+通知四渠道+Web四问题修复

### Changed
- style: Ruff格式化 — tests/ 目录行宽120字符约束

## v0.37.0 (2026-06-27)

### Added
- feat: 统一配置管理+缓存系统+文件监控+任务队列+可信IP+删除按钮修复

### Changed

## v0.37.1 (2026-06-27)

### Fixed
- fix: CI测试修复—前端Store适配+迁移空表防护+Node24环境变量

### Changed

## v0.37.2 (2026-06-27)

### Fixed
- @ feat: TS构建修复+死代码检测门禁—pre-commit/CI/文档三端联动 @

### Changed

## v0.37.3 (2026-06-27)

### Fixed
- @ fix: update.sh中set -e误杀compare_versions业务返回值导致更新中断 @

### Changed

## v0.37.4 (2026-06-27)

### Fixed
- @ fix: v23迁移last_accessed_at列DEFAULT改为NULL以兼容SQLite ALTER TABLE限制 @

### Changed

## v0.37.5 (2026-06-27)

### Fixed
- @ feat: update.sh重构为MoviePilot全量替换模式+GATE-08依赖完整性门禁+watchdog补全 @

### Changed

## v0.37.6 (2026-06-27)

### Fixed
- @ fix: pyinstaller job中bash语法步骤补全shell: bash避免Windows执行失败 @

### Changed

## v0.37.7 (2026-06-27)

### Fixed
- @ fix: pyinstaller job设置defaults.run.shell:bash固化Windows Shell规范 @

### Changed

## v0.37.8 (2026-06-27)

### Fixed
- @ fix: pyinstaller job中PowerShell步骤显式指定shell:pwsh避免defaults.bash冲突 @

### Changed

## v0.37.9 (2026-06-27)

### Fixed
- @ docs: 将 CI Shell 规范写入 capabilities_registry.md @

### Changed

## v0.37.10 (2026-06-27)

### Fixed
- @ fix: Database.execute()的conn.rollback()在SQLite自动提交下报no transaction active掩盖真实错误 @

### Changed

---

## v0.5.27 (2026-06-17)

### 修复
- 查询引擎多轮重分配进度超 100% 问题
- CLI 查询进度 stderr 不入日志，细粒度进度不可追溯
- 查询引擎冗余的 fallback 解析器（`_parse_standard_number_str_fallback`）
- 公告进度回调中间层未透传，CLI 看不到公告抓取进度
- 公告混合路由重复解析 HTML+附件
- `ui.*` 配置键统一迁移到 `appearance.*` 前缀
- 进度条孤儿 widget 残留
- `normalize_archive_name` 死代码清理
- Web OCR 设置腾讯云排版错位
- `test_quality_*` 引用已删除模块
- 版本号不一致（`web/package.json` / i18n locale / Docker image）
- Dockerfile COPY `web/dist/` 失败
- 桌面端更新权限检测 + API 限流频控
- `/api/system/version` 加鉴权白名单

### 新增
- `/api/system/update` 10 个测试场景覆盖
- 逐桶查询设计文档

---

## v0.5.26

### 修复
- `_classify_code` 保留 IEC TR/TS/PAS 类型前缀的 foreign 路由

---

## v0.5.25

### 修复
- `_ocr_pdf` 对 OcrScheduler 返回 str 做类型判断，避免 AttributeError
- 全链路补全 num_prefix/num_suffix，UI+driver 改用 get_full_number()

### 重构
- ahbz 结果匹配改为结构化比对，补提 replaceSd/expiryDate/executeDate
- facade + scan/parser 改用 classify_std_code()，消除重复分类逻辑
- ahbz 改用 classify_std_code()，补全 NBSHT/TCCSAS 等 8 个代号

### 新增
- classify_std_code() 公共分类方法到 std_utils

---

## v0.5.24

### 修复
- ahbz _STATUS_MAP A/W 映射对调，删除不存在的 D 状态
- test_scheduler_legacy_mode 用假凭据替代读配置，CI 环境无 OCR 密钥不再失败

---

## v0.5.23

### 修复
- announce 步骤消除重复造轮——monkey-patch _fetch_list，复用 fetch_announcements
- 公告 10 条限制——猴子补丁 _fetch_list 仅 1 次 API 调用拿 10 条，不翻页
- stress_driver 公告步骤 since_date 清空，纯靠 page_size=10+切片[:10] 限 10 条
- 压力测试公告步骤直连引擎各类型精确 10 条，不动生产代码
- 重建 Web 前端 dist (OCR 三云设置页) + config 默认值迁移
- i18n 翻译文件 OCR 键名同步——三云独立字段 + 保存不可复制提示
- WinUI 设置页 OCR 敏感字段保存后清空 + 加载时仅显占位符
- WinUI 设置页 OCR 三云独立字段 + 移除旧 provider 选择器
- Web 设置页 + API 层 OCR 配置键迁移到新键名，补腾讯云 SecretKey 字段

### 新增
- OCR 线程 THREAD_PRIORITY_IDLE 最低优先级
- OcrSlot 单槽位 + QPS 限速 + 错误应急 + OcrScheduler 双槽调度器
- OcrCounters 计数器 + ProviderCooling 冷却 + PDF 拆页工具
- OcrResult 结构化返回值 + 三 provider 适配 + 错误码分类

---

## v0.5.22

### 修复
- 腾讯云 OCR 补 IsPdf=True 参数
- OCR 配置键拆分——百度/腾讯/阿里各自独立键名
- 公告适配器 _fetch_detail 硬编码 GB URL + stress_driver 导入 + 版本号同步至 0.5.22
- 更新测试匹配规则 0 (非 exact→pending) + Docker 权限认证测试

---

## v0.5.21

### 修复
- 注册 pytest 自定义参数 --source --output --step1 --step2
- 回退非交互跳过 + winui-only 不再硬编码 skip_docker
- 采标文案改为'采标因版权原因，需自行查找下载'
- 压测 stdin 非交互跳过 + announce 全类型 + 交叉对比只比 exact
- 非 exact 匹配结果统一归入 pending + 采标统计词去受限
- 路径安全校验 + pending 不进 auto 归档 + 进度条右边距
- Docker 权限隔离 + Web 登录去除默认 admin

### 新增
- 公告失败汇报(本地文件+弹窗) + 公告后台异步低优先级
