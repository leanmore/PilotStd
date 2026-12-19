"""OBS-01 CI 可跑回归：隔离容器固定1252，不依赖 runner 屏幕/窗口 show clamp。"""

from __future__ import annotations

import pytest

PyQt6 = pytest.importorskip("PyQt6", reason="后端测试作业不含 GUI 依赖（PyQt6）")

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QToolBar, QWidget

from pilotstd.i18n import _, language
from pilotstd.ui.main_window.parts._theme_ops import _relayout_toolbar
from pilotstd.ui.widgets.base_button import BaseButton

_KEYS = [
    "toolbar_import",
    "toolbar_query",
    "toolbar_download",
    "toolbar_normalize",
    "toolbar_save",
    "toolbar_auto",
    "toolbar_announce",
    "toolbar_aggregate",
    "toolbar_pause",
    "toolbar_cancel",
]


def _build_holder():
    holder = QWidget()
    holder.resize(1252, 60)
    style = holder.style()
    toolbar = QToolBar(holder)
    toolbar.setMovable(False)
    toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    toolbar.setGeometry(0, 0, 1252, 48)
    buttons = []
    for key in _KEYS:
        btn = BaseButton(_(key), kind="primary", compact=True)
        btn.setIcon(style.standardIcon(style.StandardPixmap.SP_DirOpenIcon))
        toolbar.addWidget(btn)
        buttons.append((btn, key))
    return holder, toolbar, buttons


def test_english_and_cjk_fit_fixed_1252_and_live_relayout(qapp, qtbot):
    """English/简体/繁體在可用宽1252内：sizeHint不超宽、10按钮均在toolbar rect内，切语言重排即时生效。"""
    with language("en"):
        holder, toolbar, buttons = _build_holder()
    qtbot.addWidget(holder)
    holder.show()
    toolbar.show()
    qtbot.waitUntil(holder.isVisible, timeout=3000)
    for locale, aggregate in [
        ("en", "Aggregate Search"),
        ("zh_CN", "聚合搜索"),
        ("zh_TW", "聚合搜尋"),
        ("en", "Aggregate Search"),
    ]:
        with language(locale):
            for btn, key in buttons:
                btn.setText(_(key))
            _relayout_toolbar(toolbar)
            assert toolbar.sizeHint().width() <= 1252, f"{locale} toolbar sizeHint 超宽"
            assert all(btn.isVisible() for btn, _key in buttons), f"{locale} 存在溢出按钮"
            for btn, _key in buttons:
                top_left = btn.mapTo(toolbar, btn.rect().topLeft())
                assert top_left.x() >= 0 and top_left.x() + btn.width() <= toolbar.width()
            assert buttons[-3][0].text() == aggregate
