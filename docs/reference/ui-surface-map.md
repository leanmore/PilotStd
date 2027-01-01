# Web 与 Win 能力/入口地图

> 2027-01-01 建立。用途：新增页面、卡片、对话框之前，先确认同一能力是否已有主入口，避免每个功能在两端各圈一块自留地。
> 这是**入口归属图**，不是实现细节文档；实际路由/组件/API 变更时同步更新本页。

## 使用规则

1. 先查本图，再查代码；新增入口必须在“入口决策”中写清复用、升级、合并或新开。
2. 每个能力有一个**主入口**；其他入口若保留，只能做跳转、只读摘要或明确的历史兼容，不复制实现。
3. **设置只放配置与偏好**；运行状态、任务队列、执行历史、受控维护操作属于“运行与维护”，不要继续塞进设置页。
4. Web 与 Win 的能力不要求强行同名同形，但必须在本图登记；没有对端入口时标“缺失/仅本端”，不能假装已对齐。
5. 新入口完成后回写本图；删除或合并入口时同步写明旧路径的兼容方式。

## 能力/入口清单（2027-01-01）

| 能力 | Web 主入口 | Win 主入口 | 后端/数据 | 现状与归属 |
|---|---|---|---|---|
| 首页/概览 | `/`（`HomeView`） | 主窗口、首页仪表盘（`HomeDashboardDialog`） | 本地统计/聚合 | 两端各有平台首页，不是重复页面 |
| 聚合搜索（含本机 PDF 正文） | `/aggregate`（`AggregateSearchView`） | 聚合搜索对话框（`AggregateSearchDialog`、`aggregate_search*.py`） | `/api/query/aggregate`、`local_pdf_coverage`、Win 本地库 | 两端业务入口；覆盖率/索引状态可观测 |
| 发起查询→下载→整理→归档流水线 | `/task`（`TaskView`） | Win 主窗口任务操作（扫描/查询/下载/整理/归档） | 流水线运行表、任务队列 | Web 是**发起与跟踪**页，不是调度器状态页 |
| 整理/文件规范化 | `/organize`（`OrganizeView`） | Win 主窗口整理/规范化操作；`rules_page.py` 是网站规则，不等价 | 本地整理规则/文件操作 | 未发现 Win 独立整理页；不要用网站规则页冒充整理能力 |
| 待处理/待确认 | `/pending`（`PendingView`） | 工具菜单待确认查询（CSV → `PendingQueryDialog`）；无与 Web 列表等价的常驻页 | `pending_lookup` 等本地/服务数据 | 两端形态不同，均登记；不得误当重复页 |
| 收藏 | `/favorites`（`FavoritesView`） | 公告中心内本机收藏，无独立收藏页 | 本机收藏表 | 两端能力存在，Win 无独立页 |
| 后台任务队列（逐项进度、重试/取消） | `/monitor/tasks` → “任务队列”标签（`TaskManager`） | 任务中心（`TaskCenterDialog` / `TaskPage`）；本地 `pilotstd.task.queue` | Web `/api/tasks`；Win 本地任务队列 | 唯一 Web 主入口已迁入运行与维护；Win 无对应后端队列界面 |
| 批处理管道历史 | `/monitor/tasks` → “任务健康”标签内链路区块（`PipelineRunsPanel`） | 任务中心内相关历史（以本地任务为准） | `/api/monitor/pipeline-runs`；单次运行详情 `/api/tasks/runs/{run_id}` | 只保留一处 Web 列表；`TaskManager` 不再展示管道历史 |
| 调度器（已注册定时任务、下次运行） | `/monitor/tasks?tab=schedule`（嵌入 `SchedulerStatus`） | 平台边界：不提供（Win 为本地独立应用，无服务端连接/管理员认证）；本地对应：任务中心/本地 TaskScheduler | `/api/scheduler/status` | 与任务监控的健康视图重叠；已并入运行与维护页；旧 `/scheduler` 兼容跳转；GOV-05 已决策不在 Win 复制服务端运维面 |
| 任务健康/执行历史 | `/monitor/tasks`（`MonitorTasksView`） | 平台边界：不提供；本地任务中心展示本地任务历史 | `/api/monitor/task-health`、`/api/monitor/task-runs` | 定时任务健康的主视图；本轮成为“运行与维护”唯一主入口 |
| 受控维护操作（干跑→计划令牌→备份→审计→执行） | `/monitor/tasks?tab=maintenance`（`MaintenanceOpsCard`、`CacheMaintenance`） | 平台边界：不提供；Win 本地备份/清理在工具菜单与备份对话框 | `/api/maintenance/ops`、`maintenance_ops` | 是**操作执行面**，不是监控；已并入运行与维护页，不再留在设置 |
| 缓存容量配置（上限 50/100/200 MB） | 设置 → 系统 → “缓存管理”（`CacheConfig`） | 未见对应 Win 设置页入口 | `GET/PUT /api/cache/config` | 设置只放配置与偏好；容量上限保留在设置 |
| 缓存维护（使用量/状态/明细/立即清理） | `/monitor/tasks?tab=maintenance`（`CacheMaintenance`，与 `MaintenanceOpsCard` 并列） | 未发现 Win 对应入口 | `GET /api/cache/stats`、`POST /api/cache/cleanup`（admin + `CACHE_CLEANUP` 审计） | 运行状态与受控操作归运行与维护；清理不再留在设置页 |
| 定时任务/文件监控配置 | 设置 → 定时任务（`SettingsTabSchedule`、`FileMonitor`） | Win 设置对话框对应项 | `/api/settings`、任务调度配置 | 配置类，留在设置 |
| 设置 | `/settings`（`SettingsView`） | `SettingsDialog` | `/api/settings`、用户偏好 | 两端配置入口；本轮只调整 Web 系统页内容 |
| 质量检查 | `/quality`（`QualityView`） | 未发现 Win 专属页面 | 质量检查接口 | 仅 Web 入口；不假装 Win 对齐 |
| 系统资源 | `/resources`（`SystemResources`） | 首页仪表盘摘要；未发现独立资源页 | 系统资源接口 | 两端观测形态不同 |
| 登录/注册/修改密码 | `/login`、`/register`、`/change-password` | Win 本地应用无 Web 账户体系 | 认证 API | 平台差异，不是重复 |
| 公告 | `/announce`（`AnnounceView`） | 公告中心（`AnnouncementCenterDialog`） | `/api/announce*` | 两端主入口 |
| 通知日志 | `/notification-logs`（`NotificationLogsView`） | 通知日志对话框（`NotificationLogDialog`） | `/api/notification/logs` | 两端主入口 |
| 标准状态 | `/standards-status`（`StandardsStatusView`） | 标准状态对话框（`StandardStatusDialog`） | `/api/standards*`、`/api/stats` | 两端主入口 |
| 备份/恢复 | `/backup`（`BackupView`） | 备份管理对话框（`BackupManagerDialog`） | `/api/backup/*` | 两端主入口；生产写操作仍按窗口/权限 |
| 查询历史 | `/query-history`（`QueryHistory`） | 查询历史对话框（`QueryHistoryDialog`） | `/api` 历史接口/本地表 | 两端主入口 |
| 下载队列 | `/download-queue`（`DownloadQueue`） | 下载队列对话框（`DownloadQueueDialog`） | `/api` 下载队列接口/本地队列 | 两端主入口 |
| 合规审查 | `/compliance`（`ComplianceView`） | 当前无 Win 专属界面（边界已记录） | `/api/compliance/*` | 仅 Web 入口，不假装 Win 对齐 |
| 导入下载 | `/download/import`（`DownloadImport`） | Win 主窗口导入项目能力 | 下载导入接口/本地逻辑 | 平台入口形态不同，按能力登记 |
| 历史 PDF 全文回填 | Web 主入口：`/monitor/tasks?tab=maintenance`（运行与维护 → 维护操作，`ArchivePdfBackfillCard`）：覆盖率/运行状态/断点与报告摘要 + 只读候选检查 + 二次确认后台启动/请求停止；`archive-pdf-backfill` CLI 保留 | 无 Win 页面；打包 CLI 可用同一命令 | `/api/maintenance/archive-pdf-backfill/*`（admin + CSRF + 审计）、`b_web_backfill`/`b_web_summary`、`b_backfill`、`archive_pdf_*` 表、`/api/query/aggregate` 的覆盖率只读字段 | 复用运行与维护页，不新开页面/路由；后台单飞仅当前单 uvicorn 进程内，停止在文件边界生效并保留断点；不执行生产回填 |

## 本轮入口改造（2027-01-01 已实施，以代码合并为完成）

- `/monitor/tasks` 是“运行与维护”唯一主入口，内含调度、任务健康、任务队列/管道历史、维护操作（含缓存维护）；侧栏“调度器”独立入口和设置系统页中的“后台任务调度”“维护操作”两块已移除。
- 设置 → 系统仅保留缓存容量配置（`CacheConfig`）；缓存使用量/状态/明细与立即清理已归运行与维护 → 维护操作（`CacheMaintenance`），设置页不再承担任务队列/维护执行/缓存统计与清理。
- `/scheduler` 保留为旧地址兼容跳转到运行与维护页的调度标签，避免书签失效。
- `TaskManager` 只保留任务队列；管道历史统一由“任务健康”里的链路区块展示，避免两套历史表。
- 历史 PDF 回填 Web 控制（GOV-06，2027-01-01）挂在同一“维护操作”标签：与 `MaintenanceOpsCard`、`CacheMaintenance` 并列，不新开页面/路由/侧栏项；状态/候选检查/启动/停止受 admin + CSRF 约束，启动写审计，运行期间轮询状态。
- Win 端没有对应的“调度器/任务监控/受控维护”界面；GOV-05 已决策为**平台边界**：Win 是本地独立应用，服务端运维面只在 Web；本地对应为任务中心/本地 TaskScheduler、备份/清理（见工具菜单）。若未来要 Win 远程运维，须另立“远程连接 + 管理员认证”新能力 intake，不在本轮伪造对齐。

## 生产回填的当前结论

- 执行入口：Web 管理员在“运行与维护 → 维护操作”的 `ArchivePdfBackfillCard` 先检查候选，再经二次确认后台启动（默认从断点续跑、单飞；可请求停止）；服务器侧 `archive-pdf-backfill` CLI 保留且语义不变；Win 仍无专属页面。
- 进度观察：Web 状态卡片与 `GET /api/maintenance/archive-pdf-backfill/status`（admin）提供覆盖率、运行状态、state/report 脱敏摘要；现有 `GET /api/query/aggregate` 的 `stats.local_pdf_coverage` 仍可读总/已索引/未索引 PDF、页/字符和作业状态计数。两者都不是完整回填游标/逐项明细接口。
- 边界：完整断点/失败页/退出码仍需要看 CLI 的 `--state-file`、`--report` 或服务器日志（Web 摘要只含计数/状态/时间，不含路径/items/PDF 正文）；Web 单飞只保证当前单 uvicorn 进程内不双跑，多 worker/多副本或 Web 与 CLI 同时运行不互斥；运行期间不要另起 CLI 回填同一 DB。生产回填仍未执行。
