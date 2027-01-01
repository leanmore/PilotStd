# 模块文档：UI 主窗口（MainWindow）

| 属性 | 值 |
|------|-----|
| 模块路径 | `pilotstd/ui/main_window/` |
| G-031 映射 | `pilotstd/ui/main_window/` |
| 核心类 | `MainWindow(QMainWindow)` |
| 子模块数 | 14 个 parts + 14 个 Handler |
| 总行数 | ~1,700（main_window + parts） |
| 状态 | 活跃 |

## 模块职责

PilotStd 桌面端的主窗口界面，提供三段式布局（文件树 / 工作表 / 操作日志），作为所有用户操作的视觉入口和结果展示层。通过 Handler 组合模式（非 Mixin 继承）将业务逻辑委托给 `MainWindowCore` 及 14 个 Handler。

## 架构

```
MainWindow (QMainWindow)
├── 布局
│   ├── 左侧: 文件导航树 (200px)
│   ├── 中间: 工作表格 (stretch)
│   └── 右侧: 操作日志 (240px)
├── MainWindowCore (组合容器)
│   ├── ScanUIHandler        — 扫描触发与进度
│   ├── QueryUIHandler       — 查询结果展示
│   ├── DownloadUIHandler    — 下载队列管理
│   ├── ArchiveUIHandler     — 归档操作
│   ├── AutoHandler          — 自动流水线
│   ├── AnnounceUIHandler    — 公告界面
│   ├── SettingsHandler      — 设置面板
│   ├── ExportHandler        — 导出
│   ├── CleanupHandler       — 清理
│   ├── DialogHandler        — 对话框
│   ├── FileDialogHandler    — 文件选择
│   ├── ThemeHandler         — 主题/语言/图标
│   └── UISetupHandler       — UI 组装
└── parts/ (方法注入)
    ├── _actions_ops.py      — 菜单动作；`_init_manager()` 是门面就绪点（W2 在此接托盘事件出口；
    │                          v0.260.0 起初始化失败走可见降级 + 「帮助 → 打开诊断信息」入口）
    ├── _delegate_ops.py     — 业务委托
    ├── _table_ops.py        — 表格操作
    ├── _file_tree_ops.py    — 文件树操作
    ├── _query_ops.py        — 查询操作
    ├── _theme_ops.py        — 主题操作
    ├── _ui_setup_ops.py     — UI 组装/托盘；`_TrayEventBridge` + `_wire_tray_event_sink()`（W2 按端分流）
    └── ... (共 14 个)
```

- **文件树失败可见性（2026-10-17，体检 D-8 第 5 批）**：`_file_tree_ops` 的驱动器就绪回调在 sip 不可用/树已析构时直接 return（原实现无任何痕迹）、图标设置失败与单条目 `OSError` 被 `pass`；现统一补 debug 日志。契约由 `tests/gui/test_file_tree_ops_logging.py` 锁定。

- **UI 关闭/主题/事件总线的失败可见性（2026-10-17，体检 D-8 第 8 批）**：`_ui_setup_ops` 的 SIGTERM 注册失败、聚合器关闭失败，`event_bus` 的 reset 期 `processEvents` 与重复取消订阅，`_cleanup` 的目录扫描/清只读，`themes` 的 DWM 深色标题栏，均由 `pass` 改 debug/warning；契约由 `tests/gui/test_event_bus_logging.py` 锁定。

- **UI 处理器失败可见性（2026-10-17，体检 D-8 第 11 批）**：`_settings` 读取 `auto_pause_enabled` 失败、`scan_flow_engine` 的结构化解析失败、`_export_ops` 导出文件列表的单条失败，均由 `pass` 改 debug。

- **D-16（同日）**：`qt_lifecycle.is_qt_alive` 的 `isdeleted is None` 防御分支去掉 `# pragma: no cover`，由 `tests/gui/test_qt_lifecycle_logging.py` 增例覆盖（无 PyQt6/sip 时视为存活）。

- **D-17 完全收口（2026-10-18）**：删除 `pilotstd.ui.main_window` 的 mypy 豁免。`_WindowLifecycleMixin` 在 `TYPE_CHECKING` 期以 `QMainWindow` 为基类（运行时仍 `object`，MRO 不变），并显式声明 `_mgr/_tray/_project` 等属性与 `_save_*` 方法类型；`QMenu.addAction` 统一经 `_add_action()` 收窄 Optional；事件签名改为 `QEvent | None` / `QCloseEvent | None`。`mypy --platform=linux pilotstd docker` 0 errors。**补（同日）**：CI 使用 Python 3.12 typeshed，`_pick_folder` 与 `_confirm_update_available` 各有一处 `no-any-return`（本地 3.14 不可见），分别用 `isinstance(path, str)` 与 `bool(...)` 收窄。**D-16 收口（同日）**：`_run_main.run()` 与 `_query_ops._do_pending_query` 的 `# pragma: no cover` 已移除，分别由 `tests/gui/test_run_main.py`（替身验证启动顺序）与 `tests/gui/test_pending_query_flow.py`（就绪/取消/无标准号三分支）覆盖；生产代码 pragma 归零（仅保留 5 处 `TYPE_CHECKING` 类型专用豁免）。**D-16 收尾**：`_actions_ops` 的 watchdog 分支与更新检查异常分支、`qt_lifecycle._sip_isdeleted` 的 ImportError 分支去 pragma；更新失败路径由 `tests/gui/test_actions_ops_update.py` 覆盖。**D-3（2026-10-18）**：`_TrayEventBridge._show` 把 `event_type` 传给 `NotifyService.show_event`，托盘分档节流与聚合分组改用事件键优先的主题（`topic_of(..., event_type)`），不再丢弃事件名。

## Windows 端事件分流（W2，2026-10-03）

> 设计见 [notification-system-design/00-framework.md](../../.local/archive/2026-11-08/docs/plans/notification-system-design/00-framework.md) §3.5 与
> [02-framework-update.md](../../.local/archive/2026-11-08/docs/plans/notification-system-design/02-framework-update.md)（W2 行）。

- **分流点**：`NotificationManager.set_local_sink()`（核心只认一个回调，**不 import** UI/PyQt）；
  `_dispatcher.send_event` 在 `_enabled` 早退**之前**调用它 —— 渠道开关与"本端是否可见"是两件事。
- **接线**：`_init_manager()`（门面就绪）→ `_wire_tray_event_sink()`；开关
  `notification.windows_tray_events`（默认开）关闭即回退；Docker 端不调用 ⇒ 渠道链路不变。
- **线程亲和**：事件可能来自工作线程，托盘是 GUI 对象 ⇒ 经 `_TrayEventBridge.tray_event_occurred`
  信号切回主线程再弹（`warning`/`error` → `show_warning`，其余 → `show`）。
  信号名有两个约束：**不能**叫 `event`（遮蔽 `QObject.event(QEvent)` 虚函数）；后缀须落在
  G-011 认可的 `_changed` / `_ready` / `_occurred` 内。

### 分档节流（W3）

- 节流只加在**已分流到托盘**的事件上（`NotifyService.show_event`）：警告档（`warning`/`error`）
  **立即发射**；其余同一**主题**每 `LONG_STAGE_WINDOW`（60 秒）只弹一条。
- 60 秒这个数字必须 **> 桌面熔断的"30 秒内 3 条"**，否则进度气泡会自己触发熔断暂停（5 分钟）。
- 设计原文的"每 25% 且间隔 ≥60 秒"里，**25% 检查点不适用于托盘路径**：托盘事件只带标题/正文，
  没有进度百分比，故以时间为准（应用内进度条仍承担百分比呈现）。
- 开关 `notification.windows_tray_throttle`（默认开）关闭即回退为不节流的 `show`/`show_warning`；
  **既有 UI 直呼链路（`show`/`show_warning`）不经节流**，行为不变。

## 公告抓取失败原因与超时（B1，2026-12-09）

- `AnnounceWorker` 的失败项带 `reason_code`（`classify_error` 与任务历史同口径），弹窗显示
  “失败条数 + 原因标签”；逐条明细以 `fetch_failures`（Web 公告页/DB）为准，不再写
  `data/announce_failures.json`。
- 抓取用守护线程 + `threading.Event` 守卫等待；超过 `announcement.fetch_timeout_minutes`
  （默认 60）返回并以 `announcement_timeout` 文案发 `error` 信号——**不强制终止**阻塞中的
  网络调用，后台 daemon 线程在网络返回后自行退出。
- 查询结果分类面板的站点失败行带原因标签（`query.result.failure_reason_code.*`），
  与共享 `classify_error` 同一口径，Win 不另判一套。
- `ArchiveWorker` 同样用守护线程 + 守卫等待（`archive.timeout_minutes`，默认 120）；
  超时发 `worker.archive_timeout` 错误并结束本次 UI 任务，**不强制终止**慢盘 IO。
- Win 设置页 `save_all_configs()` 调 `ConfigManager.save(audit=True)`，写
  `SETTINGS_WRITE` 审计（B4）；热路径/内部记账保存默认不审计。
- 自更新在下载失败/目录不可写/替换启动失败时写 `UPDATE_FAILED`（`desktop://update`，
  含 version/filename/error），成功替换仍写 `UPDATE_REPLACE`（B5）。

## Handler 组合模式

> 旧版 28 个 Mixin 已在 2026-07-11 全部重构为 Handler 组合模式。参见 [通知系统索引](../notification-system.md)。

- `MainWindow.__init__()` 中构造 `MainWindowCore` 容器
- 每个 Handler 通过 callback 回调 MainWindow 的 UI 方法
- Handler 之间不直接通信，通过 `MainWindowCore` 共享状态
- `parts/` 目录下的方法片段通过 `from .parts._xxx import method` 注入为 MainWindow 实例方法

## 信号与错误通道（W1-U1，2026-11-08）

- `MainWindow.query_result_ready` 已删除：查询结果由 `QueryUIHandler.on_result_ready` 直接回调表格更新（`core/handlers/_query.py`）；旧 `_query_ops._on_query_result_ready` 仅保留给测试直接调用，生产链路不再经过 MainWindow 信号。
- `FileMoveWorker.error_occurred` 已接到 `CleanupHandler._status`（构造注入的 `status_callback` → 主窗口 `status_changed` → 状态栏），搬迁失败不再只发进空处；回归测试 `tests/gui/test_cleanup_error_channel.py` 钉住该链路。

## 状态值引用（R14-4b / #32-B，2026-10-01）

UI 层的状态判定与展示不再硬编码中文：`main_window/parts/_query_ops.py`（结果状态着色）、
`core/handlers/archive_flow_engine.py`、`core/handlers/query_flow_engine.py`（不可覆盖状态集合）、
`core/handlers/_query.py`、`core/handlers/_scan.py`、`workers/archive.py`（归档目录判定）
共 39 处已统一引用权威字典 `pilotstd/core/status.py` 的 `Status.*.value`。
**取值与判定顺序不变**，API/DB 侧字符串不变；前端（`web/src/`）本批未触碰。

## Qt 对象生命周期约定

> 来源：CI 事故 `test_buttons_enabled_after_cancel` —— 点击取消后控件已被 Qt 析构，后台 worker 的排队信号仍被投递，槽函数抛 `RuntimeError: wrapped C/C++ object of type QTableWidget/QTimer has been deleted`。

- 跨线程信号是**队列投递**：`disconnect()` 只能拦住之后的发射，已经排进主线程事件队列的调用照样会执行。因此取消 / 关闭窗口时必须**先断开 worker 信号，再停线程**。
- 统一入口 [`pilotstd/ui/qt_lifecycle.py`](../../../pilotstd/ui/qt_lifecycle.py)：
  - `is_qt_alive(obj)` —— 封装 `sip.isdeleted`（PyQt6 的 `sip` 是子模块，顶层 `import sip` 在本仓库不可用）；
  - `stop_worker_gracefully(worker, signals, timeout_ms)` —— 先断信号 → 置停止标志 → `requestInterruption()` → `wait()`；**禁用 `QThread.terminate()`**，超时改为脱离父对象并保活，等线程自然结束；
  - `orphan_timeout_total()` / `orphaned_worker_count()` —— 超时未退出的累计次数与当前滞留数；累计达阈值（3）时告警从 `warning` 升级为 `error` 并列出滞留线程。保活不是无限容忍："永不退出"的线程必须能被发现。
- 取消/关闭路径**全部 7 处**已统一走该原语：`core/handlers/` 的 scan / download / archive（normalize + archive 两个 worker）/ announce / auto / query、`main_window/_window_lifecycle.py`（drive 线程）、`pending_query_dialog.py`。
- 唯一没有 `stop()` 的 worker 是 `DriveEnumerator`（仅枚举盘符、任务极短）：helper 通过 `getattr(worker, "stop", None)` 跳过停止标志，只走 `requestInterruption()` + `wait()`，通常自然退出；若真超时则进保活列表并计入 `orphan_timeout_total()`。
- 现有落点：`parts/_table_ops.py::_find_row_by_seq`（表格已析构返回 `-1`）、`core/handlers/_query.py` 的查询槽函数（进度 / 结果 / 完成）、`core/unified_progress.py` 的进度管道。
- **覆盖 worker 引用之前必须先停旧线程**（2026-09-26 CI 事故：`test-gui-coverage` 连续 3 个 run `exit 134`/SIGABRT、无 pytest 汇总）。`core/handlers/_query.py::on_query()` 直接 `self._query_worker = create(...)`，而 `_archive.on_normalize()` 的补名分支会经 `_run_query_cb()` 再次发起查询 → 上一个 QueryWorker 失去引用且从未被 stop/wait → GC 析构运行中的 QThread → Qt `qFatal` → `abort()`。现在覆盖前先 `self.stop_workers()`。
- **"是否已结束"的判据必须是 `isFinished()`，不能用 `isRunning()`**：`QThread.start()` 之后存在"已启动但尚未进入 `run()`"的窗口（实测数十毫秒），此时 `isRunning()` 仍为 `False`；旧实现据它提前返回、并让保活对象当场出列，等于**没保活**。`qt_lifecycle._thread_finished()` 封装该判据（无 `isFinished` 的鸭子类型替身才退回 `isRunning()`）。
- 排查入口：CI 报 `exit code 134`（Linux SIGABRT）/ `0xC0000409`（Windows fail-fast，WER 定位到 `Qt6Core.dll`）且**无汇总**时，faulthandler 会打印**全部**线程——先看 `Current thread`（abort 发起方）与仍在运行的 worker 栈。完整教训链见 [`docs/ci-lessons.md`](../../ci-lessons.md) 第八节。

## 日志与诊断

> 来源：2026-09-26 清理调试输出（`chore: 清调试输出 + ci-lessons 补 Qt qFatal 教训链`）——生产路径上前一版残留 4 处 `print(f"[TRACE] …")`。

> **2026-11-14（P2-10 批 4）**：UI 层静默错治理口径落地——只有"**用户主动操作 + 失败后界面看起来正常**"的路径才升 `warning`，Qt 生命周期竞态（对象已销毁/信号已断开）与逐条热路径保持原级别。本批升 warning 两处：`core/handlers/_cleanup.py::CleanupHandler.scan_empty_dirs`（点"清理空目录"时扫描失败，界面只显示"没有可清理目录"）、`pages/rules_page.py::RulesPage._get_rules`（`sites.rules` JSON 损坏时静默按空表展示，用户再保存一次就把坏串覆盖成空表）。其余 26 处 allowlist 理由见 `docs/debt/p2-10-silent-errors-triage.md` §九；G-050 基线同步收紧为 162。

- UI 层统一使用模块级 `logger`（`logger.debug/info/warning/exception`），**生产路径不 `print`**；已清理：`core/handlers/_archive.py::on_normalize`、`main_window/parts/_query_ops.py::_do_pending_query`（改前/改后各一条）、`main_window/parts/_ui_setup_ops.py::_setup_scanner`。
- **有意保留的 stderr 输出**（非调试残留，改动会破坏其契约）：
  - `main_window/parts/_run_main.py` 的 `_qt_message_handler` —— 把 Qt C++ 层 WARNING/CRITICAL/FATAL 写 stderr（`flush=True`），是 Qt 消息的唯一出口，改成 `logging` 有重入风险；
  - `core/_self_check.py` —— 可选架构自检工具（`PILOTSTD_SELF_CHECK=1` 才启用），按设计输出到 stderr；
  - `pilotstd/cli/commands/*.py` —— CLI 的用户输出通道（`tests/cli/test_execution.py` 用 `capsys` 断言其 stdout）；
  - `pilotstd/templates/adapter/**` —— cookiecutter 生成钩子与探针脚本（生成期/开发者工具）。
- **G-005 与本节的关系（2026-10-16 对齐）**：G-005（`scripts/check_g_005_log_tags.py`）的规则是"禁止 `_log()` / 裸 `print` / `print(stderr)`"，与本节前两条**本就冲突**——该门禁此前**从未被任何入口调用**（`check_all.sh` / CI / husky 三处零命中），所以冲突一直没暴露。本次处置：**保留本节的既有决定**（不改那两处代码），把例外**编码进门禁**——`EXCLUDED_ALLOWED_STDERR` 具名登记上述两文件（**不是**按目录放行；同目录同名的其它文件出现 `print(stderr)` 仍判违规），并把该门禁接进 `check_all.sh` 的 `run_fast()`。⚠️ 增删这两个例外**必须同步改本节**，受控测试 `tests/test_check_g_005_log_tags.py` 会锁死清单（改动清单即红）。

## i18n 约定

- UI 运行期文案一律走 `_()`（`pilotstd/i18n/{zh_CN,en,zh_TW}.json`），**不再接受"行内中文拼接 + `i18n-allow` 豁免"**；新增文案必须在三语文件同时加键，`check_i18n_key_count` 会比对键数一致。
- 2026-11-14（C-6 遗留）：pending 弹窗里"另有 N 条因发布日期格式异常，未加入等待队列"从行内拼接迁到 `download_skipped_bad_date`（`{count}` 占位），`pilotstd/ui/core/handlers/_download.py` 里对应的豁免注释已删除。这是该约定的第一个样板：**数字用占位符，不用 f-string 拼中文**。
- **2026-12-05 P1-C 收口（v0.268.0）**：`pilotstd/ui/**` 全部 UI 可见文案改走三语键（设置页占位符/复选框/表单标签、菜单与工具栏 `setToolTip`、对话框标题与按钮、状态栏/任务中心/汇总分栏、导出清单与诊断报告、工作线程错误提示、欢迎页 HTML）。f-string 一律改为 `_("key").format(...)`（命名占位符，如 `{count}`/`{path}`）。
  - 新增门禁 **G-061** `scripts/check_win_ui_i18n_literals.py`：AST 扫描 `pilotstd/ui/**/*.py` 中未被 `_()`/`tr()` 包裹的中文字符串；排除 docstring/属性 docstring、`logger.*` 等日志调用实参、`# i18n-allow` 行；整文件豁免仅 4 个非 UI 模块（`_self_check.py` 开发自检、`table_constants.py` 数据键、`themes.py` QSS、`download_flow_engine.py` 阶段 2 纯逻辑，理由见 `scripts/win_ui_i18n_baseline.json`）。接入 `check_all.sh --fast` 与 CI `repo-compliance`。
  - **半数据边界**：①`table_constants.WORK_COLUMNS` 的 10 个中文列名仍作**行字典/导出数据键**（`main_window/parts/_table_io.py`），显示侧统一走 `WORK_COLUMN_KEYS` + `_()`，数据键迁移另立项；②`appearance.theme` / `appearance.icon_theme` 的配置值仍是中文/英文**数据值**，显示名经 `settings_io_flow_engine.THEME_OPTIONS`/`ICON_OPTIONS` 的 i18n 键翻译，保存仍写数据值（主题令牌 lane 不改）；③ 日志类中文按 `docs/onboarding/08-known-boundaries.md` 保留，逐行 `# i18n-allow`。
  - 受控测试：`tests/test_check_win_ui_i18n_literals.py`（17 例，含日志/docstring/`_()` 不误报、语法错误/缺根 exit 2、真实仓库 0 违规）；三语完整性 `tests/unit/test_i18n_completeness.py`（键集完全一致 + 动态消费键齐备）。

## 工作流

```
扫描 → 查询 → 下载 → 规范化 → 归档
  │       │       │        │        │
  v       v       v        v        v
ScanUI  QueryUI DownloadUI NormalizeUI ArchiveUI
Handler Handler  Handler    (worker)   Handler
```

## 依赖关系

- `pilotstd/manager/` — `StandardManager` 门面（`self._mgr`），所有业务操作的入口
- `pilotstd/ui/core/_core.py` — `MainWindowCore` 依赖容器
- `pilotstd/ui/core/_core_adapters.py` — 协议适配器（`ITableOps` 等），懒加载 `pilotstd.ui.workers` 的类型（如 `RowUpdate`）
- `pilotstd/core/config/` — 配置管理
- `pilotstd/core/project.py` — 项目管理

## 相关文档

- [管理模块](manager.md) — `StandardManager` 门面架构
- [ADR-001](../../adr/ADR-001-modal-dialog-auto-clicker.md) — 模态对话框自动处理

> **2026-11-05 线程生命周期（B1）**：设置对话框在 OCR 模型下载线程运行期间拒绝关闭；
> 关闭时统一 `requestInterruption()` + `wait()`（禁止 terminate）。未识别文件搬移改用 `QEventLoop`
> 等待 `FileMoveWorker`，不再 `processEvents()` 空转。更新下载线程由主窗口持有并在 `_stop_workers()`
> 中优雅停止。桌面端后台任务通知统一改为 `NotificationContext(scope="system")`（不再硬编码 user_id=1）。

> **2026-11-05 文件占用与错误提示**：`safe_move` 在源文件被占用且重试耗尽时回滚目标副本、保留源文件并返回 False；
> `pilotstd/ui/errors.py::format_ui_error()` 把 `WinError 32/5`、`ENOSPC` 映射为中文提示（含文件名），
> 全部 7 个 worker 与归档/清理 handler 统一走该出口，不再向用户展示英文堆栈。

> **2026-11-09 导出截断可见化（U-3/U-4 批 3）**：`main_window/parts/_export_ops._collect_folder_tree`
> 对 `os.scandir` 的 `PermissionError/OSError` 由「静默 return」改为 `warning`（文案带目录路径）——
> 导出内容会缺整棵子树，用户却以为导出完整；返回值/递归结构不变。
> 同批 `ui/core/handlers/download_flow_engine.parse_download_csv` 的 CSV 解析失败也由无日志升 `warning`
> （该路径未进 DOC_SYNC_MAP，记录于此便于追溯）。

## 注释语言规范化（2026-11-19）

- G-012 [LANG] 改为按词判定后，本模块注释里的英文普通词改为中文、裸标识符加反引号；
  仅注释与 docstring 变更，AST 比对无代码变化（全仓 504 行，见 27 日志 #81）。

## 跨端设计系统（DS）阶段一（2026-11-22）

- 规范：docs/reference/ui-system.md（按钮四层级 / 三档尺寸 / 圆角与图标 / 跨端令牌）。
- 令牌：pilotstd/ui/tokens_generated.py 由 scripts/gen_win_tokens.py 从 Web 源生成（勿手改）；
  --check 已接入 check_all.sh --fast，产物与源不一致即失败。
- 骨架：pilotstd/ui/widgets/base_button.py 的 BaseButton（kind=primary/secondary/danger/ghost，size=l/m/s），
  样式全部取自生成令牌，缺令牌抛错而非静默降级。
- 阶段一不替换既有 QPushButton 调用点；替换在阶段二分批进行。

## 按钮统一：BaseButton 全量替换（2026-11-22，DS 阶段二）

- `pilotstd/ui/**` 内 **46 处** `QPushButton(...)` 构造已全部替换为 `BaseButton(..., kind=...)`：
  `primary` 20 / `secondary` 15 / `ghost` 9 / `danger` 2（按语义判定）。
- 受影响模块（13 个）：`dialogs`、`pages/rules_page`、`pages/task_page`、`pages/settings/_dialog`、
  `pending_query_dialog`、`welcome_dialog`、`main_window/parts/_ui_setup_ops`、`main_window/parts/_dialog_ops`、
  `core/handlers/{_announce,_auto,_cleanup,_query_summary,_settings}`。
- 样式来源统一为 `pilotstd/ui/tokens_generated.py`（由 `scripts/gen_win_tokens.py` 从 Web 源生成），
  **不再使用** `themes.py` 的 `COLOR_SCHEMES` 作为按钮色值来源。
- 13 个模块在 `QT_QPA_PLATFORM=offscreen` 下全部导入通过；`ruff --fix` 清理 24 个未用导入。
- 后续新增 Win 按钮：直接用 `BaseButton`，不要再用 `QPushButton`。

## 输入控件统一：BaseInput / BaseSelect（2026-11-22，DS 阶段三 · 模块一）

- 令牌：pilotstd/ui/tokens_generated.py 新增 input_height_lg/md/sm（40/34/28）与
  input_textarea_min_height，由 scripts/gen_win_tokens.py 从 web/src/styles/design-tokens.css
  解析生成；仍禁止手改产物，--check 不一致即失败。
- A-53 收口：disabledBg / disabledText 此前只声明未消费（死键），现由 BaseButton /
  BaseInput / BaseSelect 的禁用态统一消费，不再用 borderLight + textDim 顶替。
- 新增 pilotstd/ui/widgets/base_input.py：BaseInput(QLineEdit) 与 BaseSelect(QComboBox)，
  size l/m/s 映射输入控件高度令牌，圆角取 ds_radius_md，四态（default/hover/focus/disabled）
  全部取自生成令牌，缺令牌抛 KeyError 而非静默降级（与 BaseButton 同风格）。
- 调用点替换：pilotstd/ui 内 **25 处** 裸 `QLineEdit(...)` / `QComboBox(...)` 全部替换为
  `BaseInput` / `BaseSelect`（`_settings.py` 19 处、`rules_page.py` 6 处），
  size 按语义取 m（表单）；7 处密码框改 `BaseInput(password=True)`，不再手工 `setEchoMode`；
  `setPlaceholderText` / 信号连接 / 下拉选项与 `setCurrentText` 逻辑原样保留。
  类型标注仍写 Qt 基类（二者是 QLineEdit/QComboBox 子类），调用侧零改动。
- 聚焦态的等高换算：Qt 的 `min-height` 是内容盒高度，聚焦把描边 1px→2px 会让总高多 2px；
  故 focus 态按 `高度-4` / `内边距-1` 换算，四态外框总高恒等于高度令牌（避免表单控件聚焦时跳高）。
- placeholder 走 QPalette.PlaceholderText（Qt QSS 无 `::placeholder` 伪元素），色值取 textDim。
  **顺序有讲究**：必须排在 `ensurePolished()` 之后 —— polish 会用 QSS 的 `color` 重建调色板，
  先设会被覆盖回正文色（实测 placeholder 变成 text 色）。
- **替换过程中修掉的真实缺陷（有回归用例）**：应用级 QSS 生效时，QComboBox 在首次 polish 前
  `sizeHint()` 返回**未套控件 QSS** 的高度（实测 22px，令牌要求 34px），要等事件循环 polish
  才恢复。首次布局会按 22px 排，表单下拉"矮一截"。修法：`_apply_style()` 末尾立即
  `ensurePolished()` + `updateGeometry()`。回归用例 `TestRenderedHeight::test_rendered_height_under_app_stylesheet`
  （先 `app.setStyleSheet(...)` 再构造控件，断言 sizeHint == 令牌高度）。
- 守护用例：tests/gui/test_base_input.py（27 项）—— 尺寸令牌取值、四态取色、A-53 禁用态四主题、
  非法 size 抛 ValueError、缺令牌抛 KeyError、password echoMode、渲染高度（含应用级 QSS 场景）、
  BaseButton 的 A-53 收口、源码无字面色值、以及「pilotstd/ui 内不得再构造裸 QLineEdit/QComboBox」。
- 后续新增 Win 输入控件：直接用 BaseInput / BaseSelect，不要再用裸 QLineEdit / QComboBox。

## 表格与弹窗统一：BaseTable / BaseDialog（2026-11-22，DS 阶段三 · 模块二）

- 新增 `pilotstd/ui/widgets/base_table.py`：`BaseTable(QTableWidget)`，表头底色 `surfaceRaised` /
  表头文字 `text`（**不是 `textSecondary`**，与 Web 端同一取舍：`textDim` 浅色主题仅 2.4-2.6:1 不达标）、
  斑马纹 `surfaceRaised`、行 hover `selected`、边框 `border` / `borderLight`、圆角 `ds_radius_md`。
- 新增 `pilotstd/ui/widgets/base_dialog.py`：`BaseDialog(QDialog)`，圆角 `ds_radius_lg`、
  内边距 `space_18` / `space_20`、右上关闭按钮（只收敛图标字号到 `size_20`，**不设按钮本体宽高**——
  硬设 20×20 会把点击热区压到 20px，低于 WCAG 2.5.8 的 24px 最小目标；实现只保证 `size_24` 最小边长）。
- 未新增遮罩层颜色令牌：与 Web 端 `AppDialog` 同口径（迁移前从未覆盖遮罩，观感即 Qt/Aura 默认；
  加颜色键会连带触发 `design-tokens.test.ts` 映射断言与令牌同步链，成本高且无视觉需求）。
- 调用点替换（数字均以 `git grep QDialog HEAD -- pilotstd/ui` 为准，共 35 行文本）：
  - `QTableWidget(...)` 构造 **2 处 → 0**（`_ui_setup_ops._setup_work_table`、`task_page.TaskPage`）；
  - `QDialog` **7 处基类继承 → 0**：`ConfigPageDialog` / `ExportFileListDialog` / `RuleEditDialog` /
    `SettingsDialog` / `TaskCenterDialog` / `PendingQueryDialog` / `WelcomeDialog`；
  - `QDialog(...)` **5 处直接构造 → 0**：`_announce` / `_auto` / `_cleanup` / `_query_summary` / `_dialog_ops`；
  - 其余 14 行 import + 6 行 `DialogCode` 枚举比较 + 2 行类型标注（`parent: QDialog`、
    `-> QDialog`）+ 1 行 `themes.py` 全局 QSS 选择器，随上述替换一并收敛。
  全部改为继承/使用 `BaseDialog`，业务信号槽与 `exec()` 语义原样保留
  （`BaseDialog.DialogCode` 与 `QDialog.DialogCode` 是同一个枚举，`exec()`/`accept()`/
  `reject()`/`closeEvent()`/`setWindowTitle()`/`resize()` 一律不覆写）。
- 保留的 `QDialog` 引用是**语义性**的、不参与替换：`themes.py` 的全局 QSS 选择器
  `QDialog, QWidget {...}`（对子类同样生效）、`_cleanup.move_unrecognized_files(parent: QDialog)`
  的类型标注，以及 `QTableWidget.EditTrigger/SelectionBehavior/SelectionMode` 枚举常量
  （`BaseTable` 是 `QTableWidget` 子类，这些常量照旧可用）。
- 表格窄列的局部代价（实测）：Web 的 `--space-14` 水平内边距套到 Win 端会把 34px「序号」列
  整列挤成空白（表头与单元格都被省略到 0 像素，8px 时已开始被挤扁）。故 `BaseTable` 的
  item/表头**水平**内边距交给 Qt 委托默认值（约 4px），**竖直**方向保留 `--space-9`/`--space-10`；
  行高（38px）与表头高（37px）由 QSS 之外的 `setDefaultSectionSize`/`setFixedHeight` 显式设，
  因为 QSS 的 `::item padding` 只影响 `sizeHintForRow()`、不改 `rowHeight()`。
- `--selected` 是 rgba，Qt 的 item 委托**不会**按行底色合成半透明 `::item` 背景（实测直接写
  rgba 会渲染成明显偏深的主色）。故 `BaseTable` 先用 `_composite()` 把 alpha 令牌按 `surface`
  压成 `#rrggbb` 再交给 QSS；四主题渲染实测与合成值逐位一致。
- `BaseDialog` 的内边距在首次 `showEvent` 里套到 layout：`QWidget.setContentsMargins()` 只内缩
  窗口内容区、不改布局 margin；而 `QLayout.setContentsMargins()` 在 `show()` 前会被 QDialog 的
  默认布局重排覆盖回 11px（两者叠加还会翻倍成 (40,36)）。
- `BaseDialog(closable=)` 默认 **False**（与 Web 的 `closable` 默认 true 有意不同）：存量弹窗
  全部自带页脚「关闭/确定/取消」，再加浮动关闭按钮 = 同一弹窗两个关闭入口，属业务行为变更。
  需要右上角关闭按钮的新弹窗显式传 `closable=True`。
- 守护用例：`tests/gui/test_base_table.py`（27 项）+ `tests/gui/test_base_dialog.py`（27 项）——
  令牌取值（表头底/字色、斑马纹、hover/选中、边框、圆角、内边距、标题、关闭按钮）、四主题不崩、
  非法 theme 抛 ValueError、缺令牌抛 KeyError、`--selected` 合成算法、源码与运行期 QSS 无字面色值；
  `tests/test_ui/test_win_table_dialog_unification.py`（7 项）——「`pilotstd/ui` 内不得再构造裸
  `QTableWidget`/`QDialog`」、各弹窗公开面（标题/尺寸/closeEvent/信号）保留、列行为语义保留。
- 后续新增 Win 表格/弹窗：直接用 `BaseTable` / `BaseDialog`，不要再用裸 `QTableWidget` / `QDialog`。

## Qt 资源回收：QThread / QTimer（2026-11-23，NEW-39 / NEW-40）

**NEW-39（DriveEnumerator QThread）**：`_file_tree_ops` 每次重建树都新建
`DriveEnumerator()` 并 `start()`，但**无 `finished→deleteLater`、无 `wait()`** ——
每次树重建泄漏一个 QThread（Python 对象 + OS 线程句柄）。

修法：重建前先收尾旧线程（`wait(2000)` → 断 `drives_ready` → `deleteLater`），
新线程补 `finished→deleteLater`。`_window_lifecycle` 的 teardown 增加
`isdeleted` 探测，避免访问已回收的包装对象。

**NEW-40（LogHandler QTimer）**：`LogHandler.close()` 只置 `_closed` / 清 `widget`，
**不停 `_buf_timer`** —— 定时器仍在跑，QTimer 对象与其持有的 QObject 引用不释放，
且 handler 关闭后仍可能被 timeout 触发一次。

修法：`close()` 里先 `_buf_timer.stop()` + `timeout.disconnect`，再做其余清理。

**守护**：`tests/test_resource_leaks.py`（5 例）。

## 注释中的代码标识符用反引号包裹（2026-11-24，NEW-46）

G-012 的 `[LANG]` 检查会先剔除反引号内内容再判定。三个 UI 控件文件
（`base_dialog.py` / `base_input.py` / `base_table.py`）历史遗留的 `[LANG]` 违规
已全部清理：把 `20px`、`22px` 这类 CSS 数值单位与 `polish`、`ensurePolished`、
`sizeHint`、`text-transform`、`box-shadow` 等代码标识符用反引号包裹。

结果：`[LANG]` 从 20 条降到 **0 条**。纯注释改动，无代码逻辑变更
（`tests/gui/test_base_input.py` + `test_base_table.py` 54 例全绿）。

## 设置页打开韧性（2026-12-01，v0.248.0）

**背景**：用户反馈 Win 端「偏好设置」打不开；本地 GUI 全量 1129 例、真实配置无头构造、
PyInstaller 排除项模拟均无法复现，失败发生在用户运行环境，而原实现异常直接冒泡，
菜单动作表现为「点了没反应」且无日志线索。

**分层兜底**（新增 pilotstd/ui/core/handlers/_settings_resilience.py）：
1. _settings_resilience.build_pages_safely：逐 Tab 构建，单 Tab 抛错时回滚其半成品注册、
   用占位页替代、logger.exception 记录 Tab 名与 traceback，其余 Tab 照常可用；
2. _settings_resilience.load_configs_safely：配置加载失败写入 _last_load_error 并留日志，
   不阻断对话框打开；
3. _on_settings：构造/exec 全程兜底，QMessageBox.critical 显示错误原因与
   logs/app.log 排查指引，失败时不应用语言/主题。

**定位入口**：exe 目录 logs/app.log 搜索「构建设置页失败」/「打开偏好设置失败」；
弹窗文案含异常文本。**守护**：	ests/gui/test_settings_resilience.py（4 例）。

## Win B0 热修（2026-12-01，v0.249.0）

依据 `docs/plans/2026-12-01-win-web-alignment-assessment.md` §九 的真实 bug 清单，本批只修缺陷、
不做能力对齐；无 schema/迁移变更，不改 Web/docker。

### BUG-2 主题跟随：`theme_state` + `refresh_open_widgets`

- **问题**：`BaseButton/BaseInput/BaseSelect/BaseTable/BaseDialog` 的 `theme` 参数默认硬编码 `"light"`，
  `pilotstd/ui` 内**零调用点**传参；`_apply_theme()` 只 `apply_theme(app, theme)` 套全局 QSS。
  Qt 控件级 QSS 优先于应用级 ⇒ 切暗夜黑/护眼绿/科技蓝后主窗口变深、按钮/表格/弹窗/输入框仍浅色。
- **修法**：新增 `pilotstd/ui/theme_state.py`（叶子模块，不 import 控件/themes）：
  - `CONFIG_TO_THEME_KEY`：配置中文名（经典白/暗夜黑/护眼绿/科技蓝）→ `tokens_generated` 主题键
    （light/dark/green/blue）的**唯一映射**；`THEME_KEYS` 直接取生成物，不再在各控件重复白名单；
  - 五个 `Base*` 的 `theme` 默认改为 `None` = 跟随 `current_theme()`；新增 `set_theme()` 供重套；
  - `MainWindow.__init__` 在建控件前 `set_theme_from_config(config)`；`themes.apply_theme()` 同步状态；
  - `_apply_theme()` 末尾 `refresh_open_widgets()`：遍历 `QApplication.allWidgets()` 给已打开的 `Base*`
    重套样式（最小可行方案，见 08 边界）。
- **取舍**：本批不迁移 `themes.py COLOR_SCHEMES`（全局 QSS 第二份色值来源，B5 才令牌化）；
  已打开的非 `Base*` 控件只随全局 QSS 变化，`Base*` 由 `refresh_open_widgets()` 保证跟随。
  **（已被 v0.263.0「主题/QSS 生成链收口」关闭：见文末 §Win 视觉令牌收口）**
- **守护**：`tests/gui/test_theme_follow.py`（21 例）。

### BUG-3 状态着色单一映射

- `query_flow_engine._STATUS_COLOR_MAP` 改为以 `Status` 枚举为键覆盖 **9 态**（被代替/过期 → danger 红，
  与 `web/src/utils/stdStatus.ts` 同口径）；不可下载覆盖排除废止族（被代替/过期的真实查询结果通常不可下载，
  若被 warn 黄覆盖仍看不出"不现行"）。
- `_query_ops._on_query_result_ready` 删除第二份 if/elif 映射，改为调用 `QueryFlowEngine.determine_status_color`
  并 `QColor` 转 `QBrush`；无着色时清空旧 brush。
- **守护**：`tests/gui/test_query_flow_engine.py`（表驱动：`Status` 全枚举有映射 + 两态 danger）。

### BUG-4 归档任务业务名

- 归档路径 `_register_task("保存", ...)` 在 `_dialog_ops.type_map` 缺键 → 落 `TaskType.SCAN`（显示"扫描"）。
- 新增 `TaskType.ARCHIVE`（`pilotstd/task/models.py`，「保存」→ ARCHIVE）；任务中心 `_BUSINESS_KEYS`
  取既有 i18n 键 `task_save`（保存/儲存/Save），「规范化」仍映射 `ORGANIZE`。
- **守护**：`tests/gui/test_task_center_dialog.py`（归档行显示"保存"、全 `TaskType` 有业务名）、
  `tests/test_task.py`（标签映射）。

### BUG-5 下载汇总三态口径

- 门面 `download_stream()` 对 `SKIPPED` 按引擎 `error_message` 区分「文件已存在」与「采标受限」，
  分别累加 `skipped_exists` / `skipped_adopted`，回执文本区分；通知 `skipped` 为两者之和（既有载荷契约不变）。
- `DownloadUIHandler.on_download_finished` 按门面回执（`manager/facade/_receipts.py`）分列
  成功/失败/跳过（已存在/采标）；任务中心失败只计真失败（跳过由 `TaskInfo` 派生）；
  汇总弹窗新增两种跳过的分列行（i18n 三语新增 2 键）。
- **守护**：`tests/gui/test_download_summary_three_states.py`、`tests/unit/manager/facade/test_download_handler.py`。

### BUG-1/BUG-6 归档回执与单写点

- 门面 `archive_standards()` 归档结束后按 `result["items"]` 回放 `on_result(输入下标, 回执)`；
  UI `count_archive_results()` 改三态 `(saved, failed, skipped)`，任务中心计真失败；
  自动管线把回执下标映射回原始 `parsed` 下标（过滤 pending 后下标会错位）。
- 删除 UI 侧重复 `upsert_file_index` 与 `determine_status_label`（归档器已用
  `normalize_status_for_write` 单一写点写 file_index）。
- **守护**：`tests/unit/manager/facade/test_archive_receipt_contract.py`（真实 `OrganizerService` 端到端）、
  `tests/gui/test_archive_receipt_ui.py`、`tests/gui/test_archive_flow_engine.py`。


### Win B1 查询语义对齐（2026-12-02，v0.250.0）

> 依据：`docs/plans/2026-12-01-win-crossplatform-alignment-whitepaper.md` §十二 B1、
> `docs/plans/2026-12-01-win-web-alignment-assessment.md` §二（查询四分类 P0、输入容错 P1）、§九 BUG-7。

**四分类消费（只读共享语义，不重新分类）**

- 新增 `pilotstd/ui/core/handlers/query_result_semantics.py`（零 Qt）：分类读
  `QueryResult.resolved_kind()`、计数读 `BatchQueryStats.from_results()`（唯一口径）；
  仅把枚举翻译为 i18n 文案（`query.result.kind.*` / `query.input.kind.*`）。
- 工作表格「工作状态」列：命中仍显示 `已查询(站点)`，未收录/未识别/站点失败分别显示分类名
  （`query.result.work_status.matched` + `query.result.kind.*`）；新增第 11 列「输入形态」
  （`table_constants.COL_INPUT_KIND=10`，数据键 `input_kind`，展示名走 `col_input_kind` 三语）
  并在「工作状态/输入形态」两列挂 tooltip：分类、输入形态、原始输入、站点失败原因、
  未识别名称搜索引导（`guidance`，缺失时回退共享 i18n 键）。
- 查询汇总：`QueryUIHandler.on_query_finished` 把逐条结果交给 `QuerySummaryHandler.set_query_results()`；
  弹窗顶部新增 `query_result_kind_panel.build_result_kind_panel()`：四类计数（复用共享通知模板
  `notification.query.batch_query_summary.body.stats`）、站点失败单列（编号/站点/原因）、
  未识别单列（原文/引导）+「聚合搜索窗口后续版本提供」占位说明（B2 前不新开窗口）。
  托盘汇总正文在有条结果时优先展示四类计数。
- 兼容：待确认对话等旧路径没有 `QueryResult` 列表时不加四分类面板，既有 7 桶分栏展示不变。

**输入容错接入解析链（P1）**

- `pilotstd/scan/parser/__init__.py::parse()` 严格通道全部失败后回退
  `pilotstd/core/std_utils.py::parse_std_number`（0.241 唯一容错实现）；命中用规范编号构建
  `ParsedStdInfo`，`raw_filename`/`source_name` 保留原文件名（不含扩展名）供表格展示，
  `std_name` 不写入混输串。纯编号/名称-only 既有行为不变。
- Win 扫描单文件（`ScanFlowEngine.parse_filename_to_std` → `mgr.parse_standard_number`）与
  待确认 CSV（`QueryFlowEngine.parse_csv_content`）两条链同时生效；表格名称列为空时回显
  `parsed.source_name`（名称+编号混输原串）。

**BUG-7 扫描期 file_index 写点收敛（P3）**

- 删除 `ScanUIHandler._scan_single_file` 中的 `mgr.upsert_file_index(..., status=现行)`：
  扫描时有效性未知，不得伪造「现行」；file_index 单一写点归 organizer
  （查询/归档结果到达后按真实状态写入，B0 的 BUG-6 已收口）。
- **守护**：`tests/gui/test_query_result_semantics.py`、`tests/gui/test_query_four_kinds_ui.py`、
  `tests/gui/test_scan_input_tolerance_and_state.py`、`tests/unit/scan/parser/test_tolerant_input.py`、
  `tests/gui/test_query_flow_engine.py`（四类工作状态/输入形态列）、`tests/gui/test_table.py`（11 列）。

## 桌面宿主底座（B0.5，2026-12-02）

Win 是**onedir 便携版（zip 分发，v0.258.0 起）**：解压即用、无安装目录、无 UAC 前置、不写注册表/服务。以下接线均在 Desktop 宿主层，Core 保持纯净（见 `docs/architecture/modules/core.md`「宿主端口与层边界」）：

| 能力 | 文件 | 行为 |
|---|---|---|
| 入口路径解析 | `main.py` + `platform/portable_paths.py` | 启动即解析 `exe 同级 → %APPDATA%/PilotStd → %TEMP%/PilotStd`（逐级写探测）；全失败 `QMessageBox.critical` + 退出码 1；崩溃日志写解析后的 `logs/crash_log.txt` |
| 单实例锁 | `main.py` + `platform/single_instance.py` | 锁文件在**解析后的 data 目录**（`pilotstd.lock`，`QLockFile` + 60s mtime stale 兜底）；第二实例经 `QLocalSocket` 发送 activate，首实例还原窗口后第二实例退出码 0 |
| 本地操作者身份 | `platform/desktop_operator.py` | `getpass.getuser()` + 机器名 + `IsUserAnAdmin` 档位；注册为 `core.audit` 的 actor provider（user_id=NULL，detail 带 actor） |
| 危险操作审计 | `platform/desktop_audit.py` | 归档成功 `ARCHIVE_MOVE`、清理删除 `CLEAN_EMPTY_DIRS`、退出备份 `BACKUP_CREATE(_FAILED)`、更新替换 `UPDATE_REPLACE`；resource 统一 `desktop://...`，失败不阻断业务 |
| 通知 Qt 桥 | `platform/desktop_bridge.py` | QTimer.singleShot 回主线程；入口在 QApplication 创建后安装，且 `NotifyService.init()`（托盘初始化）再兜底安装一次（覆盖测试/嵌入直接建窗路径）；无 Qt 环境同步直调 |
| 数据目录诊断 | `ui/core/handlers/settings_diagnostics.py` | 设置-存储页新增**只读**面板：当前数据目录/DB/日志/备份、来源（portable/appdata/temp/dev）、可写性、磁盘空间、迁移说明；不是用户/角色页 |

**打包形态（v0.258.0，onefile→onedir+zip）**：`desktop/PilotStd.spec` 由 onefile 改为 **onedir**
（`EXE(..., exclude_binaries=True)` + `COLLECT(exe, a.binaries, a.zipfiles, a.datas)`）；CI 的 `exe`
作业把 `dist/PilotStd/` 用 PowerShell `Compress-Archive` 打成
`PilotStd-v<version>-win64.zip` 上传 Release，并保留同 zip 的 CI artifact 排障。用户解压后运行
`PilotStd/PilotStd.exe`，二进制与数据文件**明文落在 `PilotStd/_internal/`**（启动只加载、不做
onefile 的 `%TEMP%\_MEIxxxx` 自解压），因此冷启动更快、杀软可逐文件扫描、排障能直接看文件清单。
**数据目录语义不变**：`config/`、`data/`、`logs/` 仍由 `platform/portable_paths.py` 解析到 **exe
同级**（zip 内不含用户数据；exe 目录只读时回退 `%APPDATA%/PilotStd` → `%TEMP%/PilotStd`），升级
只需替换程序文件、保留 exe 同级数据目录。打包关键项（漏了会在用户机上静默降级/启动失败）：
`_internal/pilotstd/core/topic_index_data.json` 等 3 个运行时数据文件、`_builders_defense` 与
`ctypes.wintypes` hiddenimports；静态契约 `tests/test_desktop_packaging_contract.py`，排障与
回滚到 onefile 的步骤见 `docs/ops/2026-12-03-win-onedir-packaging.md`。

**自更新零提权**：`ui/workers/update_download.py` 在 exe 目录写探测通过后用普通 `open` 启动替换脚本（此前固定 `runas` 提权）；目录不可写时提示换到可写目录（UAC 仅为可选的极端路径）。


## Win B0.6 网络底座接线（2026-12-02，v0.252.0）

三态网络状态与离线只读降级（设计：`docs/plans/2026-12-01-win-network-foundation-design.md`；
架构依据：`docs/plans/2026-12-02-architecture-layer-matrix.md` §四/§八——网络底座全部在 Desktop 层）。

**新增模块（Desktop）**

| 文件 | 职责 |
|---|---|
| `pilotstd/platform/network_state.py` | `online/degraded/offline` 三态状态机 + 订阅广播；探测源 Qt `QNetworkInformation` 优先、socket 降级（可注入 probe/clock）；`notify_site_result()` 站点失败反馈（TTL 600s 衰减） |
| `pilotstd/platform/offline_policy.py` | 纯函数 `decide(action, snapshot, has_cache, use_cache)` → `allow/queue/read_cache_only/reject`；动作 query/download/announce/ocr_download |
| `pilotstd/platform/offline_queue.py` | 离线下载排队 JSON 持久化（data 目录，500 条上限 / 24h TTL、原子写、坏文件容错） |
| `pilotstd/ui/runtime/retry_drain.py` | Win retry drain：QTimer 60s → `mgr.download_engine.retry_pending()`；离线暂停、恢复补一次、启动延迟首个 tick（fake timer 可单测） |
| `pilotstd/ui/widgets/network_banner.py` | 三态横幅控件（黄条列失败站点/原因 + 重试；红条「离线模式（只读）」） |
| `pilotstd/ui/main_window/parts/_network_ops.py` | 主窗口接线：横幅/状态栏永久标签/5s 周期探测/恢复 Toast/离线排队继续 |
| `pilotstd/ui/core/handlers/download_offline.py` | 下载离线协调器（策略 + 排队 + 恢复），从 `_download.py` 拆出守 G-010 |

**接线点**：`MainWindow.__init__` → `_setup_network()`（启动后延迟 1.5s 首次探测，避免占启动）；
`_init_manager()` → `_start_retry_drain()`；`QueryUIHandler.on_query()` 按策略离线只读/拒绝，
逐条结果上报 `notify_site_result`；`DownloadUIHandler.on_download()` 离线排队、恢复后
`resume_offline_queue()` 继续；公告检查离线跳过。Core 只提供纯函数（错误分类/策略/缓存回退），
**不 import Qt/docker**。

> 守护：`tests/gui/test_network_banner.py`、`tests/unit/platform/`、`tests/unit/ui/test_retry_drain.py`。

### Win B2 聚合搜索窗口 + 名称入口闭环（2026-12-02，v0.253.0）

> 依据：`docs/plans/2026-12-02-architecture-layer-matrix.md`（三层边界）、
> `docs/plans/2026-12-01-win-web-alignment-assessment.md` §2.3/§九 B2、
> 白皮书 §三/B2；Web 对照 `web/src/views/AggregateSearchView.vue` 等。

**分层（Core 不反向依赖宿主）**

- `pilotstd/platform/aggregate_factory.py`（Desktop）：从 manager 装配 Core
  `AggregationService`（adapter_getter/site_order/routing/capability_resolver），与服务端
  `docker/api/query_aggregate.py::_build_service` 字段口径一致但**不 import docker**；
  `resolve_capabilities_path()` 便携顺序 `exe 同级 config → _MEIPASS/config → 源码树 config`，
  找不到返回 None（回退站点顺序，聚合仍可用）。
- `pilotstd/ui/workers/aggregate.py`：`AggregateWorker(QThread)` 承载一次外部 `search()`、
  `LocalPdfSearchWorker(QThread)` 承载本地只读检索；UI 线程零网络/零重查询；协作式取消
  （停止后结果丢弃），关窗走 `stop_worker_gracefully`；本地 worker 另支持独立取消与 10s
  超时（`SearchTimeoutError`→可见超时）；两者 `run()` 用 `contextvars.copy_context()` 捕获
  UI 线程语言上下文，使 worker 内 `tr()`/`format_ui_error()` 与界面语言一致（2026-12-29，
  P2-03/P3-07）。
- `pilotstd/ui/pages/aggregate_search.py`（Qt）+ `aggregate_search_tabs.py`（页签构建，46
  有效行）+ `aggregate_search_semantics.py`（零 Qt，178）+ `aggregate_local_pdf.py`（本地面板，
  385）+ `aggregate_local_pdf_support.py`（94，数据规整/路径校验/打开）：语义翻译与控件分离，
  未知机器键原样回显（前向兼容）；G-010 有效行 `aggregate_search.py` **386**、
  `aggregate_local_pdf.py` **385**（均 <400；重构前记录 399/351 已由 v1.29 取代）。

**窗口信息颗粒度（对齐 Web；2026-12-29 v1.29 最终）**

- 主标签只有两个：**外部查询结果 / 本地查询结果**（`aggregateTabs`；三语 key
  `aggregate_search.view_external`/`view_local`）；外部主标签内嵌二级页签“结果列表 / 站点信息”
  （`aggregateExternalTabs`），站点信息不再与两类结果同级；本地与外部不合并/不统一排序/不高亮（D-02）。
- 输入形态提示（共享 `detect_query_input`：number/keyword/mixed）+ `normalized_query` 回显；
- 外部结果表（二级“结果列表”）：「标准号 / 名称 / 状态 / 置信度 / 来源站点 / 可下载能力 / 排序理由」；
  能力列走下载层 `batch_resolve`（downloadable + download_type +
  requires_hcno），失败降级为占位符「-」；`rank_reason` 按
  `<status_key>[/<N>sites][/downloadable]` 三语化，排序分只进 tooltip；
- 站点信息表（二级“站点信息”）：「站点 / 状态 / 命中数 / 耗时 / 失败分类 / 脱敏错误」（字段来自共享
  `stats.sites_detail`）；
- 本地面板（主标签“本地查询结果”）：标题/计数、覆盖提示（已处理及已回填；未回填历史不出现）、
  覆盖率/B 作业摘要（`stats.local_pdf_coverage`）、状态行、6 列表格（标准号/文件、名称、状态、
  页码、命中片段、文件名）；刷新本地结果、独立取消、重试（超时/错误）、超时/错误分类、
  打开按钮/双击；所有非空单元格 tooltip；表格/页签/站点表设置可访问名称；打开按钮 tooltip
  “不保证自动跳到命中页码”；禁用/不可用/缺失/越界/0 命中/旧后端均有可见语义；
- 空结果三态差异（外部）：`not_found_any`（未找到）、`all_sites_failed`（站点异常 + 逐站失败原因）、
  候选站点为 0（配置/适配器问题）；`partial_sites_failed` 在结果上方提示「结果可能不完整」；
  本地 0 命中显示“本地正文未命中”（非 ok 状态不显示未命中）；
- 搜索中显示已耗时并可取消（外部）；本地检索中可独立取消；关闭窗口先停线程（迟到信号不碰已析构控件）。
- 可访问性/Tab：`BaseTable.setTabKeyNavigation(False)`（`ui/widgets/base_table.py`）使正向 Tab
  离开表格到刷新/打开/关闭，方向键仍导航单元格；本地命中态 strict forward Tab
  `input→search→main_tabbar→local_table→refresh→open→close`、外部命中态
  `input→search→main_tabbar→external_sub_tabbar→result_table→close`、错误态 retry 可达；
  空格激活打开、真实双击打开（屏幕阅读器未测试）。

**入口与开关**

- 工具栏「聚合搜索」按钮 + 工具菜单项；`query.aggregate.enabled=false` 时置灰并换提示
  （对齐 Web 409 语义：Win 入口级直接不发起，窗口内另有 disabled 面板兜底）；
  `max_sites`/`per_site_timeout`/`total_budget` 等仍由 Core 配置键驱动。
- **不新增快捷键**（D-03，2026-12-29）：入口仅工具栏按钮/工具菜单，输入框 Enter 只触发搜索；
  发布口径与文档明确，不再作为待确认项。
- **B1 名称引导闭环**：查询汇总面板的未识别行由「后续版本提供」占位升级为逐条
  「按名称搜索」按钮，点击把该条 `raw_input` 经
  `QuerySummaryHandler → QueryUIHandler → MainWindowCore → MainWindow._on_aggregate_search`
  传给聚合窗口并预填/自动检索（等价 Web `/aggregate?q=`）。
- **守护**：`tests/gui/test_aggregate_factory.py`、`test_aggregate_worker.py`、
  `test_aggregate_search_dialog.py`、`test_aggregate_search_semantics.py`、
  `test_aggregate_entry_closure.py`、`test_query_four_kinds_ui.py`；本地命中/打开后补
  `test_aggregate_local_pdf.py`（v1.27 起；v1.29 增 worker 超时详情本地化等）；2026-12-29 新增
  `test_aggregate_local_pdf_states.py`（P2-07 状态矩阵 9/9、P2-09 新增索引→刷新、P2-05 覆盖率
  SQL 对照）、`test_aggregate_local_pdf_i18n_a11y.py`（三语×四主题×DPI 36/36、P2-04 20 状态×3 语、
  P3-08 tooltip、a11y 3/3）、`tests/gui/helpers/aggregate_local_pdf_evidence.py`、
  `tests/gui/test_base_table.py`（Tab 导航）。


### Win B3 待确认消费 / 扫描原因 / 名称兜底（2026-12-02，v0.256.0）

> 依据：`docs/plans/2026-12-01-win-web-alignment-assessment.md` §2.1/§2.4 的「同一层级消费」原则；
> 依赖共享 0.255 的 pending 计算字段与 0.254 的扫描失败原因分类器（本 lane 只接线、不重造）。

**待确认清单消费（`pending_list_panel.py` + `pending_query_dialog.py`）**

- 新增 `pilotstd/ui/pending_list_panel.py`（约 300 行，独立子组件以满足 G-010）：只读
  `manager.get_pending_items()` 行，四列「标准号/名称/来源/标记」；顶部统计
  `待确认 N 条 · 当前显示 M 条`，支持按标记过滤（全部/本地已有/文件缺失）与刷新（重新拉取、
  不重开对话框）；分页每页 100 行，811 行实测首页渲染约 66 ms（只建当前页控件）。
- 计算字段 `in_local_index` / `source_known` / `source_site` / `reason_key` 由共享 lane 追加：
  读取用「字典值优先、属性回退」的宽松函数，字段暂缺一律按未知降级（不显示「本地已有」、
  来源显示原值或「未知来源」、原因键为空）；**不硬依赖、不抛异常**。
- 名称列：共享行内 `standard_name` → `std_name` → `found_name`，全空显示三语
  「（名称未获取）」；来源未知显示「未知来源」；`in_local_index=true` 显示「本地已有」徽标，
  `reason_key=file_missing` 显示「文件缺失」。
- 二次查询仍用既有流程（站点选择/冷却/重试上限/命中后 `resolve_pending(..., "confirmed")`）；
  未传 CSV 解析列表时用当前过滤后的待确认行经 `mgr.parse_standard_number` 生成查询目标。
  **展示/刷新/过滤不触发任何核销**，「本地已有」行不会被自动批量 resolve（防误核销）。

**未识别文件树「原因」列（`_cleanup.py`）**

- `build_unrecognized_tree` 由三列扩为四列（文件名/源目录/目标目录/原因）；按后缀分组行为不变，
  「收集未识别文件」勾选/搬迁行为不变（路径仍存列 0 的 UserRole）。
- 原因读取共享扫描结果字段（`reason_label`/`reason`/`reason_key`/`error`/`message`），
  文案优先、机器键其次；条目仍是纯路径字符串（0.254 未合入）时显示 `-`，
  **Win 侧不以文件名/扩展名自行推断失败原因**。

**名称兜底（查询结果表）**

- `QueryFlowEngine.build_result_cells` 名称列优先级：`result.standard_name` → `parsed.std_name`
  → `parsed.source_name` → 三语「（名称未获取）」；名称来源以 manager/共享结果为准。

**有效性通知 level 展示**

- 托盘桥（`_ui_setup_ops._TrayEventBridge`）与 `NotifyService.show_event` 已按 `level` 分流：
  `warning`/`error` 走 `show_warning`（Warning 图标、立即发射），其余走信息样式；
  本 lane 只补测试锁定，不覆盖/降级共享 level。

## 合并后 lint 修复（2026-12-03，v0.256.0）

- `ui/widgets/network_banner.py::message` 显式 `str()` 收敛 `QLabel.text()` 的 Any 返回，修复 CI mypy `no-any-return`；无行为变更。

- 2026-12-03：单实例锁名摘要 `sha1`→`sha256`（Bandit B324，非安全用途；锁名语义不变）。

## 核心初始化失败可见降级 + 诊断入口（2026-12-03，v0.260.0）

> 触发：v0.259.0 Release exe 启动即 `ModuleNotFoundError: _builders_monitor`；当时
> `_init_manager` 无 try/except，异常冒泡到 Qt 槽 → **工具栏全灰但无任何提示**（GUI 静默半死），
> 用户无法判断是缺模块还是设置问题。

**`_actions_ops._init_manager` 契约（v0.260.0 起）**：

- `_init_manager` **永不向上抛异常**：内部 `_init_manager_components` 的任意异常由
  `_on_core_init_failed` 兜底；
- 失败可见性四件套：① `logger.error("核心初始化失败…", exc_info=True)`；②
  `QMessageBox.critical`（标题「核心未初始化」+ 异常原因 + 「核心组件与目录监控未启动
  （监控未启动）」）；③ 状态栏常驻不可用原因；④ 工具栏按钮置灰且 tooltip 写明失败原因；
- `_mgr_ready` 保持 False，`_core_init_failure_reason` 留痕；不静默、不假装就绪；
- **通知模块与核心解耦**：单个通知构建器失败由 `NotificationManager._init_event_builders`
  per-event 隔离（记入 `_disabled_event_builders`），不会走到本兜底；核心/工具栏/扫描仍可用；
- **诊断入口**：菜单「帮助 → 打开诊断信息」（`_show_diagnose_info` → `_diagnose_paths`）
  打开解析后的 logs 目录并用 `QMessageBox.information` 显示 `app.log` / `crash_log.txt` 路径；
  该入口只依赖 `core/config/host_paths.current()`，**不依赖 manager/通知模块**，核心失败时仍可用。
- 契约测试：`tests/gui/test_core_init_failure.py`（失败路径弹窗/状态栏/tooltip/监控未启动提示；
  部分失败路径 manager 就绪与工具栏可用；诊断路径）；`tests/test_notification_builder_isolation.py`
  （manager 单事件隔离）。
- i18n：新增 `core_init_failed_title/body/status/tooltip/not_started`、`menu_diag_info`、
  `diag_info_title/body` 三语键（`pilotstd/i18n/*.json`）。

## Win 视觉令牌收口（2026-12-04，v0.263.0，A1~A4）

> 背景：审计件显示 Win 端存在**两个视觉第二色源**——`pilotstd/ui/themes.py` 手写全局 QSS
> 配色（4 主题 × 20 键、76 hex / 4 rgba）与约 22 处控件内联写死色值；且 QSS 20 键与
> Web 生成的 `THEME_COLORS`（43 键/主题）只有 5 键重名，四主题实测 5 处漂移。本批把 Win 视觉
> 收敛为「Web 单一真源 → 生成器 → Win 生成产物」单链，并补系统级显示（DPI manifest）与门禁。

### 主题/QSS 生成链（唯一取色路径）

```
web/src/config/themes.ts（四主题颜色）+ web/src/styles/design-tokens.css（尺度/字体族）
        │  scripts/gen_win_tokens.py（只读 Web 源，显式 QSS_KEY_TO_TOKEN 映射）
        ▼
pilotstd/ui/tokens_generated.py（TOKENS / THEME_COLORS / QSS_COLOR_SCHEMES / QSS_FONTS / QSS_DARK_THEME_NAMES）
        ├── themes.py        全局 QSS 模板 + 主题应用（COMMON_QSS 占位符由生成值填充）
        └── theme_tokens.py  控件内联样式取色（token_color / qss_color / qss_foreground / qss_badge）
```

- `themes.py` 只保留 QSS **结构模板**与 `apply_theme`/标题栏逻辑；`COLOR_SCHEMES` 直接引用
  生成物 `QSS_COLOR_SCHEMES`（`is` 同一对象），`DARK_THEMES` 由 Web `type` 字段生成；
- `--check` 在 `check_all.sh --fast` 与 CI `repo-compliance` 两处校验；
  生成器确定性由 `tests/test_win_tokens_sync.py::TestGeneratorDeterminism` 锁死
  （两次渲染逐字节一致 + 与入库产物一致）；
- `pilotstd/ui/__init__.py` 改为 PEP 562 惰性导出（`MainWindow`/`run`/`WelcomeDialog` 取用时才 import
  PyQt6）：`--selfcheck` 必须在 Qt 初始化前返回，却又要 import `tokens_generated`/`themes` 做产物校验。

### QSS 键空间映射（20 键，禁止静默近似）

| QSS 键（themes.py 占位符） | 令牌（themes.ts colors） | 语义 / 依据 |
|---|---|---|
| `bg` | `bg` | 画布/表底/输入底 |
| `surface` | `surface` | 卡片/菜单/弹窗面 |
| `surface_alt` | `surfaceRaised` | 抬高面 hover；**四主题历史值与 `surfaceRaised` 逐键相等**，故直接映射不新增令牌（相等性由测试锁定） |
| `text` | `text` | 正文 |
| `text_bright` | `textBright` | 次级标题 |
| `text_dim` | `textDim` | 极次要/占位/表头 |
| `text_heading` | `textHeading` | 标题 |
| `border` | `border` | 主描边 |
| `border_light` | `borderLight` | 弱描边 |
| `primary` | `primary` | 强调文字/选中字色 |
| `primary_light` | `primaryHover` | 按钮渐变亮端（Web 同名语义：更亮的强调色） |
| `primary_dark` | `primaryFill` | 按钮 hover 渐变暗端（主按钮底） |
| `primary_darker` | `primaryFillHover` | 按钮按下渐变暗端 |
| `primary_bg` | `primaryBg` | 选中/树 item 底色 |
| `primary_text` | `textOnPrimary` | 主色底上的字色 |
| `disabled_bg` | `disabledBg` | 禁用底 |
| `disabled_text` | `disabledText` | 禁用字 |
| `gridline` | `gridline`（**v0.263.0 新增**） | 表格网格/树分隔线 |
| `hover_bg` | `hoverBg`（**v0.263.0 新增**） | 树/表行 hover 底 |
| `log_bg` | `logBg`（**v0.263.0 新增**） | 日志区底 |

- **为何只为 3 个键新增 Web 令牌而不是近似映射**：`gridline/hoverBg/logBg` 在旧
  `themes.ts` 不存在；若拿 `borderLight/surfaceRaised/bg` 近似，green/blue 主题下有键值不等
  （如 green 的 `hover_bg=#e8f5e9` 而 `surfaceRaised=#dcfce7`）。故按历史 QSS 实测值补进四主题
  （值与旧 QSS 逐键一致 ⇒ 本批这 3 键视觉零变化），并在 Web 侧接线 `--gridline/--hover-bg/
  --log-bg`（`applyThemeToDom`，无死键），由 `design-tokens.test.ts` 的 D2 契约守护。
  `surface_alt` 是例外：四主题下与 `surfaceRaised` **逐键相等**（light `#f8fafc` / dark
  `#334155` / green `#dcfce7` / blue `#1e293b`），新增同名令牌只会制造重复键，故直接映射，
  相等性由 `tests/test_win_tokens_sync.py` 四主题断言锁定（文档+测试双重依据，非近似）。
- **`primary_light/dark/darker` 的梯度方向**：QSS 按钮是「亮→暗」渐变，Web 令牌族按语义拆分；
  映射方向由 `tests/test_win_theme_contrast.py` 的对比度断言兜底（白字对 `primaryFill*` ≥4.5:1）。

### 语义色：文字变体 vs 填充基色（不得混用）

- 文字/前景统一用 Web 的 `successText / dangerText / infoText / warnText`（四主题均有值），
  **禁止**把 `success/danger/info/warning`（fill 基色）当文字色——白底对比度会从 4.0 掉到
  3.76 / 2.28；填充/背景用 `*Bg` 与 `primaryFill`；语义基色只做描边/填充。
- 状态着色（`query_flow_engine._STATUS_TOKEN_MAP`）只登记**令牌名**，具体 hex 由
  `theme_tokens.token_color()` 按当前主题解析（旧实现写死 `#008000/#ff0000/...`，切主题不变）。
- 对比度契约：四主题逐项断言 `*Text` / 文字梯度 / QSS 前景键对 `surface` ≥ **4.5:1**
  （`tests/test_win_theme_contrast.py`，20 例）；Web 侧同口径契约在
  `web/src/config/theme-spec.test.ts`。

### 字体族：跨端单一来源

- `design-tokens.css` 新增 `--font-family-base` / `--font-family-mono`（字面量只此一份，
  末尾并入 Windows 兜底族 Consolas / Cascadia Mono / Microsoft YaHei，保证 Win 无 `ui-monospace`
  时中文与等宽仍正确）；`style.css` 的 `--sans/--mono` 改为别名引用；
- 生成器输出 `TOKENS.font_family_*` 与 `QSS_FONTS`，`themes.py` 的 `QDialog,QWidget` 与
  `QTextEdit` 字体栈全部来自生成令牌（旧 QSS 写死 `'JetBrains Mono', Consolas, "Microsoft YaHei", monospace`）。

### 回滚（保留一版）

- `PILOTSTD_LEGACY_QSS=1` 时 `themes.py` 用 `pilotstd/ui/legacy_qss_colors.json`（v0.262.0 手写
  配色快照，打包进 `pilotstd/ui/`）替代生成配色，用于视觉回归时**不改代码即可回退**；
  手工验收清单/回滚步骤见 `docs/ops/win-visual-regression-rollback.md`。计划 0.264.0 删除快照。

### 系统级显示（A4：DPI / 深色标题栏 / 高对比度）

- 新增 `desktop/PilotStd.manifest`：`dpiAware=true/pm` + `dpiAwareness=PerMonitorV2` +
  `longPathAware=true` + `asInvoker`；spec `EXE(manifest=...)` 显式引用（PyInstaller 的自定义
  manifest 会**整体替换**默认 manifest，故三段自持），manifest 同时作为 datas 进包根，
  `--selfcheck` 的 `manifest:dpi` 读回校验（`tests/test_selfcheck.py` 覆盖）。
- 深色标题栏：`themes._set_titlebar_dark_mode` 走 DWM `DWMWA_USE_IMMERSIVE_DARK_MODE`，暗色主题
  （`QSS_DARK_THEME_NAMES`，由 Web `type` 生成）自动开启；DWM 不可用时降级为系统默认并记 debug。
- **已知边界（手工验收）**：QSS 强制主题色会覆盖 Windows「高对比度」配色方案；高对比度下
  自定义主题的对比度不受系统保障。125%/150% 缩放、混合 DPI 多显示器、系统深色模式、
  高对比度四类场景的验收清单与回滚见 `docs/ops/win-visual-regression-rollback.md`。

### 门禁与守护

- 新增 **G-058 Win 视觉字面量门禁**（`scripts/check_win_visual_literals.py`）：扫描
  `pilotstd/ui/**` + `main.py` 字符串常量中的 hex/rgb(a)/hsl(a)，忽略注释/docstring；
  允许清单只有生成产物 `tokens_generated.py`，**不设基线**（A 必须为 0）；接入
  `check_all.sh --fast`、CI `repo-compliance`，登记 `gates.md` / `governance/README.md` 三级联动；
- 受控测试 `tests/test_check_win_visual_literals.py`（13 例：真实仓库 A=0 / 判别力 / 豁免 / 失败模式）；
- 主题/QSS/回滚测试：`tests/gui/test_themes.py`（22 例）、`tests/gui/test_network_banner.py`（主题跟随）、
  `tests/gui/test_query_flow_engine.py`（状态色主题跟随）、`tests/test_win_tokens_sync.py`（生成链幂等）、
  `tests/test_win_theme_contrast.py`（对比度 20 例）。

## Win 便携路径 / 网络探测配置收口（2026-12-04，v0.264.0，B 战役）

> 审计：`docs/plans/2026-12-04-win-hardcoded-data-analysis.md`；分析：
> `docs/plans/2026-12-04-win-portable-config-analysis.md`。发布形态为 **onefile**
> （v0.260.0 起；本文上节 v0.258.0 的 onedir 描述仅作历史背景，见 `08` 的「onefile + zip」条目）。

**1) 下载目录便携化（`main_window/parts/_run_main.py::_ensure_downloads_dir`）**

- 旧实现预创建 `os.path.dirname(sys.executable)/downloads`：onefile 下即用户放 exe 的目录，
  U 盘/只读目录 `PermissionError` 会让启动链多一个未捕获异常面，且与 `StoragePathsPort`
  的数据目录语义分叉（exe 同级只读时数据已回退 `%APPDATA%`/`%TEMP%`，下载目录却留在原地）。
- 现契约：**`core/config/host_paths.current().data_dir`/`downloads`**（唯一口径）。
  创建失败 `logger.warning` 后继续启动（下载链路按需再建）；未注入解析器时：非冻结按默认
  语义（仓库/容器 `data/`）创建，**冻结态**（默认语义会落到只读/临时的 `_MEIPASS`）记
  WARNING 并放弃预创建；**任何情况都不写 exe 目录**。
- 守护：`tests/gui/test_run_main.py::TestEnsureDownloadsDir`（注入临时 PathSet + 伪造
  `sys.executable` 指向只读目录；`makedirs` 抛 `PermissionError` 只 WARNING；未注入降级）。

**2) 网络探测参数配置化（`platform/network_probe_config.py` + `platform/network_state.py`）**

- 配置键：`network.probe_targets`（`"host:port"` 或 `{host,port}` 列表）、
  `network.probe_timeout_seconds`、`network.probe_interval_seconds`；默认值与改造前硬编码
  逐字一致（`223.5.5.5:443`/`1.1.1.1:443`、1.5s、5.0s），**不配配置时行为不变**。
- 解析/回退集中在 `pilotstd/platform/network_probe_config.py`（纯函数、零 Qt/零 IO）：
  非法/空 → 默认值 + WARNING；间隔低于 1s 夹紧（防高频探测）。`network_state` 只消费
  `ProbeSettings`；`get_network_state(probe_settings=...)` 只在**首次创建**生效（UI 在
  `_setup_network` 先建，早于查询/下载 handler）。单独成模块同时守住 G-010 警告档。
- `_network_ops._setup_network()` 用 `probe_settings_from_config(self._config)` 读取三键，
  QTimer 周期取 `interval_seconds`；启动首探延迟改引用 `pilotstd/ui/timing.py` 的
  `FIRST_NETWORK_PROBE_DELAY_MS`（原先的模块私有 `_FIRST_PROBE_DELAY_MS` 删除）。
- `pilotstd/ui/timing.py` 集中 UI 生命周期节奏常量：`FIRST_NETWORK_PROBE_DELAY_MS=1500`、
  `RETRY_DRAIN_INTERVAL_MS=60000`、`STARTUP_FIRST_TICK_DELAY_MS=5000`、
  `ONLINE_TRIGGER_DELAY_MS=1000`（`retry_drain.py` 显式再导出，旧 import 路径不变）。
  **取舍**：探测本身的参数（目标/超时/周期）是用户可配项；UI 启动让路/失败队列节奏
  属内部调度，不暴露成配置面。
- 守护：`tests/unit/platform/test_network_probe_config.py`（解析/回退/默认值不变）、
  `tests/unit/platform/test_network_state.py`（settings 注入/单例首次生效）、
  `tests/gui/test_network_banner.py`（首探延迟常量、QTimer 周期跟配置）。

**3) `.env` 来源（`main.py`，与 B0.5 路径端口联动）**

- 模块级 `load_dotenv(os.path.dirname(__file__)/.env)` 删除（onefile 下 `__file__` 在
  `_MEIPASS`，exe 同级 `.env` 永不生效）。现顺序：`configure_portable_paths()` →
  `_load_env_file(path_set.config_dir)` → 日志/配置/`SUPERUSER` 初始化。
- 便携 `config_dir` = `exe 同级/config`（回退根为 `%APPDATA%`/`%TEMP%` 的 `PilotStd`），
  故 `.env` 放 **config 目录**（`exe同级/config/.env`）。`load_dotenv(override=False)`：
  **系统环境变量 > `.env`**；文件缺失静默、读取失败 WARNING 不阻断启动。
- 开发环境（`source == "dev"`）保留仓库根 `.env` 回退（改造前位置），便携态**不回退**
  （绝不再读 `_MEIPASS`/exe 同级旧位置）。
- 守护：`tests/test_main_boot_paths.py::TestEnvLoading`。

**4) 本次不改造的边界**：`ui/workers/update_download.py` 仍写 exe 目录——自更新必须替换
exe 本身，写入位置受更新机制约束（不可写时已有提示换目录）；Authenticode 签名验证为后续
P3。`SUPERUSER` 默认值 `superadmin` 语义未改。

## 设置默认值单源（2026-12-05，v0.269.0，Win P1-D）

> 依据：`docs/plans/2026-12-04-win-hardcoded-data-analysis.md` §三-D（默认值第二真相源）；
> lane 独立 worktree `C:\Temp\wt-defaults`、分支 `feat/win-settings-defaults-single-source`。
> 只做设置页默认值单源，不碰 i18n / 视觉令牌 / 查询 / 业务 URL。

**1) 唯一真相源与派生层**

- 出厂默认值唯一真相源仍是核心 `pilotstd/core/config/defaults.py::FACTORY_DEFAULTS`
  （本批**未改核心默认值**）。
- 新增派生层 `pilotstd/ui/core/handlers/settings_defaults.py`：声明设置页关心的
  **30 个配置键**（4 组：general 4 / appearance 2 / library 11 / advanced 13，与旧
  `DEFAULT_*` 键集逐字一致），`derive_group_defaults()` 从 `FACTORY_DEFAULTS` 取值并
  **深拷贝**。缺失键 → `KeyError`、默认值类型异常（非 JSON 可承载）→ `TypeError`、
  同组/跨组重复键 → `ValueError`，**导入期显式失败**，不静默回退到手写值。
- `SettingsConfigIOEngine.DEFAULT_GENERAL/APPEARANCE/LIBRARY/ADVANCED` 改为调用派生层生成；
  **公开属性名与类型（`dict[str, Any]`）不变**，调用方与既有测试零改动。
  `settings_io_flow_engine.py` 仍零 Qt 依赖；依赖方向保持 `ui → core` 单向
  （核心不得 import UI，守护见测试 `test_core_defaults_does_not_import_ui`）。

**2) 3 处历史漂移修复（UI 默认值 → 核心默认值）**

| 键 | 旧 UI 手写值 | 现派生值（核心） |
|---|---|---|
| `storage.root_dir` | `""` | `os.path.expanduser("~/标准")` |
| `storage.downloads_dir` | `""` | `None`（可空） |
| `scan.skip_folders` | `["过期作废"]` | 6 项（过期作废/征求意见稿/培训课件/建设项目过程资料及交工资料标准/吊车性能/标准图集） |

`query.announcement_url` 默认 `http://localhost:9028` 也收回单一来源：设置页输入框占位符
改为引用 `SettingsConfigIOEngine.DEFAULT_ADVANCED["query.announcement_url"]`，
UI 侧不再出现该 URL 字面量。

**3) 设置页 load/save 行为收敛（`_settings_io.py`）**

- `storage.root_dir`：删除 `QStandardPaths` 文档目录这个**第二默认值**（加载兜底与
  "清空后保存"的兜底都改取核心派生值），避免用户清空/未设置时反向写入非核心默认。
- `storage.downloads_dir`：核心默认 `None` 表示"未设置"；设置页文本框用空串呈现，
  保存时空串回写 `None`（不再写 `""`）。脏数据（非字符串）按未设置展示，不抛 `setText` 类型异常。
- `_fill_missing`：`defaults[key] is None` 视为**可空且不约束类型**，保留数据原值——
  修复"用户显式设置的下载路径被静默替换成 None"的隐患；类型严格匹配规则对非 None 默认值不变。

**4) 边界（不改产品文案）**

`storage.root_dir` 的占位符 `settings.storage.root_placeholder` 仍写"默认为当前用户文档目录"，
与核心默认 `~/标准` 语义冲突；i18n 已收口，改文案需另批，边界见
`docs/onboarding/08-known-boundaries.md` 的「设置默认值单源边界」。

**5) 守护测试**

- `tests/gui/test_settings_defaults_single_source.py`：30 键 ⊆ 核心 + 逐键深比较/类型一致、
  3 漂移定点、派生失败三态（缺键/重复/类型）、深拷贝、engine 与派生层零 Qt、
  core 不反向 import UI、可空默认值语义、设置页"未改保存不回写核心默认"与下载目录往返。
- `tests/gui/test_settings_io_flow_engine.py`：既有 8 方法 + 类型回退用例，期望值改为核心默认值。

## 主题/布局令牌补齐（2026-12-07，#5/#8）

> 背景：ledger #5（`COLOR_SCHEMES` 手写那套）、#8（语义色漂移 + 布局尺寸）。**复核结论**：
> v0.263.0 已把 `themes.COLOR_SCHEMES` 收为 `tokens_generated.QSS_COLOR_SCHEMES` 派生
> （4 主题 × 20 键，5 处历史漂移清零，G-058 A=0）；本批补 ledger F.5 的口径与布局尺寸。

**1) 四主题逐键 = Web 令牌（#8 显式断言）**

`tests/test_win_tokens_sync.py::TestQssPerKeyMapping` 用生成器 `QSS_KEY_TO_TOKEN` 做
**4 主题 × 20 键**逐键断言：`QSS_COLOR_SCHEMES[theme][qss_key] == THEME_COLORS[theme][token_key]`，
并断言入库产物 == 按 Web 源现算映射（防手改生成物）。语义色仍只登记令牌名
（`query_flow_engine._STATUS_TOKEN_MAP` → `theme_tokens.token_color`），不写 hex。

**2) QSS 布局尺寸走生成令牌（#8）**

- `COMMON_QSS` 的 padding/radius/spacing 字面量改为 `{space_*}` / `{ds_radius_*}` 占位符；
  `themes.QSS_DIMS` 从生成 `TOKENS`（Web `design-tokens.css` 同源）取值，令牌缺失时**导入期
  显式失败**（`_build_qss_dims`），不回退字面量；
- 仅 `0px` / `0.5px` / `5px` 与 `9pt` / `10pt` 字号无等价 Web 令牌，保留为结构模板常量
  （`tests/gui/test_themes.py::TestQssLayoutDims` 允许清单；`--selfcheck` 的 `theme:qss-dims` 同判据）；
- **视觉零变化**：改前/改后四主题 `generate_qss()` 输出逐字节相同（机械替换，令牌值逐项等于旧值）。

**3) legacy 回滚快照纳入生成器校验（#5 / ledger F.5）**

`scripts/gen_win_tokens.py --check` 增验 `pilotstd/ui/legacy_qss_colors.json`：
4 主题 × 20 键完备、`_meta.version=0.262.0`、`_meta.switch` 含 `PILOTSTD_LEGACY_QSS`、
色值形态合法、`schemes` 规范化 sha256 等于脚本内固定指纹、且**不得等于生成配色**。
⇒ 回滚路径可回退，但任何快照修改必须显式改指纹（受控变更），不是第二份色值真相。
默认路径 `active_color_schemes() is COLOR_SCHEMES`（生成物），legacy 只在环境变量开启时生效。

**4) 守护/回归**：`tests/test_win_tokens_sync.py`（逐键映射 + legacy 受控 6 例）、
`tests/gui/test_themes.py`（主题/回滚既有 22 例 + 布局令牌 4 例）、
`tests/test_win_theme_contrast.py`（对比度 20 例）、`scripts/check_win_visual_literals.py`（G-058）。

## TaskView 执行器拆分（0.274.21，P2-08）

- `web/src/views/TaskView.vue` 五段流水线执行器移到 `web/src/views/TaskView/useTaskRun.ts`，
  状态仍由 TaskView 持有并注入；TaskView 有效行 **465 → 351**（≤400 G-010 阻断线）。
- 新增停止/继续/历史分页 3 例（`TaskView.test.ts` 12 例）；TaskView 行覆盖 74.56% → **80.88%**，
  `useTaskRun.ts` **88.88%**；`scripts/gui_coverage_baseline.json` 同 PR 收紧并纳入新文件。
- 覆盖率评估：G-054 单文件棘轮与 G-034 后端阈值均为阻断门禁；diff coverage 无工具/无历史数据，
  不设无依据阈值（台账 P2-08 记录）。

## GUI-01 查询“进入下载”回调接线（0.275.11）

- `core/_core_init_query.py` 构造 `QueryUIHandler` 时传入
  `on_download_cb=lambda: core.download.on_download()`，复用工具栏已有下载入口；
  “进入下载”点击不再因回调为 `None` 静默无动作。
- 回归：`tests/gui/test_query_download_wiring.py`（按钮 enabled → 点击调用下载入口）+
  既有 `tests/gui/test_query_four_kinds_ui.py` / `tests/gui/test_e2e_query_summary.py` /
  `tests/test_ui_core.py` 通过。GUI-02（完成弹窗占位符）与 GUI-03（导入下载后的归档状态）
  不在本修复范围，仍待汇总处理。

## 2026-12-19 Stage B PR1（Win 流程类）

- **UNREC-01**：`ui/workers/scan.py` 把 `ScanHandler` 的 `failed_files` 回传转换成
  `worker.unrecognized` 路径列表与 `failed_count`，`on_scan_finished` 原样填入 UI 汇总/未识别列表。
- **GUI-02**：`ui/core/handlers/_download.py::on_import_download` 三行 `.format(stats.*)`，不再把
  带 `{}` 的三语模板与 `: 数字` 二次拼接；全类扫描 368 个含占位符模板仅此三处直接拼接。
- **GUI-03**：`DownloadUIHandler` 注入 `parsed_results/clear_table/update_button_states`，导入下载返回
  后调用 manager `adopt_import_download_results` 重建工作区并按“已下载”渲染，空结果也清掉旧行。
- **AUTO-01**：`AutoUIHandler` 的汇总经 `available_numbers`（file_index/标准库现存 + 本轮
  ARCHIVE_MOVED 编号）过滤；待人工清单支持 `manual_download` 原因的新三语文案。
- 回归：`tests/gui/test_stageb_pr1_regressions.py`、`tests/gui/test_auto_flow_engine.py`。
## 2026-12-19 Stage B PR2（界面与设置类）

- **SET-01 设置弹窗**：`SettingsDialog` 用 `QScrollArea(widgetResizable=True)` 包裹 `SettingsPage`，
  确定/取消固定在滚动区外；`showEvent` 调 `_fit_to_screen()`，按 `QScreen.availableGeometry`
  限制宽高（宽-48/高-96，下限 480/400、初始 600×420 起）并把 frame clamp 进可用区域。
- **SET-01 主窗口 restore clamp**：`PersistenceFlowEngine.clamp_window_geometry` 纯函数先收
  width/height 再钳 x/y；`PersistenceHandler.restore_window_geometry` 与 MainWindow
  `_persistence_ops` 的 `_core` 未就绪 fallback 均调用它，恢复的历史窗口几何/尺寸不再出屏。
- **LANG-01/LANG-03**：MainWindow 构造时先 `_load_qt_translator()` 再 `setWindowTitle`，英文重启
  标题直接为英文；`_retranslate_ui` 补 toolbar `btn_aggregate` 文本、全部工具按钮 tooltip、以及
  `_apply_network_snapshot(self._network_state.snapshot())` 刷新状态栏/横幅。LANG-03 的
  `Aggregate Search`/`Online` 是旧语言残留，非 zh_TW 缺键（当前 zh_TW 与 zh_CN 键数相同、无缺失），
  随此处一起修复。
- **LANG-02**：`_table_ops._fit_header_widths()` 用当前 header `fontMetrics().horizontalAdvance`
  +4 像素抬升每一可见列下限（保留用户更宽列与基础 `_col_specs`），在 `_setup_work_table`
  （恢复保存宽度后）与 `_retranslate_ui`（重设三语表头后）调用，英文表头不再被中文固定槽宽截断。
- 回归：`tests/gui/test_stageb_pr2_regressions.py`（小屏 SettingsDialog、restore clamp、
  三语 toolbar/network 刷新、英文标题、English header 宽度）。
## 2026-12-19 Stage B PR3（诊断小项 + 注释）

- **WR-01-I1 显示标签**：`query_result_semantics.failure_reason_label` 经 `task_reason.classify_error`
  得 `outbound_blocked` 时取 `query.result.failure_reason_code.outbound_blocked`（三语“出站被拦截，
  检查防火墙”）；`network_errors.reason_text` 同提示。原始 `error_message` 仍保留。
- **NORM-01 注释**：`_archive.on_normalize` 的缺名称提示前补兜底守卫注释，明确三条来源
  （扫描后未查询直接规范化 / 查询取消或中断 / 查询未收录未识别且文件名不含名称）、正常路径
  不经过以及点“是”调用既有查询入口的后续行为；**只改注释，不改任何可执行语句**。
## 2026-12-19 Stage C B1d 主窗口 restore frame clamp 最小修
- `PersistenceFlowEngine.clamp_window_geometry_to_frame(frame, geometry, available)` 纯函数：保留 Windows 外框
  相对 client 的 left/top/right/bottom 边距；外框尺寸先 min(原外框, 可用区)，位置按外框 clamp，再减边距换回
  `setGeometry` 的 client geometry。修复只用 `geometry()` 时标题栏越过可用区上沿、right/bottom 越界。
- `PersistenceHandler.restore_window_geometry` 与 `_persistence_ops._restore_window_geometry` 在初设后通过
  window-owned 0ms `QTimer`（`schedule_window_frame_clamp`）在 show 后读取真实 `frameGeometry()` 再做
  `clamp_window_to_available_frame`；若可用区小于窗口最小尺寸，先按目标 client 尺寸调低 `minimumSize`，
  保证外框在可用区、标题栏 top≥avail.top。既有非最大化/全屏路径不变。
- 回归：`tests/gui/test_stageb_pr2_regressions.py` 改为断言 `frameGeometry()`（含 `_core`/fallback 两路径、
  800×500 小可用区降 min、注入 `{x:3000,y:-500,w:1300,h:900}` 重启后 frame 完全落在 available）。先红
  4 failed → 修后 4 passed；相关 persistence 套件 152 passed。阶段 C B1a/b/c SettingsDialog 未改。
- 真机 v0.275.14 复验进一步发现：Win32/CUA 可枚举外框含 DWM 隐藏边，比 Qt `frameGeometry()` 再外扩约1–2物理px；`clamp_window_to_available_frame` 对 `availableGeometry` 追加 `_FRAME_SAFETY_INSET=2` 逻辑px 的四边安全余量。回归收紧为 `avail.adjusted(1,1,-1,-1).contains(frame)`（先红4 failed→后绿4 passed）。

## 2026-12-19 注释治理阶段 B B3：分支意图注释

- 范围：announcement/announce/download/ui/web/tasks/task/i18n/quality，本轮给 **96 条 triage A** 补 why 注释（触发范围/正常路径为何不走/后果与代价）；不写 B/C，未改逻辑。
- 仅注释改动：逐文件 Python AST before==after；Web 仅新增/改 `//`；相关测试与独立抽检通过后合批。


## Win 收尾同步（2026-12-19）

- 工具栏 `BaseButton(compact=True)` 仅收紧水平 padding（space_2）+ QToolBar spacing space_2，token 字号/文案/按钮数不变；`_retranslate_ui` 对按钮 updateGeometry/adjustSize 并激活 toolbar layout。
- 新增 `runtime/announcement_auto.py` 后台本机公告采集（启动一次+每小时、手动/后台共享单飞、A关/退出即停、改早一次回填）；`main_window/parts/_announcement_ops.py` 接线并在状态栏显示来源（Web/本机/无/Web未配置）+ 本机公告更新时间。设置页新增可清空的公告起始日期（默认空=不限），移除A/B互斥/仲裁；仅Win。
- 下载状态栏 `download_terminal_status.py` 统一终态（全部成功/部分失败/全失败/全跳过/error/取消），error后finished不覆盖失败；自动重试生命周期回调只读统计。`runtime/retry_drain._tick` None与offline均不消费、online才调 retry_pending。`ArchiveUIHandler.on_normalize` 缺名称点“是”只 `_run_query_cb(); return`，点“否”原流程。

- **WG-01..04 公告管理面（v0.277.0）**：新增 `pilotstd/ui/pages/announcement_center.py` 工具菜单入口，三语；本机公告列表（关键词/来源/有效解析状态/仅收藏）+详情标准明细/原文摘要+标准号收藏星标+重新解析来源后台动作（附件触发解析仅Docker，Win不做）；失败页签默认未解决、任务类型筛选、人工“标记已解决”（只resolved=1）。`ui/runtime/announcement_management_worker.py` 与抓取共用单飞租约，运行中禁关窗/禁重复；A关仍可看已有本地数据但reparse禁用。

- **WG-06 查询历史UI（v0.278+进行中）**：新增 `pilotstd/ui/pages/query_history_dialog.py`（工具菜单“查询历史（本机）”，三语）；只读本机历史列表（时间/输入/结果数/站点/批次标识）与详情回看；未收录/站点失败快照保留错误原文。查询完成后有结果对象就记录，正常零结果或异常中断不记录。

- **WG-07 标准状态统计UI（v0.279+进行中）**：新增 `pilotstd/ui/pages/standard_status_dialog.py`（工具菜单入口，三语）；四卡复用`StandardService.get_stats()`的`file_index.status`口径，未知=`未知桶-upcoming`，不是`standard_validity`；关键词/状态筛选分页列表只读，不触发时效检查。

- **WG-05 通知日志UI（v0.279+进行中）**：新增 `pilotstd/ui/pages/notification_log_dialog.py`（工具菜单入口，三语）；只读`notification_mgr.ops.get_logs(user_id=None,include_system=True)`全库日志，渠道/状态筛选，表格时间/渠道/事件/状态/标题/错误/级别，详情显示正文/错误/原因码；不按账号过滤、不读敏感诊断扩展字段。

- **WG-08 备份/恢复UI（v0.279.0）**：`ui/pages/backup_manager_dialog.py`工具菜单三语页：受管快照清单、旧根只读提示、手动创建、预检报告、确认恢复回调。`_window_lifecycle._quit_app`改用`create_exit_backup`写`backups/pilotstd_exit_*`。`_actions_ops._on_backup_manager`恢复回调：预检通过→`_stop_workers()`→`mgr.shutdown()`关库→恢复→无论成功/失败都`app.quit()`要求重启（失败内核回滚并提示）。

- **WG批3本地只读总览（v0.280.0）**：`announcement_stats_panel.py` 并入公告管理第3tab统计/对账（四卡、来源/解析状态、对账覆盖/差异）；`download_queue_dialog.py` 工具菜单独立只读下载队列（无写按钮、摘要全量、坏负载提示）；`home_dashboard_dialog.py` 工具菜单固定只读本机仪表盘（标准四卡、公告、下载、活动、快捷入口；异常显示—并报错，不显示假0；不拖拽/不替换启动页）。新opener在`parts/_local_pages_ops.py`。

- **2026-12-27 B 异步队列 worker（v1.20）**：`main_window/parts/_actions_ops._init_manager_components` 在 manager 就绪后经 `_network_ops._start_archive_pdf_worker` 启动 `archive_pdf.b_worker` 单例守护线程；启动失败只告警，不阻塞主窗口/其他功能；worker 只消费 PENDING B 作业，不写 UI 状态。**Web** 聚合搜索页新增“本地正文命中”区（`AggregateLocalPdfHits.vue`），本地命中与外部 items 分开显示/打开本地 PDF；**Win Qt 聚合窗口未接入该能力**（v1.20 当时；v1.27 已接入，v1.29 收口重构）。
- **2026-12-28 主线 M1 Win 真实入口（v1.23，方案 A）**：临时 worktree 中真实 `main.py` + CUA 验证通过“启动→导入扫描→直接归档→B 入队→worker→DB/index 终态”；Win 聚合窗口/按钮/工具菜单存在，但只有“合并结果/站点明细”两页签，无本地正文命中区/`search_local_pdf_text` 接线/打开本地 PDF 回调；未发现聚合搜索键盘快捷键（输入框 Enter 仅触发外部搜索）。缺口记入 `docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`（待排期，不计 M1 失败）；Win 关闭流程未停止 B queue worker 并入 M4，M1 已等终态再退出。
- **2026-12-28 主线 M2 Web 构建产物（v1.24）**：开发机隔离临时 worktree + 本机 `uvicorn docker.app:app` 挂载真实 `web/dist`，Playwright Chromium 真实登录验证聚合页“本地正文命中”区（S08 5 条 / S12 6 条 / 空态 0 条）与本地 PDF 新标签打开（200、`application/pdf`、`inline`、`no-store`；原始字节 SHA 与冻结原件一致）；59/59 断言。**Web 生产构建需构建期 `VITE_SUPERUSER_USERNAME`**（CI Docker 构建为 `superadmin`），缺失时 PROD 下白屏（G-028）；既有无 env dist 不可用，按 CI 口径重建后验证。非 Docker/目标部署验证。
- **2026-12-28 主线 M4 队列可靠性（v1.26）**：`_network_ops._start_archive_pdf_worker` 启动 B worker 时把 `mgr.notification_mgr.send_event` 作为 `notifier` 传入（复用既有通知管理器，不直接操作 UI 控件；无通知管理器时传 None）；`_window_lifecycle._quit_app`（标题栏关闭与托盘退出共同路径）开头调用新增 `_stop_archive_pdf_worker()` → `archive_pdf.b_worker.stop_queue_worker()`（幂等、join 5s、异常只告警），覆盖退出与托盘退出；`_actions_ops._on_backup_manager` 备份恢复路径在 `_stop_workers()` 后、`_mgr.shutdown()` 前同样停止 B worker。**未改** `_stop_workers`（取消）的 B worker 停止（已知范围）；关闭超时 5s 后 mid-OCR attempt 留 `PROCESSING`，待 lease 过期由下次启动回收。GUI 验证：`tests/gui/test_archive_pdf_m4_shutdown.py`（真实窗口 `_quit_app` 调 `stop_queue_worker`）+ 既有退出/初始化测试，共 10 passed；Win 启动注入/关闭接线另 4 例单测（含真实 worker 线程停止）；未另用 CUA 桌面复跑关闭。Worker 侧重试/lease/回收/fencing/通知见 `docs/architecture.md` 与契约 v0.7 §10。
- **2026-12-28 后续 Win 聚合搜索本地正文命中与打开本地 PDF（v1.27）**：新增 `ui/pages/aggregate_local_pdf.py`（`LocalPdfHitsPanel`：第三页签“本地正文命中”、覆盖提示、6 列表格、打开按钮/双击；等待/空/失败/禁用/不可用/取消）；`ui/workers/aggregate.py` 新增 `LocalPdfSearchWorker`；`aggregate_search.py` 最小接线（396→399 有效行，移除本文件私有列常量、改用 `render` 常量）。检索复用 `search_local_pdf_text`+`search_settings`，本地独立 QThread，外部失败/禁用不清空本地、本地失败不阻断外部；打开按 `lineage_id` 经 ACTIVE/允许根/PDF/存在校验后交系统默认查看器（不显示路径；页码仅展示、不保证跳页）；**不新增快捷键**（用户确认）。真实 CUA：`管道材料` 5 条、`公称直径` 6 条、空词 0 条；SumatraPDF 打开 HGT/GBT（只读进程命令行核对）；库/DB 未变。测试 `tests/gui/test_aggregate_local_pdf.py` 8 例+相关回归 69 passed；门禁 exit 0；残余（查看器内部渲染/跳页未验证、CUA 对查看器访问未授权、截图片段列已遮挡、atexit/Windows fatal exception 噪声）见 `docs/audits/evidence/2026-12-28-win-aggregate-local-hits/` 与方案 v1.27 §5.12。**以上为 v1.27 当时口径；2026-12-29 v1.29 收口见下条。**

- **2026-12-29 Win 聚合搜索本地正文命中残余收口（v1.29；23 项全部闭环）**：残余 23 项（P1×4、P2×10、P3×9）全部闭环并回写清单 v1.2（实现 `bc9d8a42`、修复 `04308ba1`、测试 `a256acd4`）；**未 push/合并/部署**；逐项见 closure report §3、决策 D-01..D-05。**结构**：`AggregateSearchDialog` 主标签改为“外部查询结果 / 本地查询结果”，外部主标签内嵌“结果列表 / 站点信息”二级页签（新增 `aggregate_search_tabs.py`，46 有效行）；旧“合并结果/站点明细/本地正文命中”三页签废除；`aggregate_local_pdf.py`（385）+ `aggregate_local_pdf_support.py`（94）承担本地面板：刷新本地结果/独立取消/重试（超时、错误）/超时与错误分类/覆盖率摘要/单元格 tooltip/可访问名称/打开按钮 tooltip“不保证自动跳到命中页码”；`workers/aggregate.py`（126）增加本地独立取消与超时、`contextvars.copy_context()` 保留 UI 语言上下文（en/zh_TW 超时详情不再回落 zh_CN）；`ui/widgets/base_table.py` 设 `setTabKeyNavigation(False)`（正向 Tab 离开表格可达刷新/打开/关闭，方向键仍导航单元格）；`_run_main.py` aboutToQuit 关闭 LogHandler + `logging.shutdown()` + 移除 `_handlerList` 弱引用（P3-04 atexit 修复）；`aggregate_search.py` 最终有效行 **386**、`aggregate_local_pdf.py` **385**。**提示/三语**：覆盖提示三语改为“本地正文检索覆盖已处理及已回填文件；未回填的历史文件不会出现在结果中”；覆盖率摘要与本地状态（ok/disabled/unavailable/timeout/error）三语；20 状态×3 语本地化；新增键同步 zh_CN/zh_TW/en。**测试**：新增 `tests/gui/test_aggregate_local_pdf_states.py`（状态矩阵 9/9，日志 10 passed，另覆盖率 SQL 1 例）、`test_aggregate_local_pdf_i18n_a11y.py`（三语×四主题×DPI 36/36；P2-04 60/60；P3-08 tooltip；a11y 3/3）、`tests/gui/helpers/aggregate_local_pdf_evidence.py`、`test_base_table.py`（+1）、worker 超时详情（+1）；既有本地/GUI 15 例通过；ruff 通过；屏幕阅读器未测试。**真实 Win 入口（CUA）**：`env-backfill30` 两主标签/站点二级、`管道材料` 本地 5 条、状态“现行”、覆盖率 30/30 份/619 页、B 作业 28 完成+2 部分、刷新保持 5 条且外部摘要未重跑、SumatraPDF 进程命令行确认打开 HGT 20646.4-1999；`env-synthetic` 长文件名+空元数据回退文件名、打开合成 PDF、移走文件后打开失败且不启动查看器；`env-empty`/`env-disabled`/`env-outside`；en+暗夜黑、zh_TW+护眼绿；5 个源运行环境退出 `atexit=0`，CUA UIA 触发 `0x8001010d` 各 1 条（P1-04 环境交互）。**残余边界**：50x 短词组 p95 1,083.7ms 略超 1s 目标；timeout 仅 SQL 阶段；Web 刷新/重试重跑整轮外部（Win 仅重跑本地）；回填仅临时 30 样本库、生产未执行；旧跨 Python 版本冻结 DB 需同版本 exe 自愈或重建；CUA 对 SumatraPDF/Edge 授权 `APP_ACCESS_TIMED_OUT`（以进程命令行 + PDFium 渲染 + Web Chromium 查看器替代；未做应用内查看器/不保证跳页）；屏幕阅读器未测试；未做真实生产部署。证据 `docs/audits/evidence/2026-12-29-win-local-hits-closure/`（`win-final/`、`p2-07-states/`、`p2-03-i18n-a11y/`、`web-e2e/`、`web-parity/` 等）、closure report、方案 v1.29 §5.12、契约 v0.8 §11、`08-known-boundaries.md`。


### 2026-12-30 合并后 CI 修复（注释同步与 GUI 测试归属）

- `pilotstd/ui/pages/aggregate_local_pdf.py`、`aggregate_local_pdf_support.py`、`aggregate_search_semantics.py` 仅补充 G-064 意图注释（禁用/配置异常/越界/空状态/路径校验等早退原因），无逻辑/行为变更；相关测试 `tests/gui/test_aggregate_local_pdf*.py` 保持。
- **测试归属修正**：原 `tests/unit/archive_pdf/test_archive_pdf_b_m4_host_wiring.py`（Win 宿主接线 4 例）模块级导入 `pilotstd.ui`，在无 PyQt6 的 backend CI 收集失败；已整体移至 `tests/gui/test_archive_pdf_b_m4_host_wiring.py`，由安装 PyQt6 的 GUI 作业运行，4 项仍通过。G-053 导入守卫只覆盖根目录 `tests/test_*.py`，嵌套路径缺口已记录，建议后续扩围。

### 2027-01-01 GOV-03a Win 日期/时间显示本地化（时刻类时间戳）

- 新增纯 Python 共享显示模块 `pilotstd/i18n/datetime_format.py`（`format_datetime` / `format_date`）：按 `get_language()` 取当前语言模板，模板放 `pilotstd/i18n/*.json` 的 `datetime.datetime` / `datetime.date`；带偏移转本地、`assume_utc=True` 专用于 SQLite UTC naive（公告失败明细 `created_at`）、仅日期不换算、非法/空值回退原文/空；不写库，不使用系统 locale 或 `strftime` 本地化月份。
- 接入：任务中心（去掉 `updated_at[:19]`，列表+明细）、查询历史（列表+详情）、通知日志 `sent_at`、公告失败明细 `created_at`、公告统计 `latest_updated_at`、标准状态 `last_checked_at`（UTC→本地）、下载队列 `next_retry_at`/`updated_at`、备份 `created_at`、首页仪表盘三处时间、状态栏公告更新时间、离线查看缓存时间（改用 `query.result.tooltip.cached_at` 三语 key，移除中文临时 key）、查询结果 tooltip `cached_at`。
- `_retranslate_ui()` 末尾调用 `_refresh_announcement_source_ui()`，切语言后状态栏公告标签/时间随当前语言重绘；模态列表/对话框在打开时按当前语言渲染。
- 测试：`tests/unit/test_datetime_format.py`（三语/时区/`assume_utc`/date-only/非法回退/调用时读取）；更新 `tests/gui/test_task_center_dialog.py`、`tests/gui/test_main_window_core.py`、`tests/gui/test_coverage_table.py`、`tests/gui/test_query_result_semantics.py`；设计/边界见 `docs/plans/2027-01-01-win-datetime-display.md`。**未做**：通知构建器/历史 body（A6/C1–C6）、业务日期源串/导出（B1–B3）、QDateEdit（D1/D2）、`fetch_failures` 写入语义与 v73 历史数据。

### 2027-01-02 GOV-13 Win 表格/弹窗守护收口

- `pilotstd/ui/pending_list_panel.py` 的待确认列表由直接 `QTableWidget(0, 4)` 改为 `BaseTable(0, 4)`；保留 4 列、只读、整行选择、斑马纹与现有刷新/分页语义，样式与行高统一由 `BaseTable` 令牌承担。
- `tests/test_ui/test_win_table_dialog_unification.py` 的 `PendingQueryDialog` 公开表面期望改为 B3 起实际采用的 `setMinimumSize(760, 520)`（原 540×320 为初始实现，B3 嵌入待确认面板时已调整）；未回退产品尺寸。
- 验证：`tests/test_ui/test_win_table_dialog_unification.py` 与 `tests/gui/test_pending_list_panel.py` 共 25 passed；完整本地门禁见本 PR。

### 2027-01-02 GOV-10 Win 业务日期显示本地化与导出 raw 边界

- 新增 `pilotstd/ui/date_cells.py`：业务日期单元格显示期用共享 `format_date` 按当前语言格式化；`UserRole` 保存原始值，`_table_to_list` 导出/项目保存与 `_retranslate_ui` 重绘都读 raw。
- 接入：工作台行初始化（`_table_ops._add_table_row`，列 6/7 = `COL_PUBLISH_DATE`/`COL_IMPLEMENT_DATE`）、查询结果写入（`_query_ops._on_query_result_ready` 与 `QueryUIHandler.on_query_result_ready` 经 `apply_result_cell`）、公告列表发布日期列（`announcement_center._cell` 列 1）、项目恢复（`_add_row_from_dict`）。
- 边界：仅对可解析 ISO 日期格式化；仅年份/中文文本/非法日历日期原文回退；查询汇总 CSV（`_query_summary`）与诊断/文件名/日志保持机器格式；`build_result_cells` 仍输出源值（纯逻辑映射不变），本地化发生在单元格层。
- 测试：新增 `tests/gui/test_win_business_dates.py`（三语、非 ISO 回退、UserRole/导出 raw、切语言重排、项目恢复、查询结果、公告列表）；更新 `tests/gui/test_e2e_query.py` 的日期列期望为 zh_CN 显示并断言 raw。

### 2027-01-02 GOV-11 Win QDateEdit 显示格式与日历 locale

- 新增 `pilotstd/ui/date_inputs.py`：`display_format()` 从当前语言 `datetime.date` 模板推导（zh `yyyy/MM/dd`、en `MM/dd/yyyy`）；`locale_for_language()` 显式映射 `zh_CN`/`zh_TW`/`en_US`（未知语言回退 zh_CN）；`apply_date_input_display()` 同时设置 QDateEdit 与 `calendarWidget()` 的 locale，不改日期值。
- 接入：`_announce.py` 公告检查起始日期控件、`_settings.py` 设置页起始日期控件；`_settings_io.py` 与 `_announce.py` 的 `QDate.fromString/toString("yyyy-MM-dd")` 读写保持 ISO，不随显示语言变化。
- 测试：新增 `tests/gui/test_win_date_inputs.py`（三语格式/QLocale、日历 locale、ISO 值往返、设置页保存仍 ISO、公告检查对话框构造路径）；相关回归 `test_settings_*`/`test_e2e_announce`/`test_stageb_pr2_regressions` + `test_main_window_core`/`test_base_input` 通过。

### 2027-01-02 GOV-09 Win 通知构建语言同步

- `_theme_ops._apply_language`（启动与设置关闭后）与 `_ui_setup_ops._wire_tray_event_sink`（接本地托盘）调用 `_sync_notification_build_language()`，把 `appearance.language` 显式交给 `NotificationManager.set_build_language`；worker 线程与聚合定时器线程构建的通知使用 UI 语言与日期格式（不再依赖 `ContextVar` 继承）。
- 历史 `notification_log.title/body` 保持创建时语言快照、不重绘（契约与理由见 `docs/architecture/notification-system.md` 第六节）。
- 测试：`tests/gui/test_win_notification_language.py`（en/zh_CN 同步、worker 线程构建、历史 body 快照）。
