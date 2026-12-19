"""#7 Web B：下载任务落 task_queue 与重启重试。"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

from pilotstd.download.engine import DownloadEngine
from pilotstd.download.models import DownloadStatus, DownloadTask


class _Db:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.executed = []

    def execute(self, sql, params=()):
        self.executed.append((sql, params))
        return type("_C", (), {"rowcount": 1})()

    def fetchall(self, sql, params=()):
        return self.rows


def _engine(db):
    return DownloadEngine([], MagicMock(), db=db)


def test_persist_task_writes_task_queue():
    db = _Db()
    engine = _engine(db)
    task = DownloadTask(
        standard_number="GB/T 1-2020",
        source_site="openstd_download",
        status=DownloadStatus.FAILED,
        error_message="boom",
    )
    engine._persist_task(task)
    sql, params = db.executed[0]
    assert "task_queue" in sql
    assert params[1] == "failed"
    payload = json.loads(params[6])
    assert payload["standard_number"] == "GB/T 1-2020"
    assert payload["error_message"] == "boom"


def test_retry_pending_rebuilds_and_calls_batch():
    payload = json.dumps(
        {
            "standard_number": "GB/T 2-2021",
            "source_site": "openstd_download",
            "retry_count": 1,
            "max_retries": 3,
        }
    )
    db = _Db([{"task_id": "download:x", "status": "failed", "result_json": payload, "error_log": "x"}])
    engine = _engine(db)
    engine.download_batch = MagicMock(return_value=([], MagicMock()))

    assert engine.retry_pending() == 1
    tasks = engine.download_batch.call_args[0][0]
    assert tasks[0].standard_number == "GB/T 2-2021"
    assert tasks[0].retry_count == 2
    assert tasks[0].max_retries == 3


def test_retry_pending_stops_at_max_retries():
    payload = json.dumps(
        {
            "standard_number": "GB/T 3-2022",
            "retry_count": 3,
            "max_retries": 3,
        }
    )
    db = _Db([{"task_id": "download:y", "status": "failed", "result_json": payload, "error_log": "x"}])
    engine = _engine(db)
    engine.download_batch = MagicMock()

    assert engine.retry_pending() == 0
    engine.download_batch.assert_not_called()


def test_retry_pending_lifecycle_callbacks_do_not_change_result():
    """OBS-02：重试有任务时回调 start/finish(统计)，返回条数与重试结果保持不变。"""
    from types import SimpleNamespace

    payload = json.dumps({"standard_number": "GB/T 9-2021", "retry_count": 0, "max_retries": 3})
    engine = _engine(_Db([{"task_id": "download:z", "status": "failed", "result_json": payload, "error_log": "x"}]))
    stats = SimpleNamespace(total=1, success=0, failed=1, errors=0, skipped_exists=0, skipped_adopted=0)
    engine.download_batch = MagicMock(return_value=([], stats))
    events = []
    assert engine.retry_pending(on_start=lambda n: events.append(("start", n)), on_finish=events.append) == 1
    assert events[0] == ("start", 1) and events[1] is stats


def test_retry_pending_exception_reports_failure_and_reraises():
    payload = json.dumps({"standard_number": "GB/T 10-2021", "retry_count": 0, "max_retries": 3})
    engine = _engine(_Db([{"task_id": "download:q", "status": "failed", "result_json": payload, "error_log": "x"}]))
    engine.download_batch = MagicMock(side_effect=RuntimeError("network down"))
    events = []
    try:
        engine.retry_pending(on_start=lambda n: events.append(("start", n)), on_finish=events.append)
        raise AssertionError("必须保留原异常")
    except RuntimeError as exc:
        assert "network down" in str(exc)
    assert events == [("start", 1), None]
