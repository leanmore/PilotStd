"""0.274.21 P2-25：隔离区/query_metrics/batch_state/公告附件保留期清理。"""

from __future__ import annotations

import json
import os
import stat
import time
from types import SimpleNamespace

import pytest

from pilotstd.core import retention_attachments as ra
from pilotstd.core import retention_groups as rg
from pilotstd.core.db import Database


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "ret.db"))
    yield database
    database.close_all()


def _audit(db: Database, action: str) -> list[dict]:
    return db.fetchall("SELECT id, action, detail FROM audit_logs WHERE action=? ORDER BY id", (action,))


def _make_file(path, size: int = 10, age_days: int = 0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    mtime = time.time() - age_days * 86400
    os.utime(path, (mtime, mtime))
    return path


def test_quarantine_dry_run_then_apply(tmp_path, db) -> None:
    root = tmp_path / "lib"
    old = _make_file(root / "_quarantine" / "dedup" / "old.pdf", age_days=40)
    new = _make_file(root / "_quarantine" / "dedup" / "new.pdf", age_days=1)

    dry = rg.cleanup_quarantine(str(root), 30, dry_run=True, audit_db=db)
    assert dry["would_delete"] == 1
    assert old.exists() and new.exists()
    assert _audit(db, rg.AUDIT_QUARANTINE) == []

    applied = rg.cleanup_quarantine(str(root), 30, audit_db=db)
    assert applied["deleted"] == 1
    assert not old.exists() and new.exists()
    assert len(_audit(db, rg.AUDIT_QUARANTINE)) == 1


def test_quarantine_audit_failure_keeps_file(tmp_path, db, monkeypatch) -> None:
    root = tmp_path / "lib"
    old = _make_file(root / "_quarantine" / "dedup" / "old.pdf", age_days=40)

    def boom(**_kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr(rg, "write_audit", boom)
    result = rg.cleanup_quarantine(str(root), 30, audit_db=db)
    assert result["deleted"] == 0
    assert result["skipped_reason"] == "audit_failed"
    assert old.exists()


def test_quarantine_clears_readonly_before_unlink(tmp_path, db) -> None:
    """归档带入的只读文件也要能按保留期移除（Windows/SMB 必须清只读位）。"""
    root = tmp_path / "lib"
    old = _make_file(root / "_quarantine" / "dedup" / "readonly.pdf", age_days=40)
    os.chmod(old, stat.S_IREAD)
    result = rg.cleanup_quarantine(str(root), 30, audit_db=db)
    assert result["deleted"] == 1
    assert not old.exists()


def _seed_batch(db: Database, batch_id: str, age_days: int) -> None:
    db.execute(
        "INSERT INTO batch_state (batch_id, status, created_at, updated_at) "
        "VALUES (?, 'completed', datetime('now', ?), datetime('now', ?))",
        (batch_id, f"-{age_days} days", f"-{age_days} days"),
    )


def test_query_metrics_cleanup_exports_and_audits(tmp_path, db) -> None:
    _seed_batch(db, "old", 100)
    _seed_batch(db, "new", 1)
    db.execute(
        "INSERT INTO query_metrics (batch_id, metric_key, metric_value, recorded_at) "
        "VALUES ('old', 'found', 1, datetime('now','-100 days'))"
    )
    db.execute(
        "INSERT INTO query_metrics (batch_id, metric_key, metric_value, recorded_at) "
        "VALUES ('new', 'found', 1, datetime('now','-1 days'))"
    )

    dry = rg.cleanup_query_metrics(db, 30, data_dir=str(tmp_path), dry_run=True, audit_db=db)
    assert dry["would_delete"] == 1
    assert db.fetchone("SELECT COUNT(*) AS c FROM query_metrics")["c"] == 2

    applied = rg.cleanup_query_metrics(db, 30, data_dir=str(tmp_path), audit_db=db)
    assert applied["deleted"] == 1
    assert os.path.isfile(applied["quarantine_file"])
    exported = json.loads(open(applied["quarantine_file"], encoding="utf-8").read())
    assert exported[0]["batch_id"] == "old"
    assert len(_audit(db, rg.AUDIT_QUERY_METRICS)) == 1
    assert db.fetchone("SELECT COUNT(*) AS c FROM query_metrics")["c"] == 1


def test_query_metrics_audit_failure_keeps_rows(tmp_path, db, monkeypatch) -> None:
    _seed_batch(db, "old", 100)
    db.execute(
        "INSERT INTO query_metrics (batch_id, metric_key, metric_value, recorded_at) "
        "VALUES ('old', 'found', 1, datetime('now','-100 days'))"
    )

    def boom(**_kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr(rg, "write_audit", boom)
    result = rg.cleanup_query_metrics(db, 30, data_dir=str(tmp_path), audit_db=db)
    assert result["deleted"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM query_metrics")["c"] == 1


def test_batch_state_cleanup_skips_metrics_reference(tmp_path, db) -> None:
    _seed_batch(db, "old_empty", 200)
    _seed_batch(db, "old_with_metric", 200)
    _seed_batch(db, "new", 1)
    db.execute(
        "INSERT INTO query_metrics (batch_id, metric_key, metric_value, recorded_at) "
        "VALUES ('old_with_metric', 'found', 1, datetime('now','-1 days'))"
    )

    applied = rg.cleanup_batch_state(db, 90, data_dir=str(tmp_path), audit_db=db)
    assert applied["deleted"] == 1
    assert applied["skipped_with_metrics"] == 1
    remaining = {row["batch_id"] for row in db.fetchall("SELECT batch_id FROM batch_state")}
    assert remaining == {"old_with_metric", "new"}
    assert len(_audit(db, rg.AUDIT_BATCH_STATE)) == 1


def _seed_announcements(db: Database) -> None:
    db.execute(
        "INSERT INTO announcements (source_site, pid, announce_no, title, attachment_url, parse_status) "
        "VALUES ('gb', 'p1', 'REF', 't', 'gb/REF.pdf', 'completed')"
    )
    db.execute(
        "INSERT INTO announcements (source_site, pid, announce_no, title, parse_status) "
        "VALUES ('gb', 'p2', 'FAIL', 't', 'failed')"
    )
    db.execute(
        "INSERT INTO fetch_failures (task_type, source_site, since_date, error_message, resolved) "
        "VALUES ('attachment', 'announcement_gb', '', "
        "'attachment_archive_failed: announce_no=FETCHFAIL; path=gb/FETCHFAIL.pdf', 0)"
    )


def test_announcement_attachments_only_unreferenced_no_failure(tmp_path, db) -> None:
    _seed_announcements(db)
    raw = tmp_path / "announcements"
    ref = _make_file(raw / "gb" / "REF.pdf", age_days=50)
    fail = _make_file(raw / "gb" / "FAIL.pdf", age_days=50)
    fetchfail = _make_file(raw / "gb" / "FETCHFAIL.pdf", age_days=50)
    old = _make_file(raw / "gb" / "OLD.pdf", age_days=20)
    new = _make_file(raw / "gb" / "NEW.pdf", age_days=1)
    _make_file(raw / "gb" / "ignore.html", age_days=50)
    usage = SimpleNamespace(total=100 * 1024**4, free=80 * 1024**4)

    dry = ra.cleanup_announcement_attachments(
        db, str(raw), str(tmp_path), max_bytes=1, min_free_ratio=0.0,
        dry_run=True, audit_db=db, disk_usage_fn=lambda path: usage,
    )
    assert dry["would_delete"] == 2
    assert old.exists() and new.exists()
    assert _audit(db, ra.AUDIT_ANNOUNCEMENT) == []

    applied = ra.cleanup_announcement_attachments(
        db, str(raw), str(tmp_path), max_bytes=1, min_free_ratio=0.0,
        audit_db=db, quarantine_root=str(tmp_path / "q"),
        disk_usage_fn=lambda path: usage,
    )
    assert applied["deleted"] == 2
    assert ref.exists() and fail.exists() and fetchfail.exists()
    assert not old.exists() and not new.exists()
    assert len(_audit(db, ra.AUDIT_ANNOUNCEMENT)) == 2
    moved = list((tmp_path / "q").rglob("*.pdf"))
    assert {item.name for item in moved} == {"OLD.pdf", "NEW.pdf"}


def test_announcement_below_threshold_does_nothing(tmp_path, db) -> None:
    _seed_announcements(db)
    raw = tmp_path / "announcements"
    old = _make_file(raw / "gb" / "OLD.pdf", age_days=200)
    usage = SimpleNamespace(total=100 * 1024**4, free=80 * 1024**4)
    result = ra.cleanup_announcement_attachments(
        db, str(raw), str(tmp_path), max_bytes=10 * 1024**3, min_free_ratio=0.2,
        audit_db=db, disk_usage_fn=lambda path: usage,
    )
    assert result["would_delete"] == 0
    assert result["skipped_reason"] == "below_threshold"
    assert old.exists()


def test_announcement_audit_failure_keeps_files(tmp_path, db, monkeypatch) -> None:
    _seed_announcements(db)
    raw = tmp_path / "announcements"
    old = _make_file(raw / "gb" / "OLD.pdf", age_days=30)
    usage = SimpleNamespace(total=100 * 1024**4, free=80 * 1024**4)

    def boom(**_kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr(ra, "write_audit", boom)
    result = ra.cleanup_announcement_attachments(
        db, str(raw), str(tmp_path), max_bytes=1, min_free_ratio=0.0,
        audit_db=db, quarantine_root=str(tmp_path / "q"),
        disk_usage_fn=lambda path: usage,
    )
    assert result["deleted"] == 0
    assert result["skipped_reason"] == "audit_failed"
    assert old.exists()
