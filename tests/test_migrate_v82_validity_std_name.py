# 模块：测试/标准名称缺口迁移（v82）
"""v82 迁移契约：`standard_validity.std_name` 列 + 四源保守回填（Defect-4B）。

生产证据（2026-12-02）：1196 行 `standard_validity` 中 146 行在
`announcement_record` / `file_index` / `download_queue` / `standards` 都没有名称；
`file_index` 有 829/830 行带名称却从未被有效性通知使用。本迁移补列并回填，
**只填空、不覆盖已有非空**，且幂等（重复执行只处理仍为空的行）。
"""

from __future__ import annotations

from pilotstd.core.db import CURRENT_SCHEMA_VERSION, MIGRATIONS, Database
from pilotstd.core.db._migrate_v82_validity_std_name import _migrate_v82_validity_std_name


def _new_db(tmp_path) -> Database:
    """全新库：跑完整迁移链（含 v82）。"""
    return Database(str(tmp_path / "v82.db"))


def _insert_validity(db: Database, standard_number: str, name: str = "") -> None:
    db.execute(
        "INSERT INTO standard_validity (standard_number, status, created_at, updated_at, std_name)"
        " VALUES (?, '未知', 'x', 'x', ?)",
        (standard_number, name),
    )


def _name_of(db: Database, standard_number: str) -> str:
    row = db.fetchone(
        "SELECT std_name FROM standard_validity WHERE standard_number=?", (standard_number,)
    )
    assert row is not None
    return str(row["std_name"] or "")


def test_registered_and_schema_version() -> None:
    """v82 已注册，CURRENT_SCHEMA_VERSION 已推进（不写死精确值，避免后续迁移假红）。"""
    assert MIGRATIONS[82] is _migrate_v82_validity_std_name
    assert CURRENT_SCHEMA_VERSION >= 82


def test_fresh_db_has_std_name_column(tmp_path) -> None:
    """全新库 migration chain 后 `standard_validity` 含非空默认的 std_name 列。"""
    db = _new_db(tmp_path)
    try:
        columns = {row["name"]: row for row in db.fetchall("PRAGMA table_info(standard_validity)")}
        assert "std_name" in columns
        assert int(columns["std_name"]["notnull"]) == 1
        assert str(columns["std_name"]["dflt_value"]).strip("'") == ""
        # 默认值必须让历史 INSERT（不写该列）继续可用
        db.execute(
            "INSERT INTO standard_validity (standard_number, status, created_at, updated_at)"
            " VALUES ('GB 1-2020','未知','x','x')"
        )
        assert _name_of(db, "GB 1-2020") == ""
    finally:
        db.close_all()


def test_backfill_from_announcement_and_download_queue(tmp_path) -> None:
    """公告名优先；下载队列名可补公告缺失。"""
    db = _new_db(tmp_path)
    try:
        db.execute(
            "INSERT INTO announcement_record (source_site,pid,announce_no,standard_number,std_name,fetched_at)"
            " VALUES ('announcement_gb','p1','n1','GB 50517-2010','管道验收规范','2026-01-01')"
        )
        db.execute(
            "INSERT INTO download_queue (standard_number, standard_name, created_at)"
            " VALUES ('GB 50205-2020','钢结构验收规范','2026-01-01')"
        )
        _insert_validity(db, "GB 50517-2010")
        _insert_validity(db, "GB 50205-2020")
        _migrate_v82_validity_std_name(db)
        assert _name_of(db, "GB 50517-2010") == "管道验收规范"
        assert _name_of(db, "GB 50205-2020") == "钢结构验收规范"
    finally:
        db.close_all()


def test_backfill_from_file_index_by_number(tmp_path) -> None:
    """file_index 按逻辑代号/编号/年份匹配（生产 829/830 行有名称，此前未被使用）。"""
    db = _new_db(tmp_path)
    try:
        db.execute(
            "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name)"
            " VALUES ('/lib/hg.pdf','HG',20592,1997,-1,'钢制管法兰')"
        )
        _insert_validity(db, "HG 20592-1997")
        _migrate_v82_validity_std_name(db)
        assert _name_of(db, "HG 20592-1997") == "钢制管法兰"
    finally:
        db.close_all()


def test_does_not_overwrite_existing_name(tmp_path) -> None:
    """已有非空名称（可能是人工修正）不得被四源回填覆盖。"""
    db = _new_db(tmp_path)
    try:
        db.execute(
            "INSERT INTO announcement_record (source_site,pid,announce_no,standard_number,std_name,fetched_at)"
            " VALUES ('announcement_gb','p1','n1','GB 6442-2025','公告给出的另一个名称','2026-01-01')"
        )
        _insert_validity(db, "GB 6442-2025", "人工确认名")
        _migrate_v82_validity_std_name(db)
        assert _name_of(db, "GB 6442-2025") == "人工确认名"
    finally:
        db.close_all()


def test_idempotent_second_run(tmp_path, caplog) -> None:
    """幂等：第一次回填命中后，第二次 backfilled=0 且不报错。"""
    db = _new_db(tmp_path)
    try:
        db.execute(
            "INSERT INTO announcement_record (source_site,pid,announce_no,standard_number,std_name,fetched_at)"
            " VALUES ('announcement_gb','p1','n1','GB 30000.19-2013','化学品分类','2026-01-01')"
        )
        _insert_validity(db, "GB 30000.19-2013")
        with caplog.at_level("INFO", logger="pilotstd.db.migrate.v82"):
            _migrate_v82_validity_std_name(db)
        assert "backfilled 1 row(s)" in caplog.text
        caplog.clear()
        with caplog.at_level("INFO", logger="pilotstd.db.migrate.v82"):
            _migrate_v82_validity_std_name(db)
        assert "backfilled 0 row(s)" in caplog.text
        assert _name_of(db, "GB 30000.19-2013") == "化学品分类"
    finally:
        db.close_all()


def test_unknown_standard_stays_empty(tmp_path) -> None:
    """四源全空 → 保持空名（展示层会写"（名称未获取）"，不得伪造名称）。"""
    db = _new_db(tmp_path)
    try:
        _insert_validity(db, "AQ 3067-2026")
        _migrate_v82_validity_std_name(db)
        assert _name_of(db, "AQ 3067-2026") == ""
    finally:
        db.close_all()
