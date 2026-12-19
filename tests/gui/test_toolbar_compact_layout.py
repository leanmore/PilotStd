"""OBS-01 CI 可跑回归：同机同 style 对比 compact/regular sizeHint，并断言按钮几何在 toolbar viewport 内。"""

from __future__ import annotations

import pytest

pytest.importorskip("PyQt6", reason="后端测试作业不含 GUI 依赖（PyQt6）")

from pilotstd.i18n import language
from pilotstd.ui.main_window.parts._theme_ops import _relayout_toolbar
from pilotstd.ui.widgets.base_button import BaseButton


def _buttons(toolbar):
    widgets = [toolbar.widgetForAction(action) for action in toolbar.actions()]
    return [button for button in widgets if isinstance(button, BaseButton)]


def test_compact_reduces_english_sizehint_and_buttons_stay_in_toolbar(window, qapp):
    """English下 compact 比常规按钮更窄且10按钮几何均在 toolbar rect；三语实时重排不抛出。"""
    window._ui_translatable = True
    toolbar = window.toolbar
    buttons = _buttons(toolbar)
    assert len(buttons) == 10
    with language("en"):
        window._retranslate_ui()
        qapp.processEvents()
        compact_hint = toolbar.sizeHint().width()
        for button in buttons:
            button._compact = False
            button._apply_style()
        _relayout_toolbar(toolbar)
        qapp.processEvents()
        regular_hint = toolbar.sizeHint().width()
        for button in buttons:
            button._compact = True
            button._apply_style()
        _relayout_toolbar(toolbar)
        qapp.processEvents()
        assert compact_hint < regular_hint, "compact 必须真实减少 English 工具栏宽度"
        assert regular_hint - compact_hint >= 8 * len(buttons), "每个按钮至少省下可观测水平空白"
        toolbar.resize(compact_hint, max(toolbar.sizeHint().height(), 40))
        layout = toolbar.layout()
        assert layout is not None
        layout.invalidate()
        layout.activate()
        assert toolbar.sizeHint().width() <= toolbar.width()
        for button in buttons:
            rect = button.geometry()
            assert rect.x() >= 0 and rect.x() + rect.width() <= toolbar.width()
        assert window.btn_aggregate.text() == "Aggregate Search"
    for locale, aggregate in [("zh_CN", "聚合搜索"), ("zh_TW", "聚合搜尋"), ("en", "Aggregate Search")]:
        with language(locale):
            window._retranslate_ui()
            qapp.processEvents()
            assert window.btn_aggregate.text() == aggregate
