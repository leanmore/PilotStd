# 模块：项目/界面/控件/网络三态横幅
"""网络三态横幅（B0.6 网络底座，Win 便携版）。

- `degraded`：黄色横幅，列出不可用站点与原因，提供「重试」按钮（手动重新探测/清空失败集合）；
- `offline`：红色横幅「离线模式（只读）」；
- `online`：不显示（无横幅 = 一切正常，避免常驻噪音）。

控件本身不持有网络状态（由 `NetworkStateService` 单一来源驱动），只做展示 + 发出重试信号；
文案全部来自三语词典（G-047），不写死中文。
"""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from ...i18n import _
from ..theme_tokens import qss_color, token_color
from .base_button import BaseButton

# 横幅配色：只用语义令牌（文字色 = *Text 变体，底色 = *Bg，描边 = 语义基色），
# 随当前主题切换；不得写死色值（G-058 门禁）。语义：degraded=warn / offline=danger。
_LEVEL_TOKENS: dict[str, tuple[str, str, str]] = {
    "degraded": ("warnText", "warningBg", "warning"),
    "offline": ("dangerText", "dangerBg", "danger"),
}


def _level_style(level: str) -> str:
    """按语义令牌生成横幅 QSS（文字/底色/下边框三件套均来自令牌）。"""
    tokens = _LEVEL_TOKENS.get(level)
    if not tokens:
        return ""
    text_token, bg_token, border_token = tokens
    return (
        f"QFrame#networkBanner {{ background-color: {token_color(bg_token)}; "
        f"border-bottom: 1px solid {token_color(border_token)}; }}"
        f"QFrame#networkBanner QLabel {{ {qss_color(text_token)} }}"
    )


class NetworkBanner(QFrame):
    """网络三态横幅：展示状态文案 + 手动重试入口。"""

    # 重试按钮信号（主窗口接线到 `NetworkStateService.retry_all()`）
    retry_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("networkBanner")
        self.setVisible(False)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        self._label = QLabel("")
        self._label.setWordWrap(True)
        layout.addWidget(self._label, 1)
        self._retry_button = BaseButton(_("network.banner.retry"), kind="secondary")
        self._retry_button.clicked.connect(self.retry_requested.emit)
        layout.addWidget(self._retry_button)

    # ── 公共接口 ─────────────────────────────────────────────

    def show_state(self, level: str, message: str, retry_visible: bool = True) -> None:
        """按状态级别展示横幅：`degraded` 黄条 / `offline` 红条。"""
        self.setStyleSheet(_level_style(level))
        self._label.setText(message)
        self._retry_button.setVisible(retry_visible)
        self.setVisible(True)

    def hide_banner(self) -> None:
        """在线时隐藏横幅（不销毁控件，保留重试按钮状态）。"""
        self.setVisible(False)

    @property
    def message(self) -> str:
        """当前横幅文案（测试断言用）。"""
        return str(self._label.text())

    @property
    def retry_button(self) -> BaseButton:
        """重试按钮（测试/接线断言用）。"""
        return self._retry_button
