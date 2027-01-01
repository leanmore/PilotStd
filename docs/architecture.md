# 架构决策记录

## Handler 组合模式（2026-07-11）

### 背景

项目早期大量使用 Mixin 混入类来实现代码复用，导致：
- **多重继承链复杂**：`MainWindow` 继承 28 个 Mixin，MRO 难以追踪
- **隐式依赖**：Mixin 之间通过 `self` 隐式调用对方方法，耦合度高
- **测试困难**：混入类无法独立测试，必须创建完整继承链实例
- **命名冲突**：多个 Mixin 定义同名方法，MRO 决定谁生效，行为不透明

### 决策

全面消除 Mixin 多重继承，改用 **Handler 组合模式**：

```
旧：class MainWindow(MixinA, MixinB, MixinC, QMainWindow):
         def setup(self):
             self.do_stuff()  # 来自哪个 Mixin？

新：class MainWindow(QMainWindow):
        def __init__(self):
            self._handler_a = HandlerA(...)
            self._handler_b = HandlerB(...)

        def setup(self):
            self._handler_a.do_stuff()
            self._handler_b.do_stuff()
```

Handler 通过构造函数显式注入依赖，所有方法通过 `self._handler` 调用，不存在 MRO 歧义。

### 范围

> **历史快照（2026-07-11），勿当现值**：当前数量见 ADR-010 与模块文档；本表仅记录当时口径。

| 模块 | 原 Mixin 数 | 新 Handler 数 | 文件 |
|------|------------|--------------|------|
| `manager/facade/` | 7 | 7 | `manager/facade/_*.py` |
| `query/engine/` | 6 | 6 | `query/engine/_*.py` |
| `scan/parser/` | 1 | 5 | `scan/parser/_*_handler.py` |
| `ui/` | 28 | 14 | `ui/core/handlers/_*.py` |
| **合计** | **42** | **32** | — |

### 无 Mixin 例外

唯一保留 `_WindowLifecycleMixin`（Qt 硬约束，见 [ADR-010](adr/ADR-010-mixin-refactor.md)）；其余模块均为组合模式。

### 验收标准

- Mypy 零错误
- Ruff 零错误
- 后端测试 763 passed，0 failed
- 相对导入 619 有效，0 失效

### 参考

- [Composition over inheritance](https://en.wikipedia.org/wiki/Composition_over_inheritance)
- [Mixin 的反模式讨论](https://www.artima.com/articles/mixins-and-traits)

---

## Handler 层治理策略（2026-07-16）

> **完整决策记录**：[ADR-002](adr/ADR-002-handler-governance.md) — Handler 层混合策略治理

混合策略 D：Top 3 高流量 Handler 全量重构 + P5 高密度 Handler 纯逻辑提取 + 剩余 12 个 Handler E2E 兜底。

核心原则：Engine 零 Qt 依赖、默认值集中管理、I/O 隔离、Handler 薄包装层。

### 重构模式

五个范式文档覆盖所有提取场景：

| 范式 | 文档 | 代表 Engine | 核心约束 |
|------|------|------------|---------|
| 序列化/反序列化 | [persistence-engine-pattern.md](guides/persistence-engine-pattern.md) | PersistenceFlowEngine | 零 Qt，成对 serialize/deserialize |
| 配置管理 | [settings-io-engine-pattern.md](guides/settings-io-engine-pattern.md) | SettingsConfigIOEngine | 默认值集中管理，严格类型检查 |
| I/O 隔离 1.0 | [download-flow-engine-pattern.md](guides/download-flow-engine-pattern.md) | DownloadFlowEngine | 零 I/O，显式时间注入 |
| I/O 隔离 2.0 | [cleanup-io-isolation-2.0.md](guides/cleanup-io-isolation-2.0.md) | CleanupFlowEngine | 目录树 dict 化，遍历与分析分离 |
| 数据分组 | [query-summary-engine-pattern.md](guides/query-summary-engine-pattern.md) | QuerySummaryFlowEngine | 状态映射常量，安全字符串转换 |

**核心原则（所有 Engine 通用）**：
- Engine 零 Qt 依赖：禁止 `from PyQt6` / `import PyQt6`
- 默认值集中管理：类常量 `DEFAULT_*`，Handler 禁止硬编码
- I/O 隔离：文件读取/目录扫描由 Handler 完成，Engine 只接收内存数据
- Handler 薄包装层：每个方法不超过 5 行逻辑（读控件 → 调 Engine → 写存储）

### 测试分层与门禁

> **详细规范**：[ADR-002](adr/ADR-002-handler-governance.md) 测试分层与门禁规则章节

- E2E 测试（qtbot，真实 QApplication）验证 Handler 薄包装层行为不变
- Engine 单元测试（纯 pytest，零 Qt）覆盖率 100%，验证纯逻辑正确性
- 门禁：E2E 全绿 + 单元全绿 + Engine 覆盖率 ≥ 85% + Ruff/Mypy 零错误

### 遗留工作

| 优先级 | 工作项 | 预估 | 说明 | 状态 |
|--------|-------|------|------|:--:|
| ~~P1~~ | ~~剩余 Handler 纯逻辑提取~~ | 1.5 人日 | AutoFlowEngine + ScanFlowEngine + AnnounceFlowEngine 已提取（3 Engine / 65 测试） | ✅ 已完成（2026-07-16） |
| ~~P1~~ | ~~`_auto.py` 全链路集成测试~~ | 0.5 人日 | test_auto_pipeline.py 已补充 query/download/archive 阶段字段存在性检查 | ✅ 已完成（2026-07-16） |
| ~~P2~~ | ~~技术债务清理~~ | 1 人日 | DriveEnumerator 线程安全、LogHandler atexit 冲突 | ✅ 已清理（2026-07-16） |
| ~~P3~~ | ~~跨 Handler 回调升级事件总线~~ | 2 人日 | 信号/槽 → 统一事件中心 | ✅ 已完成（P9 EventBus） |
| ~~P2~~ | ~~9f9bd828 双轨残留清理~~ | 1.25 人日 | Phase 1+2：15 死文件 / 20 幽灵测试 / -3323 行 / handlers/ -67% | ✅ 已完成（2026-08-02） |

### 死代码清理记录（2026-08-02）

**Phase 1**（cfb166f）：A+B+D 组 — 实例化但零调用 / 从未实例化 / 传递性孤立
- 删除 8 Handler：FileDialog / Export / Theme / UISetup / Dialog / Table / FileTree / _UISetupLayoutMixin
- 删除 6 E2E skip 测试
- 同步清理 _core.py 4 个死 init 方法 + test_ui_core.py 5 个死测试

**Phase 2**（978a5d9）：C 组 FlowEngine + _table_helper
- 删除 5 FlowEngine：toolbar / file_tree / dialog / table / table_helper
- 删除 _table_helper.py（296 行，从未生产实例化）
- 删除 9 幽灵测试：5 个 FlowEngine 测试 + 3 个 table_helper 测试 + 1 个 E2E skip

**现状**：handlers/ 21→7 实际使用类（+14 FlowEngine），总文件 48→28。

### 决策记录

| 编号 | 日期 | 决策 | ADR | 变更范围 |
|------|------|------|-----|---------|
| P5-1 | 2026-07-16 | 序列化/反序列化薄层模式 | [ADR-003](adr/ADR-003-persistence-pattern.md) | `_persistence.py` → `persistence_flow_engine.py` |
| P5-2 | 2026-07-16 | 默认值集中管理 + 4 组对称 load/save | — | `_settings_io.py` → `settings_io_flow_engine.py` |
| P5-3 | 2026-07-16 | I/O 隔离 1.0 + 显式时间注入 | [ADR-004](adr/ADR-004-io-isolation.md) | `_download.py` → `download_flow_engine.py` |
| P5-4 | 2026-07-16 | I/O 隔离 2.0 + 目录树 dict 化 | [ADR-004](adr/ADR-004-io-isolation.md) | `_cleanup.py` → `cleanup_flow_engine.py` |
| P5-5 | 2026-07-16 | 数据分组 + 状态映射常量 | — | `_query_summary.py` → `query_summary_flow_engine.py` |
| P5-B1 | 2026-07-16 | 对话框任务注册纯逻辑提取 | — | `_dialog.py` → `dialog_flow_engine.py` |
| P5-B2 | 2026-07-16 | 批量提取 _table_helper/_table/_project | — | 3 个 Handler → 3 个 FlowEngine |
| P6 | 2026-07-16 | _auto.py 全链路集成测试 | — | 2 个 E2E 测试，旧 skip 占位移除 |
| P9 | 2026-07-16 | EventBus 事件总线重构 | [ADR-005](adr/ADR-005-event-bus.md) | 5 Handler 迁移 + _core.py 构造函数注入模式 |
| — | 2026-08-04 | Mixin 重构 16→1（Handler 组合运动收尾） | [ADR-010](adr/ADR-010-mixin-refactor.md)（🗄 Deprecated） | 15 个 Mixin 消除，仅保留 _WindowLifecycleMixin |

### 纯 UI 编排文件策略（2026-07-16 确认）

> **完整决策记录**：[ADR-006](adr/ADR-006-ui-hold-strategy.md) — 纯 UI 编排文件维持策略

`_settings`、`_theme`、`_file_tree`、`_export`、`_file_dialog` 五个 Handler 经审查确认为纯 Qt 控件构建 + UI 编排，不含可提取的业务逻辑。**停止底层拆解**，不再创建 Engine，仅通过 E2E 测试兜底行为底线。

### 事件总线重构（2026-07-16）

> **完整决策记录**：[ADR-005](adr/ADR-005-event-bus.md) — EventBus 事件总线重构

引入单例 `EventBus`（`pilotstd/ui/core/event_bus.py`），提供 `subscribe`/`unsubscribe`/`publish` API。5 个 Handler（scan/query/download/archive/auto）已完成迁移，13 个集成测试覆盖。向后兼容：原有回调/信号连接完整保留，事件发布为追加行为。

### 模块结构详解

各核心模块的架构分析文档（Mixin→Handler 重构后的包结构）：

- [Manager 模块](architecture/modules/manager.md) — 业务门面层结构
- [Parser 模块](architecture/modules/parser.md) — 标准号解析器架构
- [Query 模块](architecture/modules/query.md) — 查询引擎架构
- [Scan 模块](architecture/modules/scan.md) — 文件扫描架构
- [UI 模块](architecture/modules/ui.md) — PyQt6 桌面端组件结构

### 治理体系总览

完整的三位一体治理体系（测试 + 门禁 + 文档）状态，参见 [门禁清单](governance/gates.md)。

---

## 公告数据模型（2026-07-16）

### 双表现状

公告模块存在两个表，生命周期不同：

| 表名 | 创建版本 | 写入时机 | 当前状态 |
|------|---------|---------|---------|
| `announcement_record` | v15 | **运行时持续写入**（matcher.py 每次提取公告时 INSERT） | 活跃，包含全部公告数据 |
| `announcements` | v36 | **仅 v36 迁移时写入一次** | 停滞，v36 之后的新公告不在此表 |

### 查询路由

| API 端点 | 查询表 | 说明 |
|----------|--------|------|
| `GET /api/announce/results` | `announcement_record` | 公告列表（列表页） |
| `GET /api/announcements/{announce_no}` | `announcement_record` | 公告详情（2026-07-16 修复，原查 `announcements` 导致新公告 404） |
| `POST /api/announcements/{announce_no}/parse` | `announcement_record` | 附件解析触发 |
| `GET /api/announcements/{announce_no}/parse-status` | `announcement_record` | 解析状态查询 |

### 已知限制

- `announcement_record` 不含 `source_url` 和 `attachment_url` 列，详情页暂无法显示原文链接和附件下载
- `announcements` 表保留但不再写入，可作为历史数据快照参考
- 未来如需支持附件功能，建议在 `announcement_record` 中添加 `source_url` 和 `attachment_url` 列，并在 matcher.py 写入时同步填充

### 收藏与归档（Phase 4a）

收藏功能于 v36 引入，2026-07-20 重构为收藏与下载解耦架构（[[ADR-007]]）。

**`user_favorites` 表结构**（v36 创建，v36+ 扩展）：

| 列名 | 类型 | 说明 |
|------|------|------|
| `id` | INTEGER PK | 主键 |
| `user_id` | INTEGER FK | 用户外键 |
| `record_id` | INTEGER FK | 标准记录外键 |
| `status` | TEXT | **收藏状态**：`pending`（已收藏）/`cancelled`（已取消）—— 下载进度不在此列（见 `favorite_downloads`） |
| `local_path` | TEXT | 归档文件路径（v44 解耦后由 `favorite_downloads` 承载） |
| `error_message` | TEXT | 失败原因（v44 解耦后由 `favorite_downloads` 承载） |
| `publish_date` | TEXT | 标准发布日期（用于冷却期计算） |

> **v52 兜底迁移**（2026-08-21）：部分生产库在 v36 的列补全逻辑（`publish_date` 等）落地前已记录 v36 迁移，导致 `publish_date` 列从未创建，`POST /api/favorites` 收藏时 INSERT 报 `table user_favorites has no column named publish_date` → 接口 500。v52 迁移（`pilotstd/core/db/_migrate_v52.py`）幂等补列：列缺失时 `ALTER TABLE ... ADD COLUMN publish_date TEXT`，不设默认值（`publish_date` 语义为标准的发布日期，允许 NULL 表示无冷却期限制）。

> **v59 兜底迁移**（2026-09-21）：同类问题再次命中 `archive_retry_count`/`last_archive_attempt`（v52 只补了 `publish_date`），而库内 `_schema_version` 已到版本顶 → `_run_migrations()` 直接 early-return，重发镜像也不会补列，当时的 `GET /api/favorites/{record_id}/status` 对全部收藏返回 500。v59（`pilotstd/core/db/_migrate_v59_ensure_favorite_retry_columns.py`）幂等补两列，`CURRENT_SCHEMA_VERSION` 58 → 59。**注**：该 `GET .../status` 端点已于第七轮 #19 删除，此处保留当时的故障现象与迁移因果。

> **v60 死列删除**（2026-09-26，技术债 #16 残留）：`archive_retry_count`/`last_archive_attempt` 的**唯一读取方**是 `/api/favorites/{record_id}/status` 的 5 个旧响应键（`local_path`/`error_message`/`in_cooldown`/`abandoned`/`archive_retry_count`），这些键已于 #16（TD-16，2026-09-25）删除；此后两列在生产代码中零读取（`pilotstd/` + `docker/` 全量 grep 仅命中 `_migrate_*` 历史迁移）。v60（`pilotstd/core/db/_migrate_v60_drop_favorite_retry_columns.py`）幂等 `ALTER TABLE ... DROP COLUMN` 删除两列，`CURRENT_SCHEMA_VERSION` 59 → 60；新库走完整迁移链（v36/v52/v59 补列 → v60 删列）同样收敛到"无此列"。两列不存在于任何索引/约束，且零读取，故回滚只需重新 `ADD COLUMN`（无数据依赖）。

> **v69 通知渠道凭据自愈**（2026-10-17，体检 D-5）：v37+ 的迁移在
> 「config.json 的 `notification.channels` → `user_credentials`」这一步**吞掉了异常**（`except Exception: pass`），
> 随后**无条件**把 `notification._migrated_to_db` 置 True ⇒ 失败却标记已完成、下次启动不再重试，
> 用户以为配置已迁移而实际渠道凭据永久丢失且无日志。按 P-106（既执行迁移源码不可变，
> `tests/test_migration_checksum_guard.py` 锁哈希）**不改 v37**，改为**新增 v69 自愈**：
> 当"标记为真 + config 仍有 channels + `user_credentials` 缺该渠道"三者同时成立时，重新加密写入一次；
> 以 DB 为 SSOT（已存在的不覆盖），失败**只记 warning 不抛**（避免确定性失败把启动拖垮），
> 日志给出"去设置页重存渠道配置"的处置指引。`CURRENT_SCHEMA_VERSION` 68 → 69。

> **v68 通知策略类别层**（2026-10-05，阶段 4 · P6 · 4a）：`notification_policy` 新增 `event_classes TEXT NOT NULL DEFAULT '[]'`
> （TEXT 存 JSON），用于把订阅粒度从"41 个原始业务事件"升级为"**10 类**（`notify_event`）"，与既有 `events` 列**双层并存**。
> 迁移 `_migrate_v68_notification_policy_event_classes.py` 幂等补列（`PRAGMA table_info` 探测），`CURRENT_SCHEMA_VERSION` 67 → 68；
> **不改 `events` 语义、不搬迁数据** ⇒ 旧行语义＝"未设置类别"。读侧 `_policy.py` **双读**：`event_classes` 非空 ⇒ 只用类别层
> （新字段优先，非并集）；为空 ⇒ 回退 `events`——这条回退路径是第 1 层回滚开关（`NOTIFY_REDESIGN_STAGE=3`）的技术前提。
> 回滚：应用层开关回退阶段 3（无需改代码）；数据层靠迁移前全表快照恢复（禁改已执行迁移，P-106）。

> **v79 通知日志级别落库**（2026-12-01，颗粒度批次2 · N-01）：`notification_log` 新增
> `level TEXT NOT NULL DEFAULT 'info'`（迁移 `_migrate_v79_notification_log_level.py`，
> `CURRENT_SCHEMA_VERSION` 78 → 79）。此前日志表无 `level` 列，`GET /api/notification/logs`
> 只能按"事件声明级别唯一 → 类别名映射 → info"反推，多级别事件（如 `batch_query_summary` /
> `archive_complete`）的真实级别不可还原。写入端 `NotificationOps.log` 现落 `msg.level`；
> 读侧 `_level_of()` **优先读列**、列缺失/为空时才回退规格派生。历史行由迁移**保守回填**
> （唯一级别事件/类别名给真实级别，多级别事件一律 `info`）——历史 level 属推断值，
> **不可用于统计断言**。**不加索引**：读路径按 `sent_at` 过滤，无按 level 过滤的查询。
> 同批（N-05）在 `error_msg`/正文/日志出口统一脱敏渠道凭据，边界见
> `docs/onboarding/08-known-boundaries.md`。

**下载进度**：`favorite_downloads` 为事实来源，`status` 取值 `pending/downloading/archiving/done/failed/abandoned`（6 值全集；"采标跳过"等业务终态也落 `abandoned`，不入 `skipped`）。

**API 端点**：

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/favorites` | POST | 创建收藏（仅记录关系，不触发下载；同步建 `favorite_downloads` 行） |
| `/api/favorites` | GET | 收藏列表；额外返回下载四字段 `download_status`/`download_error`/`last_attempt`/`download_updated_at`（按 `favorite_id` 取 `last_attempt` 最新一行；无队列行时为 null） |
| `/api/favorites/batch-status` | POST | 批量状态（公告详情页用）；与列表接口同名同义地返回下载四字段 |
| `/api/favorites/{record_id}` | DELETE | 取消收藏 |

**归档流程**：定时任务 `auto_archive_retry`（每天 04:00）扫描全部到期 pending/failed 记录（仅国标、已过冷却期），交由下载引擎按节奏（`download.batch_size` 分批 + `max_workers` 并发 + 批间 `long_rest` 冷却）执行 `download_to_inbox`；失败每条最多重试 **7 次**（跨天，7 天兜底窗口），超过则标记 `abandoned`。**采标/非国标等业务终态**（`FavoriteSkip`）不消耗重试窗口，一次即终态。通知按批汇总：每次运行只发 1 条 `batch_download_complete`（成功/失败/跳过计数 + 前 5 条失败明细），不逐条发 started/failed/complete。

**下载失败分类 + 重试队列（v0.229.0）**：`pilotstd/download/failures.py` 把失败原因归一为稳定机器键
`reason_code`（`no_adapter` / `requires_hcno` / `adopted` / `network` / `auth` / `not_found` / `other`），
只有 `network` / `auth` / `other` 可进重试队列；`pilotstd/download/failure_queue.py` 复用
`task_queue`（`task_type='download'`）的 `result_json` 存 `next_retry_at`/`queue_attempts`，
按 **30s → 2min → 10min（最多 3 次）** 退避，由调度器每分钟 interval job `download_retry_drain` 消费；
`failure_groups`（reason 计数 + 样本标准号）进入 `batch_download_complete` 通知正文，不再逐条刷屏。
只读统计 `GET /api/download/failures`、手动重试 `POST /api/download/failures/retry`（admin + 审计）。
详见 [download-pipeline.md 第十节](reference/download-pipeline.md)。

### 参考

- 修复提交：`bb270717` — 公告详情页查 announcement_record
- 迁移脚本：`pilotstd/core/db/_migrate_v31_plus.py` v36 announcements 表创建

#### 迁移校验机制

- **设计目标**：防止迁移脚本被意外修改，同时避免注释/空行变更造成误报
- **实现方案**：`_norm_source()` 剥离 `#` 注释和空行后计算 SHA-256（`_norm_checksum()`），仅保留代码逻辑行参与校验；`pilotstd/core/db/migration_checksums.json` 为源码口径静态清单，源码态与 PyInstaller 冻结态统一从清单取（`tests/test_migration_checksum_guard.py` 逐项守护），不再因冻结态取不到 `inspect.getsource` 退回 `co_code`
- **自愈能力**：当仅注释/空行变化时，自动更新数据库中的 checksum 记录（四级比较：标准化匹配 → 原始匹配自动更新 → 旧冻结 `co_code` 口径自动更新 → 真实变更阻断）；源码与冻结 exe 互开对方创建的 DB 均按同一清单校验
- **阻断条件**：真实 DDL 变更（新增表/字段/索引等）触发 `DatabaseError`
- **🚫 铁律（Immutable Migrations）**：迁移版本一经发布/执行即不可变——任何 Schema 变更必须新增版本号，**严禁修改已执行的旧迁移脚本**（修改会被自愈路径跳过重放，形成"checksum 匹配但实际缺列"的幽灵问题）。详见 [迁移文档 — 迁移不可变铁律](migrations/README.md)

---

## 通知渠道回调入站端点（B2b-1；企微 T-43，2026-10-17）

`docker/api/notification_callback.py` 是**免鉴权**端点族（渠道服务器无法持我方会话，
见 `docker/auth_state.py` 白名单注释 `("/api/notification/callback", set())`）——
唯一安全边界是逐渠道自实现的**验签 + 持久化幂等 + 服务端角色授权**
（`pilotstd/core/notification/callback*.py`）：

| 端点 | 渠道 | 凭据模型 | 验签输入 | 应答体 |
|------|------|----------|----------|--------|
| `POST /api/notification/callback/telegram` | telegram | 按用户（`secret`） | 共享密钥头 | JSON `{"ok": true}` |
| `POST /api/notification/callback/dingtalk` | dingtalk | 按用户（`secret`） | 查询串 `timestamp`+`sign` | JSON |
| `POST /api/notification/callback/feishu` | feishu | 按用户（`secret`） | 头 `X-Lark-Signature` | JSON |
| `POST /api/notification/callback/wechat` | 企业微信 | **企业级一套**（`token`/`encoding_aes_key`/`corpid`） | 查询串 `msg_signature` 覆盖**密文** | 明文 `success` |
| `GET /api/notification/callback/wechat` | 企业微信 | 同上 | 同上，签名覆盖 `echostr` | 明文 `echostr`（`text/plain`） |

**企微与本族的结构性差异**（T-43）：载荷是 `<xml><Encrypt>…</Encrypt></xml>` 而非 JSON，
且"先解密才能知道是谁点了什么"（`FromUserName`/`EventKey`）⇒ 该支先用企业级凭据解密、
再由通道侧身份反查本地用户，之后进入**与另外三家相同**的幂等/授权/执行出口。
算法为 WXBizMsgCrypt 标准：`sha1(sorted([token, timestamp, nonce, encrypt]))` 常量时间比对、
`AES-256-CBC`（`iv = key[:16]`）、明文 `random(16B) + 长度(4B 大端) + msg + receiveid`、
PKCS#7 **按 32 字节块**填充、解密后校验 `receiveid`（企微为 corpid）。
实现见 `pilotstd/core/notification/wechat_crypto.py`，契约测试
`tests/unit/core/notification/test_wechat_crypto.py`、`tests/test_callback_wechat_endpoint.py`。

---

## 相关文档

- [ADR 目录](adr/README.md) — **17 个 ADR 文件 / 17 个编号**（2026-10-17 实测：ADR-001~017；原 ADR-008 重号已治理——后建的 `announcement-three-column` 重编号为 ADR-017（2026-08-19 建），`wait-worker-elimination` 保留 ADR-008（2026-08-02 建）；索引以 `docs/adr/README.md` 为准）
- [技术债登记](technical-debt.md) — 已清理 / 待处理 / 维持现状
- [技术债登记](technical-debt.md)（唯一数据源；旧簿已归档为 [technical-debt-registry.archived.md](architecture/technical-debt-registry.archived.md)） — 已跳过测试 + 已接受设计决策
- [范式文档](guides/) — 5 个 Engine 重构范式

## 状态字段 API 契约（#32-C / R14-4c，2026-10-01）

标准状态值由权威字典 `pilotstd/core/status.py` 定义（9 值，value 与现网中文逐字一致）。
**C 阶段把契约显式化到 API 层**，规则如下：

| 维度 | 契约 |
|------|------|
| 数据字段 | 仍返回 `status`（中文数据值，如 `现行`）——**未做任何破坏性变更**，老前端/老书签不受影响 |
| 键字段 | 新增 `status_key`（稳定英文键：`active`/`upcoming`/`withdrawn`/`superseded`/`voided`/`expired`/`pending`/`unknown`）；未知值回退 `unknown` |
| 过滤入参 | `status` 查询参数**同时接受**英文键与历史中文值（`active` 与 `现行` 等价；`废止` 归一到 `已废止`）；非法值按“忽略该条件”处理（与旧实现一致） |
| 涉及端点 | `GET /api/standards/status`（items）、`GET /api/query/results`（results）、`POST /api/pending/requery`（results） |
| 前端约定 | 前端**只比较 `status_key`**（`web/src/utils/stdStatus.ts` 为唯一事实源），不得比较中文文案；原 13 处中文比较的 `i18n-allow` 豁免已全部消除 |
| 其它同批字段 | `GET /api/wechat-ip/status` 新增 `current_ip_known`（布尔），取代 `current_ip !== '未知'` 的中文比较 |

契约测试：`tests/unit/core/test_status_contract.py`（后端 25 例）＋ `web/src/utils/stdStatus.test.ts`（前端 4 例）。


> 2026-10-21：`announcement_record` 增加 `language`（语种）/`foreign_name`（外文名称），唯一键扩展为 `(source_site,pid,standard_number,language)`；v70 迁移重建表。

> 2026-10-21：`announcement_record` 增加 `language`（语种）/`foreign_name`（外文名称），唯一键扩展为 `(source_site,pid,standard_number,language)`；v70 迁移重建表。

> **2026-11-02 契约收口**：全部 /api 路由已声明 response_model（5 个流式/文件端点豁免）；CI 新增 check_response_model_coverage；前后端 interface 子集测试 tests/test_frontend_contract.py。
## 逐条状态子表 `pipeline_items`（2026-12-01，v0.243.0）

数据模型（迁移 v80）：`pipeline_runs`（运行级）↔ `pipeline_items`（逐条级，逻辑外键
`run_id`，唯一键 `(run_id, standard_number)`）。`pipeline_runs` 仍是运行事实的唯一来源，
逐条表只补"每条标准在四阶段走到哪一步、为什么失败、耗时多少"这一维；批级 `partial`
由逐条汇总派生后回写 `pipeline_runs.status`，不另设状态表。收藏链
`favorite_downloads` 同批补阶段三列（`stage`/`stage_started_at`/`stage_finished_at`）。
接口与状态语义见 `docs/reference/download-pipeline.md` §11。

## 任务链路指标（2026-12-01，v0.244.0 / 迁移 v81）

在主线 v80 逐条状态之上补**运行级/执行级**可观测性，两者并存、不重复建表：

- `task_execution_history`（迁移 v81）：`status` CHECK 放宽为
  `success/partial/failed/error/skipped`（`error` 保留为历史值，读侧归一 `failed`），新增
  `reason_code`（`network/auth/timeout/data_missing/permission/unknown`）、`summary`（可读摘要）
  与 `processed_count`/`succeeded_count`/`failed_count`/`skipped_count` 四计数；
  **历史行新列保持 NULL**（不可统计，不伪造成功率/原因分布）。
- `pipeline_runs`（迁移 v81）：新增 `stage_metrics`（每阶段
  `{status, started_at, finished_at, duration_ms, counts, error}` JSON）、`outcome`
  （`success/partial/failed/stopped/interrupted`；历史行空串=unknown）、`finished_at`、`trigger`
  （`web/auto/manual`）。`PipelineRunStore.update_step()` 签名不变即自动折算阶段耗时/计数与
  run 终态；自动管道经 `pilotstd/task/pipeline_metrics.py` 创建 run（此前生产 30 天仅 3 行）。
- **口径分工**：`pipeline_items`（主线 v80）是每条标准的状态/阶段历史；`stage_metrics`
  （v81）是阶段操作计数。链路只读 API `GET /api/monitor/pipeline-runs[/{run_id}]` 同时消费两者
  （run 级 `items_summary` 复用 `PipelineItemStore.summary()`，阶段 `items` 由其 `by_status`
  经 `item_status.item_stage()` 折算），不另建逐条表。

## 有效性/扫描通知颗粒度与名称缺口（2026-12-02，v0.254.0 / 迁移 v82）

生产反馈的两条 Web 通知（有效性报告重复+级别误报、扫描"无法识别"原因全写"格式错误"）与
变更明细缺名称，属同一批"通知颗粒度"缺陷，代码与 schema 同批收敛：

- **`validity_batch_report` 一轮 1 条**：`_validity_pipeline` 删除"每 10 条变更"的中间进度通知，
  仅保留终态报告。根因是中间与最终同 `event_type`，聚合器 `_send_merged` 拼接两条报告 → body
  出现两份、后一份重复前一份全部变更（生产 `notification_log` id=5368/5370，`aggregated_count=2`）。
  长检查的进度可观测性改由系统日志（每批一条 info）+ 任务中心承担。
- **级别 N-02 收敛**：`failed==0 → info`、部分失败 `warning`、全部失败 `error`；`changed>0`
  **不再**升级 warning（"有变更"是正常结果）。标题按失败数参数化（无失败用中性标题）。
- **去重与名称兜底**：`change_detail` 按标准号去重并保留顺序；名称回退链
  `announcement_record → file_index → download_queue → standards → 本轮 L2 结果`，全空展示
  "（名称未获取）"，不再只给裸标准号。
- **扫描原因分类**：新增 `pilotstd/scan/filename_classifier.py`（纯函数）——扩展名不支持 /
  公告·文号 / 非标准资料 / 缺年份 / 标准号无法识别；`manager/facade/_scan.py` 两条扫描路径共用，
  `failed_files` 仍只保留 `path/reason` 契约。
- **迁移 v82**：`standard_validity` 增 `std_name TEXT NOT NULL DEFAULT ''` 并从上述四源保守回填
  （只填空、不覆盖已有非空、幂等）；`check_standard()` 的 L1/L2/L3 分支回传名称，
  `update_status()` 在名称非空时补写。生产 1196 行中 146 行四源全空，展示为"（名称未获取）"。

## 有效性名称回填轮转（2026-12-03，v0.261.0 / 迁移 v83）

生产 `task_execution_history` 中 `validity_name_backfill` 连续三轮（00:47 / 02:21 / 05:29 UTC）
均为 `processed_count=50, succeeded_count=0, failed_count=0, skipped_count=50`、约 7 分钟/轮：
选行只按 `last_checked_at ASC NULLS FIRST, created_at ASC`，而**只有查到名称才会让行出队**，
队头 50 条（多为 2026-07 创建、`last_checked_at=NULL`）L2 查不到名称 ⇒ 每轮重复同一批，
其余 364 条空名行永远轮不到（队头饥饿）。

- **迁移 v83**：`standard_validity` 幂等增可空列 `name_backfill_attempted_at TEXT`
  （无默认、不回填；NULL = 从未尝试），`CURRENT_SCHEMA_VERSION` 82→83；
- **两阶段轮转**：首轮只取 `name_backfill_attempted_at IS NULL` 的空名行
  （`last_checked_at/created_at` 升序）；全部行尝试过一轮后才按
  `attempted_at ASC NULLS FIRST, last_checked_at ASC NULLS FIRST, created_at ASC` 进入重试轮；
- **每条尝试推进**：found / missing / failed / 不可解析 / 空标准号都在本轮结束用一次
  `executemany`（同一事务）写 `attempted_at=now`（只更新本批 selected id）；`dry_run` 不写
  `std_name` 也不推进；超时未处理的行不推进（下一轮仍优先）；
- **计数口径**：任务历史 `succeeded=found`、`failed=failed`、`skipped=missing`（严格守恒：
  `processed == succeeded + failed + skipped`），
  摘要为 i18n `task_run.summary.name_backfill`「处理 50 条：补名 X / 无名称 Y / 失败 Z / 剩余 N」；
- **预期收敛**：生产 364 条空名行按 50 条/6h ≈ 8 轮 ≈ 2 天走完首轮循环后进入重试轮；
- **回滚**：代码回退即可（保留新列无副作用）；不删列（SQLite 旧版本不支持 `DROP COLUMN`）。
- 契约测试：`tests/test_migrate_v83_name_backfill_rotation.py`、
  `tests/unit/core/test_validity_name_backfill_rotation.py`。


## 有效性 L2 查询入参口径（名称回填 found=0 修复，2026-12-04，v0.262.0）

v0.261.0 已部署（schema 83）后，名称回填轮转生效但连续多轮 `found=0 / missing=50`：
`_query_standard_name` 与 `ValidityChecker._check_l2` 传给引擎的 logical_code 是去斜杠的
`parsed["code"]`（`GBT`/`NBT`）且只有 6 元组，适配器拼出的 `GBT 5293-1999` 匹配不到
站点写法 `GB/T 5293-1999`；`TSG Z 001-2020` 还丢 `num_prefix`。

- **单一实现**：`validity_checker_support.build_l2_query_item(parsed)` →
  `(raw_code, number, year, "", part, num_prefix, num_suffix)`；`raw_code` 缺失/为空回退
  `code`，`part` 只透传真 int，`num_prefix/num_suffix` 原样透传。
- **调用点**：`validity_name_backfill._query_standard_name` 与 `ValidityChecker._check_l2`
  都用它，口径对齐生产正常查询 `manager/scheduled_service.query_by_numbers`。
- **影响面**：名称回填补名（found）与有效性 L2 命中率（状态判定证据）同时受益；不改 schema。
- **运维验证**：`POST /api/validity/name-backfill/run`（admin + CSRF）后台单飞立即跑一轮
  （任务历史 `trigger=manual`）；或等下一轮 6h，判据 `succeeded_count>0` / 摘要「补名」数上升。
- 契约测试：`tests/unit/core/test_l2_query_item.py`、
  `tests/unit/core/test_validity_name_backfill.py`、`tests/test_api_validity_name_backfill_run.py`。

## Win 便携运行时配置来源（2026-12-04，v0.264.0）

桌面便携版（onefile）没有安装目录/Web 后端，运行时配置全部来自**解析后的宿主目录**
（`pilotstd/platform/portable_paths.py`，`StoragePathsPort`）：

| 事实 | 口径 |
|---|---|
| 数据/配置/日志目录 | `exe 同级/{config,data,logs}`；exe 同级不可写时逐级回退 `%APPDATA%/PilotStd` → `%TEMP%/PilotStd`（`PathSet.source` = portable/appdata/temp） |
| 下载目录 | `data_dir/downloads`（启动预创建，失败只 WARNING 不阻断）；**不写 exe 目录** |
| `.env` | 从 `PathSet.config_dir/.env` 加载（`main.py::_bootstrap_paths_and_env`），**路径解析之后**、日志/配置/`SUPERUSER` 之前；系统环境变量优先级最高；onefile 的 `_MEIPASS` 旧位置不再读取 |
| 网络探测 | `network.probe_targets` / `network.probe_timeout_seconds` / `network.probe_interval_seconds`（默认 `223.5.5.5:443`、`1.1.1.1:443` / 1.5s / 5s）；企业网封端口时改成内网可达 `host:port` |
| 自更新 | 仍写 exe 目录（属更新机制约束，Authenticode 签名验证为后续 P3），文档不把它当数据目录 |

排障手册：`docs/ops/2026-12-04-win-portable-config-runbook.md`；边界：
`docs/onboarding/08-known-boundaries.md`；模块接线：`docs/architecture/modules/ui.md`、
`docs/architecture/modules/core.md`。

## 名称回填运维收口（2026-12-05，v0.267.0 / 迁移 v84）

三件事（用户拍板，范围不扩）：手动触发任务历史落库、分部族名回填（不依赖 `file_index`）、
`standard_validity` 脏数据清洗维护 op。

### 1. 手动触发任务历史（可观测性缺陷）
生产 v0.266.0 部署后 4 次 `POST /api/validity/name-backfill/run` 均 `started=true` 且空名下降
（29→16→13→12），但 `task_execution_history` 无 manual 行（cron 行正常）。根因：
`task_status._record()` 把写库异常 `logger.exception` 静默吞掉；且 `task_history._get_db()`
每次写库都新建 `Database`（pragma + 迁移 checksum + 新连接）。

修复（唯一写入口）：`task_history` 进程级按路径缓存 Database；写失败降级链
「正常连接 → 全新独立 sqlite3 连接直写 → 补偿 spool `<data_dir>/task_history_spool.jsonl` +
ERROR」，`write_execution_record()` 返回是否落库；`_record()` 对失败记 ERROR 并在内存缓存标
`history_write_ok=false`；`flush_execution_record_spool()` 在下一次成功写入/手动入口补写。
`observe_task_run(..., db=...)` 支持显式连接；手动入口在调度器导入/调用失败时同步补
`trigger=manual` error 行。**cron 行为不回归**。

### 2. 分部族名回填（迁移 v84）
生产 `file_index` 无 `GB/T 713`/`GB/T 985` 分部分行 ⇒ v0.265 的「DB 已知分部」回退不触发。
按用户边界：**不写「第1部分…」名称到基号行**；只允许有界语义候选 + 族名 + 来源标记：
- 仅「基号无 part + 语义白名单代号族（GB/T、HG/T 等）」试**唯一** `.1` 候选（不盲拼任意 part）；
- 命中后剥离名称尾部「第N部分…」得族名写入 `std_name`，同时 `std_name_source='sub_part_inferred'`
  （v84 可空列）；推不出族名 → 不写（`reason=sub_part_name_unresolvable`）；候选未命中 →
  `reason_code=index_missing_part`，两者进回填 stats 与任务摘要（不静默）；
- 回滚：`UPDATE standard_validity SET std_name='',std_name_source='' WHERE std_name_source='sub_part_inferred';`。

### 3. 脏数据清洗维护 op
`standard_validity_dirty_cleanup`（框架注册，复用 `POST /api/maintenance/ops/{op_id}/dry-run|apply`，
**无新路由**）：plan 识别已知损坏模式（前后空白 / `WORD ` 非法前缀 / 代号缺失仅数字）并列出
`id/原值/模式/动作`；apply 只删计划行、自动备份、域审计 `STANDARD_VALIDITY_DIRTY_CLEANUP` 与
DELETE 同事务、幂等收敛；**不自动 apply**，dry-run 供用户批准。生产目标 3 条：
`" 19001-2020"`、`WORD 3503-2017`、`WORD 3543-2017`。

运行手册：`docs/ops/2026-12-05-name-backfill-ops-runbook.md`；模块文档：
`docs/architecture/modules/core.md`（A/B、迁移 v84）、`docs/architecture/modules/maintenance.md`（C）、
`docs/architecture/modules/monitor.md`（任务可观测性兜底链）；边界：`docs/onboarding/08-known-boundaries.md`；
dossier：`docs/onboarding/26-fix-dossiers.md`；实施记录：`docs/onboarding/27-implementation-log.md`。

## Win 宿主层新增模块与 Handler 接线（2026-12-07，#6/#7/#9）

> Handler 组合模式不变（无新 Mixin、无 MRO 变化），只新增**方法级接线**与宿主层模块；原则仍是
> 「Core 不感知宿主细节、Desktop 宿主注入」。

- **能力书版本契约（Core 叶子）**：`pilotstd/core/capability_book_version.py` 是 `book_version`
  `YYYYMMDD.N` 的唯一解析/格式化实现，供 Win 启动比对与打包自检共用；Docker 侧因「启动脚本
  禁 import pilotstd」保留独立实现（双实现契约由跨实现矩阵测试锁定，见 08/V-21）。
- **Win 能力书启动比对（Desktop 宿主层）**：`pilotstd/platform/capability_book_bootstrap.py`
  在 `main.py` 路径解析与 logger 之后、CLI/GUI 分支之前执行：exe 同级用户书（卷）vs
  `_MEIPASS/config/` 包内书（镜像），按 Docker 同规则播种/备份覆盖/冲突保留/唯一 fail-fast；
  比对成功后经 `pilotstd/query/routing/service_cache.set_capabilities_path_override()` 把查询路由
  读侧指向用户书（Core 只接收注入值，反向依赖被 G-057 层边界禁止）。
- **能力书路径解析注入点**：`service_cache._resolve_path()` 优先级 = 显式入参 > 宿主注入 >
  `router_v2.default_capabilities_path()`；注入不清空已建单例，下次 `get_routing_service()`
  按新路径/缓存键重建（热加载语义不变）。
- **文件监听落盘归档（Handler 接线）**：`BaseFacade.start_watching()` 由「直接绑定
  `ScanHandler.start_watching`」改为门面方法，注入 `OrganizeHandler.archive_watched_file` 作为
  `FileWatcher` 的归档回调；`OrganizeHandler` 新增 `target_path()`（委托 `OrganizerCore.target_path()`，
  与 organizer 同一 `FileMover` 实现）与 `archive_watched_file()`（2 行委托到新
  `facade/_watch_archive.py`，主体逻辑独立成文件守 G-010）。归档仍走既有
  `archive_standards()`，不新增第二套归档算法。
- **配置单源**：`watchdog.auto_archive`（`pilotstd/core/config/defaults.py::FACTORY_DEFAULTS`）。
- 模块文档：`docs/architecture/modules/{core,manager,query,scan,ui}.md`；边界与回滚：08/27。

## 保留期清理：审计先行（0.274.17，PR3）

- 新增 `pilotstd/core/retention.py` 作为五组 retention 的公共执行器：统一
  `would_delete`/`time_range`（dry-run）与 `deleted`/`audit_id`（apply）结果，所有删除
  前必须先写审计；审计失败整组跳过，dry-run 不写审计、不删行、不移文件。
- `docker/scheduler.py::_cleanup_retention` 固定顺序：写本轮 `RETENTION_CLEANUP` 审计
  （timestamp=now）→ 再删 `audit_logs`/`pipeline_runs` 中 `< cutoff` 的行；本轮审计因
  比 cutoff 新而必然存活。
- 备份保留改用唯一移动原语 `pilotstd/core/retire.py::retire_path`（移入
  `_quarantine/retention/<YYYYMMDD>/`），不再直接删除；无新建表、无迁移号、
  不改变 `VERSION`/`__version__`/`CHANGELOG.md`。

## Schema v92：公告本地搜索 FTS5（PF-01，2026-12-16）

- 新增 `announcement_search_fts`（FTS5 trigram，`rowid=announcement_record.id`）及
  `announcement_record` 增删改触发器；`AnnounceService.search_announcements` 改走
  `MATCH`，移除 4 列前导 `LIKE` + 相关子查询。迁移文件
  `pilotstd/core/db/_migrate_v92_announcement_search.py`，幂等（`IF NOT EXISTS` + 仅补缺）；
  稀疏/跳跃升级库缺公告表或所需列时跳过触发器与回填，不阻断启动。
- 回滚：停止写入后执行 `DROP TRIGGER IF EXISTS announcement_search_fts_ai/au/ad` 与
  `DROP TABLE IF EXISTS announcement_search_fts`，再回退到 v0.275.5；旧版搜索会回落到
  原有 `LIKE` 路径（旧代码不带 v92 迁移）；无需改业务表数据。升级前库备份仍为最终回退点。
- 同步：`docs/architecture/modules/core.md`（schema/子模块数）、`manager.md`/`query.md`
  （本地源与超时）、`docs/onboarding/18-schema-migrations.md` 与 `docs/DECISIONS.md`。

## Schema v93：Win 本机公告收藏（WG-03，2026-12-20）

- `win_announcement_favorites(standard_number TEXT PRIMARY KEY NOT NULL, std_name, source_site, announcement_no, last_record_id INTEGER, created_at, updated_at)`；无 user_id、无外键。 `last_record_id` 仅最近展示快照，公告重解析删除/重建记录后收藏不丢；按标准号关联当前记录，暂时无记录仍保留可取消。
- 迁移 `pilotstd/core/db/_migrate_v93_win_favorites.py` 幂等 `CREATE TABLE IF NOT EXISTS`；`CURRENT_SCHEMA_VERSION=93`。受控回滚 `downgrade_v93(db)` 只 DROP 本机收藏新表，不触碰旧公告/`user_favorites`/`favorite_downloads`；副本库升级→收藏→回滚→重放验证见 `tests/test_local_announcement_management.py`。

## Schema v94：Win 本机查询历史（WG-06，2026-12-20，进行中）

- `win_query_history(id INTEGER PK AUTOINCREMENT, queried_at, source='manual', site, force_refresh, input_count, result_count, inputs_json, results_json)`；无user_id/不写Web。仅用户主动查询worker完成后写一批，详情可离线回看；应用层`DELETE`裁剪到最近200批，受控回滚`downgrade_v94`仅删本表/索引。迁移前备份与回滚后旧表留存由副本测试覆盖（`tests/test_local_query_history.py`）。

## Schema v95：法规域基础表（法规合规 P1-A，2026-12-21）

- 新增 `legal_document`（`UNIQUE(source_site, source_doc_id)`）、`legal_version`、`legal_clause`、`legal_validity`、`legal_source_snapshot`；仅落法规域，不改 `standards`/`file_index`/`standard_validity` 既有权重与唯一键。
- 迁移 `pilotstd/core/db/_migrate_legal_domain.py`（幂等 `CREATE TABLE/INDEX IF NOT EXISTS`；版本号按当时 `CURRENT_SCHEMA_VERSION` 分配，本次分支基线为 95）。本批用 `pilotstd/legal/` 纯逻辑包采集；flk 正文来自官方 DOCX 下载解析，不把详情目录节点当正文。
- 回滚：新增表不参与标准链，回退到迁移前自动备份恢复即可（`Database` 迁移前 `backups/pre_migration_v*_to_v*.bak`）；不存在自动删表迁移。
- 同步：`docs/architecture/modules/core.md` 子模块数（新增迁移文件 +1）；`docs/onboarding/27-implementation-log.md` 记本批验证与边界。

## Schema v96：法规同步台账（法规合规 P1-B，2026-12-21）

- 新增 `legal_sync_run`（运行级：source_site/mode/status/window_start/window_end/total_at_start/page_size/next_page/list_complete/notes_json/last_error）与 `legal_ingest_job`（逐文档：run_id/source_doc_id/row_json/status/attempts/last_error，`UNIQUE(run_id, source_doc_id)`）；两索引 `idx_legal_sync_run_source_status`、`idx_legal_ingest_job_run_status`。只新增，不改 v95 五表。
- 迁移 `pilotstd/core/db/_migrate_legal_sync.py`（幂等）；版本号在整合时按最新 `CURRENT_SCHEMA_VERSION` 分配，本分支基于 P1-A 的 95 暂用 96，合入前 rebase 重分。
- 同步语义：全量/增量按 total_at_start 快照枚举列表、入队前页内去重；`DailyCapReached`/列表瞬态→paused 可续；`--retry-failed` 只把 failed→pending、attempts 不清零、last_error 清空并记 notes；增量水位只认 `completed` 的 incremental 的 window_end；`reconcile` 只补缺失 bbbs。CLI `legal sync` / `legal runs`；Docker 调度 `legal_flk_incremental` / `legal_flk_reconcile` 默认均关闭。
- 回滚：停调度后从迁移前 `backups/pre_migration_v*_to_v*.bak` 恢复；不存在自动删表迁移。

## Schema v97：法规 v6.4 P1 修正（双见证新鲜度 / 来源态 / 每见证结论，2026-12-22）

- 新增迁移 `pilotstd/core/db/_migrate_legal_freshness.py`（幂等补列/建表；整合时按最新 `CURRENT_SCHEMA_VERSION` 动态分配，本分支为 97；不改 v95/v96 旧迁移）。
- `legal_validity` 追加 `list_at`（reconcile 列表 sxx 成功比对时刻）、`detail_at`（detail+官方正文成功时刻）、`last_sampled_at`（校验性抽样命中，仅审计）、`coverage_annotation`（覆盖标注，detail 复检成功清空）；旧行默认空串，不伪造新鲜度。
- `legal_sync_run` 追加 `pause_reason`（daily_cap / max_jobs / circuit_break 等）；`circuit_break` 禁止自动 resume。
- 新表 `legal_source_state`（source_site PK、drift_mode、task_state、state_generation、degraded_at、reconcile_period_days=7、detail_rotation_days=30、last_successful_reconcile_at、sample_state_json 等）：任何来源态/窗口变化在同一 UPDATE 里 `state_generation += 1`。
- 新表 `legal_witness_conclusion`（`legal_document_id + witness_type` 主键，usable_until / at / coverage_annotation / based_on_generation）：使用层唯一新鲜度出口，`usable_until` 单标量；generation 落后即 stale 不可信。首建 state generation=0，首批结论 `based_on_generation=0`（X3）。
- 纯逻辑模块：`pilotstd/legal/freshness.py`（窗口/降级宽限/pending_healthy flip/断供折算与使用层闸门）、`reconcile.py`（列表 sxx 漂移与 null-safe）、`detail_queue.py`（统一复检队列、drift 10% 配额、抽样/确认写入）、`drift_sampler.py`（滚动 4 周/200 样本/连续 2 窗降级建议）。新增 `sync_jobs.py` 为调度装配（从 sync.py 拆出守 G-010）。
- **当前实现边界**：P1 修正核心（schema/新鲜度/闸门/漂移检测/队列）已落代码与单测；全量后追平批次编排、运行期预算/熔断自动接线、统一队列消费 worker、完整 P2 来源仍为待办，详见 `docs/audits/evidence/2026-12-22-legal-v64-p1/README.md`。
- 回滚：停调度后从迁移前自动备份 `backups/pre_migration_v96_to_v97.bak` 恢复；不自动删表/列。

## Schema v98：法规 v6.4 P1 运行期补齐（追平态 / 来源告警 / 日请求预算，2026-12-22）

- 新增迁移 `pilotstd/core/db/_migrate_legal_runtime.py`（幂等；分支 schema 98，整合时按最新 `CURRENT_SCHEMA_VERSION` 动态分配；不改 v95–v97 旧迁移）。
- `legal_source_state` 追加 `catchup_state`（'' / `fill_pending` / `sxx_pending` / `done`）：full completed 后先 fill（只补缺失）再 sxx（列表 sxx 对比）的两类一次性追平阶段，按既有 daily_cap 分日/续跑；它不影响 `usable_until`，不 bump generation。
- 新表 `legal_source_alert`（source_site、kind、message、payload_json、created_at、resolved_at）：熔断、降级/恢复、reconcile paused/failed/skipped、无成功 reconcile 超 1.5×周期、degraded 宽限上界等告警留痕；熔断开放时抑制 stale reconcile 告警。
- 新表 `legal_daily_budget`（day+scope PK、used、updated_at）：单条 UPSERT 原子占用日请求额度，所有运行共享 `scope=all`；flk 采集 `before_request` 用它替代先数后决定，增量/reconcile/复检/抽样同池。
- 运行期模块：在既有 `sync.py`/`sync_jobs.py` 之外新增 `sync_runtime.py`（调度入口、暂停收尾、完成收口，守 G-010）、`catchup.py`（追平两阶段）、`detail_recheck.py`（统一 detail 队列 worker + 抽样）、`monitor.py`（stale reconcile / degraded grace 告警）、`basis_gate.py`（使用层闸门服务单查询读 witness 行+当前 generation）、`budget.py`、`alerts.py`、`feed_contract.py`。
- 行为补齐：`reconcile` 已存在 sxx 比对/漂移→待核→detail 确认、null-sxx 进 detail、degraded 时暂停 sxx 比对、pending_healthy 恢复比对；detail 成功才写 status/evidence/detail_at；sxx=4 到期复检可转现行；抽样只写 last_sampled_at；滚动 4 周/200 样本/连续 2 窗自动 degraded→pending_healthy→healthy 与回流；熔断 `pause_reason=circuit_break`、不自动 resume；`compute_incremental_window` 与 `run_new('incremental')` 双重要求 completed full 与追平完成。
- 回滚：停调度后从迁移前自动备份 `backups/pre_migration_v97_to_v98.bak` 恢复；不自动删表/列。P1 验收逐条与真实小样本见 `docs/audits/evidence/2026-12-22-legal-v64-p1/README.md`。

## 法规合规 P2-A：SAMR 部委来源 + 标准依据提供器（2026-12-23，schema 仍 98）

- **无新迁移**：Task 0 实测 SAMR 官方栏目由 pageNo + 精确 count 分页、run 复用 `next_page/total_at_start/notes_json`、job 复用 `row_json`，故原草案 `cursor_json/total_known` 追加撤回；schema 保持 98，不碰 P1 旧迁移。
- **来源适配层**：新增 `pilotstd/legal/sources/`（`base.py` SourcePage/SourceResult/Protocol、`http.py` 1 QPS+共享日预算+每响应 snapshot、`registry.py`、`samr.py` 四官方栏目、`samr_validity.py` 官方规章有效性目录）；`source_sync.py::SourceSyncService` 负责非 flk 来源的 full/incremental/reconcile/batch、pause/resume、source_state/witness/generation；`source_jobs.py` 装配与调度入口；`docker/legal_scheduler.py` 注册/挂 cron。P1 `LegalSyncService` 与 flk 路径未改。
- **SAMR 来源**：`samr_gz_zjh`（128）、`samr_gz_zjq`（107）、`samr_gz_lhzd`（45）、`samr_normative`（336，动态 count）；正文来自官方详情 HTML（`parse_text_clauses` 与 DOCX 共用）；默认 `待确认`/L1；`legacy` 状态字段仅由 `samr_validity.py` 用 `sjfg` 官方库 `timeValid`（2001 现行有效/2002 尚未生效）唯一匹配回写 L2，冲突/无匹配不倒推。
- **标准依据提供器**：`pilotstd/legal/standard_basis.py` 只读 `standard_validity`，单一 `standard` 见证，`usable_until=next_check_at`（无则远期），不进入 drift_mode 三态；`legal_source_state(standard_basis)` 只用 task_state/generation，`set_standard_basis_enabled`/`bump_standard_basis_generation` 显式 bump；仍过 `evaluate_basis_gate`。
- **配置/默认关闭**：`legal.ministry.enabled`、`legal.ministry.incremental.enabled`、`legal.ministry.reconcile.enabled` 默认 false；`--source` 动态列 flk+SAMR 四栏目；`legal.ministry.enabled_sources` 列四栏目；未开启生产调度。
- **边界**：全量 616 未跑（仅 12 请求小样本）、长跑/全量目录/长周期漂移未验；部委无 sxx 状态漂移采样（仅复用列表/详情见证与 generation）；规范性文件无官方现行目录保持待确认；A5 仅官方 URL manifest（local_path 未实现）；标准公告旧链路未自动回调 generation bump。详见 `docs/audits/evidence/2026-12-23-legal-p2a/README.md`。
## 法规合规 P2-A 收口补口（2026-12-23：A5 local_path / 标准公告 bump / 目录定期重跑 / P2-B）

- **A5 local_path 批次**：`SourceSyncService.run_batch` 接受 `local_path` 条目；必须带官方 `gov.cn` 凭证 URL（`source_url`/`url`/`evidence_url`）、标题、`source_doc_id`；可选固定 `local_file_sha256` 校验。`SamrLocalMixin` 读 DOCX/PDF/HTML，复用 `parse_docx_clauses`/`parse_text_clauses`/`SamrAdapter._persist_collected`，与 URL 批次同一 validity=PENDING/L1、条款/见证/幂等路径；每本地文件写 `legal_source_snapshot(method=LOCAL, http_status=0, fetch_mode=local_file, response_sha256=本地文件 sha)`，`meta_json` 记 local_path/本地 sha/credential/batch/operator/manifest sha；不消耗 HTTP 日预算，不入 Git 大文件。
- **标准公告刷新 bump**：`pilotstd/announcement/_persist.py::persist_batch` 在同一 `BEGIN IMMEDIATE` 公告事务内调用 `bump_standard_basis_generation_on_conn`；公告/缓存写失败回滚时 generation 一并回滚；`test_standard_announcement_bump_v64.py` 覆盖成功 bump、旧见证 stale、失败回滚。
- **SAMR 有效性目录定期重跑**：`run_samr_rule_validity_enrichment` 在同事务内回写 status/evidence 并对 changed 的规章来源 bump generation，提交后 `refresh_source_conclusions`；幂等重跑不变不 bump；新增 `legal_ministry_validity_refresh`（`legal.ministry.validity_refresh.enabled=false`、cron 默认 `0 5 * * 1`）调度入口，默认关闭，走共享日预算/snapshot/single-flight。
- **P2-B 范围口径**：`standard_basis.py` 区分强制 GB 与推荐 GB/T、GB/Z；推荐性需 adoption_basis（法规/强标引用、企业声明、合同、企业制度）+ adoption_evidence，非 GB 编号需 scope_override+scope_evidence，无法确认不引用；详见 `docs/plans/2026-12-23-legal-p2b-standard-scope.md`。
## Schema v99：法规 P3 LLM 接口层（调用日志 / 双预算 / 校验后缓存，2026-12-23）

- 新增迁移 `pilotstd/core/db/_migrate_llm.py`（幂等；分支 schema 98→99，整合时按最新 `CURRENT_SCHEMA_VERSION` 动态分配；不改旧迁移）；**未新增 P4 `compliance_*` 表**。
- 新表：`llm_call_log`（`review_id/review_item_id` nullable 占位、`attempt`、provider/model/prompt_key/version/hash、basis_snapshot_hash、cache_key、cached、input/output_tokens、usage_source、latency_ms、status、error_code、created_at`；不存 payload/prompt 原文/变量/响应体/密钥）；`llm_daily_budget`（`day+scope` 主键、`calls_used`/`tokens_used`/`updated_at`，独立于 `legal_daily_budget`）；`llm_cache`（`cache_key` 主键、prompt/basis/provider/model 元数据、`payload_json` 仅存硬校验通过的模型输出、`created_at/last_used_at/hit_count`）。
- 新增纯逻辑包 `pilotstd/llm/`（加入 `scripts/check_arch_layers.py::CORE_PACKAGES`，受 G-057 约束）：`models.py`（LlmRequest/LlmResponse/LlmCallOutcome/ValidationContext）、`provider.py`（Protocol + DisabledProvider）、`mock.py`（零网络）、`openai_compatible.py`（base_url 切换、单次出站、错误短码）、`registry.py`、`prompts.py` + `prompts/review_basis_v1.json`、`structured.py`（review_finding_v1 硬校验）、`budget.py`（事务原子预占/结算）、`cache.py`、`audit.py`、`outcomes.py`、`service.py`（配置门→缓存→双预算→Provider 重试→硬校验→缓存/留痕）。
- 结构化：`verdict ∈ {no_issue,potential_issue,unverifiable}` 与 findings 相容（no_issue 空 / potential_issue 至少1 / unverifiable 空或仅 unverifiable 类）；`legal_clause_id=null` 仍必须 `basis_snapshot_id` + 逐字 `quote_legal`；终局词仅扫 `verdict`；引文仅 `normalize_quote_text` 空白折叠后的逐字连续子串；未知/未授权字段拒绝；任一错误整条 invalid_output。
- 默认/出站：`llm.enabled=false` 默认，disabled 或 mock 时出站 0；只有显式 enabled=true + openai_compatible + base_url/model 才出站；无 LLM 调度/导入时联网。
- 标准/法规边界：P3 不写 `compliance_*`/不确认 finding/不判报告完成；不改 `legal_*`/标准表；`llm_call_log` 只写元数据；`llm_cache` 本地缓存含引文/模型输出、不是日志。
- 回滚：停调度/人工后从迁移前备份恢复（v98）；迁移测试验证 apply + 备份恢复 rollback，旧表行数不变。
## Schema v100：法规 P4 合规审查 MVP（2026-12-23）

- 新迁移 `pilotstd/core/db/_migrate_compliance_p4.py`（v100，动态下一号）：新增 P4 表 `policy_document` / `policy_clause` / `compliance_review` / `compliance_review_item` / `compliance_finding` / `compliance_basis_snapshot` / `compliance_basis_text` / `legal_obligation` / `compliance_obligation_check`；不改 `llm_*`/`legal_*`/标准表/旧迁移；不建 P5 表。`legal_obligation`/`compliance_obligation_check` MVP 标灰空表，不计覆盖。
- 新纯逻辑包 `pilotstd/compliance/`（加入 G-057 `CORE_PACKAGES`）：`constants`/`errors`/`models`/`scope`/`storage`/`policy_parser`/`snapshot`/`online`/`basis`/`reviewer`/`repository`/`service`/`report`/`events`。`docker/api/compliance.py` 为最小 admin-only 后端 API（`/api/compliance/*`，TestClient e2e；不接 P5 UI/Win）；写端点 G-051 admin + G-043 审计（只记 ID/hash/动作/数量，不记原文/密钥）。
- 数据流转：上传 DOCX/PDF/TXT → PolicyParser 条款树（扫描件/损坏只标 unverifiable/failed，0 条款不造）；review + 每条款 pending item；`BasisRetriever` 本地法规优先，标准/在线 provider 显式注入（默认不注入/不联网）→ `check_document_basis`/`check_standard_basis` 四闸 → canonical 文本内容寻址 `compliance_basis_text` + 冻结 `compliance_basis_snapshot`；`ValidationContext` 仅由真实 DB + 本次冻结快照构建，调用 P3 `LlmService`；P4 二次核对 finding 的 snapshot/引文/URL/status/legal_clause_id，全部通过才落 pending finding；`ok/cache_hit` 按 verdict 映射，非法/预算/Provider/disabled/config 失败非终态可重试。
- 报告/完整性：`completed` 仅当解析成功、≥1 条款、每条款恰一 item、全部 item 终态且无未完成；否则 `incomplete`；finding 初始 pending，仅人工 `confirmed/rejected/fixed`，rejected/fixed 不回退 `reviewed_ok`、不改 item `finding`、不影响 review completed；`partial_coverage` finding confidence 每档降 0.1 且强制人工；无金集质量 `unverified`；不输出终局法律结论。
- 事件/年度：`reconcile_basis_outdated` 从快照反查 review，状态/generation/文本/闸门变化→标 `basis_outdated_at/needs_rereview`，不改快照/报告；旧 review 禁止 retry；重审新建 review（`supersedes_review_id`）；年度 365 天清单 + 建 pending 新 review；**不注册调度**，不改 P1/P2 抓取写入。
- 回滚：停 P4 写入后从 v99 备份恢复；副本库测试 apply + backup rollback，旧表行数不变；不自动 DROP 证据表。
## P5 入口与收尾（2026-12-23）

- Web 完整入口：`/compliance`（admin-only；侧边栏 8.5；`ComplianceView` + `components/compliance/{UploadCard,ReportPanel,FindingCard,AnnualPanel}`）；上传/范围/审查/报告/人工复核/重试/重审/年度/健康状态；错误码统一映射、不显示 `[object Object]`；报告固定免责声明（completed=流程完整≠合规；无金集质量未验证；义务灰显）。
- CLI 真实无头入口：`python -m pilotstd.cli.commands compliance {review,report,retry,finding,annual-due,reconcile-basis,status}`；复用 P4 服务；写操作审计；0/2/1 退出码；临时 host_paths 证据。
- 仅增 3 个 admin 只读 GET：`GET /api/compliance/reviews`、`GET /api/compliance/admin/annual-due`（附 `suggested_scope`/`has_scope`）、`GET /api/compliance/admin/status`（无密钥/base_url/路径）；不改 P4 写/校验/报告语义；年度按最近 scope 走既有 `POST /reviews`（`trigger_type=annual`）；不改 P4 `POST /admin/annual-review` 语义；不新增迁移/设置键/调度/Win UI。
- 真实浏览器 e2e：`web/playwright.compliance.config.ts` + `web/e2e/compliance-review.spec.ts` + `scripts/compliance_e2e_server.py`（临时 PathSet/DB/seed admin+法规/MockProvider；真实 Vite+uvicorn+Chromium；覆盖 completed/finding 人工确认 + disabled/incomplete；截图证据）；真实 CLI 证据 `scripts/compliance_cli_evidence.py`。
- 仅修 P4 默认 API/CLI 构造兼容 `ConfigManager`（`ComplianceService` 不再 `dict(ConfigManager)`；`_public_llm_config` 不再用 `in` 判定）；不改变已验证业务语义；P4 32/综合回归保持。
- 整合：P5 终态 = 整合分支 + 一个 PR + 版本 bump 准备 + CI 绿；**不合并 main/不 tag/不 Release/不部署**，等最终放行。使用说明见 `docs/onboarding/33-legal-compliance-usage.md`。

## Schema v101：归档 PDF 双层化与检索数据模型骨架（2026-12-27）

- 新迁移 `pilotstd/core/db/_migrate_archive_pdf.py`（v101）：新增 `archive_pdf_lineage` / `archive_pdf_job` / `archive_pdf_attempt` / `archive_pdf_page_result` / `archive_pdf_text_index` 五张表与索引；**不改旧表/旧迁移**；本批只做数据模型骨架，未写 A/B 处理、OCR、检索接入、真实库/DB 迁移。
- `archive_pdf_lineage`：`(original_sha256, original_size)` 稳定原始身份；`lineage_id` 为 26 位 ULID；`current_sha256/current_size/current_legacy_file_hash` 对应当前文件；`current_path` 只是 locator（唯一约束仅为同实例定位）；`original_legacy_file_hash`/`current_legacy_file_hash` 是 64 位旧混合指纹（**不是标准 SHA-256**）；`original_key` 非唯一（同内容可多处出现），不以路径做身份。
- `archive_pdf_job` / `archive_pdf_attempt`：`job_key` 由 `lineage_id + pipeline_version + config_snapshot_hash` 派生，**DB 层唯一索引**；job 与 attempt 分离，重试只增 attempt；`status` 六态 + `result_type`（NOOP/A/B/NA）+ `index_state`（含新增 `PARTIALLY_INDEXED`、`SKIPPED` 规范 `NOT_NEEDED`），终态合法组合由 CHECK 约束；状态迁移白名单与 `can_transition_job/attempt` 在 `pilotstd/archive_pdf/state.py`（含 `FAILED(RETRYABLE)→PROCESSING`/`PARTIAL→PROCESSING` 重试；非法迁移由应用层拒绝并留痕）。
- `archive_pdf_page_result`：逐页 `page_kind/effective_chars/coverage_ratio/decision/exempt_reason/ocr_status/indexed`；EXEMPT 必须带原因。
- `archive_pdf_text_index`：按 `lineage_id + current_sha256 + page_no` 关联文字索引的最小契约；不是第二份 PDF，不含 PDF 字节。
- 新纯逻辑包 `pilotstd/archive_pdf/`（加入 G-057 `CORE_PACKAGES`）：`ids.py`（ULID 生成/job_key）、`state.py`（三维度枚举、合法组合、迁移白名单）。实验/测试：`tests/unit/archive_pdf/` 10 passed（含空库迁移、apply/backup restore、约束/唯一索引/幂等、ULID/状态白名单）。
- 回滚：从迁移前备份恢复（v100）；旧表行数/schema 对象不变；不自动 DROP 证据表。文档/范围：仅 schema 骨架；未改真实配置/标准库/DB、未开始 A PoC/阈值原型、未做历史回填。

### Schema v101 · 归档 PDF B 通道第一实现切片（2026-12-27，分支 feat/archive-pdf-model）

- 新模块（均位于 `pilotstd/archive_pdf/`，不新增迁移/不新增生产依赖）：`b_config.py`（显式配置、规范化快照哈希、`index_version` 派生）、`b_guard.py`（签名/加密/提取权限只读检测）、`b_extract.py`（PDFium 文本行→页码/重复行/页眉页脚清理→正文行并集覆盖率；低文字页 72 DPI 空白检测；RapidOCR/ONNX 本地 OCR 适配；逐页判定）、`b_classify.py`（逐页结果→合法终态与失败分类）、`b_repository.py`（血缘/作业/尝试/页结果/文本索引的事务读写）、`b_channel.py`（`index_pdf` 编排入口与 `BIndexResult`）。
- 流程：读取原始字节（真实全量 SHA-256 + 旧混合指纹）→ guard → `BEGIN IMMEDIATE` 登记/复用血缘+作业+新 attempt → 抽取/OCR（不持有写事务）→ 单事务写 `archive_pdf_page_result` + `archive_pdf_text_index` + 收口 attempt/job。原 PDF 只读；guard 跳过不建 attempt；`FAILED(RETRYABLE)`/`PARTIAL` 重试只新增 attempt；`COMPLETED/SKIPPED/PROCESSING/FAILED(PERMANENT)` 幂等复用。
- 终态：全豁免=`SKIPPED/NA/NOT_NEEDED`；全目标页成功=`COMPLETED/B/INDEXED`；部分成功=`PARTIAL/B/PARTIALLY_INDEXED`（job/attempt 的 failure 字段必须 NULL，原因进页级 error_code/attempt.error_detail）；全失败=`FAILED/NA/FAILED`；加密需口令/权限不足=`SKIPPED/NA/NOT_NEEDED`。失败分类：OCR 空/引擎/依赖缺失/PDFium 缺失/抽取异常/收口异常可重试；页数上限/PDF 解析失败永久。
- 页级：`HAS_TEXT` 页落库原始文本行（清理值只用于判定/统计）；`OCR_REQUIRED` 页经置信度过滤后落 OCR 行；空白页过渡映射 `OTHER+EXEMPT+blank_page`；非空白 OCR 0 行记 `OCR_EMPTY_UNEXPECTED` 失败；`ocr_max_pages` 之后记 `OCR_PAGE_LIMIT_EXCEEDED`；首页低文字非空白页标记 `COVER` 但仍 OCR（不沿用 A 的封面豁免，保证扫描封面标题可检索）；本切片不做 DRAWING/TABLE/FORM/OTHER 页型豁免（人工标签不可泛化），相关低文字页会进入 OCR。
- guard：签名允许只读 B；加密仅空用户口令 + 权限允许文本提取时进入 B，否则跳过并记原因（`encrypted_password_required`/`extract_permission_denied`/`encryption_permissions_*`）；允许提取但未置打印/高质量打印位时只索引已有文字层，不做空白检测/OCR，低文字页记 `RENDER_PERMISSION_DENIED`（全被拒 → `SKIPPED/render_permission_denied`，部分有文字 → `PARTIAL`）；guard 标记当前不落 DB 列，回传摘要（含 `render_allowed`）+ 跳过原因。
- 配置：`BChannelConfig` 14 个阈值/资源参数全部必填；规范化快照哈希进入 `job_key`，`index_version = "b-text-v1:" + config_hash[:16]` 隔离不同配置的文本行；修改阈值生成新 job/新索引版本，不覆盖旧结果。
- 测试：`tests/unit/archive_pdf/` **72 passed**（原 10 + 新 62）；迁移相关回归 **213 passed**；`check_all.sh --fast --guards --ci` exit 0；真实试跑：冻结 A_POC 12（89 页）+ guard 5（252 页），**17/17 COMPLETED/B/INDEXED**、失败 0、全部源 SHA 不变（见 `docs/audits/evidence/2026-12-27-archive-pdf-poc/b-channel-slice-result.json`/`b-channel-slice-report.md`）。
- 边界（v1.19 当时）：A 写入器/字体/生产写入器仍未定；B 的检索接入、异步调度、进行中 lease 过期接管、历史回填、真实库/配置/生产均未做；不写真实 DB，不 push/合并。A 仍为 PoC/条件准入；B 为默认落地路径。契约 v0.4 §7 与方案 v1.19 为口径来源；v1.20 已补检索/队列第一版（见下）。

### Schema v101 · B 检索入口与归档后异步队列（2026-12-27，v1.20；v1.21 端到端验证；v1.22 页型豁免评估；v1.26 M4 队列可靠性；v1.27 Win 本地命中；v1.29 残余收口）

- 检索入口：现有 Web 全局聚合搜索 `/aggregate` 唯一入口，不新建页面；`GET /api/query/aggregate` 新增 `local_pdf_hits[]`（页级：`lineage_id/standard_number/standard_name/status/page_no/snippet/file_name`）与 `stats.local_pdf_hits`，外部 `items/sites/reason` 语义不变。
- 后端检索：`pilotstd/archive_pdf/b_search.py::search_local_pdf_text` 只查当前身份（`text_index.current_sha256 == lineage.current_sha256`、`file_status='ACTIVE'`）、本机存在文件；按空白拆词（≤8）全分词 `LIKE` 命中并转义 `%/_`；**v1.29 起**取消 160 行预取窗口、全量流式候选（批 512 行），每页按 `indexed_at DESC, id DESC` 先取最新版本再匹配/评分（旧版本行即使命中也不返回），并支持 `cancel_event`/`timeout_seconds`（SQLite progress handler，`SearchCancelledError`/`SearchTimeoutError`；timeout 仅 SQL 阶段强制，Python 评分阶段只检查 cancel）；`LEFT JOIN file_index` 得标准元数据（缺则 UI 回退 `file_name`）；片段纯文本、默认 120 字符、默认 20 条；不做 FTS/中文分词，不返回路径/PDF 字节/整页正文。
- API 状态/覆盖率（v1.29）：`GET /api/query/aggregate` 新增 `stats.local_pdf_state={status: ok|disabled|unavailable|timeout|error, error}`（`error`：空/`local_search_timeout`/`local_search_failed`/`local_search_settings_invalid`）与 `stats.local_pdf_coverage`（`total_active_pdfs/indexed_active_pdfs/unindexed_active_pdfs/indexed_pages/indexed_chars/jobs{pending,processing,completed,partial,skipped,failed}`，DB 缺失/异常为 `null`）；旧 `local_pdf_hits[]`/`stats.local_pdf_hits` 保留；本地 10s（`LOCAL_PDF_SEARCH_TIMEOUT_SECONDS`）超时/异常降级为本地状态，不阻断外部 `items/sites/reason`。
- 覆盖率/回填（v1.29）：新增 `pilotstd/archive_pdf/b_coverage.py::local_pdf_coverage`（只读 SQL：`file_index` active PDF 为分母、当前身份 ACTIVE lineage 且有文本索引的去重血缘为分子、页/字符同集合、`archive_pdf_job` 按状态计数；不检查文件存在）；新增 `b_backfill.py` + CLI `archive-pdf-backfill`（`pilotstd/cli/commands/archive_pdf.py`；候选=active PDF 且当前身份无可用文本索引；dry-run 只读；批次/限速/state 断点/`--fresh`/脱敏 `--report`；只读 PDF、只经既有 `index_pdf` 写五表与状态、不新增表/迁移/配置键；已索引幂等跳过，不重试既有失败页；退出码 0/1/2）。G-010 有效行：`b_search` 281、`b_backfill` 398、`b_coverage` 72、`cli/commands/archive_pdf.py` 161。
- 打开本地 PDF：`docker/api/archive_pdf.py` 新增 `GET /api/query/local-pdf/{lineage_id}`（`FileResponse` 内联、`no-store`）；只按 lineage 取当前路径，再用 `get_allowed_roots` 取得允许根、`normalize_path` 归一后做包含判断，复核 ACTIVE、存在 PDF；越界/缺失/非 ACTIVE 统一 404；全局认证中间件保护。`scripts/check_response_model_coverage.py` 文件响应豁免清单加入该端点，`docs/governance/gates.md`/`README.md` 同步。
- Web（v1.29 最终）：`AggregateSearchView.vue` 两主标签“外部查询结果 / 本地查询结果”；`AggregateExternalResults.vue` 承载外部结果与站点二级（小标签/摘要/可展开，不进入主标签）；`AggregateLocalPdfHits.vue` 独立展示本地命中、不参与外部合并/排序/高亮；消费 `stats.local_pdf_state`（disabled/unavailable/timeout/error + 重试；未知非 ok 按错误兜底）与 `stats.local_pdf_coverage`（缺失/`null` 隐藏、保留静态提示）；刷新/重试走 `GET /api/query/aggregate`（当前后端无独立本地端点，会重跑外部；局部 loading、防并发、失败保留旧结果）；覆盖提示更新为“本地正文检索覆盖已处理及已回填文件；未回填的历史文件不会出现在结果中”；0 命中/命中/禁用/错误/重试/缺失/越界均真实浏览器验证；旧后端无 `local_pdf_hits` 时只显示外部主标签；三语 key 同步（zh-CN/zh-TW/en）；`stdStatus.ts` 本地状态三语映射、`types/api.ts` 新增 `LocalPdfState`/`LocalPdfCoverage`。**v1.20 的独立命中区+“本地正文检索覆盖已处理文件；历史文件未索引”提示+单区布局为历史口径，已由 v1.29 取代。**
- 异步队列（不新增表/迁移）：`archive_pdf_job` 的 PENDING 行（无 attempt）即队列项；`pilotstd/manager/facade/_archive_pdf_hook.py` 在 `register_moved_standards`（`archive_standards` 的 moved>0 路径，含 notify=False）收集 `outcome∈{moved,word_mirrored}` 且 `.pdf` 的 `to` 入队；钩子异常只告警。入队只读字节哈希+血缘/PENDING 作业（同 job_key 不重复入队）；`archive_pdf.queue.enabled=false` 时不入队。
- worker：`b_queue.drain_pending_jobs` 取最老 PENDING，按 job 快照还原并校验配置哈希，调用 `index_pdf`（PENDING→PROCESSING 单事务认领，多 worker/重复扫描安全）；`b_worker.start_queue_worker` 为进程内单例守护线程，Web 在 Docker lifespan 启动/关闭停止、Win 在 manager 就绪后启动；CLI 只入队待下次 Web/Win 消费。源缺失 → `SKIPPED/source_unavailable`；血缘冲突 → `SKIPPED/lineage_conflict`；未预期异常保留 PENDING。**M4（v1.26）起**：候选合并 PENDING 与到期 `FAILED/RETRYABLE`（最多 3 次自动重试，间隔 30/60/120s；`PARTIAL`/`PERMANENT`/耗尽不重试）；认领写 lease（1800s）并每 600s 心跳续期；启动回收过期 lease（旧 attempt `lease_expired`→job PENDING 或最终 FAILED）；`finalize_run` fencing 旧尝试；终态 `PARTIAL`/最终 `FAILED` 复用既有 `archive_failed` 通知；Win `_quit_app`/备份恢复前停止 B worker；无 lease 的历史 `PROCESSING` 不接管、无运行期周期回收。详见契约 v0.7 §10 与 `m4-*`。
- 配置：`FACTORY_DEFAULTS` 新增 `archive_pdf.b.*` 14 键 + `archive_pdf.queue.*` 4 键 + `archive_pdf.search.*` 3 键；`b_settings.py` 统一读取/校验/组装（`CONFIG_DEFAULTS` 与 `FACTORY_DEFAULTS` 同键同值），`BChannelConfig` 仍无代码默认值；阈值/资源默认与 A_POC/真实试跑口径一致。
- 测试（v1.20–v1.22 当时；最终见下 v1.29 条目与收口验证记录）：`tests/unit/archive_pdf/` **99 passed**（v1.21 的 95 + v1.22 证据契约 4 例）；`tests/test_query_aggregate_local.py` **5 passed**；所选检索/归档回归 **178 passed**；迁移回归 **141 passed**；Web 保持此前 17 例/全量 vitest 1547 passed 口径。真实检索/队列验证见 `docs/audits/evidence/2026-12-27-archive-pdf-poc/retrieval-queue-*`。
- 端到端验证（v1.21，临时实例）：真实 `StandardManager.scan_directory` + `archive_standards(notify=False)` 搬移 4 份冻结样本 → 钩子自动入队 4 个 PENDING（attempt=0）→ 真实 worker 72.03s 完成 4/4 COMPLETED/B/INDEXED；`file_index` 元数据 join 实测命中（AQ 9004-2025、GB 1499.2-2024、GB/T 9019-2015、HG/T 20646.4-1999），`/aggregate` 与 4 个本地 PDF 路由通过；见 `archive-e2e-result.json`/`archive-e2e-report.md` 与方案 v1.21 §5.6。
- 页型豁免评估（v1.22，临时实例）：全量 30 样本/630 页；B 28 COMPLETED + 2 PARTIAL，索引 619 页/514,226 字符；参考阈值 v2 PoC 页型、候选 `DRAWING/TABLE/FORM/OTHER × OCR_REQUIRED` 共 179 页，全部 OCR 成功并索引；若豁免将移除 154,890 字符（30.12%）且不消除 3 个 SCAN 页失败；**结论为不采纳页型豁免、维持现行 B**，FORM 0 页未验证；见 `b-full-30-*` 与方案 v1.22 §5.7。
- Win 真实入口（v1.23 M1，方案 A）：临时 worktree 中真实 `main.py` GUI + CUA 验证“启动→扫描→直接归档→B 入队→worker→DB/index 终态”通过（S08/S12：2/2 COMPLETED/B/INDEXED、11 索引行/3,911 字符）；Win 聚合窗口只有外部站点结果，无本地命中区/打开 PDF 回调、未发现快捷键绑定；缺口记入待排期任务；Win 关闭不停止 B worker 并入 M4。见 `m1-*` 与方案 v1.23 §5.8。
- Web 构建产物（v1.24 M2）：临时 worktree + 本机 uvicorn 挂载真实 `web/dist`，Playwright Chromium 真实登录→`/aggregate` 本地命中 5/6/0→本地 PDF 新标签打开（S08/S12 原始字节 SHA 与冻结原件一致）；59/59 断言。生产构建须注入 `VITE_SUPERUSER_USERNAME=superadmin`（CI Docker 构建口径）；既有本地 dist 无该 env、PROD 下白屏，按 CI 口径重建后通过。见 `m2-*` 与方案 v1.24 §5.9。
- FTS 评估（v1.25 M3）：30 样本合并临时库真实 B 重建与基线逐项一致（28 COMPLETED + 2 PARTIAL、619 页/514,226 字符）；37 条查询 × LIKE-prod/exhaustive、FTS-all/prodlike × 30x/10x/50x（另 10x/50x 合成与 48 例哨兵）；FTS 与 LIKE 集合/Top-20 一致；**160 行窗口截断为主瓶颈（50x 候选页丢失 91.02%、Top-20 重叠 0.308）且 FTS 同窗口不修复**；FTS 长词加速显著（50x FTS 路径 p50 422→26.6ms），短词回退仍走 LIKE，DB 体积约 +95%；结论为当前规模不直接采用、规模/时延成为现实问题时另立实现评估（含窗口/去重/排序/短词/索引生命周期）。不改生产代码/schema/契约/依赖；见 `m3-*` 与方案 v1.25 §5.10。
- 队列可靠性（v1.26 M4）：新增 `b_retry`（重试策略/到期/耗尽）、`b_lease`（owner/TTL context、`AttemptFencedError`、`LeaseHeartbeat`、`recover_expired_leases`、`assert_attempt_active`）、`b_attempt`（拆分 `begin_attempt` 并写 lease）、`b_notify`（`archive_failed` 载荷/发送）；修改 `b_repository`（耗尽门禁/fencing）、`b_channel`（fenced 透传）、`b_queue`（重试候选/lease/心跳/通知/summary）、`b_worker`（启动回收/参数/幂等停止）；Win `_network_ops` 注入 `notification_mgr.send_event`、`_window_lifecycle._quit_app` 与备份恢复路径停止 B worker。**无 schema/迁移/表/列/接口/事件/配置键变更**；`docker/app.py` 未改（复用既有 `notify_system`）。测试：新增 21 单测 + GUI 真实窗口关闭 1 例；`tests/unit/archive_pdf + test_query_aggregate_local` **125 passed**；GUI 选中 **10 passed**；真实临时实例 **17/17 断言**（自动重试至第 4 次最终失败仅 1 次 `archive_failed`；启动回收→attempt2 完成；无 lease 历史 PROCESSING 不接管；旧 attempt 收口被 fencing；真实心跳 lease 前移）；`check_all.sh --fast --guards --ci` exit 0（仅 2 条既有 LANG）。见 `m4-*`、契约 v0.7 §10、方案 v1.26 §5.11。
- Win 聚合搜索本地正文命中/打开本地 PDF（v1.27 历史口径，已被 v1.29 两主标签重构取代；保留记录）：新增 `ui/pages/aggregate_local_pdf.py`（面板、`resolve_local_pdf_path`/`open_local_pdf` 的 ACTIVE/允许根/PDF/存在校验、系统默认查看器打开）与 `ui/workers/aggregate.py::LocalPdfSearchWorker`；`aggregate_search.py` 新增第三页签“本地正文命中”并接入开始/停止（有效行 396→399，G-010 安全）；三语 24 个新键；不新增 schema/接口/配置键/快捷键。检索复用 `search_local_pdf_text`+`search_settings`，本地独立 QThread，外部失败/禁用不清空本地、本地失败不阻断外部；覆盖提示常驻；打开不显示路径、页码仅展示不保证跳页。测试：新增 `tests/gui/test_aggregate_local_pdf.py` 8 例（真实 DB+`index_pdf`、路径校验、状态/回退、打开/取消、对话框集成），相关回归 69 passed；门禁 exit 0。真实 Win 入口（临时 worktree + CUA）：`管道材料` 5 条、`公称直径` 6 条、空词 0 条；SumatraPDF 打开 HGT/GBT（进程命令行核对）；库/DB 未变。残余：查看器内部渲染/跳页未验证（CUA 访问查看器未授权）、截图片段列已遮挡、外部站点不评估正确性、atexit/Windows fatal exception 0x8001010d 噪声未见根因；见 `docs/audits/evidence/2026-12-28-win-aggregate-local-hits/` 与方案 v1.27 §5.12。
- Win 聚合搜索最终结构（v1.29）：`aggregate_search.py` 两主标签“外部查询结果 / 本地查询结果”，外部主标签内嵌“结果列表 / 站点信息”二级页签（`aggregate_search_tabs.py`，46 有效行）；`aggregate_local_pdf.py`（385）+ `aggregate_local_pdf_support.py`（94，路径校验/打开拆出）本地面板：刷新、独立取消、重试、超时/错误分类、覆盖率摘要、单元格 tooltip、可访问名称、打开按钮 tooltip“不保证自动跳到命中页码”；`aggregate_search_semantics.py` 178；覆盖提示更新为“已处理及已回填文件；未回填历史不出现”；`workers/aggregate.py`（126）取消/超时 + `contextvars.copy_context()` 使 worker 内 `tr()`/`format_ui_error()` 与界面语言一致；旧“合并结果/站点明细/本地正文命中”三页签由 v1.29 取代（v1.27 历史记录保留）。G-010：`aggregate_search.py` **386**、`aggregate_local_pdf.py` **385**（均 <400）。
- 可访问性（v1.29）：`BaseTable.setTabKeyNavigation(False)` 使正向 Tab 离开表格到刷新/打开/关闭（方向键仍导航单元格）；本地命中态 strict forward Tab `input→search→main_tabbar→local_table→refresh→open→close`，外部命中态 `input→search→main_tabbar→external_sub_tabbar→result_table→close`，错误态 retry 可达；空格激活打开、真实双击打开；三语×四主题×DPI 36/36；屏幕阅读器未测试（仅 accessibleName/UIA 可用）。
- 打包/迁移 checksum（v1.29）：`desktop/PilotStd.spec` 新增 `pilotstd/llm/prompts`（修复打包 `--cli` 在 import compliance→llm.structured 阶段缺 prompts 的 `FileNotFoundError`）与 `pilotstd/core/db/migration_checksums.json`（迁移源码口径清单，源码/冻结一致）；`_migration_checksum.py` 优先读清单，旧 raw / 旧冻结 `co_code` 哈希自愈（WARNING + 写回 norm），真实源码变更仍 `DatabaseError`，四级校验；清单缺失/损坏降级旧口径并告警；`tests/test_migration_checksum_guard.py` 增 4 例（清单与源码一致、冻结回退、旧冻结自愈、清单库无需源码）。最终 exe 由 packaging 从 `04308ba1` 重建（`verify_win_bundle` PASS、`--selfcheck` 15/15、`--cli` exit 0）；路径/SHA/DB 矩阵以 `p1-01-packaging/README.md` 与 closure report §4.6 为准（旧 `bc9d8a42` 构建 superseded）。
- P3-04 atexit（v1.29）：`_run_main.py` 在 `aboutToQuit` 关闭 LogHandler、`logging.shutdown()` 并从 `logging._handlerList` 移除已关闭 LogHandler 弱引用；5 个源运行环境退出 `atexit LogHandler` 错误 0（CUA UIA 的 `0x8001010d` 另见 P1-04）；打包 exe GUI 退出复测见 `p1-01-packaging/README.md`/closure report。
- 测试/证据（v1.29）：`tests/unit/archive_pdf`、`tests/cli`、`tests/test_query_aggregate_local.py`、`tests/gui/test_aggregate_local_pdf.py`、`test_aggregate_local_pdf_states.py`（状态矩阵 9/9 + P2-09 刷新；覆盖率 SQL 另 1 例）、`test_aggregate_local_pdf_i18n_a11y.py`（三语×四主题×DPI 36/36；P2-04 20 状态×3 语=60；P3-08 tooltip；a11y 3/3）、`test_base_table.py`、`test_migration_checksum_guard.py`、`tests/gui/helpers/aggregate_local_pdf_evidence.py` 等；最终精确计数见 closure report §6/最终日志（较早相关套件 323 passed；`tests/unit/archive_pdf tests/cli` 229 passed；迁移相关 47 passed）。Web：type-check/lint（0 errors/397 warnings）/Vitest 184 文件/1580 tests/build 通过；真实浏览器 e2e 653/653（422/70/62/65/34）；证据目录 `docs/audits/evidence/2026-12-29-win-local-hits-closure/`。
- 边界/未做（v1.29 最终）：FTS/中文分词与短词专项（未采用；50x 短词组 p95 1,083.7ms 略超 1s 目标）；本地命中与外部合并/排序/高亮（D-02 不做）；Win 应用内 PDF 查看器/自动跳页保证（D-01/D-04 不做；CUA 对 SumatraPDF/Edge 授权 `APP_ACCESS_TIMED_OUT`，以进程命令行 + PDFium 渲染 + Web Chromium 查看器替代，未截取 SumatraPDF 窗口）；Web 刷新/重试重跑整轮外部（无独立本地端点）；回填仅临时 30 样本历史库、生产/真实用户库回填未执行（无自动删除回滚；失败页不重试；强杀可留 PROCESSING）；旧跨 Python 版本冻结 DB 需同版本 exe 打开一次自愈或重建（新 DB 用清单 norm）；屏幕阅读器未测试；UIA `0x8001010d` 环境噪声仍在（P1-04）；外部站点正确性不评估（D-05）；运行期周期 lease 回收/多 worker 协调/管理页/人工重试 API/观测面板/通知 outbox、无 lease 历史 PROCESSING 接管、A 生产写入器、真实库/配置/生产部署/签名安装器。契约 v0.8 §11、方案 v1.29 §5.12 与 closure report 为口径来源。

### 2026-12-29 收口验证记录（v1.29，Win 聚合搜索本地正文命中残余 23 项）

> 证据根：`docs/audits/evidence/2026-12-29-win-local-hits-closure/`（总索引 README）；逐项核对与验证摘要见 `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-closure-report.md`；决策见 `...-decisions.md`；清单 v1.2。最终精确计数/门禁结果以 closure report §6 与最终日志为准。

- **Win 真实入口（CUA，`win-final/`）**：最终源码态隔离环境 `env-backfill30`：两主标签/站点二级；`管道材料` 外部 21 条/5/6 站点、本地 5 条（HG/T 20646.4-1999，页 4/5/3/1/2）、状态“现行”、覆盖率“已索引 30/30 份 PDF（619 页）·B 作业：完成 28、部分 2…”；刷新后本地保持 5 条且外部摘要未重跑；SumatraPDF 进程命令行确认打开 `...library\HGT 20646.4-1999 ...pdf`。`env-synthetic`：88 字符文件名 + 空元数据回退文件名、打开合成 PDF、移走文件后打开显示“无法打开本地 PDF：文件不存在或不可访问…”且不启动查看器。`env-empty`：0 命中/覆盖率 0/0/“本地正文未命中”/打开禁用。`env-disabled`：“本地正文检索未启用”、覆盖率隐藏、外部 10 条照常。`env-outside`：越界路径打开被拒并显示失败。en+暗夜黑、zh_TW+护眼绿；5 个源运行环境退出 `atexit=0`，CUA UIA 触发 `Windows fatal exception: 0x8001010d` 各 1 条（P1-04 已知环境交互，另列）。最终打包 exe（`04308ba1` 重建）真实入口与退出同见 closure report §4.1/`win-cua-report.md`。
- **Win pytest-qt（`p2-07-states/`、`p2-03-i18n-a11y/`）**：P2-07 状态矩阵 9/9（空/多页/无元数据长文件名/PARTIAL+FAILED 作业 SQL 对照/禁用/缺失文件/越界/超时重试/通用错误重试）；P2-03 三语×四主题×DPI(default/1.5/2) 36/36；a11y 3/3（strict forward Tab、空格/双击、错误态 retry）；P2-04 20 状态×3 语=60 全过；P2-05 覆盖率 SQL 对照通过；P3-08 tooltip 通过；P2-09 新增索引→手动刷新 1 例通过；既有本地/GUI 15 例通过；ruff 通过；屏幕阅读器未测试。
- **Web（`web-parity/`、`web-e2e/`）**：type-check exit 0；lint 0 errors/397 warnings；Vitest 184 文件/1580 tests；build（`CI=1 VITE_SUPERUSER_USERNAME=superadmin`）通过。真实浏览器（Playwright Chromium，临时回填 30 样本库副本）5 组断言合计 **653 通过、0 失败**（main 422、error 70、disabled 62、timeout 65、missing 34）：两主标签/站点二级、本地状态三语、覆盖率、刷新局部 loading、禁用/error/重试、缺文件/越界 404、刷新后更新/空态；真实 Chromium PDF 查看器渲染截图（HGT 4/5、GBT 4/6、吊车 11/15）；外部站点隔离/应用口径如实记录。
- **检索/超时基准（`p1-03-p2-10/`）**：最终代码 37 查询×30x/10x/50x 候选与 Top-20 均 37/37；p50/p95：30x 15.572/25.021ms、10x 99.164/161.209ms、50x 492.014/769.380ms；旧窗口丢失 18.83%/73.65%/91.02%；50x 短词组 p95 1,083.737ms（>1s 目标、<1.5s 上限）；timeout=10s 对 50x 平均开销 +5.10ms（+1.0%）；极小 timeout 45/45 触发、p50 11.894ms/p95 52.960ms；cancel 置位后最大中止 2.212ms；P2-10 哨兵 48/48（s07/s44 按预期变化）；timeout 仅 SQL 阶段强制。
- **历史回填（`p2-06-backfill/`）**：临时历史库 30 样本全量 30/30 候选（28 COMPLETED + 2 PARTIAL）、619 行/514,226 字符、失败页 S25 p5/S28 p2/p4、墙钟 1575.428s、复跑 0 候选/already_indexed=30、源/库 SHA 不变、integrity ok；**临时实例，不是生产/真实用户库**；harness 曾只更新真实 `data/config.json` mtime 并生成 `.bak`（内容一致、已恢复 mtime/删 `.bak`）；真实 `pilotstd.db` 未打开。
- **打包/DB（`p1-01-packaging/`）**：最终 exe 从 `04308ba1` 重建（`final2/`）；`verify_win_bundle` PASS、`--selfcheck` 15/15、`--cli task --format json` exit 0；DB checksum 矩阵（源码↔exe、旧 M1 DB、旧冻结 DB 自愈）**(a)–(e) 全部 PASS**，见 `p1-01-packaging/README.md` §5 与 closure report §4.6；新 DB 统一清单 norm，旧跨 Python 版本冻结 DB 兼容边界保留。
- **证据/隐私**：新增证据已扫描/脱敏（Win 截图片段列遮挡、Web 截图 mask、JSON 仅计数/长度/哈希/页号；无 OCR 正文/片段/PDF 字节/凭据/真实桌面账号）；旧 2026-12-27/28 证据不改。证据索引 `docs/audits/evidence/2026-12-29-win-local-hits-closure/README.md`、签核 `evidence-review-signoff.md`、`privacy-scan/`。


### 历史 PDF 回填 Web 控制（GOV-06，2027-01-01）

- **入口与边界**：不新开页面/路由/侧栏项；`ArchivePdfBackfillCard` 挂在 `/monitor/tasks?tab=maintenance`
  （运行与维护 → 维护操作），与 `MaintenanceOpsCard`、`CacheMaintenance` 并列。Win 无界面（GOV-05 另项）；
  CLI `archive-pdf-backfill` 保留且参数/退出码/默认 state 命名不变；本轮不执行真实生产回填。
- **API**（`docker/api/archive_pdf_backfill.py`，经 `docker/api/maintenance.py` include；全部
  `@require_role("admin")`，POST 走全局 CSRF；状态/候选检查只读不写审计）：
  - `GET /api/maintenance/archive-pdf-backfill/status`：覆盖率（与 `stats.local_pdf_coverage` 同口径）+
    当前/最近运行（idle/running/completed/failed/stopped/interrupted，残留 running 读为 interrupted）+
    state/report 脱敏摘要；
  - `POST /api/maintenance/archive-pdf-backfill/dry-run`：`ReadOnlyDatabase` + `run_backfill(dry_run=True)`，
    返回候选/已选/续跑/排除计数 + 覆盖率；不写 DB/state/report/status；
  - `POST /api/maintenance/archive-pdf-backfill/start`：请求体 `{"confirm": true}`（`extra=forbid`）；
    后台 daemon 线程启动，HTTP 立即返回；默认从既有 state 续跑；
  - `POST /api/maintenance/archive-pdf-backfill/stop`：仅置停止事件，当前文件完成后收口并保留断点。
- **核心模块**：`pilotstd/archive_pdf/b_web_backfill.py`（`BackfillController` 进程内 threading 单飞、
  路径派生 `paths_for`、dry-run/start/stop/status、运行文件落盘）；`pilotstd/archive_pdf/b_web_summary.py`
  （白名单摘要与运行文件容错读取，从主模块拆出以守 G-010）；复用既有 `run_backfill`/`local_pdf_coverage`/
  `config_from_settings`，不改 CLI 语义、DB schema/迁移、配置键、通知或维护 op 框架。
- **服务端来源**：DB 只取 `mgr.db.path`；库根按 CLI 同口径（`STANDARD_ROOT` → `storage.root_dir` → 默认）；
  B 配置来自 `mgr.cfg`；API 不接受任何客户端 DB/库根/state/report/脚本路径参数。
- **运行文件**（由服务端 `<db>` 派生）：`<db>.backfill-state.json`（与 CLI 默认同名，断点可交接/续跑）、
  `<db>.backfill-report.json`（Web 脱敏报告）、`<db>.backfill-web-status.json`（Web 运行状态，供重启后监控）。
  响应/摘要只含计数/状态/时间/安全错误码，不含路径、items、PDF 正文/片段/凭据；完整异常仅写服务器日志。
- **审计**：`ARCHIVE_PDF_BACKFILL_START`（成功）、`ARCHIVE_PDF_BACKFILL_START_REJECTED`（冲突/失败）、
  `ARCHIVE_PDF_BACKFILL_STOP`、`ARCHIVE_PDF_BACKFILL_STOP_FAILED`；detail 含 `from_ip` 与安全 reason/布尔；
  `status`/`dry-run` 不写审计。
- **错误语义**：`already_running`/`db_not_found`/`library_root_missing`/`config_invalid` → 409；
  `confirmation_required` → 422；`start_failed`/`dry_run_failed`/`stop_failed`/`status_failed` → 500；
  错误体 `{detail:{code,message_key,detail}}`，前端按 `monitor_tasks.backfill.error.*` 三语映射。
- **单飞/并发边界**：`BackfillController` 只保证当前单个 uvicorn 进程内不双跑（`docker/entrypoint.sh`
  无 `--workers`）；多 worker/多副本或 CLI 与 Web 同时运行均不互斥；运行期间不要另起 CLI 回填同一 DB；
  停止在文件边界生效；后台线程使用独立 `Database(db_path)`。详见
  `docs/onboarding/08-known-boundaries.md`「历史 PDF 回填 Web 控制边界」。
- **前端**：`web/src/api/archivePdfBackfill.ts`（4 端点 + 类型，`routeTag` 默认 `/monitor/tasks`）、
  `web/src/composables/useArchivePdfBackfill.ts`（加载/运行中 5s 轮询/卸载清理/二次确认/动作/错误映射）、
  `web/src/components/ArchivePdfBackfillCard.vue`（覆盖率/运行状态/断点与报告摘要、候选检查、确认后启动、
  请求停止、刷新）；三语 `monitor_tasks.backfill.*`；`MonitorTasksView.vue` 维护标签并列挂载并透传
  `routeTag`；G-051/G-064/G-055/G-010 纳入门禁（`b_web_backfill.py`、`b_web_summary.py`、卡片、组合式均
  ≤400 有效行）。
- **测试**：`tests/test_api_archive_pdf_backfill.py`（admin/CSRF/审计、服务端来源、confirm/extra forbid、
  冲突/错误映射、真实临时 DB dry-run/start、API+controller 单飞/stop、后台失败、脱敏）；
  `tests/unit/archive_pdf/test_archive_pdf_b_web_backfill.py`（控制器单飞/停止/失败/残留 running/摘要白名单/
  默认参数）；`web/src/api/archivePdfBackfill.test.ts`、`web/src/components/ArchivePdfBackfillCard.test.ts`、
  `web/src/views/MonitorTasksView.test.ts`。真实 start 集成在本地以替换 `extract_document` 规避未安装的
  原生 `pypdfium2`，guard/事务落库/state/report 全走真实实现；CI 后端作业安装 `docker/requirements-docker.txt`。
- **未验证/边界**：真实生产回填、真实后端浏览器路径、多 worker/CLI 并发、Web 启动后的长时间运行与真正
  中断恢复未验证；本轮不 push/合并/部署/写生产。

### 2026-12-30 第二轮：本地检索运行期埋点、阈值 CLI 与遗留项（v1.31）

- 代码 `c193b9ad`：`pilotstd/archive_pdf/b_search_metrics.py`（追加/校验/读回 JSONL）、`b_search_thresholds.py`（窗口汇总/来源分项/阈值判定）；`b_search.py::search_local_pdf_text(..., source=...)` 在 `win`/`web` 记录；Win 面板 `aggregate_local_pdf.py` 与 Web `docker/api/query_aggregate.py::_local_pdf_result` 分别传来源；无来源测试/基准不记录。新增只读 CLI `archive-pdf-search-metrics`（`pilotstd/cli/commands/archive_pdf.py`；`--metrics-file/--window-days/--db/--format`）。
- 存储：默认 `host_paths.current().data_dir/metrics/local_pdf_search_metrics.jsonl`（env `PILOTSTD_LOCAL_PDF_SEARCH_METRICS_FILE` 或 CLI 覆盖）；独立 JSONL，写入 `win_query_history` 或业务表之外；无 schema/迁移/配置键/API 响应字段。记录 13 字段（schema/ts/source/query_chars/term_count/term_lengths/is_single_char/is_short_word/duration_ms/matched_pages/returned_hits/limit/outcome）；不接收/不落盘查询原文/词面/片段/路径/用户标识；同步 best-effort 追加（锁+flush+fsync，失败仅告警）；`duration_ms` 不含写盘耗时。
- 阈值：规模 25,000 行/20,000,000 字符；单字时延 p95>1,000ms 连续两个 7 天窗口（各≥20）或任意>1,500ms；频率占比≥10%（全部检索≥20）或≥50 次/日，且成功单字命中页 p95≥1,000 页（样本≥20）、总检索/命中页样本各≥20；时延含全部 outcome、命中页仅 ok；1,000 页为新增操作化门槛；达到阈值只建议评估、不自动切换 FTS。`--window-days` 非 7 天为探索性。
- 遗留项：UIA `0x8001010d` 定性为外部 UIA 读取 Qt 树时的间歇性工具/环境交互输出（Qt/COM 根因未定位；日志计数 2026-12-29 读树后 1、2026-12-30 exe CUA/Narrator 后 0；无功能影响；接受并文档化，复评触发另立）；Web 极端 timeout 定性为协作式 SQL 阶段 10s 预算在超大单行 LIKE 下不可硬保证（合成 5×600MB：进程内 18.68s、浏览器端到端 41.9–47.2s；正常约 1.7–6.4ms；状态/重试/外部独立性正确；接受并记录 + outcome/耗时埋点，未来触发另立硬化）。两项均未以代码消除；与 `b_search` 搜索链路/依赖不改。
- 验证/证据：`docs/audits/evidence/2026-12-30-fts-telemetry/`（真实 Web/Win 记录、CLI、合成阈值触发、隐私扫描、只读 DB SHA 不变、310 passed 日志）；`docs/audits/evidence/2026-12-30-legacy-items/`；分析 `docs/plans/2026-12-30-archive-pdf-legacy-items-analysis.md`。打包 exe 尚未含新埋点/CLI；合并仍暂缓、未 push/部署/写生产。

### 2027-01-02 GOV-12：fetch_failures 时间语义改为显式 UTC（无 schema/迁移变更）

- 三个写入点显式写 `created_at`（`time_utils.iso_now_utc()`，秒级 `+00:00`），不再依赖 SQLite `CURRENT_TIMESTAMP`；不改表结构、不新增迁移、不改 v73 迁移本身。
- 历史 v73 误标与 UTC naive 行的只读盘点/修复脚本/回滚见 `docs/ops/repair-fetch-failure-timestamps.md`；副本库 apply+rollback 已验证，**生产未执行**（DEP-02，待窗口）。
