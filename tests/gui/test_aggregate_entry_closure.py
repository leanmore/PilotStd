# tests/gui/test_aggregate_entry_closure.py
"""B2：聚合搜索入口闭环测试。

覆盖三处入口：
  1. 工具栏按钮 + 工具菜单项（管理器就绪后按 `query.aggregate.enabled` 启用）；
  2. B1 未识别行的「按名称搜索」：原文 → 宿主回调（MainWindow 打开聚合窗口预填）；
  3. 回调缺失时的回退说明（不再出现「后续版本提供」的假占位）。
"""

from __future__ import annotations

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QLabel  # noqa: E402

from pilotstd.core.query_input import KIND_NAME_ONLY  # noqa: E402
from pilotstd.i18n import _ as tr  # noqa: E402
from pilotstd.query.models import RESULT_KIND_UNRECOGNIZED, QueryResult  # noqa: E402
from pilotstd.ui.core.handlers.query_result_kind_panel import build_result_kind_panel  # noqa: E402
from pilotstd.ui.core.handlers.query_result_semantics import build_result_summary  # noqa: E402
from pilotstd.ui.widgets.base_button import BaseButton  # noqa: E402


def _unrecognized_summary() -> object:
    """构造一条未识别结果（纯名称输入）的汇总。"""
    result = QueryResult(
        standard_number="气瓶安全技术规程",
        result_kind=RESULT_KIND_UNRECOGNIZED,
        input_kind=KIND_NAME_ONLY,
        raw_input="气瓶安全技术规程",
    )
    return build_result_summary([result])


def test_panel_name_search_button_calls_host_callback(qtbot):
    """汇总面板：未识别行渲染「按名称搜索」按钮，点击回调带原文。"""
    opened: list[str] = []
    panel = build_result_kind_panel(_unrecognized_summary(), None, on_name_search=opened.append)
    qtbot.addWidget(panel)
    button = panel.findChild(BaseButton, "queryNameSearchButton0")
    assert button is not None
    assert button.text() == tr("query.result.summary.name_search_button")
    button.click()
    assert opened == ["气瓶安全技术规程"]


def test_panel_without_host_keeps_actionable_hint(qtbot):
    """无宿主回调时保留回退说明，但不再承诺「后续版本」（B2 已交付名称入口）。"""
    panel = build_result_kind_panel(_unrecognized_summary(), None, on_name_search=None)
    qtbot.addWidget(panel)
    assert panel.findChild(BaseButton, "queryNameSearchButton0") is None
    note = panel.findChild(QLabel, "queryGuidancePlaceholder")
    assert note is not None
    assert "聚合搜索" in note.text()
    assert "后续版本" not in note.text()


def test_toolbar_and_menu_entries_exist(window):
    """主窗口工具栏/工具菜单均有聚合搜索入口（初始由配置决定可用性）。"""
    assert hasattr(window, "btn_aggregate")
    assert window.btn_aggregate.text() == tr("toolbar_aggregate")
    assert hasattr(window, "_aggregate_action")
    assert window._aggregate_action.text() == tr("menu_aggregate_search")


def test_entry_enabled_by_config(window):
    """`query.aggregate.enabled` 为 true 时入口可用；false 时置灰并换提示（对齐 Web 409）。"""
    window._config.set("query.aggregate.enabled", True)
    window._apply_aggregate_entry_state()
    assert window.btn_aggregate.isEnabled() is True
    assert window._aggregate_action.isEnabled() is True
    assert window.btn_aggregate.toolTip() == tr("toolbar_aggregate_tooltip")

    window._config.set("query.aggregate.enabled", False)
    window._apply_aggregate_entry_state()
    assert window.btn_aggregate.isEnabled() is False
    assert window._aggregate_action.isEnabled() is False
    assert window.btn_aggregate.toolTip() == tr("aggregate_disabled_hint")


def test_toolbar_click_forwards_to_open(window, monkeypatch):
    """工具栏按钮点击 → `_on_aggregate_search()`（空预填）。"""
    calls: list[str] = []
    monkeypatch.setattr(window, "_on_aggregate_search", lambda initial_query="": calls.append(initial_query))
    window._config.set("query.aggregate.enabled", True)
    window._apply_aggregate_entry_state()
    window.btn_aggregate.click()
    assert calls == [""]


def test_on_aggregate_search_opens_window_with_prefill(window, monkeypatch):
    """名称引导闭环：`_on_aggregate_search(raw)` 把原文传给聚合窗口打开函数。"""
    import pilotstd.ui.pages.aggregate_search_launcher as launcher_module

    captured: dict[str, object] = {}

    def fake_open(parent=None, *, manager=None, config=None, initial_query=""):
        """记录宿主传参，不真的进入模态事件循环。"""
        captured.update(parent=parent, manager=manager, config=config, initial_query=initial_query)
        return None

    monkeypatch.setattr(launcher_module, "open_aggregate_search", fake_open)
    window._on_aggregate_search("气瓶安全技术规程")
    assert captured["parent"] is window
    assert captured["manager"] is window._mgr
    assert captured["initial_query"] == "气瓶安全技术规程"


def test_on_aggregate_search_ignored_before_manager_ready(window, monkeypatch):
    """管理器未就绪时入口不打开窗口（避免半初始化状态发起检索）。"""
    import pilotstd.ui.pages.aggregate_search_launcher as launcher_module

    called: list[object] = []
    monkeypatch.setattr(launcher_module, "open_aggregate_search", lambda *a, **k: called.append(1))
    window._mgr_ready = False
    window._on_aggregate_search()
    assert called == []


def test_query_handler_receives_host_callback(window):
    """B1→B2 接线：查询汇总处理器拿到宿主回调，未识别原文可直接触发聚合入口。"""
    summary = window._core.query._summary
    assert summary._open_aggregate_cb is not None
    opened: list[str] = []
    summary._open_aggregate_cb = opened.append
    summary.open_name_search("  气瓶安全技术规程  ")
    assert opened == ["气瓶安全技术规程"]
    summary.open_name_search("   ")
    assert opened == ["气瓶安全技术规程"]


def test_menu_click_forwards_to_open(window, monkeypatch):
    """工具菜单项点击 → `_on_aggregate_search()`。"""
    calls: list[str] = []
    monkeypatch.setattr(window, "_on_aggregate_search", lambda initial_query="": calls.append(initial_query))
    window._aggregate_action.trigger()
    assert calls == [""]
