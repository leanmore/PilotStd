# tests/test_archive_pipeline_v2_migration.py
"""归档管道 v2：迁移 85 + doc_index 失败测试（实现前预期失败）。"""

from __future__ import annotations

from pilotstd.core.db import Database
from pilotstd.core.db._constants import CURRENT_SCHEMA_VERSION


def test_schema_v85_creates_doc_index(tmp_path) -> None:
    assert CURRENT_SCHEMA_VERSION == 85, "归档管道 v2 必须把 schema 从 84 推进到 85"
    db = Database(str(tmp_path / "v85.db"))
    try:
        assert db.schema_version == 85
        cols = {row["name"] for row in db.fetchall("PRAGMA table_info(doc_index)")}
        assert {
            "path",
            "sha256",
            "size",
            "source",
            "reason",
            "status",
            "created_at",
        } <= cols, f"doc_index 字段不完整: {cols}"
        # path 唯一
        indexes = db.fetchall("PRAGMA index_list(doc_index)")
        assert indexes, "doc_index 必须有唯一索引"
        db.execute(
            "INSERT INTO doc_index(path, sha256, size, source, reason, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'active', '2026-12-08T00:00:00+08:00')",
            ("/standards/a.pdf", "a" * 64, 1, "legacy", "parse_failed"),
        )
    finally:
        db.close()


def test_doc_index_allows_missing_lifecycle(tmp_path) -> None:
    """D1：doc_index 需要 status=active/missing 与缺失时间/审计所需字段。"""
    db = Database(str(tmp_path / "v85b.db"))
    try:
        cols = {row["name"] for row in db.fetchall("PRAGMA table_info(doc_index)")}
        assert "missing_at" in cols, f"doc_index 缺 missing_at: {cols}"
        assert "updated_at" in cols, f"doc_index 缺 updated_at: {cols}"
    finally:
        db.close()
