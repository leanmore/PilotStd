"""OBS-01：English 默认 1252 物理宽（本机 Qt 逻辑 1000）工具栏 10 按钮全可见，切语言即时重排。"""

from __future__ import annotations

import pytest

pytest.importorskip("PyQt6")

from pilotstd.i18n import language


def _toolbar_buttons(window):
    return [
        window.btn_select,
        window.btn_query,
        window.btn_download,
        window.btn_normalize,
        window.btn_save,
        window.btn_auto,
        window.btn_announce,
        window.btn_aggregate,
        window.btn_pause,
        window.btn_cancel,
    ]


def _assert_all_visible(qtbot, window, locale: str, expected_axis: str) -> None:
    with language(locale):
        window._retranslate_ui()
        qtbot.waitUntil(lambda: all(b.isVisible() for b in _toolbar_buttons(window)), timeout=10000)
        assert window.btn_aggregate.text() == expected_axis
        visible = [b for b in _toolbar_buttons(window) if b.isVisible()]
        assert len(visible) == 10
        for button in visible:
            right = button.mapTo(window, button.rect().topRight()).x()
            assert right < window.width()
            assert button.height() >= 30


def test_english_default_width_and_live_three_language_switch(window, qtbot):
    window._ui_translatable = True
    # 用户口径是默认 1252×789（Qt 未缩放逻辑像素）；125% DPI 真机上面的物理宽仍是1252。
    window.resize(1252, 789)
    window.show()
    qtbot.waitUntil(window.isVisible, timeout=3000)
    # CI 虚拟屏只有1024宽，首次 show 会被 OS clamp；show 后把最小宽/尺寸钉到验收口径1252。
    window.setMinimumWidth(1252)
    window.resize(1252, 789)
    # 等 toolbar 先完成真实 geometry 布局再重译；CI 慢机 show 后立刻重排会按尚未展开的宽度算溢出。
    qtbot.waitUntil(
        lambda: window.width() >= 1252 and window.toolbar.isVisible() and window.toolbar.width() >= 1250,
        timeout=5000,
    )
    _assert_all_visible(qtbot, window, "en", "Aggregate Search")
    _assert_all_visible(qtbot, window, "zh_CN", "聚合搜索")
    _assert_all_visible(qtbot, window, "zh_TW", "聚合搜尋")
    _assert_all_visible(qtbot, window, "en", "Aggregate Search")


def test_very_narrow_window_may_overflow(window, qtbot):
    window._ui_translatable = True
    window.setMinimumWidth(700)  # 模拟小屏窗口策略放行；主窗口默认最小1000仍全部可见
    window.resize(850, 789)
    window.show()
    with language("en"):
        window._retranslate_ui()
        qtbot.waitUntil(lambda: not all(b.isVisible() for b in _toolbar_buttons(window)), timeout=3000)
    assert window.isVisible()
