"""Application entry point — extracted from main_window/__init__.py for G-010 compliance."""

from __future__ import annotations

import logging
import os
import sys

from PyQt6.QtCore import QMessageLogContext, QTimer, QtMsgType, qInstallMessageHandler
from PyQt6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

# 数据目录下的下载目录名（唯一口径：`data_dir/downloads`）
DOWNLOAD_DIR_NAME = "downloads"


def _ensure_downloads_dir() -> str | None:
    """预创建下载目录：解析后的**数据目录**下 `downloads/`，绝不写 exe 目录。

    背景（2026-12-04，v0.264.0）：旧实现写 `os.path.dirname(sys.executable)/downloads`
    ——onefile 下这是用户放 exe 的目录，U 盘/只读目录会 `PermissionError`，且与
    `StoragePathsPort` 的数据目录语义不一致（exe 同级数据目录只读时会回退到
    `%APPDATA%`/`%TEMP%`，下载目录却仍留在原 exe 目录）。

    契约：
    - 路径 = `pilotstd.core.config.host_paths.current().data_dir`/`downloads`；
    - 创建失败**只记 WARNING 并继续**（下载引擎会按需再建；启动不得被目录权限阻断）；
    - 未注入解析器：非冻结（开发）按默认语义（仓库 `data/`）创建；**冻结态未注入**则
      WARNING 并放弃预创建（默认语义会落到只读/临时的 `_MEIPASS`，不写包内目录）。

    Returns
    -------
    str | None
        创建成功返回目录路径；失败返回 None（调用方无需处理）。
    """
    from pilotstd.core.config import host_paths
    from pilotstd.core.frozen import is_frozen

    if is_frozen() and not host_paths.is_configured():
        # 冻结态未注入解析器：默认语义会落到 `_MEIPASS`（只读/临时包内）而不是用户数据区，
        # 明确 WARNING 并放弃预创建（下载引擎会按需在真实数据目录创建）。
        logger.warning("host paths not configured in frozen app; skip downloads dir pre-create")
        return None
    try:
        data_dir = host_paths.current().data_dir
        dl_dir = os.path.join(data_dir, DOWNLOAD_DIR_NAME)
        os.makedirs(dl_dir, exist_ok=True)
        return dl_dir
    except OSError as exc:
        # 目录创建失败不阻断启动：下载链路自身会给出可见失败原因
        logger.warning("pre-create downloads dir failed (startup continues): %s", exc)
        return None


def run(guard: object = None) -> None:
    """启动 GUI 应用。

    guard: 桌面单实例守卫（main.py 注入）；第二实例已提前退出，这里只负责在首实例
    上启动"激活消息"监听，收到第二实例消息时还原/唤醒窗口。
    """
    from pilotstd.core.config import ConfigManager
    from pilotstd.core.frozen import is_frozen
    from pilotstd.core.logger import LoggerManager
    from pilotstd.core.project import ProjectManager
    from pilotstd.platform.desktop_bridge import install_desktop_bridge

    from .. import MainWindow

    LoggerManager(level=logging.INFO)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    # V1/V5：Qt 通知桥在 Desktop 层安装；Core 聚合器只保留注入点（无 Qt 可运行）
    install_desktop_bridge()

    # ──界面框架消息处理器：捕获界面框架++层致命/严重错误→_文本──
    _qt_fatal_seen = False

    def _qt_message_handler(msg_type: QtMsgType, ctx: QMessageLogContext, msg: str | None) -> None:
        """Qt 消息处理器：捕获 C++ 层致命/严重错误并写入 stderr。"""
        nonlocal _qt_fatal_seen
        level_map = {
            QtMsgType.QtDebugMsg: "DEBUG",
            QtMsgType.QtInfoMsg: "INFO",
            QtMsgType.QtWarningMsg: "WARNING",
            QtMsgType.QtCriticalMsg: "CRITICAL",
            QtMsgType.QtFatalMsg: "FATAL",
        }
        level = level_map.get(msg_type, "UNKNOWN")
        line = f"[Qt {level}] {msg or ''}  (file={ctx.file}, line={ctx.line}, func={ctx.function})\n"
        if msg_type in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg, QtMsgType.QtWarningMsg):
            print(line, file=sys.stderr, flush=True)

    qInstallMessageHandler(_qt_message_handler)

    cfg = ConfigManager()
    prj = ProjectManager()

    # 模式下预创建下载目录（解析后的 data 目录；失败只 WARNING，不阻断启动）
    if is_frozen():
        _ensure_downloads_dir()

    window = MainWindow(cfg, prj)
    window._apply_theme()
    window._apply_icon()
    window._ui_translatable = True
    window.show()

    # 首实例：监听第二实例的激活消息（无 Qt 环境/未注入时 guard 为 None）
    if guard is not None:
        activate = getattr(guard, "start_activation_server", None)
        restore = getattr(window, "_restore_from_tray", None) or window.show
        if activate is not None:
            activate(restore)

    # 界面框架销毁前关闭，释放对的引用
    def _close_log_handlers() -> None:
        """应用退出前关闭所有 LogHandler，并关闭 logging，释放 Qt/QTextEdit 引用。

        P3-04：仅 close LogHandler 仍会留在 logging._handlerList；Qt 先析构后
        atexit 中的 logging.shutdown 再访问已析构 QObject 会报 LogHandler RuntimeError。
        在 aboutToQuit（Qt 仍存活）时执行 logging.shutdown() 清空处理器注册。
        """
        from ...workers._common import LogHandler

        for h in list(logging.getLogger().handlers):
            if isinstance(h, LogHandler):
                h.close()
        logging.shutdown()
        # logging.shutdown() 不清理 _handlerList；Qt 对象析构后 atexit 二次 shutdown
        # 仍会 getattr(LogHandler) 触发 RuntimeError。此处移除已关闭的 Qt handler 注册。
        for wr in list(getattr(logging, "_handlerList", ())):
            try:
                handler = wr()
            except Exception:  # noqa: BLE001 - 弱引用失效/模块 teardown 时跳过
                handler = None
            if isinstance(handler, LogHandler):
                remove_ref = getattr(logging, "_removeHandlerRef", None)
                if callable(remove_ref):
                    remove_ref(wr)

    app.aboutToQuit.connect(_close_log_handlers)

    QTimer.singleShot(50, window._init_manager)
    QTimer.singleShot(100, window.show_welcome_if_needed)
    sys.exit(app.exec())
