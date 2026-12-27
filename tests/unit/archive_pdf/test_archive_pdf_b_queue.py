"""归档后 B 异步队列测试：PENDING 入队、worker 消费、幂等、跳过、冲突与后台线程。"""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import pilotstd.archive_pdf.b_queue as b_queue
from pilotstd.archive_pdf.b_channel import index_pdf
from pilotstd.archive_pdf.b_extract import OcrLine
from pilotstd.archive_pdf.b_queue import (
    drain_pending_jobs,
    enqueue_archived_paths,
    pending_job_count,
)
from pilotstd.archive_pdf.b_search import search_local_pdf_text
from pilotstd.archive_pdf.b_worker import queue_worker_running, start_queue_worker, stop_queue_worker
from pilotstd.core.db import Database

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")
SCAN_FIXTURE = Path("tests/fixtures/compliance/policies/scan_policy_sample.pdf")


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "queue.db"))
    try:
        yield database
    finally:
        stop_queue_worker()
        database.close()


def _copy(tmp_path, source: Path, name: str) -> Path:
    target = tmp_path / name
    target.write_bytes(source.read_bytes())
    return target


def _ocr_ok(raw, page_no):
    return [OcrLine(f"队列页{page_no}", 0.99)]


def test_enqueue_then_drain_completes_pending_job(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "queued.pdf")
    before = source.read_bytes()
    summary = enqueue_archived_paths(db, [source], b_config, requested_by="unit")
    assert len(summary.created_job_ids) == 1 and not summary.existing_job_ids and not summary.errors
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (summary.created_job_ids[0],))
    assert job is not None
    assert job["status"] == "PENDING" and job["attempt_count"] == 0 and job["result_type"] is None
    assert pending_job_count(db) == 1
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt")["n"] == 0
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 0
    assert source.read_bytes() == before

    def no_ocr(_raw, _page_no):
        raise AssertionError("text layer should not call OCR")

    drained = drain_pending_jobs(db, ocr=no_ocr)
    assert drained.attempted == 1 and len(drained.results) == 1 and not drained.errors
    assert drained.results[0].status == "COMPLETED" and drained.remaining_pending == 0
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (job["job_id"],))
    assert job is not None and job["status"] == "COMPLETED" and job["attempt_count"] == 1
    assert job["last_attempt_id"] is not None
    assert search_local_pdf_text(db, "Article 1")
    assert source.read_bytes() == before


def test_enqueue_is_idempotent_for_pending_and_terminal_jobs(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "queued.pdf")
    first = enqueue_archived_paths(db, [source], b_config)
    second = enqueue_archived_paths(db, [source], b_config)
    assert first.created_job_ids == second.existing_job_ids and len(second.created_job_ids) == 0
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job")["n"] == 1
    drain_pending_jobs(db, ocr=_ocr_ok)
    third = enqueue_archived_paths(db, [source], b_config)
    assert third.created_job_ids == () and len(third.existing_job_ids) == 1
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job")["n"] == 1
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt")["n"] == 1


def test_drain_limit_processes_oldest_first(db, tmp_path, b_config) -> None:
    paths = [_copy(tmp_path, TEXT_FIXTURE, f"q{i}.pdf") for i in range(2)]
    enqueue_archived_paths(db, paths, b_config)
    times = iter(["2026-12-27T20:00:00+08:00", "2026-12-27T20:00:01+08:00", "2026-12-27T20:00:02+08:00"])
    first = drain_pending_jobs(db, limit=1, ocr=_ocr_ok, clock=lambda: next(times))
    assert first.attempted == 1 and len(first.results) == 1 and first.remaining_pending == 1
    second = drain_pending_jobs(db, limit=1, ocr=_ocr_ok, clock=lambda: "2026-12-27T20:00:03+08:00")
    assert second.attempted == 1 and second.remaining_pending == 0
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job WHERE status='COMPLETED'")["n"] == 2


def test_source_missing_after_enqueue_marks_pending_job_skipped(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "gone.pdf")
    enqueue_archived_paths(db, [source], b_config)
    source.unlink()
    summary = drain_pending_jobs(db, ocr=_ocr_ok)
    assert summary.attempted == 1 and summary.skipped_job_ids and not summary.errors
    assert summary.remaining_pending == 0
    job = db.fetchone("SELECT * FROM archive_pdf_job")
    assert job is not None
    assert (job["status"], job["result_type"], job["index_state"]) == ("SKIPPED", "NA", "NOT_NEEDED")
    assert job["skip_reason"] == "source_unavailable" and job["attempt_count"] == 0
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt")["n"] == 0


def test_lineage_conflict_after_enqueue_skips_without_attempt(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "changed.pdf")
    enqueue_archived_paths(db, [source], b_config)
    source.write_bytes(SCAN_FIXTURE.read_bytes())
    summary = drain_pending_jobs(db, ocr=_ocr_ok)
    assert summary.skipped_job_ids and summary.remaining_pending == 0
    job = db.fetchone("SELECT * FROM archive_pdf_job")
    assert job is not None and job["status"] == "SKIPPED" and job["skip_reason"] == "lineage_conflict"
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt")["n"] == 0


def test_enqueue_reports_conflict_without_creating_duplicate_job(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "already.pdf")
    assert index_pdf(db, source, b_config).status == "COMPLETED"
    source.write_bytes(SCAN_FIXTURE.read_bytes())
    summary = enqueue_archived_paths(db, [source], b_config)
    assert summary.created_job_ids == () and len(summary.errors) == 1
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job")["n"] == 1
    assert pending_job_count(db) == 0


def test_worker_thread_drains_queue_and_stops(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, SCAN_FIXTURE, "worker-scan.pdf")
    enqueue_archived_paths(db, [source], b_config)
    try:
        assert start_queue_worker(db, None, poll_interval=0.5, batch_size=1, ocr=_ocr_ok) is True
        deadline = time.monotonic() + 10.0
        job = None
        while time.monotonic() < deadline:
            job = db.fetchone("SELECT * FROM archive_pdf_job")
            if job is not None and job["status"] not in ("PENDING", "PROCESSING"):
                break
            time.sleep(0.1)
        assert job is not None and job["status"] == "COMPLETED"
        assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 2
        assert queue_worker_running() is True
    finally:
        stop_queue_worker()
    assert queue_worker_running() is False


def test_archive_hook_enqueues_only_moved_pdf_items(db, tmp_path) -> None:
    from pilotstd.manager.facade._archive_pdf_hook import enqueue_archived_pdfs

    pdf = _copy(tmp_path, TEXT_FIXTURE, "moved.pdf")
    docx = tmp_path / "mirrored.docx"
    docx.write_bytes(b"not a pdf")
    core = SimpleNamespace(cfg=None, db=db)
    result = {
        "items": [
            {"outcome": "moved", "to": str(pdf)},
            {"outcome": "moved", "to": str(docx)},
            {"outcome": "failed", "to": str(pdf)},
            {"outcome": "skipped_exists", "to": str(pdf)},
        ]
    }
    enqueue_archived_pdfs(core, result)
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job")["n"] == 1
    assert pending_job_count(db) == 1


def test_archive_hook_respects_disabled_queue(db, tmp_path) -> None:
    from pilotstd.manager.facade._archive_pdf_hook import enqueue_archived_pdfs

    class _Cfg:
        def get(self, key, default=None):
            return False if key == "archive_pdf.queue.enabled" else default

    pdf = _copy(tmp_path, TEXT_FIXTURE, "disabled.pdf")
    enqueue_archived_pdfs(SimpleNamespace(cfg=_Cfg(), db=db), {"items": [{"outcome": "moved", "to": str(pdf)}]})
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job")["n"] == 0


def test_unexpected_drain_error_keeps_pending_for_retry(db, tmp_path, b_config, monkeypatch) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "boom.pdf")
    enqueue_archived_paths(db, [source], b_config)

    def boom(*args, **kwargs):
        raise RuntimeError("transient db error")

    monkeypatch.setattr(b_queue, "index_pdf", boom)
    summary = drain_pending_jobs(db)
    assert summary.errors and summary.attempted == 1 and summary.remaining_pending == 1
    job = db.fetchone("SELECT * FROM archive_pdf_job")
    assert job is not None and job["status"] == "PENDING"
