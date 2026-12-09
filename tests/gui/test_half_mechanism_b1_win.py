# tests/gui/test_half_mechanism_b1_win.py
"""B1 反例测试：Win 公告抓取守卫超时必须有 UI 终态（修复前会一直阻塞）。"""

from __future__ import annotations

import time
from types import SimpleNamespace

from pilotstd.i18n import _
from pilotstd.ui.workers.announce import AnnounceWorker


class _BlockingMgr:
    cfg = SimpleNamespace(get=lambda key, default=None: default)

    def announce_stream(self, **kwargs) -> None:
        time.sleep(5)


def test_announce_worker_times_out_and_reports_terminal(qapp) -> None:
    """抓取被网络阻塞时，worker 必须在守卫超时后返回并给出超时文案。"""
    worker = AnnounceWorker(_BlockingMgr())
    worker._timeout_seconds = lambda: 0.2  # type: ignore[method-assign]

    began = time.monotonic()
    worker.run()
    elapsed = time.monotonic() - began

    assert elapsed < 2.0, "worker.run() 未在守卫超时后返回（UI 会永久卡住）"
    assert worker._error == _("announcement_timeout")
