"""核心初始化失败可见降级测试（v0.260.0 Win 启动崩溃修复）。

用户实测 v0.259.0：构建器模块缺失 → `_init_manager` 的异常冒泡到 Qt 槽 → 主界面
静默半死（工具栏全灰、无提示）。修复后的契约：

1. `_init_manager` **永不向上抛异常**；失败时写日志 + 弹窗 + 状态栏 + 工具栏置灰提示，
   并明确说明「核心/目录监控未启动」；
2. 诊断入口（帮助 → 打开诊断信息）不依赖 manager/通知模块，始终可用；
3. 单个通知构建器失败（per-builder 隔离）**不影响** manager 就绪与工具栏可用性。
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")

from pilotstd.ui.main_window.parts import _actions_ops  # noqa: E402


class _FakeStatusBar:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def showMessage(self, message: str, timeout: int = 0) -> None:  # noqa: N802 - Qt API 命名
        self.messages.append(message)


class _FakeMenu:
    def __init__(self) -> None:
        self.enabled: bool | None = None

    def setEnabled(self, enabled: bool) -> None:  # noqa: N802 - Qt API 命名
        self.enabled = enabled


class _FakeQMessageBox:
    """替身：记录 `critical` 调用（不创建真实 Qt 对话框）。"""

    calls: list[tuple[object, str, str]] = []

    @classmethod
    def critical(cls, parent: object, title: str, text: str) -> None:
        cls.calls.append((parent, title, text))


class _FakeWindow:
    """最小 MainWindow 替身：只实现 `_init_manager` 依赖的钩子。"""

    def __init__(self, *, watchdog_enabled: bool = False) -> None:
        self._mgr_ready = False
        self._mgr = None
        self._config = SimpleNamespace(
            get=lambda key, default=None: watchdog_enabled if key == "watchdog.enabled" else default,
            set=lambda *args, **kwargs: None,
            save=lambda: None,
        )
        self.status_bar = _FakeStatusBar()
        self._file_menu = _FakeMenu()
        self._suppress_dialogs = False
        self.toolbar_enabled: bool | None = None
        self.tray_wired = False
        self.core_init_called = False
        self.retry_drain_called = False

    def _wire_tray_event_sink(self) -> None:
        self.tray_wired = True

    def _set_toolbar_enabled(self, enabled: bool) -> None:
        self.toolbar_enabled = enabled

    def _apply_aggregate_entry_state(self) -> None:
        return None

    def _apply_announce_cache_mode(self) -> None:
        return None

    def _check_download_queue(self) -> None:
        return None

    def _init_core(self) -> None:
        self.core_init_called = True

    def _start_retry_drain(self) -> None:
        self.retry_drain_called = True


@pytest.fixture(autouse=True)
def _reset_dialog_calls() -> None:
    _FakeQMessageBox.calls = []


def _patch_no_self_check(monkeypatch) -> None:
    """跳过启动自检（替身窗口不具备 self-check 需要的控件）。"""

    import pilotstd.ui.core._self_check as self_check

    monkeypatch.setattr(self_check, "run_self_check", lambda window: True)


def test_init_manager_failure_is_visible_and_does_not_raise(monkeypatch) -> None:
    """manager 构造失败：不抛异常、弹窗/状态栏/工具栏提示齐全，并说明监控未启动。"""
    window = _FakeWindow()
    monkeypatch.setattr(_actions_ops, "QMessageBox", _FakeQMessageBox)

    import pilotstd.manager as root_manager

    def _boom(config: object) -> object:
        raise RuntimeError("模拟核心初始化失败")

    monkeypatch.setattr(root_manager, "StandardManager", _boom)

    _actions_ops._init_manager(window)  # 不应抛异常

    assert window._mgr_ready is False
    assert window.toolbar_enabled is False, "初始化失败必须把工具栏置灰"
    assert len(_FakeQMessageBox.calls) == 1, "初始化失败必须弹窗（不静默）"
    _parent, title, text = _FakeQMessageBox.calls[0]
    assert title == "核心未初始化"
    assert "RuntimeError" in text and "模拟核心初始化失败" in text
    assert "监控未启动" in text, "必须明确说明目录监控未启动"
    assert window.status_bar.messages, "状态栏必须显示不可用原因"
    assert "监控未启动" in window.status_bar.messages[-1]
    assert window.core_init_called is False


def test_init_manager_partial_builder_failure_keeps_gui_capable(monkeypatch) -> None:
    """一个构建器坏：manager 仍就绪、工具栏可用、不弹失败窗（能力不绑通知模块）。"""
    window = _FakeWindow()
    _patch_no_self_check(monkeypatch)
    monkeypatch.setattr(_actions_ops, "QMessageBox", _FakeQMessageBox)
    fake_mgr = SimpleNamespace(
        start_watching=lambda: None,
        _disabled_event_builders={"bad_event": "pilotstd.core.notification._builders_monitor:_bad"},
    )

    import pilotstd.manager as root_manager

    monkeypatch.setattr(root_manager, "StandardManager", lambda config: fake_mgr)

    _actions_ops._init_manager(window)

    assert window._mgr_ready is True
    assert window._mgr is fake_mgr
    assert window.toolbar_enabled is True
    assert window.core_init_called is True
    assert window.retry_drain_called is True
    assert not hasattr(window, "_start_announcement_auto"), "替身无公告钩子也必须安全跳过"
    assert window.tray_wired is True
    assert window._mgr._disabled_event_builders, "禁用清单应保留给诊断/自检"
    assert _FakeQMessageBox.calls == [], "单事件失败不应弹核心未初始化窗"
    assert window.status_bar.messages, "就绪提示应写入状态栏"


def test_init_manager_starts_watching_when_enabled(monkeypatch) -> None:
    """watchdog 启用时启动目录监听（成功路径的能力标记）。"""
    window = _FakeWindow(watchdog_enabled=True)
    _patch_no_self_check(monkeypatch)
    monkeypatch.setattr(_actions_ops, "QMessageBox", _FakeQMessageBox)
    watched: list[bool] = []
    fake_mgr = SimpleNamespace(start_watching=lambda: watched.append(True))

    import pilotstd.manager as root_manager

    monkeypatch.setattr(root_manager, "StandardManager", lambda config: fake_mgr)

    _actions_ops._init_manager(window)

    assert watched == [True]
    assert window._watch_started is True
    assert window._mgr_ready is True


def test_diagnose_paths_returns_log_dir_and_crash_log(monkeypatch, tmp_path: Path) -> None:
    """诊断入口路径：日志目录 + crash_log 路径（不依赖 manager/通知模块）。"""
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir()

    import pilotstd.core.config.host_paths as host_paths

    monkeypatch.setattr(host_paths, "current", lambda: SimpleNamespace(log_dir=logs_dir))

    log_dir, crash_log = _actions_ops._diagnose_paths(None)
    assert log_dir == str(logs_dir)
    assert crash_log == str(logs_dir / "crash_log.txt")


def test_real_window_manager_init_keeps_toolbar_and_settings_available(window) -> None:
    """真实 MainWindow + StandardManager：初始化后工具栏可用、设置页模块在（回归 v0.259.0
    「工具栏全失效 / 设置打不开」）。

    `window` fixture 已通过 `_mgr` 触发 `_init_manager()`；这里断言 GUI 级能力标记：
    - 管理器就绪、选择/查询按钮可点（「导入即扫描」入口可用）；
    - `pilotstd.manager.settings_manager` 可 import（打包清单 + selfcheck 覆盖同一模块）。
    """
    import pilotstd.manager.settings_manager  # noqa: F401 - 存在性回归

    assert window._mgr_ready is True
    assert window.btn_select.isEnabled() is True, "导入/扫描入口必须可用（v0.259.0 曾全灰）"
    assert window.btn_query.isEnabled() is True
    assert callable(window._run_scan)
    assert window._mgr.notification_mgr._disabled_event_builders == {}
