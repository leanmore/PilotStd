# 任务包分析：手动备份演练通知缺失（fix/manual-drill-notify）

> 执行 lane：`fix/manual-drill-notify`（worktree `C:\Temp\wt-mdrill`，基线 `origin/main=0.246.1`）。
> 目标版本 0.247.0。本文件按 `AGENTS.md` §0.0 六项产出分析，并记录根因复核证据
> （结论与派单假设不一致，见 §7）。

## 1. 问题归属

| # | 问题 | 归属模块 / 目录 / 端点 |
|---|---|---|
| 1 | 手动触发备份可恢复性演练后**无任何通知行**，无法验收「校验未通过应为 error」 | `docker/api/maintenance.py::run_backup_drill_now` → `POST /api/maintenance/backup-drill/run`；通知构建器 `pilotstd/core/notification/_builders_backup_drill.py`（0.246 已正确） |
| 2 | 同类取用写法排查：手动维护端点如何拿 `notification_mgr` | `docker/api/` 全目录 |

## 2. 类别聚合

- **类 A：手动操作取通知管理器的方式脆弱/可能静默 None。**类内潜在同类：
  - `docker/api/maintenance.py`（演练端点）——唯一使用 `getattr(mgr, "notification_mgr", None)` 的 API 文件；
  - `docker/auth.py`（登录失败安全告警，非 `docker/api/` 面，本 lane 不改，仅登记）；
  - `docker/api/announce.py` / `favorites.py` / `system.py` 使用 `mgr.notification_mgr` 直接属性，依赖门面代理，本次实测可解析，但属同一条"依赖门面代理"的隐式契约。
- **类 B：手动维护端点的通知语义（是否该发）**——`POST /api/monitor/data-reconcile/run` 产品明确静默（docstring 写明"避免噪声"）；
  `POST /api/backup/create` 仅有审计、无通知事件，属产品既有口径（定时 `auto_backup` 才有通知），不在本缺陷类内。

## 3. 改动面与依赖

| 文件 | 改动 | 依赖/冲突点 |
|---|---|---|
| `docker/api/maintenance.py` | 新增 `resolve_notification_mgr(mgr)`；演练端点改用之 | 唯一写点，无并行冲突 |
| `tests/test_api_backup_drill.py` | 解析函数 3 类形态 + 手动端点通知接线用例 | 与 `test_backup_drill.py` 共享夹具无冲突 |
| `tests/test_backup_drill.py` | 手动/定时通知载荷一致性 + 真实 `NotificationManager` 落 `error` 行端到端 | 复用本文件既有 `_make_backup` / `_run` 夹具 |
| `docs/plans/`（本文件）、`docs/architecture/modules/maintenance.md`、`docs/onboarding/27-implementation-log.md` | 分析、链路说明、实施记录 | G-031 不映射 `docker/api/`，仍按 AGENTS 回写 |
| `VERSION`、`pilotstd/__init__.py`、`CHANGELOG.md` | 0.247.0 | 版本三要素一致（CI `version` job） |

## 4. 并行/串行判定

单文件代码改动（`maintenance.py`）+ 两处测试 + 文档 + 版本，全部在**同一条关键路径**上；
无收益的并行拆分，串行执行（本 lane 单人独占 worktree）。

## 5. 验收方式（每条可量化）

| # | 验收项 | 判据 |
|---|---|---|
| 1 | 手动失败演练必须发通知 | API 层用例：`notification_mgr` 解析自 `_core` 兜底，`send_event("auto_backup", payload)` 被调用且 `payload.mode=drill`、`payload.success=False` |
| 2 | 级别口径 | 构建器：`success=False` → `level=error`；`success=True` → `info`（沿用 0.246 `TestAutoBackupLevelMatrix`） |
| 3 | 手动/定时一致 | 同一失败备份分别以 `trigger=manual` / `trigger=scheduled` 调用，`send_event` 载荷逐字段相等 |
| 4 | 端到端落库 | 临时库 + 真实 `NotificationManager`：`notification_log` 出现 `event_type=auto_backup` 且 `level=error` 的行 |
| 5 | 门禁 | G-013（fix 带测试）、G-047（无新增中文硬编码字符串）、G-052（文档 API 路径真实）、`check_all --fast --guards --local` 与 `--ci` 全绿 |

## 6. 门禁与约束预检

- **G-010**：`docker/api/maintenance.py` 当前 317 有效行，新增约 20 行 → 仍在 400 警告档以下。
- **G-013**：`fix(maintenance)` 必须带测试 → 本批同 commit 新增测试。
- **G-031**：`docker/api/` 不在 `DOC_SYNC_MAP` / `DOC_COVERAGE_MAP` 内，不触发阻断；仍按 AGENTS 回写
  `docs/architecture/modules/maintenance.md` 与 `27`。
- **G-047**：新增仅英文/中文 docstring（G-047 跳过 docstring）与无新增中文业务字面量日志。
- **G-052**：文档新增 `/api/maintenance/backup-drill/run`（真实路由）。不新增写死计数声明。
- **G-033/ADR**：不新增架构决策（防御性收敛取用口径），无需 ADR。
- **能力矩阵**：未改 `pilotstd/core/` 与门禁脚本；`docker/api/` 变更按 AGENTS §七复核
  `generate_capabilities.py`（该生成器的规则表未覆盖 `docker/api/maintenance.py`，重生成应无 diff）。
- **硬约束**：不改 `pilotstd/core/notification/`（0.246 构建器已正确）、不改 `.github/`、不改 web；
  测试只用临时库，不碰生产库。

## 7. 根因复核（重要：与派单假设不一致）

派单假设：`getattr(mgr, "notification_mgr", None)` 因「门面没有同名属性」拿到 None。
**HEAD（= v0.246.1）实测不成立**，证据：

1. `pilotstd/manager/facade/_base.py:46-50` 的 `_CORE_PROXY_WHITELIST` 显式含 `notification_mgr`；
   `BaseFacade.__getattr__`（同文件 72-76）把它代理到 `self._core.notification_mgr`。
2. 构造 `StandardManager.__new__` + `SimpleNamespace` 核心实测：
   `facade.notification_mgr` 与 `getattr(facade, "notification_mgr", None)` 均返回真实对象（非 None）。
3. 既有用例 `tests/test_api_backup_drill.py::test_admin_runs_and_audits` 已断言
   `captured["notification_mgr"] is mgr.notification_mgr`，改动前即通过。
4. 真实 `NotificationManager` + 临时库实测：`send_event("auto_backup", {mode:"drill",success:False})`
   会落 `notification_log`（`level=error`）——链路本身在 HEAD 是通的。

因此本批定位为**防御性加固 + 回归锁定**：把「手动维护端点如何取通知管理器」收敛为唯一解析函数
（公开属性 → `_core` → None），并在 API 层与真实通知管理器两层补测试，防止门面重构或替身形态
再次造成"静默 None ⇒ 无通知行"。**生产症状的剩余可能原因**（需生产日志/配置核对，不在本 lane 可闭环）：
通知事件被聚合窗口延迟、`notification_log` 查询时机、部署镜像与 tag 不一致等；
建议核对 API 启动日志中是否有"备份演练结果通知发送失败"告警行。
