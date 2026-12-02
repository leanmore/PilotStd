# Web / Win / 公用模块 架构矩阵分析报告（2026-12-02）

> 触发：用户纠正——**Win 端是单文件便携版（Portable Exe），没有"安装目录"概念**；用户可放在任意有读写权限的
> 目录双击运行。此前评估把 Win 当"传统安装式桌面软件"（Program Files/UAC/安装目录）属基础认知错误。
> 本报告以"公用内核 / 服务端外壳 / 桌面前端外壳"三层重构顶层设计，作为 B0.5 权限、B0.6 网络及后续
> B2~B5 的**唯一架构依据**；并给出边界越权的现存代码与门禁方案。
> 关联：`2026-12-01-win-crossplatform-alignment-whitepaper.md`、`2026-12-01-win-privilege-decoupling.md`、
> `2026-12-01-win-network-foundation-design.md`、`2026-12-01-win-permission-model-assessment.md`。

## 〇、结论先行

1. 这套系统的本质：**一个纯逻辑内核（Core Engine）+ 两个宿主外壳（Server Host / Desktop Host）**；
   Web 与 Win 不是"两个系统"，也不是"同一个 App 的两个皮肤"，而是**同一引擎的两个宿主**；
2. 三层边界必须靠**依赖方向**保证，而不是靠约定：`Core` 不 import `fastapi/starlette`、`PyQt6`、`docker.*`；
   `Server`/`Desktop` 可 import `Core`；两端外壳之间**零 import**；
3. 两端外壳的通信当前是"**同进程函数调用**"，不是 HTTP；未来若支持"Win 作为 Web 客户端"再引入 HTTP，
   但不改变 Core 的纯净性；
4. Win 是**单文件便携版**：路径解析顺序严格为 `exe 同级目录 → %APPDATA%/PilotStd → %TEMP%/PilotStd`，
   逐级静默写探测；**全部不可写时弹窗拦截并优雅退出**（绝不静默半死/写注册表/要求安装）；
5. 现存 3 处越界（详见 §六）：`core/notification_aggregator.py` 懒加载 PyQt6、`query/defense_probe_report.py`
   import `docker.manager`、`core/config/paths.py` 把宿主路径策略写进核心；B0.5/B0.6 顺手修前两类，
   路径策略在 B0.5 拆为宿主端口。

## 一、判定方法（可复核证据）

- 入口扫描：`main.py`（桌面入口）、`docker/app.py`（服务入口）、`scripts/**`（运维脚本）、`pilotstd/cli/**`（主机中立 CLI）；
- 依赖扫描：`git grep` 统计各层 `import` 关系（`PyQt6`/`fastapi`/`docker.*`/`pilotstd.ui`/`pilotstd.platform`）；
- 规模实测（截至 2026-12-02，Python 文件数/行数）用于判断"公用层实际重心"：

| 模块 | 文件 | 行数 | 归属层 |
|---|---:|---:|---|
| `pilotstd/core` | 159 | 28,761 | **Core**（含 DB/迁移/状态/审计/配置/通知域/工具） |
| `pilotstd/query` | 67 | 13,576 | **Core**（含 1 处越界见 §六） |
| `pilotstd/manager` | 40 | 7,039 | **Core**（门面编排） |
| `pilotstd/download` | 13 | 2,111 | Core |
| `pilotstd/scan` | 18 | 2,088 | Core |
| `pilotstd/announcement` | 27 | 4,053 | Core |
| `pilotstd/announce` | 5 | 743 | Core |
| `pilotstd/organizer` + `pipeline` + `quality` + `services` | 12 | 1,357 | Core |
| `pilotstd/task` + `tasks` | 11 | 2,122 | Core（任务定义/状态/指标；执行器属宿主） |
| `pilotstd/monitor` | 12 | 3,224 | Core（维护框架/数据修复/巡检） |
| `pilotstd/i18n` + `constants` | 3 | 168 | Core（三语词典/常量） |
| `pilotstd/platform` | 3 | 362 | **Desktop**（桌面平台专属，允许 Qt） |
| `pilotstd/ui` | 87 | 13,649 | **Desktop Host** |
| `pilotstd/cli` | 15 | 611 | 主机中立入口适配（脚本/运维） |
| `docker` | 68 | 14,361 | **Server Host** |
| `desktop` + `main.py` | — | — | Desktop 入口/打包 |

> 结论：**约 3/4 业务代码在 Core**；Web 独有约 14k 行、Win 独有约 14k 行，体量相当，都只是"外壳"。
> 架构重心应在 Core 契约与两端适配器，而不是在 UI 里补业务。

## 二、第一层：Core Engine（纯公用内核）

### 归属模块（应保持纯净）
`pilotstd/core`（DB/迁移/状态/审计/配置/通知域/工具）、`pilotstd/query`、`pilotstd/download`、`pilotstd/scan`、
`pilotstd/announcement`、`pilotstd/announce`、`pilotstd/organizer`、`pilotstd/pipeline`、`pilotstd/quality`、
`pilotstd/services`、`pilotstd/task`+`pilotstd/tasks`（定义与状态）、`pilotstd/monitor`、`pilotstd/manager`、
`pilotstd/i18n`、`pilotstd/constants`。

### 纯净规则（可被门禁检查）
| 禁止 | 原因 |
|---|---|
| `import PyQt6.* / PySide6.*` | Core 必须能在无 GUI 的容器/CLI/无头环境运行 |
| `import fastapi / starlette` | Core 不感知 HTTP 框架；DTO/鉴权在 Server |
| `import docker.*` | Core 不得反向依赖宿主入口 |
| `import pilotstd.ui.* / pilotstd.platform.*` | Core 不得反向依赖桌面外壳 |
| 读写 `sys.frozen`/`sys.executable`/`APPDATA`/`/app` 等宿主路径 | 路径策略通过注入的 Host 端口获得 |
| `input()`/`print()` 作为业务输出 | 输出通过事件/回调/日志端口 |

### Core 对宿主的契约（端口 Ports，注入而非 import）
| 端口 | 现状 | 目标 |
|---|---|---|
| **StoragePathsPort**：config/data/logs/db/backups 路径 | `core/config/paths.py` 内嵌 frozen/APPDATA 分支（越界，§六） | Win/Server 各自实现；Core 只接受 `PathSet` |
| **AuditSinkPort**：审计写入（Web=user_id，Win=Windows 账户） | `core/audit.py::write_audit` 直接读 ContextVar + 全局 db path | 抽出 `AuditPort(action, resource, detail, actor)`；两端注入 |
| **NotificationPort**：事件构建 + 渠道发送 | `core/notification/*` 已分层为 builder（纯）+ channel（IO）+ manager（编排） | 保持；Win 增加"托盘/Toast 展示适配器" |
| **ProgressPort**：阶段/条目回调 | manager 的各 `progress_callback/on_result` 回调已有 | 保留为契约，UI/Worker 实现 |
| **Clock / ID / BackupPort** | 备份函数由 Server 传入 `backup_fn`（maintenance_ops.apply 已支持） | Win 同样注入 `db.backup` |

### Core 内部子层（允许的依赖方向）
```
core（模型/DB/状态/配置/审计/工具）
  ↑
query / scan / download / announcement / organizer / pipeline / quality / services
  ↑
manager/facade（编排：Mgr 对象、阶段编排、通知触发）
```
- `core` 不得 import 上层业务模块（例外：`core/notification` 作为"领域服务"被 manager 调用，但其 builder 不得
  import query/download 等业务模块——目前是否如此见 §六待查项）；
- `manager` 是两端唯一允许的"编排入口"；任何宿主不得绕过 manager 直接写 DB/文件（CLI 除外，CLI 亦经 manager）。

## 三、第二层：Web 端独有（Server Host）

### 归属
`docker/**` 全部：`api/**`（FastAPI 路由/DTO/response_model）、`app.py`（应用生命周期/中间件）、`auth.py` +
`auth_state.py` + `api/_identity.py`（JWT/RBAC/CSRF/用户表）、`scheduler.py`（常驻 Cron/间隔任务）、
`storage.py`/`volume`、`Dockerfile`/`compose`、静态资源与 CSP 配置。

### Server 独有职责（不得下放到 Core）
- **身份与鉴权**：登录、JWT、角色（admin/user）、`require_role`、CSRF、Cookie 会话；
- **多用户隔离**：user_id 作用域、用户偏好、收藏/历史按用户；配额与并发限制；
- **常驻调度**：APScheduler（cron/interval）、进程级单例、开机即跑；下载失败队列的每分钟 drain；
- **HTTP 契约**：RESTful API、response_model、OpenAPI、前后端 DTO 校验；
- **部署与运维**：健康检查（/api/health）、Docker 卷、日志/备份目录策略、反向代理兼容。

### 与 Core 的通信
- 同进程函数调用（FastAPI handler → `manager` / `maintenance_ops`），**不经过 HTTP**；
- Server 负责把"请求上下文"翻译为 Core 需要的参数：`user_id`（审计）、actor、UTC 时间；
- Server 不得把 FastAPI 对象（Request/Response）传进 Core；Core 不感知 HTTP。

## 四、第三层：Win 端独有（Desktop Host，单文件便携版）

### 归属
`main.py`（入口）、`pilotstd/ui/**`（MainWindow/页面/控件/workers/qt_lifecycle/主题）、
`pilotstd/platform/**`（`notify.py` 托盘、`updater.py`、`frozen.txt` 等）、`desktop/**`（PyInstaller spec/图标）、
`pilotstd/ui/...` 内的 CrashHandler（目标）、Explorer 集成（目标）、TaskRunner（目标）。

### 便携版（Portable Exe）特殊设计——本报告最重要的纠正
**不存在"安装目录"**。`sys.executable` 所在目录可能是：桌面、下载、U 盘、只读共享、Program Files（用户选择）。
因此：

1. **路径解析顺序（逐级静默探测，绝不可写才拦截）**
   ```
   base = dirname(sys.executable)                    # 便携模式优先（exe 同级 data/config/logs）
        → %APPDATA%\PilotStd                        # 用户目录回退（默认推荐）
        → %TEMP%\PilotStd                            # 最后兜底（一次性/受限环境）
   每一级：makedirs(exist_ok) + 写测试文件 `.write_test` → 删除；
   全部失败：QMessageBox.critical("无法创建可写数据目录…请将 exe 移到有写权限的目录") + 优雅退出（不写入注册表/不装服务）
   ```
2. **不得依赖**：CWD、注册表、Program Files 写权限、UAC 提权、Windows 服务、系统 PATH、安装器；
3. **数据跟随规则**：便携模式（exe 同级 data 可写）下 config/db/logs/backups/models 全部在 exe 同级；
   回退模式下全部在 `%APPDATA%/PilotStd`；**迁移**：首次启动检测到两处都有数据时，以"最近修改/版本更新"为准并提示，
   `portable.flag` 显式记录用户选择（避免 exe 被移动后数据丢失）；
4. **单实例锁**：锁文件放在**实际解析出的 data 目录**（不是 exe 目录），避免只读 exe 目录无法建锁；
5. **崩溃日志**：写到实际 data 目录的 `logs/crash-*.log`（exe 目录只读也能写）；
6. **自动更新**：新 exe 下载到 `%TEMP%`，用批处理替换；仅当 exe 目录不可写时才请求 UAC 提权（可选路径，不再是主路径）；
7. **清理/卸载**：无安装器 → 提供"清理数据目录"入口；卸载 = 删除 exe + 可选删除数据目录。

### Desktop 独有职责（不得下放 Core）
- 直接本地文件读写/拖拽/资源管理器集成（`explorer /select`、`os.startfile`）、长路径/UNC/只读处理；
- 系统托盘常驻、窗口生命周期、主题/QSS、DPI/多屏；
- UI 异步 Worker（QThread/TaskRunner）、进度/取消、UI 状态；
- 本地 Crash 捕获/崩溃弹窗/安全模式；DPAPI 本地凭据；本地审计（Windows 账户）；
- 网络状态感知/离线模式 UI（B0.6）；本地调度（retry drain QTimer）。

### 与 Core 的通信
- 同进程函数调用：`MainWindow → manager/facade`；UI handler 不直接写 DB；
- 宿主能力通过 Ports 注入（StoragePaths/Audit/Notification/Backup）；
- 未来"Win 作为 Web 客户端"才引入 HTTP（不在本阶段范围）。

## 五、层间通信矩阵与数据契约

| 调用方向 | 是否允许 | 方式 | 备注 |
|---|---|---|---|
| Server → Core | ✅ | 同进程函数调用 | API handler → manager/maintenance_ops |
| Desktop → Core | ✅ | 同进程函数调用 | MainWindow → manager；worker 内调用 |
| Core → Server | ❌ | — | Core 不 import docker/*；需要宿主能力走端口 |
| Core → Desktop | ❌ | — | Core 不 import ui/platform |
| Server ↔ Desktop | ❌（当前） | — | 零 import；未来 HTTP 客户端模式另行设计 |
| Core 内部 | ✅ | 见 §二子层方向 | 上行允许，下行禁止 |
| scripts → 任意 | ✅（受限） | 运维脚本可 import 两边 | 只读/工具，不参与运行时架构 |

**数据契约**：
- **SQLite Schema**（迁移链 v1..v81）：两端共享的唯一持久化契约；Server 与 Desktop 各自持有同一 schema；
- **通知事件规格**（`core/notification/event_spec_data.py`、三语文案）：两端共享（展示渠道不同）；
- **API DTO**：仅 Server 拥有；Desktop 不消费（未来 HTTP 模式另定）；
- **配置键 schema**（`core/config/settings_schema.py`）：两端共享，`ConfigManager` 为唯一读写入口。

## 六、现存越界与修复（B0.5/B0.6 落地项）

| # | 越界 | 证据 | 影响 | 归属修复 |
|---|---|---|---|---|
| V1 | Core 懒 import `PyQt6`（桌面托盘桥） | `core/notification_aggregator.py:441`（`from PyQt6.QtCore import QCoreApplication, QTimer`，有 try/except 回退） | Core 被 Qt 污染；无头环境靠异常兜底 | B0.5 迁出到 `platform/desktop_bridge.py`，Core 只保留纯计数/pause 状态 |
| V2 | Query 模块 import `docker.manager` | `query/defense_probe_report.py:179`（`from docker.manager import get_manager`） | 反向依赖宿主，CLI/桌面导入即失败风险 | B0.6 改为注入 `manager_provider`（默认 None）或下沉到 `docker/api` 调用方 |
| V3 | 宿主路径策略写进 Core | `core/config/paths.py` 的 `is_frozen()/APPDATA/exe_dir` 分支 | 便携版/服务端路径混在一处，易再犯"安装目录"假设 | **B0.5** 抽 `StoragePathsPort`：Server 用 volume/env，Desktop 用 `exe→APPDATA→TEMP`；Core 只接受解析结果 |
| V4 | 审计写全局 db/ContextVar | `core/audit.py::write_audit` 读 `get_db_path()` + `get_current_user_id()` | Win 无请求上下文、无 Cookie；身份靠 None | **B0.5** 抽 `AuditPort`；两端注入 actor（Web=user_id，Win=Windows 账户） |
| V5 | Core 内 `notification_aggregator` 与 `platform/notify` 双托盘桥概念混用 | `core/notification_aggregator.py` 模块 docstring、`platform/notify.py` | 概念漂移 | B0.5 文档定界：pause/count 状态在 Core，Qt 定时/托盘在 Desktop |
| V6 | 无门禁防越界 | 无 `check_arch_layers.py` | 后续 AI/人都会重新犯 | B0.5 新增脚本 + 单测；B0.6 后接 CI（主线做） |

### 边界门禁草案（B0.5 交付脚本，不接 CI 由主线接）
`scripts/check_arch_layers.py`：
- 规则：`pilotstd/{core,manager,query,download,scan,announcement,announce,organizer,pipeline,quality,services,task,tasks,monitor,i18n,constants}` 禁止 import `PyQt6/PySide6/fastapi/starlette/docker.*/pilotstd.ui/pilotstd.platform`；
- `pilotstd/ui/**` 禁止 import `docker.*/fastapi`；
- `pilotstd/platform/**` 允许 Qt，禁止 import `docker.*/fastapi`；
- `docker/**` 允许 import `pilotstd.*`；
- 支持基线豁免清单（V1~V5 整改前 2 条，修复后清空），输出可读违规；
- 单测覆盖规则命中/豁免。

## 七、便携版路径与权限诊断（替代"安装目录/UAC"模型）

| 场景 | 旧（错误）假设 | 新设计 |
|---|---|---|
| 用户把 exe 放桌面 | 安装目录=Program Files，需管理员 | exe 同级可写→便携模式，数据在 exe 同级 |
| exe 放 U 盘只读 | 提权改 Program Files | exe 同级不可写→静默回退 `%APPDATA%` |
| 受限账户/无 APPDATA | 报错退出 | 再回退 `%TEMP%`；全失败才弹窗拦截并退出 |
| 权限诊断 UI | 无 | 设置页展示：当前数据目录/来源（便携/APPDATA/TEMP）、可写性、磁盘空间、迁移入口 |
| 危险操作权限 | 仅管理员 | **便携单用户：当前 Windows 用户即操作者**；不做 UAC/RBAC；危险操作 = 二次确认 + 自动备份 + 本地审计（Windows 账户） |
| UAC | 必需 | **仅更新替换 exe 且 exe 目录不可写时**才可能用到；正常运行零提权 |

## 八、对 B0.5 / B0.6 的架构约束（编码必须遵守）

**B0.5（权限/路径/审计底座）**
1. `StoragePathsPort` 抽离 + Desktop 实现 `exe→APPDATA→TEMP` 三级探测 + 全失败弹窗退出（设置页可见）；
2. `AuditPort` + Desktop 注入 Windows 账户 actor（`user_id=None`，detail.actor）；Web 侧保持 user_id；
3. V1/V5 迁移：Qt 桥从 Core 移到 `platform/`；Core 只保留纯状态；
4. DPAPI 凭据；单实例锁在 data 目录；本地危险操作审计（归档/清理/备份/更新）；
5. `scripts/check_arch_layers.py` + 单测。

**B0.6（网络底座）**
1. 网络状态/离线策略/retry drain 全部在 **Desktop 层**（`platform/network_state.py` + `ui/runtime/`），
   Core 只提供"失败原因/可重试判定/缓存查询"纯函数；
2. V2 修复：`query/defense_probe_report.py` 不再 import `docker.manager`，改注入；
3. 不引入"Web 后端健康检查"依赖（便携版无后端概念）；
4. stale 缓存回退在 Core 查询层实现（`QueryResult.cache_state/cached_at`），离线 UI 在 Desktop。

## 九、演进与迁移顺序

```
B0.5 架构底座（路径端口/审计端口/Qt 桥迁出/DPAPI/单实例/边界门禁）
  ‖ 并行
B0.6 网络底座（状态机/离线策略/retry drain/stale 缓存/V2 修复）
  ↓
B2 聚合搜索窗口（消费 Core 聚合服务，Desktop 展示）
  ↓
B3 逐条状态/任务链路/下载队列（Core 已有，Desktop 接线）
  ↓
B4 通知原生 Toast/维护 ops/支持包（Desktop 展示适配 + Core 能力）
  ↓
B5 DS/DPI/a11y/生命周期收口
```

## 十、待用户确认

1. 三层边界与"零 import 跨宿主"是否认可？
2. 便携版路径链 `exe 同级 → %APPDATA% → %TEMP%`、全失败弹窗退出是否认可？
3. 危险操作不再做"仅管理员"，改为"确认 + 备份 + 审计"是否认可？
4. B0.5 顺带修 V1/V3/V4、B0.6 顺带修 V2 是否授权？（均为去耦重构，不改业务语义）
