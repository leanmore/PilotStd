"""M4 队列可靠性：重试策略、自动重试、终态通知与耗尽门禁。"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from pilotstd.archive_pdf.b_channel import index_pdf
from pilotstd.archive_pdf.b_extract import OcrLine
from pilotstd.archive_pdf.b_queue import drain_pending_jobs, enqueue_archived_paths, pending_job_count
from pilotstd.archive_pdf.b_retry import (
    MAX_ATTEMPTS,
    is_auto_retry_candidate,
    is_final_failure,
    is_retry_exhausted,
    retry_delay_seconds,
    retry_due_at,
    should_notify_terminal,
)
from pilotstd.archive_pdf.b_worker import stop_queue_worker
from pilotstd.core.db import Database

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")
SCAN_FIXTURE = Path("tests/fixtures/compliance/policies/scan_policy_sample.pdf")
T0 = "2026-12-28T10:00:00+08:00"


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "m4-retry.db"))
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
    return [OcrLine(f"扫描页{page_no}内容", 0.99)]


def _ocr_raises(raw, page_no):
    raise RuntimeError("engine boom")


def _ts(seconds: int) -> str:
    return (datetime.fromisoformat(T0) + timedelta(seconds=seconds)).isoformat(timespec="seconds")


def _recorder():
    events: list[tuple[str, dict]] = []

    def notify(event: str, data: dict) -> None:
        events.append((event, data))

    return events, notify


def test_retry_policy_delays_due_and_terminal_rules() -> None:
    """重试间隔 30/60/120、总尝试 4 次、到期判定与终态通知条件。"""
    assert MAX_ATTEMPTS == 4
    assert [retry_delay_seconds(n) for n in (1, 2, 3)] == [30, 60, 120]
    assert retry_delay_seconds(4) is None and retry_delay_seconds(0) is None and retry_delay_seconds("x") is None
    assert is_retry_exhausted(3) is False and is_retry_exhausted(4) is True
    assert retry_due_at(T0, 1).isoformat() == _ts(30)
    assert retry_due_at(T0, 2).isoformat() == _ts(60)
    assert retry_due_at(T0, 3).isoformat() == _ts(120)
    assert retry_due_at(T0, 4) is None and retry_due_at("bad", 1) is None

    failed = {"status": "FAILED", "failure_kind": "RETRYABLE", "attempt_count": 1, "finished_at": T0}
    assert is_auto_retry_candidate(failed, _ts(29)) is False
    assert is_auto_retry_candidate(failed, _ts(30)) is True
    assert is_auto_retry_candidate({**failed, "attempt_count": 4}, _ts(999)) is False
    assert is_auto_retry_candidate({**failed, "failure_kind": "PERMANENT"}, _ts(999)) is False
    assert is_auto_retry_candidate({**failed, "status": "PARTIAL"}, _ts(999)) is False
    assert is_auto_retry_candidate({**failed, "finished_at": "bad"}, _ts(999)) is False

    assert is_final_failure({"status": "FAILED", "failure_kind": "PERMANENT", "attempt_count": 1}) is True
    assert is_final_failure({"status": "FAILED", "failure_kind": "RETRYABLE", "attempt_count": 3}) is False
    assert is_final_failure({"status": "FAILED", "failure_kind": "RETRYABLE", "attempt_count": 4}) is True
    assert is_final_failure({"status": "PARTIAL"}) is False
    assert should_notify_terminal({"status": "PARTIAL"}) is True
    assert should_notify_terminal({"status": "FAILED", "failure_kind": "RETRYABLE", "attempt_count": 1}) is False
    assert should_notify_terminal({"status": "FAILED", "failure_kind": "PERMANENT", "attempt_count": 1}) is True
    assert should_notify_terminal({"status": "COMPLETED"}) is False
    assert should_notify_terminal({"status": "SKIPPED"}) is False


def test_auto_retry_waits_due_then_stops_after_four_and_notifies(db, tmp_path, b_config) -> None:
    """真实失败：第 1/2/3 次按 30/60/120s 到期重试；第 4 次最终失败并只通知一次。"""
    source = _copy(tmp_path, SCAN_FIXTURE, "retry-scan.pdf")
    summary = enqueue_archived_paths(db, [source], b_config, clock=lambda: T0)
    job_id = summary.created_job_ids[0]
    events, notify = _recorder()

    def drain(at: str, ocr):
        return drain_pending_jobs(
            db,
            ocr=ocr,
            limit=5,
            clock=lambda: at,
            retry_now=lambda: at,
            notifier=notify,
        )

    first = drain(T0, _ocr_raises)
    assert first.attempted == 1 and not first.errors and first.notified_job_ids == ()
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (job_id,))
    assert job is not None and (job["status"], job["failure_kind"], job["attempt_count"]) == ("FAILED", "RETRYABLE", 1)
    assert job["finished_at"] == T0
    assert len(events) == 0

    # 29s 尚未到期：不领取、不新增尝试、不通知。
    early = drain(_ts(29), _ocr_raises)
    assert early.attempted == 0 and early.errors == () and len(events) == 0
    row = db.fetchone("SELECT attempt_count, status FROM archive_pdf_job WHERE job_id=?", (job_id,))
    assert row["attempt_count"] == 1

    second = drain(_ts(30), _ocr_raises)
    assert second.attempted == 1 and second.results[0].status == "FAILED"
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (job_id,))
    assert job["attempt_count"] == 2 and job["finished_at"] == _ts(30) and len(events) == 0

    assert drain(_ts(89), _ocr_raises).attempted == 0
    third = drain(_ts(90), _ocr_raises)
    assert third.attempted == 1 and third.results[0].status == "FAILED"
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (job_id,))
    assert job["attempt_count"] == 3 and job["finished_at"] == _ts(90) and len(events) == 0

    assert drain(_ts(209), _ocr_raises).attempted == 0
    fourth = drain(_ts(210), _ocr_raises)
    assert fourth.attempted == 1 and fourth.results[0].status == "FAILED"
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (job_id,))
    assert job is not None
    assert (job["status"], job["result_type"], job["index_state"], job["attempt_count"]) == (
        "FAILED", "NA", "FAILED", 4
    )
    assert len(events) == 1
    event, payload = events[0]
    assert event == "archive_failed" and payload["count"] == 1
    assert set(payload) <= {"count", "error", "standard_number", "failed_items"}
    assert f"job={job_id}" in payload["error"] and "state=FAILED" in payload["error"]
    assert "reason=ocr_engine_error" in payload["error"] and f"at={_ts(210)}" in payload["error"]
    assert fourth.notified_job_ids == (job_id,)

    # 第 4 次后不再自动重试；直接调用 index_pdf 也被耗尽门禁拒绝复活。
    after = drain(_ts(999), _ocr_ok)
    assert after.attempted == 0 and len(events) == 1
    direct = index_pdf(db, source, b_config, ocr=_ocr_ok, clock=lambda: _ts(1000))
    assert direct.reused is True and direct.status == "FAILED" and direct.attempt_id is not None
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt WHERE job_id=?", (job_id,))["n"] == 4
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 0
    assert pending_job_count(db) == 0


def test_auto_retry_success_after_one_retry_without_terminal_notification(db, tmp_path, b_config) -> None:
    """可重试失败后第 2 次成功：无最终失败通知、2 个尝试、索引写入。"""
    source = _copy(tmp_path, SCAN_FIXTURE, "retry-ok.pdf")
    job_id = enqueue_archived_paths(db, [source], b_config, clock=lambda: T0).created_job_ids[0]
    events, notify = _recorder()
    first = drain_pending_jobs(db, ocr=_ocr_raises, clock=lambda: T0, retry_now=lambda: T0, notifier=notify)
    assert first.results[0].status == "FAILED" and len(events) == 0
    second = drain_pending_jobs(
        db, ocr=_ocr_ok, clock=lambda: _ts(30), retry_now=lambda: _ts(30), notifier=notify
    )
    assert second.attempted == 1 and second.results[0].status == "COMPLETED"
    assert second.retried_job_ids == (job_id,) and second.notified_job_ids == () and len(events) == 0
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (job_id,))
    assert (job["status"], job["result_type"], job["index_state"], job["attempt_count"]) == (
        "COMPLETED", "B", "INDEXED", 2
    )
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 2


def test_partial_is_not_auto_retried_but_notifies(db, tmp_path, b_config_factory) -> None:
    """PARTIAL 不自动重试、保持状态，但按终态通知一次（标题“归档失败”为已知折中）。"""
    config = b_config_factory(ocr_max_pages=1)
    source = _copy(tmp_path, SCAN_FIXTURE, "partial-scan.pdf")
    job_id = enqueue_archived_paths(db, [source], config, clock=lambda: T0).created_job_ids[0]
    events, notify = _recorder()
    first = drain_pending_jobs(db, ocr=_ocr_ok, clock=lambda: T0, retry_now=lambda: T0, notifier=notify)
    assert first.attempted == 1
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (job_id,))
    assert (job["status"], job["result_type"], job["index_state"], job["attempt_count"]) == (
        "PARTIAL", "B", "PARTIALLY_INDEXED", 1
    )
    assert len(events) == 1 and events[0][0] == "archive_failed"
    assert "state=PARTIAL" in events[0][1]["error"] and "reason=partial_pages_failed" in events[0][1]["error"]
    assert first.notified_job_ids == (job_id,)

    later = drain_pending_jobs(db, ocr=_ocr_ok, clock=lambda: _ts(10000), retry_now=lambda: _ts(10000), notifier=notify)
    assert later.attempted == 0 and len(events) == 1
    job = db.fetchone("SELECT status, attempt_count FROM archive_pdf_job WHERE job_id=?", (job_id,))
    assert (job["status"], job["attempt_count"]) == ("PARTIAL", 1)


def test_permanent_failure_notifies_once_and_never_auto_retries(db, tmp_path, b_config) -> None:
    """永久失败立即通知一次，不进入自动重试。"""
    source = tmp_path / "broken.pdf"
    source.write_bytes(b"this is not a pdf")
    job_id = enqueue_archived_paths(db, [source], b_config, clock=lambda: T0).created_job_ids[0]
    events, notify = _recorder()
    first = drain_pending_jobs(db, clock=lambda: T0, retry_now=lambda: T0, notifier=notify)
    assert first.attempted == 1 and first.errors == ()
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (job_id,))
    assert job is not None and (job["status"], job["failure_kind"], job["attempt_count"]) == ("FAILED", "PERMANENT", 1)
    assert first.results[0].failure_code == "pdf_parse_error"
    assert len(events) == 1 and "state=FAILED" in events[0][1]["error"]
    assert "reason=pdf_parse_error" in events[0][1]["error"]

    again = drain_pending_jobs(db, clock=lambda: _ts(9999), retry_now=lambda: _ts(9999), notifier=notify)
    assert again.attempted == 0 and len(events) == 1
    direct = index_pdf(db, source, b_config, clock=lambda: _ts(10000))
    assert direct.reused is True and direct.status == "FAILED"
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt WHERE job_id=?", (job_id,))["n"] == 1


def test_notifier_failure_does_not_change_job_state_or_break_drain(db, tmp_path, b_config) -> None:
    """通知发送异常只留痕：任务终态不变、drain 仍正常返回、无 errors。"""
    source = tmp_path / "broken-notify.pdf"
    source.write_bytes(b"not a pdf either")

    def bad_notify(event: str, data: dict) -> None:
        raise RuntimeError("notify boom")

    job_id = enqueue_archived_paths(db, [source], b_config, clock=lambda: T0).created_job_ids[0]
    summary = drain_pending_jobs(db, clock=lambda: T0, retry_now=lambda: T0, notifier=bad_notify)
    assert summary.attempted == 1 and summary.errors == () and summary.notified_job_ids == ()
    job = db.fetchone("SELECT status, failure_kind, failure_code FROM archive_pdf_job WHERE job_id=?", (job_id,))
    assert (job["status"], job["failure_kind"], job["failure_code"]) == ("FAILED", "PERMANENT", "pdf_parse_error")


def test_success_and_skipped_emit_no_notification(db, tmp_path, b_config) -> None:
    """正常成功与源缺失跳过不触发 PARTIAL/最终 FAILED 通知。"""
    events, notify = _recorder()
    good = _copy(tmp_path, TEXT_FIXTURE, "good.pdf")
    enqueue_archived_paths(db, [good], b_config, clock=lambda: T0)
    summary = drain_pending_jobs(db, ocr=_ocr_ok, clock=lambda: T0, retry_now=lambda: T0, notifier=notify)
    assert summary.results[0].status == "COMPLETED" and len(events) == 0

    gone = _copy(tmp_path, TEXT_FIXTURE, "gone.pdf")
    enqueue_archived_paths(db, [gone], b_config, clock=lambda: _ts(1))
    gone.unlink()
    skipped = drain_pending_jobs(db, ocr=_ocr_ok, clock=lambda: _ts(2), retry_now=lambda: _ts(2), notifier=notify)
    assert skipped.skipped_job_ids and not skipped.errors and len(events) == 0
    job = db.fetchone("SELECT * FROM archive_pdf_job ORDER BY created_at DESC LIMIT 1")
    assert job["status"] == "SKIPPED" and job["skip_reason"] == "source_unavailable"
