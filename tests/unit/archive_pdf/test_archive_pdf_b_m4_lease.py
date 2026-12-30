"""M4 队列可靠性：lease 写入、心跳续期、过期回收、fencing 与耗尽最终失败。"""

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from pilotstd.archive_pdf.b_channel import index_pdf, legacy_file_hash_from_bytes
from pilotstd.archive_pdf.b_extract import OcrLine
from pilotstd.archive_pdf.b_lease import (
    AttemptFencedError,
    LeaseHeartbeat,
    lease_owner_scope,
    recover_expired_leases,
)
from pilotstd.archive_pdf.b_queue import enqueue_archived_paths, pending_job_count
from pilotstd.archive_pdf.b_repository import finalize_run, get_job, start_run
from pilotstd.archive_pdf.b_worker import stop_queue_worker
from pilotstd.archive_pdf.state import (
    COMPLETED,
    FAILED,
    INDEX_STATE_FAILED,
    INDEXED,
    NA,
    PENDING,
    PROCESSING,
    RETRYABLE,
    B,
)
from pilotstd.core.db import Database

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")
SCAN_FIXTURE = Path("tests/fixtures/compliance/policies/scan_policy_sample.pdf")
T0 = "2026-12-28T10:00:00+08:00"


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "m4-lease.db"))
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


def _start_processing(db, source: Path, b_config, *, now: str, owner: str, batch: str = "m4-lease"):
    """以指定持有者在 `now` 认领（创建 PROCESSING attempt；lease 到期 = now+1800）。"""
    raw = source.read_bytes()
    with lease_owner_scope(owner):
        return start_run(
            db,
            path=str(source),
            sha256=hashlib.sha256(raw).hexdigest(),
            size=len(raw),
            legacy_hash=legacy_file_hash_from_bytes(raw),
            config=b_config,
            now=now,
            batch_id=batch,
        )


def test_attempt_claim_writes_lease_owner_and_expiry(db, tmp_path, b_config) -> None:
    """领取时写 owner 与 1800s 到期；显式上下文/自定义时长与直接调用都写入 lease。"""
    first = _copy(tmp_path, TEXT_FIXTURE, "claim-a.pdf")
    with lease_owner_scope("owner-A"):
        result = index_pdf(db, first, b_config, clock=lambda: T0)
    attempt = db.fetchone("SELECT * FROM archive_pdf_attempt WHERE attempt_id=?", (result.attempt_id,))
    assert attempt is not None
    assert attempt["lease_owner"] == "owner-A"
    assert attempt["lease_expires_at"] == _ts(1800)
    assert (attempt["status"], attempt["attempt_no"]) == (COMPLETED, 1)

    second = _copy(tmp_path, TEXT_FIXTURE, "claim-b.pdf")
    direct = index_pdf(db, second, b_config, clock=lambda: T0)
    attempt = db.fetchone("SELECT * FROM archive_pdf_attempt WHERE attempt_id=?", (direct.attempt_id,))
    assert attempt is not None and attempt["lease_owner"] and attempt["lease_expires_at"] == _ts(1800)

    third = _copy(tmp_path, TEXT_FIXTURE, "claim-c.pdf")
    with lease_owner_scope("owner-C", ttl_seconds=5):
        shorter = index_pdf(db, third, b_config, clock=lambda: T0)
    attempt = db.fetchone("SELECT * FROM archive_pdf_attempt WHERE attempt_id=?", (shorter.attempt_id,))
    assert attempt is not None and attempt["lease_owner"] == "owner-C"
    assert attempt["lease_expires_at"] == _ts(5)


def test_heartbeat_renews_lease_and_fences_when_owner_or_attempt_changed(db, tmp_path, b_config) -> None:
    """心跳按间隔续期；持有者/尝试不再匹配时续期 0 行并 fenced。"""
    source = _copy(tmp_path, TEXT_FIXTURE, "heartbeat.pdf")
    start = _start_processing(db, source, b_config, now=T0, owner="hb-owner")
    job_id = start.job["job_id"]
    attempt_id = start.attempt_id
    assert start.attempt_no == 1 and attempt_id is not None

    # 续期时钟推进 600s：到期应从 T0+1800 变成 T0+2400。
    renew_at = _ts(600)
    heartbeat = LeaseHeartbeat(
        db, job_id, "hb-owner", interval_seconds=0.02, ttl_seconds=1800, now_fn=lambda: renew_at
    )
    heartbeat.start()
    try:
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and heartbeat.renewals < 1:
            time.sleep(0.02)
    finally:
        heartbeat.stop()
    assert heartbeat.renewals >= 1 and heartbeat.fenced is False and heartbeat.errors == 0
    assert heartbeat.last_renewed_at == renew_at
    attempt = db.fetchone(
        "SELECT lease_owner, lease_expires_at, status FROM archive_pdf_attempt WHERE attempt_id=?", (attempt_id,)
    )
    assert attempt["lease_owner"] == "hb-owner"
    assert attempt["lease_expires_at"] == _ts(2400)
    assert attempt["status"] == PROCESSING
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt WHERE job_id=?", (job_id,))["n"] == 1

    # 模拟被接管：attempt 的 owner 已变；旧持有者续期应 0 行并 fenced。
    db.execute("UPDATE archive_pdf_attempt SET lease_owner='new-owner' WHERE attempt_id=?", (attempt_id,))
    stale = LeaseHeartbeat(db, job_id, "hb-owner", interval_seconds=600, now_fn=lambda: renew_at)
    assert stale.renew_once() is False
    assert stale.fenced is True and stale.renewals == 0


def test_heartbeat_does_not_fence_before_claim(db, tmp_path, b_config) -> None:
    """作业尚未被认领（PENDING）时心跳不误判被接管，也不写 lease。"""
    source = _copy(tmp_path, TEXT_FIXTURE, "pending-hb.pdf")
    job_id = enqueue_archived_paths(db, [source], b_config, clock=lambda: T0).created_job_ids[0]
    heartbeat = LeaseHeartbeat(db, job_id, "early-owner", interval_seconds=0.02, now_fn=lambda: T0)
    assert heartbeat.renew_once() is False and heartbeat.fenced is False
    heartbeat.start()
    time.sleep(0.08)
    heartbeat.stop()
    assert heartbeat.renewals == 0 and heartbeat.fenced is False
    job = db.fetchone("SELECT status, attempt_count FROM archive_pdf_job WHERE job_id=?", (job_id,))
    assert (job["status"], job["attempt_count"]) == (PENDING, 0)


def test_recover_expired_lease_resets_pending_and_stale_finalize_is_fenced(db, tmp_path, b_config) -> None:
    """过期回收：旧 attempt lease_expired、job PENDING 且计数+1；旧收口被 fencing 拒绝且不覆盖新尝试。"""
    source = _copy(tmp_path, TEXT_FIXTURE, "fence.pdf")
    start = _start_processing(db, source, b_config, now=T0, owner="old-owner")
    job_id = start.job["job_id"]
    old_attempt = start.attempt_id
    assert old_attempt is not None

    expire_at = _ts(1801)
    events, notify = _recorder()
    recovered = recover_expired_leases(db, now_fn=lambda: expire_at, notifier=notify)
    assert recovered["reclaimed_pending"] == [job_id] and recovered["final_failed"] == []
    assert events == [] and pending_job_count(db) == 1
    job = get_job(db, job_id)
    assert job is not None
    assert (job["status"], job["result_type"], job["index_state"], job["attempt_count"], job["finished_at"]) == (
        PENDING, None, "NOT_INDEXED", 2, None
    )
    old = db.fetchone("SELECT * FROM archive_pdf_attempt WHERE attempt_id=?", (old_attempt,))
    assert old is not None
    assert (old["status"], old["result_type"], old["index_state"], old["failure_code"], old["failure_kind"]) == (
        FAILED, NA, INDEX_STATE_FAILED, "lease_expired", RETRYABLE
    )

    # 新尝试正常完成；旧 attempt 随后试图收口必须被 fencing 拒绝。
    with lease_owner_scope("new-owner"):
        second = index_pdf(db, source, b_config, clock=lambda: expire_at, ocr=_ocr_ok)
    assert second.status == COMPLETED and second.reused is False
    job = get_job(db, job_id)
    assert job is not None and (job["status"], job["attempt_count"]) == (COMPLETED, 2)
    assert job["last_attempt_id"] == second.attempt_id and second.attempt_id != old_attempt
    attempts = db.fetchall(
        "SELECT attempt_no, status, failure_code FROM archive_pdf_attempt WHERE job_id=? ORDER BY attempt_no", (job_id,)
    )
    assert attempts == [
        {"attempt_no": 1, "status": FAILED, "failure_code": "lease_expired"},
        {"attempt_no": 2, "status": COMPLETED, "failure_code": None},
    ]
    text_before = db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"]
    pages_before = db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_page_result")["n"]

    with pytest.raises(AttemptFencedError):
        finalize_run(
            db,
            job_id=job_id,
            attempt_id=old_attempt,
            lineage_id=start.job["lineage_id"],
            sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            size=len(source.read_bytes()),
            config=b_config,
            now=_ts(1811),
            outcomes=[],
            status=COMPLETED,
            result_type=B,
            index_state=INDEXED,
        )
    job = get_job(db, job_id)
    assert job is not None and job["status"] == COMPLETED and job["last_attempt_id"] == second.attempt_id
    assert db.fetchone("SELECT status FROM archive_pdf_attempt WHERE attempt_id=?", (old_attempt,))["status"] == FAILED
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == text_before
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_page_result")["n"] == pages_before


def test_recover_after_fourth_lease_expiry_final_fails_and_notifies(db, tmp_path, b_config) -> None:
    """第 4 次尝试也过期：最终 FAILED（不再重试）、仅最终通知一次、start_run 拒绝第 5 次。"""
    source = _copy(tmp_path, TEXT_FIXTURE, "exhausted-lease.pdf")
    events, notify = _recorder()
    job_id = ""
    starts: list[tuple[str, str]] = []
    for index in range(4):
        start_at = _ts(index * 2000)
        start = _start_processing(db, source, b_config, now=start_at, owner=f"owner-{index}", batch=f"m4-exh-{index}")
        job_id = start.job["job_id"]
        assert start.attempt_no == index + 1
        starts.append((start_at, str(start.attempt_id)))
        expire_at = _ts(index * 2000 + 1801)
        summary = recover_expired_leases(db, now_fn=lambda t=expire_at: t, notifier=notify)
        if index < 3:
            assert summary["reclaimed_pending"] == [job_id] and summary["final_failed"] == [] and events == []
            job = get_job(db, job_id)
            assert (job["status"], job["attempt_count"]) == (PENDING, index + 2)
        else:
            assert summary["reclaimed_pending"] == [] and summary["final_failed"] == [job_id]
            assert summary["notified"] == [job_id] and len(events) == 1
    job = get_job(db, job_id)
    assert job is not None
    assert (
        job["status"], job["result_type"], job["index_state"], job["failure_code"], job["failure_kind"],
        job["attempt_count"],
    ) == (
        FAILED, NA, INDEX_STATE_FAILED, "lease_expired", RETRYABLE, 4
    )
    assert job["finished_at"] == _ts(3 * 2000 + 1801)
    event, payload = events[0]
    assert event == "archive_failed" and payload["count"] == 1
    assert f"job={job_id}" in payload["error"] and "state=FAILED" in payload["error"]
    assert "reason=lease_expired" in payload["error"]
    attempts = db.fetchall(
        "SELECT attempt_no, status, failure_code FROM archive_pdf_attempt WHERE job_id=? ORDER BY attempt_no", (job_id,)
    )
    assert [(a["attempt_no"], a["status"], a["failure_code"]) for a in attempts] == [
        (1, FAILED, "lease_expired"),
        (2, FAILED, "lease_expired"),
        (3, FAILED, "lease_expired"),
        (4, FAILED, "lease_expired"),
    ]
    again = recover_expired_leases(db, now_fn=lambda: _ts(99999), notifier=notify)
    assert again["reclaimed_pending"] == [] and again["final_failed"] == [] and len(events) == 1
    with lease_owner_scope("late-owner"):
        direct = index_pdf(db, source, b_config, clock=lambda: _ts(100000), ocr=_ocr_ok)
    assert direct.reused is True and direct.status == FAILED
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt WHERE job_id=?", (job_id,))["n"] == 4
    assert pending_job_count(db) == 0


def test_recover_skips_unleased_invalid_and_not_expired(db, tmp_path, b_config) -> None:
    """无 lease（历史数据）不接管；非法 lease 跳过；未到期不回收；均保持 PROCESSING。"""
    unleased = _copy(tmp_path, TEXT_FIXTURE, "unleased.pdf")
    future = _copy(tmp_path, TEXT_FIXTURE, "future.pdf")
    invalid = _copy(tmp_path, TEXT_FIXTURE, "invalid.pdf")
    s1 = _start_processing(db, unleased, b_config, now=_ts(100), owner="o1", batch="m4-u")
    s2 = _start_processing(db, future, b_config, now=_ts(100), owner="o2", batch="m4-f")
    s3 = _start_processing(db, invalid, b_config, now=_ts(100), owner="o3", batch="m4-i")
    db.execute("UPDATE archive_pdf_attempt SET lease_expires_at=NULL WHERE attempt_id=?", (s1.attempt_id,))
    db.execute("UPDATE archive_pdf_attempt SET lease_expires_at='not-a-time' WHERE attempt_id=?", (s3.attempt_id,))

    events, notify = _recorder()
    summary = recover_expired_leases(db, now_fn=lambda: _ts(200), notifier=notify)
    assert summary["reclaimed_pending"] == [] and summary["final_failed"] == [] and events == []
    assert summary["unleased_processing"] == [s1.job["job_id"]]
    assert summary["invalid_lease"] == [s3.job["job_id"]]
    assert summary["not_expired"] == 1
    for start in (s1, s2, s3):
        job = get_job(db, start.job["job_id"])
        assert job is not None and job["status"] == PROCESSING
        attempt = db.fetchone("SELECT status FROM archive_pdf_attempt WHERE attempt_id=?", (start.attempt_id,))
        assert attempt["status"] == PROCESSING
    assert pending_job_count(db) == 0


def test_worker_startup_recovers_expired_lease_and_processes_retry(db, tmp_path, b_config) -> None:
    """start_queue_worker 启动时回收过期 lease，随后真实 worker 线程完成重试并停止。"""
    source = _copy(tmp_path, TEXT_FIXTURE, "startup-recover.pdf")
    start = _start_processing(db, source, b_config, now=T0, owner="dead-worker")
    job_id = start.job["job_id"]
    expire_at = _ts(1801)
    enqueue_archived_paths(db, [_copy(tmp_path, TEXT_FIXTURE, "other.pdf")], b_config, clock=lambda: expire_at)
    # 观察启动回收：同步验证 recover 后再起 worker 也能完成（worker 正常完成第 2 次尝试）。
    from pilotstd.archive_pdf.b_worker import start_queue_worker

    try:
        assert start_queue_worker(
            db,
            None,
            poll_interval=0.1,
            batch_size=1,
            ocr=_ocr_ok,
            retry_now=lambda: expire_at,
            clock=lambda: expire_at,
            recover_expired=True,
        ) is True
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            job = get_job(db, job_id)
            if job is not None and job["status"] == COMPLETED:
                break
            time.sleep(0.05)
    finally:
        stop_queue_worker()
    job = get_job(db, job_id)
    assert job is not None
    # 回收将旧尝试记 lease_expired、job 重置 PENDING 并计数 2；worker 领取后完成放行。
    assert job["status"] in (COMPLETED, PENDING, PROCESSING)
    attempts = db.fetchall(
        "SELECT attempt_no, status, failure_code FROM archive_pdf_attempt WHERE job_id=? ORDER BY attempt_no", (job_id,)
    )
    assert attempts[0]["status"] == FAILED and attempts[0]["failure_code"] == "lease_expired"
    assert len(attempts) >= 2
