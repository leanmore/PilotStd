"""Stage B PR3 regression: WR-01-I1 WinError 10013 cause code + firewall hint."""

from __future__ import annotations

from pilotstd.core.network_errors import classify_text, is_retryable, reason_text
from pilotstd.core.task_reason import classify_error, reason_message_key
from pilotstd.download.failures import (
    classify_message,
    failure_reason_text,
)
from pilotstd.download.failures import (
    is_retryable as download_is_retryable,
)
from pilotstd.i18n import language

WINERROR_10013 = (
    "HTTPConnectionPool(host='www.csres.com', port=80): Max retries exceeded with url: /s.jsp "
    "(Caused by NewConnectionError(\"HTTPConnection(host='www.csres.com', port=80): "
    "Failed to establish a new connection: [WinError 10013] "
    "以一种访问权限不允许的方式做了一个访问套接字的尝试。\"))"
)


def test_wr01_10013_is_outbound_blocked_in_all_classifiers_and_not_retried():
    assert classify_error(WINERROR_10013) == "outbound_blocked"
    assert classify_message(WINERROR_10013) == "outbound_blocked"
    assert classify_text(WINERROR_10013) == "outbound_blocked"
    assert not download_is_retryable("outbound_blocked")
    assert not is_retryable("outbound_blocked")


def test_wr01_10013_has_firewall_hint_label_and_monitor_key():
    with language("zh_CN"):
        assert "出站被拦截，检查防火墙" in failure_reason_text("outbound_blocked")
        assert "出站被拦截，检查防火墙" in reason_text("outbound_blocked")
    assert reason_message_key("outbound_blocked") == "monitor_tasks.run_reason.outbound_blocked"


def test_wr01_other_causes_stay_unchanged():
    assert classify_message("HTTP 403 forbidden") == "auth"
    assert classify_message("Read timed out") == "network"
    assert classify_error("permission denied") == "permission"
    assert classify_text("HTTP 404 not found") == "not_found"
