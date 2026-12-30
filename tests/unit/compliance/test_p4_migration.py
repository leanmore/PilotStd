"""P4 v100 迁移：九表/索引/约束/幂等/备份回滚；旧表行数不变。"""

from __future__ import annotations

import shutil
import sqlite3

from pilotstd.core.db import CURRENT_SCHEMA_VERSION, MIGRATIONS, Database
from pilotstd.core.db._migrate_compliance_p4 import _migrate_compliance_p4

P4_TABLES = {
    "policy_document",
    "policy_clause",
    "compliance_review",
    "compliance_review_item",
    "compliance_finding",
    "compliance_basis_snapshot",
    "compliance_basis_text",
    "legal_obligation",
    "compliance_obligation_check",
}


def _columns(db: Database, table: str) -> set[str]:
    return {row["name"] for row in db.fetchall(f"PRAGMA table_info({table})")}


def test_v100_nine_tables_columns_constraints_and_idempotent(tmp_path) -> None:
    db = Database(str(tmp_path / "p4.db"))
    try:
        assert CURRENT_SCHEMA_VERSION >= 100 and 100 in MIGRATIONS
        tables = {r["name"] for r in db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
        assert P4_TABLES <= tables
        assert _columns(db, "policy_document") >= {"file_sha256", "parse_status", "clause_count", "stored_path"}
        assert _columns(db, "policy_clause") >= {"parent_id", "clause_no", "text", "text_hash", "ordinal"}
        assert _columns(db, "compliance_review") >= {
            "status",
            "trigger_type",
            "supersedes_review_id",
            "basis_outdated_at",
            "needs_rereview",
            "basis_snapshot_hash",
            "model_config_json",
        }
        assert _columns(db, "compliance_review_item") >= {"state", "verdict", "error_code", "attempt_count"}
        assert _columns(db, "compliance_finding") >= {
            "basis_snapshot_id",
            "confidence_raw",
            "confidence_effective",
            "partial_coverage",
            "review_status",
            "reviewer",
            "llm_call_log_id",
        }
        assert _columns(db, "compliance_basis_snapshot") >= {
            "text_hash",
            "source_url",
            "status_at_review",
            "adopted_witness",
            "usable_until_at_review",
            "based_on_generation_at_review",
            "coverage_annotation",
            "live_checked_at",
        }
        assert _columns(db, "compliance_basis_text") >= {"text_hash", "text", "char_count"}
        assert _columns(db, "legal_obligation") >= {"obligation_key", "extraction_version"}
        assert _columns(db, "compliance_obligation_check") >= {"coverage_result", "check_version"}
        indexes = {r["name"] for r in db.fetchall("SELECT name FROM sqlite_master WHERE type='index'")}
        assert "idx_compliance_basis_snapshot_legal" in indexes
        assert "idx_compliance_finding_review" in indexes
        # 关键约束：同制度同条款只能一条 item；finding 的 review_status 只允许四态。
        db.execute(
            "INSERT INTO policy_document (title,original_filename,file_ext,file_sha256,parse_status) "
            "VALUES ('t','a.txt','txt','h1','parsed')"
        )
        db.execute("INSERT INTO policy_clause (policy_document_id,clause_no,text,ordinal) VALUES (1,'1','x',0)")
        db.execute("INSERT INTO compliance_review (policy_document_id) VALUES (1)")
        db.execute("INSERT INTO compliance_review_item (review_id,policy_clause_id) VALUES (1,1)")
        import pytest

        from pilotstd.core.db import DatabaseError

        with pytest.raises(DatabaseError):
            db.execute("INSERT INTO compliance_review_item (review_id,policy_clause_id) VALUES (1,1)")
        _migrate_compliance_p4(db)
        assert db.fetchone("SELECT COUNT(*) AS n FROM compliance_review_item")["n"] == 1
    finally:
        db.close()


def test_v100_apply_restore_backup_rollback(tmp_path) -> None:
    path = tmp_path / "rollback.db"
    db = Database(str(path))
    try:
        old_count = db.fetchone("SELECT COUNT(*) AS n FROM standard_validity")["n"]
    finally:
        db.close()
    raw = sqlite3.connect(path)
    try:
        for table in P4_TABLES:
            raw.execute(f"DROP TABLE IF EXISTS {table}")
        raw.execute("DELETE FROM _schema_version WHERE version=100")
        raw.commit()
    finally:
        raw.close()
    backup = tmp_path / "pre_v100.bak"
    shutil.copy2(path, backup)
    # apply
    db = Database(str(path))
    try:
        assert db.schema_version == CURRENT_SCHEMA_VERSION
        # v100 之后又加了 v101；本测试直接重放 v100 迁移验证 apply 本身，
        # 不依赖“v100 是当前最新版本”（与 tests/unit/llm/test_llm_migration.py 同口径）。
        _migrate_compliance_p4(db)
        tables = {r["name"] for r in db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
        assert P4_TABLES <= tables
        assert db.fetchone("SELECT COUNT(*) AS n FROM standard_validity")["n"] == old_count
    finally:
        db.close()
    # rollback via backup
    shutil.copy2(backup, path)
    raw = sqlite3.connect(path)
    try:
        tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert not (P4_TABLES & tables)
        versions = {row[0] for row in raw.execute("SELECT version FROM _schema_version")}
        assert 100 not in versions
        assert raw.execute("SELECT COUNT(*) FROM standard_validity").fetchone()[0] == old_count
    finally:
        raw.close()
