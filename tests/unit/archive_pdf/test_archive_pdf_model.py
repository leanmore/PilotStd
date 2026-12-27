"""归档 PDF 数据模型骨架：schema v101、约束、幂等、apply/restore 回滚。"""

from __future__ import annotations

import shutil
import sqlite3

import pytest

from pilotstd.archive_pdf.ids import new_attempt_id, new_job_id, new_lineage_id
from pilotstd.core.db import CURRENT_SCHEMA_VERSION, MIGRATIONS, Database, DatabaseError
from pilotstd.core.db._migrate_archive_pdf import _migrate_archive_pdf

ARCHIVE_TABLES = {
    "archive_pdf_lineage",
    "archive_pdf_job",
    "archive_pdf_attempt",
    "archive_pdf_page_result",
    "archive_pdf_text_index",
}
OLD_TABLES = ("standards", "file_index", "standard_validity", "legal_document", "policy_document")


def _cols(db: Database, table: str) -> set[str]:
    return {row["name"] for row in db.fetchall(f"PRAGMA table_info({table})")}


def _insert_lineage(db: Database, path: str, *, original_hash: str = "a" * 64, original_size: int = 100) -> str:
    lineage_id = new_lineage_id()
    db.execute(
        "INSERT INTO archive_pdf_lineage (lineage_id, original_sha256, original_size, "
        "original_legacy_file_hash, current_sha256, current_size, current_legacy_file_hash, "
        "current_path, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            lineage_id,
            original_hash,
            original_size,
            "b" * 64,
            original_hash,
            original_size,
            "b" * 64,
            path,
            "2026-12-27T00:00:00Z",
            "2026-12-27T00:00:00Z",
        ),
    )
    return lineage_id


def _insert_job(
    db: Database,
    lineage_id: str,
    *,
    job_key: str = "APDF-JOB-V1:" + "c" * 64,
    status: str = "PENDING",
    result_type: str | None = None,
    index_state: str = "NOT_INDEXED",
    skip_reason: str | None = None,
    failure_code: str | None = None,
    failure_kind: str | None = None,
    finished_at: str | None = None,
) -> str:
    job_id = new_job_id()
    db.execute(
        "INSERT INTO archive_pdf_job (job_id, lineage_id, job_key, pipeline_version, "
        "config_snapshot_hash, config_snapshot, status, result_type, index_state, skip_reason, "
        "failure_code, failure_kind, created_at, updated_at, finished_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            job_id,
            lineage_id,
            job_key,
            "v1",
            "d" * 64,
            '{"effective_chars_min":50}',
            status,
            result_type,
            index_state,
            skip_reason,
            failure_code,
            failure_kind,
            "2026-12-27T00:00:00Z",
            "2026-12-27T00:00:00Z",
            finished_at,
        ),
    )
    return job_id


def test_v101_tables_columns_indexes_and_idempotent(tmp_path) -> None:
    db = Database(str(tmp_path / "archive_model.db"))
    try:
        assert CURRENT_SCHEMA_VERSION >= 101 and 101 in MIGRATIONS
        tables = {r["name"] for r in db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
        assert ARCHIVE_TABLES <= tables
        assert {
            "lineage_id", "original_sha256", "original_size", "original_legacy_file_hash",
            "current_sha256", "current_size", "current_legacy_file_hash", "current_path",
        } <= _cols(db, "archive_pdf_lineage")
        assert {
            "job_key", "pipeline_version", "config_snapshot_hash", "config_snapshot",
            "status", "result_type", "index_state", "failure_kind", "attempt_count",
        } <= _cols(db, "archive_pdf_job")
        assert {
            "job_id", "attempt_no", "batch_id", "status", "result_type", "index_state",
            "before_sha256", "target_sha256", "lease_owner",
        } <= _cols(db, "archive_pdf_attempt")
        assert {
            "attempt_id", "page_no", "page_kind", "effective_chars", "coverage_ratio",
            "decision", "exempt_reason", "ocr_status", "indexed",
        } <= _cols(db, "archive_pdf_page_result")
        assert {"lineage_id", "current_sha256", "page_no", "text", "index_version"} <= _cols(
            db, "archive_pdf_text_index"
        )
        indexes = {r["name"] for r in db.fetchall("SELECT name FROM sqlite_master WHERE type='index'")}
        assert "idx_archive_pdf_job_job_key" in indexes
        assert "idx_archive_pdf_lineage_original" in indexes
        before = db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job")["n"]
        _migrate_archive_pdf(db)
        assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job")["n"] == before
    finally:
        db.close()


def test_lineage_path_is_locator_not_identity_and_current_path_unique(tmp_path) -> None:
    db = Database(str(tmp_path / "lineage.db"))
    try:
        lineage_id = _insert_lineage(db, str(tmp_path / "a.pdf"))
        # 移动只更新 locator，lineage_id/original_sha256/original_size 不变。
        db.execute(
            "UPDATE archive_pdf_lineage SET current_path=? WHERE lineage_id=?",
            (str(tmp_path / "moved.pdf"), lineage_id),
        )
        row = db.fetchone("SELECT * FROM archive_pdf_lineage WHERE lineage_id=?", (lineage_id,))
        assert row is not None
        assert row["current_path"] == str(tmp_path / "moved.pdf")
        assert row["original_sha256"] == "a" * 64
        assert row["original_size"] == 100
        # 同一 original_key 可在另一 locator 再登记（不强制唯一），说明身份不是路径。
        _insert_lineage(db, str(tmp_path / "copy.pdf"))
        assert db.fetchone(
            "SELECT COUNT(*) AS n FROM archive_pdf_lineage WHERE original_sha256=? AND original_size=?",
            ("a" * 64, 100),
        )["n"] == 2
        with pytest.raises(DatabaseError):
            _insert_lineage(db, str(tmp_path / "moved.pdf"))
    finally:
        db.close()


def test_job_key_unique_index_and_terminal_combo_constraints(tmp_path) -> None:
    db = Database(str(tmp_path / "jobs.db"))
    try:
        lineage_id = _insert_lineage(db, str(tmp_path / "a.pdf"))
        _insert_job(db, lineage_id, job_key="APDF-JOB-V1:" + "e" * 64)
        with pytest.raises(DatabaseError):
            _insert_job(db, lineage_id, job_key="APDF-JOB-V1:" + "e" * 64)
        # 合法：COMPLETED + A + INDEXED
        _insert_job(
            db, lineage_id, job_key="APDF-JOB-V1:" + "f" * 64,
            status="COMPLETED", result_type="A", index_state="INDEXED",
            finished_at="2026-12-27T00:01:00Z",
        )
        # 合法：PARTIAL + A + NOT_INDEXED（A 部分页失败、原文件未替换）
        _insert_job(
            db, lineage_id, job_key="APDF-JOB-V1:" + "1" * 64,
            status="PARTIAL", result_type="A", index_state="NOT_INDEXED",
            finished_at="2026-12-27T00:02:00Z",
        )
        # 非法：PARTIAL + NOOP + NOT_INDEXED（NOOP 无 A 部分页路径；应为索引失败/部分）
        with pytest.raises(DatabaseError):
            _insert_job(
                db, lineage_id, job_key="APDF-JOB-V1:" + "2" * 64,
                status="PARTIAL", result_type="NOOP", index_state="NOT_INDEXED",
                finished_at="2026-12-27T00:02:00Z",
            )
        # 非法：COMPLETED 但索引未建
        with pytest.raises(DatabaseError):
            _insert_job(
                db, lineage_id, job_key="APDF-JOB-V1:" + "3" * 64,
                status="COMPLETED", result_type="A", index_state="NOT_INDEXED",
                finished_at="2026-12-27T00:03:00Z",
            )
        # 合法：SKIPPED + NA + NOT_NEEDED + 原因
        _insert_job(
            db, lineage_id, job_key="APDF-JOB-V1:" + "4" * 64,
            status="SKIPPED", result_type="NA", index_state="NOT_NEEDED",
            skip_reason="permission_extract_denied", finished_at="2026-12-27T00:04:00Z",
        )
        # 非法：SKIPPED 用 NOT_INDEXED（NOT_NEEDED 与 NOT_INDEXED 不能混）
        with pytest.raises(DatabaseError):
            _insert_job(
                db, lineage_id, job_key="APDF-JOB-V1:" + "5" * 64,
                status="SKIPPED", result_type="NA", index_state="NOT_INDEXED",
                skip_reason="permission_extract_denied", finished_at="2026-12-27T00:04:00Z",
            )
        # 非法：FAILED 无 failure_code/failure_kind
        with pytest.raises(DatabaseError):
            _insert_job(
                db, lineage_id, job_key="APDF-JOB-V1:" + "6" * 64,
                status="FAILED", result_type="NA", index_state="NOT_INDEXED",
                finished_at="2026-12-27T00:05:00Z",
            )
        # 合法：FAILED + NA + FAILED + 可重试分类
        _insert_job(
            db, lineage_id, job_key="APDF-JOB-V1:" + "7" * 64,
            status="FAILED", result_type="NA", index_state="FAILED",
            failure_code="ocr_engine_error", failure_kind="RETRYABLE",
            finished_at="2026-12-27T00:06:00Z",
        )
    finally:
        db.close()


def test_attempt_and_page_result_constraints(tmp_path) -> None:
    db = Database(str(tmp_path / "attempts.db"))
    try:
        lineage_id = _insert_lineage(db, str(tmp_path / "a.pdf"))
        job_id = _insert_job(db, lineage_id)
        attempt_id = new_attempt_id()
        db.execute(
            "INSERT INTO archive_pdf_attempt (attempt_id, job_id, attempt_no, batch_id, status, "
            "started_at, before_sha256, before_size) VALUES (?,?,?,?,?,?,?,?)",
            (attempt_id, job_id, 1, "batch-1", "PROCESSING", "2026-12-27T00:00:01Z", "a" * 64, 100),
        )
        with pytest.raises(DatabaseError):
            # 同一 job/attempt_no 只能一条
            db.execute(
                "INSERT INTO archive_pdf_attempt (attempt_id, job_id, attempt_no, batch_id, status, started_at) "
                "VALUES (?,?,?,?,?,?)",
                (new_attempt_id(), job_id, 1, "batch-1", "PROCESSING", "2026-12-27T00:00:01Z"),
            )
        # attempt 终态组合校验：PROCESSING 不能带 result_type
        with pytest.raises(DatabaseError):
            db.execute(
                "UPDATE archive_pdf_attempt SET result_type='A' WHERE attempt_id=?", (attempt_id,)
            )
        db.execute(
            "UPDATE archive_pdf_attempt SET status='COMPLETED', result_type='B', index_state='INDEXED', "
            "finished_at='2026-12-27T00:01:00Z' WHERE attempt_id=?",
            (attempt_id,),
        )
        with pytest.raises(DatabaseError):
            # 终态组合约束：COMPLETED 必须配 INDEXED
            db.execute(
                "UPDATE archive_pdf_attempt SET status='COMPLETED', result_type='B', "
                "index_state='NOT_INDEXED' WHERE attempt_id=?",
                (attempt_id,),
            )
        # 页级：EXEMPT 必须带原因
        with pytest.raises(DatabaseError):
            db.execute(
                "INSERT INTO archive_pdf_page_result (attempt_id, page_no, page_kind, effective_chars, "
                "coverage_ratio, decision, created_at) VALUES (?,?,?,?,?,?,?)",
                (attempt_id, 1, "COVER", 0, 0.0, "EXEMPT", "2026-12-27T00:00:02Z"),
            )
        db.execute(
            "INSERT INTO archive_pdf_page_result (attempt_id, page_no, page_kind, effective_chars, "
            "coverage_ratio, decision, exempt_reason, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (attempt_id, 1, "COVER", 0, 0.0, "EXEMPT", "low_text_cover", "2026-12-27T00:00:02Z"),
        )
    finally:
        db.close()


def test_v101_apply_restore_backup_rollback_preserves_old_tables(tmp_path) -> None:
    path = tmp_path / "rollback.db"
    db = Database(str(path))
    try:
        assert db.schema_version == CURRENT_SCHEMA_VERSION
        old_counts = {table: db.fetchone(f"SELECT COUNT(*) AS n FROM {table}")["n"] for table in OLD_TABLES}
    finally:
        db.close()
    raw = sqlite3.connect(path)
    try:
        raw.execute("PRAGMA foreign_keys=OFF")
        for table in (
            "archive_pdf_text_index",
            "archive_pdf_page_result",
            "archive_pdf_attempt",
            "archive_pdf_job",
            "archive_pdf_lineage",
        ):
            raw.execute(f"DROP TABLE IF EXISTS {table}")
        raw.execute("DELETE FROM _schema_version WHERE version=101")
        raw.commit()
    finally:
        raw.close()
    backup = tmp_path / "pre_v101.bak"
    shutil.copy2(path, backup)
    # apply：重开 Database 自动执行 101；旧表行数不变
    db = Database(str(path))
    try:
        assert db.schema_version == CURRENT_SCHEMA_VERSION
        tables = {r["name"] for r in db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
        assert ARCHIVE_TABLES <= tables
        assert {table: db.fetchone(f"SELECT COUNT(*) AS n FROM {table}")["n"] for table in OLD_TABLES} == old_counts
    finally:
        db.close()
    # rollback：从迁移前备份恢复（不自动 DROP 证据表；测试用备份恢复）
    shutil.copy2(backup, path)
    raw = sqlite3.connect(path)
    try:
        tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert not (ARCHIVE_TABLES & tables)
        assert raw.execute("SELECT MAX(version) FROM _schema_version").fetchone()[0] == 100
        assert {table: raw.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in OLD_TABLES} == old_counts
    finally:
        raw.close()
