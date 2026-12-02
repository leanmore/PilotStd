"""Application entry point — extracted from main_window/__init__.py for G-010 compliance."""

from __future__ import annotations

import logging
import os
import sys

from PyQt6.QtCore import QMessageLogContext, QTimer, QtMsgType, qInstallMessageHandler
from PyQt6.QtWidgets import QApplication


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

    # 模式下预创建下载目录
    if is_frozen():
        dl_dir = os.path.join(os.path.dirname(sys.executable), "downloads")
        os.makedirs(dl_dir, exist_ok=True)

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
        """应用退出前关闭所有 LogHandler，释放 QTextEdit 引用。"""
        from ...workers._common import LogHandler

        for h in logging.getLogger().handlers:
            if isinstance(h, LogHandler):
                h.close()

    app.aboutToQuit.connect(_close_log_handlers)

    QTimer.singleShot(50, window._init_manager)
    QTimer.singleShot(100, window.show_welcome_if_needed)
    sys.exit(app.exec())
