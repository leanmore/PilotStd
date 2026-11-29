"""无变化通知静默策略（2026-11-29 通知颗粒度 P1：默认开）。"""

from types import SimpleNamespace

from pilotstd.core.notification._dispatcher import _suppress_nochange


def _host(enabled: bool = False):
    return SimpleNamespace(_cfg={"notification.suppress_nochange": enabled})


def test_factory_default_suppresses_nochange() -> None:
    """出厂默认 `notification.suppress_nochange=True`（每日空扫描不再逐条发）。"""
    from pilotstd.core.config.defaults import FACTORY_DEFAULTS

    assert FACTORY_DEFAULTS["notification.suppress_nochange"] is True


def test_explicit_switch_can_disable_suppression() -> None:
    """用户显式关闭 ⇒ 恢复"跑完没变化也通知"的旧口径。"""
    assert _suppress_nochange(_host(False), "scan_empty", {}) is False
    assert _suppress_nochange(_host(False), "announcement_check_complete", {"total_announcements": 0}) is False


def test_scan_empty_is_suppressed_when_switch_on() -> None:
    assert _suppress_nochange(_host(True), "scan_empty", {}) is True


def test_announcement_zero_is_suppressed_but_failure_is_not() -> None:
    assert _suppress_nochange(_host(True), "announcement_check_complete", {"total_announcements": 0}) is True
    assert (
        _suppress_nochange(_host(True), "announcement_check_complete", {"total_announcements": 0, "failures": 1})
        is False
    )


def test_non_nochange_events_never_suppressed() -> None:
    """只有"明确无变化"的事件被抑制；有结果/告警类事件照发。"""
    for event in ("scan_complete", "archive_complete", "notification_delivery_failed", "security_login_failed"):
        assert _suppress_nochange(_host(True), event, {}) is False
