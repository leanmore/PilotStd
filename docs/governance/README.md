# PilotStd 治理文档中心

> **2027-01-02 CI 优化实测（P0/P1/P2）**：纯文档 PR #322 **4.22 分钟**（原 13.4）、纯文档 main push #2463 **4.58 分钟**（原 20.6）；`ci:full` 代码 PR #321 14.33 分钟（full 后端 13.2 与 GUI 覆盖率 7.5 并行、`coverage-gate` 0.2、GUI 分片 9.2/6.6/8.6）；P1 代码 main push #2464 **10.08 分钟**（`version` 正常成功、docker/exe skipped、fast 层 skipped）；Deep Gate 0.52 分钟；Release Record 下一次发布链路未实测。详见 `docs/audits/evidence/2027-01-02-ci-pipeline-audit.md` §6 与 `docs/governance/gates.md` v2.93。

> **2027-01-02 CI P1/P2 提速（B1/C1 + GUI 分片 + 静态去重）**：main push 只保留 lint-fast + 全量后端 + 合并覆盖率 + version/build（前端/GUI/E2E/安全在 push 不再重跑）；`test-gui-coverage` 只在 full 档并与后端并行，新增 `coverage-gate` 合并并保留 51/58/95/20 阈值；Windows GUI 分片改按 `scripts/ci_gui_shards.py` 历史耗时均衡（约 7.0 分钟/组，`-m "not e2e"` 去重）；Ruff/Mypy/G-038/Vulture 统一由 lint-fast 执行，deep-gate 只跑 `--guards`；回归 `tests/test_ci_pipeline_efficiency.py`；详见 `docs/governance/gates.md` v2.91/v2.92。

> **2027-01-02 CI 文档-only 快速通道（P0）与必需检查口径统一**：新增 `scripts/ci_change_scope.py` 与 `ci.yml` `scope`/`change-scope` job；纯文档变更（`docs/**`、仓库根 `*.md`）跳过前端/GUI/E2E/覆盖率/安全扫描，`test-backend` 只跑 fast 档，`deep-gate-check`/`repo-compliance` 照常；无法判定/`ci:full`/schedule/dispatch 回退全量；必需检查明确为 `change-scope`、`lint-fast (G-038)`、`test-frontend`、`deep-gate-check`、`test-backend`、`repo-compliance` 6 项（后两项补齐 v2.65 文档与 ruleset 不一致）；回归 `tests/test_ci_docs_only_lane.py`；详见 `docs/governance/gates.md` v2.90 与 `docs/audits/evidence/2027-01-02-ci-pipeline-audit.md`。

> **2027-01-02 v0.287.0 发布与数据维护通道预置**：v0.287.0 已发布（Release published `2027-01-02T07:37:45Z`；资产 `PilotStd-v0.287.0-win64.zip` 247,950,787 bytes，digest `sha256:071a1d5144080c10d0bb04a962cfc7403e7b95704e36552096f38c46d7d51c13`；tag `v0.287.0` → `af21871f`；main CI run `53264351290` success；Release Record run `53267208146` success → PR #318 auto-merge `42c7b720`）。数据维护通道预置：DEP-02 专用 admin API（#314）、DEP-04 备份表清理 op `announcement_backup_table_cleanup`（#315）、DEP-05 库根标准导入 op `root_standard_import`（#316）、P2-06 生产 runbook（#313）；**生产未部署/未执行数据动作**；DEP-01..DEP-06 仍待窗口/决策。详见 `docs/audits/evidence/2027-01-02-release-v0.287.0.md` 与 `D:\PilotStd-archive\release-v0.287.0-data-channels-20270102.md`。

> **2027-01-02 DEP-05 库根标准导入 op（v0.287.0 准备）**：新增 `root_standard_import`（受控库根标准 PDF 导入，dry-run/plan/意图日志/备份/审计/恢复；不手插 `file_index`、不手搬、不删旧 standards 行）；`root_standard_import_apply.py` 的 3 处 `shutil.move` 登记 retire AST 白名单；路由计数不变（55/182）。**生产未执行**（DEP-05 待窗口先只读复核/口径）。

> **2027-01-02 DEP-02 专用 admin API（v0.287.0 准备）**：`fetch_failures.created_at` 历史修复新增专用 admin 端点（dry-run/apply/rollback dry-run/rollback apply；显式 `v73_offset` + plan_token + 整库备份 + manifest 精确回滚 + 域审计/任务历史）；核心与 CLI 同源（`pilotstd/monitor/fetch_failure_timestamps*.py` + 薄 CLI 壳）；不注册通用 op（显式偏移与 manifest 回滚不适合通用契约）；新增测试 10 例 + 既有脚本 8 例；**未执行生产修复**（DEP-02 待窗口）。

> **2027-01-02 v0.286.0 发布与 Release Record 第二次端到端**：v0.286.0 已发布（Release published `2027-01-01T20:59:45Z`；资产 `PilotStd-v0.286.0-win64.zip` 247,882,720 bytes，digest `sha256:8f857ca0…`；tag `v0.286.0` → `eaa5fe2d`；main CI run `53195632795` success）；Release Record run `53198861945` success，App 创建 PR #310 并 auto-merge（merge `12ad72f0`，仅新增 50 行记录文件）。新增 `docs/plans/2027-01-02-governance-review-10.md`；更新台账（DEP-01 目标版本 → v0.286.0；剩余 GOV-07/DEP-01/DEP-02）。**生产部署与历史时钟修复未执行**。本登记按 G-031 联动提交。

> **2027-01-02 GOV-09 关闭（Win 通知构建语言/日期/历史正文）**：通知构建器 C1–C6 日期改用 `datetime_format`（失败/任意串原文回退；聚合去掉 `[:16]` 截断）；`NotificationManager.set_build_language` 显式构建语言覆盖 `_build_message` 与聚合器摘要（Win worker/定时器线程不再依赖 ContextVar 继承）；Win `_apply_language`/`_wire_tray_event_sink` 同步 UI 语言；`notification_log.title/body` 明确为创建时快照、不重绘（不做结构化改造）。新增 `docs/plans/2027-01-02-governance-review-09.md`；同步 `notification-system.md`、`core.md`、`ui.md`、日期设计文档；**GOV-03a 审计拆项全部收口**；剩余 GOV-07/DEP-01/DEP-02。本登记按 G-031 联动提交。

> **2027-01-02 GOV-12 关闭（fetch_failures 显式 UTC 写入 + 可回滚修复方案）**：新增 `pilotstd/core/time_utils.iso_now_utc()`，三个写入点显式写 `created_at` `+00:00`（不再依赖 SQLite `CURRENT_TIMESTAMP` UTC naive）；新增 `scripts/repair_fetch_failure_timestamps.py`（dry-run/`--v73-offset`/`--apply` 备份+manifest/`--rollback` 精确恢复，副本库 apply+rollback 实测）与 `docs/ops/repair-fetch-failure-timestamps.md`；新增 `docs/plans/2027-01-02-governance-review-08.md`；生产历史修复未执行，登记 DEP-02 待窗口。本登记按 G-031 联动提交。

> **2027-01-02 GOV-11 关闭（Win QDateEdit 显示/日历 locale）**：新增 `pilotstd/ui/date_inputs.py`，输入显示格式从 `datetime.date` 语言模板推导（zh `yyyy/MM/dd`、en `MM/dd/yyyy`）、显式 QLocale（含日历弹窗），接入公告检查与设置起始日期；读写仍固定 ISO `yyyy-MM-dd`。新增 `docs/plans/2027-01-02-governance-review-07.md`；同步 `ui.md` 与日期设计文档；剩余 GOV-09/GOV-12。本登记按 G-031 联动提交。

> **2027-01-02 GOV-10 关闭（Win 业务日期/导出 raw）**：新增 `pilotstd/ui/date_cells.py`，业务日期（工作台/查询结果/公告列表）仅对可解析 ISO 按当前语言显示、失败原文回退；`UserRole` 存 raw，导出 CSV/TXT、项目保存与 `_retranslate_ui` 重绘都读 raw，查询汇总 CSV 保持 raw。新增 `docs/plans/2027-01-02-governance-review-06.md`，`docs/architecture/modules/ui.md` 与 `docs/plans/2027-01-01-win-datetime-display.md` 同步；剩余 GOV-09/11/12。本登记按 G-031 联动提交。

> **2027-01-02 GOV-14 fast 分层复核 / GOV-13 关闭**：`scripts/ci_test_tiers.py` 新增 `release-archive-ops` 分组与 4 个锚点（22→26；fast 309→313），把 GOV-06 回填（API/控制单测/CLI）与 REL-01 发布记录测试纳入 PR fast（本地实测累计 38.6s）；GOV-13 已由 PR #303 关闭（`pending_list_panel` 改用 `BaseTable(0, 4)`、守护期望同步为 760×520）。新增 `docs/plans/2027-01-02-governance-review-05.md`。本登记按 G-031 联动提交。

> **2027-01-02 第四轮运行观察 / v0.285.0 发布与 REL-01 关闭**：新增 `docs/plans/2027-01-02-governance-review-04.md`；真实 v0.285.0 发布（main CI `53166356404`、tag `v0.285.0`、资产 247,873,519 bytes/digest `sha256:a9880aa7…`）后 Release Record run `53169628774` 成功，GitHub App 创建 PR #301、auto-merge 于必需检查通过后合并（`856407c1`），记录 `docs/audits/evidence/2027-01-02-release-v0.285.0.md` 已入库——REL-01 关闭。记录 `test-backend` 两轮因 CI 全局 `STANDARD_ROOT` 未隔离在 main full 失败的修正（测试隔离，不改 CLI/Web env 优先语义），新增 GOV-14（fast/full 分层评估）与 DEP-01（生产部署待窗口）；不新增/修改门禁语义。本登记按 G-031 联动提交。

> **2027-01-01 第三轮运行观察 / GOV-05 平台边界**：新增 `docs/plans/2027-01-01-governance-review-03.md`（PR #293–#296 与 Release Record 首次自动触发）；把“改 workflow 先看 `docs/ci-lessons.md`（docs_sync_check）、新脚本先看 G-012/G-050/G-064”前移到 `task-lifecycle.md` 环境前置；GOV-05 决策为平台边界（Win 不复制服务端调度/健康/维护面，本地对应任务中心/本地 TaskScheduler/备份/清理），入口地图与开放项台账同步；GOV-03 关闭显示层并拆出 GOV-09..13；REL-01 保持开放（真实 Release 端到端待验）。本登记按 G-031 联动提交。

> **2027-01-01 Release Record 自动记录 workflow**：新增 `.github/workflows/release-record.yml` 与 `scripts/release_record.py`、`scripts/release_record_render.py`、`tests/test_release_record.py`；正式 Release 后由 GitHub App 令牌创建记录 PR 并启用 auto-merge，预发布/草稿/旧 tag/已有记录跳过，手工触发默认 dry-run。监听 `CI/CD` 完成而非 `release` 事件（`GITHUB_TOKEN` 发 Release 不触发 `release`）。不新增/修改门禁语义；`docs/governance/gates.md` v2.86 同步；真实 Release 端到端待 REL-01；本登记按 G-031 联动提交。

> **2027-01-01 GOV-04 缓存归属拆分（G-055/G-064 基线联动）**：`scripts/design_token_baseline.json` 删除已删旧缓存组件的 2 条 C 类过期条目（C 567→565），`scripts/intent_comment_baseline.json` 删除其 1 条过期条目；G-055/G-064 门禁脚本与规则未改，基线只减不增、两门禁仍通过。按 G-031 联动登记。

> **2027-01-01 第二轮运行观察**：新增 `docs/plans/2027-01-01-governance-review-02.md`（PR #292 设置 Schema 通用化试点）。根据观察把“删除已跟踪文件后先 `git add -A` 再跑 G-064/完整门禁”写入 `task-lifecycle.md` 环境前置细则：否则 `git ls-files` 仍列出已删文件，扫描会 `ENOENT` 假失败；同时记录 G-064 对新 guard 缺 why 注释的真实拦截。不改变门禁语义；本登记按 G-031 联动提交。

> **2027-01-01 治理运行循环**：`task-lifecycle.md` 增补“跑→看→记→改”：每批次/版本用 `docs/templates/governance-review.md` 记录实际运行观察、证据、根因和修正决定；无数据不得写“有效”。新增首轮真实记录 `docs/plans/2027-01-01-governance-review-01.md`（覆盖 PR #284–#290），并把“干净工作树需挂 web/node_modules junction”写入环境前置细则。不改变门禁语义；本登记按 G-031 联动提交。

> **2027-01-01 生命周期动态性补全**：`docs/governance/task-lifecycle.md` 增补“动态性”一节：把规则**来源 / 作用阶段 / 承载形式**分离，明确规则可前移、降级、合并或删除，框架本身也需复核与失效；事前框架是过去反馈的当前快照，不是永久真理。不新增/修改门禁语义；本登记按 G-031 联动提交。

> **2027-01-01 生命周期阶段模型重写**：`docs/governance/task-lifecycle.md` 从“时序说明”扩展为完整分类模型：事前/事中/事后/反馈判定标准、总—分—总层级、覆盖范围/入口/IA/i18n/架构/数据/API 安全/性能/测试/文档/发布/CI 管理的完整阶段×领域矩阵、常见边界拆分与任务 SOP。`AGENTS.md` 路由不变（仍指向该细则）；不新增或修改门禁语义；本登记按 G-031 联动提交。

> **2027-01-01 治理承载物重构（文档）**：新增 `docs/governance/task-lifecycle.md`（事前/事中/事后/反馈 + 总—分—总）、`docs/templates/feature-intake.md`、`docs/reference/ui-surface-map.md`；`AGENTS.md` 收敛为总则/路由/收口，`docs/index.md` 与 G-037 触发表同步，i18n 规则覆盖 Web/Win/通知。**不新增或修改任何门禁脚本与门禁语义**；本登记按 G-031 联动提交，试点结论见 `docs/plans/2027-01-01-governance-pilot-three-surfaces.md`。

> **2026-12-21 法规合规 P1 集成**：`scripts/retire_ast_whitelist.json` 新增 `pilotstd/legal/repository.py::replace_versions` / `replace_clauses` 两项（法规域按 document_id 整体重建，非文件保留期删除），`docs/governance/gates.md` 同步；规则脚本逻辑未改。

> **2026-12-21 法规合规 P1-A**：`scripts/check_arch_layers.py::CORE_PACKAGES` 增 `legal`（新法规采集纯逻辑包），完整 `CORE_FORBIDDEN` 清单不变、无基线豁免；`docs/governance/gates.md` G-057 行同步。其余门禁未改。

> **2026-12-20 WG批3收口（v0.280.0）**：PR #268合并main421e8187，push CI 15/15 success；Release v0.280.0公开；新exe隔离副本冒烟PASS：WG-11公告管理第三tab统计/对账、WG-10独立只读下载队列、WG-09本机只读仪表盘。WG-09..11全部完成销项；此前批1/2、OBS-08、schedule复验均已完成。

> **2026-12-20 WG批3代码完成（v0.280.0待收口）**：WG-11公告统计/对账第三tab（明确无声明未检查组）、WG-10下载队列独立只读页（全量摘要/坏负载保留）、WG-09固定只读本机仪表盘（共享标准四桶/WG11概览/WG10摘要/WG06收藏活动，异常不显示假0）；N0三点已获批，单PR/单版本待CI/新exe冒烟。

> **2026-12-20 schedule复验已销项**：修复workflow_dispatch下repo-compliance范围假红（PR #266），修复后手动dispatch main run50613883629 attempt1 completed/success（12 success/3 skipped/0 failure，full测试层）。不再等待自然cron；dispatch非发布，v0.279.0 Release不变。

> **2026-12-20 workflow_dispatch复验CI修正**：repo-compliance范围型合规仅push/PR运行，schedule/workflow_dispatch不跑；手动dispatch full复验走与schedule相同full测试层。

> **2026-12-20 WG批2 v0.279.0 真机验收完成**：代码发布SHA8564f649 push CI 15/15 success、v0.279.0 Release公开；新exe隔离副本逐页验收公告管理/查询历史/通知日志/标准状态四卡/备份创建预检恢复退出重启，证据见docs/audits/evidence/2026-12-20-wg-batch2-exe。WG-03重验：明细表选中标准后收藏→★显示→重启仍在DB；前次未持久为验收点偏按钮边界。main docs合并1a0c7d15 push attempt1 GUI shard flake，rerun attempt2 success（不据单次绿回溯改代码）。

> **2026-12-20 WG批2代码完成（v0.279.0待收口）**：WG-06真本机查询历史（schema v94/手动成功有结果才记/200批/UI）、WG-05仅本地托盘单owner兜底+desktop成败日志+通知日志UI、WG-07 file_index四卡统计UI、WG-08受管backups手动/退出+旧根只读不可恢复+预检令牌恢复停worker关库重启不prune；详见模块/审计/测试基线。批2 PR/CI/main/新exe验收尚待完成，不写已发布。

> **2026-12-20 WG 批2进行中（v94）**：用户四项决策已定；WG-06真查询历史已落本地表（仅用户主动查询/无user_id/最多200批/migration+回滚测试），WG-05/07/08待实施；WG-01..04已合并main ad12c4e7、OBS-08 PR261同步待合并，发布以Release页为准。

> **2026-12-20 WG-01..04 已实施（v0.277.0）**：本机公告列表/详情/解析重解析/标准号主键本地收藏(schema v93)/失败明细与人工标记已解决；旧“不做Win失败明细”边界已改判；测试与真机/CI证据见审计页与测试基线。OBS-08并行分支核实强制改密；WG-05..11仍待批2/3。

> **2026-12-20（WG-01..11 立项，基线 main73057766/v0.276.0）**：清单已从候选转**已立项**，尚未写码；P0批1 WG-01公告列表→WG-02详情/解析状态重解析→WG-03本地收藏（**GUI-04并入，不作能力边界**）→WG-04抓取/解析失败明细（旧“以Web公告页/DB为准”边界待实施时改）；P1批2 WG-05..08、P2批3 WG-09..11均已立项；WG-11随后并进WG-01。**OBS-08强制改密已立项**；**schedule复验=待销项**（full绿后关闭）。逐条先只读方案审→失败测试→最小改→真机验。详见 ISSUE_LEDGER 与 `docs/audits/2026-12-20-wg-batch1-proposal.md`。

> **2026-12-20（v0.276.0 main full CI 纠正）**：PR fast 漏收集两条新 PyQt6 单测，main full test-backend collection `ModuleNotFoundError: PyQt6`。两条移 `tests/gui/` 由 test-gui-unit 真跑，新增 **G-065** AST 守卫（lint-fast 全事件 + pre-commit）；补 OBS-01 隔离容器固定1252可跑几何回归；详见 gates.md / ci-lessons.md / testing-baseline.md。

> **2026-12-19（Win 端总收尾）**：TEST-01 真因 `_ready` 把占位“查询中...”判非空→改终态 waitUntil，连跑10/10。OBS-01..07 全真缺陷已修（工具栏紧凑+重译重排；状态栏统一终态/error不覆盖；规范化Yes只查询；OS advisory迁移锁；明文备份残留如实报告；retry_drain None不消费；前后端口令同规则三语）；OBS-08 强制改密无前端流程仅登记。WIN-ANN 已实现独立 A/B、整批四组合选源、缓存隔离、后台1h/单飞/停、起始日期空默认/改早回填、三语来源+更新时间；详见 ISSUE_LEDGER 与各模块文档。

> **2026-12-19（注释治理阶段 B + G-064）**：4,273 候选全量 triage **A=428/B=1,236/C=2,609**；428 A 已按 A1a #252、B1 #253、B2 #254、B3 #255、B4 #256 分批只补 why，独立抽检打回项全部重写复核。新增 **G-064 分支意图注释门禁（阻断级）**：全仓 Python+Web AST 扫描，why/`无需注释:理由`/file+代码指纹基线（C+不写B，3,339唯一key，带理由、只减不增）；实跑 4,288候选（原盘点4,273+门禁自身15）**0违规**。G-012 3%仅底线，不调高、不作质量考核。四发现只登台账不修：**OBS-04** 迁移锁无心跳可误删长迁移锁；**OBS-05** 明文备份删除失败仍报 removed+migrated=True；**OBS-06** retry_drain:174 与 docstring 矛盾；**OBS-07** 前端改密<4 vs 后端≥8+字母数字。详见 `docs/audits/2026-12-19-comment-governance-stageb.md`、`ISSUE_LEDGER.md`、`gates.md` G-064。
> **2026-12-19（v0.275.15 阶段 C 收口）**：v0.275.13 阶段 C 初次 24/25，唯一 ❌ 为 B1d/SET-01
> 主窗口 restore clamp。最小修 PR #249→v0.275.14（frameGeometry/边距+show后QTimer+min）真机
> 仍因 Win32 DWM 隐藏边右/下多1–2物理px；PR #250→**v0.275.15** 加2逻辑px安全余量。最终真机注入
> `{x:3000,y:-500,w:1300,h:900}` 重启 CUA外框 `{x292,y2,w1627,h1017}`（right1919≤1920、
> bottom1019≤1020），B1d ✅；B1a/b/c SettingsDialog 三语8页仍通过、English启动冒烟通过；
> 其余24项按授权不重测。**阶段 C 最终 25/25 ✅、本批关闭**。Release v0.275.15（id489008337，
> asset 217,263,446字节 digest `sha256:b4e69b6c…37b3`，selfcheck 15/15）。另登记 OBS-01/02/03
> （仅台账，不修）：English 1252宽工具栏溢出 `>>`、导入/重试状态栏“下载中...”停留、NORM-01
> 点是后查询与规范化并发完成。收口页 `docs/audits/2026-12-19-win-stagec-b1d-close.md`，证据
> `docs/audits/evidence/2026-12-19-win-stagec-027515/`，台账 `ISSUE_LEDGER.md` §v0.275.13+，
> 待处理汇总 `docs/audits/2026-12-19-win-pending-issues.md` §0。

> **2026-12-18（编码门禁）**：repo-compliance 新增文本编码门禁（[gates.md](gates.md) v2.84）：
> 跟踪文件 UTF-8 BOM、PR 标题/正文与 commit message 连续问号或 U+FFFD 均阻断；中文 PR/commit
> 文本统一走 UTF-8 文件通道（`--body-file` / Python / `git commit -F`），详见 `docs/ci-lessons.md`。
> 合并提交 #233/#234/#236/#238 的主题编码丢失已留档（内容与文件不受影响）。

> **2026-12-13（0.274.16）**：P2-27：`hash_trust` 默认全量分页，输出
> checked/mismatches/sampled；修复“抽样冒充全量”的半套结论。
>
> **2026-12-12（P1）**：盘点 v2 两列矩阵 36 组合/72 格（68 有、4 无、0 不适用）；
> P2-03 保持“部分完成”、P2-07 保持“部分修（正文数字校验未完成）”；repair runbook 改两步。
>
> **2026-12-12（0.274.14）**：P2-22 热修：replace 同步 file_index/standards；
> 新增 `root_consistency_repair` 一次性修 3+5 行，生产待部署后执行。
>
> **2026-12-11（0.274.13）**：一致性收口：P2-18 图号排除、P2-19 replace、P2-20 T 目录改名
> （`root_consistency` op/schema 91）、P2-21 哈希判重口径；归位 apply 已收口 463/903。
>
> **2026-12-11（0.274.11）**：新增归位回滚 `root_relocation_rollback`（单条/整批/dry-run，
> 文件+两本账+审计，幂等 `already_rolled_back`）；P2-17 的 apply/回滚验证待部署 0.274.11。
>
> **2026-12-11（0.274.10）**：新增 P2-20 `T 未知行业(T)` 目录改名/拆分、P2-21 库根 32 个
> 同号不同名兄弟文件按内容哈希判重；均不在本批执行。P2-17 口径修正为 463/13/887/conflict 3；
> P2-19 三条冲突“正本替换”等单独批准。
>
> **2026-12-11（0.274.10）**：P2-17 口径修正为 463/13/887/conflict 3（40 条工程图号
> `parse_misclass` 留原地）；新增 P2-18 登记图号误判、P2-19 登记 3 条同名冲突“正本替换”
> （不属归位 apply，等单独批准）。0.274.9 已发布但未部署，以 0.274.10 为部署版本。
>
> **2026-12-10（账本可信度 0.274.9）**：ISSUE_LEDGER P2-17（G 项）更新为“已实现，
> 生产 apply 等窗口”；Q5 引用可信 8 个不可信点由 PR2~PR4 收口，D 批 `root_relocation`
> 五类公式与意图事务写入 08。详见 [technical-debt](../technical-debt.md) 与
> [08 边界](../onboarding/08-known-boundaries.md)。
>
> **2026-12-07（#11，未发版）**：G-060 生成的能力矩阵文档同步第 2 个下载出口——`openstd_download`（GB）
> 之外新增 `cqis_download`（重庆 DB50 地方标准全文 PDF），`DOWNLOAD_OUTLET` 文案由「仅 GB」更正为两出口。
> 详见 [gates.md](gates.md) v2.79。
>
> **2026-12-07 v0.272.0**：G-059 增 `book_version` + `measurement_a/b` 校验（旧 `measurement_round1/2` 视为未迁移），
> G-060 生成文档同步版本号/a-b 口径；测量块校验拆出 `scripts/site_capability_measurement_check.py` 守 G-010。
> 详见 [gates.md](gates.md) v2.78。
>
> **2026-12-07 未结事项批（未发版）**：测量 artifact 原生 `started_at`/`finished_at` + 转换优先原生；
> 新增全链路 runner `scripts/ops/run_capability_measurement_round.py`（默认只 dry-run，`--apply` 必须
> `--confirm`）；`/api/health` 增只读能力书陈旧字段（30 天）；DB 与能力书备份统一保留最近 5 份。
> 详见 [gates.md](gates.md) v2.79 与 `docs/ops/capability-measurements.md`。
>
> **2026-12-09 半套机制盘点（未发版）**：[ISSUE_LEDGER.md](ISSUE_LEDGER.md) 新增 §十 `HM-01~HM-06`
> （未入 B1 的 6 条 P1：归档逐条中断态、通知投递态/原因码、收藏异常终态、调度重叠记录、Win 任务原因码）；
> 30 格总表与批次计划见 [`docs/ops/2026-12-09-half-mechanism-inventory.md`](../ops/2026-12-09-half-mechanism-inventory.md)。
>
> **2026-12-09 半套机制 B2（未发版，schema 87）**：ISSUE_LEDGER `HM-01~HM-03` 已修
> （归档逐条重启终态、核心归档审计、通知投递态/原因码）；B2 证据见 ops 摘要 §七。
>
> **2026-12-09 半套机制 B3（未发版，schema 88）**：ISSUE_LEDGER `HM-04~HM-06` 已修
> （收藏异常终态/取消审计、调度重叠/错过历史、Win 任务原因码/清理审计）；B3 证据见 ops 摘要 §八。

## 文档索引

| 文档 | 用途 | 状态 |
|------|------|------|
EAD
| [gates.md](gates.md) | 门禁清单（G-005~G-062）与版本历史；执行入口见 `scripts/check_all.sh`。**v2.16（2026-10-24）**：Q9 裁决换算——"声明 vs 实现"并入 G-045 的 B1 维度并留痕。**v2.17（2026-11-03）**：补「运维脚本（非门禁）」说明——`scripts/encrypt_config_secrets.py` 不参与任何门禁模式。**v2.18（2026-11-03）**：docs 同步检查修非 ASCII 路径转义（`core.quotepath=false`）。**v2.19（2026-11-05）**：新增审计工具 `scripts/audit_api_matrix.py`（非门禁）；**v2.20（2026-11-05）**：登记 G-051 API 权限矩阵门禁（`--check` 接入 CI）；**v2.21（2026-11-05）**：修复 G-051 CI 步骤误删 Upload coverage data 的 YAML 结构；**v2.22（2026-11-05）**：备份下载端点（FileResponse）加入 response_model 豁免清单；**v2.23（2026-11-05）**：登记 G-052 文档漂移门禁（路由/配置/表名与 docs 对齐）；**v2.24（2026-11-08）**：W1-U1 检查器/信号修正（property 白名单代理 / signal callback 形式 / error_occurred 接状态栏 / 删 query_result_ready 死信号）；**v2.25（2026-11-08）**：bandit 切 HIGH 阻断（`--severity-level high`，8 条 HIGH 清理至 0，MEDIUM 仍软）；**v2.26（2026-11-08）**：security-scan 升 Pillow 13/urllib3 2.8，pip-audit 对 ecdsa/python-jose 加带理由 ignore，OCR 冒烟通过；**v2.27（2026-11-08）**：G-013/030/031/033 变更范围不可知时 exit 2；**v2.28（2026-11-08）**：G-013 支持 --range 并接入 CI（repo-compliance）；**v2.29（2026-11-09）**：`except: continue` 不纳入第 4 类（裁定见 gates.md G-050 段）；**v2.30（2026-11-09）**：scripts 门禁读文件失败/可选依赖失败改为 `[WARN]` 留痕（返回值语义不变）；**v2.31（2026-11-09）**：git 失败 → exit 2、8 处 continue 跳过加 `[WARN]`、G-013 区分「文件不存在」与「git 不可用」；**v2.32（2026-11-09）**：G-050 纳入 scripts/ 扫描（基线 46/57/90，排除 scripts/archive/）；**v2.33（2026-11-09）**：docs-sync 规则 target 审计（8 条中 5 条指向死文档：4 条改指活文档 + 1 条删除，余 7 条）；**v2.34（2026-11-09）**：`check_all.sh --ci` 本地复刻 CI 文档联动口径（默认不启用）；**v2.35（2026-11-09）**：归档/索引 11 处 debug 升 warning，G-050 基线 debug 90 → 79；**v2.36（2026-11-09）**：公告/通知/watcher 6 处升 warning，基线重算 return 57→54 / debug 79→73；**v2.37（2026-11-09）**：查询/UI 5 处收口，G-050 终值 46/50/72（193→168），U-3/U-4 闭环；**v2.38（2026-11-10）**：新增 G-053 backend 测试 GUI import 守卫（U37）；**v2.41（2026-11-12）**：frontend-e2e Playwright 去 `--with-deps`，避开 apt DNS 卡死；**v2.42（2026-11-13）**：P2-10 批 1，G-050 基线 168 → 165（3 条升 warning + 47 条 allowlist，见 `../debt/p2-10-silent-errors-triage.md`）；**v2.43（2026-11-13）**：P2-07，G-052 增加数字声明校验（6 处写死数字与代码抽取一致，声明缺失也阻断）；2026-11-14 第二阶段：COUNT_CLAIMS reason 必填 + 近 3 个月计数声明全覆盖审计（6 类，豁免需理由，浅克隆 strict 直接红）；同日按命中位置全量复跑 221 篇：0 未登记（证据见 docs/records/2026-11-14-g052-count-claims-full-audit.md）；**G-052 一期封版（2026-11-14）**：6 类冻结，不主动找第 7 类，1 条边界立项 A-43、6 条明确不做；**v2.44（2026-11-13）**：monitor 启动补扫（默认开 + watermark，e2e 6 例，本地 825 文件 62 批/0 UNIQUE/0 locked）+ C24 导出接口修复 + P2-11 实测 7 条畸形键；**v2.45（2026-11-13）**：P2-10 批 2（scripts 22 条，G-050 基线 165→164）；**v2.46（2026-11-14）**：P2-10 批 4（ui 28 条，2 条升 warning + 26 allowlist，基线 164→162）；**v2.47（2026-11-14）**：新增 G-054 GUI 单文件覆盖率棘轮（TaskView 链 3 个运行时文件，0.5pp 缓冲，CI test-frontend）；**v2.48（2026-11-14）**：G-054 加固（同 PR 收紧基线、type_only 出现可执行行即 FAIL、改名同 PR 改路径、超时改单用例 30s、CI 调用改 pnpm run test --coverage）；**v2.49（2026-11-14）**：check_all --local 增加严格模式提醒（改 .github/workflows//pilotstd/ui//scripts/ 时提示跑 --ci）；**v2.50（2026-11-14）**：G-052 扩围第一步——COUNT_CLAIMS 增加 reason 必填校验（6 条已补理由）；**v2.51（2026-11-14）**：G-052 第二阶段——近 3 个月计数声明全覆盖审计（未登记未豁免即红）；**v2.52（2026-11-14）**：A-37 收口（`run_local_e2e.sh` 显式开网络 e2e；CI 不跑已在文档标为已知缺口）+ 多用户主线分阶段计划 + diff coverage 两步走 + A-33 删除后移除 `ci.yml` 的过期 grep 豁免；**v2.53（2026-11-15）**：P2-11 修复脚本新增 `--source validity` + validity 键登记根因修复；**v2.54（2026-11-15）**：P2-11 生产 apply（819→814、畸形 7→2）+ 33 份 TSG 归档+ 合订本/TSG 前缀解析根因修复（P1 生产端到端验证）+ manual 终态（47008 删除、19001 保留）+ monitor 递归/watermark 查证；**v2.55（2026-11-19）**：G-012 `[LANG]` 改为按词判定（工具指令/反引号/文件名/代码标识符豁免，1511 → 504 → 0）；**v2.59（2026-11-21）**：迁移脚本增加 `--check-existing` 只读前提查证（登记于 gates.md）。**v2.58（2026-11-21）**：登记迁移脚本 `scripts/migrate_superseded_by_direction.py`（非门禁，默认演练）；**v2.57（2026-11-20）**：登记数据补抓脚本 scripts/backfill_announce_archive.py（非门禁）；**v2.56（2026-11-19）**：G-029 识别「仅注释变更」（AST 归一化比对），注释/docstring 改动不再误判缺测试；**v2.60（2026-11-21）**：登记设计令牌审计工具 `scripts/audit_design_tokens.py`（非门禁）与 `docs/design-token-audit.md`（A 979 / B 115 / C 628 / D 0）；G-055 待建；**v2.61（2026-11-21）**：新增 G-055 设计令牌门禁（棘轮：A=0，B/C 按基线放行；同日 A-51 消除 3 条后基线收敛为 B=113 / C=627，`[STALE]` 0 条），接入 `check_all.sh --fast` 与 CI `test-frontend`，受控测试 9 例 + 三次真实反证 | 活跃 **2026-11-25 CI 范围修复**：PR 事件的合规/文档/G-013 比较范围改用 `base.sha..head.sha`（`github.event.before` 是上一次 head，force-push/rebase 后 diff 为 0 会触发假绿防护误判）；gates.md 同批记变更。 |。**v2.62（2026-11-25）**：方向 B 真实自检暴露并修复探针缺陷——`scripts/ops/probe_health.py` 新增 `_run_git()` 双通道（受限/沙箱环境禁止子进程管道 → 退化为文件重定向），`probe_all` 不再在 `version.deployed_commit` 崩溃；补 5 例回归，gates.md 记 v1.70 | 活跃 |版本号流程修复**：CI 不再直推 main（ruleset 要求 PR），改 PR 内 bump（scripts/bump_version.py）+ 门禁校验（scripts/check_version_bump.py，接入 repo-compliance）+ 安全打 tag（防孤儿 tag）；VERSION 0.206.0→0.207.0，gates.md 同批记变更说明。 **2026-11-25 版本号流程补记**：探针/发版测试不得写死版本号（改为动态读 VERSION）。 **2026-11-25 适配器 A2**：新增 `scripts/smoke_adapters.py`（4 站冒烟，默认离线 / `--live` 联网）；离线一致性 `tests/test_adapter_site_conformance.py`（15 例）；福建站仍 BLOCKED（全端口超时）。 |发布 tag 步骤补记**：tag 步骤先 fetch origin/main 再判祖先。 **2026-11-26**：版本号 bump 校验改仅 PR 事件强制（push 交 version job 校验）。 |**2026-11-26 A-52 方案 a 补记**：清理 **32 处死 fallback**（`var(--已定义令牌, 字面量)` → `var(--令牌)`，令牌在四主题均有定义 → 视觉零变化）；同步 `scripts/design_token_baseline.json` 收紧基线（G-055 过期提示 62 → **0**）。 |**2026-11-26 tag 身份补记**：tag 步骤显式配置 committer 身份。 **2026-11-26 v0.207.0 验收脚本**：新增 `scripts/ops/probe_v0207.py`（11 项自动验收）+ 3 例单测。 |**：
ersion.py 与门禁同口径跳过 infra scope。 **2026-11-26 NEW-47**：`test-backend` 自动重试失败用例一次 + 失败用例写入 step summary（可诊断）。 **2026-11-26 批次 14 验收**：探针挂载保护判据幂等化；v0.207.1 实测 11/11 + 45/0 + 10/0。 **2026-11-26 D-1**：overlay/阴影令牌化（61+11 处），G-055 基线收紧、过期提示 14→0，截图像素差异 0。 **2026-11-26 阶段二**：`probe_v0207` A-40 口径排除 test 事件；标准状态统计拆「即将实施」桶；仪表盘卡片文案改「抓取待处理」。 **2026-11-27 P0 聚合搜索**：`AggregationService` + `GET /api/query/aggregate`（2026-11-29 投产起默认开启）；`scripts/query_aggregate_matrix.py`（3 站矩阵 9/9）。 **2026-11-28 P1**：`scripts/ops/smoke_aggregate_online.py`（授权窗口线上冒烟，自动恢复开关）。 **2026-11-29 抗造防线**：scripts/ops/defense_probe.py（站点巡检，默认离线）+ 每日 cron 告警。 **2026-11-29 P2 清理**：NEW-47 失败重跑按 nodeid 原样传递（scripts/ci_failed_nodes.py）+ 台账 132 项盘点报告。 **2026-11-29 计数自愈**：`check_docs_drift.py --fix`。 **v2.63（2026-11-29）**：版本号**前跳**语义修复（CI `version` job 真实红）——并行集成使 main 的 VERSION 从 `v0.215.0` 前跳到 `0.224.0`，旧校验只认「按提交计算的期望值」，合法前跳被判失败；现以**仓库 VERSION 为权威**（前跳合法、回退非法、同版本无变更不算 bump），Bump 用 `scripts/version.py --release`、Verify 校验三要素、tag/镜像/Release 均用权威版本；判定可单测（`tests/test_version_forward_jump.py`），教训见 `docs/ci-lessons.md`「版本号前跳」节，gates.md 记 v2.63。**v2.67（2026-11-30）**：登记受控维护操作框架 + 数据修复 op（v0.236.0）——`pilotstd/monitor/maintenance_ops.py`（注册表 + 干跑计划令牌 + 单飞锁 + 自动备份 + 审计 + 任务执行历史）与 `pilotstd/monitor/data_repair.py`（0.234 修复核心抽取，CLI 与 op 同源），新增 `/api/maintenance/ops` 三端点（admin + CSRF + 审计，G-051 通过）+ 设置页维护操作卡片；`scripts/ops/data_reconcile_repair.py` 改薄壳复用（G-031 scripts/ 同步登记本文件与 gates.md）。 |**v2.68（2026-12-01）**：CI 失败可取证（lane ci-failure-forensics）——test-backend 首跑/重跑 junit 固定为 `/tmp/junit-full.xml`、`/tmp/junit-retry.xml`，新增 `if: always()` 的 `pytest-junit-failures` artifact（`if-no-files-found: ignore`）；`scripts/ci_failed_nodes.py` 新增 `failure_details()`/`format_annotation()`，失败摘要注解升级为 `::error file=...,line=...::<nodeid>: <断言首行>`（限 20 条），重跑仍失败→error、重跑通过→warning。
c800523f (chore(gate): 收紧 G-010 警告档基线至实测（NEW-45 余项）)
| [governance-principles.md](governance-principles.md) | 治理体系元原则（三件套、决策链、门禁设计） | v1.0 |
| [glossary.json](glossary.json) | 术语唯一数据源（G-044 门禁输入）：49 条术语的三语用词、`forbidden` 禁用词组、`aliases` 可接受写法，以及 `exempt_keys`（22）/ `exempt_terms`（10）两层白名单。**2026-11-30** 登记 5 个查询四分类文案键的按语境豁免（`meta.exempt_key_reasons` 带理由：查询语境用「未识别」指代**输入无法识别**，与扫描术语「无法识别」是不同语境；来源 `fix/query-input-classification`，v0.240.0） | 活跃 |
| [notification_coverage.md](notification_coverage.md) | 通知系统覆盖度基线（**46** 事件 × i18n/e2e/审计/术语 四维度；**2026-10-05 阶段 4 · P6 · 4c** 起含平台层事件 `desktop_toast`，其 L-22 专项已闭环；**2026-11-29** 起含投递恢复事件 `notification_delivery_recovered`），新增事件的准入检查清单；由 `scripts/audit_notification_coverage.py`（G-045 门禁）扫描生成。**4d 增补**：**层级结构维度**由 `tests/test_notification_class_layer_contract.py`（4 例）守护——类别清单同序同集 / 事件→类别映射逐项相等 / 每类至少一个事件承接（`manual_test` 例外）/ `spec_hash` 对层结构敏感（`gates.md` v1.85） | 活跃 |
| [verification-antipatterns.md](verification-antipatterns.md) | 验证与报告方法论的反模式集（口径 / 可复现性 / 检测器判别力 / 抽象时机），每条附可复现的判别方式 | 活跃 |
| [ACCEPTANCE_CASES.md](ACCEPTANCE_CASES.md) | U36 治理验收用例（7 条：操作 + 一句话判据 + 代码/表/配置依赖）；含 W-001 缺失说明与当前证据强度；2026-11-11 补 AC-1/AC-2 100 文件批量记录 | U36 / 2026-11-11 |
| [ISSUE_LEDGER.md](ISSUE_LEDGER.md) | U36 全量治理问题台账（42 条：P0 2 / P1 10 / P2 14 / P3 16），每条含证据、来源、影响 AC、修复方案/代价/触发条件；2026-11-11：P1-01/P1-02/P1-05/P1-07/P1-09/P1-10 已修，P1-04 定性审计表，P1-06 未闭环（外部凭证）；**P1-08 推迟至用户最终验收（对系统无影响，不再阻塞）**，P2-01/P2-02/P2-04/P2-05/P2-06/P2-09/P2-13 已修，P2-07 strict-block 已接（数字校验待做），**P2-10 批 1+2+3+4 完成（168→162：批 3 为 28 条 allowlist；批 4 为 ui 28 条、2 条升 warning；全绿 exit 1 根因已修）**，**P2-14 已修 + 2026-11-13 远程部署验证（validity 30 checked/8 changed）**，**P3-16 已部署实测（v0.182.0：809 扫描 / 796 查询命中 / moved 204 / 兜底 43 / 失败 0 / 解析失败 2；606 留 inbox 主要因 604 条 `chain_exhausted`；0 UNIQUE/locked；watermark 重启防重已验证；根散件折叠已修 `2e031a49`）**，P2-03 批 1 已删 `get_fallback_chain`/`execute_request_interval`（批 2：13 组全部保留（0 删除，见 docs/debt/p2-03-dead-code-triage.md）；**P2-08：TaskHistoryList 9.09%→100%（6 例）、G-054 同 PR 收紧基线、CI 43584408939 全绿**；U38 测量见 `docs/.local/U38-ledger-gap.md`；P2-02 文档引用同步清理 | U36 / 2026-11-13 |
| [file-inclusion-criteria.md](file-inclusion-criteria.md) | 文件入仓五条规则（R1-R5） | v1.0 |
| [capabilities_registry.md](capabilities_registry.md) | 非功能性能力登记簿 | 活跃 |
| [../guides/refactoring-lessons.md](../guides/refactoring-lessons.md) | 拆分经验 + **拆分前检查项**（注释密度预估 / G-010 拆分证据；原 `refactoring_checklist.md` 已于 `efa7514a` 删除） | 活跃 |
| [archive_migration_protocol.md](archive_migration_protocol.md) | 归档文件强制迁移流程 | 活跃 |
| [../testing/known-issues.md](../testing/known-issues.md) | 已知问题追踪 | v1.0 |
| [../adr/ADR-001-modal-dialog-auto-clicker.md](../adr/ADR-001-modal-dialog-auto-clicker.md) | 模态对话框自动处理方案 | 已接受 |
| [../technical-debt.md](../technical-debt.md) | 技术债登记（**唯一数据源**；旧簿已归档） | 活跃 |
| [../../CONTRIBUTING.md](../../CONTRIBUTING.md) | 贡献指南 | 活跃 |

---

# 能力遗产治理框架

## 为什么有这个框架？

在软件开发中，**非功能性能力**（后台线程、定时心跳、观测日志、缓存等）在代码重构时容易被忽略，导致功能静默丢失。

本框架通过**能力登记 + 重构检查 + 归档协议 + 自动化门禁**四层机制，确保这些能力在代码演进中得到守护。

### 真实案例

2026-05-31，`stress_01_pipeline.py` 中实现了 `ProgressReporter`（每30秒输出查询进度）和 `heartbeat()`（心跳线程防卡死）。2026-06-10，v4.1 重构将文件归档为 `_archived.py`，这两个能力**静默丢失**。直到 2026-06-22 用户执行全量压测时才发现进度输出缺失——**12天的静默期**。

如果当时有此框架，归档前的"能力提取"步骤会自动发现这两个能力，阻止静默丢失。

## 核心文档

| 文档 | 用途 | 何时阅读 |
|------|------|---------|
| [capabilities_registry.md](capabilities_registry.md) | 所有模块非功能性能力的唯一登记簿 | 重构前必查 |
| [../guides/refactoring-lessons.md](../guides/refactoring-lessons.md) | 拆分前必查：新模块注释密度预估（G-012 ≥3%）、拆分证据与 500 行阻断档（G-010）；原 `refactoring_checklist.md` 已删除 | 重构全程对照 |
| [archive_migration_protocol.md](archive_migration_protocol.md) | 归档文件时的强制迁移流程 | 执行 `git mv` 归档前 |

## 工具脚本

| 工具 | 用途 | 何时运行 |
|------|------|---------|
| `bash scripts/extract_capabilities.sh <file>` | 提取单个文件的能力清单（AST 静态分析） | 重构前 / 归档前 |
| `python tests/test_observability.py --check-all` | 验证所有必需能力是否存活 | PR 提交前 / CI 自动运行 |
| `bash scripts/check_no_migrating.sh` | 检查登记簿是否有未解决的迁移项 | CI 自动运行（阻断合并） |
| `python scripts/find_docs.py "<关键词>"` | 按关键词检索文档，返回相关文档与命中标题 | 任务开始/排查前 |
| `python scripts/ops/backup_drill.py --dry-run` | 备份可恢复性演练离线校验（临时假备份，零网络、零生产库） | 部署后人工复核 / 变更演练逻辑后 |
| `python scripts/verify_win_bundle.py dist/PilotStd.exe --expect-builders 14` | Win 打包产物 PYZ 校验：解析 onefile exe 内嵌 CArchive → PYZ，断言 14/14 构建器 + `pilotstd/platform/win_required_modules.py` 关键动态模块（非门禁，CI exe job + 本地打包后运行） | Win 打包后 / 发布前 |

## 核心工作流

```
重构前 → 查登记簿 + 运行 extract_capabilities.sh → 记录待迁移能力
重构中 → 逐项迁移或明确放弃（commit 中说明理由）
重构后 → 更新登记簿 + 运行 test_observability.py --check-all
PR提交 → 填写 PR 模板中的"能力迁移状态"表 → CI 自动检查
归档前 → 运行 extract_capabilities.sh 并确保迁移完成
```

## 红线（不可违反）

1. **禁止**在未运行 `extract_capabilities.sh` 的情况下执行 `git mv` 归档文件
2. **禁止**在 `capabilities_registry.md` 中存在 `migrating` 条目时合并 PR（CI 会阻断）
3. **禁止**在 `test_observability.py --check-all` 存在 FAIL 时合并 PR（CI 会阻断）

## 能力登记簿字段说明

| 字段 | 说明 | 可选值 |
|------|------|--------|
| 模块路径 | 能力所在的文件 | 相对于项目根目录 |
| 能力名称 | 简短描述 | — |
| 实现位置 | 文件:行号 或 类.方法 | — |
| 类型 | 能力分类 | 后台线程 / 观测日志 / 缓存 / 生命周期管理 / 其他 |
| 必需性 | 重要程度 | `required`（缺失 CI 阻断）/ `recommended` / `optional` |
| 登记日期 | 首次登记日期 | YYYY-MM-DD |
| 状态 | 当前状态 | `active` / `deprecated` |

## 常见问题

**Q: 我新增了一个后台线程，需要登记吗？**

A: 需要。在 `capabilities_registry.md` 中对应模块下新增一条记录，状态为 `active`，必需性根据重要性标记 `required` 或 `recommended`。

**Q: 我重构时发现某能力已不再需要，可以删除吗？**

A: 可以。但必须在 `capabilities_registry.md` 中将状态改为 `deprecated`，并在 commit message 中说明删除理由，而非静默删除。

**Q: 紧急修复也需要走这个流程吗？**

A: 紧急修复（Bug Fix）若涉及代码修改但未改变模块结构，只需运行 `test_observability.py --check-all` 确认无 FAIL 即可，无需完整走重构流程。若涉及文件归档或模块重构，则必须走完整流程。

**Q: 登记簿中的能力太多了，我能跳过吗？**

A: `--required-only` 参数仅检查 `required` 级别能力。CI 也仅对 `required` 级别 FAIL 进行阻断。`recommended` 和 `optional` 级别的 WARN 不会阻断合并。


> v2.14（2026-10-18）：Governance Docs Check 已从独立 workflow 合并为 CI `repo-compliance` 步骤，并改用显式范围（`GOVERNANCE_DOCS_RANGE`）；不再维护 `governance-check.yml`。


## 2026-10-23 Node 安全基线

- CI Node 固定 22.23.4；生产镜像无 Node 运行时。

## 2026-10-28 归档协议历史 hash 标注
- `archive_migration_protocol.md` 中两处旧提交 hash（`cdb6705`/`be50271`）已标「历史提交已不可考」；映射与背景见 `docs/debt/03-open.md` A-18。

## 2026-10-29 G-013 接受前端测试
- `is_test_file` 增加 `web/src/**/*.test.ts`：前端修复带 vitest 变更即可用 `fix` 类型，不再被迫改 `chore`（A-19/B5）；详见 `gates.md` G-013 行。

## 2026-10-29 渠道 schema 互证（A-3）
- CI `test-backend` 增加 `scripts/check_channel_schema_parity.py`：校验 spec 派生 schema 与各渠道 `get_config_schema()` 的键/required/secret，失败阻断。

## 2026-10-30 模板 hook 与 i18n 基线（A-31）
- hook 回归改为三处注册面（`__init__.py`/`registry.py`/`_INDUSTRY_FALLBACK`）；i18n 基线移除已无命中的模板 hook 条目。

## 2026-10-30 A-28 配置分层与迁移
- 新增 `pilotstd/core/config/scope.py` 与 `scripts/migrate_notification_scope.py`（dry-run 默认、备份、幂等）。

## 2026-10-30 A-28 失败路径
- 迁移脚本备份/写入失败不写标记；`--reset`/`--force`；未知键告警一次；渠道白名单键 `notification.channels.allowed`。

## 2026-10-31 A-28 阶段二 B
- /test-event 系统关/用户关分别拦截；迁移 --rollback 导出全部 notification% 偏好后删迁移键与标记。

## 2026-10-31 A-6 统计脚本
- scripts/notification_429_baseline.py 按渠道统计 total/failed/429；本地库仅参考。


> **2026-11-02**：新增 CI 门禁 check_response_model_coverage.py（B 组 API 契约），gates.md 已同步。


> **2026-11-02 修正**：response_model 覆盖检查改为 AST 静态扫描。

---

## 2026-11-24 G-055 基线并入 P0 视觉修复所需归零值
- 背景：任务包 P0 的四类视觉缺陷修复中，日期控件「单层边框」与侧栏「sticky」需要 9 处**无法用令牌表达的归零声明**（`background:transparent`×2、`border:0`×2、`box-shadow:none`×2、`outline:none`、`top:0`、`height:100vh`）。
- 处置：按 G-055 既有流程经 `--suggest-baseline` 分类后**人工并入**基线（新增 6 条目 / 9 次计数；B 155→156、C 621→629），未删改既有条目；`gates.md` 的 G-055 基线段落与表格口径已同步（642 条目 / 20 分组 / A=0 B=156 C=629）。
- 反例记录：基线**只由人工确认后提交**，脚本无自动写基线分支（`check_design_tokens.py` 仅 `--suggest-baseline` 打印）。

## 治理体系原则（并入自 PROJECT_GOVERNANCE）

1. **能力必须有门禁守护**：任何非功能性能力（后台线程、观测日志、缓存、通知等）必须在能力登记簿中登记，并有至少一道门禁守护。
2. **门禁必须守护能力**：任何门禁必须至少守护一项能力，否则该门禁无存在价值。
3. **能力放置以模块文档/架构总览为准**：能力应放在与模块职责一致的层次；原“四层架构”文档已归档，现行放置依据为 `docs/architecture/overview.md` 与各模块文档。
4. **三端共享**：通用能力必须在共享层实现，端侧只做交互适配。

## 治理操作流程（新增能力 / 新增门禁 / 重构迁移）

### 新增能力

```text
识别新能力 → 在能力登记簿中登记
              ↓
判断能力放置层次 → 参考 docs/architecture/overview.md 与模块文档
              ↓
设计守护门禁 → 新增或复用现有 G-0xx
              ↓
更新门禁索引 → docs/governance/gates.md 建立能力↔门禁关联
              ↓
代码实现 → 在正确的分层中实现
              ↓
验证 → 运行门禁确认守护生效
```

### 新增门禁

```text
识别需要守护的能力 → 查能力登记簿
              ↓
设计门禁脚本 → 放入 scripts/check_g_0xx_*.py
              ↓
注册门禁 → 接入 .husky/pre-commit（本地）或 ci.yml 的 repo-compliance 步骤（入库产物）
              ↓
更新门禁索引 → docs/governance/gates.md 记录门禁与能力的关联
              ↓
验证 → 确认门禁能正确检测违规
```

### 重构 / 迁移

```text
查询能力登记簿 → 确认涉及哪些能力
              ↓
查询 docs/governance/gates.md → 确认哪些门禁守护这些能力
              ↓
运行 scripts/extract_capabilities.sh → 提取当前能力快照
              ↓
执行重构 → 迁移代码到新位置
              ↓
运行门禁 → 确认所有守护能力未丢失
              ↓
更新能力登记簿 → 记录能力的新位置
```

> 来源：`docs/governance/PROJECT_GOVERNANCE.md` v1.0（2026-06-29），2026-11-08 并入；原文已归档至 `docs/.local/archive/2026-11-08/docs/governance/`。
> **2026-11-08**：`PROJECT_GOVERNANCE.md` 已归档至 `docs/.local/archive/2026-11-08/docs/governance/`，其原则与流程已并入本文件。
> **2026-11-08**：通知系统设计 9 份原文已归档至 `docs/.local/archive/2026-11-08/docs/plans/`，导航见 `docs/architecture/notification-system.md`；`gates.md` 中的引用已改指归档区。

> v2.62（2026-11-21）：G-013 规则 0 增加“纯文档提交”豁免（`is_docs_only`；改动非空且全在 `docs/` 或 `*.md` 才放行），
> 规则实现拆到 `scripts/check_g_013_bugfix_rule.py`（守 G-010）；10 例回归，`ci-lessons.md` 同批登记。

> v2.63（2026-11-21）：P5-1 新增 `--text-on-primary` 令牌并替换 6 处主色底白字，G-055 基线 `B 113→107`
> （当前口径 A=0 / B=107 / C=627 / D=0，STALE=0）。

> v2.64（2026-11-22）：通知菜单客户端对配置值统一去空白（企微/飞书），修复生产菜单同步 500；
> `check_design_tokens.py` 注释语言清零。详见 `gates.md` 维护记录与 `core.md` 通知菜单小节。

> v2.65（2026-11-22）：P5-3 新增小尺寸令牌 `--size-4/6/8/12` 并替换 13 组原生高度，
> G-055 基线 `B 107→90`、`C 627→619`（A=0 / B=90 / C=619 / D=0，STALE=0）。

> v2.66（2026-11-22）：G-055 收紧 `100%` 口径（C→B，新增 `b-percent` 组），基线 B=140 / C=569，
> 新增百分比硬编码将直接阻断。

> v2.67（2026-11-22）：G-055 收紧 `vh/fr/fit-content` 口径（新增 `b-layout-unit`），基线 B=150 / C=559；
> `transparent/none/auto/0/unset` 134 条维持 C 类不动。

> v2.68（2026-11-22）：DS 阶段一——跨端令牌生成脚本接入 `--fast`；G-012 密度豁免覆盖生成产物；
> 新增 ESLint `custom/no-raw-button`（warn）。规范见 `docs/reference/ui-system.md`。

> v2.69（2026-11-22）：DS 批次 1——危险语义按钮统一为 `<AppButton type="danger">`（10 处），
> `no-raw-button` 存量 142→128；G-055 基线 C=566。

> v2.70（2026-11-22）：DS 阶段二——142 处 Web + 46 处 Win 按钮全量替换完成，\custom/no-raw-button\ 升为 error。


> v2.71（2026-11-22）：DS 阶段三 · 模块一 —— Web 端 138 处输入控件全量替换为 App* 封装，custom/no-raw-input 升为 error；新增 --input-height-* 令牌与 A-53 禁用态接线。详见 gates.md 维护记录与 ui-system.md 第十一节。


> v2.72（2026-11-22）：DS 阶段三 · 模块二 —— 36 处表格/弹窗全量替换为 AppTable/AppDialog/AppConfirmDialog，custom/no-raw-table 升为 error；Win 端 BaseTable/BaseDialog 对齐。详见 gates.md 与 ui-system.md 第十二节。


> v2.73（2026-11-22）：DS 阶段三 · 模块三 —— 29 处卡片替换为 AppCard，8 个 views 容器归一 PageContainer，custom/no-raw-card 升为 error。详见 ui-system.md 第十三节。

> v2.74（2026-11-23）：DS 方向A —— Toast/Loading 全量收口（23 处 toast + 6 处 spinner）、
> 页面过渡统一 `mode="out-in"`、collapsible 过渡去重，`custom/no-raw-toast` 升为 error。
> 详见 `ui-system.md` 第十四节与 `gates.md` 维护记录。

> v2.75（2026-11-23）：方向C 批次3 —— G-050 补 continue/break 识别（26 处冻结）、
> 修复迁移锁死循环、SVG 存储型 XSS、台账状态互斥。详见 `06-full-inventory.md`。

> v2.76（2026-11-23）：方向C 批次6 —— 7 处后端静默吞错 + 3 个前端组件用户操作失败提示
> + 监听器可 dispose + 3 个无主 TODO 认领。详见 `06-full-inventory.md`。

> v2.77（2026-11-23）：方向C 批次7 —— 新增 G-056 文档死链扫描并修复全部死链（529→0）。
> 详见 `gates.md` 维护记录与 `06-full-inventory.md`。

> v2.78（2026-11-23）：方向C 批次8 —— 5 类资源泄漏修复 + CSP 移除 unsafe-eval。
> 详见 `06-full-inventory.md` 与 `gates.md` 维护记录。

> v2.79（2026-11-24）：方向C 批次5续 —— 4 处批量/并发改造 + G-27 可诊断性 +
> 批次4 台账收口（A-42 关闭 / V-3 转接受 / 12 条保留观察 / 8 处漂移订正）。

> v2.80（2026-11-29）：登记适配器解析契约快照抓取脚本（`scripts/ops/capture_adapter_fixtures.py`，
> 非门禁、默认离线、`--live` 才联网）；`gates.md` 执行入口补一条非门禁说明，方案见
> `docs/plans/2026-11-29-adapter-contract-snapshots.md`。

> v2.80（2026-11-29）：数据完整性周巡检 + SQLite 增长治理 —— 新增 `scripts/ops/data_reconcile.py`
> 离线运维脚本（`--dry-run` 零写入 / `--fix-safe` / `--vacuum` 手动维护）与 `data_reconcile_alert`
> 汇总事件；周巡检接入 `docker/scheduler.py`（默认每周日 03:00），admin 端点见
> `GET /api/monitor/data-reconcile/report` 等。详见 `gates.md` 版本历史与 `docs/architecture/modules/core.md`。

> v2.66（2026-11-30）：数据完整性修复 lane —— 新增 `scripts/ops/data_reconcile_repair.py`（默认干跑，
> `--apply` 需 `--yes`，单事务 + 审计 + 幂等；收藏路径/孤儿引用改指、公告类 only-observe）；
> 同批把周巡检组 4b 判据对齐 `announcement/matcher.py`（代号+编号，含被代替号回退，part/year 不参与），
> 修掉 2026-11-30 生产 450 处误报。取证/处置见 `docs/ops/2026-11-30-data-integrity-remediation.md`；
> 详见 `gates.md` v2.66 与 `docs/architecture/modules/monitor.md`。

**2026-11-29 门禁实现修复**：G-052 check_docs_drift.py --fix 修正「回调返回全文导致文档成倍膨胀」，新增幂等/防膨胀测试；详见 gates.md G-031 段与 ci-lessons。

**2026-11-29 G-018 兼容 mask_secret**：密钥治理后 OCR 敏感字段统一走 mask_secret()，G-018 静态检查接受字面量与助手调用；vulture 白名单登记 clean_secret_env fixture。

> **2026-11-29（gates.md v2.65）CI 测试分层执行**：`test-backend` 拆 fast（PR 默认，≤6min，
> 门禁自测 + 高风险模块回归）/ full（main push / 每日 schedule / PR `ci:full` 标签），job 名与
> 分支保护必需 check 不变；G-034 覆盖率阈值只在 full 层断言（阈值口径不变），其余后端静态门禁
> 两层全跑。分层清单唯一事实来源 `scripts/ci_test_tiers.py`，契约见
> `tests/test_ci_workflow_contract.py`；缓存键补齐与 CI 可观测性（阶段耗时 / 慢测试 top20）同步
> 落地，教训见 `docs/ci-lessons.md`。详见 `gates.md` 执行入口「CI 测试分层」节。


## 2026-12-02 G-057 架构层边界门禁（B0.5）

新增 `scripts/check_arch_layers.py`：AST 检查 Core / Desktop(UI+platform) / Server(docker)
的 import 方向，Core 反向依赖 Qt/FastAPI/docker/UI/platform 即阻断；基线豁免失效也 FAIL
（强制修复后清空）。B0.5 落地时唯一豁免为 `query/defense_probe_report.py → docker.manager`（V2，
该豁免已于 v0.252.0 / B0.6 改 `manager_provider` 注入后删除，现基线为空）。登记于
`gates.md` G-057 行与版本历史 v2.69；受控测试
`tests/test_arch_layers_gate.py`。同批 B0.5 落地 StoragePathsPort / AuditPort / Qt 桥迁出 /
DPAPI / 单实例锁，详见 `docs/onboarding/08-known-boundaries.md` 同批条目。
- 2026-12-03：gates.md 登记 G-050 debug 档基线经审计 +1（有效性名称查询 fail-soft）与 security-scan B324 修复（单实例锁 sha256）；G-031 三级联动同批更新本 README。
- 2026-12-03：G-050 基线 _meta 口径拆分同步（triaged_allowlist 139→140），gates.md 同批登记。
- 2026-12-03（gates.md v2.71）：CI `exe` 作业发布形态 onefile→onedir+zip（v0.258.0）——`desktop/PilotStd.spec`
  改 onedir + `COLLECT`，补 hiddenimports（`_builders_defense`、`ctypes.wintypes`）与 3 个运行时数据文件
  `datas`；CI 用 PowerShell `Compress-Archive` 打 `PilotStd-v<version>-win64.zip` 上传 Release（不再传单
  exe），保留 `PilotStd-onedir-win64` artifact 排障；job id/needs/if 与 tag 逻辑不变。契约：
  `tests/test_desktop_packaging_contract.py`、`tests/test_ci_workflow_contract.py` 第 9 节；排障/回滚见
  `docs/ops/2026-12-03-win-onedir-packaging.md`。
- 2026-12-03：`verify_win_bundle.py` 强制 UTF-8 输出（Windows cp1252 CI 红修复，v0.260.1），gates.md 同批登记。

## 2026-12-04 G-058 Win 视觉字面量门禁（v0.263.0 视觉令牌收口）

新增 `scripts/check_win_visual_literals.py`：AST 扫描 `pilotstd/ui/**/*.py` 与 `main.py` 的
**字符串常量**，出现 hex / `rgb(a)` / `hsl(a)` 即阻断（注释与 docstring 不计；允许清单仅生成产物
`pilotstd/ui/tokens_generated.py`，**不设基线、A 必须为 0**）。背景：Win 端存在两个视觉第二色源——
`pilotstd/ui/themes.py` 手写 4 主题 × 20 键 QSS 配色（76 hex / 4 rgba）与约 22 处控件内联色值。
本批把配色收敛为「Web 源 → `scripts/gen_win_tokens.py` → `tokens_generated.py` → `themes.py` /
`theme_tokens.py`」单链后，用本门禁防止回潮。

- 三级联动：`scripts/` 变更 → `gates.md`（G-058 行 + 版本历史 v2.73）→ 本 README（本节）；
- 接入点：`check_all.sh --fast`、CI `repo-compliance`；
- 受控测试：`tests/test_check_win_visual_literals.py`（13 例）；同批主题/对比度/生成链测试见
  `tests/test_win_tokens_sync.py`、`tests/test_win_theme_contrast.py`、`tests/gui/test_themes.py`；
- 架构依据与 QSS 键空间映射表：`docs/architecture/modules/ui.md` §Win 视觉令牌收口；
  手工验收/回滚：`docs/ops/win-visual-regression-rollback.md`。

## 2026-12-04 G-059 站点能力书一致性 + G-060 能力矩阵文档同步（v0.266.0 能力书 v3）

`config/site_capabilities.yaml` 同时被 Web（路由/聚合）与 Win（聚合窗口打包读同一份 `config/`）消费，
此前只有 v2 的 4 个能力字段、无任何门禁核对「24 个生产适配器 ↔ 能力书 ↔ `BaseAdapter` 类属性」，
文档矩阵也靠手写（`docs/onboarding/15-query-adapter-matrix.md` 来自旧画像）。本批升 schema 3.0：

- **schema v3（向后兼容）**：`capabilities` 增 `query_modes`（number/name/aggregate）、
  `supports_replaces_detail`、`supports_download`、`supported_code_systems`、`auth`、`name_search`；
  `constraints` 增 `rate_limit`（间隔/日限/单轮上限/冷却）、`concurrency`、`timeout_seconds`、
  `anti_crawl`；`status` 增 `measurement_status`/`measured_at`/`sample_size`。值可 `unknown`
  （代码/文档无法确认），**字段不许缺省**。旧读取方只读 v2 旧字段仍工作
  （`tests/test_adapter_capabilities_v3_compat.py` 17 例守护）。
- **G-059** `scripts/check_site_capabilities.py`：schema 3.x、站点集 == `ALL_ADAPTERS`（24/24）、
  v3 必填字段齐全、`supports_replaces_detail` 逐站等于类属性、枚举/类型/`supported_code_systems`
  覆盖一致性、`measured` 三要素一致。**纯 AST 静态读取**（registry.py 的 `ALL_ADAPTERS` 字典
  字面量 + 各 adapter 模块类定义 + base.py 默认值），**不 import 任何 pilotstd/adapter/网络库**
  ——`repo-compliance` 作业没有 httpx/requests，初版 import 注册表导致 PR #155 假红（exit 2），
  已按「门禁只读源码」修复（gates.md v2.75）。
- **G-060** `scripts/gen_adapter_capability_doc.py --check`：`docs/reference/adapter-capabilities.md`
  由 YAML 生成（24 行矩阵 + 统计口径 + 备注），与 YAML 逐字节不一致即失败（禁止手改文档）。
- **实测计划**（非门禁）：`scripts/ops/measure_adapter_capabilities.py` 默认离线打印
  24 站 ×（3 号码 + 1 名称）计划，`--live` 人工执行；产物命名固定
  `<name>_<run_id>_<YYYYMMDD-HHMMSS>.json`、**只追加不覆盖**，诊断重放用 `replay_` 前缀；
  口径与回填流程见 `docs/plans/2026-12-04-adapter-capability-measurement.md`。
- 三级联动：`scripts/` 变更 → `gates.md`（G-059/G-060 行 + 版本历史 v2.74/v2.75）→ 本 README（本节）；
- 接入点：`check_all.sh --fast`、CI `repo-compliance`；
- 受控测试：`tests/test_check_site_capabilities.py`（36 例，含「阻断 httpx/requests/pilotstd 后
  仍 exit 0」与临时源码树 AST 解析回归）、`tests/test_check_adapter_capability_doc.py`（11 例）、
  `tests/test_adapter_capabilities_v3_compat.py`（17 例）。

## 2026-12-05 G-061 Win UI i18n 文案门禁（v0.268.0 P1-C 收口）

2026-12-04 Win 硬编码审计（`docs/plans/2026-12-04-win-hardcoded-data-analysis.md` §三-C）实测
`pilotstd/ui/**` 仍有 72 处 UI 上下文中文串未走 `_()/tr()`，zh_TW/en 切换后仍显示简体中文；
既有 G-047 把 UI 文案埋在全库大基线里，无法逐项收紧。本批把 UI 层收紧为 0 违规：

- **G-061** `scripts/check_win_ui_i18n_literals.py`：AST 扫描 `pilotstd/ui/**/*.py` 字符串字面量，
  含 CJK 且**未被 `_()/tr()/t()/gettext()` 包裹**即报；排除 docstring/属性 docstring（G-012 强制中文）、
  `logger.*` 等日志调用实参（日志按 08 边界保留）、`# i18n-allow` 行。整文件豁免仅 4 个非 UI 模块：
  `core/_self_check.py`（开发自检）、`table_constants.py`（`WORK_COLUMNS` 数据键）、
  `themes.py`（QSS 模板）、`download_flow_engine.py`（阶段 2 预抽取纯逻辑），理由在
  `scripts/win_ui_i18n_baseline.json`。违规 exit 1；扫描根缺失/基线不可解析/语法错误 exit 2。
- **同批 UI 文案收口**：新增 136 个三语键（设置页占位符/复选框/表单标签、菜单/工具栏 tooltip、
  对话框标题与按钮、状态栏/任务中心/汇总分栏、导出清单与诊断报告、工作线程错误提示、欢迎页），
  f-string 改 `_("key").format(...)`；`_settings.py` 拆 `_settings_ocr.py` 压回 G-010 警告档基线。
  半数据边界（数据键/主题配置值/日志）见 `docs/onboarding/08-known-boundaries.md`。
- 三级联动：`scripts/` 变更 → `gates.md`（G-061 行 + 版本历史 v2.76）→ 本 README（本节）；
- 接入点：`check_all.sh --fast`、CI `repo-compliance`；
- 受控测试：`tests/test_check_win_ui_i18n_literals.py`（17 例：正向/负向/判别力/exit 2/真实仓库 0 违规）、
  `tests/unit/test_i18n_completeness.py`（+3 例：三语键集完全一致/无空值/动态消费键齐备）。

## 2026-12-05 G-062 门禁只读源码硬规则 + 5 个门禁 AST 化（v0.270.0）

同类病第二次后规矩化：**门禁/门禁测试不得在运行期 import 被测业务代码**。两次事故——G-059
能力书门禁 import 适配器缺 `httpx`（PR #155 假红）、i18n 完整性测试 import UI 缺 `PyQt6`
（PR #159 假红）——病根都是「门禁把被测代码的依赖环境变成自己的前置条件」。

- **G-062** `scripts/check_gate_ast_only.py`：AST 扫描 `scripts/check_*.py`（含
  `scripts/ops/check_*.py`）的 `import pilotstd/docker`（模块级/函数级/try 内）与
  `importlib.import_module`/`__import__`/`runpy`/`exec`/`eval` 间接加载（保守判违规；仅
  「明显常量且非业务路径」放行）；违规 exit 1、扫描根缺失/门禁脚本语法错误 exit 2。
  **无例外清单**：确需运行期 import 的检查器不是门禁，不得命名 `check_*.py`。
- **5 个历史违规门禁同批 AST/文本化**：
  `check_docs_drift.py`（配置键/事件/状态 AST 读 + `EVENT_SPECS` 派生订阅键复算）、
  `check_g_012_sql_schema.py` + `check_schema_consistency.py`（新增 `scripts/_schema_static.py`：
  AST 解释迁移 DDL → 内存 sqlite3 回放，零 `Database` import）、
  `check_g_025_adapters.py`（`ADAPTER_TYPE_MAP` + `DISPLAY_NAME` 静态读，解除 PYTHONPATH 前置）、
  `check_channel_schema_parity.py`（`CHANNEL_SPECS` / `manager._CHANNEL_CLASSES` 派生结构 /
  渠道类 `get_config_schema()` 返回形态静态互证，消除 i18n `t` 依赖）。
- **硬规则文档**：`gates.md` 新增「门禁依赖边界（G-062 硬规则）」——规则定义 / 机械校验方式 /
  受控自测 / 例外审批 / 两次事故背景；`docs/onboarding/08` 登记边界，`docs/ci-lessons.md` 记教训。
- 三级联动：`scripts/` 变更 → `gates.md`（G-062 行 + 版本历史 v2.77）→ 本 README（本节）；
- 接入点：`check_all.sh --fast`、CI `repo-compliance`；
- 等价性证据：`tests/test_gate_ast_refactors.py` 以真实迁移链为 oracle 锁「静态 schema == 真库
  schema（45 表 / 451 列全等）」，并在硬阻断 `pilotstd`/`docker` import 的子进程里验证 5 个门禁
  仍 exit 0；`tests/test_check_gate_ast_only.py`（18 例）覆盖真实仓库 0 违规、构造 `import pilotstd…`
  门禁被判 exit 1、`importlib.import_module("pilotstd…")` 违规、语法错误 exit 2、非门禁脚本不误报。

## 2026-12-07 Win 未结事项 #5~#9（未发布 lane；G-058 扩展 + 实现契约）

> 本批不改门禁编号，只扩 G-058 的生成器校验与自检项；三级联动：`scripts/gen_win_tokens.py`
> 变更 → `gates.md`（G-058 行 + 版本历史 v2.79）→ 本 README（本节）。

- **legacy QSS 回滚快照受控化（G-058/#5）**：`scripts/gen_win_tokens.py --check` 除产物一致性外，
  增验 `pilotstd/ui/legacy_qss_colors.json`——4 主题 × 20 键完备、`_meta.version=0.262.0`、
  `_meta.switch` 含 `PILOTSTD_LEGACY_QSS`、色值形态合法、`schemes` 规范化 sha256 等于脚本内固定
  指纹、且**不得等于生成配色**。⇒ 回滚可回退，但改快照必须显式改指纹（受控变更），
  不是第二份色值真相；默认路径只用生成物（`themes.active_color_schemes() is COLOR_SCHEMES`）。
- **布局尺寸令牌化（#8）**：`themes.QSS_DIMS` 从生成 `TOKENS`（Web `design-tokens.css` 同源）取值，
  `COMMON_QSS` 的 padding/radius/spacing 改占位符；仅 0/0.5/5px 与 9pt/10pt 保留结构常量；
  改前/改后四主题渲染 QSS 逐字节相同。`--selfcheck` 新增 `theme:qss-dims`（尺寸逐项 = 生成令牌、
  无未令牌化 px）与 `capability_book:version`（包内能力书 `book_version`，#7）。
- **受控测试**：`tests/test_win_tokens_sync.py`（逐键映射 + legacy 受控 6 例）、
  `tests/gui/test_themes.py`（布局令牌 4 例）、`tests/test_win_capability_book_bootstrap.py`
  （Win 场景矩阵 + Docker/Win 跨实现矩阵 + 冻结路径/fail-fast）、`tests/test_router_v2_log_path.py`
  （数据目录派生/只读 exe 回退）、`tests/test_scan_watcher.py` + `tests/unit/manager/facade/test_watch_archive.py`
  （落盘自动归档/环终止/逐条 reason）。
- **边界登记**：`docs/onboarding/08-known-boundaries.md`（路由日志路径 / 主题回滚受控 /
  能力书 Win 比对 / watcher 自动归档）；实现记录 `docs/onboarding/27`；
  模块文档 `ui.md`/`scan.md`/`manager.md`/`core.md`/`query.md` 同批回写。

> 2026-12-09：ISSUE_LEDGER.md 新增 P2-15（pending_missing_unmarked=232）、P2-16（announcement_matched_without_file=220），均为本批前历史漂移，单独立项、本批不修。

> **P2-30（2026-12-13，0.274.17）**：后台附件解析 INSERT 补 `source_site`/`pid`/`fetched_at`；
> 下载失败/解析无标准/解析异常/导出失败统一写 `fetch_failures`（`attachment_*` 稳定 reason_code）
> 并置 `announcements.parse_status='failed'`，`/parse-status` 不再把失败报成 pending；成功回写改
> `ON CONFLICT` 以保留 `announcements.id`。影响面 0 个当前可触发、612 个附件待 P2-29 回填；详见 ISSUE_LEDGER。
> 同批登记 **P2-31（观察项，不排期）**：`announcement_record` 236199 行全部 `source_type=网页解析`，
> 增长/重复另项评估，不排期、不修复。

> **PR6（2026-12-13）**：新增 `scripts/ops/repair_233.py`（233 漂移定点修复，默认 dry-run）；登记见 gates.md。

> **PR2b（2026-12-13）**：新增 retire/AST 门禁脚本与白名单；合并后 violations=0。

> **PR1（2026-12-13）**：attachment_url 关联/历史回填；backfill 发版后只跑 dry-run。

> **P2-32（2026-12-14）**：docs 漂移守卫把含点号 token 一律当配置键；0.274.18 仅文档解锁，守卫在 0.274.21 修复（G-052 v2.80：仅配置语境/已知配置键报 `unknown_config`，代码符号不再误判）。v0.274.17 为无效构建，v0.274.18 为有效版本。

> **2026-12-14（0.274.21）**：retire AST 白名单登记恢复临时目录清理与隔离区到期移除（v2.81）；新增 `root_dirs_init`、`attachment_url_backfill` 维护 op。

> **2026-12-14（0.274.21 发布与生产数据动作）**：main run `49289727864` success、tag `v0.274.21`、Release 含 `PilotStd-v0.274.21-win64.zip`、镜像已推；用户 21:31 部署后完成 root_dirs_init/root_relocation/attachment_url 回填/备份演练：库根 0、活跃根索引 0、reconcile `drift=0`、演练 `ok=true`、`attachment_url` 已填 401（612 非 HTML 复核见 `docs/records/2026-12-14-027421-release-evidence.md`）。

> **2026-12-16（G-043 APIRouter 前缀修复）**：门禁按模块 `router = APIRouter(prefix=...)` 拼接完整路由；
> `query_debug` 的 `/debug`、`system` 的 `/update` 不再被误报为短路径；新增带前缀敏感路由漏审计的反例测试
> （`tests/test_gate_unregistered_routes.py::TestRouterPrefixPaths`）。门禁行为与规则见 `gates.md` G-043。

> **2026-12-16（0.275.5 崩溃恢复修复）**：CR-01 启动恢复根归位 `pending/moved/ledger_updated`
> （双存在/双缺失标 failed 留人工）；V4-01/03 归档启动对账按唯一同名/同 hash 回填
> `file_index`+`standards.local_path` 并写 `ARCHIVE_PATH_REPAIRED`；V4-02 调度器锁查 PID 存活。
> 回归见 `tests/test_q5_root_relocation.py`、`tests/test_archive_reconcile.py`、`tests/test_scheduler_lock_iso.py`；
> retire AST 白名单同步到拆分后的 `_cleanup_expired_orphans`（v2.83）。
> main run `49799666943` success，tag `v0.275.5`，Release 含 `PilotStd-v0.275.5-win64.zip`，
> 镜像 `sha256:6de51a28c3099824ad7bfe35c9fa5085941eec5a7d75a3805445c4694f640628`；生产仍为 `01213e2d`。

> **2026-12-18（六维盘点·升级回滚）**：第四维完成；生产 v0.275.8（0a49d227）/schema 92 已由用户
> 确认；v91 副本升级 v92 耗时 22.505s、行数不变、二次打开幂等；UR-01 按方案 A 关闭：不放开 restore
> 跨 schema 校验，runbook/preflight 文案指向“停写 + 覆盖 pre_migration 备份 + 旧镜像”，跨 schema
> 手动回滚已验证（0.047s，行数不变）。未写生产；未测真实容器 restore HTTP/多 schema 旧备份/
> Win exe 替换。详情见 `docs/audits/2026-12-18-upgrade-rollback.md`。

> **2026-12-18（六维盘点·Win 真机）**：最后一维补证后停下等审：本机 Windows 11 + 临时中文+空格
> 路径的 `config/data/logs`；v0.275.9→v0.275.10 原位替换、两版 selfcheck 15/15、隔离启动/单实例、
> CLI scan/normalize 通过；3 次全新根冷查询 1 成功/2 失败，**WR-01 定论为环境出站被拒
> （WinError 10013，不是产品缺陷）**，用户侧放行 exe 出站、小改进项 10013 原因码/提示待排；
> WR-02 pending 按设计不自动核销。非采标 `GB 2894-2025` CLI 下载+归档成功。GUI 实测扫描/查询/
> 主题验证通过，但查询→下载无动作（GUI-01）、下载弹窗 `{}` 占位符（GUI-02）、导入下载后归档
> 状态错位（GUI-03）、桌面无收藏入口（GUI-04）；托盘最小化/恢复已验证，OS 气泡无视觉证据，
> **不写 GUI 通过**。未写生产。详情见 `docs/audits/2026-12-18-win-real.md`。

> **2026-12-19（Win 真机·GUI 补点与公告关系登记）**：图标 默认→灯塔生效并重启保持；English /
> 中文繁體切换已试；设置 8 页逐页打开；新暴露 LANG-01（English 重启后主窗口标题仍中文）、
> LANG-02（English 列头截断/重叠、工具栏溢出）、LANG-03（繁體下 Aggregate Search / Online
> 仍英文）、SET-01（设置窗口初始超屏的观察）；托盘最小化/恢复沿用前次验证。**仍不写 GUI 通过**。
> 同日台账登记 **Win 端公告数据关系**（A/B 功能开关、四组合、双开硬规则、4 处现状不符、
> 4 项未验证、5 项待用户定），状态为**先冻结、不改代码、不排期**；原 `.txt` 证据已改名为
> `.out` 以避开仓库过程文件黑名单。待处理汇总见 `docs/audits/2026-12-19-win-pending-issues.md`；
> PR #241 仍待用户审阅，未合并。

> **2026-12-19（Win GUI-01 修复 + v0.275.11 主线复验）**：只最小修 `_core_init_query.py` 的
> `on_download_cb` 接线并补 GUI 回归测试；PR #242 CI 绿后合并，主分支 CI 发布 **v0.275.11**
> （Release zip 217,250,500 字节，digest `sha256:83ef9e…9013`；新 exe selfcheck 15/15）。
> 新 exe 实测 `查询→进入下载→下载→归档` 主线通过：14.1s 下载 1/1、48,295,473 字节 PDF、
> 归档 2 moved/1 skipped，**GUI-01 关闭**。新暴露 **SCAN-01**（清空重扫仍按旧批次内容判重）
> 与 **ARCH-01**（正常下载→归档后 GB 2894 文件缺编号前缀与 `.pdf` 扩展名），只登记未修；
> 收藏入口 v0.275.11 仍无 ❌、托盘最小化/激活恢复复验通过、GUI-02/03 未修未复测；
> **整体不写 GUI 通过**。证据 `docs/audits/evidence/2026-12-19-win-027511/`；PR #241 仍 open。

> **2026-12-19（Win v0.275.11 全量 UI 走查）**：22 菜单项、10 工具栏按钮、8 设置页、主要对话框
> 逐项点击；通过打开单文件/文件夹、TXT/CSV/文件列表/目录树/诊断报告导出、查询/下载项目保存打开、
> 规则新增/复制/导出、任务中心、聚合搜索（10 条/3/3站点/2094ms）、清理空文件夹、检查更新、
> 诊断信息、关于、欢迎、一键处理 17.1s（scan3/query_found2/organize_moved2）。新暴露
> **UNREC-01**（未识别文件扫描后 UI 报 0 文件/0 无法识别，收集入口称无文件）与 **AUTO-01**
> （一键处理汇总称 GBT1.1 采标需自行处理，但实际 organize_moved=2、库中已有且 file_index=2）。
> 新登记 **NORM-01**（取消自动运行后点规范化进入查询流程，约12s后查询完成3条，待定性）。
> 右键/托盘是 CUA 能力边界：文件树实际 1 项、工作表 6 项、表头列显隐已用非 GUI 代码 handler
> 直接验证（3 passed）；托盘右键等用户手点；待确认二次查询无 CSV；设置页字段保存未做。
> 本轮仍只修 GUI-01，其余未动。矩阵 `docs/audits/2026-12-19-win-ui-full-walkthrough.md`。
> 另记 **ARCH-01-DATA**（存量一次性修复待批，未执行）：只读盘点 4 个已知真实跑测库，发现
> `C:\Temp\PilotStd-win-gui-20261219\标准库\GB 国家标准\安全色和安全标志` 缺前缀与扩展名
> （48,295,473 字节、hash d605…7746b9）；旧库 `file_index.id=1` 同指该错名，精确路径仅 1 行引用；
> 其他库无同类文件。先备份再改名并更新 file_index 的一次性修复另批，证据
> `docs/audits/evidence/2026-12-19-win-arch01/inventory-readonly.json`。

> **2026-12-19（ARCH-01 最小修 + v0.275.12 真机复验）**：用户认可根因后只改 mover 消费端：
> `final_name` 以 `parsed.ext` 结尾（忽略大小写）当完整文件名，否则当 `std_name` 交给
> `make_standard_filename` 补标准号/年份/扩展名；保留完整预览名；manager.md 记双语义/规则/
> 源头清理 TODO（未改 router/冲突弹窗写入点）。测试先红（3 failed）后绿（3 passed、相关 56 passed）。
> PR #243 合并 `f712e148`；Release **v0.275.12**（asset 217,251,362 字节，digest
> `sha256:3f2b33…be46c`；exe SHA-256 `be9949c3…7c9e4`）。全新根真机下载 1/1→归档 1，库文件
> `GB 2894-2025 安全色和安全标志.pdf` 48,295,473 字节 hash `d6050c…7746b9`，新库
> `file_index.file_path` 同路径；**ARCH-01 关闭**。旧库 1 个存量错名另记 **ARCH-01-DATA**
> （一次性修复待批，未执行）；未部署生产。详情 `docs/audits/2026-12-19-win-arch01-fix.md`。

> **2026-12-16（六维盘点·性能）**：第三维完成；生产只读副本 277,291,008 字节（2,519 个索引文件、
> 236,199 条公告）＋临时根 2,519 个合成文件。全量对账 p50 0.643s / p95 0.767s，FileScanner
> p50 0.764s，归档对账 p50 0.117s，备份创建 p50 2.339s，恢复 p50 2.268s，备份演练 p50 7.71s；
> 新增阻断 0；PF-01 已修（v0.275.8）：schema v92 FTS5 + 本地源独立并行超时，同一副本
> aggregate p95 0.35s / max_sites=6 0.47s，本地源超时仍返回外部结果；D-62 记录采样哈希口径。
> 未测生产 HTTP/反代/TLS、网络适配器延迟分布、导出/检索与多进程调度。
> 详情见 `docs/audits/2026-12-16-performance.md`。

> **2026-12-16（六维盘点·崩溃恢复）**：第二页完成；真实子进程 os._exit(9) 在归位移动后、状态
> 更新前中断，意图停在 pending、两本账仍指旧源，启动对账只写 orphan 审计、_recover 不处理
> pending → 新增需修 CR-01（P1）。存量 V4-01/03（P0）与 V4-02（P1）仍未关闭；V4-05 已由 0.275.3
> 关闭；234 项相关测试通过；另补备份恢复写回中、retention 删除前、维护 op COMMIT 前三个 OS kill
> 探针（均完整回滚/保留证据）。详情见 docs/audits/2026-12-16-crash-recovery.md，待用户审阅。

> **2026-12-16（六维盘点·安全与并发）**：第一页完成，安全阻断 0、并发新增需修 1（C-01 手动备份创建
> 同秒文件名碰撞：20 并发仅 1 个目标路径；底层备份 20/20 完整）；观察 O-01（G-043 82 条状态路由未登记清单）。
> 422 项相关测试通过；用户已审阅认可，C-01/V4-05 纳入 0.275.3；O-01 补证后维持观察（82 条均有
> admin/会话/白名单/验签或设计内公开，无缺鉴权证据），后续按崩溃恢复→性能→升级回滚→Win 真机。
> 详情与逐条证据见 `docs/audits/2026-12-16-security-concurrency.md` 及 evidence 目录。

> **2026-12-16（0.275.x）**：0.275.0 未发布（main test-backend 失败）；0.275.1 发布后因真实 HTTP 验收发现
> API 批量查询未接本地缓存/聚合公告字段被外部覆盖，修复合入 0.275.2（main run `49599546041` attempt 2 success，
> tag `v0.275.2`，镜像 `sha256:65a14942…`）。docs-only PR #218 的 run `49566244082` 已验证 `docker`/`exe` skipped
> 且 `v0.274.22` digest 未变；docs-only PR #222 的 run `49610140591` 同样 skipped 且 `v0.275.2` digest 未变。
> 副本库已做单公告 apply（2026年第49号，8 行）并用原备份回滚验证。2026-12-16 06:27 已确认用户部署
> 0.275.2（version `201345ba…`）；生产 D1
> dry-run/apply 完成：`2026年第49号` 8 行 expiry 全 2026-11-30、名称清理，reconcile `drift_total=0`；
> apply 后计划视图余 144 公告行/1147 行，按当前 parser 逐行检查 0 行可再改（属 C2 范围外历史表头/页脚噪声）。
> 证据见 `docs/records/2026-12-16-027502-release-evidence.md`。

> **2026-12-15（0.274.22）**：`docker`/`exe` job 增加 `bumped == 'true'` 条件，发版后的文档合并不再重建/覆盖同版本镜像 tag（v2.82）；CI 契约测试同步锁定。

> **2026-12-15（0.274.22）**：P2-24 恢复预检/校验改用 `_schema_version`（生产 `user_version` 恒 0），
> 副本库 apply+rollback 实跑证据入 `docs/records/2026-12-15-p2-24-restore-copy-evidence.md`；
> 周巡检报告 schema 2 新增六项 `guard_checks`（隔离区增长/附件一致性/目录环比/备份年龄/缓存过期/外部终态，
> P2-34），实现与回归见 `pilotstd/monitor/guard_checks.py` / `tests/test_guard_checks_027422.py`。

> **2026-12-15（0.274.22）**：P2-25 生产调度实跑（任务 201198/201200 success）删除
> 4 隔离区文件 + 121 `query_metrics` + 257 `notification_log`，副本二次执行为 0 且无新审计；
> 0.274.22 已发布（main run `49554092100` success、Release 含资产、镜像
> `sha256:5355a9fa…`）并部署；用户独立核实 version/schema 91、drift 0 与六项守护数值。
> 三个 warning 的处置见 `docs/records/2026-12-15-027422-release-evidence.md`。

> **2026-12-14**：v0.274.17 / v0.274.18 均为无效构建，禁止部署；v0.274.19 修复 G-013 判定顺序并拆 GUI job。

> **2026-12-14（0.274.19）**：G-013 改按改动内容优先豁免；GUI 拆 3 job + 120s 超时；v0.274.17/.18 无效。

> **2026-12-14**：233 已修（0.274.20 生产 op dry-run→apply→drift 0）。

> 2026-12-19 注释治理阶段 B B4：`scripts/` 的130条A仅补分支 why 注释，门禁文档已同步；后续另 PR 新增 G-063 意图注释门禁。

> 2026-12-19：Win 收尾同步清理 G-047 i18n 基线 1 条过期豁免（`_announce.py` 旧互斥提示已删除，只减不增）；仓库基线覆盖测试 24 passed。

> **2026-12-20（OBS-08 强制改密安全包，分支 feat/obs08-forced-password-change-20261220）**：后端
> `docker/auth_middleware.py` 对 cookie 会话每个请求实时查 DB `users.must_change_password`：flag=1 仅放行
> `PUT /api/users/password`、`POST /api/logout`、`GET /api/auth/me`，其余受保护 `/api`（GET 与写）返回 403
> `password_change_required`（`message_key=auth.password_change_required`，detail 走 `t()`）；API Key、flag=0
> 普通用户/管理员、公开登录白名单零变化，弱密码与旧密码校验未放宽，改密成功仍清 flag+撤销全部会话，无 schema 变更。
> `/api/auth/me` 返回 DB 的 `must_change_password`。Web store/router 守卫/AppLayout/403 拦截器双保险，新增
> `/change-password` 专用页（旧/新/确认、复用 passwordPolicy、三语、可退出、无跳过），成功后清 store 回登录页提示
> 用新密码重新登录。证据：`docs/audits/2026-12-20-obs08-forced-password-change.md`；后端新增 11 passed、既有鉴权
> 回归 68 passed、i18n/API 回归 87 passed；前端 vitest 174 files / 1518 tests passed（exit 0）；vue-tsc、changed ESLint
> （0 errors）、vite build、ruff、G-010/G-012/G-047/G-055/G-064 通过（未做真实浏览器 E2E、未跑全量后端 pytest、未部署/未合并）。

> **2026-12-20（OBS-08 强制改密：实现已合并 → 已验证）**：PR #261 已合并到 main（merge
> `5b637eb0a1656cc6bd05ee48cc410ecf687fc1a0`，版本 v0.278.0）。在隔离运行时副本
> `C:\Temp\obs08-e2e-runtime-20261220`（独立临时 data/library/logs；未触碰生产 DB）用 Playwright Chromium
> `151.0.7922.34` 对真实 `uvicorn docker.app:app` 跑通端到端 **21/21 断言 PASS**：弱密码登录后先进入
> `/change-password`（无 AppLayout、仅改密/退出两动作），期间 `GET /api/auth/me` 200 且 flag=true、
> 其他受保护 `GET /api/stats` 返回 403 `{code:"password_change_required",message_key:"auth.password_change_required",detail:"为保障账号安全，请先修改密码"}`；
> 表单改密 200（`sessions_revoked=1`）后回 `/login?password_changed=1` 显示重登提示，旧会话 `/api/auth/me` 401；
> 新密码重登 200 flag=false 进入 `/` 主界面（`.layout .topbar` 渲染），`/api/stats` 恢复 200。
> 证据：`docs/audits/evidence/2026-12-20-obs08-e2e/result.json`、4 张截图 `01-login-weak-password-filled.png` /
> `02-forced-password-change-page.png` / `03-login-relogin-notice.png` / `04-main-ui-after-relogin.png` 与脱敏
> `server-access-evidence.md`；脚本 `web/scripts/obs08-e2e-real-browser.mjs`（密码仅经环境变量传入）。OBS-08 标签由
> “实现已合并，端到端待验证”更新为 **已验证**；未部署生产、未跑全量后端 pytest。

> **2026-12-23 T1 Win OCR 修复 CI**：`ci.yml` pip-audit 增 `CVE-2026-137940` 有理由 ignore（Pillow 无修复版/未用 ImageMath）；证据 `.txt` 改 `.md`；详见 gates.md/ci-lessons.md。
> **2026-12-23 法规合规 P3 LLM 接口**：`scripts/check_arch_layers.py::CORE_PACKAGES` 增 `llm`（纯逻辑包 G-057 约束）；`scripts/check_sensitive_endpoint_audit.py::SENSITIVE_ROUTES` 增 `PUT /api/settings`（LLM API Key/OCR/通知敏感设置写入须审计）；`docs/governance/gates.md` 同步；其余门禁语义未改。

> **2026-12-23 法规合规 P3 LLM 接口**：`scripts/check_arch_layers.py::CORE_PACKAGES` 增 `llm`（纯逻辑包 G-057 约束）；`scripts/check_sensitive_endpoint_audit.py::SENSITIVE_ROUTES` 增 `PUT /api/settings`（LLM API Key/OCR/通知敏感设置写入须审计）；`docs/governance/gates.md` 同步；其余门禁语义未改。
> **2026-12-23 法规合规 P4 合规审查 MVP**：`scripts/check_arch_layers.py::CORE_PACKAGES` 增 `compliance`；`scripts/check_sensitive_endpoint_audit.py::SENSITIVE_ROUTES` 增 6 个 `/api/compliance/*` 写端点；`docs/governance/gates.md` 同步；其余门禁语义未改。

> **2026-12-23 法规合规 P3 LLM 接口**：`scripts/check_arch_layers.py::CORE_PACKAGES` 增 `llm`（纯逻辑包 G-057 约束）；`scripts/check_sensitive_endpoint_audit.py::SENSITIVE_ROUTES` 增 `PUT /api/settings`（LLM API Key/OCR/通知敏感设置写入须审计）；`docs/governance/gates.md` 同步；其余门禁语义未改。
> **2026-12-23 法规合规 P4 合规审查 MVP**：`scripts/check_arch_layers.py::CORE_PACKAGES` 增 `compliance`；`scripts/check_sensitive_endpoint_audit.py::SENSITIVE_ROUTES` 增 6 个 `/api/compliance/*` 写端点；`docs/governance/gates.md` 同步；其余门禁语义未改。
> **2026-12-23 法规合规 P5 入口与收尾**：新增 Web `/compliance`、CLI `compliance` 与 3 个 admin 只读 GET；新增 e2e/CLI 证据夹具脚本（`scripts/compliance_e2e_server.py`、`scripts/compliance_cli_evidence.py`，不改门禁脚本逻辑）；`docs/governance/gates.md` 同步；其余门禁未改。

> **2026-12-23 法规合规 P3 LLM 接口**：`scripts/check_arch_layers.py::CORE_PACKAGES` 增 `llm`（纯逻辑包 G-057 约束）；`scripts/check_sensitive_endpoint_audit.py::SENSITIVE_ROUTES` 增 `PUT /api/settings`（LLM API Key/OCR/通知敏感设置写入须审计）；`docs/governance/gates.md` 同步；其余门禁语义未改。
> **2026-12-23 法规合规 P4 合规审查 MVP**：`scripts/check_arch_layers.py::CORE_PACKAGES` 增 `compliance`；`scripts/check_sensitive_endpoint_audit.py::SENSITIVE_ROUTES` 增 6 个 `/api/compliance/*` 写端点；`docs/governance/gates.md` 同步；其余门禁语义未改。
> **2026-12-23 法规合规 P5 入口与收尾**：新增 Web `/compliance`、CLI `compliance` 与 3 个 admin 只读 GET；新增 e2e/CLI 证据夹具脚本（`scripts/compliance_e2e_server.py`、`scripts/compliance_cli_evidence.py`，不改门禁脚本逻辑）；`docs/governance/gates.md` 同步；其余门禁未改。
> **2026-12-23 P5 整合 PR CI 修复**：`retire_ast_whitelist.json` 登记 `pilotstd/llm/cache.py::evict_cache`（仅本地 LLM 缓存损坏项清理，非证据/retention）；`ci.yml` pip-audit 增 `CVE-2026-137940` 有理由 ignore（Pillow 无修复版本、未用 ImageMath，待修复版复查）；证据 `.txt` 改 `.md`；详见 gates.md。
> **2026-12-23 T3 真实 LLM 冒烟（准备）**：新增 `scripts/compliance_llm_real_smoke.py`（临时库/合成 fixture/默认零网络/preflight+mock 自检；不接生产/调度；真实调用 blocked 等用户凭据）与单测；`docs/governance/gates.md` 同步；其余门禁未改。

> **2026-12-27 归档 PDF 数据模型骨架（schema v101）**：`scripts/check_arch_layers.py::CORE_PACKAGES` 增 `archive_pdf`；新迁移 `_migrate_archive_pdf.py`（5 表）；`tests/unit/archive_pdf` 10 passed；文档同步 architecture/core/18/27/testing-baseline；未碰真实库/DB、未做 A/B/OCR/检索。详见 gates.md 同日登记。

> **2026-12-27**：本地 PDF 内联打开端点 `/api/query/local-pdf/{lineage_id}` 加入 check_response_model_coverage.py 文件响应豁免清单（FileResponse）；gates.md 同日登记。


> **2026-12-30 合并后门禁修订**：`.github/workflows/ci.yml` 将 `version` job 显示名标为 `version (release gate)`（发布暂缓期间失败为预期拦截）；`scripts/check_all.sh --guards` 补入 G-064 与入仓合规；证据 `.txt` 定向例外登记于 `.github/scripts/repo_compliance_exceptions.txt`。详见 `docs/governance/gates.md` 2026-12-30 条与 `docs/ci-lessons.md`。

> **2026-12-30 收尾补记**：干净 worktree（含 `D:\PilotStd-main`）跑本地门禁前需 `cd web; pnpm install` 或设 `INTENT_TS_PATH`（G-064/vue-tsc 依赖 TypeScript）；发布准备五件套须一次完整 PR，不拆成逐个“修绿”；临时 PR worktree 已清理。详见 `docs/governance/gates.md` 2026-12-30 条与 backlog「发布准备规划原则」。

> **2026-12-31 阶段三**：`web/pnpm-workspace.yaml` 固化 esbuild 构建授权（pnpm 9/11 兼容）；`.github/workflows/ci.yml` 移除 `Check dead TypeScript exports` 的冗余 `pnpm add -D ts-prune`，保留 `pnpm ts-prune --error`。详见 `docs/governance/gates.md` 2026-12-31 条与 `docs/ci-lessons.md`。

> **2026-12-31 阶段四补充**：`scripts/check_all.sh` 收尾新增 `report_pilotstd_tmp_size`，只读统计 `D:\PilotStd-tmp` 并打印 GB 值（≥10GB 输出 WARNING 提示人工回收；不含删除动作；目录不存在时打印跳过）。详见 `docs/governance/gates.md` 2026-12-31 阶段四补充条与 `docs/ci-lessons.md` 阶段四补充 B/C/D 节。
