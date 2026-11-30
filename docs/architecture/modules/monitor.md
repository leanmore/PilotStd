# 模块文档：监控与任务可观测性（Monitor）

| 属性 | 值 |
|------|-----|
| 模块路径 | `pilotstd/monitor/` |
| 职责 | 文件系统监控（`/inbox` 自动扫描归档）与后台任务执行健康度（停滞检测） |
| 入口 | `pilotstd/monitor/__init__.py`、`docker/api/monitor.py`、`docker/scheduler.py` |
| 状态 | 活跃 |

## 模块构成

| 文件 | 职责 |
|------|------|
| `config.py` | 文件监控配置与当日统计（配置存 `cache_config`，统计按天落 `monitor_stats`） |
| `scheduler.py` | 基于 watchdog 的文件监控调度器（外部调用入口 `FileMonitorScheduler`） |
| `handler.py` | 监控事件处理（去抖、去重、归档触发） |
| `task_health.py` | 后台任务健康度与停滞检测（**纯函数、只读**；2026-11-29 新增） |
| `data_reconcile.py` | 数据完整性周巡检编排（四组八项对账 + 库体积体检 + 单条汇总告警；默认零业务写入） |
| `reconcile_checks.py` | 对账检查组实现（只读 SELECT + 文件系统探测；2026-11-30 组 4b 口径对齐 matcher） |
| `data_repair.py` | 数据完整性漂移修复核心（干跑计划 + 单事务应用 + 同事务域审计；0.236.0 从离线脚本抽出） |
| `data_repair_match.py` | 修复候选匹配（索引/存活公告行唯一候选判定；0.236.0 为守 G-010 从 `data_repair.py` 拆出） |
| `maintenance_ops.py` | 受控维护操作框架（op 注册表 + 干跑计划令牌 + 单飞锁 + 自动备份 + 审计 + 观测；0.236.0 首批 `data_repair`） |
| `db_health.py` | SQLite 体积/留存体检与手动 `VACUUM` 守卫（不进 cron） |

> 执行历史的**写入链路**在 `pilotstd/core/task_status.py` / `task_history.py`，
> 本模块只负责「读历史 → 算健康度」，不修改任务执行状态。

## 数据完整性周巡检（2026-11-29 起，v0.234.0 口径修正）

- 四组关系：`file_index` ↔ 磁盘；`pending_lookup` ↔ `file_index`；`favorite_downloads` ↔ 终态；
  `announcement_record` ↔ `file_index`（近期 `matched=1` 窗口）。只报告漂移，不删/不改业务数据；
  `fix_safe`（默认关）只把"文件已丢失"的 pending 行标 `reason='file_missing'`。
- 报告落 `cache_config` 状态键 `monitor_state.data_reconcile_report`，按周 cron `data_reconcile`
  （默认周日 03:00）执行；有漂移/超阈值发一条 `data_reconcile_alert` 汇总。
- **组 4b 口径（v0.234.0）**：对齐写入 `matched=1` 的 `announcement/matcher.py`
  （代号归一 + 编号；含 `superseded_by` 被代替号回退；`part`/`year` 不参与）。`matched=1` 语义是
  "同代号同编号的标准在索引里有"，不承诺公告那一版/那个分部已入库——分部命名差异与新版未下载不是
  数据不一致（2026-11-30 生产 450 处 → 1 处）。
- **离线修复**：`scripts/ops/data_reconcile_repair.py` 默认干跑（`--apply` 需 `--yes`，单事务 + 审计 +
  幂等，只改指到已存在对象；公告类 only-observe）。取证与处置见
  `docs/ops/2026-11-30-data-integrity-remediation.md`。
- API：`GET /api/monitor/data-reconcile/report`（只读）、`POST /api/monitor/data-reconcile/run`
  （admin + 审计）、`GET /api/monitor/db-health`、`POST /api/monitor/db-health/vacuum`（admin + 守卫 + 审计）。

## 受控维护操作（2026-11-30 起，v0.236.0）

周巡检只报告、离线脚本只能在容器内跑；**远程 apply** 走受控维护操作框架：

- 契约：`pilotstd/monitor/maintenance_ops.py::MaintenanceOp`（op_id / 风险 / 是否写库 /
  是否需备份 / 是否支持干跑 / 超时），本批只注册 `data_repair`（核心实现
  `pilotstd/monitor/data_repair.py`，与 `scripts/ops/data_reconcile_repair.py` 同源）；
- 安全包络：admin + CSRF、**干跑计划令牌**（`plan_hash` 绑定 + 600s TTL + 一次性）、
  apply 前重算计划比对哈希、单飞锁、apply 前自动备份、包络审计 + 同事务域审计、
  `task_execution_history` 观测；错误码 401/403/404/409/422 语义见模块文档；
- API：`GET /api/maintenance/ops`、`POST /api/maintenance/ops/{op_id}/dry-run`、
  `POST /api/maintenance/ops/{op_id}/apply`（admin；写端点 G-051）+ 前端「设置 → 系统管理 →
  维护操作」卡片；
- 完整契约/流程/回滚手册：`docs/architecture/modules/maintenance.md`、
  `docs/ops/2026-11-30-maintenance-ops-runbook.md`。

## 任务可观测性

### 记录来源

`docker/scheduler.py::register_job_func()` 为调度器注册表内全部任务包一层观测装饰器，
把每次执行写入数据表 `task_execution_history`：

- 普通任务：`capture_task_error`（记录 + 失败通知）；
- `validity_check` / `auto_backup`：`observe_task_error`（只记录，沿用各自的异常/通知链路）；
- 手动立即执行入口（如备份可恢复性演练）：`observe_task_run(..., trigger="manual")`。

记录字段：任务 id、触发方式（`cron` / `manual` / `startup`）、开始/结束时间、耗时、结果
（`success` / `error` / `skipped`）、错误摘要（≤1000 字符）。失败在 DB 中沿用历史值 `error`，
读取侧统一归一为 `failed`，保证老调用方与老记录兼容。

### 停滞判定（`task_health.py`）

```
预期周期 ← APScheduler 触发器真实周期（IntervalTrigger.interval / CronTrigger 采样）
         ← 推导失败回退静态默认表
锚点     ← 最近一次成功结束时间（无成功记录时退化为最近一次执行）
超期     ← now - 锚点 > 预期周期 × 1.5
停滞     ← 超期 或 连续失败 ≥ 3 次
从未执行 ← 任务在注册表内但没有任何执行记录
```

输出每任务：最近状态、成功率、连续失败数、平均耗时、下次执行时间、停滞标记与原因码。
判定**只报告不重启**；多进程部署时没有调度器快照的 worker 把任务标为 `registered=false`，
既不误报停滞，也不隐藏历史记录。

## 只读 API

| 端点 | 说明 |
|------|------|
| `GET /api/monitor/task-runs?task_id=&limit=&offset=` | 执行历史分页（`limit` 1~100、默认 20，`offset` ≥0）；item 同时含原始 `status` 与归一 `result` |
| `GET /api/monitor/task-health` | 每任务健康摘要与停滞原因；响应含 `overdue_factor` / `failure_threshold` / `window_days` |

两者均沿用监控路由既有的 admin 鉴权，只读无副作用、不写审计、不触发任务。

## 前端面板

`/monitor/tasks`（`web/src/views/MonitorTasksView.vue`，仅管理员）：

- 任务列表：任务名（三语）、最近结果、最近执行时间、平均耗时、成功率、连续失败、停滞徽标、原因、下次执行；
- **任务名展示规则**：主字段显示三语任务名（唯一映射表 `web/src/config/taskLabels.ts::TASK_LABEL_KEYS`
  → 语言包 `task_name.*`），副行小字与 `title` 悬浮保留原始 task id 供日志/API 排障；
  未登记的新 id 回退原 id 显示，不出现空白单元格（新增任务须同批补映射与三语文案）；
- 展开行：按需拉取该任务最近 5 次执行记录（触发方式 / 开始 / 结束 / 耗时 / 结果 / 错误摘要）；
- 三语文案（`monitor_tasks.*`），使用 App* 设计系统组件与 `AppLoading` / `AppToast`；
- 与 `/scheduler`（调度器运行态）互补：前者回答「任务健康吗」，后者回答「任务排在哪」。

## 容量与边界

- 执行历史清理沿用 30 天 + 每任务 2000 条上限，高频任务（每分钟）约保留 33 小时；
- 本模块无写端点：不提供手动执行/重启/清理历史操作；历史清理由调度器节流自动完成；
- 记录写入失败只记日志，不影响任务本身；通知与执行记录解耦，避免重复上报。

## 契约测试

- `tests/test_monitor_task_runs.py`：v78 迁移与历史回填、成功/异常/跳过/手动记录、
  停滞规则（超期/连续失败/从未执行/窗口过滤）、API 分页与鉴权；
- `web/src/views/MonitorTasksView.test.ts` + `web/src/api/monitorTasks.test.ts`：面板渲染、
  展开加载、三语切换、失败提示与 API 契约；
- 既有回归：`tests/test_monitor*.py`、`tests/test_scheduler*.py`、`tests/test_task_history.py`。
