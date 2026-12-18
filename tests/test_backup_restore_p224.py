"""P2-24：生产备份恢复入口（预检/强制备份/恢复/校验/审计/失败回滚）。"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from pilotstd.core.db import Database
from pilotstd.manager import backup_restore as br
from pilotstd.manager.backup_paths import get_backup_dir


def _make_db(tmp_path: Path, label: str) -> tuple[Database, str]:
    db_path = str(tmp_path / "data" / "pilotstd.db")
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    db = Database(db_path)
    db.execute(
        "INSERT INTO standards (sha256, code, name, size) VALUES (?, ?, ?, ?)",
        (f"hash-{label}", "GB/T 1-2024", f"恢复点-{label}", 1),
    )
    return db, db_path


def _make_backup(tmp_path: Path, db: Database, db_path: str, name: str = "pilotstd_20260101_050000.bak") -> str:
    backup_dir = get_backup_dir(db_path)
    os.makedirs(backup_dir, exist_ok=True)
    path = os.path.join(backup_dir, name)
    assert db.backup(path)
    return path


def _name(db_path: str, backup_path: str) -> str:
    return os.path.basename(backup_path)


def _standard_names(db_path: str) -> list[str]:
    conn = sqlite3.connect(db_path)
    try:
        return [row[0] for row in conn.execute("SELECT name FROM standards ORDER BY id").fetchall()]
    finally:
        conn.close()


def _audit_actions(db_path: str) -> list[str]:
    conn = sqlite3.connect(db_path)
    try:
        return [row[0] for row in conn.execute("SELECT action FROM audit_logs ORDER BY id").fetchall()]
    finally:
        conn.close()


def test_preflight_ok_and_restore_roundtrip(tmp_path: Path) -> None:
    db, db_path = _make_db(tmp_path, "A")
    backup_path = _make_backup(tmp_path, db, db_path)
    name = _name(db_path, backup_path)
    # 备份后改动当前库，恢复应回到备份点
    db.execute(
        "INSERT INTO standards (sha256, code, name, size) VALUES (?, ?, ?, ?)",
        ("hash-B", "GB/T 2-2024", "恢复后应消失", 1),
    )
    try:
        report = br.preflight(db_path, name)
        assert report["ok"] is True, report
        assert report["plan_hash"]
        assert report["backup"]["schema_version"] > 0
        assert report["backup"]["schema_version"] == report["current"]["schema_version"]
        assert all(check["ok"] for check in report["checks"])

        result = br.restore_backup(db_path, name, audit_db=db, preflight_report=report)
        assert result["ok"] is True
        assert result["audit_id"] > 0
        assert os.path.isfile(result["safety_backup"])
        assert _standard_names(db_path) == ["恢复点-A"]
        assert os.path.exists(result["safety_backup"])
        assert _standard_names(result["safety_backup"]) == ["恢复点-A", "恢复后应消失"]
        assert "BACKUP_RESTORE" in _audit_actions(db_path)
    finally:
        db.close_all()


def test_preflight_rejects_traversal_and_missing(tmp_path: Path) -> None:
    db, db_path = _make_db(tmp_path, "A")
    try:
        bad = br.preflight(db_path, "../pilotstd.db")
        assert bad["ok"] is False
        assert bad["reason"] == "invalid_backup_name"
        missing = br.preflight(db_path, "pilotstd_missing.bak")
        assert missing["ok"] is False
        assert missing["reason"] == "backup_not_found"
    finally:
        db.close_all()


def test_preflight_rejects_schema_version_mismatch(tmp_path: Path) -> None:
    """应用 schema 写在 `_schema_version`（PRAGMA user_version 为 0），备份版本不同必须拒绝。"""
    db, db_path = _make_db(tmp_path, "A")
    backup_path = _make_backup(tmp_path, db, db_path)
    raw = sqlite3.connect(backup_path)
    try:
        raw.execute("INSERT INTO _schema_version (version, checksum) VALUES (999, '')")
        raw.commit()
    finally:
        raw.close()
    try:
        report = br.preflight(db_path, _name(db_path, backup_path))
        assert report["ok"] is False
        assert report["reason"] == "schema_version_mismatch"
        detail = next(item for item in report["checks"] if item["name"] == "schema_version")
        assert "docs/ops/release-rollback.md" in detail["detail"]
    finally:
        db.close_all()


def test_restore_live_failure_rolls_back(tmp_path: Path, monkeypatch) -> None:
    db, db_path = _make_db(tmp_path, "A")
    backup_path = _make_backup(tmp_path, db, db_path)
    db.execute(
        "INSERT INTO standards (sha256, code, name, size) VALUES (?, ?, ?, ?)",
        ("hash-B", "GB/T 2-2024", "回滚后应保留", 1),
    )
    calls = {"n": 0}

    def flaky_restore(source: str, target: str) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise br.RestoreError("restore_failed", "simulated live failure")
        return real_restore(source, target)

    real_restore = br._restore_into_live
    monkeypatch.setattr(br, "_restore_into_live", flaky_restore)
    try:
        with pytest.raises(br.RestoreError):
            br.restore_backup(db_path, _name(db_path, backup_path), audit_db=db)
        assert _standard_names(db_path) == ["恢复点-A", "回滚后应保留"]
        actions = _audit_actions(db_path)
        assert "BACKUP_RESTORE_FAILED" in actions
        assert "BACKUP_RESTORE_ROLLBACK" in actions
    finally:
        db.close_all()


def test_verify_live_failure_rolls_back(tmp_path: Path, monkeypatch) -> None:
    db, db_path = _make_db(tmp_path, "A")
    backup_path = _make_backup(tmp_path, db, db_path)
    db.execute(
        "INSERT INTO standards (sha256, code, name, size) VALUES (?, ?, ?, ?)",
        ("hash-B", "GB/T 2-2024", "回滚后应保留", 1),
    )
    real_verify = br._verify_file
    state = {"live": 0}

    def flaky_verify(path: str, expected=None):
        if os.path.abspath(path) == os.path.abspath(db_path):
            state["live"] += 1
            if state["live"] == 1:
                return False, "integrity_check_failed", {"integrity": "simulated"}
        return real_verify(path, expected)

    monkeypatch.setattr(br, "_verify_file", flaky_verify)
    try:
        with pytest.raises(br.RestoreError):
            br.restore_backup(db_path, _name(db_path, backup_path), audit_db=db)
        assert _standard_names(db_path) == ["恢复点-A", "回滚后应保留"]
        actions = _audit_actions(db_path)
        assert "BACKUP_RESTORE_FAILED" in actions
        assert "BACKUP_RESTORE_ROLLBACK" in actions
    finally:
        db.close_all()


def test_audit_failure_rolls_back(tmp_path: Path, monkeypatch) -> None:
    db, db_path = _make_db(tmp_path, "A")
    backup_path = _make_backup(tmp_path, db, db_path)
    db.execute(
        "INSERT INTO standards (sha256, code, name, size) VALUES (?, ?, ?, ?)",
        ("hash-B", "GB/T 2-2024", "回滚后应保留", 1),
    )
    real_audit = br._write_restore_audit

    def flaky_audit(db_path_, audit_db, action, detail, user_id):
        if action == br.AUDIT_OK:
            raise RuntimeError("audit down")
        return real_audit(db_path_, audit_db, action, detail, user_id)

    monkeypatch.setattr(br, "_write_restore_audit", flaky_audit)
    try:
        with pytest.raises(br.RestoreError):
            br.restore_backup(db_path, _name(db_path, backup_path), audit_db=db)
        assert _standard_names(db_path) == ["恢复点-A", "回滚后应保留"]
        assert "BACKUP_RESTORE_ROLLBACK" in _audit_actions(db_path)
    finally:
        db.close_all()


def test_tokens_are_one_time_and_bound_to_backup(tmp_path: Path) -> None:
    db, db_path = _make_db(tmp_path, "A")
    backup_path = _make_backup(tmp_path, db, db_path)
    name = _name(db_path, backup_path)
    try:
        report = br.preflight(db_path, name)
        token = br.issue_restore_token(report)
        br.consume_restore_token(token, name)
        with pytest.raises(br.RestoreError):
            br.consume_restore_token(token, name)
        token2 = br.issue_restore_token(report)
        with pytest.raises(br.RestoreError):
            br.consume_restore_token(token2, "other.bak")
    finally:
        db.close_all()
