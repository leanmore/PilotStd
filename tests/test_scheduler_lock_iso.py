"""调度器锁：带偏移 ISO 心跳可解析，超时或死 PID 可接管。"""

import os
from types import SimpleNamespace

import docker.scheduler as scheduler


class _DB:
    def __init__(self, heartbeat, pid=None):
        self.heartbeat = heartbeat
        self.pid = os.getpid() if pid is None else pid
        self.updated = None
        self.insert_attempts = 0

    def execute(self, sql, params=()):
        if "INSERT INTO scheduler_lock" in sql:
            self.insert_attempts += 1
            if self.insert_attempts == 1:
                raise RuntimeError("locked by other")
            self.updated = params
        return SimpleNamespace(rowcount=1)

    def fetchone(self, sql, params=()):
        return {"pid": self.pid, "heartbeat_at": self.heartbeat}


def test_stale_iso_heartbeat_can_be_taken_over(monkeypatch):
    db = _DB("2020-01-01T00:00:00+08:00")
    monkeypatch.setattr(scheduler, "_get_db", lambda: db)
    monkeypatch.setattr(scheduler, "_STALE_TIMEOUT", 60)
    assert scheduler._acquire_scheduler_lock() is True


def test_fresh_iso_heartbeat_blocks_second_worker(monkeypatch):
    db = _DB(scheduler.iso_now())
    monkeypatch.setattr(scheduler, "_get_db", lambda: db)
    monkeypatch.setattr(scheduler, "_STALE_TIMEOUT", 600)
    assert scheduler._acquire_scheduler_lock() is False


def test_unparsable_heartbeat_blocks_second_worker(monkeypatch):
    """坏时间不能被误判为“过期”而抢锁，保守返回 False。"""
    db = _DB("not-a-time")
    monkeypatch.setattr(scheduler, "_get_db", lambda: db)
    assert scheduler._acquire_scheduler_lock() is False


def test_dead_pid_with_fresh_heartbeat_can_be_taken_over(monkeypatch):
    db = _DB(scheduler.iso_now(), pid=999999)
    monkeypatch.setattr(scheduler, "_get_db", lambda: db)
    monkeypatch.setattr(scheduler, "_STALE_TIMEOUT", 600)
    assert scheduler._acquire_scheduler_lock() is True


def test_pid_is_alive_rejects_nonpositive_or_invalid_values():
    assert scheduler._pid_alive(0) is False
    assert scheduler._pid_alive("not-a-pid") is False
