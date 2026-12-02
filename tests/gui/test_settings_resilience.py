"""Win 设置对话框韧性回归（2026-12-01 偏好设置打不开反馈）。

覆盖两层兜底：
1. 单个 Tab 构建失败 → 占位页替代，其余 Tab 照常，对话框仍能打开；
2. `_on_settings` 构造/exec 失败 → 记录 traceback + 可读弹窗，不向上抛。
"""

from __future__ import annotations

import types

import pytest
from PyQt6.QtWidgets import QMessageBox, QStackedWidget

from pilotstd.i18n import _
from pilotstd.ui.core.handlers._settings import SettingsHandler
from pilotstd.ui.main_window.parts import _actions_ops


@pytest.fixture
def handler(tmp_path):
    from pilotstd.core.config import ConfigManager

    cfg = ConfigManager(filepath=str(tmp_path / "config.json"))
    return SettingsHandler(cfg)


def test_tab_builder_failure_isolated(qapp, handler: SettingsHandler):
    """任一 Tab 构建抛错时，其余 7 个 Tab 与 1 个错误占位页仍全部挂载。"""

    def _boom() -> None:
        raise RuntimeError("ocr tab boom")

    handler._build_ocr_page = _boom  # type: ignore[method-assign]
    stack = QStackedWidget()
    handler.build_all_pages(stack)

    assert stack.count() == 8
    assert handler.page_names.count(_("settings_tab_error_name")) == 1
    assert all(name for name in handler.page_names)


def test_tab_builder_partial_registration_rolled_back(qapp, handler: SettingsHandler):
    """先 _add_page 再抛错的构建器：已注册的半成品页要回滚，避免页数与导航不一致。"""

    def _partial() -> None:
        handler._add_page("半成品", QStackedWidget())
        raise RuntimeError("after add page boom")

    handler._build_columns_page = _partial  # type: ignore[method-assign]
    stack = QStackedWidget()
    handler.build_all_pages(stack)

    assert "半成品" not in handler.page_names
    assert stack.count() == len(handler.page_names) == 8


def _stub_window() -> types.SimpleNamespace:
    """最小 MainWindow 替身：只提供 _on_settings 依赖的属性/方法。"""
    calls: list[str] = []

    def _noop(name: str):
        def _inner(*_args, **_kwargs) -> None:
            calls.append(name)

        return _inner

    return types.SimpleNamespace(
        _config=object(),
        status_changed=types.SimpleNamespace(emit=_noop("emit")),
        _apply_language=_noop("lang"),
        _apply_theme=_noop("theme"),
        _apply_icon=_noop("icon"),
        # B2：设置关闭后按 query.aggregate.enabled 刷新聚合入口可用性
        _apply_aggregate_entry_state=_noop("aggregate_entry"),
        calls=calls,
    )


def test_on_settings_dialog_failure_is_caught(monkeypatch):
    """SettingsDialog 构造抛错 → 不冒泡、记录日志、弹可读错误。"""
    win = _stub_window()
    critical: list[tuple] = []

    def _raise(*_args, **_kwargs):
        raise RuntimeError("settings dialog boom")

    monkeypatch.setattr("pilotstd.ui.pages.settings_page.SettingsDialog", _raise)
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        staticmethod(lambda *args, **kwargs: critical.append((args, kwargs))),
    )

    _actions_ops._on_settings(win)  # 不应抛异常

    assert critical, "失败时必须弹出可读错误，而不是「点了没反应」"
    message = critical[0][0][2]
    assert "settings dialog boom" in message
    assert win.calls == []  # 打开失败不应用语言/主题/图标


def test_on_settings_success_path_applies_theme(monkeypatch):
    """正常路径：exec 被调用，随后应用语言/主题/图标并发出 updated 状态。"""
    win = _stub_window()
    executed: list[bool] = []

    class _FakeDialog:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def exec(self) -> int:
            executed.append(True)
            return 0

    monkeypatch.setattr("pilotstd.ui.pages.settings_page.SettingsDialog", _FakeDialog)

    _actions_ops._on_settings(win)

    assert executed == [True]
    assert win.calls == ["lang", "theme", "icon", "aggregate_entry", "emit"]
