# 模块：项目//页面//_脚本
# 包裹的对话框

from typing import Any

from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
)

from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog

from ....i18n import _
from ._core import SettingsPage


class SettingsDialog(BaseDialog):
    """设置对话框，包裹 SettingsPage + 确定/取消按钮。"""

    def __init__(self, config_manager: Any, parent: Any = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("settings_title"))
        self.resize(600, 420)

        layout = QVBoxLayout(self)
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.page = SettingsPage(config_manager)
        self._scroll.setWidget(self.page)
        layout.addWidget(self._scroll, 1)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        btn_ok = BaseButton(_("btn_ok"), kind="primary")
        btn_ok.clicked.connect(self._on_accept)
        btn_layout.addWidget(btn_ok)
        btn_cancel = BaseButton(_("btn_cancel"), kind="ghost")
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(btn_cancel)
        layout.addLayout(btn_layout)

    # SET-01：英文内容撑高时仍把整窗限制在屏内；滚动区只影响内容，不影响确定的关闭路径。
    def showEvent(self, event) -> None:
        """显示时约束到当前屏幕可用区域；滚动区负责容纳内容，按钮固定可见。"""
        super().showEvent(event)
        self._fit_to_screen()

    def _fit_to_screen(self) -> None:
        """把对话框尺寸/位置 clamp 到 QScreen.availableGeometry（SET-01）。"""
        screen = self.screen()
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        max_width = max(480, available.width() - 48)
        max_height = max(400, available.height() - 96)
        target_width = min(max(600, self.width()), max_width)
        target_height = min(max(420, self.height()), max_height)
        if (target_width, target_height) != (self.width(), self.height()):
            self.resize(target_width, target_height)
        frame = self.frameGeometry()
        x = max(available.left(), min(frame.x(), available.right() - frame.width() + 1))
        y = max(available.top(), min(frame.y(), available.bottom() - frame.height() + 1))
        if (x, y) != (frame.x(), frame.y()):
            self.move(x, y)

    def closeEvent(self, event) -> None:
        """模型下载线程运行中时不允许关闭对话框（QThread 运行中被销毁会崩溃）。"""
        if self.page.has_running_workers():
            QMessageBox.information(self, _("settings_title"), _("settings_download_in_progress"))
            event.ignore()
            return
        self.page.stop_workers()
        super().closeEvent(event)

    def _on_accept(self) -> None:
        self.page.save_to_config()
        QMessageBox.information(self, _("settings_title"), _("settings_saved"))
        self.accept()
