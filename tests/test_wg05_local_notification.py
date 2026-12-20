"""WG-05：仅有Win本地托盘出口时system无管理员走单owner兜底；sink成败写desktop日志，关闭只skipped。"""

from __future__ import annotations

from types import SimpleNamespace

from pilotstd.core.notification import _dispatcher
from pilotstd.core.notification.context import NotificationContext
from pilotstd.core.notification.manager import NotificationManager


def _host(sink, enabled=True, channels=None):
    """最小宿主：复用真实dispatcher，_log收集实际写入参数，不连接数据库。"""
    return SimpleNamespace(
        _local_sink=sink,
        _enabled=enabled,
        _channels=channels or {},
        _user_id=1,
        _policy=SimpleNamespace(get_channels_for_event=lambda *a, **k: []),
        _build_message=lambda event_type, data: SimpleNamespace(event_type=event_type, title="t", body="b"),
        _log=lambda *args, **kwargs: None,
    )


def test_system_without_admins_uses_single_owner_only_when_local_sink_exists(monkeypatch):
    calls = []
    monkeypatch.setattr(_dispatcher, "send_event", lambda *a, **k: calls.append((a, k)))
    host = SimpleNamespace(_cfg=None, _local_sink=lambda msg: None, _user_id=1, _admin_user_ids=lambda: [])
    NotificationManager.send_event(
        host, "worker_error", {"worker": "W", "error": "E"}, context=NotificationContext(scope="system")
    )
    assert calls and calls[0][1]["delivery_user_id"] == 1
    calls.clear()
    host._local_sink = None
    NotificationManager.send_event(
        host, "worker_error", {"worker": "W", "error": "E"}, context=NotificationContext(scope="system")
    )
    assert calls == [], "无本地托盘出口的Web路径不得绕过管理员收件人"


def test_local_sink_success_writes_desktop_success_log():
    got = []
    host = _host(lambda msg: got.append(msg))
    host._log = lambda *args, **kwargs: got.append((args, kwargs))
    _dispatcher.send_event(
        host, "worker_error", {"worker": "W", "error": "E"}, context=NotificationContext(scope="system")
    )
    assert got and got[0].event_type == "worker_error"
    args, kwargs = got[1]
    assert args[1:4] == ("desktop", got[0], "success") and kwargs["reason_code"] == ""


def test_local_sink_failure_writes_desktop_failed_with_reason():
    logs = []

    def boom(_msg):
        raise RuntimeError("connection refused")

    host = _host(boom)
    host._log = lambda *args, **kwargs: logs.append((args, kwargs))
    _dispatcher.send_event(
        host, "worker_error", {"worker": "W", "error": "E"}, context=NotificationContext(scope="system")
    )
    assert logs and logs[0][0][1] == "desktop" and logs[0][0][3] == "failed"
    args, kwargs = logs[0]
    assert args[1] == "desktop" and args[3] == "failed" and kwargs["reason_code"] == "network"


def test_notifications_disabled_only_logs_skipped_not_desktop_sent():
    called = []
    logs = []
    host = _host(lambda msg: called.append(msg), enabled=False, channels={"desktop": object()})
    host._policy = SimpleNamespace(get_channels_for_event=lambda *a, **k: ["desktop"])
    host._log = lambda *args, **kwargs: logs.append((args, kwargs))
    _dispatcher.send_event(
        host, "worker_error", {"worker": "W", "error": "E"}, context=NotificationContext(scope="system")
    )
    assert called == []
    assert len(logs) == 1 and logs[0][0][3] == "skipped"
    assert all(item[0][1] != "desktop" or item[0][3] != "sent" for item in logs)
