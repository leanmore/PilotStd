# tests/test_q5_b2_announce_favorite.py
"""Q5 B2：公告“已有文件”与收藏“已下载”不得被死账挡住。"""

from __future__ import annotations

from pilotstd.announcement.matcher import AnnouncementMatcher
from pilotstd.core.db import Database
from pilotstd.tasks.favorite_download import _find_in_file_index


def _db(tmp_path) -> Database:
    return Database(str(tmp_path / "q5-b2.db"))


def _insert(db: Database, path: str, status: str = "active", year: int = 2020) -> int:
    cur = db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'GB/T', 1, ?, -1, 'x', 'h', '现行', '2026-12-10', '1', ?)",
        (path, year, status),
    )
    return int(cur.lastrowid)


def test_announcement_dead_row_is_not_matched(tmp_path) -> None:
    """死账不再把公告标成“已有文件”，并落 missing。"""
    db = _db(tmp_path)
    row_id = _insert(db, str(tmp_path / "gone.pdf"))
    matcher = AnnouncementMatcher(db)

    assert matcher._find_in_file_index("GB/T", 1, 2020) == []
    assert db.fetchone("SELECT file_status FROM file_index WHERE id=?", (row_id,))["file_status"] == "missing"
    db.close_all()


def test_announcement_missing_row_with_file_is_revived(tmp_path) -> None:
    """路径已回来但账挂 missing：复活并仍算已有。"""
    db = _db(tmp_path)
    path = tmp_path / "back.pdf"
    path.write_bytes(b"x")
    row_id = _insert(db, str(path), status="missing")
    matcher = AnnouncementMatcher(db)

    rows = matcher._find_in_file_index("GB/T", 1, 2020)

    assert len(rows) == 1 and rows[0]["id"] == row_id
    assert db.fetchone("SELECT file_status FROM file_index WHERE id=?", (row_id,))["file_status"] == "active"
    db.close_all()


def test_favorite_dead_row_is_not_already_downloaded(tmp_path) -> None:
    """收藏“已下载”不得返回死账路径。"""
    db = _db(tmp_path)
    row_id = _insert(db, str(tmp_path / "gone.pdf"))

    assert _find_in_file_index("GB/T 1-2020", db) is None
    assert db.fetchone("SELECT file_status FROM file_index WHERE id=?", (row_id,))["file_status"] == "missing"
    db.close_all()


def test_favorite_live_row_still_detected(tmp_path) -> None:
    db = _db(tmp_path)
    path = tmp_path / "live.pdf"
    path.write_bytes(b"x")
    _insert(db, str(path))

    assert _find_in_file_index("GB/T 1-2020", db) == str(path)
    db.close_all()
