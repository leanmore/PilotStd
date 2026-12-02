"""D-3：NotifyService.show_event 把 event_type 交给主题判定（GUI 作业，notify 依赖 PyQt6）。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

pytest.importorskip("PyQt6")


def test_show_event_passes_event_type_to_topic(monkeypatch) -> None:
    from pilotstd.platform.notify import NotifyService

    service = object.__new__(NotifyService)
    service._enabled = True
    service._tray = object()
    fake_agg = MagicMock()
    fake_agg.topic_of.return_value = "done"
    monkeypatch.setattr(service, "_get_aggregator", lambda: fake_agg)
    monkeypatch.setattr(service, "_check_event_window", lambda topic: True)
    monkeypatch.setattr(service, "show", lambda *a, **k: None)

    service.show_event("标题", "正文", "info", event_type="scan_complete")

    fake_agg.topic_of.assert_called_once_with("标题", "正文", "scan_complete")


# ── B3：共享有效性通知按 level 展示（warning 用警告图标/文案，info 不用警告样式）──


def _bare_service():
    """构造不走托盘实体的服务替身（只验证 level 分流）。"""
    from pilotstd.platform.notify import NotifyService

    service = object.__new__(NotifyService)
    service._enabled = True
    service._tray = object()
    return service


def test_show_event_warning_uses_warning_icon(monkeypatch) -> None:
    """level=warning 走 show_warning（Warning 图标），不走信息样式。"""
    service = _bare_service()
    warning = MagicMock()
    info = MagicMock()
    monkeypatch.setattr(service, "show_warning", warning)
    monkeypatch.setattr(service, "show", info)

    service.show_event("有效性提醒", "GB/T 1-2020 已废止", "warning", event_type="validity")

    warning.assert_called_once_with("有效性提醒", "GB/T 1-2020 已废止", 5000)
    info.assert_not_called()


def test_show_event_error_uses_warning_icon(monkeypatch) -> None:
    """level=error 同样按警告档立即展示。"""
    service = _bare_service()
    warning = MagicMock()
    info = MagicMock()
    monkeypatch.setattr(service, "show_warning", warning)
    monkeypatch.setattr(service, "show", info)

    service.show_event("失败", "下载失败", "error", event_type="download")

    warning.assert_called_once()
    info.assert_not_called()


def test_show_event_info_uses_info_style(monkeypatch) -> None:
    """level=info 走信息样式，不被升级成警告样式。"""
    service = _bare_service()
    warning = MagicMock()
    info = MagicMock()
    fake_agg = MagicMock()
    fake_agg.topic_of.return_value = "validity"
    monkeypatch.setattr(service, "_get_aggregator", lambda: fake_agg)
    monkeypatch.setattr(service, "_check_event_window", lambda topic: True)
    monkeypatch.setattr(service, "show_warning", warning)
    monkeypatch.setattr(service, "show", info)

    service.show_event("有效性提醒", "GB/T 1-2020 即将实施", "info", event_type="validity")

    info.assert_called_once()
    warning.assert_not_called()
