# tests/test_half_mechanism_b2_notification.py
"""B2 反例测试：通知投递态终态 + 失败原因码（HM-02/HM-03）。"""

from __future__ import annotations

from types import SimpleNamespace

from pilotstd.core.db import Database
from pilotstd.core.notification.channel import NotificationMessage
from pilotstd.core.notification.manager import NotificationManager


class _Cfg:
    def __init__(self, path: str) -> None:
        self._filepath = path

    def get(self, key, default=None):
        return default


class _Channel:
    def __init__(self, ok: bool, error: str = "") -> None:
        self._ok = ok
        self.last_error = error

    def send(self, msg) -> bool:
        return self._ok


def _manager(tmp_path) -> tuple[NotificationManager, Database]:
    db = Database(str(tmp_path / "b2_notify.db"))
    cfg = _Cfg(str(tmp_path / "config.json"))
    return NotificationManager(cfg, db, 1), db


def test_failed_send_reaches_failed_delivery_status_with_reason(tmp_path) -> None:
    """渠道失败：status=failed、delivery_status=failed、reason_code=network。"""
    mgr, db = _manager(tmp_path)
    mgr._channels = {"probe": _Channel(False, "connection refused")}
    msg = NotificationMessage(title="probe", body="body", event_type="probe_event")

    mgr._send_now(msg, ["probe"])

    row = db.fetchone("SELECT status, delivery_status, reason_code, error_msg FROM notification_log")
    assert row is not None
    assert row["status"] == "failed"
    assert row["delivery_status"] == "failed"
    assert row["reason_code"] == "network"
    db.close_all()


def test_successful_send_reaches_sent_delivery_status(tmp_path) -> None:
    """渠道成功：delivery_status=sent，reason_code 保持空串。"""
    mgr, db = _manager(tmp_path)
    mgr._channels = {"probe": _Channel(True)}
    msg = NotificationMessage(title="probe", body="body", event_type="probe_event")

    mgr._send_now(msg, ["probe"])

    row = db.fetchone("SELECT status, delivery_status, reason_code FROM notification_log")
    assert row is not None
    assert row["status"] == "success"
    assert row["delivery_status"] == "sent"
    assert row["reason_code"] == ""
    db.close_all()


def test_local_sink_failure_is_logged_with_reason(tmp_path) -> None:
    """Win 本地托盘失败：不阻断渠道链路，但要落一行 desktop 失败日志（含原因码）。"""
    from pilotstd.core.notification import _dispatcher
    from pilotstd.core.notification.context import NotificationContext

    captured: list[tuple] = []

    class _Host:
        _local_sink = staticmethod(lambda _msg: (_ for _ in ()).throw(RuntimeError("connection refused")))
        _enabled = False
        _channels = {}
        _user_id = 1
        _policy = SimpleNamespace(get_channels_for_event=lambda *a, **k: [])

        @staticmethod
        def _build_message(event_type, event_data):
            return NotificationMessage(title="probe", event_type=event_type)

        @staticmethod
        def _log(*args, **kwargs):
            captured.append((args, kwargs))

    _dispatcher.send_event(_Host(), "probe_event", {}, context=NotificationContext(scope="system"))

    assert captured, "本地 sink 失败没有落日志"
    args, kwargs = captured[0]
    assert args[1] == "desktop"
    assert args[3] == "failed"
    assert kwargs.get("reason_code") == "network"

