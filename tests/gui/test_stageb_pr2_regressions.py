"""Stage B PR2 regressions: SET-01 + LANG-01/02/03 + main-window restore clamp."""

from __future__ import annotations

from types import SimpleNamespace

from PyQt6.QtCore import QRect
from PyQt6.QtWidgets import QScrollArea

from pilotstd.core import ConfigManager, ProjectManager
from pilotstd.i18n import _, language, set_language
from pilotstd.ui.core.handlers.persistence_flow_engine import PersistenceFlowEngine
from pilotstd.ui.main_window import MainWindow
from pilotstd.ui.pages.settings._dialog import SettingsDialog
from pilotstd.ui.table_constants import WORK_COLUMNS


def test_set01_settings_dialog_fits_small_available_screen(window, qtbot, monkeypatch):
    window._config.set("appearance.language", "en")
    dlg = SettingsDialog(window._config, window)
    fake_screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 1024, 768))
    monkeypatch.setattr(dlg, "screen", lambda: fake_screen)
    with language("en"):
        dlg.show()
        qtbot.wait(50)
    try:
        assert dlg.findChild(QScrollArea) is not None
        geo = dlg.frameGeometry()
        avail = fake_screen.availableGeometry()
        assert geo.top() >= avail.top()
        assert geo.left() >= avail.left()
        assert geo.right() <= avail.right()
        assert geo.bottom() <= avail.bottom()
    finally:
        dlg.close()
        qtbot.wait(10)


def test_persistence_clamp_window_geometry_clamps_fully_offscreen():
    result = PersistenceFlowEngine.clamp_window_geometry(
        {"x": 3000, "y": -500, "width": 1200, "height": 900},
        {"x": 0, "y": 0, "width": 1024, "height": 700},
    )
    assert result["width"] <= 1024 and result["height"] <= 700
    assert 0 <= result["x"] <= 1024 - result["width"]
    assert 0 <= result["y"] <= 700 - result["height"]


def test_main_window_restore_geometry_clamps_offscreen(window, qtbot, monkeypatch):
    monkeypatch.delattr(window, "_core", raising=False)
    fake_screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 1024, 700))
    monkeypatch.setattr(window, "screen", lambda: fake_screen)
    window._config.set(
        "appearance.window_geometry",
        {"x": 3000, "y": -500, "width": 2200, "height": 1600},
    )
    window._restore_window_geometry()
    qtbot.wait(150)
    frame = window.frameGeometry()
    assert frame.x() >= 0 and frame.y() >= 0
    assert frame.right() <= 1023 and frame.bottom() <= 699


def test_main_window_restore_geometry_frame_with_core_clamps_offscreen(window, qtbot, monkeypatch):
    assert window._core is not None
    fake_screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 1536, 816))
    monkeypatch.setattr(window, "screen", lambda: fake_screen)
    window._config.set(
        "appearance.window_geometry",
        {"x": 3000, "y": -500, "width": 1300, "height": 900},
    )
    window._restore_window_geometry()
    qtbot.wait(150)
    frame = window.frameGeometry()
    assert frame.x() >= 0 and frame.y() >= 0
    assert frame.right() <= 1535 and frame.bottom() <= 815


def test_main_window_restore_geometry_lowers_minimum_for_tiny_screen(window, qtbot, monkeypatch):
    fake_screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 800, 500))
    monkeypatch.setattr(window, "screen", lambda: fake_screen)
    window._config.set(
        "appearance.window_geometry",
        {"x": 3000, "y": -500, "width": 1300, "height": 900},
    )
    window._restore_window_geometry()
    qtbot.wait(150)
    frame = window.frameGeometry()
    assert frame.x() >= 0 and frame.y() >= 0
    assert frame.right() <= 799 and frame.bottom() <= 499
    assert window.minimumWidth() < 1000 or window.minimumHeight() < 550


def test_b1d_injected_saved_geometry_restart_clamps_outer_frame(qapp, qtbot, tmp_path):
    cfg = ConfigManager(filepath=str(tmp_path / "config.json"))
    cfg.set("appearance.skip_welcome", True)
    cfg.set("storage.root_dir", str(tmp_path / "library"))
    cfg.set(
        "appearance.window_geometry",
        {"x": 3000, "y": -500, "width": 1300, "height": 900},
    )
    win = MainWindow(cfg, ProjectManager())
    try:
        win.show()
        qtbot.waitExposed(win)
        qtbot.wait(150)
        frame = win.frameGeometry()
        avail = win.screen().availableGeometry()
        assert frame.left() >= avail.left(), (frame, avail)
        assert frame.top() >= avail.top(), (frame, avail)
        assert frame.right() <= avail.right(), (frame, avail)
        assert frame.bottom() <= avail.bottom(), (frame, avail)
    finally:
        win.close()
        qtbot.wait(30)


def test_lang01_live_switch_updates_aggregate_button_and_network_label(window):
    window._ui_translatable = True
    for locale, aggregate in (
        ("en", "Aggregate Search"),
        ("zh_TW", "聚合搜尋"),
        ("zh_CN", "聚合搜索"),
    ):
        with language(locale):
            window._retranslate_ui()
            # 长跑测试期间真实网络探测可能已切到 degraded；状态栏文案要跟当前快照状态走。
            state_value = window._network_state.snapshot().state.value
            expected_state = _(f"network.state.{state_value}")
        assert window.btn_aggregate.text() == aggregate
        assert window._network_status_label.text() == expected_state


def test_lang01_new_window_title_uses_configured_language(qapp, tmp_path):
    cfg = ConfigManager(filepath=str(tmp_path / "config.json"))
    cfg.set("appearance.skip_welcome", True)
    cfg.set("appearance.language", "en")
    try:
        with language("zh_CN"):
            win = MainWindow(cfg, ProjectManager())
            try:
                assert win.windowTitle() == "PilotStd — Standards File Manager"
            finally:
                win.close()
    finally:
        set_language("zh_CN")


def test_lang02_header_widths_fit_english_labels(window):
    window._ui_translatable = True
    with language("en"):
        window._retranslate_ui()
    header = window.work_table.horizontalHeader()
    metrics = header.fontMetrics()
    for col in range(len(WORK_COLUMNS)):
        if window.work_table.isColumnHidden(col):
            continue
        text = window.work_table.horizontalHeaderItem(col).text()
        assert window.work_table.columnWidth(col) >= metrics.horizontalAdvance(text) + 4, (
            col,
            text,
            window.work_table.columnWidth(col),
            metrics.horizontalAdvance(text),
        )
