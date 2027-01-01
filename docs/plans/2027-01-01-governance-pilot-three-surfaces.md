# 治理承载物试点：回填入口、查询 i18n、系统页入口重复

> 2027-01-01。用 `docs/templates/feature-intake.md` 的真实案例验证“事前/事中/事后 + 总分总”，不另写抽象方案。
> 基线：治理文档合并后 main `6154c89d`（前端原始基线 `4c863fdc`）；生产 `/api/health` 为 v0.284.0（`6d17740d`）、schema 101。生产真实库回填未执行。

## 1. 目标与非目标

- 目标：把“新增功能先判断复用/合并/跨端归属”和“规则在写代码前/中生效”落到入口地图、模板、AGENTS 与领域手册，并用以下三个真实问题检验。
- 非目标：本轮治理文档不写生产库、不改生产、不发布；Web 系统页合并另开代码 PR，以代码合并为完成。

## 2. 案例 A：生产回填执行入口与监控

### 现有能力/入口

| 能力 | Web | Win | 后端/CLI |
|---|---|---|---|
| 历史 PDF 全文回填 | 无按钮/页面/API | 无专属页面；打包 CLI 可用 | 顶层 CLI `archive-pdf-backfill`；`pilotstd/archive_pdf/b_backfill.py` |
| 回填后可观测的覆盖度 | `GET /api/query/aggregate` → `stats.local_pdf_coverage`（管理员认证） | 本地聚合页同口径 | 总/已索引/未索引 PDF、页/字符、作业状态计数 |
| 维护操作框架 | `/monitor/tasks` → “维护操作”标签（原设置系统页入口已移除） | 无 | `/api/maintenance/ops`，dry-run/plan_token/apply/备份/审计/任务历史 |
| 手动触发后台任务框架 | `/monitor/tasks` → “任务队列”标签（原设置系统页入口已移除） | 任务中心 | `/api/tasks`；Win 本地任务队列 |

### 入口决策

- [x] 复用现有入口；本轮不新开回填页面。
- 生产回填是长时、可断点续跑、需人工空闲窗口的操作，当前代码没有 Web 按钮/API；用服务器侧 CLI 执行。
- Web/Win 端若未来提供回填入口，接入“运行与维护”的任务/维护操作框架，并更新入口地图；不在设置页新增自留地。
- 监控边界：现有覆盖率 API 只能读阶段性汇总（需要管理员认证），不是回填游标/失败页/退出码接口；完整监控依赖 CLI 的 `--state-file`、`--report` 与服务器日志。

### 验收（操作者执行路径）

- 前置：生产健康检查为 v0.284.0、schema 101；先备份 DB。
- 预检：`archive-pdf-backfill --dry-run --report <脱敏报告>`。
- 执行：空闲窗口运行默认 batch 10 / 0.5s，落 state/report；同参数复跑续跑；回滚用运行前 DB 备份。
- 我方可观测：由操作者提供 report/state/log；如提供管理员会话，可通过只读覆盖度接口核对索引前后变化。未获得执行通道与认证前不宣称已监控或已回填。

## 3. 案例 B：查询 Tab 的 `use announcement match`

### 事实

- 生产 v0.284.0 的 `web/src/locales/zh-CN.json` 只有 `settings.query.query_interval`、`use_cache`，没有 `use_announcement_match`；截图中的标签由通用渲染器按 key 末段兜底显示。
- main 的 `PR #284`（`4c863fdc`）已补三语 `settings.query.use_announcement_match`、帮助、占位约定与三语 key 覆盖测试；但生产仍运行 v0.284.0，因此截图不会自动变化。

### 入口/规范决策

- [x] 升级现有 Schema 文案链路，不新增页面。
- 事中规则：新增 Schema 字段与三语 key 同一提交；后端 `help_text/placeholder/options.label` 只作结构元数据/兜底，不当翻译层。
- 事后验证：`tests/test_settings_e2e_consistency.py` 的三语键覆盖；发布后再用生产界面复核。
- 范围扩展：Win、通知、CLI/API 的可见文案单独按各自语言包核对，不能因 Web 修复就宣称全端完成。

## 4. 案例 C：设置 → 系统的四个入口

### 改造前现状（代码核对）

- 设置 → 系统 → “后台任务调度”实际是 `TaskManager`：`/api/tasks` 任务队列 + `/api/tasks/runs` 管道历史；名称像调度器但不是。
- `/scheduler`（`SchedulerStatus`）展示 APScheduler 已注册任务、下次运行、运行/停止。
- `/monitor/tasks`（`MonitorTasksView`）展示定时任务健康、最近执行历史（`/api/monitor/task-health`、`/api/monitor/task-runs`）和管道链路（`/api/monitor/pipeline-runs`）。
- 设置 → 系统 → “维护操作”（`MaintenanceOpsCard`）是受控操作执行面（dry-run→plan_token→备份→审计→apply），与监控不同类，但属于运行维护，不属于设置。
- 真实重复：`SchedulerStatus` 与 `MonitorTasksView` 对定时任务集合部分重叠；`TaskManager` 的“管道历史”与 `MonitorTasksView` 的链路区块对管道运行重叠。“维护操作”不是重复，是放错位置。

### 入口决策

- [x] 以现有 `/monitor/tasks` 为主入口，升级为“运行与维护”页：调度 / 任务健康 / 任务队列与管道历史 / 维护操作。
- [x] 合并：`/scheduler` 旧入口降级为跳转到调度标签；设置系统页移除“后台任务调度”“维护操作”两块；缓存管理暂留。
- [x] 保留 `/task` 为任务发起页；它是发起与跟踪，不是调度器/队列监控，不混入。
- [x] Win 侧当前没有对应调度器/监控/维护界面；本轮不新增 Win 对话框，在入口地图登记缺口，后续若补必须复用 Win 任务中心/本地任务框架。

### 验收

- Web 路由：`/monitor/tasks` 唯一主入口；旧 `/scheduler` 可达且落到调度标签；设置系统页不再显示两块重复入口。
- 真实 API：调度状态、任务健康、任务队列/管道、维护操作仍在原 API 上工作，不改变权限/审计/备份语义。
- 测试：前端路由/设置页/系统页/TaskManager 相关测试更新；本地门禁与 PR CI。
- 回滚：回退前端与路由改动即可恢复旧入口；无 schema/后端 API 变更。

### 实施结果（本代码 PR）

- 已实施：`/monitor/tasks` 改为“运行与维护”页，内有调度/任务健康/任务队列/维护操作标签；`/scheduler` 旧地址兼容跳转；设置 → 系统只保留缓存管理；`TaskManager` 只保留任务队列，管道历史统一由任务健康页的链路区块展示。
- 没有新增页面，也没有改后端 API/权限/审计/备份语义；复用现有四个后端接口与三个子组件。
- 验证：受影响前端测试 9 文件 **63 passed**；`vue-tsc` exit 0；ESLint 0 error；本地完整门禁 `check_all.sh --fast --guards --ci` exit 0。
- 未做：回填 Web 按钮/任务化入口（仍按案例 A 的结论保留 CLI；若要做，接入运行与维护框架）；Win 侧未改，入口地图已登记缺失。

## 5. 本轮治理承载物更新

- 总则：`AGENTS.md` 增加“总—分—总”使用方式、事前模板入口、任务路线路由、收口问题。
- 事前：`docs/templates/feature-intake.md`、`docs/reference/ui-surface-map.md`。
- 事中：沿用 `docs/reference/coding-standards.md`（含 i18n）、`ui-components.md`、`ui-system.md` 并补跨端与入口复用判据。
- 事后：现有门禁/CI 作为安全网；门禁失败先归因到承载物，再决定是否加规则。
- 反馈：本试点记录作为后续复盘模板；系统页合并与回填 Web 化（如做）在代码 PR 中继续更新。

## 6. 结论与待办

- 治理重构不是“再写一份规则文档”，而是改三个入口：写之前先填 `feature-intake` 并查入口地图；写之中按领域手册复用共享能力；写之后保留门禁并从失败反推承载物。
- 本轮代码实施项：Web 设置系统页/调度器/任务监控/后台任务/维护操作的入口合并。
- 未清项、触发条件和持续执行约束见 [治理开放项台账](2027-01-01-governance-open-items.md)；每批收口读该页，不能把“后面再看”当处理。
- 仍待用户：生产执行通道（SSH/远程执行方式或由用户在服务器执行）、管理员只读认证（用于覆盖度监控）、回填时间窗口。
