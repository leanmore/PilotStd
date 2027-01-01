"""Extracted UI setup methods for MainWindow."""

from __future__ import annotations

import logging
import signal

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QProgressBar,
    QSplitter,
    QStatusBar,
    QSystemTrayIcon,
    QTableWidget,
    QTextEdit,
    QToolBar,
    QTreeWidget,
    QVBoxLayout,
    QWidget,
)

from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_table import BaseTable

from ....i18n import _
from ...table_constants import WORK_COLUMN_KEYS, WORK_COLUMNS
from ...theme_tokens import token_color

logger = logging.getLogger("pilotstd.ui")


# ── 系统托盘 ──


def _setup_tray(self) -> None:
    """初始化系统托盘图标和右键菜单。"""
    self._tray = QSystemTrayIcon(self)
    self._tray.setIcon(self.windowIcon())
    self._tray.setToolTip("PilotStd")
    tray_menu = QMenu()
    tray_menu.addAction(_("tray_show"), self._restore_from_tray)
    tray_menu.addSeparator()
    tray_menu.addAction(_("exit"), self._quit_app)
    self._tray.setContextMenu(tray_menu)
    self._tray.activated.connect(self._on_tray_activated)
    self._tray.show()
    from ....platform.notify import NotifyService

    NotifyService.init(self._tray)


class _TrayEventBridge(QObject):
    """把工作线程里的业务事件切回主线程后弹托盘气泡（W2 按端分流）。

    `send_event` 可能在工作线程被调用，而托盘是 GUI 对象（Qt 要求 GUI 调用在主线程）；
    经信号跨线程投递，Qt 会按接收者所在线程排队执行。
    """

    # 分档节流开关（W3）：默认开，由 `_wire_tray_event_sink` 按配置注入。
    # 类属性给默认值，`__init__` 里再赋一次实例属性——G-011 只认 `self.x = …` 形式的定义。
    throttle = True

    # 载荷：`(event_type, title, message, level)`
    # 两个命名约束：① **不能**叫 `event`——会遮蔽 `QObject.event(QEvent)` 虚函数，
    # PyQt 抛 "native Qt signal is not callable"；② 后缀须落在门禁 G-011 认可的信号后缀
    # （`_changed` / `_ready` / `_occurred`）内，否则被当作"引用未定义的属性"。
    tray_event_occurred = pyqtSignal(str, str, str, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.throttle = True
        self.tray_event_occurred.connect(self._show)

    def _show(self, event_type: str, title: str, message: str, level: str) -> None:
        """在主线程把一条事件弹成托盘气泡（信号槽）。

        - 本方法由信号投递到主线程执行，故可以安全触碰托盘（GUI 对象）；
        - 按 `level` 选警告形态：`warning`/`error` 走 `show_warning`（立即、警示图标），
          其余走 `show`（信息图标，受 3 秒同标题防抖与自动暂停约束）；
        - `event_type` 传给 `show_event` 做**事件键优先**的主题判定（D-3），托盘本身仍只展示标题/正文。
        """
        from ....platform.notify import NotifyService

        service = NotifyService.get()
        if self.throttle:
            # W3：长阶段 60 秒/主题；警告在 show_event 内部立即发射
            service.show_event(title, message, level, event_type=event_type)
        elif level in ("warning", "error"):
            service.show_warning(title, message)
        else:
            service.show(title, message)


def _wire_tray_event_sink(self) -> None:
    """把通知管理器的本地信号出口接到托盘（W2）；开关关闭或托盘缺失时不接。

    分流点只有这一处：Docker 端不调用本方法 ⇒ 事件仍由渠道承载；桌面端接上后，
    业务事件（scan_complete / download_complete / …）不再"两头都不落"。
    """
    # GOV-09：接本地托盘的同一路径同步通知构建语言（UI 语言），不依赖 worker 线程继承。
    # 走模块级函数而非 self 方法：单元测试用最小窗口替身（无 MainWindow 类方法）调用本函数。
    from ._theme_ops import _sync_notification_build_language

    _sync_notification_build_language(self)
    if not self._config.get("notification.windows_tray_events", True):
        logger.info(_("tray_events_disabled"))
        return
    if getattr(self, "_tray", None) is None:
        return
    self._tray_event_bridge = _TrayEventBridge(self)
    # W3：分档节流开关随分流一起接线（关闭即走不节流的 show/show_warning）
    self._tray_event_bridge.throttle = self._config.get("notification.windows_tray_throttle", True)
    self._mgr.notification_mgr.set_local_sink(
        lambda msg: self._tray_event_bridge.tray_event_occurred.emit(
            msg.event_type or "", msg.title or "", msg.body or "", msg.level or "info"
        )
    )


# ── 托盘双击恢复 ──


def _on_tray_activated(self, reason: object) -> None:
    """系统托盘双击时恢复主窗口。"""
    if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
        self._restore_from_tray()


# ── 菜单栏构建 ──


def _setup_menu(self) -> None:
    """构建主窗口菜单栏：文件 / 工具 / 设置 / 帮助。"""
    mb = self.menuBar()
    assert mb is not None, _("action.assert.menubar")
    self._file_menu = mb.addMenu(_("file"))
    file_menu = self._file_menu
    a = file_menu.addAction(_("open_file"), self._on_open_file)
    a.setToolTip(_("menu.tip.import_file"))
    a = file_menu.addAction(_("open_folder"), self._on_open_folder)
    a.setToolTip(_("menu.tip.import_folder"))
    file_menu.addSeparator()
    save_result_menu = file_menu.addMenu(_("export_sheet"))
    save_result_menu.setToolTip(_("menu.tip.export_table"))
    save_result_menu.addAction(_("export_txt"), lambda: self._on_save_result("txt"))
    save_result_menu.addAction(_("export_csv"), lambda: self._on_save_result("csv"))
    file_menu.addSeparator()
    a = file_menu.addAction(_("export_file_list"), self._on_export_file_list)
    a.setToolTip(_("menu.tip.export_file_list"))
    a = file_menu.addAction(_("export_folder_tree"), self._on_export_folder_tree)
    a.setToolTip(_("menu.tip.export_folder_tree"))
    file_menu.addSeparator()
    a = file_menu.addAction(_("save_query_project"), self._on_save_query_project)
    a.setToolTip(_("menu.tip.save_query_project"))
    a = file_menu.addAction(_("save_download_project"), self._on_save_download_project)
    a.setToolTip(_("menu.tip.save_download_project"))
    a = file_menu.addAction(_("import_download"), self._on_import_download)
    a.setToolTip(_("menu.tip.import_download"))
    file_menu.addSeparator()
    a = file_menu.addAction(_("open_project"), self._on_open_project)
    a.setToolTip(_("menu.tip.open_project"))
    file_menu.addSeparator()
    a = file_menu.addAction(_("exit"), self.close)
    a.setToolTip(_("menu.tip.exit"))
    tool_menu = mb.addMenu(_("tools"))
    rule_action = tool_menu.addAction(_("query_rules"), self._on_rule_query)
    rule_action.setToolTip(_("menu.tip.rules"))
    tool_menu.addAction(_("task_center"), self._on_task_center)
    tool_menu.addAction(_("announcement.center_title"), self._on_announcement_center)
    tool_menu.addAction(_("query_history.title"), self._on_query_history)
    tool_menu.addAction(_("standard_status.title"), self._on_standard_status)
    tool_menu.addAction(_("notification_log.title"), self._on_notification_log)
    tool_menu.addAction(_("backup.title"), self._on_backup_manager)
    tool_menu.addAction(_("download_queue.title"), self._on_download_queue)
    tool_menu.addAction(_("dashboard.title"), self._on_home_dashboard)
    # B2：聚合搜索入口（管理器就绪后按 query.aggregate.enabled 启用；见 _apply_aggregate_entry_state）
    self._aggregate_action = tool_menu.addAction(_("menu_aggregate_search"), lambda: self._on_aggregate_search())
    self._aggregate_action.setToolTip(_("toolbar_aggregate_tooltip"))
    self._aggregate_action.setEnabled(False)
    tool_menu.addSeparator()
    tool_menu.addAction(_("cleanup_empty_dirs"), self._on_cleanup_empty_dirs)
    tool_menu.addAction(_("collect_unrecognized"), self._on_collect_unrecognized)
    tool_menu.addSeparator()
    tool_menu.addAction(_("export_diag"), self._on_export_diag)
    tool_menu.addSeparator()
    tool_menu.addAction(_("pending_query"), self._on_pending_query)
    settings_menu = mb.addMenu(_("settings"))
    settings_menu.addAction(_("preferences"), self._on_settings)
    help_menu = mb.addMenu(_("help"))
    help_menu.addAction(_("check_update"), self._on_check_update)
    # v0.260.0：核心初始化失败时的诊断入口——不依赖 manager/通知模块，始终可用。
    help_menu.addAction(_("menu_diag_info"), self._show_diagnose_info)
    help_menu.addAction(_("about"), self._on_about)


# ── 工具栏构建 ──


def _setup_toolbar(self) -> None:
    """构建工具栏：导入、查询、下载、规范化、保存、自动、公告、暂停、取消。"""
    self.toolbar = QToolBar(_("toolbar_main"))
    self.toolbar.setMovable(False)
    self.toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.toolbar)
    style = self.style()
    assert style is not None, _("action.assert.style")
    self.btn_select = BaseButton(_("toolbar_import"), kind="primary", compact=True)
    self.btn_select.setIcon(style.standardIcon(style.StandardPixmap.SP_DirOpenIcon))
    self.btn_select.setToolTip(_("menu.tip.import_folder_to_project"))
    self.btn_select.clicked.connect(self._on_select)
    self.toolbar.addWidget(self.btn_select)
    self.btn_query = BaseButton(_("toolbar_query"), kind="primary", compact=True)
    self.btn_query.setIcon(style.standardIcon(style.StandardPixmap.SP_FileDialogContentsView))
    self.btn_query.setToolTip(_("toolbar.tip.query"))
    self.btn_query.clicked.connect(self._on_query)
    self.toolbar.addWidget(self.btn_query)
    self.btn_download = BaseButton(_("toolbar_download"), kind="primary", compact=True)
    self.btn_download.setIcon(style.standardIcon(style.StandardPixmap.SP_ArrowDown))
    self.btn_download.setToolTip(_("toolbar.tip.download"))
    self.btn_download.clicked.connect(self._on_download)
    self.toolbar.addWidget(self.btn_download)
    self.btn_normalize = BaseButton(_("toolbar_normalize"), kind="primary", compact=True)
    self.btn_normalize.setIcon(style.standardIcon(style.StandardPixmap.SP_FileDialogDetailedView))
    self.btn_normalize.setToolTip(_("toolbar.tip.normalize"))
    self.btn_normalize.clicked.connect(self._on_normalize)
    self.toolbar.addWidget(self.btn_normalize)
    self.btn_save = BaseButton(_("toolbar_save"), kind="primary", compact=True)
    self.btn_save.setIcon(style.standardIcon(style.StandardPixmap.SP_DriveFDIcon))
    self.btn_save.setToolTip(_("toolbar.tip.save"))
    self.btn_save.clicked.connect(self._on_save_to_folder)
    self.toolbar.addWidget(self.btn_save)
    self.btn_auto = BaseButton(_("toolbar_auto"), kind="primary", compact=True)
    self.btn_auto.setIcon(style.standardIcon(style.StandardPixmap.SP_MediaPlay))
    self.btn_auto.setToolTip(_("toolbar.tip.auto"))
    self.btn_auto.clicked.connect(self._on_auto_run)
    self.toolbar.addWidget(self.btn_auto)
    self.btn_announce = BaseButton(_("toolbar_announce"), kind="primary", compact=True)
    self.btn_announce.setIcon(style.standardIcon(style.StandardPixmap.SP_MessageBoxWarning))
    self.btn_announce.setToolTip(_("toolbar.tip.announce"))
    self.btn_announce.clicked.connect(self._on_check_announcements)
    self.toolbar.addWidget(self.btn_announce)
    # B2：聚合搜索入口（只读跨站检索；关闭配置时置灰，见 _apply_aggregate_entry_state）
    self.btn_aggregate = BaseButton(_("toolbar_aggregate"), kind="secondary", compact=True)
    self.btn_aggregate.setIcon(style.standardIcon(style.StandardPixmap.SP_FileDialogContentsView))
    self.btn_aggregate.setToolTip(_("toolbar_aggregate_tooltip"))
    self.btn_aggregate.clicked.connect(lambda: self._on_aggregate_search())
    self.btn_aggregate.setEnabled(False)  # 管理器就绪前禁用（_init_manager 统一开闸）
    self.toolbar.addWidget(self.btn_aggregate)
    self.toolbar.addSeparator()
    self.btn_pause = BaseButton(_("toolbar_pause"), kind="secondary", compact=True)
    self.btn_pause.setIcon(style.standardIcon(style.StandardPixmap.SP_MediaPause))
    self.btn_pause.setToolTip(_("toolbar.tip.pause_resume"))
    self.btn_pause.clicked.connect(self._on_pause_toggle)
    self.btn_pause.setEnabled(False)
    self.toolbar.addWidget(self.btn_pause)
    self.btn_cancel = BaseButton(_("toolbar_cancel"), kind="ghost", compact=True)
    self.btn_cancel.setIcon(style.standardIcon(style.StandardPixmap.SP_DialogCancelButton))
    self.btn_cancel.setToolTip(_("toolbar.tip.cancel"))
    self.btn_cancel.clicked.connect(self._on_cancel)
    self.btn_cancel.setEnabled(False)
    self.toolbar.addWidget(self.btn_cancel)
    self.toolbar.addSeparator()


# ── 文件树构建 ──


def _setup_file_tree(self) -> QWidget:
    """构建左侧文件导航树控件。"""
    self.file_tree = QTreeWidget()
    self.file_tree.setHeaderLabel(_("file_nav"))
    self.file_tree.setColumnCount(1)
    self.file_tree.setAnimated(False)  # 关闭展开/折叠动画，减少主线程开销
    self.file_tree.itemExpanded.connect(self._on_tree_item_expanded)
    self.file_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    self.file_tree.customContextMenuRequested.connect(self._on_file_tree_context_menu)
    self._populate_quick_access()
    left_widget = QWidget()
    left_layout = QVBoxLayout(left_widget)
    left_layout.setContentsMargins(0, 0, 0, 0)
    left_layout.addWidget(self.file_tree)
    return left_widget


# ── 工作区表格构建 ──


def _setup_work_table(self) -> None:
    """构建中央工作区 BaseTable，设置列宽、排序、右键菜单等。"""
    self.work_table = BaseTable()
    self.work_table.setColumnCount(len(WORK_COLUMNS))
    self.work_table.setHorizontalHeaderLabels([_(WORK_COLUMN_KEYS[c]) for c in range(len(WORK_COLUMNS))])
    header = self.work_table.horizontalHeader()
    for c in range(len(WORK_COLUMNS)):
        header.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive)
    # 最后一列（B1 起为「输入形态」）拉伸填满剩余宽度
    header.setSectionResizeMode(len(WORK_COLUMNS) - 1, QHeaderView.ResizeMode.Stretch)
    self._col_specs = {
        0: (34, 34),
        1: (54, 54),
        2: (93, 93),
        3: (241, 241),
        4: (54, 54),
        5: (93, 93),
        6: (60, 60),
        7: (60, 60),
        8: (65, 65),
        9: (34, 34),
        10: (70, 30),
    }
    self.work_table.horizontalHeader().setMinimumSectionSize(30)
    for c, (w, mn) in self._col_specs.items():
        self.work_table.setColumnWidth(c, w)
    header.sectionResized.connect(self._enforce_min_column_width)
    header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    header.customContextMenuRequested.connect(self._on_header_context_menu)
    self._load_column_visibility()
    self._restore_column_widths()
    self._fit_header_widths()
    self._restore_sort_state()
    self.work_table.setAlternatingRowColors(True)
    self.work_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    self.work_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectItems)
    self.work_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
    self.work_table.setSortingEnabled(True)
    self.work_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    self.work_table.customContextMenuRequested.connect(self._on_work_table_context_menu)
    self.work_table.keyPressEvent = self._table_key_press_event
    self._right_splitter.addWidget(self.work_table)


# ── 日志面板构建 ──


def _setup_log_panel(self) -> None:
    """构建右侧日志面板：标题 + 进度条 + 只读 QTextEdit。"""
    log_widget = QWidget()
    log_layout = QVBoxLayout(log_widget)
    log_layout.setContentsMargins(0, 0, 10, 0)
    log_header = QHBoxLayout()
    log_label = QLabel(_("work_log"))
    self._log_label = log_label
    log_label.setStyleSheet("font-weight: bold; padding: 2px 4px;")
    log_header.addWidget(log_label)
    self.progress_bar = QProgressBar()
    self.progress_bar.setFormat("%p%")
    self.progress_bar.setTextVisible(True)
    self.progress_bar.setValue(0)
    log_header.addWidget(self.progress_bar, 1)
    log_layout.addLayout(log_header)
    self.log_view = QTextEdit()
    self.log_view.setReadOnly(True)
    self.log_view.setPlaceholderText(_("log_placeholder"))
    log_layout.addWidget(self.log_view)
    self._right_splitter.addWidget(log_widget)


# ── 中央布局组装 ──


def _setup_central(self) -> None:
    """组装主窗口中央区域：水平分割器（文件树 + 垂直分割器（表格 + 日志））。"""
    self._main_splitter = QSplitter(Qt.Orientation.Horizontal)
    self._right_splitter = QSplitter(Qt.Orientation.Vertical)
    left_widget = self._setup_file_tree()
    self._setup_work_table()
    self._setup_log_panel()
    self._right_splitter.setSizes([500, 200])
    self._restore_splitter_sizes()
    self._main_splitter.addWidget(left_widget)
    self._main_splitter.addWidget(self._right_splitter)
    self._main_splitter.setStretchFactor(0, 0)
    self._main_splitter.setStretchFactor(1, 1)
    self._main_splitter.setSizes([200, 700])
    self.setCentralWidget(self._main_splitter)


# ── 状态栏 ──


def _setup_status_bar(self) -> None:
    """构建底部状态栏。"""
    self.status_bar = QStatusBar()
    self.status_bar.setStyleSheet(f"font-size: 10pt; color: {token_color('textDim')};")
    self.status_bar.showMessage(_("ready"))
    self.setStatusBar(self.status_bar)


# ── 日志处理器 ──


def _setup_log_handler(self) -> None:
    """安装 LogHandler 将 Python logging 输出重定向到 QTextEdit 日志面板。"""
    from ...workers import LogHandler

    handler = LogHandler(self.log_view)
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.DEBUG)
    self._log_handler = handler
    self._apply_language()
    logger.info("PilotStd 启动完成")


# ── 扫描器初始化 ──


def _setup_scanner(self) -> None:
    """初始化扫描结果列表和未识别文件列表。"""
    self._parsed_results = []
    logger.debug("MainWindow._parsed_results 初始化: id=%s", id(self._parsed_results))
    self._unrecognized_files = []
    self._scan_source_root = ""


# ── 自动保存 ──


def _setup_auto_save(self) -> None:
    """注册应用退出时的自动保存钩子（aboutToQuit + atexit + SIGTERM）。"""
    app = QApplication.instance()
    assert app is not None, _("action.assert.app_init")
    app.aboutToQuit.connect(self._on_auto_save)
    app.aboutToQuit.connect(self._on_shutdown_aggregator)
    import atexit

    atexit.register(self._on_atexit_save)
    try:
        signal.signal(signal.SIGTERM, lambda *a: self._on_auto_save())
    except (ValueError, OSError) as e:
        # 非主线程注册信号处理器会抛 ValueError：属预期，但要留痕
        logger.debug("SIGTERM handler not installed: %s", e)


# ── 关闭聚合器 ──


def _on_shutdown_aggregator(self) -> None:
    """应用退出时关闭通知聚合器。"""
    try:
        from pilotstd.core.notification_aggregator import NotificationAggregator

        NotificationAggregator().shutdown()
    except Exception as e:
        # 退出路径：关闭失败不能阻断退出，但必须可观测
        logger.warning("shutdown notification aggregator failed: %s", e)
