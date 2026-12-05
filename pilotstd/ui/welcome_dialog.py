# 模块：项目//_脚本
# 首次启动欢迎对话框

from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
)

from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog

from ..i18n import _

WELCOME_TEXT = _("welcome.html")


class WelcomeDialog(BaseDialog):
    """首次启动欢迎对话框：展示功能简介和快速上手指南。"""

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("welcome_title"))
        self.resize(520, 420)
        self.setModal(True)

        layout = QVBoxLayout(self)

        self.label = QLabel(WELCOME_TEXT)
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self.label)

        self.skip_cb = QCheckBox(_("welcome_skip"))
        layout.addWidget(self.skip_cb)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.btn_close = BaseButton(_("btn_start"), kind="ghost")
        self.btn_close.clicked.connect(self.accept)
        btn_layout.addWidget(self.btn_close)
        layout.addLayout(btn_layout)

    def should_skip(self) -> bool:
        return bool(self.skip_cb.isChecked())
