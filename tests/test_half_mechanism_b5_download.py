# tests/test_half_mechanism_b5_download.py
"""B5 反例测试：下载清理保留失败行 + 尝试历史台账。"""

from __future__ import annotations

import hashlib

from pilotstd.core.db import Database
from pilotstd.download.models import DownloadStatus, DownloadTask
from pilotstd.download.task_store import DownloadTaskStore
from pilotstd.task.queue import TaskQueue


def test_clear_finished_preserves_download_failures(tmp_path, monkeypatch) -> None:
    """“清除已完成”不得删掉下载失败行（失败列表/手动重试读同一张表）。"""
    path = str(tmp_path / "b5_clear.db")
    db = Database(path)
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: path)
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: path)
    queue = TaskQueue(db)
    db.execute(
        "INSERT INTO task_queue (task_id, task_type, status, total_items, completed_items,"
        " failed_items, created_at, updated_at, result_json, error_log)"
        " VALUES ('scan-done','scan','completed',1,1,0,'2026-12-09','2026-12-09','','')"
    )
    DownloadTaskStore(db).persist(
        DownloadTask(
            standard_number="GB/T 5555-2026",
            source_site="std_gov",
            status=DownloadStatus.FAILED,
            error_message="connection refused",
            reason_code="network",
        )
    )

    deleted = queue.clear_finished()

    failed = db.fetchone("SELECT COUNT(*) c FROM task_queue WHERE task_type='download' AND status='failed'")
    done = db.fetchone("SELECT COUNT(*) c FROM task_queue WHERE task_id='scan-done'")
    audit = db.fetchone("SELECT detail FROM audit_logs WHERE action='TASK_QUEUE_CLEAR'")
    assert deleted == 1
    assert failed["c"] == 1
    assert done["c"] == 0
    assert audit is not None and '"preserved_download_failures": 1' in audit["detail"]
    db.close_all()


def test_download_attempts_keep_retry_history(tmp_path) -> None:
    """同一 task_id 的多次失败尝试必须可追溯，不被 upsert 覆盖。"""
    db = Database(str(tmp_path / "b5_attempts.db"))
    store = DownloadTaskStore(db)
    first = DownloadTask(
        standard_number="GB/T 6666-2026",
        source_site="std_gov",
        status=DownloadStatus.FAILED,
        error_message="connection refused",
        reason_code="network",
    )
    store.persist(first)
    first.reason_code = "timeout"
    first.error_message = "timed out"
    store.persist(first)

    attempts = store.load_attempts(
        "download:"
        + hashlib.sha1(b"std_gov|GB/T 6666-2026", usedforsecurity=False).hexdigest()[:16]
    )

    assert len(attempts) == 2
    assert {row["reason_code"] for row in attempts} == {"network", "timeout"}
    db.close_all()
