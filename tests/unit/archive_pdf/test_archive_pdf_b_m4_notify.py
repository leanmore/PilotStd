"""M4 队列可靠性：复用 archive_failed 的载荷、触发条件、容错与既有构建器兼容。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pilotstd.archive_pdf.b_channel import index_pdf
from pilotstd.archive_pdf.b_extract import OcrLine
from pilotstd.archive_pdf.b_notify import (
    EVENT_ARCHIVE_FAILED,
    _standard_number_for_job,
    build_archive_failed_payload,
    notify_terminal_job,
)
from pilotstd.archive_pdf.b_repository import get_job
from pilotstd.archive_pdf.b_worker import stop_queue_worker
from pilotstd.core.db import Database
from pilotstd.core.notification._builders_task_results import _build_archive_failed_message
from pilotstd.core.notification.event_spec_data import EVENT_SPECS

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")
T0 = "2026-12-28T10:00:00+08:00"
JOB_ID = "01M4JOB0000000000000000001"


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "m4-notify.db"))
    try:
        yield database
    finally:
        stop_queue_worker()
        database.close()


def _ocr_ok(raw, page_no):
    return [OcrLine(f"扫描页{page_no}内容", 0.99)]


def _recorder():
    events: list[tuple[str, dict]] = []

    def notify(event: str, data: dict) -> None:
        events.append((event, data))

    return events, notify


def _job(status: str, **extra):
    base = {"job_id": JOB_ID, "status": status, "failure_code": None, "failure_kind": None,
            "attempt_count": 1, "finished_at": T0, "updated_at": T0}
    base.update(extra)
    return base


def test_payload_contains_required_metadata_and_only_existing_keys() -> None:
    """载荷只用 archive_failed 已登记键，且含任务标识/状态/原因/时间。"""
    allowed = {s.key: s.payload_keys for s in EVENT_SPECS}[EVENT_ARCHIVE_FAILED]
    partial = build_archive_failed_payload(_job("PARTIAL"), standard_number="GB/T 9019-2015")
    assert partial == {
        "count": 1,
        "error": f"job={JOB_ID}; state=PARTIAL; reason=partial_pages_failed; at={T0}",
        "standard_number": "GB/T 9019-2015",
    }
    assert set(partial) <= allowed
    failed = build_archive_failed_payload(_job("FAILED", failure_code="ocr_engine_error"), now="x")
    assert failed["error"] == f"job={JOB_ID}; state=FAILED; reason=ocr_engine_error; at={T0}"
    assert set(failed) <= allowed
    assert build_archive_failed_payload(
        _job("FAILED", failure_code="lease_expired", finished_at=None, updated_at=None), now="N"
    )[
        "error"
    ].endswith("at=N")


def test_notify_only_for_partial_or_final_failed_and_errors_do_not_escape() -> None:
    """仅 PARTIAL/最终 FAILED 触发；中间失败/成功/跳过不触发；发送异常不抛出。"""
    events, notify = _recorder()
    assert notify_terminal_job(None, _job("PARTIAL"), notify) is True
    assert (
        notify_terminal_job(None, _job("FAILED", failure_kind="PERMANENT", failure_code="pdf_parse_error"), notify)
        is True
    )
    assert (
        notify_terminal_job(
            None, _job("FAILED", failure_kind="RETRYABLE", attempt_count=3, failure_code="ocr_engine_error"), notify
        )
        is False
    )
    assert (
        notify_terminal_job(
            None, _job("FAILED", failure_kind="RETRYABLE", attempt_count=4, failure_code="ocr_engine_error"), notify
        )
        is True
    )
    assert notify_terminal_job(None, _job("COMPLETED"), notify) is False
    assert notify_terminal_job(None, _job("SKIPPED"), notify) is False
    assert [e for e, _ in events] == [EVENT_ARCHIVE_FAILED, EVENT_ARCHIVE_FAILED, EVENT_ARCHIVE_FAILED]
    assert all("state=" in d["error"] and "job=" in d["error"] for _, d in events)

    def boom(event, data):
        raise RuntimeError("notify boom")

    assert notify_terminal_job(None, _job("PARTIAL"), boom) is False
    assert notify_terminal_job(None, _job("FAILED", failure_kind="PERMANENT", attempt_count=1), boom) is False


def test_standard_number_lookup_and_existing_builder_renders_payload(db, tmp_path, b_config) -> None:
    """从 file_index 取标准号；既有 archive_failed 构建器可渲染新载荷（无新事件/结构）。"""
    source = tmp_path / "notify.pdf"
    source.write_bytes(TEXT_FIXTURE.read_bytes())
    result = index_pdf(db, source, b_config, ocr=_ocr_ok, clock=lambda: T0)
    job = get_job(db, result.job_id)
    assert job is not None
    assert _standard_number_for_job(db, job) == ""
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, status, "
        "scanned_at, file_status) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (str(source), "GB/T", 9019, 2015, -1, "压力容器公称直径", "现行", T0, "active"),
    )
    assert _standard_number_for_job(db, job) == "GB/T 9019-2015"

    payload = build_archive_failed_payload({**job, "status": "PARTIAL", "failure_code": None},
                                           standard_number=_standard_number_for_job(db, job))
    message = _build_archive_failed_message(payload)
    assert message.event_type == "archive_failed" and message.level == "error"
    texts = "\n".join(str(getattr(block, "text", "")) for block in message.blocks)
    assert f"job={job['job_id']}" in texts and "state=PARTIAL" in texts and "GB/T 9019-2015" in texts
    assert message.title  # 文案由既有通知构建器/i18n 负责
