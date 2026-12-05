# tests/test_migrate_v84_std_name_source.py
"""v84 迁移契约：`standard_validity.std_name_source` 列（分部族名来源标记，可追溯/可回滚）。

用户拍板（2026-12-05）：分部回退只允许写**族名**并打 `sub_part_inferred` 来源标记；
迁移只加可空列，不回填历史行（NULL=来源未知，展示语义不变）。
"""

from __future__ import annotations

from unittest.mock import MagicMock

from pilotstd.core.db import CURRENT_SCHEMA_VERSION, MIGRATIONS, Database
from pilotstd.core.db._migrate_v84_validity_std_name_source import (
    _migrate_v84_validity_std_name_source,
)

_COLUMN = "std_name_source"


def _new_db(tmp_path) -> Database:
    """全新库：跑完整迁移链（含 v84）。"""
    return Database(str(tmp_path / "v84.db"))


def _columns(db: Database) -> dict[str, dict]:
    return {row["name"]: row for row in db.fetchall("PRAGMA table_info(standard_validity)")}


def test_registered_and_schema_version() -> None:
    assert MIGRATIONS[84] is _migrate_v84_validity_std_name_source
    assert CURRENT_SCHEMA_VERSION >= 84


def test_fresh_db_has_nullable_source_column(tmp_path) -> None:
    """全新库：列存在、TEXT、可空、无默认值；旧 INSERT 不写该列时默认 NULL。"""
    db = _new_db(tmp_path)
    try:
        columns = _columns(db)
        assert _COLUMN in columns
        assert str(columns[_COLUMN]["type"]).upper() == "TEXT"
        assert int(columns[_COLUMN]["notnull"]) == 0
        assert columns[_COLUMN]["dflt_value"] is None
        db.execute(
            "INSERT INTO standard_validity (standard_number, status, created_at, updated_at)"
            " VALUES ('GB/T 713-2023','未知','x','x')"
        )
        row = db.fetchone(
            "SELECT std_name_source FROM standard_validity WHERE standard_number=?",
            ("GB/T 713-2023",),
        )
        assert row is not None
        assert row["std_name_source"] is None
    finally:
        db.close_all()


def test_idempotent_second_run(tmp_path, caplog) -> None:
    """幂等：列已存在时跳过 ALTER，不报错、不清空已写来源标记。"""
    db = _new_db(tmp_path)
    try:
        db.execute(
            "INSERT INTO standard_validity (standard_number, status, created_at, updated_at,"
            " std_name, std_name_source) VALUES ('GB/T 713-2023','现行','x','x','族名','sub_part_inferred')"
        )
        with caplog.at_level("INFO", logger="pilotstd.db.migrate.v84"):
            _migrate_v84_validity_std_name_source(db)
        assert "already exists" in caplog.text
        row = db.fetchone(
            "SELECT std_name, std_name_source FROM standard_validity WHERE standard_number=?",
            ("GB/T 713-2023",),
        )
        assert row is not None
        assert row["std_name"] == "族名"
        assert row["std_name_source"] == "sub_part_inferred", "幂等重跑不得清空来源标记"
    finally:
        db.close_all()


def test_upgrades_old_schema_without_column(tmp_path, caplog) -> None:
    """旧库（v83 形态：无该列）升级：迁移补列，历史行保持 NULL。"""
    db = _new_db(tmp_path)
    try:
        db.execute(
            "INSERT INTO standard_validity (standard_number, status, created_at, updated_at)"
            " VALUES ('GB/T 985-2008','现行','x','x')"
        )
        db.execute(f"ALTER TABLE standard_validity DROP COLUMN {_COLUMN}")
        assert _COLUMN not in _columns(db)

        with caplog.at_level("INFO", logger="pilotstd.db.migrate.v84"):
            _migrate_v84_validity_std_name_source(db)
        assert "added column" in caplog.text

        assert _COLUMN in _columns(db)
        row = db.fetchone(
            "SELECT status, std_name_source FROM standard_validity WHERE standard_number=?",
            ("GB/T 985-2008",),
        )
        assert row is not None
        assert row["status"] == "现行", "迁移不得改业务列"
        assert row["std_name_source"] is None, "历史行来源未知，不得伪造标记"
    finally:
        db.close_all()


def test_missing_table_skips_without_error() -> None:
    """表缺失的残缺库：记 WARNING 跳过，不抛异常、不执行 ALTER。"""
    fake_db = MagicMock()
    fake_db.fetchone.return_value = None

    _migrate_v84_validity_std_name_source(fake_db)

    fake_db.execute.assert_not_called()


def test_pragma_failure_skips_without_error() -> None:
    """PRAGMA 自省失败：只降级跳过，不误判缺列、不执行 ALTER。"""
    fake_db = MagicMock()
    fake_db.fetchone.return_value = {"name": "standard_validity"}
    fake_db.fetchall.side_effect = RuntimeError("boom")

    _migrate_v84_validity_std_name_source(fake_db)

    fake_db.execute.assert_not_called()
