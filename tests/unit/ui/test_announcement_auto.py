"""WIN-ANN 后台采集：启动一次+每小时、A 关闭不抓、手动/后台单飞、退出停、改早回填一次。"""

from __future__ import annotations

import pytest

pytest.importorskip("PyQt6")

from pilotstd.ui.runtime.announcement_auto import (  # noqa: E402
    ANNOUNCEMENT_AUTO_INTERVAL_MS,
    AnnouncementAutoCollector,
    announcement_run_active,
    end_announcement_run,
    try_begin_announcement_run,
)


class _Sig:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self):
        for slot in list(self.slots):
            slot()


class _Worker:
    def __init__(self, mgr, since, parent, backfill):
        self.args = (mgr, since, parent, backfill)
        self.finished_signal = _Sig()
        self.error = _Sig()
        self.progress = _Sig()
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def finish(self):
        self.finished_signal.emit()


class _Timer:
    def __init__(self):
        self.ms = None
        self.started = False
        self.stopped = False

    def start(self, ms):
        self.ms = ms
        self.started = True

    def stop(self):
        self.stopped = True


class _Cfg:
    def __init__(self, enabled=True, since=""):
        self.data = {"announcement.enabled": enabled, "announcement.since_date": since}

    def get(self, key, default=None):
        return self.data.get(key, default)


def _make(enabled=True, since=""):
    timer = _Timer()
    workers = []
    changed = []
    cfg = _Cfg(enabled, since)

    def factory(m, s, p, backfill=False):
        w = _Worker(m, s, p, backfill)
        workers.append(w)
        return w

    c = AnnouncementAutoCollector(
        object(), cfg, timer_factory=lambda: timer, worker_factory=factory, on_changed=lambda: changed.append(1)
    )
    return c, timer, workers, changed, cfg


def test_start_runs_once_then_hourly_and_finished_releases():
    c, timer, workers, changed, _ = _make(since="2026-01-02")
    c.start()
    assert timer.started and timer.ms == ANNOUNCEMENT_AUTO_INTERVAL_MS == 3600000
    assert len(workers) == 1 and workers[0].started
    assert workers[0].args[1] == "2026-01-02" and workers[0].args[2] is None and workers[0].args[3] is False
    assert announcement_run_active() is True
    workers[0].finish()
    assert announcement_run_active() is False and len(changed) == 1
    c._tick()
    assert len(workers) == 2
    workers[1].finish()
    c.start()
    assert len(workers) == 2, "start idempotent 不重复创建定时器"


def test_disabled_does_not_scrape_and_stop_cancels_running():
    c, timer, workers, _, cfg = _make(enabled=False)
    c.start()
    assert workers == [] and timer.started
    cfg.data["announcement.enabled"] = True
    c._tick()
    assert len(workers) == 1
    c.stop()
    assert timer.stopped and workers[0].stopped and not c.running
    assert announcement_run_active() is False


def test_manual_and_background_single_flight():
    c, _, workers, _, _ = _make()
    assert try_begin_announcement_run() is True, "模拟手动抓取持有租约"
    c._tick()
    assert workers == [], "后台看到租约被占直接跳过，不并发"
    end_announcement_run()
    c._tick()
    assert len(workers) == 1
    c._tick()
    assert len(workers) == 1, "同一后台 worker 未完成再次 tick 不重入"
    workers[0].finish()
    assert announcement_run_active() is False


def test_earlier_start_date_requests_one_backfill_past_checkpoint():
    c, _, workers, _, cfg = _make(since="2026-02-01")
    c.start()
    workers[0].finish()
    c.request_backfill("2025-12-01")
    assert len(workers) == 2 and workers[1].args[1] == "2025-12-01" and workers[1].args[3] is True
    workers[1].finish()
    c._tick()
    assert workers[2].args[1] == "2026-02-01" and workers[2].args[3] is False, "回填只一次，后续恢复普通增量"
    workers[2].finish()
