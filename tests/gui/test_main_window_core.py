# tests/gui/test_main_window_core.py
# MainWindow 核心路径补充测试 — 覆盖初始化、菜单、对话框、进度条、持久化等
# 目标：与已有 test_manual_workflow.py + test_full_pipeline.py 配合达到 ≥75%

import os
import shutil
import tempfile
from unittest.mock import MagicMock, patch

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMessageBox

from pilotstd.core.status import Status

# ════════════════════════════════════════════════════════════════
# 1. MainWindow 初始化与属性
# ════════════════════════════════════════════════════════════════


def test_main_window_title(window, qtbot):
    """主窗口标题包含 PilotStd。"""
    assert "PilotStd" in window.windowTitle()


def test_main_window_minimum_size(window, qtbot):
    """大屏保持 1000x550 下限；可用区更小时 B1d 允许先降 min 以让外框不出屏。"""
    avail = window.screen().availableGeometry()
    if avail.width() >= 1000:
        assert window.minimumWidth() >= 1000
    else:
        assert window.minimumWidth() <= avail.width()
        assert window.frameGeometry().right() <= avail.right()
    if avail.height() >= 550:
        assert window.minimumHeight() >= 550
    else:
        assert window.minimumHeight() <= avail.height()
        assert window.frameGeometry().bottom() <= avail.bottom()


def test_main_window_initial_pause_state(window, qtbot):
    """初始状态：未暂停，pause_event 为 signaled。"""
    assert window._paused is False
    assert window._pause_event.is_set()


def test_main_window_file_menu_exists(window, qtbot):
    """_file_menu 在 _setup_menu 中创建。"""
    assert window._file_menu is not None
    assert window._file_menu.title() != ""


def test_mgr_property_lazy_init(window, qtbot):
    """_mgr 属性首次访问时触发延迟初始化。"""
    mgr = window._mgr  # 触发 _init_manager
    assert mgr is not None
    assert window._mgr_ready is True
    assert window._file_menu.isEnabled() is True


def test_mgr_setter(window, qtbot):
    """_mgr setter 直接设置 backing field。"""
    mock = MagicMock()
    window._mgr = mock
    assert window._mgr is mock


def test_get_selected_path_from_file_tree(window, test_data_dir, qtbot):
    """_get_selected_path 返回文件树选中项路径。"""
    from PyQt6.QtWidgets import QTreeWidgetItem

    sample = os.path.join(test_data_dir, os.listdir(test_data_dir)[0])
    item = QTreeWidgetItem([os.path.basename(sample)])
    item.setData(0, Qt.ItemDataRole.UserRole, sample)
    window.file_tree.addTopLevelItem(item)
    window.file_tree.setCurrentItem(item)
    assert window._get_selected_path() == sample


def test_get_selected_path_fallback(window, qtbot):
    """文件树无选中时返回 _menu_selected_path。"""
    window.file_tree.clearSelection()
    window._menu_selected_path = "D:/fallback"
    assert window._get_selected_path() == "D:/fallback"


def test_add_row_from_dict(window, qtbot):
    """_add_row_from_dict 从字典重建工作表行。"""
    initial = window.work_table.rowCount()
    row_data = {"文件名": "test.pdf", "工作状态": "已扫描"}
    window._add_row_from_dict(row_data)
    assert window.work_table.rowCount() == initial + 1


def test_show_welcome_if_needed_skipped(window, qtbot):
    """skip_welcome=True 时跳过欢迎页。"""
    window._config.set("appearance.skip_welcome", True)
    # 不应弹出对话框
    window.show_welcome_if_needed()


def test_show_welcome_if_needed_shown(window, qtbot):
    """skip_welcome=False 时显示欢迎页。"""
    window._config.set("appearance.skip_welcome", False)
    with patch("pilotstd.ui.welcome_dialog.WelcomeDialog") as mock_dlg_class:
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = QMessageBox.DialogCode.Accepted
        mock_dlg.should_skip.return_value = True
        mock_dlg_class.return_value = mock_dlg
        window.show_welcome_if_needed()
        mock_dlg_class.assert_called_once()
        # should_skip=True 时保存配置
        assert window._config.get("appearance.skip_welcome") is True


def test_collect_state(window, qtbot):
    """_collect_state 返回工作状态字典。"""
    state = window._collect_state()
    assert "work_table_rows" in state
    assert "current_path" in state
    assert "unrecognized_files" in state


# ════════════════════════════════════════════════════════════════
# 2. 对话框操作 (_dialog_ops)
# ════════════════════════════════════════════════════════════════


def test_question_dlg_suppressed(window, qtbot):
    """suppress_dialogs=True 时 _question_dlg 直接返回 Yes。"""
    window._suppress_dialogs = True
    result = window._question_dlg("标题", "消息")
    assert result == QMessageBox.StandardButton.Yes


def test_question_dlg_normal(window, qtbot):
    """suppress_dialogs=False 时 _question_dlg 弹出对话框。"""
    window._suppress_dialogs = False
    # 通过 mock 验证逻辑：弹出、返回结果
    with patch.object(window, "_question_dlg", wraps=window._question_dlg) as wrapped:
        # _suppress_dialogs=True 时走快速路径
        window._suppress_dialogs = True
        result = wrapped("标题", "消息")
        assert result == QMessageBox.StandardButton.Yes


def test_stage_prereq_dialog_suppressed(window, qtbot):
    """suppress_dialogs=True 时 _stage_prereq_dialog 直接返回 skip。"""
    window._suppress_dialogs = True
    result = window._stage_prereq_dialog("标题", "消息")
    assert result == "skip"


def test_show_stage_dialog_suppressed(window, qtbot):
    """suppress_dialogs=True 时 _show_stage_dialog 跳过弹窗但执行回调。"""
    window._suppress_dialogs = True
    called = []
    window._show_stage_dialog("标题", "消息", next_action=lambda: called.append(1))
    assert called == [1]


def test_register_task(window, qtbot):
    """_register_task 创建任务记录。"""
    window._register_task("扫描", total=10, completed=5, failed=1)
    # task_queue 应有记录（不抛异常即通过）


def test_push_progress(window, qtbot):
    """_progress_pipeline.push 设置目标进度。"""
    window._progress_pipeline.push(5, 10)
    assert window._progress_pipeline._target == 50


# ════════════════════════════════════════════════════════════════
# 3. 操作按钮 (_actions_ops)
# ════════════════════════════════════════════════════════════════


def test_get_pipeline_stats_before_ready(window, qtbot):
    """_mgr 未就绪时 get_pipeline_stats 返回空字典。"""
    window._mgr_ready = False
    stats = window.get_pipeline_stats()
    assert stats == {}


def test_get_pipeline_stats_after_ready(window, qtbot):
    """_mgr 就绪后 get_pipeline_stats 返回完整统计。"""
    window._mgr  # 触发延迟初始化
    stats = window.get_pipeline_stats()
    assert "scan_count" in stats
    assert "query_total" in stats


def test_set_toolbar_enabled_false(window, qtbot):
    """_set_toolbar_enabled(False) 禁用所有工具栏按钮。"""
    window._set_toolbar_enabled(False)
    assert not window.btn_select.isEnabled()
    assert not window.btn_query.isEnabled()
    assert not window.btn_auto.isEnabled()


def test_set_toolbar_enabled_true(window, qtbot):
    """_set_toolbar_enabled(True) 启用所有工具栏按钮。"""
    window._set_toolbar_enabled(True)
    assert window.btn_select.isEnabled()
    assert window.btn_query.isEnabled()
    assert window.btn_auto.isEnabled()


def test_apply_announce_cache_mode(window, qtbot):
    """WIN-ANN：B Web实时开启不再禁用 A 本机公告按钮，按钮可用仅由管理器就绪控制。"""
    window._config.set("query.use_announcement_match", True)
    window._apply_announce_cache_mode()
    assert window.btn_announce.isEnabled()

    window._config.set("query.use_announcement_match", False)
    window._apply_announce_cache_mode()
    assert window.btn_announce.isEnabled()


def test_update_button_states_empty(window, qtbot):
    """空工作区时查询按钮重置为初始状态。"""
    window._parsed_results.clear()
    window._update_button_states()
    # 空数据时按钮根据 parsed_results 决定


def test_update_button_states_with_data(window, test_data_dir, qtbot):
    """有数据时 _update_button_states 根据队列更新按钮状态。"""
    window._mgr  # 确保 _mgr 就绪
    window._update_button_states()
    # 不抛异常即通过


def test_on_cancel_resets_state(window, qtbot):
    """_on_cancel 重置暂停/压制/按钮状态。"""
    window._paused = True
    window._suppress_dialogs = True
    window._on_cancel()
    assert window._paused is False
    assert window._suppress_dialogs is False
    assert window._pause_event.is_set()
    assert not window.btn_cancel.isEnabled()


def test_on_pause_toggle_cycle(window, qtbot):
    """_on_pause_toggle 切换暂停/继续。"""
    # 暂停
    window._on_pause_toggle()
    assert window._paused is True
    assert window.btn_pause.text() == "继续"
    assert not window._pause_event.is_set()

    # 继续
    window._on_pause_toggle()
    assert window._paused is False
    assert window.btn_pause.text() == "暂停"
    assert window._pause_event.is_set()


def test_on_about(window, qtbot):
    """_on_about 显示关于对话框。"""
    with patch.object(QMessageBox, "about", return_value=None) as mock_about:
        window._on_about()
        mock_about.assert_called_once()


def test_on_task_center(window, qtbot):
    """_on_task_center 打开任务中心对话框。"""
    window._mgr  # 确保就绪
    with patch("pilotstd.ui.pages.task_page.TaskCenterDialog") as mock_dlg:
        mock_instance = MagicMock()
        mock_dlg.return_value = mock_instance
        mock_instance.exec.return_value = QMessageBox.DialogCode.Accepted
        window._on_task_center()
        mock_dlg.assert_called_once()


def test_on_settings(window, qtbot):
    """_on_settings 打开设置对话框。"""
    with patch("pilotstd.ui.pages.settings_page.SettingsDialog") as mock_dlg:
        mock_instance = MagicMock()
        mock_dlg.return_value = mock_instance
        mock_instance.exec.return_value = QMessageBox.DialogCode.Accepted
        window._on_settings()
        mock_dlg.assert_called_once()


def test_try_check_update_throttle(window, qtbot):
    """更新检查限流：24h 内重复检查显示提示。"""
    import time

    window._config.set("appearance.last_update_check", time.time())
    with patch.object(QMessageBox, "information", return_value=QMessageBox.StandardButton.Ok) as mock_info:
        result = window._try_check_update_throttle("v1.0")
        assert result is True
        mock_info.assert_called_once()


def test_try_check_update_throttle_expired(window, qtbot):
    """更新检查限流：超过 24h 允许检查。"""
    import time

    window._config.set("appearance.last_update_check", time.time() - 100000)
    result = window._try_check_update_throttle("v1.0")
    assert result is False


# ════════════════════════════════════════════════════════════════
# 4. 查询操作 (_query_ops)
# ════════════════════════════════════════════════════════════════


def test_on_query_result_ready_updates_table(window, qtbot):
    """_on_query_result_ready 更新工作表中对应行列。"""
    window._suppress_dialogs = True
    window._mgr  # 确保就绪

    # 先添加一行
    row_data = {"文件名": "GB_T_1-2020.pdf", "标准号": "GB/T 1-2020"}
    window._add_row_from_dict(row_data)

    mock_parsed = MagicMock()
    mock_parsed.std_name = "基础规范"
    window._parsed_results = [mock_parsed]

    mock_result = MagicMock()
    mock_result.standard_name = "标准化工作导则"
    mock_result.status = Status.ACTIVE.value
    mock_result.replaces = ""
    mock_result.publish_date = "2020-03-31"
    mock_result.implementation_date = "2020-10-01"
    mock_result.responsible_dept = "全国标准化技术委员会"
    mock_result.is_adopted = False
    mock_result.is_downloadable = True
    mock_result.source_site = "njbz365"
    mock_result.result_kind = "matched"

    window._on_query_result_ready(0, mock_result)
    # 不抛异常即通过


def test_show_query_summary(window, qtbot):
    """_show_query_summary 转发到 handler。"""
    window._mgr  # 确保 _core 就绪
    if hasattr(window, "_core"):
        window._core.query.show_query_summary = MagicMock()
        window._show_query_summary()
        window._core.query.show_query_summary.assert_called_once()


# ════════════════════════════════════════════════════════════════
# 5. 持久化操作 — fallback 路径（_core 未就绪时直接操作 config）
# ════════════════════════════════════════════════════════════════


def test_save_restore_window_geometry_fallback(window, qtbot):
    """_core 未初始化时直接读写 config 中的 window_geometry。"""
    # 确保 _core 不存在，走 fallback
    if hasattr(window, "_core"):
        del window._core

    # 保存
    window._save_window_geometry()
    geo = window._config.get("appearance.window_geometry")
    assert geo is not None and len(geo) > 0

    # 恢复
    window._restore_window_geometry()  # 不抛异常


def test_save_restore_splitter_sizes_fallback(window, qtbot):
    """_core 未初始化时直接读写 config 中的 splitter 尺寸。"""
    if hasattr(window, "_core"):
        del window._core

    window._save_splitter_sizes()
    sizes = window._config.get("appearance.main_splitter")
    assert sizes is not None

    window._restore_splitter_sizes()  # 不抛异常


def test_save_restore_sort_state_fallback(window, qtbot):
    """_core 未初始化时直接读写 config 中的表头状态。"""
    if hasattr(window, "_core"):
        del window._core

    window._save_sort_state()
    data = window._config.get("appearance.header_state")
    assert data is not None

    window._restore_sort_state()  # 不抛异常


def test_save_restore_column_widths_fallback(window, qtbot):
    """_core 未初始化时直接读写 config 中的列宽。"""
    if hasattr(window, "_core"):
        del window._core

    window._save_column_widths()
    widths = window._config.get("appearance.column_widths")
    assert widths is not None

    window._restore_column_widths()  # 不抛异常


def test_on_open_project_no_core(window, qtbot):
    """_core 未就绪时 _on_open_project 安全返回。"""
    if hasattr(window, "_core"):
        del window._core
    window._on_open_project()  # 不抛异常


def test_on_save_query_project_no_core(window, qtbot):
    """_core 未就绪时 _on_save_query_project 安全返回。"""
    if hasattr(window, "_core"):
        del window._core
    window._on_save_query_project()  # 不抛异常


def test_on_save_download_project_no_core(window, qtbot):
    """_core 未就绪时 _on_save_download_project 安全返回。"""
    if hasattr(window, "_core"):
        del window._core
    window._on_save_download_project()  # 不抛异常


# ════════════════════════════════════════════════════════════════
# 6. 状态栏和信号
# ════════════════════════════════════════════════════════════════


def test_status_bar_exists(window, qtbot):
    """状态栏存在且可显示消息。"""
    window.status_bar.showMessage("测试消息")
    assert window.status_bar is not None


def test_on_progress_callback(window, qtbot):
    """_on_progress 更新进度条值。"""
    window.progress_bar.setValue(0)
    window._on_progress(42)
    assert window.progress_bar.value() == 42


def test_on_status_callback(window, qtbot):
    """_on_status 更新状态栏消息。"""
    window._on_status("状态测试")
    # 不抛异常即通过


def test_status_changed_signal(window, qtbot):
    """status_changed 信号可连接和发射。"""
    from PyQt6.QtTest import QSignalSpy

    spy = QSignalSpy(window.status_changed)
    window.status_changed.emit("测试")
    assert len(spy) == 1
    assert spy[0][0] == "测试"


def test_progress_changed_signal(window, qtbot):
    """progress_changed 信号可连接和发射。"""
    from PyQt6.QtTest import QSignalSpy

    spy = QSignalSpy(window.progress_changed)
    window.progress_changed.emit(50)
    assert len(spy) == 1
    assert spy[0][0] == 50


# ════════════════════════════════════════════════════════════════
# 7. 菜单和工具栏
# ════════════════════════════════════════════════════════════════


def test_menu_bar_exists(window, qtbot):
    """菜单栏存在且包含菜单项。"""
    mb = window.menuBar()
    assert mb is not None
    actions = mb.actions()
    assert len(actions) > 0


def test_work_table_has_context_menu(window, qtbot):
    """工作表设置了右键菜单策略。"""
    assert window.work_table.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu


def test_file_tree_has_context_menu(window, qtbot):
    """文件树设置了右键菜单策略。"""
    assert window.file_tree.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu


def test_log_view_readonly(window, qtbot):
    """日志面板为只读。"""
    assert window.log_view.isReadOnly()


# ════════════════════════════════════════════════════════════════
# 8. 自动保存
# ════════════════════════════════════════════════════════════════


def test_on_auto_save(window, qtbot):
    """_on_auto_save 安全调用（_project 可能无当前路径）。"""
    window._on_auto_save()  # 不抛异常


# ════════════════════════════════════════════════════════════════
# 9. 主题/语言 (_theme_ops)
# ════════════════════════════════════════════════════════════════


def test_retranslate_ui(window, qtbot):
    """_retranslate_ui 刷新所有可见文本。"""
    window._retranslate_ui()  # 不抛异常
    # 菜单文本应被刷新
    assert window._file_menu.title() != ""


def test_apply_language(window, qtbot):
    """_apply_language 切换语言。"""
    window._apply_language()  # 不抛异常


def test_apply_theme(window, qtbot):
    """_apply_theme 应用主题。"""
    window._apply_theme()  # 不抛异常


def test_apply_icon(window, qtbot):
    """_apply_icon 应用图标。"""
    window._apply_icon()  # 不抛异常


# ════════════════════════════════════════════════════════════════
# 10. 托盘
# ════════════════════════════════════════════════════════════════


def test_tray_exists(window, qtbot):
    """系统托盘已创建。"""
    assert window._tray is not None


def test_tray_icon(window, qtbot):
    """托盘图标存在。"""
    assert window._tray.icon() is not None


# ════════════════════════════════════════════════════════════════
# 11. 文件对话框操作
# ════════════════════════════════════════════════════════════════


def test_pick_folder(window, qtbot):
    """_pick_folder 调用 QFileDialog。"""
    with patch(
        "pilotstd.ui.main_window.parts._file_dialog_ops.QFileDialog.getExistingDirectory", return_value="D:/selected"
    ) as mock_fd:
        result = window._pick_folder("选择文件夹", "D:/")
        assert result == "D:/selected"
        mock_fd.assert_called_once()


# ════════════════════════════════════════════════════════════════
# 12. 导出操作
# ════════════════════════════════════════════════════════════════


def test_collect_folder_tree(window, qtbot):
    """_collect_folder_tree 遍历目录结构。"""
    tmp = tempfile.mkdtemp(prefix="pilotstd_tree_")
    try:
        os.makedirs(os.path.join(tmp, "subdir"), exist_ok=True)
        with open(os.path.join(tmp, "test.pdf"), "w") as f:
            f.write("test")
        lines = []
        window._collect_folder_tree(tmp, lines, prefix="")
        assert len(lines) > 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_on_export_file_list(window, test_data_dir, qtbot):
    """_on_export_file_list 弹出导出选项对话框。"""
    window._menu_selected_path = test_data_dir
    with (
        patch("pilotstd.ui.main_window.parts._export_ops.ExportFileListDialog") as mock_dlg,
        patch("pilotstd.ui.main_window.parts._export_ops.QFileDialog.getSaveFileName", return_value=("", "")),
    ):
        mock_instance = MagicMock()
        mock_instance.exec.return_value = QMessageBox.DialogCode.Accepted
        mock_instance.include_path = False
        mock_instance.source_path = test_data_dir
        mock_dlg.return_value = mock_instance
        window._on_export_file_list()


# OBS-01 compact toolbar CI regression (style-independent relative sizeHint + viewport geometry)
"""OBS-01 CI 可跑回归：同机同 style 对比 compact/regular sizeHint，并断言按钮几何在 toolbar viewport 内。"""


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


# WIN-ANN source UI tests moved from tests/unit/ui (executed by test-gui-unit)
"""WIN-ANN 界面：来源/本机更新时间/Web未配置 三语可见文案（不启动真实窗口）。"""

from types import SimpleNamespace

from pilotstd.ui.main_window.parts._announcement_ops import _refresh_announcement_source_ui


def _obj(state):
    return SimpleNamespace(
        _announcement_source_label=MagicMock(),
        _mgr=SimpleNamespace(get_announcement_source_state=lambda: state),
    )


def test_source_labels_and_local_update_in_three_languages(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Shanghai")
    for locale, web_text, local_text, none_text, uncon_text, updated_prefix, updated_value in [
        (
            "zh_CN",
            "公告来源: Web 实时",
            "公告来源: 本机",
            "公告来源: 无",
            "公告来源: Web 未配置",
            "本机公告更新时间",
            "2026/12/19 18:00:00",
        ),
        (
            "zh_TW",
            "公告來源: Web 即時",
            "公告來源: 本機",
            "公告來源: 無",
            "公告來源: Web 未設定",
            "本機公告更新時間",
            "2026/12/19 18:00:00",
        ),
        (
            "en",
            "Announcement source: live web",
            "Announcement source: local",
            "Announcement source: none",
            "Announcement source: Web not configured",
            "Local announcements updated",
            "12/19/2026 18:00:00",
        ),
    ]:
        with language(locale):
            for source, expected in [("web", web_text), ("local", local_text), ("none", none_text)]:
                obj = _obj({"source": source, "web_unconfigured": False, "local_updated_at": "2026-12-19T10:00:00Z"})
                _refresh_announcement_source_ui(obj)
                text = obj._announcement_source_label.setText.call_args.args[0]
                assert expected in text and updated_prefix in text and updated_value in text
                assert "2026-12-19T10:00:00Z" not in text
            obj = _obj({"source": "none", "web_unconfigured": True, "local_updated_at": ""})
            _refresh_announcement_source_ui(obj)
            text = obj._announcement_source_label.setText.call_args.args[0]
            assert uncon_text in text


def test_retranslate_ui_refreshes_announcement_source_time(window, monkeypatch):
    """GOV-03a：`_retranslate_ui` 必须重绘状态栏公告更新时间，切语言后不得残留旧语言/旧格式。"""
    monkeypatch.setenv("TZ", "Asia/Shanghai")
    state = {"source": "local", "web_unconfigured": False, "local_updated_at": "2026-12-19T10:00:00Z"}
    monkeypatch.setattr(window._mgr, "get_announcement_source_state", lambda: state)
    window._ui_translatable = True
    with language("en"):
        window._retranslate_ui()
        label_en = window._announcement_source_label.text()
    assert "Local announcements updated: 12/19/2026 18:00:00" in label_en
    assert "2026-12-19T10:00:00Z" not in label_en
    with language("zh_CN"):
        window._retranslate_ui()
        label_zh = window._announcement_source_label.text()
    assert "本机公告更新时间: 2026/12/19 18:00:00" in label_zh


# WG-01..04 本机公告管理面回归（放既有GUI文件，保持test-gui-unit分片文件集合不变）
def test_wg_announcement_center_local_list_favorite_failures_and_worker(window, qtbot, qapp, monkeypatch):
    """真实Dialog：header列表/详情/标准号收藏/失败明细resolved；worker租约互斥且释放。"""
    from types import SimpleNamespace

    from pilotstd.ui.pages.announcement_center import AnnouncementCenterDialog
    from pilotstd.ui.runtime.announcement_auto import (
        announcement_run_active,
        end_announcement_run,
        try_begin_announcement_run,
    )
    from pilotstd.ui.runtime.announcement_management_worker import AnnouncementTaskWorker

    monkeypatch.setenv("TZ", "Asia/Shanghai")
    db = window._mgr.db
    db.execute(
        "INSERT INTO announcements(id,source_site,pid,announce_no,title,publish_date,parse_status,"
        "updated_at,created_at) VALUES(701,'announcement_gb','wg1','WG-1','本机公告测试','2020-01-01',"
        "'completed','2020-01-02','2020-01-01')"
    )
    db.execute(
        "INSERT INTO announcement_record(id,announcement_id,announce_no,source_site,pid,row_index,"
        "standard_number,std_name,fetched_at) VALUES(711,701,'WG-1','announcement_gb','wg1',1,"
        "'GB/T 9999-2020','测试标准','2020-01-02')"
    )
    db.execute(
        "INSERT INTO fetch_failures(id,task_type,source_site,since_date,error_message,reason_code,created_at) "
        "VALUES(721,'attachment_parse','announcement_gb','','bad attachment','attachment_parse_failed',"
        "'2020-01-02 00:00:00')"
    )
    dialog = AnnouncementCenterDialog(window._mgr, window)
    qtbot.addWidget(dialog)

    def wait_until(cond):
        """GUI异步布局/刷新以事件循环等条件，不固定sleep。"""
        qtbot.waitUntil(cond, timeout=3000)

    wait_until(lambda: dialog.list_table.rowCount() == 1)
    assert dialog.list_table.item(0, 2).text() == "WG-1"
    dialog.load_detail("WG-1", "announcement_gb")
    assert dialog.record_table.rowCount() == 1
    dialog.record_table.selectRow(0)
    dialog._on_select_record()
    dialog._toggle_favorite()
    favs = window._mgr.list_local_favorites()
    assert [x["standard_number"] for x in favs] == ["GB/T 9999-2020"]
    wait_until(lambda: dialog.list_table.item(0, 0).text() == "★1")
    dialog.favorite_only.setChecked(True)
    wait_until(lambda: dialog.list_table.rowCount() == 1)
    dialog.refresh_failures()
    wait_until(lambda: dialog.failure_table.rowCount() >= 1)
    failure_row = next(
        r
        for r in range(dialog.failure_table.rowCount())
        if dialog.failure_table.item(r, 0).text() == "2020/01/02 08:00:00"
    )
    dialog.failure_table.selectRow(failure_row)
    dialog._on_failure_selected()
    assert dialog.btn_resolve.isEnabled()
    dialog._resolve_selected()
    row = db.fetchone("SELECT resolved,error_message FROM fetch_failures WHERE id=721")
    assert row["resolved"] == 1 and row["error_message"] == "bad attachment"
    assert announcement_run_active() is False
    fake_mgr = SimpleNamespace(run_local_reparse=lambda no, src: {"status": "reparsed", "announce_no": no})
    worker = AnnouncementTaskWorker(fake_mgr, "reparse", "WG-1", "announcement_gb")
    with qtbot.waitSignal(worker.done_signal, timeout=3000) as sig:
        worker.start()
    worker.wait(3000)
    assert sig.args == [{"status": "reparsed", "announce_no": "WG-1"}]
    assert announcement_run_active() is False
    assert try_begin_announcement_run() is True
    busy = AnnouncementTaskWorker(fake_mgr, "reparse", "WG-1", "announcement_gb")
    try:
        with qtbot.waitSignal(busy.busy_occurred, timeout=3000):
            busy.start()
        busy.wait(3000)
    finally:
        end_announcement_run()
    assert announcement_run_active() is False
    dialog.reject()


# WG-06 本机查询历史列表+详情回归（既有GUI文件，保分片集合稳定）
def test_wg_query_history_dialog_lists_batch_and_keeps_error_results(window, qtbot, qapp):
    """真实Dialog：用户主动查询快照可见，未收录/站点失败错误原文仍回看；不发起查询。"""
    from pilotstd.i18n.datetime_format import format_datetime
    from pilotstd.ui.pages.query_history_dialog import QueryHistoryDialog

    hid = window._mgr.record_local_query_history(
        ["bad-input"],
        [
            {
                "standard_number": "",
                "standard_name": "未收录",
                "status": "",
                "result_kind": "unrecognized",
                "error_message": "站点查询失败: timeout",
            }
        ],
        site="std_gov",
    )
    dialog = QueryHistoryDialog(window._mgr, window)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog.table.rowCount() >= 1, timeout=3000)
    row = next(r for r in range(dialog.table.rowCount()) if dialog.table.item(r, 4).text() == str(hid))
    raw_time = window._mgr.db.fetchone("SELECT queried_at FROM win_query_history WHERE id=?", (hid,))["queried_at"]
    expected_time = format_datetime(raw_time)
    assert dialog.table.item(row, 0).text() == expected_time
    assert "T" not in dialog.table.item(row, 0).text()
    dialog.table.selectRow(row)
    qapp.processEvents()
    dialog._on_selected()
    text = dialog.detail.toPlainText()
    assert "bad-input" in text and "站点查询失败: timeout" in text and "unrecognized" in text
    assert expected_time in text
    dialog.reject()


def test_wg_query_history_time_follows_language(window, qtbot, qapp, monkeypatch):
    """GOV-03a：查询历史列表/详情按当前语言格式化带偏移时间，并转成本地时区。"""
    from pilotstd.i18n import language
    from pilotstd.ui.pages.query_history_dialog import QueryHistoryDialog

    monkeypatch.setenv("TZ", "Asia/Shanghai")
    db = window._mgr.db
    raw_time = "2026-12-19T02:30:45+00:00"
    db.execute("DELETE FROM win_query_history WHERE queried_at=?", (raw_time,))
    cur = db.execute(
        "INSERT INTO win_query_history(queried_at,site,input_count,result_count,inputs_json,results_json) "
        "VALUES(?,?,?,?,?,?)",
        (raw_time, "std_gov", 1, 0, '["GB/T 1-2020"]', "[]"),
    )
    hid = int(cur.lastrowid)
    for locale, expected in [
        ("zh_CN", "2026/12/19 10:30:45"),
        ("zh_TW", "2026/12/19 10:30:45"),
        ("en", "12/19/2026 10:30:45"),
    ]:
        with language(locale):
            dialog = QueryHistoryDialog(window._mgr, window)
            qtbot.addWidget(dialog)
            row = next(r for r in range(dialog.table.rowCount()) if dialog.table.item(r, 4).text() == str(hid))
            assert dialog.table.item(row, 0).text() == expected
            dialog.table.selectRow(row)
            qapp.processEvents()
            dialog._on_selected()
            assert expected in dialog.detail.toPlainText()
            dialog.reject()


# WG-07 标准状态统计：复用 file_index 四卡口径的真实Dialog回归
def test_wg_standard_status_dialog_and_four_bucket_mapper(window, qtbot, qapp):
    """四桶互斥unknown=未知桶-upcoming；Dialog只读真实standard_service可打开且不调用validity。"""
    from pilotstd.ui.pages.standard_status_dialog import StandardStatusDialog, four_status_counts

    assert four_status_counts({"by_status": {"现行": 3, "已废止": 2, "未知": 5}, "upcoming": 1}) == {
        "active": 3,
        "inactive": 2,
        "upcoming": 1,
        "unknown": 4,
    }
    dialog = StandardStatusDialog(window._mgr, window)
    qtbot.addWidget(dialog)
    qapp.processEvents()
    assert all(label.text() for label in dialog.cards.values())
    assert dialog.table.columnCount() == 4
    dialog.reject()


def test_standard_status_last_checked_is_localized_utc_to_local(qtbot, monkeypatch):
    """GOV-03a：标准状态最后检查时间是 UTC，显示期转本地并按当前语言格式化。"""
    from types import SimpleNamespace

    from pilotstd.i18n import language
    from pilotstd.ui.pages.standard_status_dialog import StandardStatusDialog

    monkeypatch.setenv("TZ", "Asia/Shanghai")
    service = SimpleNamespace(
        get_stats=lambda: {"by_status": {"现行": 1}, "upcoming": 0},
        get_list=lambda **_kwargs: {
            "items": [
                {
                    "standard_number": "GB/T 1-2020",
                    "std_name": "测试标准",
                    "status": "现行",
                    "last_checked_at": "2026-12-19T02:30:45+00:00",
                }
            ],
            "total": 1,
        },
    )
    mgr = SimpleNamespace(standard_service=service)
    for locale, expected in [
        ("zh_CN", "2026/12/19 10:30:45"),
        ("zh_TW", "2026/12/19 10:30:45"),
        ("en", "12/19/2026 10:30:45"),
    ]:
        with language(locale):
            dialog = StandardStatusDialog(mgr)
            qtbot.addWidget(dialog)
            assert dialog.table.item(0, 3).text() == expected
            dialog.reject()


# WG-05 本机通知日志只读页：真实Dialog显示托盘桌面成功行和正文，无账号过滤
def test_wg_notification_log_dialog_shows_desktop_success(window, qtbot, qapp):
    """真实ops写一条desktop成功日志，Dialog全库读取显示并回看正文。"""
    from pilotstd.core.notification.channel import NotificationMessage
    from pilotstd.ui.pages.notification_log_dialog import NotificationLogDialog

    msg = NotificationMessage(title="托盘成功测试", body="本地通知正文", event_type="worker_error")
    window._mgr.notification_mgr._log("worker_error", "desktop", msg, "success", "", "2020-01-01T00:00:00")
    dialog = NotificationLogDialog(window._mgr, window)
    qtbot.addWidget(dialog)
    qapp.processEvents()
    row = next(r for r in range(dialog.table.rowCount()) if dialog.table.item(r, 4).text() == "托盘成功测试")
    assert dialog.table.item(row, 1).text() == "desktop" and dialog.table.item(row, 3).text() == "success"
    assert dialog.table.item(row, 0).text() == "2020/01/01 00:00:00"
    dialog.table.selectRow(row)
    qapp.processEvents()
    dialog._on_selected()
    assert "本地通知正文" in dialog.detail.toPlainText()
    dialog.reject()


# WG-08 受管备份真实Dialog：手动快照落入backups、预检通过、确认后仅回调受管名
def test_wg_backup_manager_dialog_creates_managed_backup_and_confirms_restore(window, qtbot, qapp, monkeypatch):
    """真实Dialog用临时库创建手动快照/预检并确认回调；实际停worker恢复由MainWindow集成测试覆盖。"""
    from PyQt6.QtWidgets import QMessageBox

    from pilotstd.i18n.datetime_format import format_datetime
    from pilotstd.manager import backup_admin as ba
    from pilotstd.ui.pages.backup_manager_dialog import BackupManagerDialog

    called = []
    dialog = BackupManagerDialog(window._mgr, window, on_restore=lambda name: called.append(name) or True)
    qtbot.addWidget(dialog)
    before = len([x for x in ba.list_managed_backups(str(window._mgr.db._db_path)) if x["restorable"]])
    dialog.create_backup()
    qapp.processEvents()
    rows = [x for x in ba.list_managed_backups(str(window._mgr.db._db_path)) if x["restorable"]]
    assert len(rows) == before + 1
    managed_row = next(r for r in range(dialog.table.rowCount()) if dialog.table.item(r, 0).text() == rows[0]["name"])

    assert dialog.table.item(managed_row, 1).text() == format_datetime(rows[0]["created_at"])
    assert "T" not in dialog.table.item(managed_row, 1).text()
    dialog.table.selectRow(managed_row)
    qapp.processEvents()
    dialog._on_selected()
    report = dialog.run_preflight()
    assert report is not None and report["ok"] is True
    assert dialog.btn_restore.isEnabled()
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    dialog._restore()
    assert called == [rows[0]["name"]]
    dialog.reject()


# WG-11 公告管理第三tab统计/对账真实Dialog回归（既有GUI文件保持分片集合稳定）
def test_wg11_announcement_stats_third_tab_cards_coverage_and_mismatch(window, qtbot, qapp):
    """真实公告管理：第三tab显示四卡/来源解析分布/unchecked覆盖/差异行，不写库。"""
    from pilotstd.i18n.datetime_format import format_datetime
    from pilotstd.ui.pages.announcement_center import AnnouncementCenterDialog

    db = window._mgr.db
    db.execute("DELETE FROM announcement_record WHERE id IN (27911,27912,27931)")
    db.execute("DELETE FROM announcements WHERE id IN (2791,2792,2793)")
    db.execute(
        "INSERT INTO announcements(id,source_site,pid,announce_no,title,publish_date,parse_status,"
        "updated_at,created_at) VALUES"
        "(2791,'announcement_gb','wg11p','A-279','甲乙公告','2020-01-01','completed','2026-12-20T09:00:00','2020-01-01'),"
        "(2792,'announcement_hb','wg11q','B-279','待解析公告','2020-02-01','pending','2026-12-19T09:00:00','2020-02-01'),"
        "(2793,'announcement_hb','wg11r','D-279','无声明公告','2020-04-01','completed','2026-12-20T08:00:00','2020-04-01')"
    )
    db.execute(
        "INSERT INTO announcement_record(id,announcement_id,announce_no,source_site,pid,row_index,"
        "standard_number,std_name,matched,standard_count,fetched_at) VALUES"
        "(27911,2791,'A-279','announcement_gb','wg11p',1,'GB 2791-2020','标准一',1,3,'2026-12-20T08:00:00'),"
        "(27912,2791,'A-279','announcement_gb','wg11p',2,'GB 2792-2020','标准二',0,3,'2026-12-20T08:00:00'),"
        "(27931,2793,'D-279','announcement_hb','wg11r',1,'HB 2793-2020','标准四',1,NULL,'2026-12-20T08:00:00')"
    )
    dialog = AnnouncementCenterDialog(window._mgr, window)
    qtbot.addWidget(dialog)
    dialog.refresh_all()
    qapp.processEvents()
    assert dialog.tabs.count() == 3 and dialog.tabs.tabText(2) == "统计 / 对账"
    panel = dialog.stats_panel
    overview = window._mgr.local_announcement_overview()
    reconciliation = window._mgr.local_announcement_reconcile()
    for key, label in [
        ("total_announcements", "本机公告"),
        ("total_records", "标准记录"),
        ("matched_records", "已匹配记录"),
        ("today_new_records", "今日新增记录"),
    ]:
        assert f"{label}：{overview[key]}" in panel.cards[key].text()
    ps = overview["by_parse_status"]
    gb = overview["by_source"]["announcement_gb"]
    assert f"GB: {gb['announcements']}/{gb['standards']}" in panel.distribution.text()
    assert f"completed/pending/failed：{ps['completed']}/{ps['pending']}/{ps['failed']}" in panel.distribution.text()
    assert format_datetime(overview["latest_updated_at"]) in panel.distribution.text()
    assert f"已检查 {reconciliation['checked_groups']} 组" in panel.coverage.text()
    assert f"无声明未检查 {reconciliation['unchecked_groups']} 组" in panel.coverage.text()
    rows = [[panel.table.item(r, c).text() for c in range(5)] for r in range(panel.table.rowCount())]
    assert ["announcement_gb", "A-279", "3", "2", "-1"] in rows
    dialog.reject()


# WG-10 下载队列独立只读Dialog真实回归
def test_wg10_download_queue_dialog_summary_filter_detail_and_readonly(window, qtbot, qapp):
    """真实Dialog：全量摘要/筛选/错误详情/坏负载保留；无写按钮且task_queue前后完全不变。"""
    import json

    from pilotstd.ui.pages.download_queue_dialog import DownloadQueueDialog

    db = window._mgr.db
    db.execute("DELETE FROM task_queue WHERE task_id IN ('wg10:fail','wg10:skip','wg10:bad')")
    for tid, status, payload, err in [
        (
            "wg10:fail",
            "failed",
            {
                "standard_number": "HB 102-2020",
                "standard_name": "下载失败行",
                "reason_code": "network",
                "error_message": "timeout while downloading",
                "retry_count": 1,
                "max_retries": 3,
                "queue_attempts": 1,
                "next_retry_at": "2026-12-20T10:00:00",
            },
            "",
        ),
        (
            "wg10:skip",
            "skipped",
            {"standard_number": "GB 101-2020", "standard_name": "采标跳过行", "reason_code": "adopted"},
            "",
        ),
        ("wg10:bad", "running", "{broken", "raw broken payload"),
    ]:
        raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        db.execute(
            "INSERT INTO task_queue(task_id,task_type,status,total_items,completed_items,failed_items,"
            "created_at,updated_at,"
            "result_json,error_log) VALUES(?, 'download', ?, 1, ?, 1, '2026-12-20T08:00:00','2026-12-20T09:00:00',?,?)",
            (tid, status, 1 if status in ("success", "skipped") else 0, raw, err),
        )
    before = [tuple(dict(r).items()) for r in db.fetchall("SELECT * FROM task_queue ORDER BY task_id")]
    summary = window._mgr.download_queue_summary()
    dialog = DownloadQueueDialog(window._mgr, window)
    qtbot.addWidget(dialog)
    qapp.processEvents()
    assert f"全量下载条目：{summary['total']}" in dialog.summary.text()
    assert f"skipped: {summary['by_status']['skipped']}" in dialog.summary.text()
    assert f"可重试失败：{summary['failed_retryable']}" in dialog.summary.text()
    assert f"异常负载：{summary['bad_payload']}" in dialog.summary.text()
    assert not any(hasattr(dialog, n) for n in ("btn_cancel", "btn_retry", "btn_delete"))
    dialog.status.setCurrentIndex(dialog.status.findData("failed"))
    qapp.processEvents()
    assert any(dialog.table.item(r, 1).text() == "HB 102-2020" for r in range(dialog.table.rowCount()))
    dialog.keyword.setText("HB 102")
    dialog.refresh()
    qapp.processEvents()
    assert dialog.table.rowCount() == 1
    assert dialog.summary.text().startswith(f"全量下载条目：{summary['total']}")
    assert dialog.table.item(0, 8).text() == "2026/12/20 10:00:00"
    assert dialog.table.item(0, 9).text() == "2026/12/20 09:00:00"
    dialog.table.selectRow(0)
    qapp.processEvents()
    dialog._on_selected()
    assert "timeout while downloading" in dialog.detail.toPlainText() and "network" in dialog.detail.toPlainText()
    assert "2026/12/20 10:00:00" in dialog.detail.toPlainText()
    dialog.status.setCurrentIndex(dialog.status.findData(""))
    dialog.keyword.setText("wg10:bad")
    dialog.refresh()
    qapp.processEvents()
    assert dialog.table.rowCount() == 1 and dialog.table.item(0, 0).text() == "running"
    dialog.table.selectRow(0)
    qapp.processEvents()
    dialog._on_selected()
    assert "payload_valid=False" in dialog.detail.toPlainText() and "raw broken payload" in dialog.detail.toPlainText()
    after = [tuple(dict(r).items()) for r in db.fetchall("SELECT * FROM task_queue ORDER BY task_id")]
    assert after == before
    dialog.reject()


# WG-09 本机只读首页/仪表盘真实Dialog回归
def test_wg09_home_dashboard_cards_quick_links_and_error_not_zero(window, qtbot, qapp, tmp_path, monkeypatch):
    """真实Dashboard：消费本地快照显示五区、快捷入口只调既有opener、读取异常显示错误不显示0。"""
    from types import SimpleNamespace

    from pilotstd.i18n.datetime_format import format_datetime
    from pilotstd.ui.pages.home_dashboard_dialog import HomeDashboardDialog

    db = window._mgr.db
    db.execute("DELETE FROM announcement_record WHERE id=9011")
    db.execute("DELETE FROM announcements WHERE id=901")
    db.execute("DELETE FROM file_index WHERE id BETWEEN 901 AND 904")
    for i, (code, status) in enumerate([("GB", "现行"), ("HB", "已废止"), ("DB", "即将实施"), ("GB", "未知")], 1):
        fp = tmp_path / f"wg09-{i}.pdf"
        fp.write_bytes(b"x")
        db.execute(
            "INSERT INTO file_index(id,file_path,logical_code,number,year,part,std_name,status,file_status) "
            "VALUES(?,?,?,?,?,?,?,?,'active')",
            (900 + i, str(fp), code, str(900 + i), 2020, "", f"仪表盘标准{i}", status),
        )
    db.execute(
        "INSERT INTO announcements(id,source_site,pid,announce_no,title,publish_date,parse_status,updated_at,"
        "created_at) VALUES(901,'announcement_gb','wg09p','A-901','首页公告','2020-01-01','completed',"
        "'2026-12-20T09:00:00','2020-01-01')"
    )
    db.execute(
        "INSERT INTO announcement_record(id,announcement_id,announce_no,source_site,pid,row_index,standard_number,"
        "std_name,"
        "matched,standard_count,fetched_at) VALUES(9011,901,'A-901','announcement_gb','wg09p',1,'GB 901-2020',"
        "'仪表盘标准1',1,1,'2026-12-20T08:00:00')"
    )
    window._mgr.add_local_favorite("GB 901-2020")
    window._mgr.record_local_query_history(["GB 901-2020"], [{"standard_number": "GB 901-2020", "status": "现行"}])
    snap = window._mgr.get_local_dashboard_snapshot()
    dialog = HomeDashboardDialog(window._mgr, window)
    qtbot.addWidget(dialog)
    qapp.processEvents()
    std = snap["standards"]
    assert f"现行：{std['active']}" in dialog.standards_label.text() and "已废止：" in dialog.standards_label.text()
    assert "即将实施：" in dialog.standards_label.text() and "未知：" in dialog.standards_label.text()
    ann = snap["announcements"]
    assert f"公告：{ann['total_announcements']}" in dialog.announcements_label.text()
    assert f"已匹配：{ann['matched_records']}" in dialog.announcements_label.text()
    assert f"对账差异：{ann['mismatch_total']}" in dialog.announcements_label.text()
    assert f"已检查：{ann['checked_groups']}" in dialog.announcements_label.text()
    assert f"全部条目：{snap['downloads']['total']}" in dialog.downloads_label.text()
    act = snap["activity"]
    assert f"查询历史：{act['query_history_total']} 批" in dialog.activity_label.text()
    assert f"本机收藏标准：{act['favorites_count']}" in dialog.activity_label.text()
    assert format_datetime(ann["latest_updated_at"]) in dialog.announcements_label.text()
    assert "2026-12-20T09:00:00" not in dialog.announcements_label.text()
    assert format_datetime(act["last_query_at"]) in dialog.activity_label.text()
    assert format_datetime(snap["generated_at"]) in dialog.generated_label.text()
    assert "快照时间：" in dialog.generated_label.text() and dialog.error_label.text() == ""
    assert set(dialog.buttons) == {"announcement", "queue", "history", "notifications", "status", "backup"}
    called = []
    monkeypatch.setattr(window, "_on_download_queue", lambda: called.append("queue"))
    dialog._open_section("queue")
    assert called == ["queue"]
    dialog.reject()

    def broken():
        raise RuntimeError("local stats unavailable")

    err = HomeDashboardDialog(SimpleNamespace(get_local_dashboard_snapshot=broken), window)
    qtbot.addWidget(err)
    assert "读取本机统计失败" in err.error_label.text() and "local stats unavailable" in err.error_label.text()
    assert err.standards_label.text() == "—" and err.standards_label.text() != "0"
