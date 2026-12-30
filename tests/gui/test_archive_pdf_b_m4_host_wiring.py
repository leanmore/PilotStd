"""M4 宿主接线：Win 启动注入通知回调、关闭/恢复前停止 B worker。"""

from __future__ import annotations

from types import SimpleNamespace

import pilotstd.archive_pdf.b_worker as b_worker
from pilotstd.core.db import Database
from pilotstd.ui.main_window._window_lifecycle import _WindowLifecycleMixin
from pilotstd.ui.main_window.parts._network_ops import _start_archive_pdf_worker


class _FakeMgr:
    """最小管理器替身：只提供 worker 启动/通知接线需要的属性。"""

    def __init__(self, notification_mgr=None) -> None:
        self.db = object()
        self.notification_mgr = notification_mgr


def test_win_worker_start_injects_notification_manager_callback(monkeypatch) -> None:
    """Win 启动 worker 时把现有 notification_mgr.send_event 作为终态通知回调传入。"""
    calls: dict = {}

    def fake_start(db, cfg=None, **kwargs):
        calls.update({"db": db, "cfg": cfg, **kwargs})
        return True

    def send_event(event, data):
        return None

    monkeypatch.setattr(b_worker, "start_queue_worker", fake_start)
    mgr = _FakeMgr(notification_mgr=SimpleNamespace(send_event=send_event))
    fake_self = SimpleNamespace(_mgr=mgr, _config={"notification.enabled": True})
    _start_archive_pdf_worker(fake_self)
    assert calls["db"] is mgr.db and calls["cfg"] == {"notification.enabled": True}
    assert calls["notifier"] is send_event


def test_win_worker_start_without_notification_manager_and_start_failure(monkeypatch) -> None:
    """缺少通知管理器时传 None；worker 启动异常只告警不向上抛。"""
    calls: dict = {}

    def fake_start(db, cfg=None, **kwargs):
        calls.update({"db": db, "cfg": cfg, **kwargs})
        return True

    monkeypatch.setattr(b_worker, "start_queue_worker", fake_start)
    mgr = _FakeMgr(notification_mgr=None)
    _start_archive_pdf_worker(SimpleNamespace(_mgr=mgr, _config=None))
    assert calls["notifier"] is None

    def boom(*args, **kwargs):
        raise RuntimeError("worker start failed")

    monkeypatch.setattr(b_worker, "start_queue_worker", boom)
    _start_archive_pdf_worker(SimpleNamespace(_mgr=mgr, _config=None))


def test_win_stop_helper_calls_stop_queue_worker_and_never_raises(monkeypatch) -> None:
    """关闭/恢复前助手调用既有 stop_queue_worker；失败只留痕不阻断退出。"""
    calls: list[str] = []
    monkeypatch.setattr(b_worker, "stop_queue_worker", lambda: calls.append("stopped"))
    _WindowLifecycleMixin._stop_archive_pdf_worker(SimpleNamespace())
    assert calls == ["stopped"]

    def boom():
        raise RuntimeError("stop failed")

    monkeypatch.setattr(b_worker, "stop_queue_worker", boom)
    _WindowLifecycleMixin._stop_archive_pdf_worker(SimpleNamespace())


def test_win_stop_helper_stops_real_worker_thread(tmp_path) -> None:
    """真实启动的 worker 守护线程可被关闭助手停止（Win 关闭路径的核心效果）。"""
    database = Database(str(tmp_path / "win-stop-worker.db"))
    try:
        assert b_worker.start_queue_worker(database, None, poll_interval=0.05, batch_size=1) is True
        assert b_worker.queue_worker_running() is True
        _WindowLifecycleMixin._stop_archive_pdf_worker(SimpleNamespace())
        assert b_worker.queue_worker_running() is False
    finally:
        b_worker.stop_queue_worker()
        database.close()
