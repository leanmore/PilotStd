# tests/test_migrate_v83_name_backfill_rotation.py
"""v83 迁移契约：`standard_validity.name_backfill_attempted_at` 列（名称回填轮转/队头饥饿）。

生产证据（2026-12-03，v0.259.0）：`validity_name_backfill` 连续三轮
`processed=50, succeeded=0, failed=0, skipped=50`，同一批 50 条查不到名称的行每轮重复处理。
v83 补一列可空时间戳，运行期每次尝试后推进，选行时 `NULLS FIRST` 轮转。
"""

from __future__ import annotations

from unittest.mock import MagicMock

from pilotstd.core.db import CURRENT_SCHEMA_VERSION, MIGRATIONS, Database
from pilotstd.core.db._migrate_v83_name_backfill_rotation import (
    _migrate_v83_name_backfill_rotation,
)

_COLUMN = "name_backfill_attempted_at"


def _new_db(tmp_path) -> Database:
    """全新库：跑完整迁移链（含 v83）。"""
    return Database(str(tmp_path / "v83.db"))


def _columns(db: Database) -> dict[str, dict]:
    return {row["name"]: row for row in db.fetchall("PRAGMA table_info(standard_validity)")}


def test_registered_and_schema_version() -> None:
    """v83 已注册，CURRENT_SCHEMA_VERSION 已推进（不写死精确值，避免后续迁移假红）。"""
    assert MIGRATIONS[83] is _migrate_v83_name_backfill_rotation
    assert CURRENT_SCHEMA_VERSION >= 83


def test_fresh_db_has_nullable_attempted_column(tmp_path) -> None:
    """全新库：列存在、类型 TEXT、可空、无默认值（NULL=从未尝试）。"""
    db = _new_db(tmp_path)
    try:
        columns = _columns(db)
        assert _COLUMN in columns
        assert str(columns[_COLUMN]["type"]).upper() == "TEXT"
        assert int(columns[_COLUMN]["notnull"]) == 0
        assert columns[_COLUMN]["dflt_value"] is None
        # 旧 INSERT（不写该列）继续可用，且默认 NULL
        db.execute(
            "INSERT INTO standard_validity (standard_number, status, created_at, updated_at)"
            " VALUES ('GB 1-2020','未知','x','x')"
        )
        row = db.fetchone(
            "SELECT name_backfill_attempted_at FROM standard_validity WHERE standard_number=?",
            ("GB 1-2020",),
        )
        assert row is not None
        assert row["name_backfill_attempted_at"] is None
    finally:
        db.close_all()


def test_idempotent_second_run(tmp_path, caplog) -> None:
    """幂等：列已存在时跳过 ALTER，不报错、不改值。"""
    db = _new_db(tmp_path)
    try:
        db.execute(
            "INSERT INTO standard_validity (standard_number, status, created_at, updated_at)"
            " VALUES ('GB 2-2020','未知','x','x')"
        )
        db.execute(
            f"UPDATE standard_validity SET {_COLUMN}='2026-12-03T00:00:00+00:00'"
            " WHERE standard_number='GB 2-2020'"
        )
        with caplog.at_level("INFO", logger="pilotstd.db.migrate.v83"):
            _migrate_v83_name_backfill_rotation(db)
        assert "already exists" in caplog.text
        row = db.fetchone(
            f"SELECT {_COLUMN} FROM standard_validity WHERE standard_number='GB 2-2020'"
        )
        assert row is not None
        assert row[_COLUMN] == "2026-12-03T00:00:00+00:00", "幂等重跑不得清空已推进值"
    finally:
        db.close_all()


def test_upgrades_old_schema_without_column(tmp_path, caplog) -> None:
    """旧库（v82 形态：无该列）升级：迁移补列，已有数据保持 NULL。"""
    db = _new_db(tmp_path)
    try:
        db.execute(
            "INSERT INTO standard_validity (standard_number, status, created_at, updated_at)"
            " VALUES ('GB 3-2020','现行','x','x')"
        )
        # SQLite 3.35+ 支持 DROP COLUMN：模拟 v82 旧库
        db.execute(f"ALTER TABLE standard_validity DROP COLUMN {_COLUMN}")
        assert _COLUMN not in _columns(db)

        with caplog.at_level("INFO", logger="pilotstd.db.migrate.v83"):
            _migrate_v83_name_backfill_rotation(db)
        assert "added column" in caplog.text

        columns = _columns(db)
        assert _COLUMN in columns
        row = db.fetchone(
            "SELECT status, name_backfill_attempted_at FROM standard_validity"
            " WHERE standard_number='GB 3-2020'"
        )
        assert row is not None
        assert row["status"] == "现行", "迁移不得改业务列"
        assert row["name_backfill_attempted_at"] is None, "历史行按「从未尝试」处理"
    finally:
        db.close_all()


def test_missing_table_skips_without_error() -> None:
    """表缺失的残缺库：记 WARNING 跳过，不抛异常、不执行 ALTER。"""
    fake_db = MagicMock()
    fake_db.fetchone.return_value = None

    _migrate_v83_name_backfill_rotation(fake_db)

    fake_db.execute.assert_not_called()


def test_pragma_failure_skips_without_error() -> None:
    """PRAGMA 自省失败：只降级跳过，不误判缺列、不执行 ALTER。"""
    fake_db = MagicMock()
    fake_db.fetchone.return_value = {"name": "standard_validity"}
    fake_db.fetchall.side_effect = RuntimeError("boom")

    _migrate_v83_name_backfill_rotation(fake_db)

    fake_db.execute.assert_not_called()
