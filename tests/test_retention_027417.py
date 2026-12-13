"""0.274.17 PR3：五组 retention 的「审计先行 / dry-run 只读 / 审计失败整组跳过」契约。"""

from __future__ import annotations

import json
import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from pilotstd.core.db import Database
from pilotstd.core.notification._manager_ops import NotificationOps
from pilotstd.core.task_history import cleanup_task_history
from pilotstd.manager.backup_paths import prune_old_backups
from pilotstd.monitor.data_reconcile_ops import cleanup_missing_registrations


@pytest.fixture
def db(tmp_path):
    """每组用独立临时库，避免跨用例互相看到审计/保留行。"""
    database = Database(str(tmp_path / "retention.db"))
    yield database
    database.close_all()


def _audit_rows(db: Database, action: str) -> list[dict]:
    return db.fetchall("SELECT id, action, detail, timestamp FROM audit_logs WHERE action = ?", (action,))


def _insert_audit(db: Database, action: str, timestamp_sql: str) -> None:
    db.execute(
        "INSERT INTO audit_logs (user_id, action, resource, detail, timestamp)"
        f" VALUES (1, ?, 'r', '{{}}', {timestamp_sql})",
        (action,),
    )


# ── 1. 备份裁剪：retire_path + 审计先行，审计失败不移动 ─────────────────────
def _make_backups(tmp_path, count: int = 4) -> list:
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    files = []
    for index in range(count):
        path = backup_dir / f"pilotstd_2026010{index + 1}_030000.bak"
        path.write_bytes(b"x" * (index + 1))
        os.utime(path, (1_000 + index, 1_000 + index))
        files.append(path)
    return files


def test_backup_prune_uses_retire_and_audit(tmp_path, db) -> None:
    """旧备份移入 quarantine（非删除），审计 detail 含 file/size/mtime。"""
    files = _make_backups(tmp_path)
    removed = prune_old_backups(str(tmp_path / "backups"), keep=2, audit_db=db)

    assert set(removed) == {files[0].name, files[1].name}
    assert files[0].exists() is False and files[1].exists() is False
    quarantined = list((tmp_path / "backups" / "_quarantine" / "retention").rglob("pilotstd_*.bak"))
    assert {path.name for path in quarantined} == {files[0].name, files[1].name}
    assert (tmp_path / "backups" / files[2].name).exists()

    rows = _audit_rows(db, "BACKUP_RETENTION")
    assert len(rows) == 2
    detail = json.loads(rows[0]["detail"])
    assert {"file", "size", "mtime"} <= set(detail)
    assert detail["file"] in {files[0].name, files[1].name}
    assert detail["size"] > 0
    assert detail["mtime"]


def test_backup_prune_audit_failure_leaves_files(tmp_path, db) -> None:
    """审计写失败 → 该文件及后续都不移动（不留无痕移动）。"""
    files = _make_backups(tmp_path)
    with patch("pilotstd.manager.backup_paths.write_audit", side_effect=RuntimeError("audit down")):
        removed = prune_old_backups(str(tmp_path / "backups"), keep=2, audit_db=db)

    assert removed == []
    for path in files:
        assert path.exists(), f"{path.name} 在审计失败后仍被移动"
    assert not (tmp_path / "backups" / "_quarantine").exists()


# ── 2. scheduler：审计行先写、自身清理后存活；范围/审计失败 ─────────────────
def _seed_scheduler_rows(db: Database) -> None:
    _insert_audit(db, "OLD_AUDIT", "datetime('now', '-400 days')")
    _insert_audit(db, "NEW_AUDIT", "datetime('now')")
    db.execute(
        "INSERT INTO pipeline_runs (run_id, current_step, status, progress, created_at, updated_at)"
        " VALUES ('old','scan','completed',100, datetime('now','localtime','-400 days'),"
        " datetime('now','localtime','-400 days'))"
    )
    db.execute(
        "INSERT INTO pipeline_runs (run_id, current_step, status, progress, created_at, updated_at)"
        " VALUES ('new','scan','completed',100, datetime('now','localtime'), datetime('now','localtime'))"
    )


def test_scheduler_retention_audit_row_survives(monkeypatch, db) -> None:
    """先写本轮审计再删 < cutoff：审计行必须比 cutoff 新、在本轮清理中存活。"""
    import docker.scheduler as sched

    _seed_scheduler_rows(db)
    monkeypatch.setattr(sched, "_get_db", lambda: db)
    monkeypatch.setattr(sched, "ConfigManager", lambda: SimpleNamespace(get=lambda key, default=0: default))

    dry = sched._cleanup_retention(dry_run=True)
    assert dry["would_delete"] == 2, dry
    assert dry["time_range"]["min"] is not None and dry["time_range"]["max"] is not None
    assert db.fetchone("SELECT COUNT(*) AS c FROM audit_logs WHERE action='OLD_AUDIT'")["c"] == 1
    assert _audit_rows(db, "RETENTION_CLEANUP") == []

    applied = sched._cleanup_retention()
    assert applied["deleted"] == 2, applied
    assert applied["audit_id"] > 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM audit_logs WHERE action='OLD_AUDIT'")["c"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM audit_logs WHERE action='NEW_AUDIT'")["c"] == 1
    assert db.fetchone("SELECT COUNT(*) AS c FROM pipeline_runs WHERE run_id='old'")["c"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM pipeline_runs WHERE run_id='new'")["c"] == 1
    assert len(_audit_rows(db, "RETENTION_CLEANUP")) == 1


def test_scheduler_retention_audit_failure_skips_delete(monkeypatch, db) -> None:
    import docker.scheduler as sched

    _seed_scheduler_rows(db)
    monkeypatch.setattr(sched, "_get_db", lambda: db)
    monkeypatch.setattr(sched, "ConfigManager", lambda: SimpleNamespace(get=lambda key, default=0: default))
    monkeypatch.setattr(sched, "write_audit", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("audit down")))

    result = sched._cleanup_retention()

    assert result["skipped_reason"] == "audit_failed"
    assert result["deleted"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM audit_logs WHERE action='OLD_AUDIT'")["c"] == 1
    assert db.fetchone("SELECT COUNT(*) AS c FROM pipeline_runs WHERE run_id='old'")["c"] == 1


# ── 3. task_history：审计先行 + dry-run 只读 ───────────────────────────────
def _seed_task_history(db: Database) -> None:
    db.execute(
        "INSERT INTO task_execution_history (task_name, status, started_at, finished_at)"
        " VALUES ('old_task','success','2020-01-01T00:00:00+00:00','2020-01-01T00:00:00+00:00')"
    )
    db.execute(
        "INSERT INTO task_execution_history (task_name, status, started_at, finished_at)"
        " VALUES ('new_task','success', datetime('now'), datetime('now'))"
    )


def test_task_history_audit_before_delete_and_dry_run(db) -> None:
    _seed_task_history(db)
    dry = cleanup_task_history(db, dry_run=True)
    assert dry["would_delete"] == 1
    assert dry["time_range"]["min"] == "2020-01-01T00:00:00+00:00"
    assert db.fetchone("SELECT COUNT(*) AS c FROM task_execution_history WHERE task_name='old_task'")["c"] == 1
    assert _audit_rows(db, "TASK_HISTORY_CLEANUP") == []

    applied = cleanup_task_history(db)
    assert applied["deleted"] == 1
    assert applied["audit_id"] > 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM task_execution_history WHERE task_name='old_task'")["c"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM task_execution_history WHERE task_name='new_task'")["c"] == 1
    assert len(_audit_rows(db, "TASK_HISTORY_CLEANUP")) == 1


def test_task_history_audit_failure_skips_delete(db) -> None:
    _seed_task_history(db)
    with patch("pilotstd.core.task_history.write_audit", side_effect=RuntimeError("audit down")):
        result = cleanup_task_history(db)

    assert result["skipped_reason"] == "audit_failed"
    assert result["deleted"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM task_execution_history WHERE task_name='old_task'")["c"] == 1


# ── 4. notification_log：审计先行 + dry-run 只读 ────────────────────────────
def _ops(db: Database) -> NotificationOps:
    ops = NotificationOps.__new__(NotificationOps)
    ops._mgr = SimpleNamespace(_db=db)  # type: ignore[assignment]
    return ops


def _seed_notification_logs(db: Database) -> None:
    db.execute(
        "INSERT INTO notification_log (event_type, channel, sent_at) VALUES ('old','x','2020-01-01T00:00:00')"
    )
    db.execute(
        "INSERT INTO notification_log (event_type, channel, sent_at) VALUES ('new','x', datetime('now'))"
    )


def test_notification_cleanup_audit_before_delete_and_dry_run(db) -> None:
    _seed_notification_logs(db)
    op = _ops(db)
    dry = op.cleanup_logs_report(30, dry_run=True)
    assert dry["would_delete"] == 1
    assert db.fetchone("SELECT COUNT(*) AS c FROM notification_log WHERE event_type='old'")["c"] == 1
    assert _audit_rows(db, "NOTIFICATION_LOG_CLEANUP") == []

    assert op.cleanup_logs(30) == 1
    assert db.fetchone("SELECT COUNT(*) AS c FROM notification_log WHERE event_type='old'")["c"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM notification_log WHERE event_type='new'")["c"] == 1
    assert len(_audit_rows(db, "NOTIFICATION_LOG_CLEANUP")) == 1


def test_notification_cleanup_audit_failure_skips_delete(db) -> None:
    _seed_notification_logs(db)
    op = _ops(db)
    with patch("pilotstd.core.notification._manager_ops.write_audit", side_effect=RuntimeError("audit down")):
        result = op.cleanup_logs_report(30)

    assert result["skipped_reason"] == "audit_failed"
    assert result["deleted"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM notification_log WHERE event_type='old'")["c"] == 1


# ── 5. 缺件软删登记：审计先行 + dry-run 只读 ───────────────────────────────
def _seed_missing_registrations(db: Database) -> None:
    db.execute(
        "INSERT INTO file_index (file_path, file_status, missing_at)"
        " VALUES ('/gone/old.pdf', 'missing', '2020-01-01T00:00:00+00:00')"
    )
    db.execute(
        "INSERT INTO file_index (file_path, file_status, missing_at)"
        " VALUES ('/gone/recent.pdf', 'missing', '2026-12-01T00:00:00+00:00')"
    )


def test_missing_registration_cleanup_audit_before_delete_and_dry_run(db) -> None:
    _seed_missing_registrations(db)
    now = "2026-12-08T00:00:00+00:00"
    dry = cleanup_missing_registrations(db, retention_days=30, now=now, dry_run=True)
    assert dry["would_delete"] == 1
    assert dry["time_range"]["min"] == "2020-01-01T00:00:00+00:00"
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index WHERE file_path='/gone/old.pdf'")["c"] == 1
    assert _audit_rows(db, "MISSING_REGISTRATION_CLEANUP") == []

    applied = cleanup_missing_registrations(db, retention_days=30, now=now)
    assert applied["deleted"] == 1
    assert applied["audit_id"] > 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index WHERE file_path='/gone/old.pdf'")["c"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index WHERE file_path='/gone/recent.pdf'")["c"] == 1
    assert len(_audit_rows(db, "MISSING_REGISTRATION_CLEANUP")) == 1


def test_missing_registration_cleanup_audit_failure_skips_delete(db) -> None:
    _seed_missing_registrations(db)
    now = "2026-12-08T00:00:00+00:00"
    with patch("pilotstd.monitor.data_reconcile_ops.write_audit", side_effect=RuntimeError("audit down")):
        result = cleanup_missing_registrations(db, retention_days=30, now=now)

    assert result["skipped_reason"] == "audit_failed"
    assert result["deleted"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index WHERE file_path='/gone/old.pdf'")["c"] == 1
