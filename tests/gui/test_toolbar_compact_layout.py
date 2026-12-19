"""OBS-01 CI 可跑回归：用真实 MainWindow.toolbar 的 sizeHint/按钮几何，不依赖 runner 屏幕 show clamp。"""

from __future__ import annotations

import pytest

pytest.importorskip("PyQt6", reason="后端测试作业不含 GUI 依赖（PyQt6）")

from PyQt6.QtWidgets import QStyleFactory

from pilotstd.i18n import language
from pilotstd.ui.widgets.base_button import BaseButton


def test_english_and_cjk_fit_fixed_1252_and_live_relayout(window, qapp):
    """三语 toolbar.sizeHint≤1252、10按钮几何均在 toolbar rect 内；实时切换后立即重排。"""
    window._ui_translatable = True
    toolbar = window.toolbar
    original_style = qapp.style().objectName()
    native_styles = [name for name in ("windows11", "windowsvista", "Windows") if name in QStyleFactory.keys()]
    if native_styles:
        qapp.setStyle(native_styles[0])
    buttons = [toolbar.widgetForAction(action) for action in toolbar.actions()]
    buttons = [button for button in buttons if isinstance(button, BaseButton)]
    assert len(buttons) == 10
    try:
        toolbar.resize(1252, 48)
        for locale, aggregate in [
            ("en", "Aggregate Search"),
            ("zh_CN", "聚合搜索"),
            ("zh_TW", "聚合搜尋"),
            ("en", "Aggregate Search"),
        ]:
            with language(locale):
                window._retranslate_ui()
                qapp.processEvents()
                layout = toolbar.layout()
                assert layout is not None
                layout.invalidate()
                layout.activate()
                assert toolbar.sizeHint().width() <= 1252, f"{locale} toolbar sizeHint 超宽"
                for button in buttons:
                    rect = button.geometry()
                    assert rect.x() >= 0 and rect.x() + rect.width() <= toolbar.width()
                assert window.btn_aggregate.text() == aggregate
    finally:
        qapp.setStyle(original_style)
