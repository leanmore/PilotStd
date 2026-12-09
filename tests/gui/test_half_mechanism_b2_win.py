# tests/gui/test_half_mechanism_b2_win.py
"""B2 反例测试：Win 归档守卫超时必须有 UI 终态（归档链 Win Q4）。"""

from __future__ import annotations

import time
from types import SimpleNamespace

from pilotstd.i18n import _
from pilotstd.ui.workers.archive import ArchiveWorker


class _BlockingMgr:
    cfg = SimpleNamespace(get=lambda key, default=None: default)

    def archive_standards(self, *args, **kwargs) -> None:
        time.sleep(5)


def test_archive_worker_times_out_and_reports_terminal(qapp, tmp_path) -> None:
    """归档被慢盘阻塞时，worker 必须在守卫超时后返回并给出超时文案。"""
    worker = ArchiveWorker(_BlockingMgr(), [], str(tmp_path))
    worker._timeout_seconds = lambda: 0.2  # type: ignore[method-assign]
    errors: list[str] = []
    worker.error.connect(errors.append)

    began = time.monotonic()
    worker.run()
    elapsed = time.monotonic() - began

    assert elapsed < 2.0, "worker.run() 未在守卫超时后返回（UI 会永久卡住）"
    assert errors == [_("worker.archive_timeout")]
