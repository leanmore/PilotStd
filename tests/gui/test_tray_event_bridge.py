"""D-3：托盘桥必须把 event_type 传给 NotifyService.show_event（事件键优先）。"""

from __future__ import annotations

import pytest

pytest.importorskip("PyQt6")


def test_bridge_passes_event_type(qapp, monkeypatch) -> None:
    from types import SimpleNamespace

    from pilotstd.ui.main_window.parts import _ui_setup_ops as ops

    recorded: dict[str, str] = {}

    class FakeService:
        def show_event(self, title, message, level, event_type=""):
            recorded.update(title=title, message=message, level=level, event_type=event_type)

    monkeypatch.setattr(
        "pilotstd.platform.notify.NotifyService",
        SimpleNamespace(get=lambda: FakeService()),
    )

    bridge = ops._TrayEventBridge()
    bridge._show("scan_complete", "扫描完成", "正文", "info")

    assert recorded == {
        "title": "扫描完成",
        "message": "正文",
        "level": "info",
        "event_type": "scan_complete",
    }


def test_bridge_non_throttle_routes_by_level(qapp, monkeypatch) -> None:
    """关掉分档节流时，桥按 level 直接选警告/信息样式（有效性通知不得整体降级为 info）。"""
    from types import SimpleNamespace

    from pilotstd.ui.main_window.parts import _ui_setup_ops as ops

    recorded: dict[str, int] = {}

    class FakeService:
        def show_event(self, *args, **kwargs):
            recorded["event"] = recorded.get("event", 0) + 1

        def show_warning(self, *args, **kwargs):
            recorded["warning"] = recorded.get("warning", 0) + 1

        def show(self, *args, **kwargs):
            recorded["info"] = recorded.get("info", 0) + 1

    monkeypatch.setattr(
        "pilotstd.platform.notify.NotifyService",
        SimpleNamespace(get=lambda: FakeService()),
    )
    bridge = ops._TrayEventBridge()
    bridge.throttle = False

    bridge._show("validity", "有效性提醒", "正文", "warning")
    assert recorded == {"warning": 1}

    bridge._show("query_complete", "查询完成", "正文", "info")
    assert recorded == {"warning": 1, "info": 1}
