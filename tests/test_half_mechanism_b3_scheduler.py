# tests/test_half_mechanism_b3_scheduler.py
"""B3 反例测试：调度器跳过落历史 + Win 任务原因码/清理审计。"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from pilotstd.core import task_history
from pilotstd.core.db import Database
from pilotstd.task.models import TaskStatus, TaskType
from pilotstd.task.queue import TaskQueue


@pytest.fixture()
def db(tmp_path):
    database = Database(str(tmp_path / "b3_sched.db"))
    task_history._set_db_override(database)
    yield database
    task_history._set_db_override(None)
    database.close_all()


def test_scheduler_overlap_event_writes_skipped_history(db: Database) -> None:
    """APScheduler 重叠触发必须落 skipped + reason_code=overlap（HM-05）。"""
    from apscheduler.events import EVENT_JOB_MAX_INSTANCES

    from docker.scheduler_events import _scheduler_skip_listener

    _scheduler_skip_listener(SimpleNamespace(job_id="probe_job", code=EVENT_JOB_MAX_INSTANCES))

    row = db.fetchone(
        "SELECT status, reason_code, trigger FROM task_execution_history WHERE task_name='probe_job'"
    )
    assert row is not None
    assert row["status"] == "skipped"
    assert row["reason_code"] == "overlap"
    assert row["trigger"] == "cron"


def test_scheduler_missed_event_writes_skipped_history(db: Database) -> None:
    """APScheduler 错过触发必须落 skipped + reason_code=missed。"""
    from apscheduler.events import EVENT_JOB_MISSED

    from docker.scheduler_events import _scheduler_skip_listener

    _scheduler_skip_listener(SimpleNamespace(job_id="probe_missed", code=EVENT_JOB_MISSED))

    row = db.fetchone(
        "SELECT status, reason_code FROM task_execution_history WHERE task_name='probe_missed'"
    )
    assert row is not None
    assert row["status"] == "skipped"
    assert row["reason_code"] == "missed"


def test_task_queue_timeout_has_reason_and_clear_writes_audit(db: Database, monkeypatch) -> None:
    """Win 任务超时行带 reason_code=timeout；清理批量删除写审计（HM-06）。"""
    path = db.path
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: path)
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: path)

    queue = TaskQueue(db, task_timeout=1)

    def _slow(task):
        time.sleep(3)
        task.status = TaskStatus.COMPLETED
        return task

    queue.register_handler(TaskType.SCAN, _slow)
    task = queue.enqueue(TaskType.SCAN, total_items=1)
    queue.start(task)
    time.sleep(2.0)

    row = db.fetchone("SELECT status, reason_code FROM task_queue WHERE task_id=?", (task.task_id,))
    assert row["status"] == "failed"
    assert row["reason_code"] == "timeout"

    deleted = queue.clear_finished()

    audit = db.fetchone("SELECT action, detail FROM audit_logs WHERE action='TASK_QUEUE_CLEAR'")
    assert deleted >= 1
    assert audit is not None
    assert '"deleted"' in audit["detail"]


def test_task_history_cleanup_writes_audit(db: Database, monkeypatch) -> None:
    """task_execution_history 30 天清理硬删必须留审计（HM-06/调度 core Q3）。"""
    path = db.path
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: path)
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: path)
    db.execute(
        "INSERT INTO task_execution_history (task_name, status, started_at, finished_at)"
        " VALUES ('old_task','success','2020-01-01T00:00:00+00:00','2020-01-01T00:00:00+00:00')"
    )
    task_history._write_count = 9

    task_history._cleanup_if_needed(db)

    assert db.fetchone("SELECT COUNT(*) c FROM task_execution_history WHERE task_name='old_task'")["c"] == 0
    audit = db.fetchone("SELECT detail FROM audit_logs WHERE action='TASK_HISTORY_CLEANUP'")
    assert audit is not None
    assert '"deleted_expired": 1' in audit["detail"]
