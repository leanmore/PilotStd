"""P3 v99 迁移：三表/列/索引、动态版本、旧表不变与备份回滚验证。"""

from __future__ import annotations

import shutil
import sqlite3

from pilotstd.core.db import CURRENT_SCHEMA_VERSION, MIGRATIONS, Database
from pilotstd.core.db._migrate_llm import _migrate_llm


def _columns(db: Database, table: str) -> set[str]:
    return {row["name"] for row in db.fetchall(f"PRAGMA table_info({table})")}


def test_v99_tables_columns_and_dynamic_registration(tmp_path) -> None:
    path = tmp_path / "schema99.db"
    db = Database(str(path))
    try:
        assert CURRENT_SCHEMA_VERSION >= 99
        assert 99 in MIGRATIONS
        assert _columns(db, "llm_call_log") >= {
            "id",
            "review_id",
            "review_item_id",
            "attempt",
            "provider",
            "model",
            "prompt_key",
            "prompt_version",
            "prompt_hash",
            "basis_snapshot_hash",
            "cache_key",
            "cached",
            "input_tokens",
            "output_tokens",
            "usage_source",
            "latency_ms",
            "status",
            "error_code",
            "created_at",
        }
        assert _columns(db, "llm_daily_budget") >= {
            "day",
            "scope",
            "calls_used",
            "tokens_used",
            "updated_at",
        }
        assert _columns(db, "llm_cache") >= {
            "cache_key",
            "prompt_key",
            "prompt_version",
            "basis_snapshot_hash",
            "provider",
            "model",
            "payload_json",
            "created_at",
            "last_used_at",
            "hit_count",
        }
        indexes = {row["name"] for row in db.fetchall("PRAGMA index_list(llm_call_log)")}
        assert "idx_llm_call_log_created_at" in indexes
        assert "idx_llm_call_log_review_item" in indexes
        # 幂等：重复执行迁移不失败、不破坏数据。
        db.execute("INSERT INTO llm_cache (cache_key,payload_json,created_at) VALUES ('k','{}','2026-12-21')")
        _migrate_llm(db)
        assert db.fetchone("SELECT COUNT(*) AS n FROM llm_cache")["n"] == 1
    finally:
        db.close()


def test_v99_apply_then_restore_backup_rolls_back_new_tables(tmp_path) -> None:
    path = tmp_path / "rollback.db"
    db = Database(str(path))
    try:
        # 记录旧表在迁移后的稳定基线（用于回滚后核对旧表行数不变）。
        old_count = db.fetchone("SELECT COUNT(*) AS n FROM standard_validity")["n"]
    finally:
        db.close()
    # 造出 pre-v99 副本：移除三张新表与 v99 版本行，再复制为备份。
    raw = sqlite3.connect(path)
    try:
        for table in ("llm_call_log", "llm_daily_budget", "llm_cache"):
            raw.execute(f"DROP TABLE IF EXISTS {table}")
        raw.execute("DELETE FROM _schema_version WHERE version=99")
        raw.commit()
    finally:
        raw.close()
    backup = tmp_path / "pre_v99.bak"
    shutil.copy2(path, backup)
    # 后续 schema（v100+）可能已在当前库；直接重放 v99 迁移验证 apply/rollback 本身，
    # 不依赖“v99 是当前最新版本”（版本动态后仍成立）。
    db = Database(str(path))
    try:
        assert db.schema_version == CURRENT_SCHEMA_VERSION
        _migrate_llm(db)
        for table in ("llm_call_log", "llm_daily_budget", "llm_cache"):
            assert db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
    finally:
        db.close()
    # rollback：恢复备份，应回到无 LLM 三表、版本 98 且旧表行数不变。
    shutil.copy2(backup, path)
    raw = sqlite3.connect(path)
    try:
        tables = {row[0] for row in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert not {"llm_call_log", "llm_daily_budget", "llm_cache"} & tables
        versions = {row[0] for row in raw.execute("SELECT version FROM _schema_version")}
        assert 99 not in versions
        assert raw.execute("SELECT COUNT(*) FROM standard_validity").fetchone()[0] == old_count
    finally:
        raw.close()
